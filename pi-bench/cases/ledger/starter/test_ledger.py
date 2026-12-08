import unittest

from ledger import apply_events


class LedgerTests(unittest.TestCase):
    def test_credit_and_debit(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 8},
            {"id": "2", "kind": "debit", "account": "a", "amount": 10},
        ]
        self.assertEqual(apply_events(rows), {"a": -2})
