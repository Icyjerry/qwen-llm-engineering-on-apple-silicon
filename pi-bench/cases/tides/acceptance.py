import copy
import json
import random
import subprocess
import sys
from collections import deque
from tides import simulate, plan, render, start_position

directions = {"R": (1, 0), "D": (0, 1), "L": (-1, 0), "U": (0, -1), "W": (0, 0)}

def next_state(rows, capacity, state, action):
    x, y, phase, energy = state
    nx, ny = x + directions[action][0], y + directions[action][1]
    np = (phase + 1) % 3
    if not energy or not (0 <= ny < len(rows) and 0 <= nx < len(rows[0])):
        return None
    tile = rows[ny][nx]
    if tile == "#" or (tile == "~" and np == 0):
        return None
    return nx, ny, np, capacity if tile == "+" else energy - 1

def oracle(rows, capacity):
    x, y = start_position(rows)
    start = (x, y, 0, capacity)
    q = deque([(start, "")])
    seen = {start}
    while q:
        state, path = q.popleft()
        if rows[state[1]][state[0]] == "G":
            return path, state
        for char in directions:
            nxt = next_state(rows, capacity, state, char)
            if nxt and nxt not in seen:
                seen.add(nxt)
                q.append((nxt, path + char))
    return None, None

def must_fail(function, *args):
    try:
        function(*args)
    except ValueError:
        return
    raise AssertionError(f"ValueError attendu: {function.__name__} {args!r}")

boards = [(["S..~G"], 6), (["S.++~G"], 3), (["S..", "..G"], 4),
          (["S.~~G"], 8), (["S#G"], 4), (["S+G"], 1)]
rng = random.Random(5708)
for _ in range(70):
    tiles = [rng.choice("...#~+") for _ in range(10)]
    rows = ["".join((["S"] + tiles + ["G"])[i:i+4]) for i in (0,4,8)]
    boards.append((rows, rng.randint(1, 6)))
for rows, capacity in boards:
    before = copy.deepcopy(rows)
    path, state = oracle(rows, capacity)
    assert plan(rows, capacity) == path, (rows, capacity, path)
    if path is not None:
        assert simulate(rows, capacity, path) == dict(position=list(state[:2]),energy=state[3],turn=len(path),won=True)
    assert rows == before
for bad in ([], [""], ["SG", "#"], ["SSG"], ["S?G"], ["..."], ["SG", 1]):
    must_fail(plan,bad,4)
    must_fail(simulate,bad,4,"")
for cap in (0, True, 2.5):
    must_fail(plan,["SG"],cap)
    must_fail(simulate,["SG"],cap,"")
for a in ("?", "L","RR", "RU"):
    must_fail(simulate,["SG"],2,a)
assert simulate(["S+G"],1,"RWW") == dict(position=[1,0],energy=1,turn=3,won=False)
must_fail(simulate,["S~G"],5,"RWW")
assert simulate(["SG"],1,"") == dict(position=[0,0],energy=1,turn=0,won=False)
def cli(args, data):
    return subprocess.run([sys.executable,"-B","play.py",*args],input=json.dumps(data),text=True,capture_output=True,timeout=6)
data = dict(rows=["S..~G"],capacity=6)
p=cli(["--hint"],data);assert p.returncode==0 and json.loads(p.stdout)==oracle(data["rows"],6)[0],p.stderr
p=cli(["--play"],dict(data,actions="R"));assert p.returncode==0 and json.loads(p.stdout)==simulate(data["rows"],6,"R")
p=cli(["--play"],dict(data,actions="L"));assert p.returncode==2 and p.stderr.strip()
p=cli([],data);assert p.returncode==0 and p.stdout.rstrip("\n")==render(data["rows"],(0,0))
