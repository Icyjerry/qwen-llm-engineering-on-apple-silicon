import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createGame, tick, replay, move, render } from "./harbor.mjs";

const vector = { U: [0,-1], R: [1,0], D: [0,1], L: [-1,0] };
const key = p => p.join(",");
function reference(g, commands) {
  const next = structuredClone(g), dest = new Map(), counts = new Map();
  for (const [id, p] of Object.entries(g.players)) {
    const v = vector[commands[id]];
    if (!v) continue;
    const t = [p[0]+v[0], p[1]+v[1]], cell = g.board[t[1]]?.[t[0]];
    if (!cell || cell === "#") continue;
    dest.set(id, t);
    counts.set(key(t), (counts.get(key(t)) || 0) + 1);
  }
  for (const [id,t] of dest) if (counts.get(key(t)) > 1) dest.delete(id);
  let changed = true;
  while (changed) {
    changed = false;
    const occupied = new Set(Object.entries(g.players).filter(([id]) => !dest.has(id)).map(([,p]) => key(p)));
    for (const [id,t] of dest) if (occupied.has(key(t))) { dest.delete(id); changed = true; }
  }
  for (const [id, [x,y]] of dest) {
    next.players[id] = [x,y];
    if (next.board[y][x] === "*") {
      next.score++;
      next.board[y] = next.board[y].slice(0,x) + "." + next.board[y].slice(x+1);
    }
  }
  next.turn++;
  return next;
}
function check(g, cmds) {
  const before = structuredClone(g), saved = structuredClone(cmds);
  assert.deepEqual(tick(g, cmds), reference(g, cmds));
  assert.deepEqual(g, before); assert.deepEqual(cmds, saved);
  const reversed = {...g, players: Object.fromEntries(Object.entries(g.players).reverse())};
  assert.deepEqual(tick(reversed, Object.fromEntries(Object.entries(cmds).reverse())), reference(g, cmds));
}
const line = createGame(["..*.#"], {A:[0,0],B:[1,0],C:[2,0]});
check(line, {A:"R",B:"R",C:"R"});
check(line, {A:"R",B:"R",C:"?"});
check(line, {A:"R",C:"L",B:"R"});
const loop = createGame([".*","*."], {A:[0,0],B:[1,0],C:[1,1],D:[0,1]});
check(loop,{A:"R",B:"D",C:"L",D:"U"}); check(loop,{A:"R",B:"L",ghost:"U"}); check(loop,{});
let seed = 2837;
function draw(n) { seed = (Math.imul(seed,1664525)+1013904223)>>>0; return seed%n; }
const cells = Array.from({length:12},(_,i)=>[i%4,Math.floor(i/4)]);
for (let i=0;i<120;i++) {
  const shuffled = [...cells];
  for(let j=shuffled.length-1;j>0;j--) { const k=draw(j+1); [shuffled[j],shuffled[k]]=[shuffled[k],shuffled[j]]; }
  const ids = ["A","B","C","D","E"];
  const g=createGame(["..*.","*.#.","...*"],Object.fromEntries(ids.map((id,k)=>[id,shuffled.filter(p=>key(p)!=="2,1")[k]])));
  check(g,Object.fromEntries(ids.map(id=>[id,["U","D","L","R","wait"][draw(5)]])));
}
const frames=[{A:"R",B:"D",C:"L",D:"U"},{A:"D",B:"L",C:"U",D:"R"}];
const expected=frames.reduce(reference,loop); assert.deepEqual(replay(loop,frames),expected);assert.deepEqual(replay(loop,[]),loop);
const input={board:loop.board,players:loop.players,frames,moves:[["A","L"]]};
const proc=spawnSync(process.execPath,["play.mjs"],{input:JSON.stringify(input),encoding:"utf8"});
assert.equal(proc.status,0,proc.stderr); assert.deepEqual(JSON.parse(proc.stdout),{game:expected,view:render(expected)});
const old=createGame(["..."],{A:[0,0]});assert.deepEqual(move(old,"A","R").players,{A:[1,0]});
