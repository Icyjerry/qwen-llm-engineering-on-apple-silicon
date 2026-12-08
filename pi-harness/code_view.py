#!/usr/bin/env python3
"""Find source definitions and bounded excerpts without importing or executing project code."""
import argparse
import ast
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

SUFFIXES = set(".py .pyi .go .rs .c .cc .cpp .cxx .h .hh .hpp .m .mm .metal .cu .cuh .ispc .java .kt .js .mjs .jsx .ts .tsx .swift .sh".split())
SKIP = {"node_modules", "vendor", "third_party", "target", "dist", "build", "generated", "__pycache__", "coverage", "site-packages"}
PRIVATE = re.compile(r"(?:^|[/_.-])(?:credentials?|secrets?|tokens?|passwords?|private[-_]keys?|keychains?|auth|env)(?:[/_.-]|$)", re.I)
MAX_FILES, MAX_BYTES, MAX_FILE = 600, 18_000_000, 768_000


def eligible(rel):
    path = Path(rel)
    return (not path.is_absolute() and path.suffix.lower() in SUFFIXES and not PRIVATE.search(rel)
            and not any(x.startswith(".") or x.lower() in SKIP for x in path.parts)
            and not any(ord(c) < 32 or ord(c) == 127 for c in rel))


def file_names(root, fallback_empty=False):
    cmds = [("git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "."),
            ("rg", "--files", "--no-require-git", "-0")]
    for cmd in cmds:
        if not shutil.which(cmd[0]):
            continue
        # The listing is bounded even for a monorepo. The child sees fixed arguments and no shell.
        try:
            with subprocess.Popen(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
                try:
                    data = proc.stdout.read(1024 * 1024 + 1)
                    if len(data) > 1024 * 1024:
                        proc.kill()
                        return sorted({os.fsdecode(s) for s in data[:1024*1024].split(b"\0")[:-1] if eligible(os.fsdecode(s))}), True
                    if proc.wait(timeout=2) == 0:
                        if not data and fallback_empty and cmd[0] == "git":
                            continue
                        return sorted({os.fsdecode(s) for s in data.split(b"\0") if s and eligible(os.fsdecode(s))}), False
                finally:
                    if proc.poll() is None: proc.kill()
        except (OSError, subprocess.TimeoutExpired):
            continue
    raise ValueError("Cannot list this workspace. Supply --file or install ripgrep.")


def candidate_files(root, names, needles):
    """Search the eligible file list before spending the detailed scan budget."""
    rg = shutil.which("rg")
    if not rg:
        return names, False, False
    args = [rg, "--no-config", "-l", "-0", "-F", "-j", "2", "--max-filesize", str(MAX_FILE)]
    for word in needles:
        args.extend(["-e", word])
    matches = []
    directories = {}
    omitted = False
    deadline = time.monotonic() + 4
    for offset in range(0, len(names), 240):
        batch = []
        for name in names[offset:offset + 240]:
            path = root / name
            parent = path.parent
            if parent not in directories:
                directories[parent] = parent.resolve() == parent
            if directories[parent]:
                try:
                    info = path.lstat()
                except OSError:
                    omitted = True
                    continue
                if stat.S_ISREG(info.st_mode) and info.st_size <= MAX_FILE:
                    batch.append(name)
                elif stat.S_ISREG(info.st_mode):
                    omitted = True
        if not batch:
            continue
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            run = subprocess.run([*args, "--", *batch], cwd=root, capture_output=True, timeout=remaining)
        except (OSError, subprocess.TimeoutExpired):
            break
        if run.returncode not in (0, 1):
            break
        matches.extend(os.fsdecode(s) for s in run.stdout.split(b"\0") if s)
    else:
        return sorted(set(matches)), True, omitted
    return names, False, omitted


def source_bytes(root, name):
    p = root / name
    if p.resolve() != p or not p.is_relative_to(root):
        return None
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as src:
        st = os.fstat(src.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE:
            return None
        data = src.read(MAX_FILE + 1)
        return data if len(data) <= MAX_FILE and b"\0" not in data else None


def python_defs(tree, scope=""):
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.AsyncFunctionDef, ast.FunctionDef)):
            name = scope + node.name
            start = min([node.lineno] + [n.lineno for n in node.decorator_list])
            yield name, "class" if isinstance(node, ast.ClassDef) else "function", start, node.end_lineno
            yield from python_defs(node, name + ".")


def view(root, files, symbols, *, body=False, refs=False, search_large=False):
    root = Path(root).resolve(strict=True)
    if not root.is_dir() or (not files and root in (Path(root.anchor), Path.home().resolve())):
        raise ValueError("Choose a project directory or specific source files.")
    if len(files)>12 or len(symbols)>12 or any(not re.fullmatch(r"[\w.]{1,100}", s) for s in symbols):
        raise ValueError("Use up to 12 files and 12 literal symbol names.")
    if not all(eligible(f) for f in files):
        raise ValueError("Choose relative, non-hidden project source paths.")
    if files:
        names, partial = list(dict.fromkeys(files)), False
    else:
        names, partial = file_names(root, fallback_empty=search_large)
    if not files and not symbols:
        return {"paths": names[:100], "more": partial or len(names)>100}
    wanted = set(symbols)
    parts = {s.split(".")[-1] for s in symbols}
    match = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape,sorted(parts))) + r")(?!\w)") if parts else None
    prefiltered = False
    if search_large and not files and parts and len(names) > MAX_FILES:
        names, prefiltered, omitted = candidate_files(root, names, sorted(parts))
        partial = partial or omitted
    declarations = []
    if search_large and match:
        declaration = re.compile(r"^\s*(?:func(?:\s+\([^)]*\))?|type|class|struct|enum|interface)\s+" + match.pattern)
    entries, hits, found, skipped = [], [], set(), []
    scanned = size = 0
    # Term selection and excerpts are bounded independently of the number of source files.
    for name in names[:MAX_FILES]:
        try:
            data = source_bytes(root, name)
            if data is None or size + len(data) > MAX_BYTES:
                skipped.append(name)
                if size + (len(data) if data else 0) > MAX_BYTES: break
                continue
            text = data.decode("utf-8")
        except (OSError, UnicodeError, RuntimeError):
            skipped.append(name); continue
        scanned += 1; size += len(data)
        if match and not match.search(text):
            continue
        lines = text.splitlines()
        parsed = False
        if name.endswith((".py", ".pyi")):
            try:
                definitions = list(python_defs(ast.parse(text, filename=name)))
                parsed = True
            except (SyntaxError, RecursionError, ValueError):
                definitions = []
            for sym, kind, first, last in definitions:
                matches = {s for s in wanted if sym == s or ("." not in s and sym.rsplit(".",1)[-1] == s)}
                if wanted and not matches: continue
                found.update(matches)
                item = {"file":name, "symbol":sym, "kind":kind, "line":first, "end":last}
                if body and len(entries)<16:
                    item["excerpt"] = "\n".join(f"{i+1} {lines[i][:260]}" for i in range(first-1,min(last,first+31)))
                    item["excerpt_cut"] = last > first+31
                entries.append(item)
        if match and (refs or not parsed):
            for i,line in enumerate(lines,1):
                if match.search(line):
                    hit = {"file":name,"line":i,"text":line.strip()[:210]}
                    if search_large and len(declarations)<20 and declaration.search(line):
                        declarations.append(hit)
                    if len(hits)<48: hits.append(hit)
                    if not parsed: found.update(s for s in wanted if re.search(r"(?<!\w)"+re.escape(s.split(".")[-1])+r"(?!\w)",line))
    bounded=[];used=0
    for row in entries[:24]:
        line=dict(row)
        if "excerpt" in line:
            excerpt=line["excerpt"]
            if used+len(excerpt)>8500:
                line.pop("excerpt");line["excerpt_cut"]=True
            else: used+=len(excerpt)
        bounded.append(line)
    if declarations:
        hits = declarations + [h for h in hits if h not in declarations]
    return {"files_scanned":scanned,"candidate_prefilter":prefiltered,"partial_scan":partial or len(names)>MAX_FILES or bool(skipped),"skipped":skipped[:8],
            "definitions":bounded,"more_definitions":len(entries)>len(bounded),"line_matches":hits[:20],
            "more_line_matches":len(hits)>20,
            "not_found_in_scan":sorted(wanted-found)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbols",nargs="*")
    parser.add_argument("--root",type=Path,default=Path.cwd())
    parser.add_argument("--file",action="append",default=[])
    parser.add_argument("--body",action="store_true")
    parser.add_argument("--refs",action="store_true")
    a=parser.parse_args()
    try: result=view(a.root,a.file,a.symbols,body=a.body,refs=a.refs,search_large=True)
    except (OSError,ValueError,RuntimeError) as e: parser.exit(2,f"code: {e}\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
