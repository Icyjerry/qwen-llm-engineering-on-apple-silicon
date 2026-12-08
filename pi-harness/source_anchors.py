"""Locate identifiers explicitly present in a repository-reading prompt."""
import argparse
from pathlib import Path
import re
import sys

from code_view import view

TOPIC=re.compile(r"读.{0,16}(?:源码|代码库|仓库|实现)|源码|调用链|追踪|定位|代码阅读|\b(?:trace|locate|codebase|source code)\b",re.I)
WORD=re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z_0-9]*(?:\.[A-Za-z_][A-Za-z_0-9]*)*)(?![A-Za-z0-9_])")
IGNORE={"the","and","for","with","from","file","source","code","codebase","trace","locate","cli","api","json","python","cpython","metal","cuda","true","false","readme","none","int","float","return","class","null"}


def anchors(root,prompt):
    if not TOPIC.search(prompt):return ""
    words=list(dict.fromkeys(m[1] for m in WORD.finditer(prompt) if 2<=len(m[1])<=90 and m[1].lower() not in IGNORE
                             and not m[1].lower().endswith((".py",".md",".json",".csv",".cpp",".go"))))
    words.sort(key=lambda s: 0 if "_" in s or bool(re.search("[a-z][A-Z]",s)) else 1)
    if not words:return ""
    names=words[:12]
    data=view(root,[],names,refs=False)
    rows=[]
    for x in data["definitions"][:10]:
        rows.append(f'{x["file"]}:{x["line"]}-{x["end"]}  {x["symbol"]}')
    for x in data["line_matches"][:5]:
        matched=next((w for w in names if re.search(r'(?<!\w)'+re.escape(w.rsplit(".",1)[-1])+r'(?!\w)',x['text'])),None)
        if matched:rows.append(f'{x["file"]}:{x["line"]}  {matched} (文本命中，需核对定义)')
    if not rows:return ""
    return "本次提示所提标识符在工作区中的源码位置。可按行读取实现。\n"+"\n".join(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--root",type=Path,required=True);a=parser.parse_args()
    try:
        x=anchors(a.root,sys.stdin.read(16000))
        if x:print(x)
    except (OSError,ValueError,RuntimeError):pass
