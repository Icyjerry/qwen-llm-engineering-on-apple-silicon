import { test } from "node:test";
import assert from "node:assert/strict";
import { branchFromDisk, formatProgress, progress } from "../progress.mjs";
import { localQwen } from "../project-context.mjs";
function call(id, parentId, tool, args) {
    return { id, parentId, type:"message", message:{role:"assistant",stopReason:"toolUse",content:[{type:"toolCall",id:"t"+id,name:tool,arguments:args}]} };
}
function done(id, parentId, tool, callId, isError=false) {
    return { id,parentId,type:"message",message:{role:"toolResult",toolName:tool,toolCallId:"t"+callId,isError,
        content:[{type:"text",text:"a tool's private output is never replayed"}]} };
}
test("forks, observed writes and historical checks", () => {
    const es=[call("a",null,"write",{path:"lib/run.py"}),done("b","a","write","a"),
        call("c","b","bash",{command:"python3 -m unittest discover"}),done("d","c","bash","c"),
        call("e","d","bash",{command:"cat foo | true"}),done("f","e","bash","e"),
        {id:"g",parentId:"b",type:"custom",customType:"pi-qwen-next",data:{next:"再测一次边界"}}];
    const x=progress(branchFromDisk(es,"f"),"/work");
    assert.deepEqual(x.changed,["lib/run.py"]);assert.equal(x.lastCheck.outcome,"success");
    assert.equal(x.lastCheck.laterPotentialChanges,true);assert.equal(x.next,null);
    assert.doesNotMatch(formatProgress(x),/private output|cat foo/);
    assert.equal(progress(branchFromDisk(es),"/work").next,"再测一次边界");
    assert.throws(()=>branchFromDisk(es,"missing"));assert.throws(()=>branchFromDisk([{id:"a",parentId:"a"}]));
});
test("unfinished and failed tool calls make limited claims", () => {
    const es=[call("a",null,"write",{path:"/somewhere/private.py"}),done("b","a","write","a"),
        call("c","b","edit",{path:"private_key.py"}),done("d","c","edit","c"),
        call("e","d","bash",{command:"go test ./..."}),done("f","e","bash","e",true),
        call("g","f","write",{path:"unfinished.py"})];
    const x=progress(es,"/work");assert.deepEqual(x.changed,[]);assert.deepEqual(x.unresolvedCalls,["write"]);
    assert.equal(x.lastCheck.outcome,"error");assert.equal(x.lastError,"bash");
});
test("local guard requires the correct provider, model and loopback endpoint",()=>{
    const model={provider:"omlx",id:"Qwen4-35B-A3B-oQ4e-Splash",baseUrl:"http://127.0.0.1:8000/v1"};
    assert.equal(localQwen(model),true);assert.equal(localQwen({...model,baseUrl:"https://example.com/v1"}),false);
    assert.equal(localQwen({...model,provider:"another"}),false);
    assert.equal(localQwen({...model,id:"another"}),false);
});
import { completedWrite, repeatedWrite } from "../stall.mjs";
test("only four single, identical successful workspace writes reach the verifier handoff",()=>{
    function pair(path,content,name="write",bad=false) {
        const ev=call("a",null,name,{path,content});
        return { message:ev.message,toolResults:[done("b","a",name,"a",bad).message] };
    }
    const a=completedWrite(pair("x.py","data"),"/work");let state=null;
    for(let i=1;i<=4;i++) {state=repeatedWrite(state,a);assert.equal(state.count,i);}
    for(const t of [pair("x.py","data","read"),pair("x.py","data","write",true),pair("../x.py","data")])
        assert.equal(completedWrite(t,"/work"),null);
    const multi=pair("x.py","data");multi.message.content.push({...multi.message.content[0],id:"other"});
    assert.equal(completedWrite(multi,"/work"),null);
    assert.equal(repeatedWrite(state,completedWrite(pair("x.py","different"),"/work")).count,1);
    assert.equal(repeatedWrite(state,completedWrite(pair("y.py","data"),"/work")).count,1);
    assert.equal(repeatedWrite(state,null),null);
});
