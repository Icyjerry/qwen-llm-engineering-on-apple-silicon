#!/usr/bin/env python3
"""Compare two configurations on identifiable, paired benchmark repetitions."""
import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".csv":
            return list(csv.DictReader(stream))
        if path.suffix.lower() in {".jsonl", ".ndjson"}:
            return [json.loads(line) for line in stream if line.strip()]
        rows = json.load(stream)
        return rows["runs"] if isinstance(rows, dict) else rows


def number(value, name, *, count=False):
    if isinstance(value, bool):
        raise ValueError(f"{name} requires a number")
    n = float(value)
    if not math.isfinite(n) or (count and (n < 0 or not n.is_integer())) or (not count and n <= 0):
        raise ValueError(f"invalid {name}: {value!r}")
    return int(n) if count else n


def normalize(row):
    fields = ["case", "round", "variant", "passed", "wall_s"]
    if not isinstance(row, dict) or any(row.get(k) is None or str(row[k]).strip() == "" for k in fields):
        raise ValueError("required fields: " + ", ".join(fields))
    flag = str(row["passed"]).strip().lower()
    allowed = {"true": True, "false": False, "1": True, "0": False, "pass": True, "fail": False, "timeout": False}
    if flag not in allowed:
        raise ValueError(f"invalid passed value: {row['passed']!r}")
    out = {k: str(row[k]).strip() for k in fields[:3]}
    out.update(passed=allowed[flag], wall_s=number(row["wall_s"], "wall_s"))
    for k in ("tokens", "decode_tokens", "decode_s"):
        if row.get(k) not in (None, ""):
            out[k] = number(row[k], k, count=k != "decode_s")
    return out


def totals(rows):
    wall = math.fsum(r["wall_s"] for r in rows)
    out = {"runs": len(rows), "passed": sum(r["passed"] for r in rows), "wall_s": wall}
    if rows and all("tokens" in r for r in rows):
        out["tokens"] = sum(r["tokens"] for r in rows)
        out["end_to_end_tps"] = out["tokens"] / wall
    if rows and all("decode_s" in r and "decode_tokens" in r for r in rows):
        out["pooled_decode_tps"] = sum(r["decode_tokens"] for r in rows) / math.fsum(r["decode_s"] for r in rows)
    return out


def pairing(base, cand):
    keys = sorted(base.keys() & cand.keys())
    counts = Counter()
    a = b = 0.0
    for k in keys:
        x, y = base[k], cand[k]
        outcome = ("both_pass" if y["passed"] else "baseline_only_pass") if x["passed"] else (
            "candidate_only_pass" if y["passed"] else "both_fail")
        counts[outcome] += 1
        if outcome == "both_pass":
            a += x["wall_s"]
            b += y["wall_s"]
    return {"paired": len(keys), "both_pass": counts["both_pass"], "baseline_only_pass": counts["baseline_only_pass"],
            "candidate_only_pass": counts["candidate_only_pass"], "both_fail": counts["both_fail"],
            "unpaired_baseline": len(base) - len(keys), "unpaired_candidate": len(cand) - len(keys),
            "both_pass_baseline_s": a, "both_pass_candidate_s": b,
            "both_pass_speedup": a / b if b else None, "both_pass_time_saved_pct": (1 - b/a)*100 if a else None}


def compare(rows, baseline, candidate):
    if not isinstance(rows, list) or baseline == candidate:
        raise ValueError("supply a list of runs and two distinct variant names")
    by_variant = {baseline: {}, candidate: {}}
    for i, raw in enumerate(rows, 1):
        if not isinstance(raw, dict):
            raise ValueError(f"row {i} is not an object")
        if str(raw.get("variant", "")).strip() not in by_variant:
            if not str(raw.get("variant", "")).strip():
                raise ValueError(f"row {i} lacks variant")
            continue
        try:
            r = normalize(raw)
        except (ValueError, TypeError, OverflowError) as e:
            raise ValueError(f"row {i}: {e}") from e
        key = (r["case"], r["round"])
        group = by_variant[r["variant"]]
        if key in group:
            raise ValueError(f"duplicate case/round for {r['variant']}: {key}")
        group[key] = r
    a, b = by_variant[baseline], by_variant[candidate]
    if not a or not b:
        raise ValueError("both requested variants must have at least one run")
    cases = sorted({key[0] for key in a.keys() | b.keys()})
    return {"baseline": baseline, "candidate": candidate, "all_runs": {n: totals(list(rs.values())) for n, rs in by_variant.items()},
            "matched": pairing(a, b), "by_case": {c: pairing({k:v for k,v in a.items() if k[0] == c},
                                                            {k:v for k,v in b.items() if k[0] == c}) for c in cases}}


def compare_pi_log(rows, baseline, candidate):
    selected = [r for r in rows if isinstance(r, dict) and r.get("label") in (baseline, candidate)]
    repeats = Counter((r["label"], r.get("case")) for r in selected)
    converted = []
    audit = {name: {"case_only_rows": 0, "unaligned": 0, "not_all_high": 0, "unknown_alignment": 0,
                    "unknown_thinking": 0} for name in (baseline, candidate)}
    for r in selected:
        name, case = r["label"], r.get("case")
        checks = r.get("checks")
        if not isinstance(checks, list) or not checks or not all(type(c) is bool for c in checks) or type(r.get("cli_exit")) is not int:
            raise ValueError(f"{name}/{case}: expected cli_exit and explicit boolean checks")
        round_id = r.get("round")
        if round_id in (None, ""):
            if repeats[name, case] != 1:
                raise ValueError(f"{name}/{case}: repeated runs require an explicit round")
            round_id = "__single_run_per_case__"
            audit[name]["case_only_rows"] += 1
        item = dict(case=case, round=round_id, variant=name, passed=r["cli_exit"]==0 and all(checks), wall_s=r["wall_s"])
        if isinstance(r.get("pi_tokens"), list):
            item["tokens"] = sum(number(t, "pi_tokens", count=True) for t in r["pi_tokens"])
        elif "tokens" in r:
            item["tokens"] = r["tokens"]
        if r.get("token_span") is not None and r.get("decode_s") is not None:
            if r["token_span"] != 0 or r["decode_s"] != 0:
                item.update(decode_tokens=r["token_span"], decode_s=r["decode_s"])
        for key, bad, missing in [("aligned","unaligned","unknown_alignment"),("all_high","not_all_high","unknown_thinking")]:
            if r.get(key) is False:
                audit[name][bad] += 1
            elif r.get(key) is not True:
                audit[name][missing] += 1
        converted.append(item)
    result = compare(converted, baseline, candidate)
    result["pi_audit"] = audit
    return result


def brief(result):
    base, candidate = result["baseline"], result["candidate"]
    m = result["matched"]
    lines = []
    for name in (base, candidate):
        r = result["all_runs"][name]
        line = f"{name} 通过 {r['passed']}/{r['runs']}，全部运行合计 {r['wall_s']:.1f} 秒"
        if "pooled_decode_tps" in r:
            line += f"，纯解码 {r['pooled_decode_tps']:.1f} 词元/秒"
        lines.append(line)
    lines.append(f"共 {m['paired']} 对，同时通过 {m['both_pass']}，仅基线通过 {m['baseline_only_pass']}，"
                 f"仅候选通过 {m['candidate_only_pass']}，双方失败 {m['both_fail']}。")
    if m["both_pass"]:
        change = m["both_pass_time_saved_pct"]
        direction = "节省" if change >= 0 else "增加"
        lines.append(f"同时通过的任务从 {m['both_pass_baseline_s']:.1f} 秒变为 {m['both_pass_candidate_s']:.1f} 秒，"
                     f"等待时间{direction} {abs(change):.1f}%。")
    else:
        lines.append("没有同时通过的配对，无法计算可比耗时。")
    if m["unpaired_baseline"] or m["unpaired_candidate"]:
        lines.append(f"未配对的运行有基线 {m['unpaired_baseline']} 次、候选 {m['unpaired_candidate']} 次。")
    for name, audit in result.get("pi_audit", {}).items():
        alignment = audit["unaligned"] + audit["unknown_alignment"]
        thinking = audit["not_all_high"] + audit["unknown_thinking"]
        if alignment or thinking:
            lines.append(f"{name} 有 {alignment} 次未确认 Pi 与引擎计数一致，{thinking} 次未确认全程 High。")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="CSV, JSONL, or JSON array / {runs: [...]}")
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--pi-log", action="store_true", help="read native Pi experiment rows with label, checks, cli_exit and token_span")
    parser.add_argument("--brief", action="store_true", help="print a short Chinese comparison for interactive use")
    args = parser.parse_args()
    try:
        analyze = compare_pi_log if args.pi_log else compare
        result = analyze(read_rows(args.file), args.baseline, args.candidate)
    except (OSError, UnicodeError, ValueError, TypeError, KeyError, csv.Error) as e:
        parser.exit(2, f"compare: {e}\n")
    print(brief(result) if args.brief else json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
