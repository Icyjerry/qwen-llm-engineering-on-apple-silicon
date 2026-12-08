import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";
import { localQwen } from "./project-context.mjs";
import { formatProgress, progress } from "./progress.mjs";

export default function worklog(pi: ExtensionAPI) {
    pi.registerCommand("worklog", {
        description: "查看当前 Pi 分支上的改动与检查记录",
        handler: async (_args, ctx) => {
            const s = formatProgress(progress(ctx.sessionManager.getBranch(), ctx.cwd));
            ctx.ui.notify(s || "当前分支还没有可展示的执行记录。", "info");
        },
    });
    pi.registerCommand("work-note", {
        description: "保存给下次继续工作的短备注",
        handler: async (args, ctx) => {
            const next = args.trim();
            if (!next || next.length > 500) return ctx.ui.notify("用法 /work-note 下一步要做的事（最多 500 字符）", "warning");
            pi.appendEntry("pi-qwen-next", { next });
            const persistent = ctx.sessionManager.getSessionFile();
            const hasReply = ctx.sessionManager.getBranch().some(e => e.type === "message" && e.message.role === "assistant");
            const status = !persistent ? "已记在当前临时会话中，关闭后会丢失。"
                : hasReply ? "已把下一步保存到此会话分支。"
                : "备注已记入当前分支。Pi 会在本会话首次模型回复时写入磁盘。";
            ctx.ui.notify(status, "info");
        },
    });
    if (process.env.PI_QWEN_CONTEXT_HINTS !== "1") return;
    pi.on("before_agent_start", (event, ctx) => {
        if (!localQwen(ctx.model) || !/^(?:请|好[，, ]*|那就)?(?:继续(?:吧|工作|做|上次的任务)?|接着做|从断点继续|resume(?: work)?|continue)[。.!！ ]*$/i.test(event.prompt.trim())) return;
        const s = formatProgress(progress(ctx.sessionManager.getBranch(), ctx.cwd));
        if (s) return { message: { customType: "local-work-history", content: s, display: false } };
    });
}
