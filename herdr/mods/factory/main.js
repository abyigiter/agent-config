// The board shows the last 48 hours plus active PR watchers. The CLI owns all mutations.

import { View, div, image } from "gpui-kit";
import { v_flex, h_flex, TextareaState, Textarea } from "gpui-base";
import { exec, run, theme, checking, window, props, openOverlay, closeOverlay, shared, setShared } from "herdr";

const EVERY = 15 * 1000;
const STORE = "factory.board";
const MONO = "Geist Mono";
const twoDigits = (n) => String(n).padStart(2, "0");
const tint = (ink) => ink.slice(0, 7) + "19";
const AMBER = "#ffbb46";
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const LABEL = { attention: "Attention", running: "Running", queue: "Queue", watch: "PR watch", finished: "Finished" };
const STATIONS = Object.keys(LABEL);

const ago = (ms) => {
  const m = Math.max(0, Math.round((Date.now() - ms) / 60000));
  return m < 60 ? `${m}m` : m < 48 * 60 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
};
function display(r) {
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

const stationColor = (key, t) => ({ attention: t.blocked, running: t.working, queue: t.muted, watch: t.accent, finished: "#60bd91" }[key]);
const color = (r, station, t) => station === "finished" && (r.status !== "done" || r.pr_outcome === "closed_unmerged")
  ? t.muted : stationColor(station, t);
const prNum = (r) => String(r.pr || "").match(/(?:^|\/)(\d+)\/?(?:[?#].*)?$/)?.[1];
const facts = (r) => [r.repo, r.step && `step ${r.step}`, r.tier && r.tier !== "1" && `tier ${r.tier}`,
  r.round && `round ${r.round}`, r.replan && r.replan !== "0" && "replanned",
  r.steward && !watching(r) && r.steward !== "blocked" && `steward ${r.steward}`].filter(Boolean).join(" · ");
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
// Pane jump, shared by run rows and bound pending rows; stops propagation so the row dialog does not also open.
const jump = (r, t) => div().id(`fb-go-${r.dir}`).flex_none().px(6).h(20).flex().items_center().rounded(4).text_size(10)
  .text_color(t.accent).hover((x) => x.bg(t.raised)).on_click((_e, cx) => { cx.stop_propagation(); run("tab.select", { id: r.panes.tab }); })
  .child(`${r.panes.panes} ▸`);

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
    this.filter = null;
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
          if (this.dialog && id === "stop") this.r = { ...this.r, stop_requested: true };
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
    const [station, word] = display(r);
    const ink = color(r, station, t);
    const pr = prNum(r);
    const needsAction = station === "attention";
    const why = needsAction && (r.budget_block || r.question || "").trim().split("\n")[0];
    const mark = needsAction ? "!" : station === "watch" ? "↗"
      : r.pr_outcome === "closed_unmerged" ? "×" : r.status === "done" ? "✓" : "–";
    const info = [r.repo, r.workflow, station === "running" && r.step ? `step ${r.step}` : word];
    return h_flex().id(`fb-${r.dir}`).gap(9).px(8).py(6).rounded(5).items_center().cursor_pointer()
      .when(needsAction, (el) => el.bg(tint(ink)).border_l(2).border_color(ink))
      .hover((x) => x.bg(t.hover))
      .on_click(() => openOverlay({ mod: "factory", kind: "dialog", width: 520, modal: true, props: { start: r } }))
      .child(div().size(19).flex_none().flex().items_center().justify_center().rounded(4)
        .bg(tint(ink)).text_color(ink).text_size(12).font_semibold()
        .when(station === "running", (el) => el.frames(SPIN, 90))
        .when(station !== "running", (el) => el.child(mark)))
      .child(v_flex().flex_1().min_w(0).gap(2)
        .child(div().truncate().text_size(11.5).font_medium().text_color(r.status === "abandoned" ? t.muted : t.foreground).child(r.task || "(no task)"))
        .child(div().truncate().text_size(10).text_color(t.muted).child(info.filter(Boolean).join("  ·  ")))
        .when(!!why, (el) => el.child(div().truncate().text_size(10.5).text_color(ink).child(why))))
      .when(!!r.panes, (el) => el.child(jump(r, t)))
      .child(v_flex().flex_none().items_end().gap(2).font_family(MONO).text_size(10)
        .when(!!r.pr, (el) => el.child(div().text_color(t.accent).child(pr ? `#${pr}` : "PR")))
        .child(div().text_color(t.muted).child(ago(r.touched))));
  }

  renderPanel() {
    const t = theme();
    const data = shared(STORE);
    const runs = data?.runs ?? [];
    const queues = data?.queues ?? [];
    const icon = (id, text, action) => div().id(id).px(7).h(23).flex_none().flex().items_center().justify_center()
      .text_size(11).rounded(4).cursor_pointer().bg(t.raised).text_color(t.foreground).hover((s) => s.bg(t.hover))
      .on_click(action).child(text);
    // A pending item owns the row of the run it bound: that run shows in Queue and never again in Running.
    const buckets = Object.fromEntries(STATIONS.map((key) => [key, []]));
    const bound = new Map();
    for (const r of runs) {
      const [station] = display(r);
      if (station === "queue") bound.set(`${r.repo}/${r.queue.id}`, r);
      else buckets[station].push(r);
    }
    const counts = Object.fromEntries(STATIONS.map((key) => [key, buckets[key].length]));
    counts.queue = queues.reduce((sum, q) => sum + (q.pending_items ?? []).length, 0);

    const filter = this.filter;
    const pending = (q, item) => {
      const key = `${q.repo}-${item.id}-${item.revision}`;
      const boundRun = bound.get(`${q.repo}/${item.id}`);
      const confirming = this.confirm === key;
      const ask = (value, cx) => { this.confirm = value; cx.notify(); };
      const remove = (_e, cx) => {
        if (!confirming) return ask(key, cx);
        this.confirm = null;
        this.queueAction(cx, key, 'cd "$1" && agent-queue drop-pending "$2" "$3" "$4" "$5"', [q.dir, item.id, q.repo, item.task, item.revision]);
      };
      const desc = v_flex().flex_1().min_w(0).gap(2)
        .child(div().when(!confirming, (el) => el.truncate()).child(item.task))
        .child(div().text_size(9.5).text_color(confirming ? t.blocked : t.dim)
          .child([confirming ? `Remove ${q.repo} / ${item.id}?` : item.reason || "Ready", budgetFacts(item)].filter(Boolean).join(" · ")));
      return h_flex().gap(6).px(4).py(3).items_center().text_size(10)
        .child(boundRun
          ? desc.id(`fb-${boundRun.dir}`).cursor_pointer().hover((x) => x.bg(t.hover))
            .on_click(() => openOverlay({ mod: "factory", kind: "dialog", width: 520, modal: true, props: { start: boundRun } }))
          : desc)
        .when(!!boundRun?.panes, (el) => el.child(jump(boundRun, t)))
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
    const sectionHead = (key, n) => h_flex().gap(8).items_center().px(6).pt(12).pb(5).font_family(MONO)
      .child(div().text_size(10).font_semibold().text_color(stationColor(key, t)).child(LABEL[key].toUpperCase()))
      .child(div().flex_1().h(1).bg(t.border))
      .child(div().text_size(10).text_color(t.muted).child(twoDigits(n)));
    const section = (key) => {
      if (key === "queue") {
        if (!queues.length && filter !== key) return [];
        return [sectionHead(key, counts.queue), ...(queues.length ? queues.map(queue) : [div().px(8).pb(4).text_size(10).text_color(t.dim).child("No queues.")])];
      }
      const rows = buckets[key];
      if (!rows.length && filter !== key) return [];
      return [sectionHead(key, rows.length), ...(rows.length ? rows.map((r) => this.row(r, t)) : [div().px(8).pb(4).text_size(10).text_color(t.dim).child("Nothing in this station.")])];
    };
    const body = !data
      ? div().p(10).text_size(11).text_color(t.muted).child("Loading runs…")
      : runs.length === 0 && queues.length === 0
        ? div().p(10).text_size(11).text_color(t.muted).child("No runs in the last 48 hours. Queue one: agent-queue add \"<task>\"")
        : v_flex().gap(1).children((filter ? [filter] : STATIONS).flatMap(section));
    const last = data?.at ? new Date(data.at) : null;
    const clock = last ? [last.getHours(), last.getMinutes()].map(twoDigits).join(":") : "";
    return v_flex().size_full().bg(t.chrome).text_color(t.foreground)
      .child(h_flex().flex_none().gap(6).px(12).h(94).bg("#171f27").items_center()
        .child(v_flex().flex_none().gap(4)
          .child(h_flex().items_center().gap(6).font_family(MONO).text_color(AMBER)
            .child(div().text_size(11).font_bold().child("///"))
            .child(div().text_size(10).font_medium().child("48H + ACTIVE PRs")))
          .child(div().text_size(18).font_semibold().text_color("#f4f5f6").child("Factory floor"))
          .child(filter
            ? div().id("fb-clear").text_size(10.5).text_color(AMBER).cursor_pointer()
              .on_click((_e, cx) => { this.filter = null; cx.notify(); }).child("×  Show all stations")
            : div().text_size(10).text_color("#a8b5c1").child(clock ? `Updated at ${clock}` : "Waiting for data")))
        .child(h_flex().flex_1().min_w(0).justify_end().overflow_hidden()
          .child(image("mods/factory/line.svg").w(232).max_w_full().h(80)))
        .child(v_flex().gap(5).flex_none()
          .child(icon("fb-refresh", this.loading ? "⋯" : "↻", (_e, cx) => this.refresh(cx)))
          .child(icon("fb-expand", "⤢", () => run("tab.new", { name: "Factory", mod: "factory" })))))
      .child(h_flex().flex_none().flex_wrap().bg(t.background).border_b(1).border_color(t.border)
        .children(STATIONS.map((key) => {
          const sel = filter === key;
          const ink = stationColor(key, t);
          return v_flex().id(`fb-st-${key}`).flex_1().min_w(62).gap(1).px(6).py(6).items_center().cursor_pointer()
            .border_t(2).border_color(sel || counts[key] ? ink : t.border)
            .when(sel, (x) => x.bg(tint(ink))).hover((x) => x.bg(t.hover))
            .on_click((_e, cx) => { this.filter = sel ? null : key; cx.notify(); })
            .child(div().font_family(MONO).text_size(17).font_semibold().text_color(sel || counts[key] ? ink : t.dim).child(twoDigits(counts[key])))
            .child(div().text_size(10).font_medium().text_color(sel ? ink : t.muted).child(LABEL[key]));
        })))
      .when(!!this.err, (el) => el.child(div().flex_none().px(12).py(6).bg(tint(t.blocked)).text_size(10.5).text_color(t.blocked).child(this.err)))
      .child(div().flex_1().min_h(0).overflow_y_scrollbar().child(v_flex().px(6).pb(8).child(body)));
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
    const [station, word] = display(r);
    const ink = color(r, station, t);
    const canAnswer = r.status === "blocked" && r.queue?.state === "blocked" && !!r.queue.dir && !r.budget_block;
    const canCheck = ["missing", "unknown"].includes(r.watcher_health);
    return v_flex().id("fb-dialog").track_focus(this.handle)
      .on_key_down((e, cx) => { if (e.key === "escape") { closeOverlay(props().overlay); cx.stop_propagation(); } })
      .w_full().p(20).gap(14).bg(t.popover).text_color(t.foreground).border_t(3).border_color(ink)
      .child(h_flex().items_center().gap(8)
        .child(div().font_family(MONO).text_size(10).font_semibold().text_color(ink).child(word.toUpperCase()))
        .child(div().flex_1().truncate().text_size(11).text_color(t.muted).child(`${r.workflow} · ${ago(r.touched)} ago`))
        .child(div().text_size(10).text_color(t.muted).child("Esc")))
      .child(v_flex().gap(6)
        .child(div().text_size(15).font_semibold().child(r.task || "(no task)"))
        .child(div().text_size(10.5).text_color(t.muted).child(`${facts(r)} · run ${r.status}`)))
      .when(!!budgetFacts(r) || !!r.budget_block, (el) => el.child(v_flex().gap(2)
        .when(!!budgetFacts(r), (x) => x.child(div().text_size(10).text_color(t.dim).child(budgetFacts(r))))
        .when(!!r.budget_block, (x) => x.child(div().text_size(10).text_color(t.blocked).child(`Budget blocked: ${r.budget_block}`)))))
      .when(!!r.question, (el) => el.child(v_flex().gap(6)
        .child(div().text_size(10).text_color(t.dim).child(canAnswer ? "Question" : "Blocker"))
        .child(div().p(10).rounded(9).bg(t.background).text_size(11).child(r.question))))
      .when(canAnswer, (el) => el.child(Textarea.new(this.answer).p(10).rounded(9).border_1().border_color(t.input).bg(t.background).text_size(11.3)))
      .when(r.status === "blocked" && !canAnswer && !r.budget_block, (el) => el.child(div().text_size(10).text_color(t.dim).child("Not a queue run: answer it in its agent tab.")))
      .when(canCheck, (el) => el.child(div().text_size(11).text_color(t.muted).child("Check GitHub for a merge or closure. Checking leaves open PRs unchanged.")))
      .when(r.watcher_health === "overdue", (el) => el.child(div().text_size(11).text_color(t.muted).child("The watcher is running but has missed several GitHub checks. See steward/log in the run folder.")))
      .when(!!this.err, (el) => el.child(div().text_size(10.5).text_color(t.blocked).child(this.err)))
      .child(h_flex().flex_wrap().gap(8).justify_end()
        .when(!!r.panes, (el) => el.child(btn("fb-panes", `Panes (${r.panes?.panes})`, false, () => { run("tab.select", { id: r.panes.tab }); closeOverlay(props().overlay); })))
        .child(btn("fb-report", "Report", false, () => exec("open", ["-t", `${r.dir}/report.md`])))
        .when(!!r.pr, (el) => el.child(btn("fb-pr", "PR ↗", false, () => exec("open", [r.pr]))))
        .when(canCheck, (el) => el.child(btn("fb-check", this.busy.check ? "Checking…" : "Check PR", true, (_e, cx) => this.queueAction(cx, "check", 'pr-steward reconcile "$1" "$2" "$3"', [r.dir, r.pr, r.steward_rev ?? "0"]))))
        .when(watching(r) && r.watcher_health !== "missing" && r.stop_requested, (el) => el.child(div().text_size(10).text_color(t.dim).child("Stopping at next poll")))
        .when(watching(r) && r.watcher_health !== "missing" && !!r.pr && !r.stop_requested, (el) => el.child(btn("fb-stop", this.busy.stop ? "Stopping…" : "Stop monitoring", false, (_e, cx) => this.queueAction(cx, "stop", 'pr-steward stop "$1" "$2" "$3"', [r.dir, r.pr, r.steward_rev ?? "0"]))))
        .when(canAnswer, (el) => el.child(btn("fb-answer", this.busy.answer ? "Resuming…" : "Answer and resume", true, (_e, cx) => !this.busy.answer && this.resume(cx)))));
  }

  render(cx) {
    return this.dialog ? this.renderDialog(cx) : this.renderPanel(cx);
  }
}
