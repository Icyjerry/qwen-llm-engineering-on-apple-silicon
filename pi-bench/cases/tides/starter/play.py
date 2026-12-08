import json
import sys
from tides import render, start_position


def main():
    data = json.load(sys.stdin)
    rows = data["rows"]
    print(render(rows, start_position(rows)))


if __name__ == "__main__":
    main()
