import json
import subprocess
import sys
import unittest
from pathlib import Path

from ledger import LedgerError, apply_events, credit, debit, transfer

CLI = str(Path(__file__).with_name("cli.py"))


def run_cli(stdin_text):
    return subprocess.run(
        [sys.executable, CLI],
        input=stdin_text,
        capture_output=True,
        text=True,
    )


def line(event):
    return json.dumps(event) + "\n"


class LedgerTests(unittest.TestCase):
    def test_credit_and_debit(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 8},
            {"id": "2", "kind": "debit", "account": "a", "amount": 10},
        ]
        self.assertEqual(apply_events(rows), {"a": -2})

    def test_public_credit_debit_transfer_functions(self):
        balances = {}
        credit(balances, "a", 10)
        debit(balances, "a", 3)
        transfer(balances, "a", "b", 4)
        self.assertEqual(balances, {"a": 3, "b": 4})

    def test_transfer_success(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 10},
            {"id": "2", "kind": "transfer", "account": "a", "to": "b", "amount": 6},
        ]
        self.assertEqual(apply_events(rows), {"a": 4, "b": 6})

    def test_transfer_insufficient_balance_is_atomic(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 5},
            {"id": "2", "kind": "transfer", "account": "a", "to": "b", "amount": 6},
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

    def test_identical_replay_is_ignored(self):
        event = {"id": "1", "kind": "credit", "account": "a", "amount": 5}
        self.assertEqual(apply_events([event, dict(event)]), {"a": 5})

    def test_replay_with_changed_field_raises(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 5},
            {"id": "1", "kind": "credit", "account": "a", "amount": 6},
        ]
        with self.assertRaises(ValueError):
            apply_events(rows)

    def test_replay_error_reports_offending_index(self):
        rows = [
            {"id": "1", "kind": "credit", "account": "a", "amount": 5},
            {"id": "2", "kind": "credit", "account": "b", "amount": 5},
            {"id": "3", "kind": "credit", "account": "c", "amount": 5},
            {"id": "1", "kind": "credit", "account": "a", "amount": 9},
        ]
        with self.assertRaises(LedgerError) as ctx:
            apply_events(rows)
        self.assertEqual(ctx.exception.index, 3)

    def test_amount_must_be_positive_integer(self):
        for bad in (0, -1, True, False, 1.5, "5"):
            rows = [{"id": "1", "kind": "credit", "account": "a", "amount": bad}]
            with self.assertRaises(ValueError):
                apply_events(rows)

    def test_id_must_be_non_empty_string(self):
        for bad in ("", None, 1, True):
            rows = [{"id": bad, "kind": "credit", "account": "a", "amount": 1}]
            with self.assertRaises(ValueError):
                apply_events(rows)

    def test_unknown_kind_rejected(self):
        rows = [{"id": "1", "kind": "withdraw", "account": "a", "amount": 1}]
        with self.assertRaises(ValueError):
            apply_events(rows)


class CliTests(unittest.TestCase):
    def test_success_prints_sorted_balance_json(self):
        stdin = (
            line({"id": "2", "kind": "credit", "account": "bob", "amount": 3})
            + line({"id": "1", "kind": "credit", "account": "amy", "amount": 7})
        )
        result = run_cli(stdin)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '{"amy": 7, "bob": 3}\n')
        self.assertEqual(result.stderr, "")

    def test_blank_lines_are_skipped(self):
        stdin = "\n" + line({"id": "1", "kind": "credit", "account": "a", "amount": 2}) + "  \n"
        result = run_cli(stdin)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {"a": 2})

    def test_invalid_json_reports_line_number_and_exit_2(self):
        stdin = line({"id": "1", "kind": "credit", "account": "a", "amount": 2}) + "not json\n"
        result = run_cli(stdin)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("line 2", result.stderr)

    def test_bad_event_reports_original_line_number(self):
        stdin = (
            line({"id": "1", "kind": "credit", "account": "a", "amount": 5})
            + line({"id": "2", "kind": "credit", "account": "b", "amount": 5})
            + line({"id": "3", "kind": "credit", "account": "c", "amount": 5})
            + line({"id": "1", "kind": "credit", "account": "a", "amount": 9})
        )
        result = run_cli(stdin)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertRegex(result.stderr, r"(?<!\d)4(?!\d)")

    def test_insufficient_transfer_reports_line_number(self):
        stdin = (
            line({"id": "1", "kind": "credit", "account": "a", "amount": 5})
            + line({"id": "2", "kind": "transfer", "account": "a", "to": "b", "amount": 6})
        )
        result = run_cli(stdin)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("line 2", result.stderr)


if __name__ == "__main__":
    unittest.main()
