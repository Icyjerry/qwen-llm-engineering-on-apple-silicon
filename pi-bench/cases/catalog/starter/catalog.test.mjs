import test from "node:test";
import assert from "node:assert/strict";
import { createCatalog } from "./catalog.mjs";
import { summarize } from "./summary.mjs";

test("summaries preserve order and mark missing entries", async () => {
  const catalog = createCatalog(async (key) => key === "a" ? { name: "Atlas" } : null);
  assert.deepEqual(await summarize(["b", "a", "b"], catalog), ["(missing)", "Atlas", "(missing)"]);
});
