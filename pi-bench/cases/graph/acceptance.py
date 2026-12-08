import copy
import json
import subprocess
import sys
import unittest
from planner import plan, ready_jobs


class Acceptance(unittest.TestCase):
    def test_waves_and_order(self):
        g={"z":[],"a":[],"d":["a","a"],"c":[],"k":["d","z"],"j":["c"]}
        original=copy.deepcopy(g)
        self.assertEqual(plan(g,2),[["a","c"],["d","j"],["z"],["k"]])
        self.assertEqual(g,original)
        self.assertEqual(ready_jobs(g,["a","c"]),["d","j","z"])

    def test_completed(self):
        g={"a":["b","unlisted"],"b":["a"],"c":["external","b"]}
        self.assertEqual(plan(g,3,["a","external"]),[["b"],["c"]])
        self.assertEqual(plan({},1,["external"]),[])
        self.assertEqual(plan({"x":["missing"]},1,["x"]),[])

    def test_errors(self):
        with self.assertRaisesRegex(ValueError,"external"):
            plan({"x":["external"]},1)
        with self.assertRaisesRegex(ValueError,"red|blue"):
            plan({"red":["blue"],"blue":["red"],"green":[]},2)
        for w in (True,0,-1,1.2):
            with self.subTest(w=w), self.assertRaises(ValueError): plan({},w)

    def test_cli(self):
        def run(x):
            return subprocess.run([sys.executable,"cli.py"],input=x,text=True,capture_output=True)
        ok=run(json.dumps({"dependencies":{"b":["ext"],"a":[]},"completed":["ext"],"workers":2}))
        self.assertEqual((ok.returncode,json.loads(ok.stdout)),(0,[["a","b"]]))
        failed=run(json.dumps({"dependencies":{"cycle":["cycle"]},"workers":2}))
        self.assertEqual((failed.returncode,failed.stdout.strip()),(2,""))
        self.assertIn("cycle",failed.stderr)


unittest.main()
