"""Prepare and replay assistant spans from completed local Pi sessions on the frozen oQ4e."""
import argparse
from array import array
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys


def prepare(root, base, tokenizer_dir):
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(tokenizer_dir, local_files_only=True)
    design = json.loads((root / "design.json").read_text())
    history = [json.loads(line) for line in (base / "results.jsonl").read_text().splitlines()]
    header = tokenizer.encode("<|im_start|>assistant\n<think>", add_special_tokens=False)
    end_think = tokenizer.convert_tokens_to_ids("</think>")
    end_turn = tokenizer.convert_tokens_to_ids("<|im_end|>")
    manifest, seen = [], set()
    for group in ("train", "validation"):
        for case, label in design[group]:
            assert case not in design["untouched_pi_tests"]
            run = next(r for r in history if r["case"] == case and r["label"] == label)
            assert run["all_high"] and run["aligned"] and run["runtime"]["verify-rows"] == "all" and all(run["checks"])
            source = Path(run["run_dir"])
            name = f"{case}-{label}"
            payload = root / "capture" / (name + ".json")
            if not payload.exists():
                session = payload.with_suffix(".session.jsonl")
                entries = (source / "session.jsonl").read_text().splitlines()
                header_record = json.loads(entries[0])
                if not Path(header_record["cwd"]).is_dir():
                    header_record["cwd"] = str(source / "work")
                    entries[0] = json.dumps(header_record)
                session.write_text("\n".join(entries) + "\n")
                try:
                    subprocess.run(["pi", "-e", str(Path(__file__).with_name("capture-history.ts")), "-p", "--session", str(session),
                                    "--model", "omlx/Qwen4-35B-A3B-oQ4e-Splash", "--thinking", "high", "PI_CAPTURE_END"],
                                   cwd=source / "work", env=dict(os.environ, PI_LORA_HISTORY=str(payload),
                                   PI_OFFLINE="1", PI_TELEMETRY="0"), stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=60, check=True)
                finally:
                    session.unlink(missing_ok=True)
            body = json.loads(payload.read_text())
            messages = body["messages"]
            assert messages[-1]["role"] == "user" and "PI_CAPTURE_END" in str(messages[-1]["content"])
            messages.pop()
            for message in messages:
                for call in message.get("tool_calls", []):
                    f = call["function"]
                    if isinstance(f["arguments"], str):
                        f["arguments"] = json.loads(f["arguments"] or "{}")
            ids = tokenizer.apply_chat_template(messages, tools=body["tools"], enable_thinking=True,
                reasoning_effort="high", preserve_thinking=True, tokenize=True, return_dict=False)
            if hasattr(ids, "get"):
                ids = ids["input_ids"]
            path = root / "data" / (name + ".u32")
            with path.open("wb") as f:
                array("I", ids).tofile(f)
            path.chmod(0o600)
            ranges = {"thinking": [], "answer_or_tool": []}
            for at, token in enumerate(ids):
                if token != header[-1] or ids[at-len(header)+1:at+1] != header:
                    continue
                end = ids.index(end_turn, at+1)
                stop = ids.index(end_think, at+1, end) if end_think in ids[at+1:end] else end
                for kind, left, right in (("thinking", at+1, stop), ("answer_or_tool", stop+1, end)):
                    if right-left >= 97 and right < 65536:
                        ranges[kind].append((left, right))
            rng = random.Random("pi-oQ4e-v1-" + name)
            windows = []
            for kind, spans in ranges.items():
                rng.shuffle(spans)
                used = 0
                for lo, hi in spans:
                    count = min(512 if group == "train" else 384, (hi-lo-1)//8*8)
                    start = rng.randrange(lo, hi-count)
                    digest = hashlib.sha256(array("I", ids[start:start+count]).tobytes()).hexdigest()
                    if digest in seen:
                        continue
                    seen.add(digest)
                    windows.append({"start": start, "end": start+count, "rows": count, "kind": kind, "sha256": digest})
                    used += 1
                    if used == (3 if group == "train" else 2):
                        break
            assert windows
            manifest.append({"group": group, "case": case, "label": label, "name": name, "session": str(source / "session.jsonl"),
                             "trajectory_tokens": len(ids), "file": str(path), "windows": sorted(windows, key=lambda w:w["end"])})
    (root / "data/manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for group in ("train","validation"):
        rows = [w for s in manifest if s["group"] == group for w in s["windows"]]
        print(group, len(rows), "windows", sum(w["rows"] for w in rows), "archived token positions", flush=True)


def collect(root, assembly, destination, group):
    from run import api
    from locations import splash_release
    binary = Path(os.environ["SPLASH_CHECKOUT"]) / "build/engine-tests/teacher-logits"
    metal = splash_release() / "engine/splash.metallib"
    destination.mkdir(mode=0o700, exist_ok=True)
    for s in json.loads((root / "data/manifest.json").read_text()):
        if group != "all" and s["group"] != group:
            continue
        name = s["name"]
        assert not any(m["loaded"] for m in api("/admin/api/models")["models"]), "oMLX has a resident model"
        flags = [item for w in s["windows"] for item in ("--window", f"{w['end']}:{w['rows']}")]
        cmd = [binary, metal, assembly, s["file"], destination / name, "--kv-format", "int8", "--state-format", "fp32",
               "--activations", "bf16", "--weights", "original", *flags]
        with (destination / (name+".log")).open("w") as f:
            result = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT,
                                    env=dict(os.environ, SPLASH_PI_TRAIN_ROWS="1"))
        if result.returncode:
            raise RuntimeError((destination / (name+".log")).read_text()[-1100:])
        print(name, len(flags)//2, "captured", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--assembly", type=Path)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--group", default="all", choices=("train","validation","all"))
    parser.add_argument("--history", type=Path, help="directory with your own results.jsonl")
    parser.add_argument("--tokenizer", type=Path, help="local Qwen4 tokenizer with its chat template")
    args = parser.parse_args()
    if args.assembly:
        if not args.destination:
            parser.error("--assembly requires --destination")
        collect(args.root, args.assembly, args.destination, args.group)
    else:
        assert sys.byteorder == "little" and array("I").itemsize == 4
        if not args.history or not args.tokenizer:
            parser.error("preparation requires --history and --tokenizer")
        for name in ("data", "capture"):
            (args.root / name).mkdir(parents=True, exist_ok=True, mode=0o700)
        prepare(args.root, args.history, args.tokenizer)
