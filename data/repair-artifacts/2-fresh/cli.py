import json
import sys

from ledger import apply_events


def main():
    events = []
    linenos = []
    for lineno, line in enumerate(sys.stdin, start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            sys.stderr.write("line %d: invalid JSON\n" % lineno)
            sys.exit(2)
        if not isinstance(event, dict):
            sys.stderr.write("line %d: invalid event\n" % lineno)
            sys.exit(2)
        events.append(event)
        linenos.append(lineno)
    try:
        balances = apply_events(events)
    except ValueError as exc:
        index = getattr(exc, "index", None)
        if index is not None and 0 <= index < len(linenos):
            lineno = linenos[index]
        else:
            lineno = linenos[-1] if linenos else 0
        sys.stderr.write("line %d: %s\n" % (lineno, exc))
        sys.exit(2)
    print(json.dumps(balances, sort_keys=True))


if __name__ == "__main__":
    main()
