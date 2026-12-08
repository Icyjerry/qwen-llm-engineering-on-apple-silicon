import json
import sys

from ledger import LedgerError, apply_events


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
    except LedgerError as exc:
        lineno = events[exc.index][0] if 0 <= exc.index < len(events) else 0
        sys.stderr.write("line %d: %s\n" % (lineno, exc))
        sys.exit(2)
    print(json.dumps(balances, sort_keys=True))


if __name__ == "__main__":
    main()
