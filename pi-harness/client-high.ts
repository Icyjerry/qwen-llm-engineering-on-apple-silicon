import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import type { ExtensionAPI, ProviderConfig } from "@mariozechner/pi-coding-agent";
import { localQwen } from "./project-context.mjs";

export default function clientHigh(pi: ExtensionAPI) {
    // Register the same local provider for this Pi process. Keep the model ID so existing conversation history still matches.
    try {
        const dir = process.env.PI_CODING_AGENT_DIR || join(homedir(), ".pi", "agent");
        const original = JSON.parse(readFileSync(join(dir, "models.json"), "utf8")).providers?.omlx;
        if (!original?.models || !Array.isArray(original.models)) return;
        const target = original.models.find((m: any) => localQwen({ ...m, provider: "omlx", baseUrl: original.baseUrl }));
        if (!target || target.reasoning !== false || original.api !== "openai-completions") return;
        // File-only overrides or nonstandard per-model headers aren't representable by the installed extension API.
        if (original.modelOverrides || original.models.some((m: any) => m.headers || m.baseUrl)) return;
        const config: ProviderConfig = { ...original, models: original.models.map((m: any) =>
            m === target ? { ...m, reasoning: true } : m) };
        pi.registerProvider("omlx", config);
    } catch {
        // If the configured provider cannot be read, Pi's original registry remains available.
    }
}
