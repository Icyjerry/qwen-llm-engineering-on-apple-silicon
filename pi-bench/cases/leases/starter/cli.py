import json
import sys
from store import JobStore


def main(argv):
    store = JobStore(argv[0])
    if argv[1] == "enqueue":
        store.enqueue(argv[2], json.loads(argv[3]))
        print("null")
    elif argv[1] == "pending":
        print(json.dumps(store.pending()))
    else:
        raise ValueError("unknown command")


if __name__ == "__main__":
    main(sys.argv[1:])
