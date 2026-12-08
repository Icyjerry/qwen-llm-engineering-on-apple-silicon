import { createHash } from "node:crypto";
import { isAbsolute, relative, resolve, sep } from "node:path";

export function completedWrite(turn, cwd) {
    const m = turn.message;
    if (m?.role !== "assistant" || !Array.isArray(m.content) || turn.toolResults?.length !== 1) return null;
    const calls = m.content.filter(x => x.type === "toolCall");
    if (calls.length !== 1 || calls[0].name !== "write") return null;
    const call = calls[0], result = turn.toolResults[0];
    if (result.isError || result.toolCallId !== call.id || result.toolName !== "write") return null;
    const { path, content } = call.arguments || {};
    if (typeof path !== "string" || typeof content !== "string") return null;
    const rel = relative(cwd, resolve(cwd, path));
    if (!rel || rel === ".." || rel.startsWith(".." + sep) || isAbsolute(rel)) return null;
    const digest = createHash("sha256").update(content,"utf8").digest("hex");
    return { path: rel, digest };
}

export function repeatedWrite(previous, current) {
    if (!current) return null;
    const same = previous?.path === current.path && previous?.digest === current.digest;
    return { ...current, count: same ? previous.count+1 : 1 };
}
