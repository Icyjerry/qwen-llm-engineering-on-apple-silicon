import { appendFileSync } from "node:fs";
import { createHash } from "node:crypto";
import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";
const hash = (v: unknown) => createHash("sha256").update(JSON.stringify(v ?? null)).digest("hex");
export default function diagnostics(pi: ExtensionAPI) {
    const file = process.env.PI_STUDY_DIAGNOSTICS;
    if (!file) return;
    const write = (row: any) => appendFileSync(file, JSON.stringify({ pid:process.pid, t:Date.now(), ...row })+"\n");
    const starts=new Map<string,number>();
    let req=0, text=false, thinking=false;
    pi.on("before_provider_request",(e) => {
        const p=e.payload as any; req++;text=false;thinking=false;
        write({e:"request",req,payload:hash(p),system:hash(p.messages?.filter((x:any)=>x.role==="system")),
            instruction_roles:p.messages?.filter((x:any)=>["developer","system"].includes(x.role)).map((x:any)=>x.role),
            normalized_instructions:hash(p.messages?.filter((x:any)=>["developer","system"].includes(x.role)).map((x:any)=>({...x,role:"system"}))),
            tools:hash(p.tools),tool_count:p.tools?.length,effort:p.reasoning_effort??p.reasoning?.effort,
            model:p.model,stream:p.stream});
    });
    pi.on("message_update",({assistantMessageEvent:v}) => {
        if (!v.delta) return;
        if (v.type==="text_delta"&&!text) {text=true;write({e:"first_text",req});}
        if (v.type==="thinking_delta"&&!thinking) {thinking=true;write({e:"first_thinking",req});}
    });
    pi.on("tool_execution_start",e=>{starts.set(e.toolCallId,performance.now());});
    pi.on("tool_execution_end",e=>{const start=starts.get(e.toolCallId);if(start!==undefined)write({e:"tool",name:e.toolName,
        ms:Math.round(performance.now()-start),error:e.isError});starts.delete(e.toolCallId);});
}
