// Names an unnamed interactive Pi session after its first prompt, so the terminal
// title (and Herdr's sidebar) shows the task instead of "π - <dir>".
// Role panes are already named with --name and are left alone.
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const MAX = 48;

export function titleFrom(text: string): string {
	// hc send wraps text in <hc from="tN">; a leading slash command keeps its name.
	const line = text.replace(/<\/?hc\b[^>]*>/g, "").trim().split("\n")[0].replace(/^\//, "").replace(/\s+/g, " ").trim();
	if (line.length <= MAX) return line;
	const cut = line.slice(0, MAX);
	const space = cut.lastIndexOf(" ");
	return (space > MAX / 2 ? cut.slice(0, space) : cut) + "…";
}

export default function (pi: ExtensionAPI) {
	pi.on("input", async (event) => {
		if (event.source === "interactive" && !pi.getSessionName()) {
			const name = titleFrom(event.text);
			if (name) pi.setSessionName(name);
		}
		return { action: "continue" };
	});
}
