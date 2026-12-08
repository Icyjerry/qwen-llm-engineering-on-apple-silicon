"""Collect unforced 8-row trees from High Pi session prefixes and label their first missed branch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

import numpy as np


TREE = np.dtype([
    ("position", "<u4"), ("count", "<u4"), ("terminal", "<u4"), ("mask", "<u4"),
    ("lookup_size", "<u4"), ("accepted", "<u4"), ("verified", "<u4"), ("emitted", "<u4", 9),
    ("tokens", "<u4", 8), ("parents", "<u4", 8), ("teacher", "<u4", 8),
    ("lookup", "<u4", 15), ("rates", "<f4", (15, 4)), ("ids", "<u4", (7, 16)),
    ("unary", "<f4", (7, 16)), ("edges", "<f4", (7, 16, 16)),
    ("selector", "<u2", (7, 256)), ("hidden", "<u2", (7, 2048)),
])
STOPS = {248044, 248046}
from locations import splash_release


def metal_library():
    return splash_release() / "engine/splash.metallib"


def collect(corpus, study, assembly, destination, group):
    from run import api

    destination.mkdir(mode=0o700, exist_ok=True)
    for session in json.loads((corpus / "data/manifest.json").read_text()):
        if group != "all" and session["group"] != group:
            continue
        prefix = destination / session["name"]
        command = [study / "selector-trace", metal_library(), assembly, session["file"], prefix,
                   "--kv-format", "int8", "--state-format", "fp32", "--activations", "bf16", "--weights", "original"]
        history = np.memmap(session["file"], mode="r", dtype="<u4")
        for w in session["windows"]:
            assert hashlib.sha256(history[w["start"]:w["end"]].tobytes()).hexdigest() == w["sha256"]
            command.extend(["--window", f"{w['end']}:{w['rows']}"])
        if any(m["loaded"] for m in api("/admin/api/models")["models"]):
            raise RuntimeError("Another model is resident in oMLX")
        print("replaying", session["name"], flush=True)
        with prefix.with_suffix(".log").open("w") as log:
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True,
                           env=dict(os.environ, SPLASH_PI_SELECTOR_TRACE="1"))


def walk(tokens, parents, gold):
    parent = 0
    path = [0]
    for token in gold:
        child = np.flatnonzero((parents == parent) & (tokens == token))
        if not len(child):
            break
        assert len(child) == 1 and child[0] > parent
        parent = int(child[0])
        path.append(parent)
    return path


def windows(corpus, directory, group):
    for session in json.loads((corpus / "data/manifest.json").read_text()):
        if group != "all" and session["group"] != group:
            continue
        for w in session["windows"]:
            file = directory / f"{session['name']}-{w['end']}.trees"
            assert file.stat().st_size % TREE.itemsize == 0, file
            data = np.memmap(file, dtype=TREE, mode="r")
            assert data[0]["position"] == w["start"]
            yield session, w, data


def labeled_window(data, window):
    generated = np.concatenate([row["emitted"][:row["count"]] for row in data])
    offset = 0
    for row in data:
        position, size, terminal = (int(row[f]) for f in ("position", "count", "terminal"))
        assert position == window["start"] + offset and size == 1 + int(row["accepted"]) + terminal
        if position >= window["end"]:
            break
        future = generated[offset + 1:offset + 8]
        stop = next((i for i, tok in enumerate(future) if tok in STOPS), None)
        assert len(future) == 7 or stop is not None
        gold = future[:stop] if stop is not None else future
        path = walk(row["tokens"], row["parents"], gold)
        n = int(row["verified"])
        assert row["parents"][0] == 65535 and np.all(row["parents"][1:n] < np.arange(1, n))
        assert row["tokens"][0] == generated[offset]
        assert sum(1 << node for node in path) == row["mask"] and len(path) - 1 == row["accepted"]
        next_ids = generated[offset + 1:offset + 1 + len(path)]
        assert np.array_equal(row["teacher"][path][:len(next_ids)], next_ids), (position, path)
        match = row["ids"][:len(gold)] == gold[:, None]
        candidates = np.where(match.any(1), match.argmax(1), -1)
        draft_prefix = int((candidates >= 0).cumprod().sum())
        lookup_len = min(int(row["lookup_size"]), len(gold))
        lookup_prefix = int((row["lookup"][:lookup_len] == gold[:lookup_len]).cumprod().sum())
        ceiling = max(draft_prefix, lookup_prefix)
        assert ceiling >= len(path) - 1
        yield row, gold, path, candidates, ceiling
        offset += size


def label(corpus, study, directory):
    stats = {}
    with (study / "labels.jsonl").open("w") as output:
        for session, w, data in windows(corpus, directory, "all"):
            case = session["case"]
            metric = stats.setdefault(case, dict(group=session["group"], cycles=0, tokens=0, ceiling=0,
                                                   opportunities=0, leaf_misses=0, missing_with_siblings=0,
                                                   first_choice_already_correct=0, rank_known=0, lookup_only=0,
                                                   first_miss_depth=[0] * 7, windows=0))
            metric["windows"] += 1
            for row, gold, path, candidates, ceiling in labeled_window(data, w):
                accepted = len(path) - 1
                possible = ceiling > accepted
                metric["cycles"] += 1
                metric["tokens"] += len(path)
                metric["ceiling"] += ceiling + 1
                metric["opportunities"] += int(possible)
                rank, leaf = None, None
                if possible:
                    metric["first_miss_depth"][accepted] += 1
                    leaf = not bool(np.any(row["parents"][:int(row["verified"])] == path[-1]))
                    metric["leaf_misses" if leaf else "missing_with_siblings"] += 1
                    parent = int(candidates[accepted-1]) if accepted else 0
                    correct = int(candidates[accepted])
                    if correct >= 0 and parent >= 0:
                        scores = row["unary"][accepted] + row["edges"][accepted, parent]
                        rank = int(np.where(np.argsort(-scores, kind="stable") == correct)[0][0]) + 1
                        metric["rank_known"] += 1
                        metric["first_choice_already_correct"] += int(rank == 1)
                    else:
                        metric["lookup_only"] += 1
                record = dict(session=session["name"], case=case, group=session["group"], kind=w["kind"],
                              start=w["start"], position=int(row["position"]), tokens=row["tokens"].tolist(),
                              parents=row["parents"].tolist(), verified=int(row["verified"]),
                              teacher_next=row["teacher"].tolist(), accepted_path=path,
                              gold=gold.tolist(), candidate_indices=candidates.tolist(), ceiling=ceiling+1,
                              first_missing_token=int(gold[accepted]) if accepted < len(gold) else None,
                              first_missing_depth=accepted+1 if accepted < len(gold) else None,
                              recoverable=possible, first_missing_rank=rank, parent_had_no_child=leaf)
                output.write(json.dumps(record, separators=(",", ":")) + "\n")
    (study / "opportunity.json").write_text(json.dumps(stats, indent=2) + "\n")
    for case, m in stats.items():
        print(case, m["cycles"], m["opportunities"], m["tokens"]/m["cycles"], m["ceiling"]/m["cycles"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["collect", "label"])
    parser.add_argument("corpus", type=Path)
    parser.add_argument("study", type=Path)
    parser.add_argument("--assembly", type=Path)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--group", default="all", choices=["all", "train", "validation"])
    args = parser.parse_args()
    directory = args.destination or args.study / "stock"
    if args.mode == "collect":
        collect(args.corpus, args.study, args.assembly or Path((args.corpus/"stock-assembly.txt").read_text().strip()),
                directory, args.group)
    else:
        label(args.corpus, args.study, directory)
