import { appendFileSync, existsSync, writeFileSync } from "node:fs";
import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";

// Record timings and counts only. The measurement extension does not change requests.
export default function meter(pi: ExtensionAPI) {
    const path = process.env.PI_BENCH_METER;
    if (!path) return;
    const write = (row: Record<string, unknown>) =>
        appendFileSync(path, JSON.stringify({ ms: performance.now(), ...row }) + "\n");
    let start = 0, first = 0, last = 0;
    pi.on("before_agent_start", (event) => {
        write({event: "system", characters: event.systemPrompt.length,
            skills: (event.systemPrompt.match(/<skill>/g) ?? []).length});
    });
    pi.on("before_provider_request", (event) => {
        const body = event.payload as {
            reasoning_effort?: string; reasoning?: {effort?: string};
            temperature?: number; top_p?: number; presence_penalty?: number; thinking_token_budget?: number;
            tools?: unknown[]; messages?: Array<{role: string; reasoning_content?: string}>;
        };
        const capture = process.env.PI_BENCH_CAPTURE_PREFIX;
        if (capture && (body.messages?.length ?? 0) >= 12 && !existsSync(capture)) {
            writeFileSync(capture, JSON.stringify({messages: body.messages, tools: body.tools}), {mode: 0o600, flag: "wx"});
        }
        write({event:"request", effort:body.reasoning_effort ?? body.reasoning?.effort,
            temperature:body.temperature, top_p:body.top_p, presence_penalty:body.presence_penalty, thinking_token_budget:body.thinking_token_budget,
            tool_count:body.tools?.length,
            previous_reason_chars:body.messages?.reduce((n,m) => n + (m.reasoning_content?.length ?? 0),0)});
    });
    pi.on("agent_start", async () => { write({ event: "agent_start" }); });
    pi.on("message_start", async ({ message }) => {
        if (message.role === "assistant") {
            start = performance.now();
            first = last = 0;
        }
    });
    pi.on("message_update", ({ assistantMessageEvent: part }) => {
        if ((part.type === "text_delta" || part.type === "thinking_delta" || part.type === "toolcall_delta") && part.delta) {
            last = performance.now();
            if (!first) first = last;
        }
    });
    pi.on("message_end", async ({ message }) => {
        if (message.role !== "assistant") return;
        write({ event: "response", model: message.model, input: message.usage.input,
            output: message.usage.output, cache_read: message.usage.cacheRead,
            reason_chars: message.content.reduce((n, item) => n + (item.type === "thinking" ? item.thinking.length : 0), 0),
            stop: message.stopReason, first_ms: first, last_ms: last, start_ms: start });
    });
    pi.on("tool_execution_start", async (event) => {
        write({event: "tool", name: event.toolName});
    });
    pi.on("agent_end", async () => { write({ event: "agent_end" }); });
}
