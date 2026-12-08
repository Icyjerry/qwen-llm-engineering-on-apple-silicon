import contextlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
from bench_packet import detect
from code_view import view
from compare import brief, compare, compare_pi_log, read_rows
from source_anchors import anchors


class Measures(unittest.TestCase):
    def setUp(self):
        self.root=tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.p=Path(self.root.name)
        def row(c,n,v,ok,t):return dict(case=c,round=n,variant=v,passed=ok,wall_s=t,tokens=100,decode_s=1,decode_tokens=90)
        self.rows=[row("big",1,"base",1,100),row("big",1,"try",1,120),row("short",1,"base",1,10),row("short",1,"try",1,1),
                   row("fail",1,"base",1,8),row("fail",1,"try",0,1),row("extra",2,"try",1,4)]
        (self.p/"runs.json").write_text(json.dumps(self.rows))

    def test_paired_reliability_and_weighted_wall(self):
        x=compare(self.rows,"base","try")
        self.assertEqual(x["all_runs"]["try"]["runs"],4)
        self.assertEqual(x["all_runs"]["try"]["passed"],3)
        self.assertEqual(x["matched"]["both_pass"],2)
        self.assertEqual(x["matched"]["baseline_only_pass"],1)
        self.assertEqual(x["matched"]["unpaired_candidate"],1)
        self.assertAlmostEqual(x["matched"]["both_pass_time_saved_pct"],-10)
        self.assertEqual(x["all_runs"]["base"]["pooled_decode_tps"],90)
        self.assertAlmostEqual(x["all_runs"]["try"]["end_to_end_tps"],400/126)
        summary=brief(x)
        self.assertIn("等待时间增加 10.0%",summary)
        self.assertIn("仅基线通过 1",summary)
        self.assertIn("候选 1 次",summary)

    def test_reject_ambiguous_or_bad_values(self):
        for bad in [self.rows+[self.rows[0]], [{**self.rows[0],"wall_s":float("nan")},*self.rows[1:]],
                    [{**self.rows[0],"tokens":True},*self.rows[1:]], [{**self.rows[0],"passed":"maybe"},*self.rows[1:]]]:
            with self.subTest(bad=bad[0]),self.assertRaises(ValueError):compare(bad,"base","try")
        only=[{**r,"passed":False} for r in self.rows]
        self.assertIsNone(compare(only,"base","try")["matched"]["both_pass_speedup"])
        self.assertIn("无法计算可比耗时",brief(compare(only,"base","try")))

    def test_csv_jsonl_and_missing_optional_fields(self):
        f=self.p/"m.csv";f.write_text("\ufeffcase,round,variant,passed,wall_s\nz,1,base,true,5\nz,1,try,timeout,2\n")
        x=compare(read_rows(f),"base","try")
        self.assertNotIn("end_to_end_tps",x["all_runs"]["try"])
        g=self.p/"m.jsonl";g.write_text("\n".join(map(json.dumps,self.rows)))
        self.assertEqual(read_rows(g),self.rows)

    def test_native_pi_rows_require_identifiable_repeats_and_report_alignment(self):
        x={"case":"go","label":"a","checks":[True,True],"cli_exit":0,"wall_s":10,"pi_tokens":[100,50],
           "token_span":148,"decode_s":1,"aligned":True,"all_high":True}
        y={**x,"label":"b","checks":[True,False],"aligned":False}
        r=compare_pi_log([x,y],"a","b")
        self.assertEqual(r["matched"]["baseline_only_pass"],1)
        self.assertEqual(r["all_runs"]["a"]["tokens"],150)
        self.assertEqual(r["pi_audit"]["b"]["unaligned"],1)
        with self.assertRaisesRegex(ValueError,"explicit round"):compare_pi_log([x,x,y],"a","b")
        z=compare_pi_log([{**x,"round":1},{**x,"round":2},{**y,"round":2}],"a","b")
        self.assertEqual(z["matched"]["unpaired_baseline"],1)

    def test_only_explicit_single_table_is_prefetched(self):
        a=detect(self.p,"分析 runs.json，比较 base（基线）和 try。结果写 report.json")
        self.assertEqual(a["baseline"],"base")
        for s in ["比较 runs.json 的 base 和 try","比较 runs.json，基线为 unknown，候选为 try",
                  "比较 ../runs.json 的 base（基线）和 try","比较 runs.json 的 base（基线）和 try（基线）"]:
            with self.subTest(s=s):self.assertIsNone(detect(self.p,s))
        (self.p/"link.json").symlink_to(self.p/"runs.json")
        self.assertIsNone(detect(self.p,"比较 link.json 的 base（基线）和 try"))
        (self.p/"second.json").write_text(json.dumps(self.rows))
        self.assertIsNone(detect(self.p,"比较 runs.json、second.json 的 base（基线）和 try"))
        (self.p/"含 空格.csv").write_text("case,round,variant,passed,wall_s\nz,1,base,true,1\nz,1,try,true,2\n")
        self.assertEqual(detect(self.p,'比较“含 空格.csv”的 base（基线）和 try')["matched"]["both_pass"],1)


class Sources(unittest.TestCase):
    def test_explicit_repo_search_finds_late_source_and_skips_symlinks(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/"repo";root.mkdir()
            for i in range(6):
                (root/f"a{i}.go").write_text("package simple\n")
            (root/"zz.go").write_text("package simple\nfunc late_symbol() {}\n")
            (root/"large.go").write_text("x"*800000)
            outside=Path(t)/"outside.go";outside.write_text("func late_symbol() {}\n")
            (root/"x.go").symlink_to(outside)
            with patch("code_view.MAX_FILES",2):
                x=view(root,[],["late_symbol"],search_large=True)
            self.assertTrue(x["candidate_prefilter"])
            self.assertTrue(x["partial_scan"])
            self.assertEqual([(r["file"],r["line"]) for r in x["line_matches"]],[("zz.go",2)])
    def test_prompt_locations_are_scoped_and_contain_no_source_body(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            (root/"trace.py").write_text("def canonical_key(q):\n    return 'unrelated private implementation'\n")
            hint=anchors(root,"追踪源码中的 canonical_key 调用。")
            self.assertIn("trace.py:1-2",hint)
            self.assertNotIn("private implementation",hint)
            self.assertEqual(anchors(root,"写一首关于 canonical_key 的诗。"),"")

    def test_scoped_lookup(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)
            (d/"a.py").write_text("raise RuntimeError('never import me')\nclass A:\n    @property\n    def value(self):\n        return 7\n")
            (d/"k.metal").write_text("kernel void add_tiles() {}\n")
            (d/"private_key.py").write_text("def value():pass\n")
            x=view(d,["a.py"],["A.value"],body=True,refs=True)
            self.assertEqual((x["definitions"][0]["line"],x["definitions"][0]["end"]),(3,5))
            self.assertIn("return 7",x["definitions"][0]["excerpt"])
            self.assertEqual(view(d,["k.metal"],["add_tiles"])["line_matches"][0]["line"],1)
            self.assertEqual(view(d,["a.py"],["missing"])["not_found_in_scan"],["missing"])
            for name in ["../a.py","private_key.py",".hidden/a.py"]:
                with self.assertRaises(ValueError):view(d,[name],["value"])
            (d/"link.py").symlink_to(d/"a.py")
            self.assertTrue(view(d,["link.py"],["value"])["partial_scan"])

    def test_ignored_and_bounded(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            subprocess.run(["git","init","-q"],cwd=root,check=True)
            (root/".gitignore").write_text("ignored.py\n")
            (root/"ignored.py").write_text("def ignored():pass")
            (root/"live.py").write_text("def read():\n"+"    pass\n"*70)
            self.assertEqual(view(root,[],[])["paths"],["live.py"])
            x=view(root,[],["read"],body=True)
            self.assertTrue(x["definitions"][0]["excerpt_cut"])


class Runs(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.repo=self.root/"project with spaces";self.repo.mkdir()
        self.bin=self.root/"bin";self.bin.mkdir()
        self.state=self.root/"private state"
        self.env={**os.environ,"PI_LOCAL_STATE":str(self.state),"PATH":str(self.bin)+os.pathsep+os.environ["PATH"]}
        self.cli=[str(HERE/"pi-qwen"),"run"]
    def fake(self,source):
        p=self.bin/"pi";p.write_text("#!"+sys.executable+"\n"+source);p.chmod(0o700)
    def invoke(self,args,cwd=None):
        return subprocess.run(self.cli+args,cwd=cwd or self.repo,env=self.env,capture_output=True,text=True,timeout=15)
    def record(self):
        p=next((self.state/"runs").glob("*/state.json"));return p,json.loads(p.read_text())
    def test_retry_with_same_session_and_verifier(self):
        self.fake("import sys,pathlib\np=pathlib.Path('calls');a=(p.read_text() if p.exists() else '');p.write_text(a+'x');\n"
                  "assert '--thinking' in sys.argv and sys.argv[sys.argv.index('--thinking')+1]=='high'\n"
                  "pathlib.Path('sessions').open('a').write(sys.argv[sys.argv.index('--session')+1]+'\\n')\n"
                  "if a: assert 'required marker' in sys.argv[-1];pathlib.Path('done').touch()\n")
        check=[sys.executable,"-c","import pathlib,sys;print('required marker');sys.exit(not pathlib.Path('done').exists())"]
        r=self.invoke(["--task","完成任务","--tries","2","--",*check])
        self.assertEqual(r.returncode,0,r.stderr)
        p,s=self.record();self.assertEqual([x["exit"] for x in s["checks"]],[1,0])
        self.assertEqual(len(set((self.repo/"sessions").read_text().splitlines())),1)
        self.assertEqual(p.stat().st_mode & 0o077,0)
        self.assertEqual(self.invoke(["--resume",p.parent.name],self.root).returncode,2)
        (self.repo/"done").unlink()
        self.assertEqual(self.invoke(["--resume",p.parent.name]).returncode,1)
        self.assertEqual(self.record()[1]["checks"][-1]["exit"],1)
    def test_timeout_and_resume_checks_before_new_model_work(self):
        self.fake("import pathlib,time\npathlib.Path('started').touch()\ntime.sleep(5)\n")
        r=self.invoke(["--task","x","--tries","1","--minutes",".012","--",sys.executable,"-c","import sys;sys.exit(0)"])
        self.assertEqual(r.returncode,124,r.stderr);p,s=self.record()
        self.assertEqual(s["stage"],"deadline");self.assertTrue((self.repo/"started").exists())
        self.assertEqual(self.invoke(["--resume",p.parent.name]).returncode,0)
        self.assertEqual(self.record()[1]["used"],1)
    def test_model_process_error_still_checks_actual_work(self):
        self.fake("import pathlib,sys\np=pathlib.Path('done')\n"
                  "if p.exists(): p.write_text('accepted')\n"
                  "else: p.write_text('partial')\n"
                  "sys.exit(9)\n")
        check=[sys.executable,"-c","from pathlib import Path; assert Path('done').read_text()=='accepted'"]
        r=self.invoke(["--task","完成任务","--tries","2","--",*check])
        self.assertEqual(r.returncode,0,r.stderr)
        _,state=self.record()
        self.assertEqual([entry["exit"] for entry in state["checks"]],[1,0])
        self.assertEqual(state["pi_errors"],[{"attempt":1,"exit":9},{"attempt":2,"exit":9}])
    def test_exhaustion_and_missing_check(self):
        self.fake("pass\n")
        r=self.invoke(["--task","x","--tries","2","--",sys.executable,"-c","raise SystemExit(5)"])
        self.assertEqual(r.returncode,1,r.stderr);self.assertEqual(self.record()[1]["stage"],"exhausted")
        self.assertEqual(self.invoke(["--task","x","--","nonexistent-test-runner-529"]).returncode,2)

    def test_concurrent_resume_and_detached_child_cleanup(self):
        self.fake("import pathlib,subprocess,sys,time\n"
                  "c=subprocess.Popen([sys.executable,'-c',\"import pathlib,time;time.sleep(1.5);pathlib.Path('orphan').touch()\"],start_new_session=True)\n"
                  "pathlib.Path('ready').touch();time.sleep(12)\n")
        proc=subprocess.Popen(self.cli+["--task","x","--tries","2","--",sys.executable,"-c","raise SystemExit(0)"],
                              cwd=self.repo,env=self.env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            until=time.monotonic()+5
            while not (self.repo/"ready").exists() and time.monotonic()<until:time.sleep(.025)
            self.assertTrue((self.repo/"ready").exists())
            p,_=self.record()
            self.assertEqual(self.invoke(["--resume",p.parent.name]).returncode,2)
            proc.send_signal(signal.SIGTERM)
            self.assertEqual(proc.wait(timeout=5),130)
            time.sleep(1.65)
            self.assertFalse((self.repo/"orphan").exists())
            self.assertEqual(self.record()[1]["stage"],"interrupted")
        finally:
            if proc.poll() is None:proc.terminate();proc.wait(timeout=4)

if __name__=="__main__": unittest.main()
