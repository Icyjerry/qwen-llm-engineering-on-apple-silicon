import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from store import JobStore


class Acceptance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "queue.json"
        self.path.write_text(json.dumps([{"id":"b","payload":{"n":1}},{"id":"a","payload":False}]))
        self.x = JobStore(self.path)
        self.y = JobStore(self.path)

    def test_lease_state(self):
        b = self.x.claim(2, 3)
        self.assertEqual((b["id"],b["payload"]),("b",{"n":1}))
        self.assertIsInstance(b["lease"],str)
        self.assertTrue(b["lease"])
        a = self.y.claim(4,10)
        self.assertIs(a["payload"],False)
        self.assertIsNone(self.x.claim(4,10))
        self.assertEqual(self.y.pending(), ["b","a"])
        with self.assertRaises(ValueError): self.y.ack("b",b["lease"],5)
        new = self.x.claim(5, 2)
        self.assertEqual(new["id"],"b")
        self.assertNotEqual(new["lease"], b["lease"])
        with self.assertRaises(ValueError): self.x.ack("b",b["lease"],5)
        self.y.ack("b",new["lease"],6)
        self.assertEqual(self.x.pending(),["a"])
        self.x.ack("a",a["lease"],12)
        self.assertIsNone(self.y.claim(100,3))
        with self.assertRaises(ValueError): self.x.ack("a",a["lease"],12)
        with self.assertRaises(ValueError): self.y.enqueue("b",7)

    def test_bounds_and_preservation(self):
        for now,ttl in [(True,2),(-1,2),(0,0),(0,False),(1,1.3)]:
            with self.subTest(now=now,ttl=ttl),self.assertRaises(ValueError):
                self.x.claim(now,ttl)
        self.assertEqual(self.x.pending(),["b","a"])
        j=self.x.claim(1,2)
        for now in (True,-1,1.5):
            with self.assertRaises(ValueError):self.x.ack("b",j["lease"],now)
        with self.assertRaises(ValueError):self.y.ack("x","none",1)
        self.x.ack("b",j["lease"],1)
        self.y.enqueue("z",0)
        self.assertEqual(self.x.pending(),["a","z"])

    def test_cli(self):
        def run(*args):
            return subprocess.run([sys.executable,"cli.py",str(self.path),*args],capture_output=True,text=True)
        p=run("claim","2","8")
        self.assertEqual(p.returncode,0)
        j=json.loads(p.stdout)
        self.assertEqual(j["id"],"b")
        good=run("ack","b",j["lease"],"9")
        self.assertEqual(good.returncode,0)
        json.loads(good.stdout)
        for args in [("ack","b",j["lease"],"9"),("claim","na","1"),("unknown",)]:
            bad=run(*args)
            self.assertEqual((bad.returncode,bad.stdout.strip()),(2,""))
            self.assertTrue(bad.stderr.strip())


unittest.main()
