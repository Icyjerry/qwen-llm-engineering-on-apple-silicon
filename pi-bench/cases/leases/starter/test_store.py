from pathlib import Path
import tempfile
import unittest
from store import JobStore


class StoreTest(unittest.TestCase):
    def test_order_and_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            store = JobStore(Path(directory) / "jobs.json")
            store.enqueue("b", False)
            store.enqueue("a", 0)
            self.assertEqual(store.pending(), ["b", "a"])
            with self.assertRaises(ValueError):
                store.enqueue("b", 42)
