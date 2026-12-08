"""Fit a Pi draft-edge probability model, then score capped tree replacements on saved lattices."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp

from selector_fit import EDGE_INPUT, path_set
from selector_replay import metal_library, labeled_window, walk, windows


def fit(corpus):
    features, depths, labels, tasks = [], [], [], []
    cycles = 0
    for session, window, data in windows(corpus, corpus / "stock", "train"):
        for row, gold, _, _, _ in labeled_window(data, window):
            cycles += 1
            ids = row["ids"]
            raw = row["unary"].astype(np.float64)
            unary = raw - logsumexp(raw, axis=-1, keepdims=True)
            scores = raw[:, None, :] + row["edges"]
            logq = scores - logsumexp(scores, axis=-1, keepdims=True)
            # Unused predecessor rows at depth zero have no meaning.
            future_best = np.max(logq[1:], axis=-1)
            parent, on_chain = 0, True
            for d, target in enumerate(gold):
                has_chain = on_chain and d < row["lookup_size"]
                chain = int(row["lookup"][d]) if has_chain else -1
                hits = np.flatnonzero(ids[d] == target)
                if parent < 0:
                    if target != chain:
                        break
                    parent = int(hits[0]) if len(hits) else -1
                    continue
                lp = np.maximum(logq[d, parent], -18.)
                primary = int(np.argmax(lp))
                runner_up = np.partition(lp, -2)[-2]
                x = np.zeros((18, 12), dtype=np.float32)
                x[:16, 0] = lp
                x[:16, 1] = np.maximum(unary[d], -18.)
                x[primary, 2] = x[0, 3] = 1.
                if d < 6:
                    x[:16, 4] = future_best[d]
                x[:16, 5] = d / 6 * lp
                x[primary, 8] = min(6., lp[primary] - runner_up)
                x[:16, 9] = lp[primary]
                # Column 16 is the lookup-only token, 17 is any other token.
                # A missing lookup-only column uses a fixed, prohibitive offset.
                extra = False
                if has_chain:
                    match = np.flatnonzero(ids[d] == chain)
                    agreement = 0 if chain == ids[d, 0] else 1 if len(match) else 2
                    rate = np.clip(row["rates"][d, agreement], .001, .999)
                    logit = np.log(rate / (1. - rate))
                    if len(match):
                        x[match[0], 6:8] = [1., logit]
                    else:
                        x[16, 10:12] = [1., logit]
                        extra = True
                label = int(hits[0]) if len(hits) else 16 if extra and target == chain else 17
                features.append(x)
                depths.append(d)
                labels.append(label)
                tasks.append(session["case"])
                on_chain = target == chain
                parent = int(hits[0]) if len(hits) else -1
                if parent < 0 and not on_chain:
                    break

    x = np.stack(features)
    d, y, cases = np.array(depths), np.array(labels), np.array(tasks)
    weights = np.ones(len(y))
    for case in np.unique(cases):
        mask = cases == case
        weights[mask] /= mask.sum()
    weights /= weights.sum()
    available = x[:, 16, 10] != 0
    def loss(w):
        logits = np.einsum("ncf,f->nc", x, w[:12], optimize=False)
        logits[:, :16] += w[12:][d, None]
        logits[~available, 16] = -1e6
        norm = logsumexp(logits, axis=1)
        value = np.dot(weights, norm - logits[np.arange(len(y)), y])
        error = np.exp(logits - norm[:, None])
        error[np.arange(len(y)), y] -= 1.
        error *= weights[:, None]
        gradient = np.r_[np.einsum("nc,ncf->f", error, x, optimize=False),
                         np.bincount(d, weights=error[:, :16].sum(axis=1), minlength=7)]
        ridge = .0003
        return value + .5 * ridge * (w @ w), gradient + ridge * w

    opt = minimize(loss, np.zeros(19), jac=True, method="L-BFGS-B",
                   options={"ftol": 1e-10, "gtol": 1e-6, "maxiter": 230})
    if not opt.success or not np.all(np.isfinite(opt.x)):
        raise RuntimeError(opt.message)
    return dict(weights=opt.x.tolist(), cycles=cycles, positions=len(y), tasks=len(set(tasks)),
                loss=float(opt.fun), outside=int((y == 17).sum()))


def fixed(corpus, study, group):
    records, meta = [], []
    for session, window, data in windows(corpus, corpus / "stock", group):
        for row, gold, path, _, _ in labeled_window(data, window):
            records.append(row)
            meta.append((session["case"], window["kind"], gold, len(path)))
    rows = np.array(records)
    reports = {}
    with tempfile.TemporaryDirectory(dir=study) as temp:
        source, output = Path(temp) / "inputs", Path(temp) / "outputs"
        packed = np.empty(len(rows), dtype=EDGE_INPUT)
        for field in packed.dtype.names:
            packed[field] = rows["tokens"][:, 0] if field == "anchor" else rows[field]
        packed.tofile(source)
        for name, shader, cap in [("stock", metal_library(), 0), ("moves2", study/"moves2.metal", 2),
                                  ("moves3", study/"moves3.metal", 3)]:
            subprocess.run([study/"replay", shader, source, output], check=True)
            result = np.fromfile(output, dtype="<u4").reshape(len(rows), 17)
            detail = []
            for tree, row, (case, kind, gold, baseline) in zip(result, rows, meta):
                n = int(tree[0])
                assert n == int(row["verified"])
                t, p = tree[1:1+n], tree[9:9+n]
                assert p[0] == 65535 and np.all(p[1:] < np.arange(1, n))
                paths = path_set(t, p)
                stock_paths = path_set(row["tokens"][:n], row["parents"][:n])
                moves = len(paths - stock_paths)
                assert len(paths) == n and moves <= cap
                count = len(walk(t, p, gold))
                assert cap or count == baseline
                detail.append((case, kind, baseline, count, moves))
            def metrics(part):
                a, b, m = np.array([r[2:] for r in part]).T
                return dict(cycles=len(part), stock=float(a.mean()), trial=float(b.mean()),
                            ratio=float(b.sum()/a.sum()), gain=int((b>a).sum()),
                            loss=int((b<a).sum()), changed=int((m>0).sum()), moves=int(m.sum()))
            cases = {c: metrics([r for r in detail if r[0] == c]) for c in sorted({r[0] for r in detail})}
            phases = {c: metrics([r for r in detail if r[1] == c]) for c in sorted({r[1] for r in detail})}
            reports[name] = dict(total=metrics(detail), cases=cases, phases=phases,
                                 macro=float(np.mean([m["ratio"] for m in cases.values()])))
            print(group, name, reports[name]["total"], flush=True)
    (study/f"fixed-{group}.json").write_text(json.dumps(reports, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["fit", "train", "validation"])
    parser.add_argument("corpus", type=Path)
    parser.add_argument("study", type=Path)
    args = parser.parse_args()
    if args.mode == "fit":
        fit_result = fit(args.corpus)
        (args.study/"weights.json").write_text(json.dumps(fit_result, indent=2)+"\n")
        print({k:v for k,v in fit_result.items() if k!="weights"}, flush=True)
    else:
        fixed(args.corpus, args.study, args.mode)
