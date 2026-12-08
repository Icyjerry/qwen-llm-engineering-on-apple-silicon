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
        balances = apply_events(_tagged(events))
    except ValueError as exc:
        lineno = getattr(exc, "lineno", None)
        if lineno is None:
            lineno = events[-1][0] if events else 0
        sys.stderr.write("line %d: %s\n" % (lineno, exc))
        sys.exit(2)
    print(json.dumps(balances, sort_keys=True))


def _tagged(events):
    for lineno, event in events:
        yield event, lineno


def _with_lineno(exc, lineno):
    exc.lineno = lineno
    return exc


if __name__ == "__main__":
    main()