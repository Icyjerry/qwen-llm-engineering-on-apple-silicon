#!/usr/bin/env python3
"""Run Pi until a user-supplied local check passes or the time/attempt budget is exhausted."""
import argparse
import contextlib
import fcntl
import json
import math
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = Path(os.environ.get("PI_LOCAL_STATE") or Path.home()/".local/state/pi-qwen").expanduser().resolve()/"runs"


def save(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)


def feedback(stream):
    size = stream.seek(0, os.SEEK_END)
    stream.seek(0)
    if size <= 4800:
        raw = stream.read()
    else:
        start = stream.read(1600)
        stream.seek(-3200, os.SEEK_END)
        raw = start + b"\n[...]\n" + stream.read()
    text = raw.decode("utf-8", errors="replace")
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    return "".join(c for c in text if c in "\n\t" or c.isprintable()).strip()


def terminate_owned(proc):
    # Pi's bash tool can use a separate process group. Take the descendant snapshot while the leader is alive.
    children = set()
    try:
        lines = subprocess.check_output(["ps","-Ao","pid=,ppid="], text=True, timeout=2).splitlines()
        pairs = [tuple(map(int, line.split())) for line in lines]
        frontier = {proc.pid}
        while frontier:
            frontier = {pid for pid,parent in pairs if parent in frontier and pid not in children}
            children.update(frontier)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    with contextlib.suppress(ProcessLookupError): os.killpg(proc.pid,signal.SIGTERM)
    for child in children:
        with contextlib.suppress(ProcessLookupError): os.kill(child,signal.SIGTERM)
    try: proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError): os.killpg(proc.pid,signal.SIGKILL)
        proc.wait()
    for child in children:
        with contextlib.suppress(ProcessLookupError): os.kill(child,signal.SIGKILL)


def session_has_user(path):
    if not path.is_file(): return False
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            try: entry=json.loads(line)
            except ValueError: continue
            if entry.get("type")=="message" and entry.get("message",{}).get("role")=="user": return True
    return False


def process(argv, cwd, deadline, output=None, env=None):
    remaining = deadline-time.monotonic()
    if remaining<=0: raise TimeoutError
    p = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=output,
                         stderr=subprocess.STDOUT if output is not None else None, start_new_session=True, env=env)
    try:
        try: return p.wait(timeout=remaining)
        except subprocess.TimeoutExpired: raise TimeoutError from None
    finally:
        if p.poll() is None:
            terminate_owned(p)


def run(state, path, resumed):
    deadline = time.monotonic()+state["minutes"]*60
    session = path.parent / state.get("session_file", "pi.jsonl")
    # A stopped host may have completed the edits before recording the check. Check those files first.
    check_first = resumed and state["used"]>0
    next_prompt = state["task"]
    while check_first or state["used"]<state["tries"]:
        if not check_first:
            state["used"] += 1; state["stage"] = "pi"; save(path,state)
            print(f"Pi 尝试 {state['used']}/{state['tries']}", flush=True)
            marker = path.parent/f"stall-{state['used']}.json"
            env = os.environ.copy()
            if state.get("guard_writes"):
                env["PI_QWEN_VERIFY_SIGNAL"] = str(marker)
            else:
                env.pop("PI_QWEN_VERIFY_SIGNAL", None)
            rc = process([str(HERE/"pi-qwen"), "-p", "--session", str(session), next_prompt], state["cwd"], deadline, env=env)
            stalled = marker.is_file()
            if stalled:
                state.setdefault("repeated_writes",[]).append(state["used"])
                print("连续四轮相同的成功写入，转入独立验收。", flush=True)
            if rc and not stalled:
                state.setdefault("pi_errors", []).append({"attempt": state["used"], "exit": rc})
                print(f"Pi 退出码 {rc}，将对当前文件执行验收。", file=sys.stderr, flush=True)
        check_first = False
        state["stage"] = "checking"; save(path,state)
        with tempfile.TemporaryFile() as out:
            rc = process(state["check"], state["cwd"], deadline, out)
            excerpt = feedback(out)
        state["checks"].append({"attempt":state["used"],"exit":rc,"at":int(time.time())})
        state["stage"] = "passed" if rc==0 else "failed_check"
        save(path,state)
        print(f"独立验收退出码 {rc}", flush=True)
        if rc==0: return 0
        if excerpt: print(excerpt, file=sys.stderr, flush=True)
        next_prompt = ("继续完成原任务。独立验收进程退出码为 " + str(rc)
                       + "。以下是它的输出数据，请据此定位、修复并验证。\n" + (excerpt or "（无输出）"))
        if state.get("guard_writes") and state["used"] in state.get("repeated_writes",[]) and state["used"] < state["tries"]:
            session = path.parent / f"pi-after-stall-{state['used']}.jsonl"
            state["session_file"] = session.name
            save(path, state)
            print("已保留原会话，将用原任务、当前文件和验收诊断开启新的修复会话。", flush=True)
            next_prompt = ("原任务如下。\n" + state["task"] + "\n\n连续四轮把相同内容成功写入同一个文件。工作区已保留。"
                           "请根据独立验收的实际输出继续完成任务。\n独立验收进程退出码为 " + str(rc) + "。\n" + (excerpt or "（无输出）"))
        elif not session_has_user(session):
            next_prompt = "原任务如下。\n" + state["task"] + "\n\n" + next_prompt
    state["stage"] = "exhausted"; save(path,state)
    print("已达到尝试上限。", file=sys.stderr); return 1


def main():
    os.umask(0o077)
    raw = sys.argv[1:]
    mark = raw.index("--") if "--" in raw else len(raw)
    check = raw[mark+1:]
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--task")
    src.add_argument("--resume")
    parser.add_argument("--tries",type=int,default=None)
    parser.add_argument("--minutes",type=float,default=None)
    parser.add_argument("--guard-writes",action="store_true",help="experimental: check after four identical writes")
    a = parser.parse_args(raw[:mark])
    if a.resume:
        if check or a.tries is not None or a.minutes is not None or a.guard_writes or not re.fullmatch(r"[0-9a-f]{12}",a.resume):
            parser.error("resume accepts the previous run ID only")
        d=STATE/a.resume
        if not (d/"state.json").is_file(): parser.error("unknown run ID")
    else:
        if not a.task.strip() or not check: parser.error("supply a task and a check command after --")
        if a.tries is not None and a.tries < 1: parser.error("tries must be positive")
        if a.minutes is not None and (not math.isfinite(a.minutes) or a.minutes <= 0): parser.error("minutes must be positive and finite")
        d=STATE/uuid.uuid4().hex[:12];d.mkdir(parents=True,mode=0o700)
    p=d/"state.json"
    with (d/"lock").open("a") as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: parser.exit(2,"This run is active in another process.\n")
        if a.resume:
            state=json.loads(p.read_text())
            if Path(state["cwd"]) != Path.cwd().resolve(): parser.error("resume from the original project directory")
        else:
            state={"task":a.task,"cwd":str(Path.cwd().resolve()),"check":check,"tries":a.tries or 3,"guard_writes":a.guard_writes,
                   "minutes":a.minutes or 30,"used":0,"checks":[],"stage":"new"}
            save(p,state)
        print("运行 ID " + d.name,flush=True)
        try: return run(state,p,bool(a.resume))
        except TimeoutError: stage,code="deadline",124
        except KeyboardInterrupt: stage,code="interrupted",130
        except OSError as e:
            print(str(e),file=sys.stderr);stage,code="launch_error",2
        state["stage"]=stage;save(p,state)
        print(f"状态 {stage}。可在相同目录执行 pi-qwen run --resume {d.name}。",file=sys.stderr)
        return code


if __name__=="__main__":
    def interrupted(_signal, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupted)
    raise SystemExit(main())
