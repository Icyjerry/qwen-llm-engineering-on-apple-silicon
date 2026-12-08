import test from "node:test";
import assert from "node:assert/strict";
import { createGame, move, render } from "./harbor.mjs";

test("a delivery boat can move into water but not a neighboring boat or wall", () => {
  const start = createGame(["...#", "...."], { A: [0, 0], B: [2, 0] });
  const one = move(start, "A", "R");
  assert.equal(render(start), "A.B#\n....");
  assert.equal(render(one), ".AB#\n....");
  assert.deepEqual(move(one, "A", "R").players.A, [1, 0]);
  assert.deepEqual(move(one, "B", "R").players.B, [2, 0]);
});
