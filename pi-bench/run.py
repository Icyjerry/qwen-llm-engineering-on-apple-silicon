"""Run real Pi CLI coding tasks in fresh workspaces against the local oMLX app."""
import argparse
from contextlib import contextmanager
import ctypes
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import urllib.request


HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("PI_BENCH_DATA", HERE.parent / "reproduction-output")).expanduser().resolve()
OMLX_SETTINGS = Path(os.environ.get("OMLX_SETTINGS", Path.home() / ".omlx/settings.json")).expanduser()
OMLX_BASE_URL = "http://127.0.0.1:" + os.environ.get("OMLX_PORT", "8000")
MODEL = "Qwen4-35B-A3B-oQ4e-Splash"


def api(route, body=None, *, settings=None, base_url=None):
    key = json.loads((settings or OMLX_SETTINGS).read_text())["auth"]["api_key"]
    req = urllib.request.Request((base_url or OMLX_BASE_URL) + route,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=180) as response:
        return json.load(response)


def ready():
    for _ in range(120):
        status = api("/admin/api/stats")["active_models"]
        if status["total_active_requests"] == status["total_waiting_requests"] == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("oMLX is busy")
    model = next(m for m in api("/admin/api/models")["models"] if m["id"] == MODEL)
    settings = model["settings"]
    assert settings["enable_thinking"] and settings["chat_template_kwargs"]["reasoning_effort"] == "high"
    assert settings["external_engine"] == "splash" and settings["max_context_window"] == 65536
    if not model["loaded"]:
        api("/admin/api/models/" + MODEL + "/load", {})
    engine = api("/admin/api/global-settings")["external_engines"]["splash"]
    return Path(next(m["log_path"] for m in engine["models"] if m["id"] == MODEL))


def mac_process_argv(pid):
    # ps concatenates argv with spaces, including the space in Application Support.
    mib = (ctypes.c_int * 3)(1, 49, pid)  # CTL_KERN, KERN_PROCARGS2
    sysctl = ctypes.CDLL(None, use_errno=True).sysctl
    size = ctypes.c_size_t()
    if sysctl(mib, 3, None, ctypes.byref(size), None, 0) != 0:
        raise OSError(ctypes.get_errno(), "Could not size process arguments")
    buf = ctypes.create_string_buffer(size.value)
    if sysctl(mib, 3, buf, ctypes.byref(size), None, 0) != 0:
        raise OSError(ctypes.get_errno(), "Could not read process arguments")
    raw = buf.raw[:size.value]
    argc = int.from_bytes(raw[:4], sys.byteorder)
    pos = raw.index(b"\0", 4) + 1
    while raw[pos] == 0:
        pos += 1
    argv = []
    for _ in range(argc):
        end = raw.index(b"\0", pos)
        argv.append(os.fsdecode(raw[pos:end]))
        pos = end + 1
    return argv


def runtime_snapshot(log):
    processes = {}
    for line in subprocess.check_output(["/bin/ps", "-axww", "-o", "pid=,ppid=,command="], text=True).splitlines():
        pid, parent, command = line.strip().split(None, 2)
        processes[int(pid)] = (int(parent), command)
    descendants = {api("/health")["pid"]}
    for _ in range(7):
        descendants |= {pid for pid, (parent, _) in processes.items() if parent in descendants}
    commands = [shlex.split(processes[p][1]) for p in descendants]
    native = next(c for c in commands if Path(c[0]).name == "splash" and "--verify-rows" in c)
    launcher = next(c for c in commands if "--model" in c and "--max-context" in c and "--draft-model" in c)
    def option(command, name, default=None):
        return command[command.index(name) + 1] if name in command else default
    snapshot = {k: option(native, "--" + k) for k in ("ple-memory","expert-memory","verify-rows","kv-format","activations")}
    snapshot["cached-states"] = option(native, "--cached-states", "int8")
    snapshot["state-format"] = option(native, "--state-format", "fp32")
    snapshot["max-cache-disk"] = option(launcher, "--max-cache-disk", "auto")
    snapshot["weights"] = option(native, "--weights", "original")
    snapshot["native_path"] = native[0]
    local_settings = json.loads(OMLX_SETTINGS.read_text())
    snapshot["splash_launcher"] = local_settings["integrations"]["splash_path"]
    snapshot["context"] = int(option(launcher, "--max-context"))
    snapshot["draft"] = option(launcher, "--draft-model")
    power = subprocess.check_output(["/usr/bin/pmset", "-g", "custom"], text=True)
    modes = re.findall(r"powermode\s+(\d+)", power)
    if len(modes) == 2:
        snapshot["battery_power_mode"], snapshot["ac_power_mode"] = map(int, modes)
    adapter = subprocess.check_output(["/usr/sbin/system_profiler", "SPPowerDataType"], text=True)
    watts = re.search(r"Wattage \(W\):\s*(\d+)", adapter)
    snapshot["adapter_w"] = int(watts[1]) if watts else None
    model = next(m for m in api("/admin/api/models")["models"] if m["id"] == MODEL)
    snapshot["temperature"] = model["settings"]["temperature"]
    snapshot["thinking_budget_enabled"] = model["settings"].get("thinking_budget_enabled")
    snapshot["ready"] = next(s for s in reversed(log.read_text().splitlines()) if "Ready ·" in s)
    assert (snapshot["ple-memory"], snapshot["expert-memory"], snapshot["verify-rows"]) == ("off", "off", "all")
    assert snapshot["context"] == 65536 and "context 64K" in snapshot["ready"]
    assert snapshot["weights"] == "original"
    if expected_draft := os.getenv("PI_BENCH_EXPECT_DRAFT"):
        pid = next(p for p in descendants if " serve-native " in processes[p][1]
                   and processes[p][1].startswith(native[0] + " "))
        argv = mac_process_argv(pid)
        root = Path(argv[argv.index("serve-native") + 1])
        record = json.loads((root / "model.json").read_text())
        expected = Path(expected_draft).resolve()
        actual = Path(record["sources"]["draft"]["repo"]).resolve()
        assert actual == expected and (root/"draft/model.safetensors").resolve() == (expected/"model.safetensors").resolve(), (actual, expected)
        snapshot["draft"] = str(actual)
        snapshot["draft_digest"] = record["files"]["draft/model.safetensors"]["digest"]
    else:
        assert "Qwen4-35B-A3B-Dflash2" in snapshot["draft"]
    return snapshot


def engine_metrics(lines):
    starts = {}
    responses = []
    for line in lines:
        match = re.search(r"Started · request (\d+) ·.*?effort (\w+) · thinking (\w+)", line)
        if match:
            starts[match[1]] = [match[2], match[3]]
        match = re.search(r"Done · request (\d+) · input ([\d,]+).*?output ([\d,]+).*? · TTFT ([\d.]+)s · ([\d.]+) tok/s · ([\d.]+) tok/cycle", line)
        if match:
            responses.append({"request": int(match[1]), "input": int(match[2].replace(",", "")),
                "output": int(match[3].replace(",", "")), "ttft_s": float(match[4]),
                "tps": float(match[5]), "tokens_per_cycle": float(match[6]),
                "reasoning": starts.get(match[1])})
    return responses


def validate(fixture, work, run_dir, attempt):
    if (fixture / "acceptance.mjs").exists():
        commands = [("project", ["node", "--test"], None), ("acceptance",
            ["node", "--input-type=module", "-"], (fixture / "acceptance.mjs").read_text())]
    elif (fixture / "starter/go.mod").is_file():
        commands = [("project", ["go", "test", "./..."], None), ("acceptance",
                    [sys.executable, "-B", "-c", (fixture / "acceptance.py").read_text()], None)]
    else:
        commands = [("project", [sys.executable, "-B", "-m", "unittest", "discover"], None),
                    ("acceptance", [sys.executable, "-B", "-c", (fixture / "acceptance.py").read_text()], None)]
    checks, failures = [], []
    for name, command, stdin in commands:
        try:
            p = subprocess.run(command, input=stdin, text=True, capture_output=True, cwd=work, timeout=60)
            text = p.stdout + p.stderr
            passed = p.returncode == 0
        except subprocess.TimeoutExpired:
            text = f"{name} tests exceeded their 60-second limit."
            passed = False
        (run_dir / f"{name}-{attempt}.txt").write_text(text)
        checks.append(passed)
        if not passed:
            failures.append(text[-2500:])
    return checks, "\n".join(failures)


@contextmanager
def task_workspace(fixture, run_dir, stable):
    if not stable:
        work = run_dir / "work"
        shutil.copytree(fixture / "starter", work)
        yield work
        return
    base = DATA / "repeatable-workspaces"
    base.mkdir(exist_ok=True)
    work = base / fixture.name
    locks = DATA / "repeatable-workspace-locks"
    locks.mkdir(exist_ok=True)
    lock_path = base / (fixture.name + ".lock")
    if not lock_path.exists():
        lock_path = locks / (fixture.name + ".lock")
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if work.exists():
            work.rename(run_dir / "interrupted-work")
        shutil.copytree(fixture / "starter", work)
        # ls -la exposes the parent directory's entry count and timestamp.
        # Keep those independent of when or in which order the projects ran.
        fixed = (fixture / "starter").stat().st_mtime_ns
        os.utime(base, ns=(fixed, fixed))
        try:
            yield work
        finally:
            work.rename(run_dir / "work")


def run(case, label, append_prompt, executable, extensions, agent_dir, stable=False):
    fixture = HERE / "cases" / case
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    run_dir = DATA / "runs" / f"{stamp}-{label}-{case}"
    run_dir.mkdir(parents=True)
    with task_workspace(fixture, run_dir, stable) as work:
        run_task(case, label, append_prompt, executable, extensions, agent_dir, fixture, stamp, run_dir, work)


def run_pi(command, work, env, stdout):
    timeout = 840
    if "PI_BENCH_STOP_AT" in env:
        timeout = min(timeout, max(1, int(float(env["PI_BENCH_STOP_AT"]) - time.time())))
    with subprocess.Popen(command, cwd=work, env=env, stdout=stdout, stderr=subprocess.STDOUT) as proc:
        try:
            return proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            # Pi's bash tool can start its command in a separate process group.
            pairs = [list(map(int, s.split())) for s in
                     subprocess.check_output(["/bin/ps", "-axo", "pid=,ppid="], text=True).splitlines()]
            owned = {proc.pid}
            while children := {pid for pid, parent in pairs if parent in owned and pid not in owned}:
                owned.update(children)
            for pid in owned - {proc.pid}:
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            print(f"Pi exceeded its {timeout}-second attempt limit.", file=stdout, flush=True)
            return 124


def run_task(case, label, append_prompt, executable, extensions, agent_dir, fixture, stamp, run_dir, work):
    if (fixture / "starter/go.mod").is_file():
        # Both Go trials begin with the same standard-library compiler cache.
        subprocess.run(["go", "test", "./..."], cwd=fixture / "starter",
                       env=dict(os.environ, GOMAXPROCS="2"), check=True, timeout=90, capture_output=True)
    already_loaded = next(m["loaded"] for m in api("/admin/api/models")["models"] if m["id"] == MODEL)
    preparing = time.perf_counter()
    log = ready()
    prepare_s = time.perf_counter() - preparing
    snapshot = runtime_snapshot(log)
    snapshot.update(already_loaded=already_loaded, prepare_s=round(prepare_s, 3))
    offset = log.stat().st_size
    meter = run_dir / "meter.jsonl"
    env = dict(os.environ, PI_OFFLINE="1", PI_TELEMETRY="0", PI_BENCH_METER=str(meter))
    if agent_dir:
        env["PI_CODING_AGENT_DIR"] = str(agent_dir.resolve())
    cmd = [executable, "-p", "--session", str(run_dir / "session.jsonl")]
    for extension in extensions:
        cmd += ["-e", str(extension.resolve())]
    cmd += ["-e", str(HERE / "meter.ts")]
    if append_prompt:
        cmd += ["--append-system-prompt", append_prompt]
    prompt = (fixture / "prompt.txt").read_text().strip()
    began = time.perf_counter()
    with (run_dir / "pi-output.txt").open("w") as stdout:
        for attempt in (1, 2):
            cli_exit = run_pi([*cmd, prompt], work, env, stdout)
            checks, feedback = validate(fixture, work, run_dir, attempt)
            if all(checks) or cli_exit:
                break
            prompt = "持续集成返回了下面的失败。请按原规格修复实现，保留测试并重新运行。\n" + feedback
    preparation = float(env.get("PI_BENCH_PREP_SECONDS", "0"))
    elapsed = time.perf_counter() - began + preparation
    with log.open("rb") as source:
        source.seek(offset)
        lines = source.read().decode(errors="replace").splitlines()
    backend = engine_metrics(lines)
    (run_dir / "engine-events.txt").write_text("\n".join(s for s in lines if "Started ·" in s or "Done ·" in s))
    events = [json.loads(l) for l in meter.read_text().splitlines()] if meter.exists() else []
    responses = [r for r in events if r["event"] == "response"]
    tool_names = [r["name"] for r in events if r["event"] == "tool"]
    outputs = [r["output"] for r in backend]
    token_span = sum(n - 1 for n in outputs if n > 1)
    decode = sum((r["output"] - 1) / r["tps"] for r in backend if r["output"] > 1 and r["tps"] > 0)
    pi_outputs = [r["output"] for r in responses]
    result = {"case": case, "label": label, "time": stamp, "run_dir": str(run_dir), "cli_exit": cli_exit,
        "workspace": str(work), "extensions": [x.name for x in extensions], "preparation_s": preparation,
        "ci_minimal_repro": env.get("PI_BENCH_SHRINK_REPRO") == "1",
        "pi_executable": executable, "system_chars": [r["characters"] for r in events if r["event"] == "system"],
        "checks": checks, "attempts": attempt, "pi_tokens": pi_outputs, "engine": backend, "tool_names": tool_names,
        "runtime": snapshot, "thermal_events": [s for s in lines if "Thermal state:" in s],
        "pi_reason_chars": [r["reason_chars"] for r in responses], "stop_reasons": [r["stop"] for r in responses],
        "pi_model": sorted({r["model"] for r in responses}), "wall_s": round(elapsed, 3),
        "decode_s": round(decode, 4), "token_span": token_span, "tokens": sum(outputs),
        "decode_tps": round(token_span / decode, 2) if decode else None,
        "end_to_end_tps": round(sum(pi_outputs) / elapsed, 2),
        "aligned": bool(responses) and pi_outputs == outputs,
        "all_high": bool(backend) and all(r["reasoning"] == ["high","on"] for r in backend)}
    (run_dir / "result.json").write_text(json.dumps(result, indent=2))
    with (DATA / "results.jsonl").open("a") as f:
        f.write(json.dumps(result) + "\n")
    print(case, label, {k:result[k] for k in ("checks","tokens","wall_s","decode_tps","end_to_end_tps","aligned","all_high")}, "tools", len(tool_names), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--cases", nargs="+", required=True)
    parser.add_argument("--append-prompt")
    parser.add_argument("--pi", default="pi", help="Pi executable, normally the installed CLI")
    parser.add_argument("--extension", type=Path, action="append", default=[], help="A Pi extension to compare")
    parser.add_argument("--agent-dir", type=Path, help="Use an isolated Pi release/configuration")
    parser.add_argument("--stable-workspace", action="store_true",
                        help="Keep the project path fixed between runs, then archive the finished project")
    args = parser.parse_args()
    for case in args.cases:
        run(case, args.label, args.append_prompt, args.pi, args.extension, args.agent_dir, args.stable_workspace)
