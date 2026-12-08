import json
import sys
from stage import tap_score


def main():
    data = json.load(sys.stdin)
    print(json.dumps({"score": tap_score(data["note_ms"], data["press_ms"])}))


if __name__ == "__main__":
    main()
