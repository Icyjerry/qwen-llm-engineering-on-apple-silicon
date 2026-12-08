"""Freeze the better fixed-state policy and time unforced, counterbalanced native Pi prefixes."""
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

from run import api
from selector_replay import metal_library

corpus, study = map(Path, sys.argv[1:])
fixed = json.loads((study/"fixed-validation.json").read_text())
pick = max(("moves2", "moves3"), key=lambda k: (fixed[k]["macro"],
           min(v["ratio"] for v in fixed[k]["cases"].values()), -int(k[-1])))
source = study/(pick+".metal")
digest = hashlib.sha256(source.read_bytes()).hexdigest()
freeze = dict(pick=pick, sha256=digest, macro=fixed[pick]["macro"], order=["stock", pick, pick, "stock"])
(study/"frozen.json").write_text(json.dumps(freeze, indent=2)+"\n")
model = (corpus/"stock-assembly.txt").read_text().strip()
sessions = [s for s in json.loads((corpus/"data/manifest.json").read_text()) if s["group"] == "validation"]
records = []
seen = defaultdict(list)
for turn, arm in enumerate(freeze["order"]):
    ordered = sessions if turn < 2 else list(reversed(sessions))
    for session in ordered:
        case = session["case"]
        if any(m["loaded"] for m in api("/admin/api/models")["models"]):
            raise RuntimeError("A separate model is resident in oMLX")
        base = study / f"native-{turn}-{case}"
        win = session["windows"] if turn < 2 else list(reversed(session["windows"]))
        command = [study/"bench", metal_library(), model, session["file"], base, "--kv-format", "int8",
                   "--state-format", "fp32", "--activations", "bf16", "--weights", "original"]
        for w in win:
            command.extend(["--window", f"{w['end']}:{w['rows']}"])
        env = dict(os.environ, SPLASH_PI_SELECTOR_TRACE="1", SPLASH_PI_FAST="1")
        env.pop("SPLASH_PI_BRANCH_SOURCE", None)
        if arm != "stock":
            assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
            env["SPLASH_PI_BRANCH_SOURCE"] = str(source)
        print("starting", turn+1, arm, case, flush=True)
        with base.with_suffix(".log").open("w") as log:
            subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
        log = base.with_suffix(".log").read_text()
        assert ("Pi branch selector: " in log) == (arm != "stock")
        rows = [line.split()[1:] for line in log.splitlines() if line.startswith("BENCH ")]
        assert len(rows) == len(win)
        for w, values in zip(win, rows):
            start, end, tokens, cycles, accepted, short = map(int, values[:6])
            pref, decode = map(float, values[6:8])
            first_tokens, first_seconds = int(values[8]), float(values[9])
            assert (start, end) == (w["start"], w["end"]) and decode > first_seconds > 0
            assert 0 <= tokens - accepted - cycles <= 1
            ids = np.fromfile(f"{base}-{end}.u32", dtype="<u4")
            assert len(ids) == tokens
            seen[(case, start)].append((arm, ids))
            records.append(dict(arm=arm, turn=turn+1, case=case, kind=w["kind"], start=start, end=end,
                                tokens=tokens, cycles=cycles, accepted=accepted, short_cycles=short,
                                prefill=pref, seconds=decode, first_tokens=first_tokens, first_seconds=first_seconds))
        print("finished", turn+1, arm, case, sum(int(r[2]) for r in rows), "tokens", flush=True)
        (study/"live-rows.json").write_text(json.dumps(records, indent=2)+"\n")

def summary(rows):
    def total(k): return sum(r[k] for r in rows)
    tokens, cycles, sec = total("tokens"), total("cycles"), total("seconds")
    return dict(windows=len(rows), tokens=tokens, cycles=cycles, decode_seconds=sec, full_tps=tokens/sec,
                steady_tps=(tokens-total("first_tokens"))/(sec-total("first_seconds")),
                per_cycle=(cycles+total("accepted"))/cycles, ms_per_cycle=1000*sec/cycles,
                short_cycles=total("short_cycles"))

report = {"frozen":freeze, "by_group":{}}
for key in ["all", *[s["case"] for s in sessions], *sorted({r["kind"] for r in records})]:
    group = [r for r in records if key in ("all",r["case"],r["kind"])]
    by_arm = {a:summary([r for r in group if r["arm"]==a]) for a in ("stock",pick)}
    by_arm["relative"] = {k:by_arm[pick][k]/by_arm["stock"][k] for k in
                          ("full_tps","steady_tps","per_cycle","ms_per_cycle")}
    report["by_group"][key] = by_arm
report["prefixes"] = {}
for (case, start), streams in seen.items():
    def common(a,b):
        n = min(len(a),len(b))
        mismatches = np.flatnonzero(a[:n]!=b[:n])
        return int(mismatches[0]) if len(mismatches) else n
    (_,a),(_,b),(_,b2),(_,a2) = streams
    group = [r for r in records if r["case"]==case and r["start"]==start]
    metrics = {arm:summary([r for r in group if r["arm"]==arm]) for arm in ("stock",pick)}
    report["prefixes"][f"{case}-{start}"] = dict(
        common_stock_trial=common(a,b), comparable_length=min(len(a),len(b)),
        repeated_stock_identical=np.array_equal(a,a2), repeated_trial_identical=np.array_equal(b,b2),
        steady_speed_ratio=metrics[pick]["steady_tps"]/metrics["stock"]["steady_tps"])
(study/"native.json").write_text(json.dumps(report, indent=2)+"\n")
print(json.dumps(report["by_group"]["all"]), flush=True)
