/**
 * @typedef {{repo: string, dir: string, task: string, workflow: string, status: string, touched: number,
 *   step?: string, worktree?: string, pr?: string, pr_outcome?: string, steward?: string, watcher_health?: string,
 *   feature?: string, budget_block?: string, question?: string, queue?: {state: string, dir: string, id: string, rc?: number | string},
 *   terminal?: string, panes?: {terminal?: string, tab?: string, panes: number, helper?: boolean}}} Run
 * @typedef {{id: string, task: string, reason?: string, revision?: string}} Pending
 * @typedef {{repo: string, dir: string, pending_items: Pending[], paused: boolean, pending: number,
 *   running: number, blocked: number, failed: number}} Queue
 * @typedef {{id: string, name: string, repo: string, owner: "live" | "offline" | "unknown", terminal?: string,
 *   refs: string[], prs?: string[], pending: number, inbox: string[], runs: string[]}} Feature
 * @typedef {"attention" | "active" | "watch" | "history"} FeatureSection
 * @typedef {{id: string, name: string, repo: string, owner: "live" | "offline" | "unknown", terminal?: string,
 *   refs: string[], prs: string[], pending: number, inbox: string[], runs: Run[], historical: string[],
 *   section: FeatureSection, progress: string, blocker: string, helperCount: number}} FeatureGroup
 * @typedef {{runs: Run[], queues: Queue[], features?: Feature[], at: number}} Snapshot
 * @typedef {{attention: number, running: number, queue: number}} Totals
 */

export const LABEL = { attention: "Attention", running: "Running", queue: "Queue", watch: "PR watch", finished: "Finished" };
export const STATIONS = Object.keys(LABEL);

// Mods have no reliable originating terminal. Only attach to a live main in this checkout.
export const queueParent = (dir, panes, terminals) => {
  const live = terminals.filter((t) => !t.parent && t.state === "live");
  return panes.find((p) => p.cwd === dir && live.some((t) => t.address === p.terminal))?.terminal;
};

/** @param {Run} r */
export const watching = (r) => !!r.steward && (r.steward === "watching" || r.steward.startsWith("fixing"));
/** @param {{pr?: string}} r */
export const prNum = (r) => String(r.pr || "").match(/(?:^|\/)(\d+)\/?(?:[?#].*)?$/)?.[1];
export const canOpenPR = (url) => /^https:\/\/[a-z0-9.-]+(?::\d+)?\/[\w.-]+\/[\w.-]+\/pull\/\d+\/?(?:[?#][^\s]*)?$/i.test(url);

/** @param {Run} r */
export function display(r) {
  if (r.queue?.state === "pending") return ["queue", "queued"];
  if (r.budget_block) return ["attention", "budget blocked"];
  if (r.steward === "blocked") return ["attention", "steward blocked"];
  if (r.status === "blocked" || r.status === "failed") return ["attention", r.status];
  if (r.watcher_health === "missing") return ["attention", "watcher offline"];
  if (r.watcher_health === "overdue") return ["attention", "poll overdue"];
  if (r.watcher_health === "unknown") return ["attention", "watcher unverified"];
  if (r.watcher_health === "starting") return ["watch", "starting"];
  if (watching(r)) return ["watch", r.steward.startsWith("fixing") ? "fixing PR" : "watching PR"];
  if (r.status === "running") return ["running", "running"];
  const outcome = r.pr_outcome === "closed_unmerged" ? "closed unmerged" : r.pr_outcome;
  return ["finished", outcome || r.status];
}

/** @param {Run[]} runs @param {number} pending */
export function featureProgress(runs, pending) {
  const counts = new Map();
  for (const r of runs) {
    const [station] = display(r);
    const label = station === "finished" ? r.status : station === "watch" ? "watching"
      : station === "attention" ? "needs attention" : station === "queue" ? "queued" : station;
    counts.set(label, (counts.get(label) || 0) + 1);
  }
  const parts = [...counts].map(([label, n]) => `${n} ${label}`);
  if (pending) parts.push(`${pending} follow-up${pending === 1 ? "" : "s"}`);
  return parts.join(" · ") || "No runs yet";
}

/** @param {Run} r */
export const canResume = (r) => r.status === "blocked" && r.queue?.state === "blocked" && !!r.queue.dir && !r.budget_block;
/** @param {Queue} q @param {Pending} item */
export const waiting = (q, item) => item.reason || (q.paused ? "queue paused" : "");

/** @param {Run} r */
function priority(r) {
  if (canResume(r)) return 0;
  if (r.budget_block || r.status === "blocked" || r.steward === "blocked") return 1;
  return r.status === "failed" ? 2 : 3;
}

/** @param {Run} r */
export function reason(r) {
  const message = (r.budget_block || r.question || "").split("\n")
    .map((line) => line.trim().replace(/^#+\s*/, ""))
    .find((line) => line && !/^(blocked|blocker|question|report):?$/i.test(line));
  if (message) return message;
  if (canResume(r)) return "Answer and resume in run details";
  if (r.steward === "blocked") return "Review the steward report";
  if (r.status === "blocked") return "Answer in the agent terminal";
  if (r.status === "failed") {
    const exit = r.queue?.rc;
    return [r.step && `Step ${r.step}`, exit != null && `Exit ${exit}`, "Inspect run checks"].filter(Boolean).join(" · ");
  }
  if (r.watcher_health === "overdue") return "Missed PR polls · inspect steward/log";
  if (r.watcher_health === "missing") return "Watcher offline · check PR in run details";
  return "Watcher unverified · check PR in run details";
}

/** @param {Run} r @param {Set<string> | Map<string, string>} helpers @returns {Run} */
export function withHelper(r, helpers) {
  if (r.panes && !r.panes.helper) return r;
  if (r.terminal && helpers.has(r.terminal)) return { ...r, panes: { terminal: r.terminal, helper: true, panes: 0 } };
  return r.panes?.helper ? { ...r, panes: undefined } : r;
}

// Station totals follow the filters. The repo picker always shows the whole snapshot.
/** @param {Snapshot} data @param {Set<string> | Map<string, string>} helpers */
export function board(data, repo = "", search = "", helpers = new Set()) {
  const query = search.trim().toLowerCase();
  /** @param {...unknown} parts */
  const matches = (...parts) => parts.some((part) => part && String(part).toLowerCase().includes(query));
  /** @param {Run} r @param {string} word */
  const matchRun = (r, word) => matches(r.repo, r.task, r.workflow, r.step, word, r.question, r.budget_block,
    r.worktree, r.pr, prNum(r) && `#${prNum(r)}`, r.queue?.id, r.panes?.terminal);
  const runs = (data?.runs ?? []).map((row) => withHelper(row, helpers));

  // Resolve feature groups first so each grouped run renders once, under its feature.
  /** @type {Map<string, string>} run dir -> feature id */
  const dirFeature = new Map();
  for (const f of data?.features ?? []) for (const dir of f.runs ?? []) if (!dirFeature.has(dir)) dirFeature.set(dir, f.id);
  /** @type {Map<string, Run[]>} */
  const member = new Map();
  for (const f of data?.features ?? []) member.set(f.id, []);
  for (const r of runs) {
    const fid = dirFeature.get(r.dir) ?? r.feature;
    if (fid && member.has(fid)) member.get(fid).push(r);
  }
  /** @type {Set<string>} run dirs rendered inside a visible feature */
  const grouped = new Set();
  const featureMatches = new Set();
  /** @type {FeatureGroup[]} */
  const features = [];
  const snapDirs = new Set(runs.map((r) => r.dir));
  for (const f of data?.features ?? []) {
    const all = member.get(f.id) ?? [];
    const shown = repo ? all.filter((r) => r.repo === repo) : all;
    const byRepo = !repo || f.repo === repo || shown.length > 0;
    const direct = query && matches(f.id, f.name, ...(f.inbox ?? []), ...(f.refs ?? []).filter((r) => r.startsWith("epic ")));
    const bySearch = !query || direct || matches(f.repo, ...(f.refs ?? []), ...(f.prs ?? []))
      || shown.some((r) => matchRun(r, display(r)[1]) || (display(r)[0] === "attention" && matches(reason(r))));
    if (!byRepo || !bySearch) continue;
    for (const r of shown) {
      grouped.add(r.dir);
      if (direct) featureMatches.add(r.dir);
    }
    const urls = f.prs ?? shown.map((r) => r.pr ?? "");
    const prs = [...new Set(urls.filter(canOpenPR))];
    const historical = (f.runs ?? []).filter((dir) => !snapDirs.has(dir));
    const pendingCount = f.pending ?? f.inbox?.length ?? 0;
    const attention = shown.filter((r) => display(r)[0] === "attention")
      .sort((a, b) => priority(a) - priority(b) || (b.touched ?? 0) - (a.touched ?? 0));
    const stations = shown.map((r) => display(r)[0]);
    const neverStarted = !shown.length && !historical.length;
    const section = attention.length || pendingCount ? "attention"
      : stations.includes("running") || stations.includes("queue") || neverStarted ? "active"
      : stations.includes("watch") ? "watch" : "history";
    const helperTerms = new Set(shown.filter((r) => r.panes?.helper)
      .map((r) => r.panes.terminal ?? r.terminal).filter(Boolean));
    if (helpers instanceof Map && f.owner === "live" && f.terminal) {
      for (const [address, parent] of helpers) if (parent === f.terminal) helperTerms.add(address);
    }
    features.push({ ...f, prs, runs: shown, historical, section,
      progress: featureProgress(shown, pendingCount),
      blocker: attention.length ? reason(attention[0]) : "",
      helperCount: helperTerms.size });
  }

  const buckets = Object.fromEntries(STATIONS.map((key) => [key, /** @type {Run[]} */ ([])]));
  /** @type {Map<string, Totals>} */
  const repos = new Map();
  /** @param {string} name */
  const summary = (name) => {
    if (!repos.has(name)) repos.set(name, { attention: 0, running: 0, queue: 0 });
    return repos.get(name);
  };
  // A pending item owns its linked run, including when only the run matches the search.
  /** @type {Map<string, Run>} */
  const bound = new Map();
  for (const r of runs) {
    const [station, word] = display(r);
    const totals = summary(r.repo);
    if (station === "queue") {
      bound.set(`${r.repo}/${r.queue.id}`, r);
      continue;
    }
    if (station === "attention" || station === "running") totals[station]++;
    if (repo && r.repo !== repo) continue;
    if (!query || featureMatches.has(r.dir) || matchRun(r, word) || (station === "attention" && matches(reason(r)))) buckets[station].push(r);
  }
  buckets.attention.sort((a, b) => priority(a) - priority(b) || b.touched - a.touched);
  const counts = Object.fromEntries(STATIONS.map((key) => [key, buckets[key].length]));
  const queues = [];
  for (const q of data?.queues ?? []) {
    const items = q.pending_items ?? [];
    const totals = summary(q.repo);
    totals.queue += items.length;
    // A claim occupies a slot before there is a run row to render.
    const starting = Math.max(0, (q.running ?? 0) - totals.running);
    totals.running += starting;
    if (repo && q.repo !== repo) continue;
    if (!query) counts.running += starting;
    const all = !query || matches(q.repo, q.paused && "queue paused");
    const pending_items = [];
    for (const item of items) {
      const run = bound.get(`${q.repo}/${item.id}`);
      if (all || matches(item.task, item.id, waiting(q, item) || "Ready") || (run && (featureMatches.has(run.dir) || matchRun(run, "queued")))) {
        pending_items.push({ ...item, run });
      }
    }
    counts.queue += pending_items.length;
    if (all || pending_items.length) queues.push({ ...q, pending_items });
  }
  // Never hide an idle feature's repo from the picker.
  for (const f of data?.features ?? []) summary(f.repo);
  return { buckets, counts, queues, repos, features, grouped };
}
