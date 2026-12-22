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
  r.round && `round ${r.round}`, r.replan && r.replan !== "0" && "replanned", r.steward && `steward ${r.steward}`].filter(Boolean).join(" · ");
// Runs the queue of a repo in a new tab, so its output stays visible.
const runQueue = (dir, repo) => run("tab.new", { name: `queue ${repo}`.slice(0, 40), folder: dir, argv: ["zsh", "-lc", "agent-queue run; exec zsh"] });

export default class Factory extends View {
  init(_p, cx) {
    const p = props() ?? {};
    this.dialog = !!p.start;
    if (this.dialog) {
      this.r = p.start;
      this.err = "";
      this.busy = false;
      this.answer = TextareaState.new({ placeholder: "Your answer to the question", rows: 4 });
      this.handle = cx.focus_handle();
      return;
    }
    this.loading = false;
    this.err = "";
    if (checking()) return;
    cx.timer.every(EVERY, (cx) => window()?.visible !== false && this.refresh(cx));
    this.refresh(cx);
  }

  refresh(cx) {
    if (this.loading) return;
    this.loading = true;
    cx.spawn(async (cx) => {
      try {
        const r = await exec("factory-board", ["48"], { timeout: 30000 });
        if (r.code !== 0) throw new Error(r.stderr.trim().split("\n").pop() || `factory-board exited ${r.code}`);
        setShared(STORE, { ...JSON.parse(r.stdout), at: Date.now() });
        this.err = "";
      } catch (e) {
        this.err = String(e?.message ?? e);
      }
      this.loading = false;
      cx.notify();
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
    const queue = (q) => h_flex().id(`fq-${q.repo}`).gap(8).px(8).py(4).items_center().text_size(10)
      .child(div().flex_1().truncate().text_color(t.muted).child(`${q.repo}: ${q.pending} queued · ${q.running} running${q.blocked ? ` · ${q.blocked} blocked` : ""}${q.failed ? ` · ${q.failed} failed` : ""}`))
      .when(q.pending > 0 && !!q.dir, (el) => el.child(div().id(`fq-run-${q.repo}`).px(8).h(20).flex().items_center().rounded(5).bg(t.raised)
        .cursor_pointer().hover((s) => s.bg(t.hover)).on_click(() => runQueue(q.dir, q.repo)).child("Run")));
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
      .when((data?.queues ?? []).length > 0, (el) => el.child(v_flex().pb(4).border_b(1).border_color(t.border).children(data.queues.map(queue))))
      .child(div().flex_1().min_h(0).overflow_y_scrollbar().px(4).child(body));
  }

  // Answer a blocked queue run: write the answer, queue it again with resume, run the queue in a tab.
  resume(cx) {
    const text = this.answer.value().trim();
    const r = this.r;
    if (!text) { this.err = "Write an answer first."; cx.notify(); return; }
    this.busy = true;
    cx.notify();
    cx.spawn(async (cx) => {
      const a = await exec("zsh", ["-lc", 'cd "$1" && agent-queue answer "$2" "$3"', "_", r.queue.dir, r.queue.id, text], { timeout: 30000 });
      this.busy = false;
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
    const canAnswer = r.status === "blocked" && !!r.queue?.dir;
    return v_flex().id("fb-dialog").track_focus(this.handle)
      .on_key_down((e, cx) => { if (e.key === "escape") { closeOverlay(props().overlay); cx.stop_propagation(); } })
      .w_full().p(24).gap(16).bg(t.popover).text_color(t.foreground)
      .child(h_flex().items_center().child(div().flex_1().text_size(15).font_semibold().child(`${r.workflow} run`))
        .child(div().text_size(9.5).text_color(t.dim).child("Esc")))
      .child(div().text_size(11.5).child(r.task))
      .child(div().text_size(10.5).text_color(color(r, t)).child(`${r.status} · ${facts(r)} · ${ago(r.touched)}`))
      .when(!!r.question, (el) => el.child(v_flex().gap(6)
        .child(div().text_size(10).text_color(t.dim).child("Question"))
        .child(div().p(10).rounded(9).bg(t.background).text_size(11).child(r.question))))
      .when(canAnswer, (el) => el.child(Textarea.new(this.answer).p(10).rounded(9).border_1().border_color(t.input).bg(t.background).text_size(11.3)))
      .when(r.status === "blocked" && !canAnswer, (el) => el.child(div().text_size(10).text_color(t.dim).child("Not a queue run: answer it in its agent tab.")))
      .when(!!this.err, (el) => el.child(div().text_size(10.5).text_color(t.blocked).child(this.err)))
      .child(h_flex().gap(8).justify_end()
        .when(!!r.panes, (el) => el.child(btn("fb-panes", `Panes (${r.panes?.panes})`, false, () => { run("tab.select", { id: r.panes.tab }); closeOverlay(props().overlay); })))
        .child(btn("fb-report", "Report", false, () => exec("open", ["-t", `${r.dir}/report.md`])))
        .when(!!r.pr, (el) => el.child(btn("fb-pr", "PR ↗", false, () => exec("open", [r.pr]))))
        .when(canAnswer, (el) => el.child(btn("fb-answer", this.busy ? "Resuming…" : "Answer and resume", true, (_e, cx) => !this.busy && this.resume(cx)))));
  }

  render(cx) {
    return this.dialog ? this.renderDialog(cx) : this.renderPanel(cx);
  }
}
