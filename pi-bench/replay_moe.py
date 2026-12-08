"""Replay the public 640 MoE routes against stock and the 3–4-row shader, in ABBA order."""
import argparse
import csv
import os
import subprocess
import sys
import tempfile
from array import array
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkout", type=Path, help="patched Splash 1.7.8 checkout with gguf-moe-benchmark and splash.metallib built")
    p.add_argument("--csv", type=Path, help="new file for the individual block timings")
    args = p.parse_args()
    build = args.checkout.resolve() / "build"
    cmd = [build / "engine-tests/gguf-moe-benchmark", build / "splash.metallib",
           "partitions", "35b", "5", "af4g64", "af4g64", "af8g128"]
    if args.csv and args.csv.exists():
        p.error("choose a new output CSV")
    timings = []
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        for arm in ("reference", "candidate"):
            subprocess.run([sys.executable, str(HERE / "moe34_source.py"), str(work / (arm + ".metal")),
                            "--checkout", str(args.checkout), *(["--stock"] if arm == "reference" else [])], check=True)
        for turn, arm in enumerate(("reference", "candidate", "candidate", "reference"), 1):
            env = dict(os.environ, SPLASH_M3_GATE_UP_SOURCE=str(work / (arm + ".metal")),
                       SPLASH_M3_ROUTE_TRACE=str(HERE.parent / "data/moe-routes.txt"),
                       SPLASH_M3_REPLAY_OUTPUT=str(work / (arm + ".bf16")))
            output = subprocess.run(cmd, env=env, check=True, stdout=subprocess.PIPE, text=True).stdout
            rows = [line.split() for line in output.splitlines() if line.startswith("step_layers ")]
            if [int(row[1]) for row in rows] != list(range(16, 641, 16)):
                raise ValueError("Expected one complete 640-layer replay")
            timings.extend((turn, arm, row[1], row[3]) for row in rows)
            print(f"{turn} {arm}: {sum(float(row[3]) for row in rows)/len(rows):.4f} ms/layer")
        a, b = (array("H", (work / (arm + ".bf16")).read_bytes()) for arm in ("reference", "candidate"))
        print(f"{sum(x != y for x, y in zip(a, b, strict=True))} differing BF16 values out of {len(a)}")
    if args.csv:
        args.csv.parent.mkdir(exist_ok=True, parents=True)
        with args.csv.open("x", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(("run", "variant", "layers_completed", "gpu_ms_per_layer"))
            writer.writerows(timings)


if __name__ == "__main__":
    main()
