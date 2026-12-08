import json
import random
import subprocess
import sys
import unittest
from calendar_core import free_slots, merge_busy


class Acceptance(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(free_slots(7, 48, iter([(20, 22), (0, 7), (29, 29)]), 9, 7),
                         [(7, 16), (28, 37), (35, 44)])
        self.assertEqual(free_slots(1430, 1440, [], 10), [(1430, 1440)])

    def test_against_enumeration(self):
        rng = random.Random(2401)
        for _ in range(80):
            start, end = rng.randrange(24), rng.randrange(70, 100)
            step, length = rng.randrange(1, 8), rng.randrange(1, 13)
            busy = [(a, a + rng.randrange(0, 18)) for a in (rng.randrange(-20, 110) for _ in range(10))]
            expected = [(t, t+length) for t in range(start, end-length+1, step)
                        if all(a == b or t+length <= a or b <= t for a,b in busy)]
            self.assertEqual(free_slots(start, end, iter(busy), length, step), expected)

    def test_errors(self):
        for args in [(0,0,[],1),(-1,20,[],1),(0,1450,[],1),(0,10,[],True),(0,10,[],1,0),
                     (0,10,[(9,5)],1),(0,10,[(1,False)],1),(0,10,[(2,)],1)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                free_slots(*args)
        self.assertEqual(merge_busy([(8,11),(1,8)]), [(1,11)])

    def test_cli(self):
        def run(s):
            return subprocess.run([sys.executable, "cli.py"], input=s, capture_output=True, text=True)
        p=run(json.dumps(dict(start=3,end=16,busy=[],duration=4,step=4)))
        self.assertEqual((p.returncode,json.loads(p.stdout)),(0,[[3,7],[7,11],[11,15]]))
        bad=run('{"start":2}')
        self.assertEqual((bad.returncode,bad.stdout.strip()),(2,""))


unittest.main()
