// Loads a skill's rules the first time a session touches a matching file or runs a matching command,
// through bin/skill-inject (triggers: ~/.agents/skill-triggers.json plus <repo>/.agents/skill-triggers.json).
// Pi's tool_call hook cannot add context to a call, so the first matching call is blocked with the rules as
// the reason; the model's retry then goes through. Each skill loads once per session and again after compaction.
import { execFileSync } from "node:child_process";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const SESSION = `pi-${process.pid}`;

function inject(args: string[], payload: Record<string, unknown>): string {
	try {
		const out = execFileSync("skill-inject", args, { input: JSON.stringify(payload), encoding: "utf8", timeout: 5000 });
		return out.trim() ? (JSON.parse(out).text ?? "") : "";
	} catch {
		return ""; // never block a tool because the adapter failed
	}
}

export default function (pi: ExtensionAPI) {
	pi.on("tool_call", async (event, ctx) => {
		const text = inject(["--harness", "pi"], {
			session_id: SESSION,
			cwd: ctx.cwd ?? process.cwd(),
			tool_name: event.toolName,
			tool_input: event.input,
		});
		if (text) return { block: true, reason: text };
	});
	pi.on("session_compact", async () => {
		inject(["--reset"], { session_id: SESSION });
	});
}
