import assert from "node:assert/strict";
import { createWorld, advance, createSession } from "./world.mjs";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { homedir } from "node:os";
import { join, basename } from "node:path";

const rows=["#####","#@*|#","#.!.#","#####"];
const s=createSession(rows), original=structuredClone(s.state), first=s.state;
assert.equal(s.state.gateOpen,false); assert.equal(s.canUndo,false); assert.equal(s.canRedo,false);
const collected=s.act("R"); assert.equal(collected.score,1); assert.equal(collected.moves,1);
assert.deepEqual(s.act("R"),collected);
const opened=s.act("D");assert.equal(opened.gateOpen,true);assert.equal(opened.moves,2);
const undo=s.act("UNDO");assert.deepEqual(undo,collected); assert.equal(s.canRedo,true);
s.act("bogus");s.act("R");assert.equal(s.canRedo,true);
assert.deepEqual(s.act("REDO"),opened);s.act("R");const gate=s.act("U");assert.deepEqual(gate.player,[3,1]);
s.act("UNDO");s.act("L");assert.equal(s.state.gateOpen,false);assert.equal(s.canRedo,false);
while(s.canUndo)s.act("UNDO");assert.deepEqual(s.state,original);
s.act("REDO");s.act("RESET");assert.deepEqual(s.state,original);assert.equal(s.canRedo,false);assert.equal(s.canUndo,false);
assert.deepEqual(first,original);assert.equal(collected.gateOpen,false);assert.equal(opened.gateOpen,true);
assert.deepEqual(advance(createWorld(["@|"]),"R").player,[0,0]);

const require=createRequire(join(process.cwd(),"browser-verifier.cjs"));
const roots=[process.cwd(),join(homedir(),".cache/codex-runtimes/codex-primary-runtime/dependencies/node")];
const {chromium}=require(require.resolve("playwright",{paths:roots}));
const server=createServer(async(req,res)=>{
  const requested=new URL(req.url,"http://127.0.0.1").pathname;
  const name=requested==="/"? "index.html" : basename(requested);
  if (!/^[\w.-]+\.(?:m?js|css|html)$/.test(name)) {res.writeHead(404).end();return;}
  try {const file=await readFile(join(process.cwd(),name));res.writeHead(200,{"Content-Type":name.endsWith(".html")?"text/html":name.endsWith(".css")?"text/css":"application/javascript"}).end(file);}
  catch {res.writeHead(404).end();}
});
await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
let browser;
try {
  browser=await chromium.launch({headless:true,channel:"chrome"});
  const page=await browser.newPage();page.setDefaultTimeout(3000);
  await page.goto("http://127.0.0.1:"+server.address().port);
  const text=()=>page.locator("#status").innerText(),board=()=>page.locator("#board").innerText();
  await page.waitForFunction(()=>document.querySelector("#status")?.textContent.includes("门关"));
  const start=await board();assert.equal(await page.locator("#undo").isDisabled(),true);
  await page.keyboard.press("ArrowRight");const gem=await board();assert.notEqual(gem,start);
  await page.keyboard.press("ArrowRight");assert.match(await text(),/门开/);
  await page.locator("#undo").click();assert.equal(await board(),gem);assert.match(await text(),/门关/);
  await page.keyboard.press("Y");assert.match(await text(),/门开/);
  await page.keyboard.press("z");await page.locator("#redo").click();assert.match(await text(),/门开/);
  await page.keyboard.press("r");assert.equal(await board(),start);
  assert.equal(await page.locator("#redo").isDisabled(),true);
  await page.keyboard.press("ArrowDown");await page.locator("#reset").click();assert.equal(await board(),start);
} finally {
  await browser?.close(); await new Promise(resolve=>server.close(resolve));
}
