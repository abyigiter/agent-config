import assert from "node:assert/strict";
import { board, canOpenPR, queueParent, reason } from "../herdr/mods/factory/board.js";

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
