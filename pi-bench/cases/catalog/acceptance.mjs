import assert from "node:assert/strict";
import { createCatalog } from "./catalog.mjs";
import { summarize } from "./summary.mjs";
function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => {resolve=yes; reject=no});
  return {promise, resolve, reject};
}
for (const options of [{capacity:0},{capacity:1.7},{ttlMs:-2},{ttlMs:Infinity}]) {
  assert.throws(() => createCatalog(async () => 1, options));
}
let t=10, calls=0;
const cached=createCatalog(async id => {calls++; return {id};},{capacity:2,ttlMs:5,now:()=>t});
const alpha=await cached.get("a");
await cached.get("b");
assert.equal(await cached.get("a"),alpha);
await cached.get("c");
await cached.get("b");
assert.equal(calls,4);
const b=await cached.get("b");
t=15;
assert.notEqual(await cached.get("b"),b);
for(const command of ["invalidate","clear"]) {
  const queue=[], fetcher=() => { const d=deferred(); queue.push(d); return d.promise; };
  let time=2;
  const cat=createCatalog(fetcher,{capacity:1,ttlMs:5,now:()=>time});
  const old=cat.get("x"), oldAlso=cat.get("x");
  await new Promise((done) => setImmediate(done)); assert.equal(queue.length,1);
  if(command==="clear") cat.clear(); else cat.invalidate("x");
  const fresh=cat.get("x");
  await new Promise((done) => setImmediate(done)); assert.equal(queue.length,2);
  time=22; queue[0].resolve(0); assert.deepEqual(await Promise.all([old,oldAlso]),[0,0]);
  const other=cat.get("x");
  await new Promise((done) => setImmediate(done)); assert.equal(queue.length,2);
  queue[1].resolve(false); assert.deepEqual(await Promise.all([other,fresh]),[false,false]);
  time=26; assert.equal(await cat.get("x"),false);
  time=27; const next=cat.get("x"); await new Promise((done) => setImmediate(done)); assert.equal(queue.length,3);
  queue[2].reject(new Error("retry")); await assert.rejects(next,/retry/);
  const retry=cat.get("x"); await new Promise((done) => setImmediate(done)); assert.equal(queue.length,4);
  queue[3].resolve(null); assert.equal(await retry,null); assert.equal(await cat.get("x"),null);
}
assert.deepEqual(await summarize([2,1],createCatalog(async id=>({name:String(id)}))),["2","1"]);
