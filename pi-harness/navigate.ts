import { execFile } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { Type } from "@sinclair/typebox";
import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";

import { localQwen } from "./project-context.mjs";

const exec = promisify(execFile);
const script = resolve(dirname(fileURLToPath(import.meta.url)), "code_view.py");

export default function navigate(pi: ExtensionAPI) {
    pi.registerTool({
        name: "code_view", label: "Inspect project source",
        description: "Locate several source symbols in one call. Python AST gives definition ranges and optional bodies. Other languages return literal matching lines. With no arguments lists workspace source paths. Read-only.",
        promptSnippet: "查找多个源码符号的真实文件和行号，可用 body:true 取实现。",
        promptGuidelines: ["读代码需要定位多个已知符号时，可以在一次 code_view 调用中给出这些名字。"],
        parameters: Type.Object({
            symbols: Type.Optional(Type.Array(Type.String())), files: Type.Optional(Type.Array(Type.String())),
            body: Type.Optional(Type.Boolean()), refs: Type.Optional(Type.Boolean()),
        }),
        async execute(_id, args, signal, _onUpdate, ctx) {
            if (!localQwen(ctx.model)) throw new Error("This local tool requires the loopback oMLX Qwen4 profile.");
            const argv = ["-B", script, "--root", ctx.cwd];
            if (args.body) argv.push("--body");
            if (args.refs) argv.push("--refs");
            for (const f of (args.files || [])) argv.push("--file", f);
            argv.push("--", ...(args.symbols || []));
            try {
                const { stdout } = await exec("python3", argv, { cwd: ctx.cwd, signal, timeout: 12000, maxBuffer: 512*1024 });
                return { content: [{ type: "text", text: stdout.trim() }], details: {} };
            } catch (e: any) { throw new Error(String(e.stderr || e.message).trim().slice(0, 800)); }
        },
    });
}
