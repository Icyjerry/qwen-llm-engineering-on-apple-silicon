import { writeFileSync } from "node:fs";
import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";

export default function captureHistory(pi: ExtensionAPI) {
  pi.on("before_provider_request", ({ payload }) => {
    const p = payload as {messages: unknown[]; tools: unknown[]; reasoning_effort?: string};
    if (!Array.isArray(p.messages) || !Array.isArray(p.tools)) process.exit(3);
    writeFileSync(process.env.PI_LORA_HISTORY!, JSON.stringify({
      messages: p.messages, tools: p.tools, effort: p.reasoning_effort,
    }), { mode: 0o600, flag: "wx" });
    process.exit(0);
  });
}
