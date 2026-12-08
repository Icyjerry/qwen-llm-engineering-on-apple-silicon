#!/usr/bin/env python3
"""Compute a compact local observation only for an explicitly named table and unambiguous baseline."""
import argparse
import json
import re
import sys
from pathlib import Path

from compare import compare, read_rows

FILE = re.compile(r'[' + chr(96) + r'"“]([^' + chr(96) + r'"”\r\n]+\.(?:csv|jsonl|ndjson|json))[' + chr(96) + r'"”]|(?<![\w./-])([A-Za-z0-9_./-]+\.(?:csv|jsonl|ndjson|json))(?![A-Za-z0-9_.-])', re.I)
MARK = r"(?:基线|基准(?:配置|版本)?|baseline)"
COMPARE = re.compile(r"比较|对比|对照|评估|实验|速度|耗时|\b(?:compare|comparison|benchmark|evaluate)\b",re.I)


def detect(root, prompt):
    if not COMPARE.search(prompt) or not re.search(MARK,prompt,re.I):
        return None
    root = Path(root).resolve(strict=True)
    if root in (Path.home().resolve(),Path(root.anchor)): return None
    matches = {}
    for m in FILE.finditer(prompt):
        filename = m[1] or m[2]
        path = Path(filename)
        if path.is_absolute() or any(p.startswith(".") for p in path.parts):
            continue
        target = root / path
        try:
            if target.resolve() != target or not target.is_file() or target.stat().st_size>2_000_000:
                continue
            rows = read_rows(target)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(rows,list) and rows and isinstance(rows[0],dict) and {"case","round","variant","passed","wall_s"} <= rows[0].keys():
            matches[target] = rows
    if len(matches) != 1: return None
    target, rows = next(iter(matches.items()))
    if any(not isinstance(r,dict) for r in rows):return None
    variants = {str(r.get("variant","")).strip() for r in rows}
    if len(variants)!=2 or any(not n or len(n)>80 or not re.fullmatch(r"[\w.+-]+", n) for n in variants):return None
    bases=[]
    for n in variants:
        token=r"(?<![A-Za-z0-9_.+-])"+re.escape(n)+r"(?![A-Za-z0-9_.+-])"
        if not re.search(token,prompt):return None
        # Adjacency and explicit labelling avoid guessing which of two variants is the reference.
        if re.search(token+r"\s*[（(]\s*"+MARK+r"\s*[)）]",prompt,re.I) or re.search(MARK+r"\s*(?:为|是|=|:|：|is)\s*"+token,prompt,re.I):
            bases.append(n)
    if len(bases)!=1:return None
    baseline=bases[0];candidate=next(n for n in variants if n!=baseline)
    result=compare(rows,baseline,candidate)
    # Names can contain misleading text. The packet carries bounded data and aggregate facts only.
    return {"file":str(target.relative_to(root)),"baseline":baseline,"candidate":candidate,
            "all_runs":result["all_runs"],"matched":result["matched"]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,required=True)
    a=parser.parse_args()
    try:
        r=detect(a.root,sys.stdin.read(16000))
        if r: print(json.dumps(r,ensure_ascii=False,allow_nan=False))
    except (OSError,ValueError,TypeError,KeyError):
        return


if __name__=="__main__": main()
