import json
import subprocess
import sys
import unittest
from ledger import apply_events


def event(id, kind, account, amount, **fields):
    return dict(id=id, kind=kind, account=account, amount=amount, **fields)


class Acceptance(unittest.TestCase):
    seed = event("01", "credit", "reserve", 42)
    move = event("02", "transfer", "reserve", 12, to="desk")

    def test_transfer_and_replay(self):
        rows = [self.seed, self.move, dict(reversed(list(self.move.items()))), self.seed,
                event("03", "transfer", "desk", 10, to="after")]
        self.assertEqual(apply_events(iter(rows)), {"reserve": 30, "desk": 2, "after": 10})

    def test_conflicts(self):
        for change in ({"to": "other"}, {"amount": 4}, {"account": "desk"}, {"kind": "debit"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                apply_events([self.seed, self.move, self.move | change])

    def test_validation(self):
        for change in ({"to": "reserve"}, {"amount": 43}, {"id": ""}, {"id": 2},
                       {"amount": False}, {"amount": 0}, {"amount": 1.5}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                apply_events([self.seed, self.move | change])
        self.assertEqual(apply_events([event("d", "debit", "new", 7)]), {"new": -7})

    def test_command(self):
        def run(lines):
            return subprocess.run([sys.executable, "cli.py"], input=lines, text=True, capture_output=True)
        source = json.dumps(self.seed) + "\n\n" + json.dumps(self.move) + "\n"
        ok = run(source)
        self.assertEqual(ok.returncode, 0)
        self.assertEqual(list(json.loads(ok.stdout).items()), [("desk", 12), ("reserve", 30)])
        for tail in ("{", json.dumps(self.move | {"to": "other"})):
            failed = run(source + tail)
            self.assertEqual((failed.returncode, failed.stdout.strip()), (2, ""))
            self.assertRegex(failed.stderr, r"(?<!\d)4(?!\d)")


unittest.main()
