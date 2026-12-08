"""Fit a diagonal calibration to DFlash2's selector from greedy oQ4e verification traces."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import struct
import numpy as np

POSITIONS, CANDIDATES, RANK = 7, 16, 256


def bf16(words):
    return (words.astype(np.uint32) << 16).view(np.float32)


def codebook(weights, which):
    with weights.open("rb") as f:
        size = struct.unpack("<Q", f.read(8))[0]
        tensor = json.loads(f.read(size))["candidate_selector." + which + "_codebook"]
    assert tensor["dtype"] == "BF16" and tensor["shape"][1] == RANK
    return np.memmap(weights, dtype="<u2", mode="r", offset=8 + size + tensor["data_offsets"][0],
                     shape=tuple(tensor["shape"]))


def read_cycles(path):
    raw = path.read_bytes()
    offset = 0

    def take(dtype, shape):
        nonlocal offset
        size = int(np.prod(shape))
        array = np.frombuffer(raw, dtype=dtype, count=size, offset=offset).reshape(shape)
        offset += array.nbytes
        return array

    records = []
    while offset < len(raw):
        cycle, n, proposed, accepted, verified = map(int, take("<u4", (5,)))
        if n > 17 or accepted > proposed:
            raise ValueError("Invalid cycle header")
        tokens = take("<u4", (n,))
        ids = take("<u4", (POSITIONS, CANDIDATES))
        unary = take("<f4", ids.shape)
        edges = take("<f4", (POSITIONS, CANDIDATES, CANDIDATES))
        first = take("<f4", (CANDIDATES,))
        hidden = bf16(take("<u2", (POSITIONS, RANK)))
        if records and cycle == 0:
            break  # The native harness restarts completed answers. Count each prefix once.
        if verified != 8 or not n:
            raise ValueError(f"Unexpected verification shape in {path.name}: {verified}, {n}")
        records.append((tokens, ids, unary, edges, first, hidden, proposed, accepted))
    if not records:
        raise ValueError("Empty trace")
    return records


@dataclass
class Examples:
    features: np.ndarray
    unary: np.ndarray
    gold: np.ndarray
    cycles: int
    verified_outputs: int
    proposed: int
    accepted: int
    max_edge_error: float
    max_probability_error: float


def examples(path, pred, succ):
    recs = read_cycles(path)
    output = np.concatenate([r[0] for r in recs])
    t = 0
    feats, unary_rows, golds = [], [], []
    max_error, max_probability_error = 0., 0.
    for words, ids, unary, edges, first, hidden, _, _ in recs:
        # The first emitted token is the anchor. Reconstruct the next seven
        # teacher tokens across cycle boundaries even after a draft rejection.
        if t + POSITIONS >= len(output):
            break
        previous = output[t:t + POSITIONS]
        actual = output[t + 1:t + 1 + POSITIONS]
        features = bf16(pred[previous])[:, None, :] * hidden[:, None, :] * bf16(succ[ids])
        approx = features.sum(axis=-1)
        for pos in range(POSITIONS):
            known = np.flatnonzero(ids[pos - 1] == previous[pos]) if pos else [0]
            if len(known):
                max_error = max(max_error, float(abs(approx[pos] - edges[pos, known[0]]).max()))
        scores = unary[0] + edges[0, 0]
        softmax = np.exp(scores - scores.max())
        softmax /= softmax.sum()
        max_probability_error = max(max_probability_error, float(abs(softmax-first).max()))
        match = ids == actual[:, None]
        golds.append(np.where(match.any(1), match.argmax(1), -1))
        feats.append(features)
        unary_rows.append(unary)
        t += len(words)
    if not feats or max_error > 0.01 or max_probability_error > 0.001:
        raise ValueError(f"Trace cannot reproduce the stock selector: {path}, {max_error}, {max_probability_error}")
    return Examples(np.stack(feats), np.stack(unary_rows), np.stack(golds), len(recs), len(output),
                    sum(r[6] for r in recs), sum(r[7] for r in recs), max_error, max_probability_error)


def score(ex, gain):
    predicted = (ex.unary + np.einsum("npkr,r->npk", ex.features, gain)).argmax(-1)
    correct = predicted == ex.gold
    return {"cycles_scored": len(ex.gold), "trace_cycles": ex.cycles,
            "top1_by_position": correct.mean(0).tolist(), "recall16_by_position": (ex.gold >= 0).mean(0).tolist(),
            "consecutive": float(np.cumprod(correct, axis=1).sum(1).mean()),
            "actual_output_per_cycle": ex.verified_outputs / ex.cycles,
            "actual_accepted_proposals_per_cycle": ex.accepted / ex.cycles,
            "proposed": ex.proposed, "accepted": ex.accepted, "edge_max_abs_error": ex.max_edge_error,
            "first_probability_max_abs_error": ex.max_probability_error}


def fit(train, penalty):
    features, unaries, targets, weights = [], [], [], []
    for ex in train:
        usable = ex.gold >= 0
        features.append(ex.features[usable])
        unaries.append(ex.unary[usable])
        targets.append(ex.gold[usable])
        depth = np.broadcast_to(.75 ** np.arange(POSITIONS), ex.gold.shape)
        w = depth[usable]
        weights.append(w / w.sum())
    x, base, gold = map(np.concatenate, (features, unaries, targets))
    w = (np.concatenate(weights) / len(train)).astype(np.float32)
    return fit_distribution(x, base, np.eye(CANDIDATES, dtype=np.float32)[gold], w, penalty)


def fit_distribution(x, base, expected, w, penalty):
    g = np.ones(RANK, dtype=np.float32)
    first = np.zeros_like(g)
    second = np.zeros_like(g)
    for step in range(1, 46):
        logits = base + np.einsum("nkr,r->nk", x, g)
        probs = np.exp(logits - logits.max(1, keepdims=True))
        probs /= probs.sum(1, keepdims=True)
        probs -= expected
        grad = np.einsum("nk,nkr->r", probs * w[:, None], x) + penalty * (g-1) / RANK
        first = .9 * first + .1 * grad
        second = .999 * second + .001 * grad * grad
        g -= .025 * (first / (1-.9**step)) / (np.sqrt(second / (1-.999**step)) + 1.e-8)
        np.clip(g, .5, 1.5, out=g)
    return g


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("weights", type=Path)
    p.add_argument("stage", choices=["fit", "test"])
    args = p.parse_args()
    root = args.directory
    splits = json.loads((root/"design.json").read_text())["splits"]
    pred, succ = (codebook(args.weights, name) for name in ("predecessor", "successor"))
    cases = splits["train"] + splits["validation"] if args.stage == "fit" else splits["test"]
    data = {c: examples(root/"original"/(c+".bin"), pred, succ) for c in cases}
    stock = np.ones(RANK, dtype=np.float32)
    if args.stage == "fit":
        gains = {"stock": stock}
        for scalar in (.5, .75, .875, 1.125, 1.25, 1.5):
            gains[str(scalar)] = stock * scalar
        for penalty in (.25, 1., 4.):
            gains[f"diagonal-{penalty}"] = fit([data[c] for c in splits["train"]], penalty)
        val = {name: {c: score(data[c], g) for c in splits["validation"]} for name,g in gains.items()}
        def key(name):
            v = list(val[name].values())
            return (np.mean([row["consecutive"] for row in v]),
                    np.mean([row["top1_by_position"][0] for row in v]), name == "stock")
        best = max(gains, key=key)
        challenger = max((n for n in gains if n != "stock"), key=key)
        record = {"recommendation": best, "challenger": challenger, "gains": gains[challenger].tolist(),
                  "validation": val, "calibration_cases": splits["train"]}
        (root/"frozen.json").write_text(json.dumps(record, indent=2) + "\n")
        for k in gains: print(k, key(k)[:2])
        print("frozen",best,challenger)
    else:
        frozen = json.loads((root/"frozen.json").read_text())
        result = {c: {n: score(ex, g) for n,g in (("stock",stock),
                    ("challenger",np.asarray(frozen["gains"],dtype=np.float32)))} for c,ex in data.items()}
        (root/"held-out.json").write_text(json.dumps(result,indent=2)+"\n")
        for c, variants in result.items():
            print(c,[(n,round(s["top1_by_position"][0],4),round(s["consecutive"],4)) for n,s in variants.items()])


if __name__ == "__main__":
    main()
