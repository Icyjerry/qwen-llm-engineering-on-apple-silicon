import json
import sys
from calendar_core import merge_busy


def main():
    data = json.load(sys.stdin)
    print(json.dumps(merge_busy(data["busy"])))


if __name__ == "__main__":
    main()
