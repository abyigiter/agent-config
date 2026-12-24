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
assert.equal(board(fdata, "", "shipping labels").counts.finished, 1);
assert.equal(board(fdata, "", "Checkout tax fix").counts.attention, 0);
assert.equal(board(fdata, "", "blocked").counts.finished, 0);
const owners = new Map([["child", "t9"], ["unrelated", "t8"]]);
assert.equal(board(fdata, "", "", owners).features[0].helperCount, 1);
const unknownOwner = { ...fdata, features: [{ ...feats[0], owner: "unknown" }] };
assert.equal(board(unknownOwner, "", "", owners).features[0].helperCount, 0);
assert.equal(board(fdata, "", "blocked").features.length, 1);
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

// Feature sections: attention (attention run or follow-ups) > active (running, queued, never started)
// > watch > history, with progress, blocker and distinct live helper count over visible runs.
const secFeat = (id, extra = {}) => ({ id, name: id, repo: "web", owner: "unknown", refs: [], inbox: [], pending: 0, runs: [], ...extra });
const mixed = board({
  runs: [
    { repo: "web", dir: "/m/1", status: "running", terminal: "t1", touched: 3 },
    { repo: "web", dir: "/m/2", status: "blocked", question: "Which region?", queue: { state: "blocked", dir: "/m/2" }, touched: 2 },
    { repo: "web", dir: "/m/3", steward: "watching", touched: 1 },
    { repo: "web", dir: "/m/4", status: "done", steward: "watching", terminal: "t1", touched: 0 },
  ],
  features: [secFeat("mixed", { runs: ["/m/1", "/m/2", "/m/3", "/m/4"] })],
}, "", "", new Set(["t1"])).features[0];
assert.equal(mixed.section, "attention");
assert.equal(mixed.blocker, "Which region?");
assert.equal(mixed.helperCount, 1);
assert.equal(mixed.progress, "1 running · 1 needs attention · 2 watching");

const priority = board({
  runs: [
    { repo: "web", dir: "/p/fail", status: "failed", queue: { rc: 7 }, touched: 9 },
    { repo: "web", dir: "/p/block", status: "blocked", budget_block: "Review limit reached", touched: 1 },
  ],
  features: [secFeat("pri", { runs: ["/p/fail", "/p/block"] })],
}, "", "").features[0];
assert.equal(priority.section, "attention");
assert.equal(priority.blocker, "Review limit reached");

const pendingOnly = board({ runs: [], features: [secFeat("pending", { pending: 2, inbox: ["Do A", "Do B"] })] }, "", "").features[0];
assert.equal(pendingOnly.section, "attention");
assert.equal(pendingOnly.progress, "2 follow-ups");
assert.equal(pendingOnly.blocker, "");

const idle = board({ runs: [], features: [secFeat("idle")] }, "", "").features[0];
assert.equal(idle.section, "active");
assert.equal(idle.progress, "No runs yet");

const historicalOnly = board({ runs: [], features: [secFeat("hist", { runs: ["/old/a", "/old/b"] })] }, "", "").features[0];
assert.equal(historicalOnly.section, "history");
assert.deepEqual(historicalOnly.historical, ["/old/a", "/old/b"]);
assert.equal(historicalOnly.progress, "No runs yet");

const stale = board({
  runs: [
    { repo: "web", dir: "/s/1", status: "stale", touched: 2 },
    { repo: "web", dir: "/s/2", status: "abandoned", touched: 1 },
  ],
  features: [secFeat("stale", { runs: ["/s/1", "/s/2"] })],
}, "", "").features[0];
assert.equal(stale.section, "history");
assert.equal(stale.progress, "1 stale · 1 abandoned");

const activeOverWatch = board({
  runs: [
    { repo: "web", dir: "/a/1", status: "running", touched: 2 },
    { repo: "web", dir: "/a/2", steward: "watching", touched: 1 },
  ],
  features: [secFeat("active", { runs: ["/a/1", "/a/2"] })],
}, "", "").features[0];
assert.equal(activeOverWatch.section, "active");

const watchOnly = board({
  runs: [{ repo: "web", dir: "/w/1", steward: "watching", touched: 1 }],
  features: [secFeat("watch", { runs: ["/w/1"] })],
}, "", "").features[0];
assert.equal(watchOnly.section, "watch");

const queuedOnly = board({
  runs: [{ repo: "web", dir: "/q/1", queue: { state: "pending", id: "9" }, touched: 1 }],
  features: [secFeat("queued", { runs: ["/q/1"] })],
}, "", "").features[0];
assert.equal(queuedOnly.section, "active");
assert.equal(queuedOnly.progress, "1 queued");

const helperData = {
  runs: [
    { repo: "web", dir: "/h/1", status: "running", terminal: "t1", touched: 2 },
    { repo: "web", dir: "/h/2", status: "running", terminal: "t1", touched: 1 },
    { repo: "web", dir: "/h/3", status: "running", terminal: "t2", touched: 0 },
  ],
  features: [secFeat("helpers", { runs: ["/h/1", "/h/2", "/h/3"] })],
};
assert.equal(board(helperData, "", "", new Set(["t1", "t2"])).features[0].helperCount, 2);
assert.equal(board(helperData, "", "", new Set(["t1"])).features[0].helperCount, 1);
assert.equal(board(helperData, "", "", new Set()).features[0].helperCount, 0);

const filterData = {
  runs: [
    { repo: "api", dir: "/f/1", status: "running", terminal: "t1", touched: 2 },
    { repo: "web", dir: "/f/2", status: "blocked", question: "Fix", touched: 1 },
  ],
  features: [secFeat("multi", { runs: ["/f/1", "/f/2"] })],
};
const apiOnly = board(filterData, "api", "", new Set(["t1"]));
assert.equal(apiOnly.features[0].section, "active");
assert.equal(apiOnly.features[0].progress, "1 running");
assert.equal(apiOnly.features[0].helperCount, 1);
assert.equal(apiOnly.features[0].blocker, "");
assert.deepEqual(apiOnly.counts, { attention: 0, running: 1, queue: 0, watch: 0, finished: 0 });
const webOnly = board(filterData, "web", "", new Set(["t1"]));
assert.equal(webOnly.features[0].section, "attention");
assert.equal(webOnly.features[0].blocker, "Fix");
assert.equal(webOnly.features[0].helperCount, 0);
assert.deepEqual(webOnly.counts, { attention: 1, running: 0, queue: 0, watch: 0, finished: 0 });
console.log("ok   Feature sections, progress, blockers and helper counts");
