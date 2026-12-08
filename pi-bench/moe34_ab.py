"""Paired Pi tasks on the M3 Max, with a fresh engine for every task."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import time

from locations import splash_release
from run import DATA, HERE, MODEL, api


def idle():
    for _ in range(180):
        counts = api("/admin/api/stats")["active_models"]
        if counts["total_active_requests"] == counts["total_waiting_requests"] == 0:
            return
        time.sleep(1)
    raise RuntimeError("oMLX is busy")


def loaded():
    return next(m["loaded"] for m in api("/admin/api/models")["models"] if m["id"] == MODEL)


def unload():
    idle()
    if loaded():
        api("/admin/api/models/" + MODEL + "/unload", {})


def path_setting():
    return api("/admin/api/global-settings")["integrations"]["splash_path"]


def launcher(directory, runtime, original, candidate):
    directory.mkdir(parents=True)
    stock = splash_release()
    engine = runtime if candidate else stock
    invoke = shlex.join([str(engine / "python/bin/python3"), "-B", "-u", str(engine / "install/launcher.py")])
    set_source = ("export SPLASH_M3_GATE_UP_SOURCE=" + shlex.quote(str(candidate))
                  if candidate else "unset SPLASH_M3_GATE_UP_SOURCE")
    wrapper = directory / "splash"
    wrapper.write_text(f'''#!/bin/sh
set -eu
if [ "${{1:-}}" = serve ]; then
  for arg in "$@"; do
    case "$arg" in
      omlx/Qwen4-35B-A3B-oQ4e-Splash-*)
        {set_source}
        for opt in "$@"; do
          if [ "$opt" = --persistent-cache ]; then set -- "$@" --cache-dir {shlex.quote(str(directory / "cache"))}; break; fi
        done
        exec {invoke} "$@" --verify-rows all --ple-memory off --expert-memory off
        ;;
    esac
  done
fi
exec {shlex.quote(original)} "$@"
''')
    wrapper.chmod(0o755)
    return str(wrapper)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkout", type=Path)
    p.add_argument("shader", type=Path)
    p.add_argument("--name", default="moe34")
    args = p.parse_args()
    root = DATA / "moe34"
    out = root / (args.name + "-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True)
    checkout, shader = args.checkout.resolve(), args.shader.resolve(strict=True)
    stock = splash_release()
    runtime = out / "runtime"
    runtime.mkdir()
    for name in ("install", "server"):
        shutil.copytree(stock / name, runtime / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("python", "release.json", "LICENSE", "THIRD_PARTY_NOTICES"):
        (runtime / name).symlink_to(stock / name)
    (runtime / "engine").mkdir()
    for name in ("splash", "splash.metallib", "host-step.metallib"):
        source = (checkout / "build" if name == "splash" else stock / "engine") / name
        (runtime / "engine" / name).symlink_to(source.resolve(strict=True))
    order = [("A", "leases"), ("B", "leases"), ("B", "beacon"), ("A", "beacon"),
             ("B", "leases"), ("A", "leases"), ("A", "beacon"), ("B", "beacon")]
    original, was_loaded = path_setting(), loaded()
    plan = {"stock": original, "candidate": str(shader), "initially_loaded": was_loaded,
            "order": order, "results": []}
    plan_path = out / "plan.json"
    plan_path.write_text(json.dumps(plan, indent=2))
    mine = set()

    def stop(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    print(out, flush=True)
    try:
        for i, (arm, case) in enumerate(order, 1):
            wanted = launcher(out / str(i), runtime, original, shader if arm == "B" else None)
            if path_setting() not in mine | {original}:
                raise RuntimeError("The engine setting changed outside this comparison")
            unload()
            mine.add(wanted)
            api("/admin/api/global-settings", {"splash_path": wanted})
            label = out.name + "-" + str(i) + arm
            subprocess.run([sys.executable, "-B", str(HERE / "run.py"), "--label", label,
                            "--cases", case, "--stable-workspace"], check=True,
                           env=dict(os.environ, PI_OFFLINE="1"))
            dirs = list((DATA / "runs").glob("*-" + label + "-" + case))
            result = json.loads((dirs[0] / "result.json").read_text())
            expected = runtime / "engine/splash" if arm == "B" else stock / "engine/splash"
            if (Path(result["runtime"]["native_path"]).resolve() != expected.resolve()
                    or result["runtime"]["splash_launcher"] != wanted):
                raise RuntimeError("Unexpected engine in measured run")
            plan["results"].append(str(dirs[0] / "result.json"))
            plan_path.write_text(json.dumps(plan, indent=2))
    finally:
        if path_setting() in mine:
            unload()
            api("/admin/api/global-settings", {"splash_path": original})
            if was_loaded:
                api("/admin/api/models/" + MODEL + "/load", {})
        print("Restored path:", path_setting(), "loaded:", loaded(), flush=True)


if __name__ == "__main__":
    main()
