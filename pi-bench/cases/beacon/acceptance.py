import copy
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile


def simulate(level):
    shots, killed, escaped = [], [], []
    alive = {}
    ready = {t["id"]: 0 for t in level["towers"]}
    for tick in range(level["ticks"]):
        for c in level["creeps"]:
            if c["at"] == tick:
                alive[c["id"]] = {**c, "position": 0}
        losses = {}
        for tower in sorted(level["towers"], key=lambda t: t["id"]):
            if ready[tower["id"]] > tick:
                continue
            reachable = [c for c in alive.values() if abs(c["position"] - tower["position"]) <= tower["range"]]
            if reachable:
                c = min(reachable, key=lambda e: (-e["position"], e["id"]))
                value = max(1, tower["damage"] - c["armor"])
                losses[c["id"]] = losses.get(c["id"], 0) + value
                shots.append({"tick": tick, "tower": tower["id"], "creep": c["id"], "damage": value})
                ready[tower["id"]] = tick + tower["cooldown"]
        for name in sorted(list(alive)):
            c = alive[name]
            c["hp"] -= losses.get(name, 0)
            if c["hp"] <= 0:
                killed.append(name)
                del alive[name]
            else:
                c["position"] += c["speed"]
                if c["position"] >= level["route"]:
                    escaped.append(name)
                    del alive[name]
    return {"shots": shots, "killed": killed, "escaped": escaped, "alive": [
        {key: c[key] for key in ("id", "position", "hp")} for _, c in sorted(alive.items())]}


with tempfile.TemporaryDirectory() as folder:
    exe = Path(folder) / "beacon"
    subprocess.run(["go", "build", "-o", exe, "."], check=True, timeout=40, env=dict(os.environ, GOMAXPROCS="2"))

    def call(data):
        return subprocess.run([exe], input=json.dumps(data), text=True, capture_output=True, timeout=3)

    for base, armor in [(9, 3), (5, 5), (3, 7)]:
        reply = call({"base": base, "armor": armor})
        assert reply.returncode == 0 and json.loads(reply.stdout) == {"damage": max(1, base - armor)}

    rng = random.Random(61104)
    fixed = {"route": 7, "ticks": 4,
             "creeps": [{"id": i, "at": 0, "hp": 2, "armor": 1, "speed": 2} for i in ["z", "a"]],
             "towers": [{"id": i, "position": 2, "range": 2, "damage": 3, "cooldown": t}
                        for i, t in [("right", 1), ("left", 2)]]}
    cases = [fixed, {**fixed, "ticks": 0}, {**fixed, "ticks": 2, "creeps": []}]
    for _ in range(80):
        end = rng.randint(1, 13)
        creeps = [{"id": f"c{i}", "at": rng.randrange(7), "hp": rng.randint(1, 14),
                   "armor": rng.randrange(5), "speed": rng.randint(1, 4)} for i in range(rng.randrange(9))]
        towers = [{"id": f"t{i}", "position": rng.randrange(end), "range": rng.randrange(5),
                   "damage": rng.randint(1, 7), "cooldown": rng.randint(1, 4)} for i in range(rng.randrange(5))]
        rng.shuffle(creeps)
        rng.shuffle(towers)
        cases.append({"route": end, "ticks": rng.randrange(15), "creeps": creeps, "towers": towers})
    for i, data in enumerate(cases):
        result = call(data)
        assert result.returncode == 0, (i, result.stderr)
        expect = simulate(data)
        assert json.loads(result.stdout) == expect, (i, data, expect, result.stdout[:800])
    assert call(fixed).stdout == call(fixed).stdout

    invalid = []
    for field, value in [("route", 0), ("ticks", -1), ("ticks", 0.5)]:
        invalid.append({**fixed, field: value})
    for group, name, value in [("creeps","id",""), ("creeps","at",-1), ("creeps","hp",0),
                               ("creeps","speed",0), ("creeps","armor",-1), ("towers","position",7),
                               ("towers","range",-1), ("towers","damage",0), ("towers","cooldown",0)]:
        data = copy.deepcopy(fixed)
        data[group][0][name] = value
        invalid.append(data)
    for group in ["creeps", "towers"]:
        data = copy.deepcopy(fixed)
        data[group].append(data[group][0])
        invalid.append(data)
    for data in invalid:
        result = call(data)
        assert result.returncode != 0 and not result.stdout.strip(), data
    print(f"{len(cases)} wave replays, {len(invalid)} validation cases and legacy CLI passed")
