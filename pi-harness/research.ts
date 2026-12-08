import { execFile } from "node:child_process";
import { realpath, stat } from "node:fs/promises";
import { dirname, isAbsolute, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { Type } from "@sinclair/typebox";
import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";

import { localQwen } from "./project-context.mjs";

const exec = promisify(execFile);
const script = resolve(dirname(fileURLToPath(import.meta.url)), "compare.py");

export default function research(pi: ExtensionAPI) {
    pi.registerTool({
        name: "bench_compare", label: "Compare paired benchmark runs",
        description: "Compare two benchmark variants by case and round in a workspace CSV, JSON or JSONL. Requires case, round, variant, passed, wall_s. Optional tokens, decode_tokens, decode_s. Returns correctness, paired wall time and pooled rates.",
        promptSnippet: "按 case、round 配对验证耗时及成功率，用原始词元与秒数计算吞吐量。",
        promptGuidelines: ["数据包含 case、round、variant、passed、wall_s 时，可直接用 bench_compare 检查两配置的完整对照。"],
        parameters: Type.Object({ file: Type.String(), baseline: Type.String(), candidate: Type.String(),
            pi_log: Type.Optional(Type.Boolean({ description: "Use for native Pi result logs with label, checks and cli_exit." })) }),
        async execute(_id, { file, baseline, candidate, pi_log }, signal, _onUpdate, ctx) {
            if (!localQwen(ctx.model)) throw new Error("This local tool requires the loopback oMLX Qwen4 profile.");
            const cwd = await realpath(ctx.cwd);
            const path = await realpath(resolve(cwd, file));
            const rel = relative(cwd, path);
            if (!rel || rel === ".." || rel.startsWith(".." + sep) || isAbsolute(rel)) throw new Error("Choose a file inside this workspace.");
            const info = await stat(path);
            if (!info.isFile() || info.size > 16 * 1024 * 1024) throw new Error("Choose a regular benchmark file up to 16 MiB.");
            try {
                const argv = ["-B", script, path, "--baseline=" + baseline, "--candidate=" + candidate];
                if (pi_log) argv.push("--pi-log");
                const { stdout } = await exec("python3", argv,
                    { cwd, signal, timeout: 20000, maxBuffer: 1024 * 1024 });
                return { content: [{ type: "text", text: stdout.trim() }], details: {} };
            } catch (e: any) {
                throw new Error(String(e.stderr || e.message).trim().slice(0, 800));
            }
        },
    });
}
