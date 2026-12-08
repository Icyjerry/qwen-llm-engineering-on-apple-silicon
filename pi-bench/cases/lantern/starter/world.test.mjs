import test from "node:test";
import assert from "node:assert/strict";
import { createWorld, advance } from "./world.mjs";
test("collecting a light leaves the starting world untouched", () => {
  const start=createWorld(["@*#"]);
  const next=advance(start,"R");
  assert.deepEqual(next.player,[1,0]); assert.equal(next.score,1);
  assert.deepEqual(start.board,[".*#"]); assert.deepEqual(advance(next,"R"),next);
});
