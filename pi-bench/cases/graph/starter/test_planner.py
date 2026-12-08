import unittest
from planner import ready_jobs


class PlannerTests(unittest.TestCase):
    def test_ready(self):
        self.assertEqual(ready_jobs({"a": [], "b": ["a"], "c": []}, ["a"]), ["b", "c"])
