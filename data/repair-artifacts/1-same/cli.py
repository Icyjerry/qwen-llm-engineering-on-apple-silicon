import json
import sys

from ledger import apply_events


def main():
    events = []
    for lineno, line in enumerate(sys.stdin, start=1):
        if not line.strip():
            continue
        try:
            events.append((lineno, json.loads(line)))
        except json.JSONDecodeError:
            sys.stderr.write("line %d: invalid JSON\n" % lineno)
            sys.exit(2)
    try:
        balances = apply_events(event for _, event in events)
    except ValueError as exc:
        lineno = _find_offending_line(events, str(exc))
        sys.stderr.write("line %d: %s\n" % (lineno, exc))
        sys.exit(2)
    print(json.dumps(balances, sort_keys=True))


def _find_offending_line(events, message):
    for lineno, event in events:
        if _event_matches_message(event, message):
            return lineno
    return events[-1][0] if events else 0


def _event_matches_message(event, message):
    if not isinstance(event, dict):
        return False
    if message.startswith("id must be"):
        return not isinstance(event.get("id"), str) or not event.get("id")
    if message.startswith("amount must be"):
        amount = event.get("amount")
        return isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0
    if message.startswith("event id"):
        return "replayed with different fields" in message
    if message.startswith("insufficient balance"):
        return event.get("kind") in ("debit", "transfer")
    if message.startswith("cannot transfer"):
        return event.get("kind") == "transfer" and event.get("account") == event.get("to")
    if message.startswith("unknown event kind"):
        return event.get("kind") not in ("credit", "debit", "transfer")
    return False


if __name__ == "__main__":
    main()