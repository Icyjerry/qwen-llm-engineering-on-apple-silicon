"""Run both arms through a separate, loopback-only instance of the installed oMLX."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request

from locations import splash_release, omlx_cli
from run import api as daily_api
from summarize import total

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("checkout",type=Path,help="traced and built Splash 1.7.8 checkout")
parser.add_argument("study",type=Path,help="directory prepared by branch_rerank_build.py")
args=parser.parse_args()
study=args.study.resolve()
bench=Path(__file__).resolve().parent
repo=args.checkout.resolve()
settings_file=Path(os.environ.get("OMLX_SETTINGS",Path.home()/".omlx/settings.json")).expanduser()
base=settings_file.parent
pi_home=Path(os.environ.get("PI_CODING_AGENT_DIR",Path.home()/".pi/agent")).expanduser()
official=splash_release()
sub=study/"pi"
omlx=sub/"omlx"
agent=sub/"agent"
runtime=sub/"runtime"
model="Qwen4-35B-A3B-oQ4e-Splash"
plan=json.loads((bench.parent/"data/branch-policy.json").read_text())
shader=study/(plan["shader"]+".metal")
if hashlib.sha256(shader.read_bytes()).hexdigest()!=plan["sha256"]:
    raise SystemExit("Generated shader differs from the published policy")
if sub.exists():
    raise SystemExit("Use a new study directory for each paired replay")
os.umask(0o077)
for path in (omlx, agent, runtime/"engine"): path.mkdir(parents=True,exist_ok=True)
def save(path, data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,indent=2)+"\n")
    tmp.replace(path)

# Both arms run one binary. Only draft_select_tree switches its shader library.
target=runtime/"engine/splash"
if not target.exists():
    impl=(study/"MetalBackend.mm").read_text()
    mark="        impl_->hostStepLibraryPath ="
    assert impl.count(mark)==1
    impl=impl.replace(mark,'''        if (const char *path = std::getenv("SPLASH_PI_BRANCH_AUDIT")) {
            FILE *stamp = std::fopen(path, "a");
            if (!stamp) throw MetalBackendError("could not record trial shader");
            std::fprintf(stamp, "%s\\n", impl_->piLibrary ? std::getenv("SPLASH_PI_BRANCH_SOURCE") : "release");
            std::fclose(stamp);
        }
'''+mark)
    (sub/"MetalBackend.mm").write_text(impl)
    identity="pi-tree-"+hashlib.sha256(impl.encode()).hexdigest()[:24]
    (sub/"BuildIdentity.hpp").write_text(f'#define SPLASH_BUILD_ID "{identity}"\n')
    cc=["xcrun","-sdk","macosx","clang++","-O3","-std=c++20","-fobjc-arc","-mmacosx-version-min=26.4",
        "-I"+str(repo/"runtime"),"-I"+str(repo/"runtime/metal")]
    subprocess.run([*cc,"-c",sub/"MetalBackend.mm","-o",sub/"backend.o"],check=True)
    subprocess.run([*cc,"-include",sub/"BuildIdentity.hpp",repo/"runtime/main.mm",sub/"backend.o",
                    repo/"build/engine/libsplash.a","-framework","Foundation","-framework","Metal",
                    "-framework","IOKit","-framework","IOSurface","-o",target],check=True)
for name in ("install","server"):
    if not (runtime/name).exists():
        shutil.copytree(official/name,runtime/name,ignore=shutil.ignore_patterns("__pycache__"))
for name in ("python","release.json","LICENSE","THIRD_PARTY_NOTICES","engine/splash.metallib","engine/host-step.metallib"):
    if not (runtime/name).exists(): (runtime/name).symlink_to(official/name)

launcher=sub/"splash"
launcher.write_text(f"""#!/usr/bin/python3
import json, os, sys
from pathlib import Path
a=sys.argv[1:]
env=dict(os.environ)
env.pop("SPLASH_PI_BRANCH_SOURCE",None)
if a[:1]==["serve"] and "--model" in a and a[a.index("--model")+1].startswith("omlx/Qwen4-35B-A3B-oQ4e-Splash-"):
    state=json.loads(Path({str(sub/"active.json")!r}).read_text())
    env["SPLASH_PI_BRANCH_AUDIT"]=state["audit"]
    if state["arm"]=="B": env["SPLASH_PI_BRANCH_SOURCE"]={str(shader)!r}
    if "--persistent-cache" in a: a+=["--cache-dir",state["cache"]]
    a+=["--verify-rows","all","--ple-memory","off","--expert-memory","off"]
python={str(runtime/"python/bin/python3")!r}
os.execve(python,[python,"-B","-u",{str(runtime/"install/launcher.py")!r},*a],env)
""")
launcher.chmod(0o700)
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
url=f"http://127.0.0.1:{port}"
key=secrets.token_urlsafe(32)
daily=json.loads(settings_file.read_text())
cfg={k:daily[k] for k in ("server","model","memory","scheduler","cache","sampling","logging","idle_timeout") if k in daily}
cfg["server"].update(host="127.0.0.1",port=port)
cfg["auth"]=dict(api_key=key,secret_key=secrets.token_urlsafe(32),skip_api_key_verification=False,
                 allow_unauthenticated_inference=False,sub_keys=[])
cfg["integrations"]={k:v for k,v in daily["integrations"].items() if k.startswith("splash_")}
cfg["integrations"]["splash_path"]=str(launcher)
save(omlx/"settings.json",cfg)
model_cfg=json.loads((base/"model_settings.json").read_text())
model_cfg["models"]={model:model_cfg["models"][model]}
save(omlx/"model_settings.json",model_cfg)
provider=json.loads((pi_home/"models.json").read_text())["providers"]["omlx"]
provider.update(baseUrl=url+"/v1",apiKey=key)
save(agent/"models.json",{"providers":{"omlx":provider}})
save(agent/"settings.json",{"defaultProvider":"omlx","defaultModel":model,"defaultThinkingLevel":"high"})
raw=sub/"measurements"
def api(route, body=None):
    request=urllib.request.Request(url+route, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    with urllib.request.urlopen(request,timeout=180) as response:return json.load(response)
def during(signal_number,frame): raise KeyboardInterrupt
signal.signal(signal.SIGTERM,during)
records=[]
status=sub/"progress.json"
server_env=dict(os.environ, OMLX_BASE_PATH=str(omlx), PYTHONDONTWRITEBYTECODE="1", HF_HUB_OFFLINE="1", PI_OFFLINE="1")
save(sub/"active.json",dict(arm="A",cache=str(sub/"cache-startup"),audit=str(sub/"startup-shader")))
app=open(sub/"server.log","a")
server=subprocess.Popen([str(omlx_cli()),"serve","--base-path",omlx,
                         "--host","127.0.0.1","--port",str(port)],stdout=app,stderr=subprocess.STDOUT,
                         env=server_env,start_new_session=True)
final={}
try:
    for i in range(120):
        if server.poll() is not None: raise RuntimeError("Private oMLX exited at startup")
        try:
            if api("/health").get("pid"):break
        except OSError:pass
        time.sleep(1)
    else:raise RuntimeError("Private oMLX startup timed out")
    assert api("/health")["pid"]!=daily_api("/health")["pid"]
    private_models=api("/admin/api/models")["models"]
    cfg=next(m["settings"] for m in private_models if m["id"]==model)
    assert cfg["max_context_window"]==65536 and cfg["enable_thinking"] and cfg["chat_template_kwargs"]["reasoning_effort"]=="high"
    expected=cfg["dflash_draft_model"]
    for idx,(arm,case) in enumerate(plan["order"],1):
        if any(m["loaded"] for m in daily_api("/admin/api/models")["models"]):
            raise RuntimeError("The daily oMLX has loaded a separate model")
        if any(m["loaded"] for m in api("/admin/api/models")["models"]):
            api("/admin/api/models/"+model+"/unload",{})
        cache=sub/f"cache-{idx}"
        audit=sub/f"shader-{idx}.txt"
        save(sub/"active.json",dict(arm=arm,cache=str(cache),audit=str(audit)))
        label=study.name+f"-{idx}{arm}"
        print("starting",idx,arm,case,flush=True)
        subprocess.run([sys.executable,"-B",bench/"run.py","--label",label,"--cases",case,
                        "--agent-dir",agent,"--stable-workspace"],check=True,
                        env=dict(os.environ, PI_OFFLINE="1", PI_TELEMETRY="0", PI_BENCH_EXPECT_DRAFT=expected,
                                 OMLX_SETTINGS=str(omlx/"settings.json"), OMLX_PORT=str(port), PI_BENCH_DATA=str(raw)))
        matches=list((raw/"runs").glob("*-"+label+"-"+case+"/result.json"))
        assert len(matches)==1
        result=json.loads(matches[0].read_text())
        assert Path(result["runtime"]["native_path"]).resolve()==target.resolve()
        assert result["runtime"]["splash_launcher"]==str(launcher)
        assert result["runtime"]["context"]==65536 and result["runtime"]["temperature"]==0
        markers=audit.read_text().splitlines()
        assert markers and set(markers)==({str(shader)} if arm=="B" else {"release"})
        records.append(dict(index=idx,arm=arm,case=case,path=str(matches[0]),checks=result["checks"],
                            cli_exit=result["cli_exit"],seconds=result["wall_s"],tps=result["end_to_end_tps"],
                            tokens=result["tokens"],high=result["all_high"],aligned=result["aligned"]))
        save(status,records)
        api("/admin/api/models/"+model+"/unload",{})
    for group in ("beacon","leases","all"):
        typed=[r for r in records if group=="all" or r["case"]==group]
        arms={a:[json.loads(Path(r["path"]).read_text()) for r in typed if r["arm"]==a] for a in "AB"}
        both=[i for i,(a,b) in enumerate(zip(arms["A"],arms["B"]))
              if all(all(r["checks"]) and r["cli_exit"]==0 for r in (a,b))]
        # Pair by case and repetition even in the pooled group.
        if group=="all":
            arms={a:sorted(arms[a],key=lambda r:(r["case"],r["time"])) for a in "AB"}
            both=[i for i,(a,b) in enumerate(zip(arms["A"],arms["B"]))
                  if all(all(r["checks"]) and r["cli_exit"]==0 for r in (a,b))]
        final[group]={"all":{a:total(rows) for a,rows in arms.items()},"paired_count":len(both),
                      "both_passed":{a:total([rows[i] for i in both]) for a,rows in arms.items()} if both else {}}
    save(sub/"results.json",final)
finally:
    try:
        if any(m["loaded"] for m in api("/admin/api/models")["models"]): api("/admin/api/models/"+model+"/unload",{})
    except OSError: pass
    if server.poll() is None:
        os.killpg(server.pid,signal.SIGTERM)
        try: server.wait(timeout=15)
        except subprocess.TimeoutExpired: os.killpg(server.pid,signal.SIGKILL);server.wait()
    app.close()
    (agent/"models.json").unlink(missing_ok=True)
    (omlx/"settings.json").unlink(missing_ok=True)
