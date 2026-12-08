"""Fit a last-layer DFlash2 adapter to native oQ4e teacher rows using MLX on the Mac."""
import argparse
import json
import os
from pathlib import Path
import struct
import time

import mlx.core as mx
import mlx.optimizers as optim
import numpy as np


RECORD = np.dtype([
    ("position", "<u4"), ("tokens", "<u4", (8,)),
    ("teacher", [("ids", "<u4", (16,)), ("values", "<f4", (16,))], (7,)),
    ("ids", "<u4", (7, 16)), ("unary", "<f4", (7, 16)),
    ("x", "<u2", (8, 6144)), ("dynamic", "<u2", (8, 512)),
    ("state", "<u2", (8, 2048)), ("normalized", "<u2", (8, 2048)),
])
SCALE = 4.0


def tensor(path, name):
    with path.open("rb") as f:
        size, = struct.unpack("<Q", f.read(8))
        meta = json.loads(f.read(size))[name]
    dtype = {"BF16": "<u2", "U32": "<u4"}[meta["dtype"]]
    data = np.memmap(path, dtype, mode="r", offset=8+size+meta["data_offsets"][0], shape=tuple(meta["shape"]))
    arr = mx.array(data)
    return arr.view(mx.bfloat16) if meta["dtype"] == "BF16" else arr


def frozen_weights(root):
    pack = Path((root / "stock-assembly.txt").read_text().strip())
    draft = pack / "draft/model.safetensors"
    target = Path(os.environ["QWEN_MLX_DIR"]).expanduser()
    head = "language_model.lm_head"
    index = json.loads((target / "model.safetensors.index.json").read_text())["weight_map"]
    q = json.loads((target / "config.json").read_text())["quantization"][head]
    assert q["group_size"] == 64 and q["bits"] == 6 and q["mode"] == "affine"
    w = tuple(tensor(target / index[head+"."+key], head+"."+key) for key in ("weight", "scales", "biases"))
    return w, tensor(draft, "norm.weight"), tensor(draft, "layers.4.mlp_conv.base_kernel").astype(mx.float32)[1]


def records(root, directory, group, first_window=False):
    result, names = [], []
    for item in json.loads((root / "data/manifest.json").read_text()):
        if item["group"] != group:
            continue
        history = np.fromfile(item["file"], dtype="<u4")
        for w in item["windows"]:
            path = directory / f"{item['name']}-{w['end']}.blocks"
            assert path.stat().st_size == RECORD.itemsize * (w["rows"]//8), path
            block = np.memmap(path, mode="r", dtype=RECORD)
            assert np.array_equal(block["position"], np.arange(w["start"], w["end"], 8))
            assert np.array_equal(block["tokens"].reshape(-1), history[w["start"]:w["end"]])
            result.append(block)
            names.extend([item["case"]] * len(block))
            if first_window:
                return np.array(block), np.array(names)
    return np.concatenate(result), np.array(names)


def device_batch(data):
    def bf(field):
        return mx.array(np.ascontiguousarray(data[field])).view(mx.bfloat16)
    return (bf("x"), bf("dynamic"), bf("state"), mx.array(data["teacher"]["ids"].copy()),
            mx.array(data["teacher"]["values"].copy()), mx.array(data["tokens"][:, 1:].copy()))


def make_model(root):
    head, norm, base = frozen_weights(root)
    channels = mx.arange(2048)//16
    depth = mx.array(np.power(0.90, np.arange(7)), dtype=mx.float32)
    depth = depth / mx.sum(depth)

    def project(hidden):
        # A single matrix of positions avoids a separate weight batch for every block.
        shape = hidden.shape
        out = mx.quantized_matmul(hidden.reshape(-1, 2048), *head, transpose=True, group_size=64, bits=6)
        return out.reshape(*shape[:-1], -1).astype(mx.float32)

    def logits(ab, x, dynamic, state):
        delta = ((x @ ab["A"].astype(mx.bfloat16)) @ ab["B"].astype(mx.bfloat16)).astype(mx.float32) * SCALE
        current = base[0] + dynamic[:, :, 256:384].astype(mx.float32)[:, :, channels]
        previous = base[1] + dynamic[:, :, 384:512].astype(mx.float32)[:, :, channels]
        updated = state[:, 1:].astype(mx.float32) + current[:, 1:]*delta[:, 1:] + previous[:, 1:]*delta[:, :-1]
        return project(mx.fast.rms_norm(updated.astype(mx.bfloat16), norm, 1e-6))

    def cross_entropy(full, teacher_ids, teacher_values, gold):
        teacher = mx.softmax(teacher_values, axis=-1)
        teacher_mean = mx.sum(teacher * mx.take_along_axis(full, teacher_ids, axis=-1), axis=-1)
        gold_score = mx.take_along_axis(full, gold[:, :, None], axis=-1)[:, :, 0]
        nll = mx.logsumexp(full, axis=-1) - .85*teacher_mean - .15*gold_score
        return mx.mean(mx.sum(nll*depth, axis=-1))

    def loss(ab, x, dynamic, state, teacher_ids, teacher_values, gold):
        return cross_entropy(logits(ab, x, dynamic, state), teacher_ids, teacher_values, gold)

    return norm, project, logits, cross_entropy, loss


def native_metrics(data):
    ids = data["ids"]
    assert np.isfinite(data["unary"]).all() and np.max(ids) < 248320
    first = np.take_along_axis(ids, np.argmax(data["unary"], axis=-1)[:, :, None], axis=-1)[:, :, 0]
    gold = data["tokens"][:, 1:]
    target = data["teacher"]["ids"][:, :, 0]
    prefix = (first == gold).cumprod(axis=1).sum(axis=1)
    return {"blocks": len(data), "gold_in_top16": float(np.any(ids == gold[:, :, None], axis=-1).mean()),
            "teacher1_in_top16": float(np.any(ids == target[:, :, None], axis=-1).mean()),
            "unary_top1_gold": float(np.mean(first == gold)), "unary_correct_prefix": float(prefix.mean()),
            "target1_gold": float(np.mean(target == gold))}


def parity(data, norm, project):
    b = data[:8]
    normed = mx.array(b["normalized"].copy()).view(mx.bfloat16)[:, 1:]
    state = device_batch(b)[2][:, 1:]
    inferred = mx.fast.rms_norm(state, norm, 1e-6)
    scores = project(inferred)
    rms_error = float((mx.linalg.norm((inferred-normed).astype(mx.float32)) /
                       mx.linalg.norm(normed.astype(mx.float32))).item())
    native = b["ids"]
    best = np.asarray(mx.argmax(scores, -1))
    overlap = np.any(native == best[:, :, None], axis=-1).mean()
    top = np.asarray(mx.argpartition(-scores, 15, axis=-1)[:, :, :16])
    common = np.any(top[:, :, :, None] == native[:, :, None, :], axis=-1).mean()
    out = {"normalized_relative_error": rms_error, "mlx_best_inside_native_top16": float(overlap),
           "top16_overlap": float(common), **native_metrics(b)}
    print("parity", out, flush=True)
    if not (rms_error < .08 and overlap > .90 and common > .80):
        raise ValueError("Native and MLX activations or head candidate IDs disagree")
    return out


def train(root, smoke, output, epochs):
    started = time.monotonic()
    assert mx.default_device().type == mx.gpu
    train_data, _ = records(root, root / "stock-blocks", "train", first_window=smoke)
    norm, project, logits, cross_entropy, loss = make_model(root)
    agreement = parity(train_data, norm, project)
    if smoke:
        return
    validation, names = records(root, root / "stock-blocks", "validation")
    rng = np.random.default_rng(260812)
    params = {"A": mx.array(rng.normal(0, .0128, (6144, 8)).astype("float32")),
              "B": mx.zeros((8, 2048), dtype=mx.float32)}
    assert sum(v.size for v in params.values()) == 65536
    adam = optim.AdamW(learning_rate=.00065, weight_decay=.005)
    gradient = mx.value_and_grad(loss)
    batch = 8
    history = []
    def evaluate():
        per_task = {}
        for name in np.unique(names):
            subset = validation[names == name]
            totals = np.zeros(3)
            for i in range(0, len(subset), batch):
                part = subset[i:i+batch]
                inputs = device_batch(part)
                full = logits(params, *inputs[:3])
                ce = cross_entropy(full, *inputs[3:])
                best = mx.argmax(full, axis=-1)
                mx.eval(ce, best)
                correct = np.asarray(best) == part["tokens"][:,1:]
                totals += len(part)*np.array([ce.item(),correct.mean(),correct.cumprod(axis=1).sum(axis=1).mean()])
            per_task[name] = dict(zip(("loss", "unary_gold", "correct_prefix"), (totals/len(subset)).tolist()))
        return {"per_task":per_task, "macro_loss":float(np.mean([t["loss"] for t in per_task.values()]))}

    def snapshot(epoch, seen_loss):
        val = evaluate()
        f = output / "checkpoints" / f"epoch-{epoch}.npz"
        np.savez(f, A=np.asarray(params["A"]), B=np.asarray(params["B"]), scale=SCALE)
        history.append({"epoch":epoch, "train_loss":seen_loss, "elapsed_s":time.monotonic()-started, **val})
        print("checkpoint", history[-1], flush=True)
        (output/"training.json").write_text(json.dumps({"adapter_parameters":65536,"rank":8,"scale":SCALE,
            "train_blocks":len(train_data),"validation_blocks":len(validation),"parity":agreement,
            "batch_blocks":batch,"learning_rate":.00065,"checkpoints":history}, indent=2)+"\n")

    snapshot(0, None)
    for epoch in range(1, epochs+1):
        shuffled = rng.permutation(len(train_data))
        losses = []
        for i in range(0, len(shuffled), batch):
            idx = shuffled[i:i+batch]
            value, grads = gradient(params, *device_batch(train_data[idx]))
            grads, _ = optim.clip_grad_norm(grads, 1.0)
            params = adam.apply_gradients(grads, params)
            mx.eval(params, adam.state, value)
            losses.append(float(value.item()))
            if len(losses) % 50 == 0:
                print("epoch", epoch, "step", len(losses), "loss", np.mean(losses[-50:]), flush=True)
        snapshot(epoch, float(np.mean(losses)))
    best = min(history[1:], key=lambda s:s["macro_loss"])
    (output/"selected-checkpoint.txt").write_text(str(output/"checkpoints"/f"epoch-{best['epoch']}.npz")+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--parity-only", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--epochs", type=int, default=2)
    args = parser.parse_args()
    output = args.output or args.root
    (output/"checkpoints").mkdir(parents=True, exist_ok=True)
    train(args.root, args.parity_only, output, args.epochs)
