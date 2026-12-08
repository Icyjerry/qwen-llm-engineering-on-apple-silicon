import { spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";
import { localQwen } from "./project-context.mjs";

const script = resolve(dirname(fileURLToPath(import.meta.url)), "source_anchors.py");
export default function anchors(pi: ExtensionAPI) {
    pi.on("before_agent_start",(event,ctx)=>{
        if (!localQwen(ctx.model) || !/(?:读.{0,16}(?:源码|代码库|仓库|实现)|源码|调用链|追踪|定位|代码阅读|\b(?:trace|locate|codebase|source code)\b)/i.test(event.prompt)) return;
        const r=spawnSync("python3",["-B",script,"--root",ctx.cwd],{input:event.prompt,encoding:"utf8",timeout:1600,maxBuffer:12000});
        if (r.status===0 && r.stdout.trim()) return {message:{customType:"local-source-locations",content:r.stdout.trim(),display:false}};
    });
}
