import assert from "node:assert/strict";
import { board, canOpenPR, featureProgress, queueParent, reason } from "../herdr/mods/factory/board.js";

const panes = [{ cwd: "/api", terminal: "t1" }, { cwd: "/web", terminal: "t2" }];
const terminals = [{ address: "t1", state: "live" }, { address: "t2", state: "live", parent: "t1" }];
assert.equal(queueParent("/api", panes, terminals), "t1");
assert.equal(queueParent("/web", panes, terminals), undefined);
assert.equal(queueParent("/api", panes, [{ address: "t1", state: "exited" }]), undefined);

const answer = { repo: "api", status: "blocked", question: "## Blocked\n\nWhich region?\nMore", queue: { state: "blocked", dir: "/api" }, touched: 1 };
const budget = { ...answer, budget_block: "Review limit reached", touched: 2 };
const offline = { repo: "web", watcher_health: "missing", touched: 5 };
const failed = { repo: "web", status: "failed", queue: { rc: 7 }, touched: 4 };
const pending = { repo: "web", status: "running", queue: { state: "pending", id: "1" }, pr: "https://github.com/example/web/pull/42" };
const data = {
  runs: [offline, failed, budget, answer, pending, { repo: "api", status: "running" }, { repo: "api", steward: "watching" }],
  queues: [
    { repo: "api", pending_items: [{ id: "1", task: "Deploy", reason: "global limit reached" }] },
    { repo: "web", pending_items: [{ id: "1", task: "Resume" }, { id: "2", task: "Deploy" }] },
    { repo: "empty", paused: true, pending_items: [] },
  ],
};

const all = board(data, "", "");
const live = { runs: [{ repo: "api", status: "running", terminal: "t9" }] };
const active = board(live, "", "", new Set(["t9"])).buckets.running[0];
assert.deepEqual(active.panes, { terminal: "t9", helper: true, panes: 0 });
assert.equal(board({ runs: [active] }).buckets.running[0].panes, undefined);
const watched = { runs: [{ repo: "api", status: "done", steward: "watching", terminal: "t8" }] };
assert.equal(board(watched, "", "", new Set(["t8"])).buckets.watch[0].panes.terminal, "t8");
const claimed = { runs: [], queues: [{ repo: "api", running: 1, pending_items: [] }] };
assert.equal(board(claimed).counts.running, 1);
assert.equal(board(claimed).repos.get("api").running, 1);
assert.equal(board(claimed, "api", "deploy").counts.running, 0);
assert(canOpenPR(pending.pr));
assert(!canOpenPR("file:///tmp/test"));
assert(!canOpenPR("https://example.org/other"));
assert.deepEqual(all.counts, { attention: 4, running: 1, queue: 3, watch: 1, finished: 0 });
assert.deepEqual(all.buckets.attention, [answer, budget, failed, offline]);
assert.equal(reason(answer), "Which region?");
assert.equal(reason(budget), budget.budget_block);
assert.match(reason(failed), /Exit 7/);
assert.match(reason(offline), /check PR/);
assert.equal(board(data, "", "paused").queues[0].repo, "empty");

const filtered = board(data, "web", "  #42 ");
assert.equal(filtered.counts.queue, 1);
assert.equal(filtered.counts.attention, 0);
assert.equal(filtered.queues[0].pending_items[0].run, pending);
assert.equal(filtered.queues[0].pending_items.length, 1);
assert.deepEqual(filtered.repos.get("api"), { attention: 2, running: 1, queue: 1 });
assert.equal(board(data, "api", "DEPLOY").queues[0].pending_items[0].run, undefined);
assert.equal(board(data, "", "GLOBAL").counts.queue, 1);
assert.equal(board(data, "web", "global").queues.length, 0);
assert.equal(board(data, "", "which region").counts.attention, 2);
console.log("ok   Factory station counts, blocker order, repo filters and linked queue search");

// Feature groups: grouped runs stay in buckets and counts, `grouped` marks them for the panel,
// historical linked dirs are kept, and idle feature repos still join the picker.
const feats = [
  { id: "checkout", name: "Checkout v2", repo: "web", owner: "live", terminal: "t9",
    refs: ["epic #5882", "pr #6212"], pending: 2, inbox: ["Ship shipping labels", "Fix checkout tax"],
    runs: ["/web/checkout-1", "/web/checkout-2", "/old/checkout-hist"] },
];
const fruns = [
  { repo: "web", dir: "/web/checkout-1", task: "Checkout labels", status: "blocked", budget_block: "Review limit", touched: 20 },
  { repo: "web", dir: "/web/checkout-2", task: "Checkout tax fix", status: "done", touched: 10 },
  { repo: "api", dir: "/api/auth", task: "Auth", status: "running", touched: 5 },
];
const fdata = { runs: fruns, features: feats };
assert.equal(featureProgress([{ status: "abandoned" }, { status: "stale" }, fruns[1]], 1),
  "1 abandoned · 1 stale · 1 done · 1 follow-up");
const fb = board(fdata, "", "");
assert.equal(fb.features.length, 1);
assert.deepEqual(fb.features[0].runs.map((r) => r.dir), ["/web/checkout-1", "/web/checkout-2"]);
assert.deepEqual(fb.features[0].historical, ["/old/checkout-hist"]);
assert.deepEqual(fb.counts, { attention: 1, running: 1, queue: 0, watch: 0, finished: 1 });
assert.ok(fb.buckets.attention.some((r) => r.dir === "/web/checkout-1"));
assert.ok(fb.buckets.finished.some((r) => r.dir === "/web/checkout-2"));
assert.ok(fb.grouped.has("/web/checkout-1"));
assert.ok(fb.grouped.has("/web/checkout-2"));
assert.ok(!fb.grouped.has("/api/auth"));
assert.equal(fb.repos.get("web").attention, 1);
assert.equal(fb.repos.get("api").running, 1);

const linked = "https://github.com/org/web/pull/6212";
const standalone = "https://github.com/org/web/pull/6213";
const runs = [{ ...fruns[0], pr: linked + "?tab=files#discussion_r1" }];
const feature = { ...feats[0], prs: [linked, standalone, standalone, "file:///tmp/test"] };
assert.deepEqual(board({ runs, features: [feature] }).features[0].prs, [linked, standalone]);
assert.deepEqual(board({ runs, features: feats }).features[0].prs, [runs[0].pr]);

// Search surfaces a feature by name, refs, inbox or any of its runs.
assert.equal(board(fdata, "", "shipping labels").features.length, 1);
assert.equal(board(fdata, "", "epic #5882").features.length, 1);
assert.equal(board(fdata, "", "tax").features.length, 1);
assert.equal(board(fdata, "", "auth").features.length, 0);
assert.equal(board(fdata, "", "auth").buckets.running.length, 1);
assert.equal(board(fdata, "api", "").features.length, 0);
assert.equal(board(fdata, "web", "").features.length, 1);

// A run's own feature field binds it even without a dir list.
const byField = {
  runs: [{ repo: "web", dir: "/w", feature: "checkout", status: "done", touched: 1 }],
  features: [{ id: "checkout", name: "Checkout", repo: "web", owner: "unknown", runs: [], refs: [], inbox: [], pending: 0 }],
};
const byFieldBoard = board(byField, "", "");
assert.equal(byFieldBoard.features.length, 1);
assert.equal(byFieldBoard.features[0].runs.length, 1);
assert.ok(byFieldBoard.grouped.has("/w"));

// Idle feature repos remain selectable in the repo picker.
const idleBoard = board({ runs: [], features: [{ id: "beta", name: "Beta", repo: "idle-repo", owner: "unknown",
  refs: [], inbox: [], pending: 1, runs: [] }] }, "", "");
assert.equal(idleBoard.features.length, 1);
assert.ok(idleBoard.repos.has("idle-repo"));

// Legacy snapshots carry no groups.
assert.deepEqual(all.features, []);
assert.equal(all.grouped.size, 0);
console.log("ok   Feature grouping, full counts, historical runs and idle repo picker");
