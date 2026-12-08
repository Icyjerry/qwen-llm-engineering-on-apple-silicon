import json
import sys
from planner import ready_jobs


def main():
    data = json.load(sys.stdin)
    print(json.dumps(ready_jobs(data["dependencies"], data.get("completed", []))))


if __name__ == "__main__":
    main()
