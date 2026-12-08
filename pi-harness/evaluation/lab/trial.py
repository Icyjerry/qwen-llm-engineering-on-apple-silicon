"""Serialize local Pi trials. Keep identical work paths, private oracles and raw event records."""
import argparse
from collections import Counter
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from functools import partial
import urllib.request

root=Path(__file__).resolve().parent
project=Path(os.environ["PI_HARNESS_PROJECT"]).resolve()
bench=project/"pi-bench"
endpoint=json.loads((root/"endpoint.json").read_text())
model=endpoint["model"]
sys.path.insert(0,str(bench))
import run as private
from summarize import session_audit

daily = partial(private.api, settings=private.OMLX_SETTINGS, base_url=private.OMLX_BASE_URL)
private.OMLX_SETTINGS = root / "omlx/settings.json"
private.OMLX_BASE_URL = endpoint["url"]

def dump(path,val):
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(val,indent=2,ensure_ascii=False)+"\n");tmp.replace(path)

def run(case,variant,label,limit):
    assert all(re.fullmatch(r"[a-z0-9_-]+",s) for s in (case,variant,label))
    expdir=root/"trials"/(label+"--"+variant+"--"+case)
    if (expdir/"result.json").is_file(): return
    if expdir.exists():expdir.rename(expdir.with_name(expdir.name+"-interrupted-"+str(time.time_ns())))
    expdir.mkdir(mode=0o700)
    fixture=root/"fixtures"/case
    if not fixture.is_dir():fixture=bench/"cases"/case
    assert (fixture/"prompt.txt").is_file(),fixture
    arena=root/"workspaces";arena.mkdir(exist_ok=True)
    work=arena/case
    if work.exists():work.rename(expdir/"interrupted-work")
    shutil.copytree(fixture/"starter",work) if (fixture/"starter").is_dir() else work.mkdir()
    for entry in [*work.rglob("*"),work]:
        if not entry.is_symlink():os.utime(entry,(1733025600,1733025600))
    for data in ("agent","variants","cache","common-tmp"): (root/data).mkdir(exist_ok=True)
    tmpdir=root/"common-tmp"
    # Fixed path per case keeps the prompt, test commands and parent directory stable.
    os.utime(arena,(1733025600,1733025600))
    variants=json.loads((root/"variants.json").read_text())
    selected=variants[variant]
    extensions=[Path(e) if Path(e).is_absolute() else root/"variants"/e for e in selected.get("extensions",[])]
    meter=expdir/"meter.jsonl"
    proof={"extensions":{v.name:hashlib.sha256(v.read_bytes()).hexdigest() for v in extensions},
           "append":selected.get("append",""),"user_sha256":hashlib.sha256((fixture/"prompt.txt").read_bytes()).hexdigest()}
    proof["fixture_sha256"] = hashlib.sha256(b"".join(str(f.relative_to(fixture)).encode()+b"\\0"+hashlib.sha256(f.read_bytes()).digest() for f in sorted(fixture.rglob("*")) if f.is_file() and "__pycache__" not in f.parts)).hexdigest()
    for ext in extensions:
        if ext.parent.name == "pi-harness" or "frozen" in ext.parts:
            for dep in sorted(ext.parent.glob("*")):
                if dep.is_file() and dep.suffix in (".mjs",".py"):
                    proof.setdefault("local_source_sha256",{})[dep.name]=hashlib.sha256(dep.read_bytes()).hexdigest()
    if selected.get("launcher"):
        launcher=Path(selected["launcher"])
        proof["launcher_sha256"]=hashlib.sha256(launcher.read_bytes()).hexdigest()
        proof["profile_sources"]={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in launcher.parent.iterdir() if f.is_file() and f.suffix in (".ts",".mjs",".py")}
    dump(expdir/"method.json",proof)
    sb=expdir/"pi.sb"
    quote=lambda s:json.dumps(str(s),ensure_ascii=False)
    profile=['(version 1)','(allow default)','(deny network-outbound)','(allow network-outbound (remote ip "localhost:*"))','(deny file-write*)']
    allowed=[work,expdir,root/"agent",tmpdir,root/"local-state",Path(os.path.realpath(tempfile.gettempdir()))]
    for d in allowed:profile.append(f'(allow file-write* (subpath {quote(d)}))')
    profile+=['(allow file-write* (literal "/dev/null") (literal "/dev/tty") (literal "/dev/zero") (literal "/dev/stdout") (literal "/dev/stderr") (subpath "/dev/fd"))']
    for d in (root/"fixtures",root/"trials",bench/"cases",project/"pi-harness/evaluation",project/"data",project/"reproduction-output", project/"blog"):
        profile.append(f'(deny file-read* (subpath {quote(d)}))')
    profile.append(f'(allow file-read* (subpath {quote(expdir)}))')
    sb.write_text("\n".join(profile)+"\n")
    prefix=["/usr/bin/sandbox-exec","-f",str(sb)]
    env=dict(os.environ,PI_CODING_AGENT_DIR=str(root/"agent"),PI_OFFLINE="1",PI_TELEMETRY="0",
             PI_BENCH_METER=str(meter), PI_STUDY_DIAGNOSTICS=str(expdir/"diagnostics.jsonl"), PI_LOCAL_STATE=str(root/"local-state"),TMPDIR=str(tmpdir)+"/",
             XDG_CACHE_HOME=str(tmpdir/"xdg"), GOCACHE=str(tmpdir/"go-cache"),GOPATH=str(tmpdir/"go"),GOPROXY="off",
             GOSUMDB="off",GOMAXPROCS="2",PYTHONDONTWRITEBYTECODE="1")
    os.environ["PI_BENCH_EXPECT_DRAFT"]=endpoint["draft_dir"]
    if any(x["loaded"] for x in daily("/admin/api/models")["models"]):
        raise RuntimeError("A model in the daily instance is resident")
    def unload():
        if next(m for m in private.api("/admin/api/models")["models"] if m["id"]==model)["loaded"]:
            private.api("/admin/api/models/"+model+"/unload",{})
    unload()
    (root/"active").write_text(expdir.name)
    print(datetime.datetime.now().strftime("%H:%M:%S"),"START",expdir.name,flush=True)
    try:
        if (work/"go.mod").is_file():
            subprocess.run([*prefix,"go","test","./..."],cwd=work,env=env,capture_output=True,timeout=120,check=True)
        prep=time.monotonic()
        log=private.ready();snapshot=private.runtime_snapshot(log)
        assert Path(snapshot["native_path"]).resolve()==Path(endpoint["official_engine"]).resolve()
        assert snapshot["temperature"]==0 and snapshot["ac_power_mode"]==2 and snapshot["context"]==65536
        text=log.read_text()
        assert "KV cache int8" in text
        prep=time.monotonic()-prep;offset=log.stat().st_size
        launcher = [selected["launcher"], *selected.get("launcher_args", [])] if selected.get("launcher") else [
            shutil.which("pi"), "--provider", "omlx", "--model", model, "--thinking", "high"]
        cmd=[*prefix, *launcher, "-p","--session",str(expdir/"session.jsonl"),"-e",str(bench/"meter.ts"),"-e",str(root/"diagnostics.ts")]
        for ext in extensions:cmd+=["-e",str(ext)]
        if selected.get("append"):cmd+=["--append-system-prompt",selected["append"]]
        prompts=[(fixture/"prompt.txt").read_text().strip()]
        follow=fixture/"followups.json"
        if follow.exists():prompts+=json.loads(follow.read_text())
        warm_s=None
        if label.startswith("warm"):
            warm_cmd=cmd.copy();warm_cmd[warm_cmd.index("--session")+1]=str(expdir/"priming.jsonl")
            warm_env={k:v for k,v in env.items() if k not in ("PI_BENCH_METER","PI_STUDY_DIAGNOSTICS")}
            warm_env["PI_BENCH_STOP_AT"]=str(time.time()+90)
            start_warm=time.monotonic()
            with (expdir/"prime-output.txt").open("w") as stream:
                assert private.run_pi([*warm_cmd,"请只回复已就绪。"],work,warm_env,stream)==0
            warm_s=round(time.monotonic()-start_warm,3);offset=log.stat().st_size
        began=time.monotonic();time_limit=min(time.time()+limit,json.loads((root/"window.json").read_text())["deadline"]-45)
        env["PI_BENCH_STOP_AT"]=str(time_limit)
        guard_files=[]
        def guarded(cmdline,output):
            mark=expdir/f"stall-{len(guard_files)+1}.json"
            if selected.get("guard"):env["PI_QWEN_VERIFY_SIGNAL"]=str(mark)
            code=private.run_pi(cmdline,work,env,output)
            guard_files.append(mark.is_file())
            return 0 if mark.is_file() else code
        def validate(attempt):
            if (fixture/"judge.py").is_file():
                check=subprocess.run([sys.executable,"-B",str(fixture/"judge.py"),str(work),str(expdir),str(sb)],cwd=work,env=env,capture_output=True,text=True,timeout=75)
                feedback=(check.stdout+check.stderr).strip()
                (expdir/f"judge-{attempt}.txt").write_text(feedback+"\n")
                return [check.returncode==0],feedback[-1000:]
            if (fixture/"starter/go.mod").is_file(): project_cmd=["go","test","./..."]
            elif (fixture/"acceptance.mjs").is_file():project_cmd=["node","--test"]
            else:project_cmd=[sys.executable,"-B","-m","unittest","discover"]
            js=(fixture/"acceptance.mjs").is_file()
            test=(fixture/("acceptance.mjs" if js else "acceptance.py")).read_text()
            oracle=["node","--input-type=module","-"] if js else [sys.executable,"-B","-c",test]
            checks=[]; errors=[]
            for name,command,stdin in [("project",project_cmd,None),("acceptance",oracle,test if js else None)]:
                try:
                    res=subprocess.run([*prefix,*command],input=stdin,cwd=work,env=env,capture_output=True,text=True,timeout=55)
                    ok=res.returncode==0;msg=res.stdout+res.stderr
                except subprocess.TimeoutExpired:ok=False;msg="Validation timed out."
                (expdir/f"{name}-{attempt}.txt").write_text(msg)
                checks.append(ok)
                if not ok:errors.append(msg[-1100:])
            return checks,"\n".join(errors)
        with (expdir/"pi-output.txt").open("w") as output:
            cli=0
            phases=[]
            for index,prompt in enumerate(prompts,1):
                cli=guarded([*cmd,prompt],output)
                phase=fixture/f"judge-phase{index}.py"
                if phase.is_file():
                    measure=subprocess.run([sys.executable,"-B",str(phase),str(work),str(expdir),str(sb)],cwd=work,env=env,capture_output=True,text=True,timeout=45)
                    (expdir/f"phase{index}.txt").write_text(measure.stdout+measure.stderr)
                    phases.append(measure.returncode==0)
                if cli:break
            checks,feedback=validate(1);attempts=1
            if not cli and not all(checks) and time.time()+4<time_limit and not (fixture/"no-repair").exists():
                attempts=2
                cli=guarded([*cmd,"验收发现以下问题。请按原规格修复并重新验证。\n"+feedback+("\n上次已成功写回同一内容四次，请根据验收定位下一处改动。" if any(guard_files) else "")],output)
                checks,feedback=validate(2)
        checks=phases+checks
        wall=time.monotonic()-began
        with log.open("rb") as f:f.seek(offset);lines=f.read().decode(errors="replace").splitlines()
        eng=private.engine_metrics(lines)
        (expdir/"engine.txt").write_text("\n".join(l for l in lines if "Started ·" in l or "Done ·" in l))
        ev=[json.loads(s) for s in meter.read_text().splitlines()] if meter.exists() else []
        responses=[x for x in ev if x["event"]=="response"];requests=[x for x in ev if x["event"]=="request"]
        toks=[x["output"] for x in responses];names=[x["name"] for x in ev if x["event"]=="tool"]
        result=dict(case=case,variant=variant,label=label,run_dir=str(expdir),cli_exit=cli,checks=checks,passed=all(checks) and cli==0 and bool(eng),
            stalls=sum(guard_files),attempts=attempts,warmup_wall_s=warm_s,wall_s=round(wall,3),load_s=round(prep,3),tokens=sum(toks),pi_tokens=toks,engine=eng,
            tps=round(sum(toks)/wall,2),aligned=toks==[t["output"] for t in eng],
            all_high=bool(eng) and all(t["reasoning"]==["high","on"] for t in eng),
            input0=eng[0]["input"] if eng else None,input_max=max((t["input"] for t in eng),default=0),
            ttft0=eng[0]["ttft_s"] if eng else None,tool_calls=len(names),tool_names=dict(Counter(names)),turns=len(eng),
            reason_chars=sum(x["reason_chars"] for x in responses),length_stops=sum(x["stop"]=="length" for x in responses),
            replayed_thought_chars=sum(x.get("previous_reason_chars",0) or 0 for x in requests),runtime=snapshot,
            session_audit=session_audit(str(expdir)) if (expdir/"session.jsonl").exists() else None)
        dump(expdir/"result.json",result)
        print(datetime.datetime.now().strftime("%H:%M:%S"),"END",case,variant,result["passed"],result["wall_s"],result["tokens"],len(eng),flush=True)
    finally:
        unload()
        if work.exists():work.rename(expdir/"work")
        cache=root/"cache"/expdir.name
        if cache.is_dir() and not cache.is_symlink():shutil.rmtree(cache)

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("label");a.add_argument("variant");a.add_argument("cases",nargs="+");a.add_argument("--limit",type=int,default=290);v=a.parse_args()
    for case in v.cases:
        with (root/"accelerator.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            run(case,v.variant,v.label,v.limit)
