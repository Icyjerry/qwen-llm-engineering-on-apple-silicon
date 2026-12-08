import json
import os
import subprocess
import sys
import unittest

from ledger import apply_events, credit, debit, transfer

CLI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cli.py")


def run_cli(text):
    return subprocess.run(
        [sys.executable, CLI],
        input=text,
        capture_output=True,
        text=True,
    )


class LedgerTests(unittest.TestCase):
    def test_credit_and_debit(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 8},
            {"id": "2", "kind": "debit", "account": "a", "amount": 10},
        ]
        self.assertEqual(apply_events(rows), {"a": -2})

    def test_public_functions(self):
        balances = {}
        credit(balances, "a", 5)
        debit(balances, "a", 3)
        transfer(balances, "a", "b", 2)
        self.assertEqual(balances, {"a": 0, "b": 2})

    def test_transfer_moves_money(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 10},
            {"id": "2", "kind": "transfer", "account": "a", "to": "b", "amount": 4},
        ]
        self.assertEqual(apply_events(rows), {"a": 6, "b": 4})

    def test_transfer_insufficient_balance_is_atomic(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 3},
            {"id": "2", "kind": "transfer", "account": "a", "to": "b", "amount": 5},
        ]
        with self.assertRaises(ValueError):
            apply_events(rows)

    def test_transfer_to_self_rejected(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 5},
            {"id": "2", "kind": "transfer", "account": "a", "to": "a", "amount": 1},
        ]
        with self.assertRaises(ValueError):
            apply_events(rows)

    def test_identical_replay_ignored(self):
        event = {"id": "1", "kind": "credit", "account": "a", "amount": 5}
        self.assertEqual(apply_events([event, dict(event)]), {"a": 5})

    def test_replay_with_changed_fields_raises(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 5},
            {"id": "1", "kind": "credit", "account": "a", "amount": 6},
        ]
        with self.assertRaises(ValueError):
            apply_events(rows)

    def test_replay_of_transfer_with_changed_to_raises(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 5},
            {"id": "2", "kind": "transfer", "account": "a", "to": "b", "amount": 1},
            {"id": "2", "kind": "transfer", "account": "a", "to": "c", "amount": 1},
        ]
        with self.assertRaises(ValueError):
            apply_events(rows)

    def test_amount_must_be_positive_integer(self):
        for bad in (0, -1, 1.5, "3", True, False, None):
            rows = [{"id": "1", "kind": "credit", "account": "a", "amount": bad}]
            with self.assertRaises(ValueError):
                apply_events(rows)

    def test_id_must_be_non_empty_string(self):
        for bad in ("", None, 1, True):
            rows = [{"id": bad, "kind": "credit", "account": "a", "amount": 1}]
            with self.assertRaises(ValueError):
                apply_events(rows)

    def test_unknown_kind_rejected(self):
        rows = [{"id": "1", "kind": "merge", "account": "a", "amount": 1}]
        with self.assertRaises(ValueError):
            apply_events(rows)


class CliTests(unittest.TestCase):
    def test_success_prints_sorted_balances(self):
        text = "\n".join(
            [
                '{"id": "1", "kind": "credit", "account": "b", "amount": 5}',
                "",
                '{"id": "2", "kind": "credit", "account": "a", "amount": 3}',
                '{"id": "3", "kind": "transfer", "account": "b", "to": "a", "amount": 2}',
            ]
        ) + "\n"
        result = run_cli(text)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            json.loads(result.stdout), {"a": 5, "b": 3}
        )
        self.assertEqual(list(json.loads(result.stdout)), ["a", "b"])

    def test_blank_lines_skipped(self):
        text = '\n\n{"id": "1", "kind": "credit", "account": "a", "amount": 1}\n\n'
        result = run_cli(text)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {"a": 1})

    def test_invalid_json_reports_line_number(self):
        text = (
            '{"id": "1", "kind": "credit", "account": "a", "amount": 1}\n'
            "{not json}\n"
        )
        result = run_cli(text)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("line 2", result.stderr)

    def test_invalid_event_reports_line_number(self):
        text = (
            '{"id": "1", "kind": "credit", "account": "a", "amount": 1}\n'
            '{"id": "2", "kind": "credit", "account": "a", "amount": 0}\n'
        )
        result = run_cli(text)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertRegex(result.stderr, r"(?<!\d)2(?!\d)")

    def test_replay_conflict_reports_offending_line(self):
        text = "\n".join(
            [
                '{"id": "1", "kind": "credit", "account": "a", "amount": 1}',
                '{"id": "2", "kind": "credit", "account": "a", "amount": 1}',
                '{"id": "3", "kind": "credit", "account": "a", "amount": 1}',
                '{"id": "02", "kind": "credit", "account": "a", "amount": 1}',
                '{"id": "02", "kind": "credit", "account": "a", "amount": 2}',
            ]
        ) + "\n"
        result = run_cli(text)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertRegex(result.stderr, r"(?<!\d)5(?!\d)")

    def test_insufficient_transfer_reports_line_number(self):
        text = (
            '{"id": "1", "kind": "credit", "account": "a", "amount": 1}\n'
            '{"id": "2", "kind": "transfer", "account": "a", "to": "b", "amount": 9}\n'
        )
        result = run_cli(text)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertRegex(result.stderr, r"(?<!\d)2(?!\d)")


if __name__ == "__main__":
    unittest.main()
