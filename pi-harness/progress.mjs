import { isAbsolute, relative, resolve, sep } from "node:path";

const privatePath = /(?:^|[/_.-])(?:\.|credentials?|secrets?|tokens?|passwords?|private[-_]keys?|keychains?|auth|env)(?:[/_.-]|$)/i;

function visiblePath(cwd, arg) {
    if (typeof arg !== "string" || !arg || arg.includes("\0")) return;
    const r = relative(cwd, resolve(cwd, arg));
    if (!r || isAbsolute(r) || r === ".." || r.startsWith(".." + sep) || r.split(sep).some(s => s.startsWith("."))
        || privatePath.test(r) || /[\x00-\x1f\x7f]/.test(r) || r.length > 180) return;
    return r;
}

function checkFamily(command) {
    if (typeof command !== "string" || command.length > 400 || !/^[\w ./+:=@%-]+$/.test(command.trim())) return;
    const s = command.trim();
    for (const [pattern, label] of [
        [/^python(?:3(?:\.\d+)?)?(?: -[BIu])* -m (?:unittest|pytest)\b/, "Python tests"],
        [/^(?:pytest|py\.test)(?: |$)/, "pytest"],
        [/^go test(?: |$)/, "go test"],
        [/^cargo (?:test|check)(?: |$)/, "cargo test/check"],
        [/^(?:g?make) (?:test|check)(?: |$)/, "make test/check"],
        [/^node --test(?: |$)/, "node --test"],
        [/^(?:npm|pnpm|yarn) (?:run )?test(?: |$)/, "JS package tests"],
        [/^ctest(?: |$)/, "ctest"],
        [/^swift test(?: |$)/, "swift test"],
    ]) if (pattern.test(s)) return label;
}

export function branchFromDisk(entries, leafId) {
    const byId = new Map(entries.filter(e => typeof e.id === "string").map(e => [e.id, e]));
    const start = leafId || [...byId.keys()].at(-1);
    if (leafId && !byId.has(leafId)) throw new Error("Unknown leaf ID.");
    const branch = [], seen = new Set();
    let id = start;
    while (id) {
        if (seen.has(id)) throw new Error("Cycle in the session tree.");
        const e = byId.get(id);
        if (!e) throw new Error("Incomplete session branch.");
        branch.push(e); seen.add(id); id = e.parentId;
    }
    return branch.reverse();
}

export function progress(branch, cwd) {
    const calls = new Map(), changed = new Set();
    let lastCheck, latestWrite = -1, next, stopped, lastError;
    for (const [i, e] of branch.entries()) {
        if (e.type === "custom" && e.customType === "pi-qwen-next" && typeof e.data?.next === "string")
            next = e.data.next.slice(0, 500);
        const m = e.type === "message" ? e.message : undefined;
        if (m?.role === "assistant") {
            stopped = m.stopReason;
            for (const c of (Array.isArray(m.content) ? m.content : [])) {
                if (c?.type === "toolCall" && c.id) calls.set(c.id, { name: c.name, args: c.arguments || {}, done: false });
            }
        }
        if (m?.role !== "toolResult") continue;
        const c = calls.get(m.toolCallId);
        if (!c || c.name !== m.toolName) continue;
        c.done = true;
        if (m.isError) lastError = { tool: c.name, position: i };
        if (["edit", "write"].includes(c.name)) {
            // Failure can occur after a partial write. Only successful tools attest that the named file was edited.
            latestWrite = i;
            const p = visiblePath(cwd, c.args.path);
            if (p && !m.isError) { changed.delete(p); changed.add(p); }
        } else if (c.name === "bash") {
            const family = checkFamily(c.args.command);
            if (family) lastCheck = { family, outcome: m.isError ? "error" : "success", position: i };
            else latestWrite = i; // Shell side effects are unknown, even when the command returns an error.
        } else if (!["read", "find", "grep", "ls", "bench_compare"].includes(c.name)) {
            latestWrite = i;
        }
    }
    const pending = [...calls.values()].filter(c => !c.done).map(c => c.name);
    return { changed: [...changed].slice(-8), lastCheck: lastCheck ? { family: lastCheck.family, outcome: lastCheck.outcome,
        laterPotentialChanges: latestWrite > lastCheck.position } : null, lastError: lastError?.tool || null,
        unresolvedCalls: pending.slice(-4), stop: stopped || null, next: next || null };
}

export function formatProgress(record) {
    const lines = [];
    if (record.changed.length) lines.push("Pi 成功写入或编辑过 " + record.changed.map(x => JSON.stringify(x)).join("、"));
    if (record.lastCheck) {
        const t = record.lastCheck;
        lines.push("分支上最近可识别的检查 " + t.family + "，工具报告" + (t.outcome === "success" ? "成功" : "错误")
            + (t.laterPotentialChanges ? "。其后有可能改动文件的操作。" : "。"));
    }
    if (record.lastError) lines.push("此分支最近一次工具错误来自 " + record.lastError + "。");
    if (record.unresolvedCalls.length) lines.push("缺少完成记录的工具 " + record.unresolvedCalls.join("、") + "。");
    if (["aborted", "error", "length"].includes(record.stop)) lines.push("最近一次模型回复状态 " + record.stop + "。");
    if (record.next) lines.push("用户保存的下一步 " + JSON.stringify(record.next));
    if (lines.length) lines.push("以上是会话历史。声称当前工作区通过验收前，请重新核实。");
    return lines.join("\n");
}
