"""Recalculate published results and rerun both judges on the four repair artifacts."""
import csv
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIG = ROOT / "blog/figures"
DATA = ROOT / "data"
RESULTS = ROOT / "pi-harness/evaluation/results"
sys.path.insert(0, str(RESULTS.parent))
from summarize import summarize
from compare import brief, compare, read_rows


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def inference():
    with (FIG / "short-runs.csv").open(newline="") as stream:
        requests = list(csv.DictReader(stream))
    rates = {(r["case"], r["profile"]): float(r["decode_tps"]) for r in requests if r["seed"] == "42"}
    for case in ("zh", "en", "code"):
        print(f"{case:4} MTP {rates[case, 'omlx_mtp']:6.2f}  DFlash2 {rates[case, 'omlx_dflash2']:6.2f} tokens/s")
    audit = read(FIG / "inference-audit.json")
    ref = audit["pi_reference"]
    print("Two accepted Pi tasks:", round(sum(r["pi_tokens"] for r in ref) / sum(r["wall_s"] for r in ref), 2), "Pi tokens/s")
    for arm in ("reference", "candidate"):
        with (DATA / "moe-layer-times.csv").open(newline="") as stream:
            times = [float(r["gpu_ms_per_layer"]) for r in csv.DictReader(stream) if r["variant"] == arm]
        print(f"MoE {arm}: {len(times)} block timings, {statistics.mean(times):.4f} ms/layer")
    with (DATA / "moe-routes.txt").open() as routes:
        tiles = []
        for line in routes:
            _, rows, distinct, *expert_ids = map(int, line.split())
            counts = Counter(expert_ids)
            if len(expert_ids) != rows * 8 or distinct != len(counts) or not counts:
                raise ValueError("Malformed expert routes")
            tiles.extend(counts.values())
    numeric = read(DATA / "moe-numerics.json")
    if (tiles.count(3), tiles.count(4)) != (numeric["three_row_tiles"], numeric["four_row_tiles"]):
        raise ValueError("MoE tile counts disagree")
    print(f"Three/four-row expert tiles: {(tiles.count(3) + tiles.count(4)) / len(tiles):.2%} of {len(tiles):,}")
    opportunities = audit["training_tree_opportunities_by_task"].values()
    print("Training cycles / recoverable / last node unexpanded:", *(sum(r[k] for r in opportunities)
          for k in ("cycles", "recoverable", "unexpanded_last_node")))
    subprocess.run([sys.executable, "-B", str(FIG / "check_oracle.py")], check=True)
    for path, arm in ((DATA / "lora-pi-runs.csv", "lora"), (ROOT / "blog/qwen4-pi-runs.csv", "rerank")):
        print(brief(compare(read_rows(path), "stock", arm)))


def harness():
    rows = read(RESULTS / "runs.json")["runs"]
    reported = read(RESULTS / "summary.json")
    for key, rounds, arm in (("primary", {"main1", "main2"}, "personal"), ("deployed", {"deploy1"}, "daily")):
        group = [r for r in rows if r["round"] in rounds and r["variant"] in ("stock", arm)]
        result = summarize(group, arm)
        if result != reported[key]:
            raise ValueError(f"Per-task results differ from the published {key} summary")
        print(brief(result))
    judge = (ROOT / "pi-bench/cases/ledger/acceptance.py").read_text()
    for run in read(RESULTS / "recovery.json")["same_and_fresh_repair"]:
        name = f"{run['round']}-{run['arm']}"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "ledger"
            shutil.copytree(DATA / "repair-artifacts" / name, work)
            checks = []
            for args in (["-m", "unittest", "discover"], ["-c", judge]):
                result = subprocess.run([sys.executable, "-B", *args], cwd=work, capture_output=True, text=True, timeout=20)
                checks.append(result.returncode == 0)
            if checks != run["final"]:
                raise ValueError(f"{name}: expected {run['final']}, got {checks}")
            print(f"{name}: project={checks[0]}, independent={checks[1]}, recorded agent time={run['elapsed_s']:.1f} s")


if __name__ == "__main__":
    inference()
    harness()
