import { writeFileSync } from "node:fs";
import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";
import { localQwen } from "./project-context.mjs";
import { completedWrite, repeatedWrite } from "./stall.mjs";

export default function stallCheck(pi: ExtensionAPI) {
    const signal = process.env.PI_QWEN_VERIFY_SIGNAL;
    if (!signal) return;
    let state: {path:string;digest:string;count:number} | null = null;
    pi.on("agent_start", () => { state = null; });
    pi.on("turn_end",(turn,ctx)=>{
        if (!localQwen(ctx.model)) return;
        state = repeatedWrite(state, completedWrite(turn, ctx.cwd));
        if (state?.count !== 4) return;
        try {
            writeFileSync(signal, JSON.stringify({ reason: "repeated-identical-write", count: state.count }),
                { flag: "wx", mode: 0o600 });
        } catch { return; }
        ctx.abort();
    });
}
