"""Merge a trained Pi adapter into private Splash drafts and select the blend on held-out Pi histories."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

import numpy as np

from draft_pi_lora import native_metrics, records


def digest(path, offset=0, count=None):
    h = hashlib.sha256()
    with path.open("rb") as f:
        f.seek(offset)
        remaining = path.stat().st_size-offset if count is None else count
        while remaining:
            chunk = f.read(min(4 << 20, remaining))
            if not chunk:
                raise ValueError("short file")
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()


def pack(root, strength, checkpoint=None, label=None, projection="layers.4.mlp.down_proj.weight"):
    sys.path.insert(0, str(Path(os.environ["SPLASH_CHECKOUT"]).resolve()))
    from install import assembly

    stock_assembly = Path((root/"stock-assembly.txt").read_text().strip())
    record = json.loads((stock_assembly/"model.json").read_text())
    origin = stock_assembly / "draft"
    src = origin/"model.safetensors"
    if checkpoint is None:
        checkpoint = Path((root/"selected-checkpoint.txt").read_text().strip())
    weights = np.load(checkpoint)
    a, b = weights["A"], weights["B"]
    expected = {"layers.4.mlp.down_proj.weight": (2048, 6144),
                "candidate_selector.hidden_projection.weight": (256, 2048)}[projection]
    outputs, inputs = expected
    assert a.shape == (inputs, 8) and b.shape == (8, outputs) and np.any(b)
    variant = root/f"draft-{checkpoint.stem}-x{strength:g}"
    variant.mkdir(mode=0o700, exist_ok=True)
    tmp, dest = variant/"building.safetensors", variant/src.name
    with src.open("rb") as f:
        n, = struct.unpack("<Q", f.read(8))
        meta = json.loads(f.read(n))[projection]
    assert meta["dtype"] == "BF16" and tuple(meta["shape"]) == expected
    start, end = [8+n+x for x in meta["data_offsets"]]
    report = variant/"merge.json"
    if not dest.exists():
        subprocess.run(["/bin/cp", "-c", src, tmp], check=True)
        arr = np.memmap(tmp, mode="r+", dtype="<u2", offset=start, shape=expected)
        changed, max_abs = 0, 0.
        for i in range(0, outputs, 128):
            part = arr[i:i+128]
            before = (part.astype(np.uint32) << 16).view(np.float32)
            delta = ((a @ b[:, i:i+128]).T * float(weights["scale"])*strength)
            assert np.isfinite(delta).all()
            max_abs = max(max_abs, float(np.max(np.abs(delta))))
            bits = (before + delta).view(np.uint32)
            after = ((bits + 0x7fff + ((bits >> 16)&1)) >> 16).astype(np.uint16)
            changed += np.count_nonzero(part != after)
            part[:] = after
        arr.flush()
        del arr
        assert changed > 0 and src.stat().st_size == tmp.stat().st_size
        outside = [(0,start),(end,src.stat().st_size-end)]
        assert all(digest(src,off,count)==digest(tmp,off,count) for off,count in outside)
        private_hash, original_hash = digest(tmp), digest(src)
        assert private_hash != original_hash
        report.write_text(json.dumps({"checkpoint":str(checkpoint),"checkpoint_sha256":digest(checkpoint),
            "projection":projection,"strength":strength,"changed_bf16_entries":int(changed),"total_tensor_entries":outputs*inputs,
            "max_abs_delta":max_abs,"variant_sha256":private_hash,"stock_sha256":original_hash,
            "outside_tensor_byte_identical":True},indent=2)+"\n")
        tmp.replace(dest)
    assert json.loads(report.read_text())["checkpoint_sha256"] == digest(checkpoint)
    config = variant/"config.json"
    if not config.exists():
        config.symlink_to(origin/"config.json")
    record["sources"]["draft"] = {"repo":str(variant),"revision":None}
    sources = {k:Path(v["path"]) for k,v in record["files"].items()}
    for key in ("draft/config.json","draft/model.safetensors"):
        sources[key] = variant/Path(key).name
        record["files"][key] = assembly.file_record(sources[key])
    built = assembly.build(root/"assemblies", record, sources)
    official = json.loads((stock_assembly/"model.json").read_text())
    resolved = json.loads((built/"model.json").read_text())
    assert resolved["sources"]["target"] == official["sources"]["target"]
    assert all(resolved["files"][k] == v for k,v in official["files"].items() if not k.startswith("draft/"))
    (root/f"assembly-{label or f'x{strength:g}'}.txt").write_text(str(built)+"\n")
    print(variant.name, "ready", flush=True)
    return built


def select(root):
    stock, names = records(root, root/"stock-blocks", "validation")
    scores = {}
    def evaluate(arm, data):
        for col in ("position","tokens","teacher"):
            assert np.array_equal(stock[col],data[col]), f"target replay mismatch in {col}"
        each = {n:native_metrics(data[names==n]) for n in np.unique(names)}
        macro = {k:float(np.mean([m[k] for m in each.values()])) for k in
                 ("gold_in_top16","teacher1_in_top16","unary_top1_gold","unary_correct_prefix")}
        scores[arm] = {"tasks":each, "macro":macro, "blocks":len(data),
                       "different_top16_sets":int((np.sort(stock["ids"],axis=-1)!=np.sort(data["ids"],axis=-1)).any(axis=-1).sum())}
    # A prefix of correct early guesses matters most to speculative decoding. The two
    # task means have equal weight. A smaller blend wins an exact tie.
    def rank(a):
        return tuple(scores[a]["macro"][k] for k in ("unary_correct_prefix","teacher1_in_top16","gold_in_top16"))
    assemblies = {a:(root/f"assembly-x{a}.txt") for a in ("0.5","1")}
    evaluate("stock", stock)
    for a in assemblies:
        evaluate(a, records(root,root/f"native-x{a}","validation")[0])
    best = max(assemblies, key=rank)
    extended = root/"extended"
    if extended.is_dir():
        from draft_pi_data import collect
        extra = Path((extended/"selected-checkpoint.txt").read_text().strip())
        first = Path((root/"selected-checkpoint.txt").read_text().strip())
        if extra.name != first.name:
            # Hold the blend constant when testing the additional epochs.
            new = pack(root, float(best), extra, "extended")
            folder = root/"native-extended"
            collect(root, new, folder, "validation")
            evaluate("extended", records(root,folder,"validation")[0])
            assemblies["extended"] = root/"assembly-extended.txt"
            best = max(assemblies, key=rank)
    assert scores[best]["different_top16_sets"] > 0
    (root/"native-validation.json").write_text(json.dumps({"chosen":best,"scores":scores},indent=2)+"\n")
    (root/"candidate-assembly.txt").write_text(assemblies[best].read_text())
    print("validated", best, scores[best]["macro"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--select",action="store_true")
    args = parser.parse_args()
    if args.select:
        select(args.root)
    else:
        for strength in (.5,1.):
            pack(args.root,strength)
