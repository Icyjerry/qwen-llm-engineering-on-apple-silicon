#!/usr/bin/env python3
"""Replay a paired local Pi experiment using the installed stock Splash/oMLX runtime."""
import argparse
import hashlib
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HERE=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases",nargs="+",help="e.g. concept, packaging, beacon or leases")
    parser.add_argument("--output",type=Path,required=True,help="new directory for shareable results")
    parser.add_argument("--rounds",type=int,choices=(1,2,3),default=1)
    parser.add_argument("--minutes",type=int,default=30)
    parser.add_argument("--case-seconds",type=int,default=240)
    parser.add_argument("--warm",action="store_true",help="prime the static prefix before each measured trial")
    parser.add_argument("--candidate-tool",choices=("source","bench"),help="enable the requested tool only for the personal profile")
    parser.add_argument("--profile",choices=("study","daily"),default="study",help="frozen trial behavior or shipped everyday profile")
    parser.add_argument("--project",type=Path,default=HERE.parents[1],help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.minutes < 2 or args.case_seconds<10:parser.error("provide at least two minutes overall and ten seconds per case")
    project=args.project.resolve()
    if not (project/"pi-bench/run.py").is_file():parser.error("pi-bench/run.py is required next to pi-harness")
    if not (project/"pi-harness/pi-qwen").is_file():parser.error("missing pi-qwen launcher")
    if args.output.exists():parser.error("choose a new results directory")
    args.output=args.output.resolve();os.umask(0o077)
    shared=Path.home()/".local/state/pi-qwen";shared.mkdir(parents=True,exist_ok=True)
    with (shared/"replay.lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:parser.exit(2,"Another paired replay is active.\n")
        with tempfile.TemporaryDirectory(prefix="pi-qwen-replay-",dir=shared) as tmp:
            d=Path(tmp);assets=HERE/"lab"
            for item in assets.iterdir():
                if item.is_file():shutil.copy2(item,d/item.name)
            (d/"fixtures").mkdir();start=time.time();deadline=start+60*args.minutes
            (d/"window.json").write_text(json.dumps({"deadline":deadline,"start":start}))
            profile={"launcher":str(project/"pi-harness/pi-qwen"),"launcher_args":["--context-hints"] if args.profile=="study" else []}
            if args.candidate_tool:
                profile["launcher_args"].append({"source":"--repo-tools","bench":"--bench-tool"}[args.candidate_tool])
            candidate = "personal" if args.profile == "study" else "daily"
            (d/"variants.json").write_text(json.dumps({"stock":{},candidate:profile}))
            env={**os.environ,"PI_HARNESS_PROJECT":str(project),"PYTHONDONTWRITEBYTECODE":"1"}
            subprocess.run([sys.executable,"-B",str(d/"build_cases.py")],env=env,check=True)
            extras={"systems_cases.py":{"metalreduce","javagit"},"smoke_cases.py":{"toolcode","toolbench","loopprobe"},"math_cases.py":{"matha","mathb"},
                    "go_source_case.py":{"goread"},"context_edge.py":{"contextedge"},"short_chat.py":{"shortchat"},
                    "notes_rescue.py":{"notesguided","notesbare"}}
            for builder, caseset in extras.items():
                if caseset.intersection(args.cases):subprocess.run([sys.executable,"-B",str(d/builder)],env=env,check=True)
            source_status={}
            expected=json.loads((d/"public-fingerprints.json").read_text())
            for case in args.cases:
                if case in expected:
                    source_dir=d/"fixtures"/case/"starter"
                    source_status[case]=all((source_dir/name).is_file() and hashlib.sha256((source_dir/name).read_bytes()).hexdigest()==digest for name,digest in expected[case].items())
            for case in args.cases:
                if not case.isalnum() or not any((base/case/"prompt.txt").is_file() for base in (d/"fixtures",project/"pi-bench/cases")):
                    parser.error("unknown case: "+case)
            args.output.mkdir(parents=True)
            (args.output/"public-source-audit.json").write_text(json.dumps(source_status,indent=2))
            (args.output/"protocol.json").write_text(json.dumps({"profile":args.profile,"candidate_tool":args.candidate_tool,
                "rounds":args.rounds,"cases":args.cases,"warm":args.warm,"case_seconds":args.case_seconds},indent=2))
            with (d/"service-output.log").open("w") as out:
                server=subprocess.Popen([sys.executable,"-B","-u",str(d/"service.py")],env=env,stdout=out,stderr=subprocess.STDOUT)
                try:
                    for _ in range(95):
                        if (d/"endpoint.json").exists():break
                        if server.poll() is not None:raise RuntimeError("Isolated oMLX did not start. Check installed Splash, model, draft and High/64K settings.")
                        time.sleep(1)
                    else:raise RuntimeError("Isolated oMLX startup timed out")
                    for rnd in range(1,args.rounds+1):
                        group = ("warm" if candidate == "personal" else "warmdaily") if args.warm else ("main" if candidate == "personal" else "deploy")
                        name = group + str(rnd)
                        cases=args.cases if rnd%2 else list(reversed(args.cases))
                        for case in cases:
                            first_stock = bool((rnd + args.cases.index(case)) % 2)
                            if candidate == "daily":
                                first_stock = not first_stock
                            order = ["stock", candidate] if first_stock else [candidate, "stock"]
                            for variant in order:
                                if time.time()+15>=deadline:raise TimeoutError("Replay reached its time budget")
                                subprocess.run([sys.executable,"-B","-u",str(d/"trial.py"),name,variant,case,"--limit",str(args.case_seconds)],env=env,check=True)
                finally:
                    (d/"stop").touch()
                    try:server.wait(timeout=35)
                    except subprocess.TimeoutExpired:server.terminate();server.wait(timeout=10)
                    if list((d/"trials").glob("*/result.json")):
                        subprocess.run([sys.executable,"-B",str(d/"runtime_proof.py")],env=env,check=True)
                        subprocess.run([sys.executable,"-B",str(project/"pi-harness/evaluation/summarize.py"),str(d/"trials"),str(args.output)],check=True)
    print("Paired replay results:",args.output)


if __name__=="__main__":
    try:main()
    except (OSError,RuntimeError,TimeoutError,subprocess.SubprocessError) as e:raise SystemExit(str(e))
