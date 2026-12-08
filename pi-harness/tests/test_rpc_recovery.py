"""Exercise the real Pi CLI against a local deterministic replay of a repeated-write failure."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import secrets
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = Path(__file__).resolve().parents[1]
MODEL = "Qwen4-35B-A3B-oQ4e-Splash"


@unittest.skipUnless(shutil.which("pi"), "Pi CLI required for the protocol test")
class RealPiControlFlow(unittest.TestCase):
    def test_duplicate_write_yields_to_verifier_and_keeps_old_session_during_fresh_repair(self):
        calls = []
        class Replay(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                repairing = any(m["role"]=="user" and "独立验收进程退出码" in json.dumps(m["content"],ensure_ascii=False)
                                for m in payload["messages"])
                last = payload["messages"][-1]
                done = repairing and last["role"]=="tool"
                n = len(calls)+1
                calls.append((repairing, payload.get("reasoning_effort")))
                if not repairing and n>9: done = True
                if done:
                    delta = {"role":"assistant","content":"已完成。"};reason="stop"
                else:
                    args = {"path":"done.json","content":'{"finished":true}'} if repairing else {"path":"flag.txt","content":"READY"}
                    delta = {"role":"assistant","tool_calls":[{"index":0,"id":f"call_{n}","type":"function",
                        "function":{"name":"write","arguments":json.dumps(args)}}]};reason="tool_calls"
                self.send_response(200);self.send_header("Content-Type","text/event-stream");self.end_headers()
                chunks = [{"choices":[{"index":0,"delta":delta,"finish_reason":None}]},
                          {"choices":[{"index":0,"delta":{},"finish_reason":reason}],
                           "usage":{"prompt_tokens":100,"completion_tokens":10,"total_tokens":110}}]
                try:
                    for chunk in chunks:
                        chunk.update(id=f"response_{n}",object="chat.completion.chunk",created=1,model=MODEL)
                        self.wfile.write(("data: "+json.dumps(chunk)+"\n\n").encode())
                    self.wfile.write(b"data: [DONE]\n\n");self.wfile.flush()
                except (BrokenPipeError,ConnectionResetError): pass
        server=ThreadingHTTPServer(("127.0.0.1",0), Replay)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as temp:
                d=Path(temp);agent=d/"agent";agent.mkdir();repo=d/"repo";repo.mkdir()
                provider={"baseUrl":f"http://127.0.0.1:{server.server_port}/v1","api":"openai-completions",
                          "apiKey":secrets.token_hex(16),"models":[{"id":MODEL,"name":MODEL,"reasoning":False,"input":["text"],
                          "contextWindow":65536,"maxTokens":32768,"cost":{"input":0,"output":0,"cacheRead":0,"cacheWrite":0}}]}
                (agent/"models.json").write_text(json.dumps({"providers":{"omlx":provider}}))
                (agent/"settings.json").write_text(json.dumps({"defaultModel":MODEL,"defaultProvider":"omlx","defaultThinkingLevel":"high"}))
                env={**os.environ,"PI_LOCAL_STATE":str(d/"state"),"PI_CODING_AGENT_DIR":str(agent),"PI_OFFLINE":"1"}
                judge="import json,pathlib;assert pathlib.Path('flag.txt').read_text()=='READY';assert json.loads(pathlib.Path('done.json').read_text())=={'finished':True}"
                run=subprocess.run([str(HERE/"pi-qwen"),"run","--task","完成本地协议演练","--guard-writes","--tries","2","--",
                                    sys.executable,"-c",judge],cwd=repo,env=env,capture_output=True,text=True,timeout=35)
                state=json.loads(next((d/"state/runs").glob("*/state.json")).read_text())
                self.assertEqual(run.returncode,0,run.stderr[-800:])
                self.assertEqual(state.get("repeated_writes"),[1],f"wire turns {calls}; state {state['stage']}")
                self.assertEqual([x["exit"] for x in state["checks"]],[1,0])
                self.assertEqual(state["used"],2)
                state_dir=next((d/"state/runs").iterdir())
                self.assertTrue((state_dir/"pi.jsonl").is_file())
                self.assertEqual(state["session_file"],"pi-after-stall-1.jsonl")
                repaired=[json.loads(r) for r in (state_dir/state["session_file"]).read_text().splitlines()]
                users=[r["message"] for r in repaired if r.get("message",{}).get("role")=="user"]
                self.assertEqual(len(users),1)
                self.assertIn("完成本地协议演练",json.dumps(users,ensure_ascii=False))
                self.assertTrue(all(x[1]=="high" for x in calls))
        finally:
            server.shutdown();server.server_close()


if __name__=="__main__": unittest.main()
