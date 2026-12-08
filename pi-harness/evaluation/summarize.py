#!/usr/bin/env python3
"""Export shareable metrics from this study. Never copy prompts, paths, tool arguments, or model output."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from compare import compare


def read(path):
    return json.loads(path.read_text())


def export(trials):
    rows = []
    for result in sorted(trials.glob("*/result.json")):
        r = read(result)
        measured = [v for v in r["engine"] if v["output"]>1 and v["tps"]>0]
        wall = r["wall_s"]
        row = {k:r[k] for k in ("case","variant","passed","attempts","wall_s","load_s","tokens","tool_calls","turns",
                                 "input0","input_max","ttft0","length_stops","all_high","aligned","cli_exit")}
        row.update(round=r["label"], decode_tokens=sum(v["output"]-1 for v in measured),
                   decode_s=sum((v["output"]-1)/v["tps"] for v in measured), tool_types=r["tool_names"],
                   checks=r["checks"], stalls=r.get("stalls",0), warmup_wall_s=r.get("warmup_wall_s"),
                   compactions=(r.get("session_audit") or {}).get("compactions",0))
        if not measured: row.pop("decode_s");row.pop("decode_tokens")
        rt=r.get("runtime",{})
        evfile=result.parent/"engine-startup.json"
        start=read(evfile) if evfile.is_file() else {}
        row["fixed_runtime"] = bool(rt.get("context")==65536 and rt.get("verify-rows")=="all" and start.get("startup_kv")=="int8"
                                and start.get("startup_all_rows") and start.get("startup_gpu_40") and start.get("draft_block")==8
                                and start.get("configured_lanes")==1
                                and rt.get("ac_power_mode")==2 and rt.get("weights")=="original" and bool(rt.get("draft_digest")))
        diag=result.parent/"diagnostics.jsonl"
        if diag.exists():
            ev=[json.loads(s) for s in diag.read_text().splitlines() if s]
            first=next((x for x in ev if x["e"]=="request"),None)
            first_text=next((x for x in ev if x["e"]=="first_text"),None)
            if first:
                row.update(tools_available=first["tool_count"],
                           wire_effort=first.get("effort"),first_text_s=round((first_text["t"]-first["t"])/1000,3) if first_text else None)
                row["instruction_roles"]=first.get("instruction_roles")
            row["observed_tool_seconds"] = sum(x["ms"] for x in ev if x["e"]=="tool")/1000
            row["tool_errors"] = sum(bool(x.get("error")) for x in ev if x["e"]=="tool")
        rows.append(row)
    return rows


def summarize(rows, candidate="personal"):
    x=compare(rows,"stock",candidate)
    accepted=[(j["both_pass_baseline_s"],j["both_pass_candidate_s"]) for j in x["by_case"].values() if j["both_pass"]]
    if len(accepted)>1:
        rng=random.Random(61703)
        sample=[]
        for _ in range(5000):
            ts=rng.choices(accepted,k=len(accepted));a=sum(v[0] for v in ts);b=sum(v[1] for v in ts)
            sample.append(100*(1-b/a))
        sample.sort()
        x["case_bootstrap_95_pct"]=[round(sample[int(len(sample)*q)],2) for q in (.025,.975)]
    for arm in ("stock",candidate):
        v=[r for r in rows if r["variant"]==arm]
        first_tokens=[r["ttft0"] for r in v if r["ttft0"] is not None]
        x["all_runs"][arm].update(first_pass=sum(r["passed"] and r["attempts"]==1 for r in v),
            tools=sum(r["tool_calls"] for r in v),requests=sum(r["turns"] for r in v),
            median_first_ttft=statistics.median(first_tokens) if first_tokens else None,
            timeouts=sum(r["cli_exit"]==124 for r in v),compactions=sum(r["compactions"] for r in v))
    return x


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("trials",type=Path);ap.add_argument("out",type=Path)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    runs=export(a.trials);(a.out/"runs.json").write_text(json.dumps({"runs":runs},ensure_ascii=False,indent=2)+"\n")
    report={}
    for key,rounds in {"primary":["main1","main2"],"third_round":["main3"],"extended":["extra1"],
                       "systems":["systems1"],"warm":["warm1","warm2","warm3"],"warm_daily":["warmdaily1","warmdaily2","warmdaily3"],"context_edge":["edge1"],"deployed":["deploy1","deploy2","deploy3"],
                       "daily_learning":["learning1"]}.items():
        candidate="daily" if key in ("deployed", "daily_learning", "warm_daily") else "personal"
        group=[r for r in runs if r["round"] in rounds and r["variant"] in ("stock",candidate)]
        if {r["variant"] for r in group}=={"stock",candidate}:
            report[key]=summarize(group,candidate)
    (a.out/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
