import json
import sys

from ledger import apply_events


def main():
    rows = (json.loads(line) for line in sys.stdin if line.strip())
    print(json.dumps(apply_events(rows), sort_keys=True))


if __name__ == "__main__":
    main()
