import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { branchFromDisk, formatProgress, progress } from "./progress.mjs";
const [file, leaf, ...extra] = process.argv.slice(2);
if (!file || extra.length) { console.error("Usage: pi-qwen log SESSION.jsonl [LEAF_ID]"); process.exit(2); }
try {
    const raw = readFileSync(file, "utf8");
    const lines = raw.split("\n"), entries = [];
    for (const [i, line] of lines.entries()) {
        if (!line.trim()) continue;
        try { entries.push(JSON.parse(line)); }
        catch (e) {
            if (i !== lines.length - 1 || raw.endsWith("\n")) throw e;
            console.error("忽略会话末尾尚未写完的一行。");
        }
    }
    const header = entries.find(e => e.type === "session");
    if (!header || typeof header.cwd !== "string") throw new Error("Missing Pi session header.");
    const note = formatProgress(progress(branchFromDisk(entries, leaf), resolve(header.cwd)));
    console.log(note || "此分支没有可展示的执行记录。");
} catch (err) { console.error("pi-qwen log: " + err.message); process.exitCode = 2; }
