"""Fit the DFlash2 selector on native missed branches and evaluate fixed-state trees with release Metal."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import mlx.core as mx
import mlx.optimizers as optim
import numpy as np

from draft_pi_lora import tensor
from draft_quality import bf16, codebook
from selector_replay import metal_library, labeled_window, walk, windows


EDGE_INPUT = np.dtype([
    ("anchor", "<u4"), ("lookup_size", "<u4"), ("lookup", "<u4", 15), ("rates", "<f4", (15, 4)),
    ("ids", "<u4", (7, 16)), ("unary", "<f4", (7, 16)), ("edges", "<f4", (7, 16, 16)),
])
NAME = "candidate_selector.hidden_projection.weight"
SCALE = 4.0


def weights(corpus):
    path = Path((corpus / "stock-assembly.txt").read_text().strip()) / "draft/model.safetensors"
    return (codebook(path, "predecessor"), codebook(path, "successor"),
            np.asarray(tensor(path, NAME).astype(mx.float32)))


def path_set(tokens, parents):
    paths = [(int(tokens[0]),)]
    for i in range(1, len(tokens)):
        paths.append((*paths[parents[i]], int(tokens[i])))
    return set(paths)


def examples(corpus, study, group):
    rows, golds, lengths, cases = [], [], [], []
    for session, window, data in windows(corpus, study / "stock", group):
        for row, gold, path, _, _ in labeled_window(data, window):
            rows.append(row)
            golds.append(gold)
            lengths.append(len(path))
            cases.append(session["case"])
    return np.array(rows), golds, np.array(lengths), np.array(cases)


def round_bf16(values):
    bits = np.ascontiguousarray(values, dtype=np.float32).view(np.uint32)
    return ((bits + 0x7fff + ((bits >> 16) & 1)) >> 16).astype(np.uint16)


def merged(base, ab, strength):
    update = (np.asarray(ab["A"]) @ np.asarray(ab["B"])).T * (SCALE * strength)
    return round_bf16(base + update)


def runtime_weights(weight):
    # Splash GgufPreparation::quantizeGroup: signed affine groups, halves away from zero,
    # BF16 scales and biases. The source tensor is rounded to BF16 before conversion.
    groups = weight.astype(mx.bfloat16).astype(mx.float32).reshape(256, -1, 64)
    lo = groups.min(axis=-1, keepdims=True)
    hi = mx.maximum(0., groups.max(axis=-1, keepdims=True))
    min_edge = mx.abs(lo) > mx.abs(hi)
    edge = mx.where(min_edge, lo, hi)
    step = mx.maximum((hi-lo)/15., 1e-7) * mx.where(min_edge, 1., -1.)
    q0 = mx.sign(edge/step) * mx.floor(mx.abs(edge/step) + .5)
    step = mx.where(q0 != 0., edge / mx.where(q0 == 0., 1., q0), step)
    bias = mx.where(q0 != 0., edge, 0.)
    code = mx.clip(mx.floor((groups-bias)/step + .5), 0., 15.)
    scale = step.astype(mx.bfloat16).astype(mx.float32)
    bias = bias.astype(mx.bfloat16).astype(mx.float32)
    return (scale * code + bias).reshape(weight.shape)


def replay(study, sample, pred, succ, difference=None):
    rows, golds, stock, cases = sample
    with tempfile.TemporaryDirectory(dir=study) as temp:
        source, output = Path(temp)/"input", Path(temp)/"output"
        with source.open("wb") as stream:
            for start in range(0, len(rows), 16):
                part = rows[start:start+16]
                packed = np.empty(len(part), dtype=EDGE_INPUT)
                for name in EDGE_INPUT.names:
                    packed[name] = part["tokens"][:, 0] if name == "anchor" else part[name]
                if difference is not None:
                    # Anchor the delta at the native BF16 result; quantize both the merged weight and hidden output.
                    native = bf16(part["selector"])
                    delta = bf16(part["hidden"]) @ difference.T
                    change = bf16(round_bf16(native + delta)) - native
                    for d in range(7):
                        before = part["ids"][:, d-1] if d else part["tokens"][:, :1]
                        modifiers = bf16(pred[before]) * change[:, d, None, :]
                        edges = modifiers @ bf16(succ[part["ids"][:, d]]).transpose(0, 2, 1)
                        packed["edges"][:, d, :before.shape[1]] += edges
                packed.tofile(stream)
        subprocess.run([study/"selector-tree", metal_library(), source, output], check=True)
        trees = np.fromfile(output, dtype="<u4").reshape(len(rows), 17)
    counts = []
    identical = 0
    for tree, row, gold in zip(trees, rows, golds):
        n, actual = int(tree[0]), int(row["verified"])
        tokens, parents = tree[1:1+n], tree[9:9+n]
        counts.append(len(walk(tokens, parents, gold)))
        if path_set(tokens, parents) == path_set(row["tokens"][:actual], row["parents"][:actual]):
            identical += 1
    if difference is None and (identical != len(rows) or not np.array_equal(counts, stock)):
        raise ValueError(f"Release tree parity failed: {identical}/{len(rows)} identical trees, "
                         f"{np.count_nonzero(counts != stock)} different accepted paths")
    counts = np.array(counts)
    tasks = {}
    for case in np.unique(cases):
        mask = cases == case
        tasks[case] = dict(cycles=int(mask.sum()), stock=float(stock[mask].mean()), candidate=float(counts[mask].mean()),
                           extra_tokens=int((counts[mask] - stock[mask]).sum()),
                           gained=int((counts[mask] > stock[mask]).sum()), lost=int((counts[mask] < stock[mask]).sum()))
    return dict(per_task=tasks, macro=float(np.mean([v["candidate"] for v in tasks.values()])),
                identical_trees=identical, cycles=len(rows))


def training_rows(corpus, study, pred, succ):
    hidden, features, base, targets, weight, cases = [], [], [], [], [], []
    for session, w, data in windows(corpus, study/"stock", "train"):
        for row, gold, path, candidates, _ in labeled_window(data, w):
            previous = int(row["tokens"][0])
            parent = 0
            for depth, target in enumerate(candidates):
                if target < 0:
                    break  # The projection cannot add a new token to the 16 candidates.
                tokens = row["ids"][depth]
                features.append((bf16(pred[previous])[None] * bf16(succ[tokens])).astype(np.float16))
                hidden.append(row["hidden"][depth])
                base.append(row["unary"][depth] + row["edges"][depth, parent])
                targets.append(target)
                # Emphasize the first omitted branch while also protecting correct prefixes.
                weight.append((3.0 if depth == len(path)-1 else 1.0) * .94**depth)
                cases.append(session["case"])
                parent, previous = target, int(gold[depth])
    weight = np.array(weight, dtype=np.float32)
    cases = np.array(cases)
    for case in np.unique(cases):
        weight[cases == case] /= weight[cases == case].sum()
    weight *= len(weight) / weight.sum()
    return (mx.array(np.array(hidden)).view(mx.bfloat16), mx.array(np.stack(features)), mx.array(np.stack(base)),
            mx.array(np.array(targets, dtype=np.int32)), mx.array(weight))


def fit(corpus, study):
    design = json.loads((study/"design.json").read_text())
    pred, succ, original = weights(corpus)
    master = mx.array(original)
    stock_weight = runtime_weights(master)
    validation = examples(corpus, study, "validation")
    stock = replay(study, validation, pred, succ)
    rng = np.random.default_rng(8122026)
    params = {"A": mx.array(rng.normal(0, .022, (2048, 8)).astype(np.float32)), "B": mx.zeros((8, 256))}
    assert sum(t.size for t in params.values()) == 18432
    data = training_rows(corpus, study, pred, succ)
    count = len(data[-1])
    adam = optim.AdamW(learning_rate=.0015, weight_decay=.01)

    def loss(ab, hidden, features, base, targets, importance):
        floating = ((hidden.astype(mx.float32) @ ab["A"]) @ ab["B"]) * SCALE
        merged_weight = master + (ab["A"] @ ab["B"]).T * SCALE
        difference = mx.stop_gradient(runtime_weights(merged_weight) - stock_weight)
        native_delta = hidden.astype(mx.float32) @ difference.T
        delta = floating + mx.stop_gradient(native_delta - floating)
        scores = base + (features.astype(mx.float32) * delta[:, None, :]).sum(axis=-1)
        normalizer = mx.logsumexp(scores, axis=-1)
        gold = mx.take_along_axis(scores, targets[:, None], axis=-1)[:, 0]
        preserve = (mx.softmax(base, axis=-1) * scores).sum(axis=-1)
        return ((normalizer - .85*gold - .15*preserve) * importance).mean()

    gradient = mx.value_and_grad(loss)
    history = []
    best, best_key = None, None
    for epoch in range(1, max(design["checkpoints"])+1):
        order = rng.permutation(count)
        total = 0.
        for start in range(0, count, 128):
            idx = mx.array(order[start:start+128].astype(np.int32))
            value, grads = gradient(params, *(field[idx] for field in data))
            grads, _ = optim.clip_grad_norm(grads, 1.)
            params = adam.apply_gradients(grads, params)
            mx.eval(params, adam.state, value)
            total += float(value.item()) * len(idx)
        if epoch not in design["checkpoints"]:
            continue
        path = study / f"selector-epoch-{epoch}.npz"
        np.savez(path, A=np.asarray(params["A"]), B=np.asarray(params["B"]), scale=SCALE)
        for strength in design["strengths"]:
            private = mx.array(merged(original, params, strength)).view(mx.bfloat16)
            delta = np.asarray(runtime_weights(private) - stock_weight)
            scores = replay(study, validation, pred, succ, delta)
            summary = dict(epoch=epoch, strength=strength, train_loss=total/count, **scores)
            history.append(summary)
            gains = [v["candidate"]-v["stock"] for v in scores["per_task"].values()]
            key = (scores["macro"], min(gains), -strength, -epoch)
            if best is None or key > best_key:
                best, best_key = summary, key
            print(epoch, strength, scores["per_task"], flush=True)
        (study/"training.json").write_text(json.dumps(dict(stock=stock, positions=count, trainable=18432,
            target=NAME, rank=8, epochs=history, best=best), indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("study", type=Path)
    args = parser.parse_args()
    fit(args.corpus, args.study)
