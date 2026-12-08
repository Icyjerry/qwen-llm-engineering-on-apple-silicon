"""Loopback-only benchmark server using the unmodified release Splash binary and stock drafter."""
import json, os, secrets, signal, socket, subprocess, sys, time, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(os.environ["PI_HARNESS_PROJECT"]) / "pi-bench"))
from locations import omlx_cli, splash_release
root=Path(__file__).resolve().parent
cfgdir=root/"omlx"
agent=root/"agent"
for d in (cfgdir,agent,root/"logs",root/"trials",root/"variants",root/"fixtures"):
    d.mkdir(mode=0o700,exist_ok=True)
os.umask(0o077)
def save(p,v):
    t=p.with_suffix(".tmp");t.write_text(json.dumps(v,ensure_ascii=False,indent=2)+"\n");t.replace(p)
settings_file = Path(os.environ.get("OMLX_SETTINGS", Path.home()/".omlx/settings.json")).expanduser()
base = settings_file.parent
old = json.loads(settings_file.read_text())
with socket.socket() as s:s.bind(("127.0.0.1",0));port=s.getsockname()[1]
url=f"http://127.0.0.1:{port}"
key=secrets.token_urlsafe(32)
model="Qwen4-35B-A3B-oQ4e-Splash"
release=splash_release()
assert json.loads((release/"release.json").read_text())["version"]=="1.7.8"
wrapper=root/"splash"
wrapper.write_text(f"""#!/usr/bin/python3
import json,os,sys
from pathlib import Path
a=sys.argv[1:]
if a[:1]==["serve"] and "--model" in a and a[a.index("--model")+1].startswith("omlx/Qwen4-35B-A3B-oQ4e-Splash-"):
    if "--persistent-cache" in a:
        a+=["--cache-dir",str(Path({str(root)!r})/"cache"/(Path({str(root/"active")!r}).read_text().strip()))]
    a+=["--verify-rows","all","--ple-memory","off","--expert-memory","off"]
b={str(release/"python/bin/python3")!r}
os.execv(b,[b,"-B","-u",{str(release/"install/launcher.py")!r},*a])
""")
wrapper.chmod(0o700);(root/"active").write_text("startup")
cfg={k:old[k] for k in ("server","model","memory","scheduler","cache","sampling","logging","idle_timeout") if k in old}
cfg["server"].update(host="127.0.0.1",port=port)
cfg["auth"]=dict(api_key=key,secret_key=secrets.token_urlsafe(32),skip_api_key_verification=False,allow_unauthenticated_inference=False,sub_keys=[])
cfg["integrations"]={k:v for k,v in old["integrations"].items() if k.startswith("splash_")}
cfg["integrations"]["splash_path"]=str(wrapper);save(cfgdir/"settings.json",cfg)
settings=json.loads((base/"model_settings.json").read_text());settings["models"]={model:settings["models"][model]}
save(cfgdir/"model_settings.json",settings)
pi=Path(os.environ.get("PI_CODING_AGENT_DIR", Path.home()/".pi/agent")).expanduser()
provider=json.loads((pi/"models.json").read_text())["providers"]["omlx"];provider.update(baseUrl=url+"/v1",apiKey=key)
save(agent/"models.json",{"providers":{"omlx":provider}})
save(agent/"settings.json",json.loads((pi/"settings.json").read_text()))
def api(route,body=None):
    request=urllib.request.Request(url+route,data=None if body is None else json.dumps(body).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    with urllib.request.urlopen(request,timeout=120) as response:return json.load(response)
with (root/"logs/omlx.log").open("a") as log:
    server=subprocess.Popen([str(omlx_cli()),"serve","--base-path",cfgdir,"--host","127.0.0.1","--port",str(port)],stdout=log,stderr=subprocess.STDOUT,env=dict(os.environ,OMLX_BASE_PATH=str(cfgdir),PYTHONDONTWRITEBYTECODE="1",HF_HUB_OFFLINE="1"),start_new_session=True)
    awake=subprocess.Popen(["/usr/bin/caffeinate","-i","-w",str(os.getpid())])
    try:
        for _ in range(90):
            if server.poll() is not None:raise RuntimeError("Private oMLX stopped at startup")
            try:
                if api("/health")["pid"]:break
            except OSError:pass
            time.sleep(1)
        else:raise RuntimeError("Private oMLX did not start")
        info=next(x for x in api("/admin/api/models")["models"] if x["id"]==model)
        draft = Path(os.environ.get("PI_BENCH_EXPECT_DRAFT") or info["settings"]["dflash_draft_model"]).expanduser().resolve()
        if not (draft / "model.safetensors").is_file():
            raise RuntimeError("Set PI_BENCH_EXPECT_DRAFT to the local stock RadixArk DFlash2 directory")
        assert info["settings"]["enable_thinking"] and info["settings"]["chat_template_kwargs"]["reasoning_effort"]=="high" and info["settings"]["max_context_window"]==65536
        save(root/"endpoint.json",{"url":url,"pid":api("/health")["pid"],"draft_dir":str(draft),"model":model,"official_engine":str(release/"engine/splash"),"daily_launcher":old["integrations"]["splash_path"]})
        deadline=json.loads((root/"window.json").read_text())["deadline"]
        while time.time()<deadline and not (root/"stop").exists() and server.poll() is None:time.sleep(2)
    finally:
        try:
            if next(x for x in api("/admin/api/models")["models"] if x["id"]==model)["loaded"]:api("/admin/api/models/"+model+"/unload",{})
        except (OSError,StopIteration):pass
        if server.poll() is None:
            os.killpg(server.pid,signal.SIGTERM)
            try:server.wait(timeout=15)
            except subprocess.TimeoutExpired:os.killpg(server.pid,signal.SIGKILL);server.wait()
        awake.terminate();awake.wait()
