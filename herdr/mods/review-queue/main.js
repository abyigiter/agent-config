// Pull requests to review and to fix, in two lists:
//   Team  PRs where GitHub asks you for a review.
//   Me    your own open PRs, newest first.
// Each row shows who opened it, its checks and its resolved/total review threads. A row opens a details
// dialog: the PR's facts, a Jobs history of every AI review or fix started from here (with a button to the
// agent's tab), and the actions:
//   Review  a harness and model (council or one reviewer on Claude Code, Pi, Antigravity, Codex or Grok).
//           It works in <clone>/.worktree/pr-<n> and posts nothing to the PR: read the findings, then post.
//   Fix     your own open PR with unresolved threads: /fix-pr-reviews on Claude Code, Pi or Antigravity, in
//           <clone>/.worktree/fix-<n> on the PR's branch. It pushes, replies and resolves unless "Push when done" is turned off.
// Worktrees come from bin/pr-worktree.
//
// Optional local settings, never in the repo: ~/.agents/review-queue.json
//   { "excludeOwners": ["some-org"], "excludeAuthors": ["some-service-account"] }

import { View, div } from "gpui-kit";
import { v_flex, h_flex, TextareaState, Textarea } from "gpui-base";
import { exec, run, notify, theme, checking, window, agents, spaces, props, openOverlay, closeOverlay, home, readTextFile, shared, setShared } from "herdr";

const palette = () => /** @type {Record<string, import("gpui-kit").Color>} */ (theme());
const EVERY = 5 * 60 * 1000;
const STORE = "review-queue.lists";
const JOBS = "review-queue.jobs";
const GREEN = "#7fd88f";
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const QUERY = `query($q: String!) { search(query: $q, type: ISSUE, first: 50) { nodes { ... on PullRequest {
  number title url isDraft state mergedAt createdAt updatedAt reviewDecision headRefName baseRefName isCrossRepository
  additions deletions changedFiles
  repository { nameWithOwner name owner { login } }
  author { login ... on User { name } }
  commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
  reviewThreads(first: 100) { totalCount nodes { isResolved } }
} } } }`;

const DETAILS = `query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner:$owner, name:$repo) { pullRequest(number:$number) {
    title state isDraft updatedAt reviewDecision headRefName baseRefName isCrossRepository
    additions deletions changedFiles bodyText headRefOid
    latestReviews(first: 15) { nodes { author { login } state bodyText url } }
    reviewThreads(first: 100) { totalCount nodes {
      isResolved isOutdated path line
      comments(first: 1) { nodes { author { login } bodyText url } }
      last: comments(last: 1) { nodes { author { login } bodyText url } }
    } }
    commits(last: 1) { nodes { commit { statusCheckRollup { state contexts(first: 100) {
      totalCount nodes {
        ... on CheckRun { name status conclusion detailsUrl }
        ... on StatusContext { context state targetUrl }
      }
    } } } } }
  } }
}`;

async function pullDetails(pr) {
  const [owner, repo] = pr.repository.nameWithOwner.split("/");
  const res = await exec("gh", ["api", "graphql", "-f", `query=${DETAILS}`, "-f", `owner=${owner}`, "-f", `repo=${repo}`, "-F", `number=${pr.number}`], { timeout: 25000 });
  if (res.code) throw new Error(res.stderr.trim() || "Unable to load pull request");
  const data = JSON.parse(res.stdout);
  const pull = data.data?.repository?.pullRequest;
  if (!pull || data.errors?.length) throw new Error(data.errors?.[0]?.message || "Pull request unavailable");
  return pull;
}

// What a review says when the harness has no workflow of its own (Codex, Grok).
const plain = (pr) => `Review PR ${pr.repository.nameWithOwner}#${pr.number} ("${pr.title}") blind. Its head is checked out in this folder; the base is origin/${pr.baseRefName} (git diff origin/${pr.baseRefName}...HEAD). Read-only: do not edit files, commit, push or comment on the PR. Look for bugs, security, data loss, regressions and missing tests; style is not a finding. For each finding give severity (must fix / should fix / nit), file:line, what breaks and when, and the fix. End with VERDICT: OK or VERDICT: BLOCK.`;

// Each choice says how to start its harness: argv, and the first message (`task`) Herdr types into it.
// Antigravity takes its first message from -i, and the `agy` shell function adds trust and skip-permissions,
// so it goes through an interactive zsh. `fix` is set where /fix-pr-reviews exists.
const agy = (text) => ["zsh", "-ic", 'agy -i "$1"', "_", text];
const fixText = (pr, push) => `/fix-pr-reviews ${pr.url}${push ? "" : " nopush"}`;
const HARNESSES = [
  { group: "Claude Code", items: [
    { key: "claude-council", label: "Council", note: "Opus + Astra + Kimi", launch: (pr) => ({ argv: ["claude"], task: `/council-review ${pr.url}` }) },
    { key: "claude-opus", label: "Opus 5.6", note: "/code-review", effort: true,
      launch: (pr, e) => ({ argv: ["claude", "--model", "claude-opus-5-6"], task: `/code-review ${e} ${pr.url}` }),
      fix: (pr, push) => ({ argv: ["claude", "--model", "claude-opus-5-6"], task: fixText(pr, push) }), fixNote: "/fix-pr-reviews" },
    { key: "claude-sonnet", label: "Sonnet 5.6", note: "/code-review", effort: true,
      launch: (pr, e) => ({ argv: ["claude", "--model", "claude-sonnet-5-6"], task: `/code-review ${e} ${pr.url}` }),
      fix: (pr, push) => ({ argv: ["claude", "--model", "claude-sonnet-5-6"], task: fixText(pr, push) }), fixNote: "/fix-pr-reviews" },
  ] },
  { group: "Pi", items: [
    { key: "pi-council", label: "Council", note: "GLM + Astra + Kimi", launch: (pr) => ({ argv: ["pi"], task: `/council-review ${pr.url}` }),
      fix: (pr, push) => ({ argv: ["pi"], task: fixText(pr, push) }), fixLabel: "Pi", fixNote: "/fix-pr-reviews, no Claude" },
  ] },
  { group: "Antigravity", items: [
    { key: "agy-council", label: "Council", note: "/council-review", launch: (pr) => ({ argv: agy(`/council-review ${pr.url}`) }),
      fix: (pr, push) => ({ argv: agy(fixText(pr, push)) }), fixLabel: "Antigravity", fixNote: "/fix-pr-reviews" },
  ] },
  { group: "Codex", items: [
    { key: "codex-astra", label: "GPT-6.3 Astra", note: "read-only", effort: true, launch: (pr, e) => ({ argv: ["codex", "--no-daemon", "-m", "gpt-6.3-astra", "-s", "read-only", "-c", `model_reasoning_effort="${e === "max" ? "xhigh" : e}"`], task: plain(pr) }) },
  ] },
  { group: "Grok", items: [
    { key: "grok", label: "Grok 4.7", note: "plan mode", launch: (pr) => ({ argv: ["agent", "--permission-mode", "plan"], task: plain(pr) }) },
  ] },
];
const ITEMS = HARNESSES.flatMap((h) => h.items.map((i) => ({ ...i, group: h.group })));
const REVIEW_ITEMS = ITEMS.filter((i) => i.launch);
const FIX_ITEMS = ITEMS.filter((i) => i.fix).map((i) => ({ ...i, label: i.fixLabel ?? i.label, note: i.fixNote ?? i.note }));
const EFFORTS = ["low", "medium", "high", "xhigh", "max"];
/** @type {import("gpui-kit").Color[]} */
const AVATAR = ["#5b8def", "#4caf7a", "#c75c6a", "#c99a3d", "#8b6fd6", "#3fa3a8", "#d0703f"];

const ago = (iso) => {
  const m = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
  return m < 60 ? `${m}m` : m < 48 * 60 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
};
const isBot = (pr) => /\[bot\]$|^dependabot|^renovate/i.test(pr.author?.login ?? "");
const who = (pr) => (pr.author?.name || pr.author?.login || "?").split(/\s+/)[0];
const initials = (pr) => {
  const parts = (pr.author?.name || pr.author?.login || "?").replace(/\[bot\]$/, "").split(/[\s_-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (parts[1]?.[0] ?? parts[0]?.[1] ?? "")).toUpperCase();
};
const hue = (s) => AVATAR[[...(s ?? "")].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7) % AVATAR.length];
const checks = (pr) => pr.commits?.nodes?.[0]?.commit?.statusCheckRollup?.state ?? null;
const threads = (pr) => {
  const all = pr.reviewThreads?.nodes ?? [];
  const resolved = all.filter((n) => n.isResolved).length;
  return { total: pr.reviewThreads?.totalCount ?? 0, resolved, open: all.length - resolved };
};
const MONO = "Geist Mono";
const checkLabel = (state, t) => {
  if (state === "SUCCESS") return ["Passing", GREEN];
  if (["FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"].includes(state)) return ["Failed", t.blocked];
  if (["SKIPPED", "NEUTRAL", "STALE"].includes(state)) return [state.toLowerCase(), t.muted];
  return state ? ["Pending", t.working] : ["No checks", t.dim];
};
const needsAction = (pr) => threads(pr).open > 0 || ["FAILURE", "ERROR"].includes(checks(pr)) || pr.reviewDecision === "CHANGES_REQUESTED";
const isOpen = (pr) => pr.state === "OPEN";

async function search(q) {
  const r = await exec("gh", ["api", "graphql", "-f", `query=${QUERY}`, "-F", `q=${q} is:pr archived:false sort:updated-desc`]);
  if (r.code !== 0) throw new Error(r.stderr.trim() || `gh exited ${r.code}`);
  return (JSON.parse(r.stdout).data?.search?.nodes ?? []).filter((n) => n?.number);
}

async function settings() {
  try { return JSON.parse((await readTextFile(`${home()}/.agents/review-queue.json`)) ?? "{}"); } catch { return {}; }
}

// ---- jobs: every review or fix started from here, kept per PR in shared (saved) state ------------------

const jobsOf = (url) => (shared(JOBS) ?? {})[url] ?? [];
const setJobs = (url, list) => setShared(JOBS, { .../** @type {object} */ (shared(JOBS)), [url]: list.slice(-20) });
const patchJob = (url, id, patch) => setJobs(url, jobsOf(url).map((j) => (j.id === id ? { ...j, ...patch } : j)));

// What a job is doing now: a setup that outlives a closed dialog is "interrupted"; a started one follows its
// tab's agent.
function jobStatus(j, t) {
  if (j.state === "failed") return { text: j.error || "Failed", color: t.blocked, dismiss: true };
  if (j.state === "setup") {
    return Date.now() - j.startedAt > 180000
      ? { text: "Interrupted", color: t.blocked, dismiss: true }
      : { text: "Setting up worktree…", color: t.working, spin: true };
  }
  if (!spaces().some((s) => s.tabs?.some((tb) => tb.id === j.tab))) return { text: "Tab closed", color: t.dim, dismiss: true };
  const a = agents().find((x) => x.tab === j.tab);
  if (a?.status === "working") return { text: "Working", color: t.working, spin: true, tab: j.tab };
  if (a?.status === "blocked") return { text: "Needs you", color: t.blocked, tab: j.tab };
  if (a?.status === "done") return { text: "Finished", color: GREEN, tab: j.tab };
  return { text: "Open", color: t.muted, tab: j.tab };
}

export default class ReviewQueue extends View {
  init(_p, cx) {
    const p = props() ?? {};
    this.dialog = !!p.start;
    if (this.dialog) return this.initDialog(p, cx);
    this.tab = localStorage.getItem("tab") ?? "team";
    this.hideBots = localStorage.getItem("hideBots") !== "0";
    this.loading = false;
    if (checking()) return;
    cx.timer.every(EVERY, (cx) => window()?.visible !== false && this.refresh(cx));
    this.refresh(cx);
  }

  // ---- panel ---------------------------------------------------------------------------------------

  refresh(cx) {
    if (this.loading) return;
    this.loading = true;
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const cfg = await settings();
        const owners = new Set((cfg.excludeOwners ?? []).map((o) => o.toLowerCase()));
        const authors = new Set((cfg.excludeAuthors ?? []).map((o) => o.toLowerCase()));
        const [team, mineOpen] = await Promise.all([
          search("is:open review-requested:@me"),
          search("is:open author:@me"),
        ]);
        const keep = (list) => list.filter((pr) => !owners.has(pr.repository.owner.login.toLowerCase()) && !authors.has((pr.author?.login ?? "").toLowerCase()));
        const me = [...mineOpen].sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt));
        setShared(STORE, { team: keep(team), me, at: Date.now(), error: "" });
      } catch (e) {
        setShared(STORE, { .../** @type {object} */ (shared(STORE)), error: String(e?.message ?? e) });
      }
      this.loading = false;
      cx.notify();
    });
  }

  setTab(tab, cx) { this.tab = tab; localStorage.setItem("tab", tab); cx.notify(); }

  list() {
    const list = (shared(STORE) ?? {})[this.tab] ?? [];
    return this.hideBots ? list.filter((pr) => !isBot(pr)) : list;
  }

  count(tab) {
    const l = (shared(STORE) ?? {})[tab] ?? [];
    return (this.hideBots ? l.filter((pr) => !isBot(pr)) : l).length;
  }

  // The newest job that still has something to say on the list: running, waiting on you, or just finished.
  liveJob(pr, t) {
    for (const j of [...jobsOf(pr.url)].reverse()) {
      const s = jobStatus(j, t);
      if (s.spin || s.text === "Needs you" || s.text === "Finished") return s;
    }
    return null;
  }

  row(pr, t) {
    const [label, color] = checkLabel(checks(pr), t);
    const th = threads(pr);
    const job = this.liveJob(pr, t);
    const decision = pr.isDraft ? "Draft" : pr.reviewDecision === "APPROVED" ? "Approved"
      : pr.reviewDecision === "CHANGES_REQUESTED" ? "Changes requested" : "";
    const tag = (text, ink) => div().text_size(10).text_color(ink).child(text);
    return v_flex().id(`rq-${pr.url}`).gap(5).px(10).py(10).rounded(7).cursor_pointer()
      .hover((s) => s.bg(t.hover))
      .on_click(() => openOverlay({ mod: "review-queue", kind: "dialog", width: 744, height: 0.81, modal: true, props: { start: pr, mine: this.tab === "me" } }))
      .child(h_flex().items_center().gap(6)
        .child(h_flex().w(18).h(18).flex_none().rounded(9).items_center().justify_center().bg(hue(pr.author?.login))
          .text_size(8).font_semibold().text_color("#ffffff").child(initials(pr)))
        .child(div().flex_1().min_w(0).truncate().text_size(10.5).text_color(t.muted).child(who(pr) + " · " + pr.repository.name))
        .child(div().font_family(MONO).text_size(10).text_color(t.accent).child("#" + pr.number))
        .child(tag(ago(pr.updatedAt), t.dim)))
      .child(div().text_size(12).font_medium().text_color(pr.isDraft ? t.muted : t.foreground).child(pr.title))
      .child(h_flex().gap(9).items_center().flex_wrap()
        .child(tag("● " + (checks(pr) ? "CI " + label.toLowerCase() : label), color))
        .when(th.open > 0, (el) => el.child(tag(th.open + (th.open === 1 ? " open thread" : " open threads"), t.working)))
        .when(!!decision, (el) => el.child(tag(decision, pr.isDraft ? t.muted : pr.reviewDecision === "APPROVED" ? GREEN : t.blocked)))
        .when(!!job, (el) => el.child(tag(job.text, job.color)))
        .when(pr.changedFiles != null && !decision && !job, (el) => el.child(tag(pr.changedFiles + (pr.changedFiles === 1 ? " file" : " files"), t.dim))));
  }

  renderPanel(cx) {
    const t = palette();
    const data = /** @type {{at?: number, error?: string}} */ (shared(STORE) ?? {});
    const tabBtn = (key, label) => h_flex().id(`rq-tab-${key}`).gap(6).px(10).h(26).items_center().rounded(7).cursor_pointer()
      .bg(this.tab === key ? t.raised : t.surface).text_color(this.tab === key ? t.foreground : t.muted)
      .hover((s) => s.bg(t.hover)).on_click((_e, cx) => this.setTab(key, cx))
      .child(label).child(div().text_color(t.dim).child(String(this.count(key))));
    const icon = (id, text, action, on = false) => div().id(id).px(6).h(22).rounded(5).cursor_pointer()
      .text_color(on ? t.accent : t.dim).hover((s) => s.bg(t.hover).text_color(t.foreground)).on_click(action).child(text);
    const rows = this.list();
    const attention = rows.filter(needsAction);
    const rest = rows.filter((pr) => !needsAction(pr));
    const group = (title, list, color) => v_flex().gap(2)
      .child(div().px(10).pt(9).pb(4).text_color(color).font_family(MONO).text_size(10).child(title + "  " + list.length))
      .children(list.map((pr) => this.row(pr, t)));
    return v_flex().size_full().bg(t.chrome).text_color(t.foreground)
      .child(h_flex().h(30).flex_none().px(8).items_center().justify_between().text_size(10).font_medium().text_color(t.dim)
        .child(div().font_medium().text_color(t.foreground).text_size(12).child("Pull requests"))
        .when(!!data.at, (el) => el.child(div().child(this.loading ? "Updating…" : Date.now() - data.at < 60000 ? "Just updated" : "Updated " + ago(new Date(data.at).toISOString()) + " ago")))
        .child(h_flex().gap(2)
          .child(icon("rq-refresh", this.loading ? "⋯" : "↻", (_e, cx) => this.refresh(cx)))
          .child(icon("rq-expand", "⤢", () => run("tab.new", { name: "Reviews", mod: "review-queue", props: { expanded: true } })))))
      .child(h_flex().px(8).pb(6).gap(4).items_center().text_size(10.5)
        .child(tabBtn("team", "Team")).child(tabBtn("me", "Mine"))
        .child(div().flex_1())
        .child(icon("rq-bots", this.hideBots ? "Show bots" : "Hide bots", (_e, cx) => { this.hideBots = !this.hideBots; localStorage.setItem("hideBots", this.hideBots ? "1" : "0"); cx.notify(); }, !this.hideBots)))
      .when(!!data.error, (el) => el.child(div().p(10).text_size(10.5).text_color(t.blocked).child(data.error)))
      .child(div().flex_1().min_h(0).overflow_y_scrollbar().px(4)
        .child(!data.at
            ? div().p(10).text_size(10.5).text_color(t.muted).child("Loading…")
            : rows.length === 0
              ? div().p(10).text_size(10.5).text_color(t.muted).child(this.tab === "team" ? "Nothing waiting on you." : "No open PRs of yours.")
              : v_flex().gap(6)
                .when(!!attention.length, (el) => el.child(group("NEEDS ATTENTION", attention, t.working)))
                .when(!!rest.length, (el) => el.child(group(this.tab === "team" ? "REVIEW REQUESTS" : "MY PULL REQUESTS", rest, t.muted)))));
  }

  // ---- dialog: details, Review form, Fix form ------------------------------------------------------

  initDialog(p, cx) {
    this.pr = p.start;
    this.mine = !!p.mine;
    this.view = p.view ?? "details";
    this.section = p.section ?? "Overview";
    this.runs = [];
    if (!checking()) this.loadDetails(cx);
    this.reviewKey = shared("review-queue.model") ?? "claude-council";
    this.fixKey = shared("review-queue.fixModel") ?? "claude-opus";
    this.effort = shared("review-queue.effort") ?? "high";
    this.push = true;
    this.open = false;
    this.err = "";
    this.tas = {
      review: TextareaState.new({ placeholder: "What should the reviewer focus on? (optional)", rows: 4 }),
      fix: TextareaState.new({ placeholder: "Anything the agent should keep in mind? (optional)", rows: 4 }),
    };
    this.handle = cx.focus_handle();
  }

  loadDetails(cx) {
    if (this.loading) return;
    this.loading = true;
    this.detailError = this.runError = "";
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const updated = await pullDetails(this.pr);
        this.pr = { ...this.pr, ...updated };
      } catch (e) {
        this.detailError = String(e?.message ?? e);
      }
      this.loading = false;
      cx.notify();
    });
    cx.spawn(async (cx) => {
      try {
        const result = await exec("factory-board", ["--pr", this.pr.url], { timeout: 15000 });
        if (result.code) throw new Error("Could not read Factory runs");
        this.runs = JSON.parse(result.stdout).runs;
      } catch (e) {
        this.runError = String(e?.message ?? e);
      }
      cx.notify();
    });
  }

  // One textarea per form, made in init (state can't be created while rendering) so what you typed survives Back.
  textarea(kind) { return this.tas[kind]; }

  go(view, cx) {
    this.view = view;
    this.open = false;
    this.err = "";
    if (view !== "details") { const ta = this.textarea(view); ta.focus(); cx.timer.after(250, () => ta.focus()); }
    cx.notify();
  }

  // Closes the form at once and shows the job in the details; the worktree and tab come after.
  startJob(kind, cx) {
    const pr = this.pr;
    const fix = kind === "fix";
    const item = (fix ? FIX_ITEMS : REVIEW_ITEMS).find((x) => x.key === (fix ? this.fixKey : this.reviewKey)) ?? (fix ? FIX_ITEMS : REVIEW_ITEMS)[0];
    const ctx = this.textarea(kind).value().trim().replace(/\s+/g, " ");
    const effort = !fix && item.effort ? this.effort : null;
    if (!isOpen(pr) || (fix && pr.isCrossRepository)) { this.err = !isOpen(pr) ? "The pull request is closed." : "Fix only works on PRs from a branch in the same repository."; cx.notify(); return; }
    setShared(fix ? "review-queue.fixModel" : "review-queue.model", item.key);
    if (effort) setShared("review-queue.effort", effort);
    const job = { id: Date.now().toString(36), kind, label: `${item.group} · ${item.label}`, effort, push: fix && this.push, state: "setup", startedAt: Date.now() };
    setJobs(pr.url, [...jobsOf(pr.url), job]);
    this.section = "Activity";
    this.go("details", cx);
    cx.spawn(async (cx) => {
      try {
        const slug = pr.repository.nameWithOwner;
        const w = await exec("pr-worktree", fix ? ["--fix", pr.headRefName, slug, String(pr.number)] : [slug, String(pr.number)], { timeout: 120000 });
        const wt = w.stdout.trim().split("\n").pop();
        if (w.code !== 0 || !wt) throw new Error(w.stderr.trim().split("\n").pop() || `pr-worktree exited ${w.code}`);
        const l = fix ? item.fix(pr, job.push) : item.launch(pr, job.effort);
        const tail = ctx ? ` ${fix ? "Extra context" : "Focus"}: ${ctx}` : "";
        const spec = { name: `${fix ? "fix" : "review"} #${pr.number}`, folder: wt, argv: l.argv, focus: false };
        if (l.task) spec.task = l.task + tail;
        else spec.argv = [...l.argv.slice(0, -1), l.argv.at(-1) + tail];
        const r = await exec("herdr-app", ["do", "tab.new", JSON.stringify(spec)], { timeout: 30000 });
        const tab = JSON.parse(r.stdout || "{}").tab;
        if (r.code !== 0 || !tab) throw new Error(r.stderr.trim().split("\n").pop() || "Herdr did not open the tab");
        patchJob(pr.url, job.id, { state: "started", tab, worktree: wt });
        notify({ title: `${fix ? "Fix" : "Review"} started: #${pr.number}`, body: `${job.label}${effort ? ` · ${effort}` : ""}. Click to open the agent tab.`, level: "success", timeout: 12000, action: { name: "tab.select", args: { id: tab } } });
      } catch (e) {
        patchJob(pr.url, job.id, { state: "failed", error: String(e?.message ?? e) });
      }
      cx.notify();
    });
  }

  renderDialog(cx) {
    const t = palette();
    const pr = this.pr;
    const th = threads(pr);
    const merged = pr.state === "MERGED";
    const btn = (id, text, kind, action) => h_flex().id(id).h(34).px(16).items_center().rounded(9).border_1()
      .border_color(kind === "primary" ? t.solid : t.input).bg(kind === "primary" ? t.solid : t.raised)
      .text_color(kind === "primary" ? t.solid_foreground : t.foreground).text_size(11).font_medium().cursor_pointer()
      .hover((s) => s.opacity(0.88)).on_click(action).child(text);
    const field = (text, child) => v_flex().gap(8).child(div().text_size(10).text_color(t.dim).child(text)).child(child);
    const header = (title) => h_flex().items_center().child(div().flex_1().text_size(15).font_semibold().child(title))
      .child(div().text_size(9.5).text_color(t.dim).child("Esc"));
    const prLine = v_flex().gap(6)
      .child(h_flex().gap(8).items_center()
        .child(div().id("rq-open").text_color(t.accent).cursor_pointer().on_click(() => exec("open", [pr.url]))
          .child(`${pr.repository.name}#${pr.number} ↗`))
        .child(div().text_size(10).text_color(t.dim).child(`${merged ? "merged" : pr.isDraft ? "draft" : who(pr)} · ${ago(merged ? pr.mergedAt : pr.updatedAt)}`)))
      .child(div().text_size(11.5).child(pr.title));
    const frame = (...kids) => v_flex().id("rq-dialog").track_focus(this.handle)
      .on_key_down((e, cx) => { if (e.key === "escape") { closeOverlay(props().overlay); cx.stop_propagation(); } })
      .size_full().bg(t.popover).text_color(t.foreground)
      .child(div().flex_1().min_h(0).overflow_y_scrollbar().child(v_flex().p(24).gap(18).children(kids.filter(Boolean))));

    // The model dropdown, grouped by harness; `items` decides which harnesses are offered.
    const picker = (items, key, pick, label) => {
      const cur = items.find((x) => x.key === key) ?? items[0];
      const groups = [...new Set(items.map((x) => x.group))];
      const option = (x) => h_flex().id(`rq-opt-${label}-${x.key}`).h(34).pl(24).pr(12).items_center().justify_between().cursor_pointer()
        .bg(x.key === cur.key ? t.selected : t.background).hover((s) => s.bg(t.hover))
        .on_click((_e, cx) => { pick(x.key); this.open = false; cx.notify(); })
        .child(div().text_size(11).child(x.label)).child(div().text_size(10).text_color(t.dim).child(x.note));
      const group = (g) => v_flex()
        .child(div().h(26).px(12).pt(8).text_size(9.5).font_semibold().text_color(t.dim).child(g.toUpperCase()))
        .children(items.filter((x) => x.group === g).map(option));
      return { cur, el: v_flex().gap(6)
        .child(h_flex().id(`rq-sel-${label}`).h(40).px(12).items_center().justify_between().rounded(9).border_1()
          .border_color(this.open ? t.accent : t.input).bg(t.background).cursor_pointer()
          .on_click((_e, cx) => { this.open = !this.open; cx.notify(); })
          .child(h_flex().gap(8).items_center().child(div().text_size(11.5).child(cur.label)).child(div().text_size(10).text_color(t.dim).child(cur.group)))
          .child(h_flex().gap(8).text_size(10).text_color(t.dim).child(cur.note).child(this.open ? "▴" : "▾")))
        .when(this.open, (el) => el.child(v_flex().pb(4).rounded(9).border_1().border_color(t.input).bg(t.background).overflow_hidden().children(groups.map(group)))) };
    };
    const errLine = () => (this.err ? div().text_size(10.5).text_color(t.blocked).child(this.err) : null);

    if (this.view === "review") {
      const p = picker(REVIEW_ITEMS, this.reviewKey, (k) => { this.reviewKey = k; }, "review");
      return frame(
        header("Start a review"), prLine,
        field("Additional context (optional)", Textarea.new(this.textarea("review")).p(10).rounded(9).border_1().border_color(t.input).bg(t.background).text_size(11.3)),
        field("Model", p.el),
        !this.open && p.cur.effort
          ? field("Effort", h_flex().gap(8).children(EFFORTS.map((e) => h_flex().id(`rq-effort-${e}`).h(30).px(14).items_center().rounded(15)
            .border_1().border_color(e === this.effort ? t.accent : t.input).bg(e === this.effort ? t.raised : t.background)
            .text_size(11).text_color(e === this.effort ? t.foreground : t.muted).cursor_pointer()
            .on_click((_ev, cx) => { this.effort = e; cx.notify(); }).child(e))))
          : null,
        !this.open ? div().text_size(10).text_color(t.dim).child(p.cur.key.endsWith("council") ? "Three blind reviewers in panes; the main session merges and ranks by agreement. Nothing is posted to the PR." : "One blind reviewer. Nothing is posted to the PR.") : null,
        errLine(),
        h_flex().pt(4).gap(8).justify_end()
          .child(btn("rq-back", "Back", "secondary", (_e, cx) => this.go("details", cx)))
          .child(btn("rq-go", "Start review", "primary", (_e, cx) => this.startJob("review", cx))));
    }

    if (this.view === "fix") {
      const p = picker(FIX_ITEMS, this.fixKey, (k) => { this.fixKey = k; }, "fix");
      return frame(
        header("Fix review comments"), prLine,
        div().text_size(10.5).text_color(t.dim).child(`${th.open} unresolved thread${th.open === 1 ? "" : "s"}. The workflow reads every comment, fixes the valid ones, shows you the diff, then replies to and resolves the threads. It pushes to the PR branch, then replies and resolves, unless you turn Push off.`),
        field("Additional context (optional)", Textarea.new(this.textarea("fix")).p(10).rounded(9).border_1().border_color(t.input).bg(t.background).text_size(11.3)),
        field("Harness", p.el),
        !this.open
          ? h_flex().id("rq-push").gap(10).items_center().cursor_pointer().on_click((_e, cx) => { this.push = !this.push; cx.notify(); })
            .child(h_flex().w(18).h(18).items_center().justify_center().rounded(5).border_1().border_color(this.push ? t.accent : t.input).bg(this.push ? t.accent : t.background)
              .text_size(10.5).text_color(t.accent_foreground).child(this.push ? "✓" : ""))
            .child(v_flex().gap(2).child(div().text_size(11).child("Push when done"))
              .child(div().text_size(10).text_color(t.dim).child(this.push ? "It pushes to the PR branch, then replies and resolves. Never force-pushes." : "Off: it stops after committing and waits for you to say push.")))
          : null,
        errLine(),
        h_flex().pt(4).gap(8).justify_end()
          .child(btn("rq-back", "Back", "secondary", (_e, cx) => this.go("details", cx)))
          .child(btn("rq-go", "Start fix", "primary", (_e, cx) => this.startJob("fix", cx))));
    }

    // details
    const c = checks(pr);
    const jobs = [...jobsOf(pr.url)].reverse();
    const fact = (text, color) => div().text_size(10.5).text_color(color ?? t.muted).child(text);
    const decision = { APPROVED: ["Approved", GREEN], CHANGES_REQUESTED: ["Changes requested", t.blocked], REVIEW_REQUIRED: ["Review required", t.muted] }[pr.reviewDecision];
    const jobRow = (j) => {
      const s = jobStatus(j, t);
      return h_flex().id(`rq-job-${j.id}`).gap(10).py(7).items_center().border_t(1).border_color(t.border)
        .child(h_flex().h(18).w(58).flex_none().items_center().justify_center().rounded(9).border_1().border_color(j.kind === "fix" ? t.accent : t.input)
          .text_size(9.5).text_color(j.kind === "fix" ? t.accent : t.muted).child(j.kind === "fix" ? "Fix" : "Review"))
        .child(v_flex().flex_1().min_w(0).gap(1)
          .child(div().truncate().text_size(11).child(j.label))
          .child(h_flex().gap(6).text_size(10).text_color(s.color)
            .child(s.spin ? div().frames(SPIN, 90) : div().child("●"))
            .child(div().truncate().child(s.text))
            .child(div().text_color(t.dim).child(`· ${ago(new Date(j.startedAt).toISOString())}${j.effort ? ` · ${j.effort}` : ""}${j.push ? " · push" : ""}`))))
        .when(!!s.tab, (el) => el.child(btn(`rq-agent-${j.id}`, "Agent", "secondary", () => { run("tab.select", { id: s.tab }); closeOverlay(props().overlay); }).h(28)))
        .when(!!s.dismiss, (el) => el.child(btn(`rq-dismiss-${j.id}`, "Dismiss", "secondary", (_e, cx) => { setJobs(pr.url, jobsOf(pr.url).filter((x) => x.id !== j.id)); cx.notify(); }).h(28)));
    };
    const canFix = this.mine && isOpen(pr) && !pr.isCrossRepository && th.open > 0;
    const [ci, ciColor] = checkLabel(c, t);
    const badge = (text, color) => div().text_size(10.5).font_medium().px(7).py(3).rounded(5).bg(t.raised).text_color(color).child(text);
    const label = (text) => div().font_family(MONO).text_size(10).text_color(t.muted).child(text);
    const link = (id, title, url) => div().id(id).text_color(t.accent).text_size(11).cursor_pointer()
      .hover((s) => s.text_color(t.foreground)).on_click(() => { if (url?.startsWith("https://")) exec("open", [url]); }).child(title);
    const contexts = pr.commits?.nodes?.[0]?.commit?.statusCheckRollup?.contexts;
    const items = contexts?.nodes ?? [];
    const tab = (key, count) => h_flex().id("rq-section-" + key).px(10).gap(6).h(36).items_center().cursor_pointer()
      .text_size(11.5).font_medium().text_color(this.section === key ? t.foreground : t.muted)
      .border_b(2).border_color(this.section === key ? t.accent : t.popover).hover((s) => s.text_color(t.foreground))
      .on_click((_e, cx) => { this.section = key; cx.notify(); }).child(key)
      .when(count != null, (el) => el.child(label(String(count))));
    const body = v_flex().w_full().gap(14).px(22).py(18);
    const empty = (text) => fact(this.loading ? "Updating…" : this.detailError ? "Details unavailable. Retry the GitHub refresh." : text);
    const comment = (id, item) => v_flex().gap(6)
      .child(h_flex().items_center().justify_between().child(fact("@" + (item.author?.login || "unknown"), t.foreground))
        .child(link(id, "View ↗", item.url)))
      .child(div().text_size(12).child(item.bodyText || "No comment text."));
    if (this.section === "Overview") {
      body.child(label("DESCRIPTION"));
      body.child(pr.bodyText ? div().text_size(12).child(pr.bodyText) : empty("No description provided."));
      const reviews = pr.latestReviews?.nodes ?? [];
      body.child(label("LATEST REVIEWS"));
      if (!reviews.length) body.child(empty("No reviews submitted."));
      reviews.forEach((review, i) => body.child(v_flex().gap(6).border_t(1).border_color(t.border).pt(10)
        .child(h_flex().items_center().gap(9)
          .child(fact("@" + (review.author?.login || "unknown"), t.foreground))
          .child(badge(review.state.replaceAll("_", " ").toLowerCase(), review.state === "APPROVED" ? GREEN : review.state === "CHANGES_REQUESTED" ? t.blocked : t.muted))
          .child(div().flex_1()).child(link("rq-review-" + i, "View ↗", review.url)))
        .when(!!review.bodyText, (el) => el.child(div().text_size(12).child(review.bodyText)))));
    } else if (this.section === "Threads") {
      const threads = [...(pr.reviewThreads?.nodes ?? [])].sort((a, b) => Number(a.isResolved) - Number(b.isResolved));
      if (!threads.length) body.child(empty("No review threads."));
      if (threads.length < th.total) body.child(fact("Showing the first " + threads.length + " of " + th.total + " threads.", t.working));
      threads.forEach((thread, i) => {
        const first = thread.comments?.nodes?.[0], last = thread.last?.nodes?.[0];
        if (!first) return;
        body.child(v_flex().gap(10).rounded(8).bg(t.raised).p(13)
          .child(h_flex().items_center().gap(8)
            .child(fact(thread.isResolved ? "Resolved" : "Open", thread.isResolved ? GREEN : t.working))
            .when(thread.isOutdated, (el) => el.child(fact("Outdated")))
            .child(div().flex_1().min_w(0).truncate().font_family(MONO).text_size(10.5).child(thread.path + (thread.line ? ":" + thread.line : ""))))
          .child(comment("rq-first-" + i, first))
          .when(!!last && first.url !== last.url, (el) => el.child(v_flex().gap(6).border_t(1).border_color(t.border).pt(9)
            .child(label("LATEST REPLY")).child(comment("rq-last-" + i, last)))));
      });
    } else if (this.section === "Checks") {
      if (!items.length) body.child(empty("No checks on this revision."));
      if (items.length < contexts?.totalCount) body.child(fact("Showing the first " + items.length + " of " + contexts.totalCount + " checks.", t.working));
      const state = (item) => item.state || item.conclusion || item.status;
      const rank = (item) => ({ Failed: 0, Pending: 1 }[checkLabel(state(item), t)[0]] ?? 2);
      body.child(v_flex().children([...items].sort((a, b) => rank(a) - rank(b)).map((item, i) => {
        const url = item.detailsUrl || item.targetUrl;
        return h_flex().gap(10).py(9).border_b(1).border_color(t.border).items_center()
          .child(div().w(94).text_size(10.5).text_color(checkLabel(state(item), t)[1]).child(state(item).replaceAll("_", " ").toLowerCase()))
          .child(div().flex_1().min_w(0).text_size(11.5).child(item.name || item.context))
          .when(!!url, (el) => el.child(link("rq-check-" + i, "Logs ↗", url)));
      })));
    } else {
      body.child(label("FACTORY RUNS"));
      if (!this.runs.length) body.child(fact(this.runError || "No linked Factory runs."));
      this.runs.forEach((r, i) => body.child(h_flex().id("rq-run-" + i).p(11).gap(10).items_center().rounded(8).bg(t.raised)
        .cursor_pointer().hover((s) => s.bg(t.hover))
        .on_click(() => openOverlay({ mod: "factory", kind: "dialog", width: 744, height: 0.81, modal: true, props: { start: r } }))
        .child(v_flex().flex_1().min_w(0).gap(4)
          .child(div().text_size(12).truncate().child(r.task || r.workflow))
          .child(fact([r.workflow, r.status, ago(new Date(r.touched).toISOString()) + " ago"].join(" · "))))
        .child(fact("View run →", t.accent))));
      body.child(label("REVIEW AND FIX JOBS"));
      body.child(jobs.length ? v_flex().children(jobs.map(jobRow)) : fact("No jobs started from here."));
    }
    return v_flex().id("rq-dialog").track_focus(this.handle).size_full().bg(t.popover).text_color(t.foreground)
      .border_t(3).border_color(t.accent)
      .on_key_down((e, cx) => { if (e.key === "escape") { closeOverlay(props().overlay); cx.stop_propagation(); } })
      .child(v_flex().flex_none().px(22).pt(16).gap(8)
        .child(h_flex().gap(8).items_center()
          .child(link("rq-open", pr.repository.nameWithOwner + " #" + pr.number + " ↗", pr.url))
          .child(fact(who(pr) + " · " + ago(pr.updatedAt) + " ago")).child(div().flex_1())
          .child(btn("rq-reload", this.loading ? "Updating…" : "Refresh", "secondary", (_e, cx) => this.loadDetails(cx)).h(25).px(9))
          .child(btn("rq-close", "Close", "secondary", () => closeOverlay(props().overlay)).h(25).px(9)))
        .child(div().text_size(17).font_semibold().child(pr.title))
        .child(h_flex().gap(9).items_center()
          .child(div().flex_1().min_w(0).truncate().font_family(MONO).text_size(10.5).text_color(t.muted).child(pr.headRefName + " → " + pr.baseRefName))
          .when(pr.changedFiles != null, (el) => el.child(fact(pr.changedFiles + (pr.changedFiles === 1 ? " file" : " files")))
            .child(fact("+" + pr.additions, GREEN)).child(fact("−" + pr.deletions, t.blocked))))
        .child(h_flex().gap(7).items_center().flex_wrap()
          .child(badge(!isOpen(pr) ? pr.state : pr.isDraft ? "Draft" : "Open", isOpen(pr) ? t.accent : t.muted))
          .child(badge(c ? "CI " + ci.toLowerCase() : ci, ciColor))
          .child(badge(th.open + " open · " + th.resolved + " resolved" + (th.total > th.open + th.resolved ? " (partial)" : ""), th.open ? t.working : t.muted))
          .when(!!decision && isOpen(pr), (el) => el.child(badge(decision[0], decision[1]))))
        .child(h_flex().gap(7).child(tab("Overview")).child(tab("Threads", th.total))
          .child(tab("Checks", contexts?.totalCount)).child(tab("Activity", jobs.length + this.runs.length))))
      .child(div().id("rq-body-" + this.section).flex_1().min_h(0).bg(t.background).overflow_y_scrollbar().child(body))
      .child(v_flex().flex_none().px(20).py(14).gap(6)
        .when(!!this.detailError || !!this.err, (el) => el.child(fact(this.detailError || this.err, t.blocked)))
        .child(h_flex().gap(8).items_center()
          .child(div().flex_1().truncate().font_family(MONO).text_size(10.5).text_color(t.dim).child(pr.headRefOid?.slice(0, 8) || pr.repository.name))
          .child(btn("rq-github", "GitHub ↗", "secondary", () => exec("open", [pr.url])))
          .when(canFix, (el) => el.child(btn("rq-fix", "Fix comments", "secondary", (_e, cx) => this.go("fix", cx))))
          .when(isOpen(pr), (el) => el.child(btn("rq-review", "Review", "primary", (_e, cx) => this.go("review", cx))))));
  }

  render(cx) {
    return this.dialog ? this.renderDialog(cx) : this.renderPanel(cx);
  }
}
