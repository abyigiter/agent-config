// Factory board: every workflow run of the last 48 hours across repos, live from ~/.agents/repos (bin/factory-board),
// grouped Needs you / Running / Finished, with step, tier, review round and PR; `N ▸` jumps to the Herdr tab with the run's panes. Each repo with an agent-queue shows
// its counts and a Run button (agent-queue run, in a new tab). A row opens its details; a blocked queue run shows its
// question and takes the answer: agent-queue answer writes it to the run, then the queue runs again with resume.

import { View, div } from "gpui-kit";
import { v_flex, h_flex, TextareaState, Textarea } from "gpui-base";
import { exec, run, theme, checking, window, props, openOverlay, closeOverlay, shared, setShared } from "herdr";

const EVERY = 15 * 1000;
const STORE = "factory.board";
const GREEN = "#7fd88f";
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const GROUPS = [["blocked", "Needs you"], ["running", "Running"], ["finished", "Finished"]];

const ago = (ms) => {
  const m = Math.max(0, Math.round((Date.now() - ms) / 60000));
  return m < 60 ? `${m}m` : m < 48 * 60 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
};
const group = (r) => (r.status === "blocked" || r.steward === "blocked" ? "blocked" : r.status === "running" ? "running" : "finished");
const color = (r, t) => ({ blocked: t.blocked, running: t.working, done: GREEN, failed: t.blocked }[r.status] ?? t.idle);
const facts = (r) => [r.repo, r.workflow, r.step && `step ${r.step}`, r.tier && r.tier !== "1" && `tier ${r.tier}`,
  r.round && `round ${r.round}`, r.replan && r.replan !== "0" && "replanned", r.steward && `steward ${r.steward}`,
  r.pr_outcome === "merged" && "merged", r.pr_outcome === "closed_unmerged" && "closed unmerged"].filter(Boolean).join(" · ");
const budgetFacts = (r) => {
  const b = r.budget;
  if (!b) return "";
  const parts = [];
  if (b.seconds != null) parts.push(b.seconds < 60 ? `${b.seconds}s` : `${Math.floor(b.seconds / 60)}m ${b.seconds % 60}s`);
  if (b.retries != null) parts.push(`${b.retries} ${b.retries === 1 ? "retry" : "retries"}`);
  if (b.reviews != null) parts.push(`${b.reviews} ${b.reviews === 1 ? "review" : "reviews"}`);
  if (b.usd) parts.push("USD cap unsupported");
  if (b.started === false && r.dir) parts.push("timer not started");
  return `${r.id && !r.bound ? "Limits" : "Remaining"} · ${parts.join(" · ")}`;
};
const watching = (r) => !!r.steward && (r.steward === "watching" || r.steward.startsWith("fixing"));
// Runs the queue of a repo in a new tab, so its output stays visible.
const runQueue = (dir, repo) => run("tab.new", { name: `queue ${repo}`.slice(0, 40), folder: dir, argv: ["zsh", "-lc", "agent-queue run; exec zsh"] });

export default class Factory extends View {
  init(_p, cx) {
    const p = props() ?? {};
    this.dialog = !!p.start;
    this.busy = Object.create(null);
    if (this.dialog) {
      this.r = p.start;
      this.err = "";
      this.answer = TextareaState.new({ placeholder: "Your answer to the question", rows: 4 });
      this.handle = cx.focus_handle();
      if (!checking()) cx.timer.every(EVERY, (cx) => this.refresh(cx));
      return;
    }
    this.loading = false;
    this.err = "";
    this.confirm = null;
    if (checking()) return;
    cx.timer.every(EVERY, (cx) => window()?.visible !== false && this.refresh(cx));
    this.refresh(cx);
  }

  refresh(cx) {
    if (this.loading) {
      this.refreshAgain = true;
      return;
    }
    this.loading = true;
    cx.spawn(async (cx) => {
      try {
        const r = await exec("factory-board", ["48"], { timeout: 30000 });
        if (r.code !== 0) throw new Error(r.stderr.trim().split("\n").pop() || `factory-board exited ${r.code}`);
        const data = JSON.parse(r.stdout);
        if (this.dialog) {
          const current = data.runs.find((row) => row.dir === this.r.dir);
          if (!current || (this.r.pr && current.pr !== this.r.pr)) throw new Error("Run changed. Reopen it from the board.");
          this.r = current;
        }
        setShared(STORE, { ...data, at: Date.now() });
        this.err = "";
      } catch (e) {
        this.err = String(e?.message ?? e);
      }
      this.loading = false;
      if (this.refreshAgain) {
        this.refreshAgain = false;
        this.refresh(cx);
      }
      cx.notify();
    });
  }

  // Run a queue or steward mutation, guard duplicate clicks, surface stale-action errors, then refresh.
  queueAction(cx, id, cmd, args) {
    if (this.busy[id]) return;
    this.busy[id] = true;
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const r = await exec("zsh", ["-lc", cmd, "_", ...args], { timeout: 30000 });
        if (r.code !== 0) this.err = r.stderr.trim().split("\n").pop() || `${cmd} exited ${r.code}`;
        else {
          this.err = "";
          if (this.dialog) this.r = { ...this.r, stop_requested: true };
          this.refresh(cx);
        }
      } catch (e) {
        this.err = String(e?.message ?? e);
      } finally {
        this.busy[id] = false;
        cx.notify();
      }
    });
  }

  row(r, t) {
    return h_flex().id(`fb-${r.dir}`).gap(8).px(8).py(6).rounded(8).items_center().cursor_pointer().hover((x) => x.bg(t.hover))
      .on_click(() => openOverlay({ mod: "factory", kind: "dialog", width: 520, modal: true, props: { start: r } }))
      .child(div().w(12).flex_none().text_size(10).text_color(color(r, t))
        .when(r.status === "running", (el) => el.frames(SPIN, 90)).when(r.status !== "running", (el) => el.child("●")))
      .child(v_flex().flex_1().min_w(0).gap(1)
        .child(div().truncate().text_size(11).text_color(r.status === "abandoned" ? t.muted : t.foreground).child(r.task || "(no task)"))
        .child(div().truncate().text_size(9.5).text_color(t.dim).child(`${facts(r)} · ${r.status} · ${ago(r.touched)}`)))
      .when(!!r.panes, (el) => el.child(div().id(`fb-go-${r.dir}`).flex_none().px(6).h(20).flex().items_center().rounded(5).text_size(10)
        .text_color(t.accent).hover((x) => x.bg(t.raised)).on_click((_e, cx) => { cx.stop_propagation(); run("tab.select", { id: r.panes.tab }); })
        .child(`${r.panes.panes} ▸`)))
      .when(!!r.pr, (el) => el.child(div().flex_none().text_size(10).text_color(t.accent).child("PR")));
  }

  renderPanel() {
    const t = theme();
    const data = shared(STORE);
    const runs = data?.runs ?? [];
    const icon = (id, text, action) => div().id(id).px(6).h(22).rounded(5).cursor_pointer()
      .text_color(t.dim).hover((s) => s.bg(t.hover).text_color(t.foreground)).on_click(action).child(text);
    const pending = (q, item) => {
      const key = `${q.repo}-${item.id}-${item.revision}`;
      const confirming = this.confirm === key;
      const ask = (value, cx) => { this.confirm = value; cx.notify(); };
      const remove = (_e, cx) => {
        if (!confirming) return ask(key, cx);
        this.confirm = null;
        this.queueAction(cx, key, 'cd "$1" && agent-queue drop-pending "$2" "$3" "$4" "$5"', [q.dir, item.id, q.repo, item.task, item.revision]);
      };
      return h_flex().gap(6).px(4).py(3).items_center().text_size(10)
        .child(v_flex().flex_1().min_w(0).gap(2)
          .child(div().when(!confirming, (el) => el.truncate()).child(item.task))
          .child(div().text_size(9.5).text_color(confirming ? t.blocked : t.dim)
            .child(confirming ? `Remove ${q.repo} / ${item.id}?` : [item.reason || "Ready", budgetFacts(item)].filter(Boolean).join(" · "))))
        .when(confirming, (el) => el.child(icon(`fq-cancel-${key}`, "Cancel", (_e, cx) => ask(null, cx))))
        .when(!!q.dir && !!item.revision, (el) => el.child(icon(`fq-drop-${key}`, this.busy[key] ? "…" : confirming ? "Confirm" : "Remove", remove)));
    };
    const queue = (q) => v_flex().id(`fq-${q.repo}`).gap(2).px(8).py(4)
      .child(h_flex().gap(8).items_center().text_size(10)
        .child(div().flex_1().truncate().text_color(t.muted).child(`${q.repo}: ${q.pending} queued · ${q.running} running${q.blocked ? ` · ${q.blocked} blocked` : ""}${q.failed ? ` · ${q.failed} failed` : ""}${q.paused ? " · paused" : ""}`))
        .when(!!q.dir, (el) => el.child(icon(`fq-pause-${q.repo}`, this.busy[q.repo] ? "…" : q.paused ? "Resume" : "Pause",
          (_e, cx) => this.queueAction(cx, q.repo, 'cd "$1" && agent-queue ' + (q.paused ? 'resume' : 'pause') + ' "$2"', [q.dir, q.repo]))))
        .when(q.pending > 0 && !!q.dir, (el) => el.child(div().id(`fq-run-${q.repo}`).px(8).h(20).flex().items_center().rounded(5)
          .bg(q.paused ? t.background : t.raised).text_color(q.paused ? t.dim : t.foreground)
          .when(!q.paused, (x) => x.cursor_pointer().hover((s) => s.bg(t.hover)).on_click(() => runQueue(q.dir, q.repo)))
          .child("Run"))))
      .children((q.pending_items ?? []).map((item) => pending(q, item)));
    const body = this.err
      ? div().p(10).text_size(11).text_color(t.blocked).child(this.err)
      : !data
        ? div().p(10).text_size(11).text_color(t.muted).child("Loading runs…")
        : runs.length === 0
          ? div().p(10).text_size(11).text_color(t.muted).child("No runs in the last 48 hours. Queue one: agent-queue add \"<task>\"")
          : v_flex().gap(1).children(GROUPS.flatMap(([g, label]) => {
            const rows = runs.filter((r) => group(r) === g);
            return rows.length ? [div().px(8).pt(8).pb(2).text_size(10).text_color(t.dim).child(`${label} · ${rows.length}`), ...rows.map((r) => this.row(r, t))] : [];
          }));
    return v_flex().size_full().bg(t.chrome).text_color(t.foreground)
      .child(h_flex().h(30).flex_none().px(8).items_center().justify_between().text_size(10).font_medium().text_color(t.dim)
        .child("Factory")
        .child(h_flex().gap(2)
          .child(icon("fb-refresh", this.loading ? "⋯" : "↻", (_e, cx) => this.refresh(cx)))
          .child(icon("fb-expand", "⤢", () => run("tab.new", { name: "Factory", mod: "factory" })))))
      .child(div().flex_1().min_h(0).overflow_y_scrollbar().child(v_flex().px(4)
        .when((data?.queues ?? []).length > 0, (el) => el.child(v_flex().pb(4).border_b(1).border_color(t.border).children(data.queues.map(queue))))
        .child(body)));
  }

  // Answer a blocked queue run: write the answer, queue it again with resume, run the queue in a tab.
  resume(cx) {
    const text = this.answer.value().trim();
    const r = this.r;
    if (!text) { this.err = "Write an answer first."; cx.notify(); return; }
    this.busy.answer = true;
    cx.notify();
    cx.spawn(async (cx) => {
      const a = await exec("zsh", ["-lc", 'cd "$1" && agent-queue answer "$2" "$3"', "_", r.queue.dir, r.queue.id, text], { timeout: 30000 });
      this.busy.answer = false;
      if (a.code !== 0) { this.err = a.stderr.trim().split("\n").pop() || `agent-queue exited ${a.code}`; cx.notify(); return; }
      runQueue(r.queue.dir, r.repo);
      closeOverlay(props().overlay);
    });
  }

  renderDialog(cx) {
    const t = theme();
    const r = this.r;
    const btn = (id, text, primary, action) => h_flex().id(id).h(34).px(16).items_center().rounded(9).border_1()
      .border_color(primary ? t.solid : t.input).bg(primary ? t.solid : t.raised)
      .text_color(primary ? t.solid_foreground : t.foreground).text_size(11).font_medium().cursor_pointer()
      .hover((s) => s.opacity(0.88)).on_click(action).child(text);
    const canAnswer = r.status === "blocked" && r.queue?.state === "blocked" && !!r.queue.dir && !r.budget_block;
    return v_flex().id("fb-dialog").track_focus(this.handle)
      .on_key_down((e, cx) => { if (e.key === "escape") { closeOverlay(props().overlay); cx.stop_propagation(); } })
      .w_full().p(24).gap(16).bg(t.popover).text_color(t.foreground)
      .child(h_flex().items_center().child(div().flex_1().text_size(15).font_semibold().child(`${r.workflow} run`))
        .child(div().text_size(9.5).text_color(t.dim).child("Esc")))
      .child(div().text_size(11.5).child(r.task))
      .child(div().text_size(10.5).text_color(color(r, t)).child(`${r.status} · ${facts(r)} · ${ago(r.touched)}`))
      .when(!!budgetFacts(r) || !!r.budget_block, (el) => el.child(v_flex().gap(2)
        .when(!!budgetFacts(r), (x) => x.child(div().text_size(10).text_color(t.dim).child(budgetFacts(r))))
        .when(!!r.budget_block, (x) => x.child(div().text_size(10).text_color(t.blocked).child(`Budget blocked: ${r.budget_block}`)))))
      .when(!!r.question, (el) => el.child(v_flex().gap(6)
        .child(div().text_size(10).text_color(t.dim).child("Question"))
        .child(div().p(10).rounded(9).bg(t.background).text_size(11).child(r.question))))
      .when(canAnswer, (el) => el.child(Textarea.new(this.answer).p(10).rounded(9).border_1().border_color(t.input).bg(t.background).text_size(11.3)))
      .when(r.status === "blocked" && !canAnswer && !r.budget_block, (el) => el.child(div().text_size(10).text_color(t.dim).child("Not a queue run: answer it in its agent tab.")))
      .when(!!this.err, (el) => el.child(div().text_size(10.5).text_color(t.blocked).child(this.err)))
      .child(h_flex().gap(8).justify_end()
        .when(!!r.panes, (el) => el.child(btn("fb-panes", `Panes (${r.panes?.panes})`, false, () => { run("tab.select", { id: r.panes.tab }); closeOverlay(props().overlay); })))
        .child(btn("fb-report", "Report", false, () => exec("open", ["-t", `${r.dir}/report.md`])))
        .when(!!r.pr, (el) => el.child(btn("fb-pr", "PR ↗", false, () => exec("open", [r.pr]))))
        .when(watching(r) && r.stop_requested, (el) => el.child(div().text_size(10).text_color(t.dim).child("Stopping at next poll")))
        .when(watching(r) && !!r.pr && !r.stop_requested, (el) => el.child(btn("fb-stop", this.busy.stop ? "Stopping…" : "Stop monitoring", false, (_e, cx) => this.queueAction(cx, "stop", 'pr-steward stop "$1" "$2" "$3"', [r.dir, r.pr, r.steward_rev ?? "0"]))))
        .when(canAnswer, (el) => el.child(btn("fb-answer", this.busy.answer ? "Resuming…" : "Answer and resume", true, (_e, cx) => !this.busy.answer && this.resume(cx)))));
  }

  render(cx) {
    return this.dialog ? this.renderDialog(cx) : this.renderPanel(cx);
  }
}
