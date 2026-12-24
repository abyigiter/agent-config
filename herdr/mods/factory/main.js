// The board shows the last 48 hours plus active PR watchers. The CLI owns all mutations.

import { View, div, image } from "gpui-kit";
import { v_flex, h_flex, InputState, Input, Popover, TextareaState, Textarea, TextView } from "gpui-base";
import { exec, run, theme, checking, window, panes, terminals, props, openOverlay, closeOverlay, shared, setShared } from "herdr";
import { LABEL, STATIONS, board, canOpenPR, canResume, display, prNum, queueParent, reason, waiting, watching, withHelper } from "./board.js";

/** @import { FeatureGroup, Run, Snapshot, Totals } from "./board.js" */
/** @import { ClickEvent, Context } from "gpui-kit" */
/** @typedef {Record<string, import("gpui-kit").Color>} Theme */
/** @typedef {(e: ClickEvent, cx: Context) => void} Click */
const palette = () => /** @type {Theme} */ (theme());
const EVERY = 15 * 1000;
const STORE = "factory.board";
const liveHelpers = () => new Map(terminals().filter((term) => term.parent && term.state === "live")
  .map((term) => [term.address, term.parent]));
const MONO = "Geist Mono";
const twoDigits = (n) => String(n).padStart(2, "0");
const duration = (seconds) => seconds == null ? "—" : seconds < 60 ? Math.round(seconds) + "s" : Math.round(seconds / 60) + "m";
const usd = (value) => value == null ? "—" : "$" + value.toFixed(2);
/** @returns {import("gpui-kit").Color} */
const tint = (ink) => `#${ink.slice(1, 7)}19`;
const AMBER = "#ffbb46";
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const ago = (ms) => {
  const m = Math.max(0, Math.round((Date.now() - ms) / 60000));
  return m < 60 ? `${m}m` : m < 48 * 60 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
};
const stationColor = (key, t) => ({ attention: t.blocked, running: t.working, queue: t.muted, watch: t.accent, finished: "#60bd91" }[key]);
const color = (r, station, t) => station === "finished" && (r.status !== "done" || r.pr_outcome === "closed_unmerged")
  ? t.muted : stationColor(station, t);
const facts = (r) => [r.step && `Step ${r.step}`, r.tier && r.tier !== "1" && `tier ${r.tier}`,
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
const drain = 'HC_AGENT_MAIN="$3" agent-queue dispatch drain --repo "$2"';
/** @param {Run} r */
const openRun = (r) => openOverlay({ mod: "factory", kind: "dialog", width: 744, height: 0.81, modal: true, props: { start: r } });
/** @param {string} mod @param {string} name */
const openView = (mod, name) => {
  const existing = panes().find((p) => p.mod === mod);
  if (existing) return run("pane.focus", { pane: existing.pane });
  run("tab.new", { name, mod, props: { expanded: true } });
};
/** @param {Run} r */
const focusRun = (r) => r.panes.terminal
  ? run(r.panes.helper ? "terminal.peek" : "pane.focus", { terminal: r.panes.terminal })
  : run("tab.select", { id: r.panes.tab });
/** @param {string} id @param {string} label @param {string} hint @param {Theme} t @param {(cx: Context) => void} action */
const link = (id, label, hint, t, action) => div().id(id).flex_none().px(4).h(20).flex().items_center().rounded(4).text_size(10)
  .cursor_pointer().tooltip(hint).text_color(t.accent).hover((x) => x.bg(t.raised))
  .on_click((_e, cx) => { cx.stop_propagation(); action(cx); }).child(label);
/** @param {Run} r @param {Theme} t */
const jump = (r, t) => link(`fb-go-${r.dir}`, r.panes.helper ? "Helper ▸" : `${r.panes.panes} ▸`, r.panes.terminal ? `Focus ${r.panes.terminal}` : "Open tab", t, () => focusRun(r));
/** @param {{pr?: string, dir?: string}} r @param {Theme} t */
const pull = (r, t) => {
  const number = prNum(r);
  const label = number ? `#${number}` : "PR";
  if (!canOpenPR(r.pr)) return div().text_color(t.muted).child(label);
  return link(`fb-pr-${r.dir}`, label, "Open pull request", t, () => exec("open", [r.pr]));
};

export default class Factory extends View {
  init(_p, cx) {
    const p = props() ?? {};
    this.analytics = !!p.analytics;
    if (this.analytics) {
      this.handle = cx.focus_handle();
      if (!checking()) this.loadStats(cx);
      return;
    }
    this.dialog = !!p.start;
    this.busy = Object.create(null);
    if (this.dialog) {
      this.r = p.start;
      this.section = p.section ?? "Report";
      this.review = "";
      this.err = "";
      this.answer = TextareaState.new({ placeholder: "Your answer to the question", rows: 4 });
      this.handle = cx.focus_handle();
      if (!checking()) {
        this.refresh(cx);
        cx.timer.every(EVERY, (cx) => this.refresh(cx));
      }
      return;
    }
    this.loading = false;
    this.err = "";
    this.confirm = null;
    this.filter = null;
    this.repo = "";
    this.picking = false;
    this.openFeatures = new Set();
    this.historyOpen = false;
    this.setup = false;
    this.featureName = InputState.new({ placeholder: "Feature name" });
    this.featureName.on("change", (_e, cx) => { this.copied = ""; cx.notify(); });
    this.search = InputState.new({ placeholder: "Search features, PRs, runs…" });
    this.search.on("change", (_e, cx) => { this.confirm = null; cx.notify(); });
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
        const args = this.dialog ? ["--run", this.r.dir, this.review] : ["48"];
        const r = await exec("factory-board", args, { timeout: 30000 });
        if (r.code !== 0) throw new Error(r.stderr.trim().split("\n").pop() || `factory-board exited ${r.code}`);
        const data = JSON.parse(r.stdout);
        if (this.dialog) {
          const current = data.runs.find((row) => row.dir === this.r.dir);
          if (!current || (this.r.pr && current.pr !== this.r.pr)) throw new Error("Run changed. Reopen it from the board.");
          if (!this.r.detail && !current.detail?.report && current.detail?.reviews.length && this.section === "Report") this.section = "Reviews";
          this.r = current;
        } else setShared(STORE, { ...data, at: Date.now() });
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

  dispatchParent(cx, dir) {
    const parent = queueParent(dir, panes(), terminals());
    if (!parent) {
      this.err = `Open a Herdr terminal in ${dir} before running this queue.`;
      cx.notify();
    }
    return parent;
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

  /** @param {Run} r @param {Theme} t */
  row(r, t) {
    const [station, word] = display(r);
    const ink = color(r, station, t);
    const needsAction = station === "attention";
    const why = needsAction && reason(r);
    const mark = needsAction ? "!" : station === "watch" ? "↗"
      : r.pr_outcome === "closed_unmerged" ? "×" : r.status === "done" ? "✓" : "–";
    const info = [r.repo, r.workflow, station === "running" && r.step ? `step ${r.step}` : word];
    return h_flex().id(`fb-${r.dir}`).gap(9).px(8).py(6).rounded(5).items_center().cursor_pointer()
      .when(needsAction, (el) => el.bg(tint(ink)).border_l(2).border_color(ink))
      .hover((x) => x.bg(t.hover))
      .on_click(() => openRun(r))
      .child(div().size(19).flex_none().flex().items_center().justify_center().rounded(4)
        .bg(tint(ink)).text_color(ink).text_size(12).font_semibold()
        .when(station === "running", (el) => el.frames(SPIN, 90))
        .when(station !== "running", (el) => el.child(mark)))
      .child(v_flex().flex_1().min_w(0).gap(2)
        .child(div().truncate().text_size(11.5).font_medium().text_color(r.status === "abandoned" ? t.muted : t.foreground).child(r.task || "(no task)"))
        .child(div().truncate().text_size(10).text_color(t.muted).child(info.filter(Boolean).join("  ·  ")))
        .when(!!why, (el) => el.child(div().truncate().text_size(10.5).text_color(ink).tooltip(why).child(why))))
      .when(!!r.panes, (el) => el.child(jump(r, t)))
      .child(v_flex().flex_none().items_end().gap(2).font_family(MONO).text_size(10)
        .when(!!r.pr, (el) => el.child(pull(r, t)))
        .child(div().text_color(t.muted).child(ago(r.touched))));
  }

  /** @param {Map<string, Totals>} repos @param {Theme} t */
  repoPicker(repos, t) {
    /** @param {string} name @param {Record<string, number | string>} totals */
    const option = (name, totals) => h_flex().id("fb-repo-" + name).items_center().gap(6).h(26).px(6).rounded(4)
      .cursor_pointer().hover((x) => x.bg(t.hover)).when(this.repo === name, (x) => x.bg(t.raised))
      .on_click((_e, cx) => { this.repo = name; this.picking = false; this.confirm = null; cx.notify(); })
      .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(name || "All repos"))
      .children(["attention", "running", "queue"].map((key) =>
        div().w(32).text_right().font_family(MONO).text_color(stationColor(key, t)).child(String(totals[key]))));
    /** @param {boolean} open @param {Context} cx */
    const toggle = (open, cx) => { this.picking = open; cx.notify(); };
    return Popover.new("fb-repos").open(this.picking).anchor("top_right").on_open_change(toggle)
      .trigger(h_flex().w(108).px(7).h(26).gap(4).items_center().bg(t.raised).rounded(5).cursor_pointer()
        .text_size(11).text_color(this.repo ? t.accent : t.foreground)
        .child(div().truncate().flex_1().min_w(0).child(this.repo || `All repos (${repos.size})`)).child("▾"))
      .when(this.picking, (el) => el.content(v_flex().w(280).p(5).rounded(6).bg(t.popover).border_1().border_color(t.input)
        .text_size(11).child(option("", { attention: "Attn", running: "Run", queue: "Q" }))
        .child(v_flex().max_h(260).overflow_y_scrollbar().children([...repos.keys()].sort().map((name) => option(name, repos.get(name)))))));
  }

  /** @param {FeatureGroup} f @param {Theme} t @param {Set<string>} queued */
  feature(f, t, queued) {
    const runs = [...f.runs].sort((a, b) => b.touched - a.touched);
    const open = this.openFeatures.has(f.id);
    const live = f.owner === "live" && !!f.terminal;
    const done = runs.filter((r) => r.status === "done").length;
    const refs = f.refs ?? [];
    const epic = refs.find((ref) => ref.startsWith("epic "));
    const meta = [f.repo, epic, f.helperCount && `${f.helperCount} helper${f.helperCount === 1 ? "" : "s"}`]
      .filter(Boolean).join(" · ");
    const inbox = f.inbox ?? [];
    const active = runs.find((r) => display(r)[0] === "running");
    const lead = f.blocker || inbox[0] || (active && (active.task === f.name || active.task?.slice(0, 80) === f.name)
      ? [active.workflow, active.step && `step ${active.step}`].filter(Boolean).join(" · ") : active?.task);
    const prs = open ? f.prs : f.prs.slice(0, 3);
    const progress = !runs.length && f.historical.length && !f.pending ? "Earlier runs" : f.progress;
    return v_flex().id(`ff-${f.id}`).gap(6).px(10).py(9).rounded(8).bg(t.raised).border_1().border_color(t.border)
      .child(h_flex().gap(6).items_center()
        .child(h_flex().id("ff-toggle-" + f.id).flex_1().min_w(0).gap(6).items_center()
          .cursor_pointer().rounded(4).hover((x) => x.bg(t.hover)).tooltip(open ? "Hide feature details" : "Show feature details")
          .on_click((_e, cx) => {
            if (open) this.openFeatures.delete(f.id);
            else this.openFeatures.add(f.id);
            cx.notify();
          })
          .child(div().text_color(t.muted).text_size(12).child(open ? "▾" : "▸"))
          .child(v_flex().flex_1().min_w(0).gap(2)
            .child(div().truncate().tooltip(f.name).text_size(13).font_semibold().text_color(t.foreground).child(f.name))
            .child(div().truncate().tooltip(meta).text_size(10.5).text_color(t.muted).child(meta))))
        .child(live
          ? link("ff-owner-" + f.id, "Open chat ↗", "Open the verified feature session", t,
            () => run("pane.focus", { terminal: f.terminal })).bg(tint(t.accent)).px(7)
          : div().text_size(10).text_color(f.owner === "offline" ? t.muted : AMBER)
            .child(f.owner === "offline" ? "Offline" : "Unverified")))
      .when(!!lead && !open, (el) => el.child(div().truncate().tooltip(lead).text_size(11)
        .text_color(f.blocker ? t.blocked : inbox.length ? AMBER : t.foreground)
        .child((f.blocker ? "!  " : inbox.length ? "Next · " : "") + lead)))
      .when(runs.length, (el) => el.child(h_flex().h(4).rounded(2).overflow_hidden().bg(t.border)
        .when(done, (bar) => bar.child(div().h(4).flex_grow(done).bg("#60bd91")))
        .when(done < runs.length, (bar) => bar.child(div().h(4).flex_grow(runs.length - done)))))
      .child(h_flex().gap(6).items_center()
        .child(div().flex_1().min_w(0).truncate().text_size(10.5).tooltip(progress).text_color(t.muted).child(progress))
        .when(runs.length, (el) => el.child(div().font_family(MONO).text_size(10).text_color(t.foreground)
          .tooltip("Completed runs").child(`${done}/${runs.length}`))))
      .when(prs.length, (el) => el.child(h_flex().flex_wrap().gap(4).items_center()
        .children(prs.map((url, i) => pull({ pr: url, dir: `${f.id}-pr-${i}` }, t)))
        .when(prs.length < f.prs.length, (row) => row.child(link("ff-more-" + f.id, "+" + (f.prs.length - prs.length),
          "Show all pull requests", t, (cx) => { this.openFeatures.add(f.id); cx.notify(); })))))
      .when(open, (el) => el
        .when(refs.length, (x) => x.child(h_flex().flex_wrap().gap(4)
          .children(refs.map((ref) => div().max_w_full().truncate().tooltip(ref).px(6).py(2).rounded(4)
            .bg(t.background).text_size(10).text_color(t.muted).child(ref)))))
        .when(inbox.length, (x) => x.child(v_flex().gap(3)
          .child(div().text_size(10).font_family(MONO).text_color(AMBER).child("FOLLOW-UPS"))
          .children(inbox.map((item) => div().text_size(11).text_color(t.foreground).child(item)))))
        .children(runs.filter((r) => !queued.has(r.dir)).map((r) => this.row(r, t)))
        .children(f.historical.map((dir) => div().truncate().tooltip(dir).text_size(10).text_color(t.dim).child(dir))));
  }

  /** @param {Theme} t */
  featureSetup(t) {
    const name = this.featureName.value().trim();
    const copy = (prefix) => div().id("ff-copy-" + prefix).px(8).py(4).rounded(4).text_size(11)
      .bg(tint(t.accent)).text_color(name ? t.accent : t.muted)
      .when(!!name, (el) => el.cursor_pointer().hover((x) => x.bg(t.hover)).on_click((_e, cx) => {
        cx.write_to_clipboard(prefix + "factory bind " + JSON.stringify(name));
        this.copied = prefix;
        cx.notify();
      })).child(this.copied === prefix ? "Copied ✓" : "Copy " + prefix + "factory");
    return v_flex().p(10).gap(7).rounded(7).bg(t.raised)
      .child(div().text_size(11.5).child("Workflows register features automatically. To name one manually, send this prompt in its chat."))
      .child(h_flex().h(28).px(7).items_center().rounded(4).bg(t.background).border_1().border_color(t.input)
        .child(Input.new(this.featureName).text_size(12).text_color(t.foreground)))
      .child(h_flex().flex_wrap().gap(6).children([copy("$"), copy("/")]))
      .child(div().text_size(10.5).text_color(t.muted)
        .child("Use $factory in Codex or /factory in other chats. Include the epic or PR to link existing work."));
  }

  renderPanel() {
    const t = palette();
    const data = /** @type {Snapshot} */ (shared(STORE));
    const query = this.search.value();
    const { buckets, counts, queues, repos, features, grouped } = board(data, this.repo, query, liveHelpers());
    // The queue owns the interactive row for a pending run, including its remove controls.
    const queued = new Set(queues.flatMap((q) => q.pending_items.flatMap((item) => item.run ? [item.run.dir] : [])));
    /** @param {string} id @param {string} text @param {Click} action */
    const icon = (id, text, action) => div().id(id).px(7).h(23).flex_none().flex().items_center().justify_center()
      .text_size(11).rounded(4).cursor_pointer().bg(t.raised).text_color(t.foreground).hover((s) => s.bg(t.hover))
      .on_click(action).child(text);
    const filter = this.filter;
    const pending = (q, item) => {
      const key = `${q.repo}-${item.id}-${item.revision}`;
      const boundRun = item.run;
      const wait = waiting(q, item);
      const confirming = this.confirm === key;
      const ask = (value, cx) => { this.confirm = value; cx.notify(); };
      const remove = (_e, cx) => {
        if (!confirming) return ask(key, cx);
        this.confirm = null;
        this.queueAction(cx, key, 'cd "$1" && agent-queue drop-pending "$2" "$3" "$4" "$5"', [q.dir, item.id, q.repo, item.task, item.revision]);
      };
      const desc = v_flex().flex_1().min_w(0).gap(2)
        .child(div().when(!confirming, (el) => el.truncate()).child(item.task))
        .child(div().text_size(9.5).text_color(confirming ? t.blocked : wait ? AMBER : t.dim)
          .child([confirming ? `Remove ${q.repo} / ${item.id}?` : wait || "Ready", budgetFacts(item)].filter(Boolean).join(" · ")));
      return h_flex().gap(6).px(4).py(3).items_center().text_size(10)
        .child(boundRun
          ? desc.id(`fb-${boundRun.dir}`).cursor_pointer().hover((x) => x.bg(t.hover))
            .on_click(() => openRun(boundRun))
          : desc)
        .when(!confirming && !!(boundRun?.pr || boundRun?.panes), (el) => el.child(v_flex().flex_none().items_end()
          .when(!!boundRun.pr, (x) => x.child(pull(boundRun, t)))
          .when(!!boundRun.panes, (x) => x.child(jump(boundRun, t)))))
        .when(confirming, (el) => el.child(icon(`fq-cancel-${key}`, "Cancel", (_e, cx) => ask(null, cx))))
        .when(!!q.dir && !!item.revision, (el) => el.child(icon(`fq-drop-${key}`, this.busy[key] ? "…" : confirming ? "Confirm" : "Remove", remove)));
    };
    const queue = (q) => {
      const shown = q.pending_items.length;
      const summary = [`${shown < q.pending ? shown + "/" : ""}${q.pending} queued`, `${q.running} running`,
        q.blocked && `${q.blocked} blocked`, q.failed && `${q.failed} failed`, q.paused && "paused"].filter(Boolean).join(" · ");
      return v_flex().id(`fq-${q.repo}`).gap(2).px(8).py(4)
        .child(h_flex().gap(8).items_center().text_size(10)
          .child(v_flex().flex_1().min_w(0)
            .child(div().truncate().font_medium().child(q.repo))
            .child(div().text_color(t.muted).child(summary)))
          .when(!!q.dir, (el) => el.child(icon(`fq-pause-${q.repo}`, this.busy[q.repo] ? "…" : q.paused ? "Resume" : "Pause",
            (_e, cx) => this.queueAction(cx, q.repo, 'cd "$1" && agent-queue ' + (q.paused ? 'resume' : 'pause') + ' "$2"', [q.dir, q.repo]))))
          .when(q.pending > 0 && !!q.dir, (el) => el.child(div().id(`fq-run-${q.repo}`).px(8).h(20).flex().items_center().rounded(5)
            .bg(q.paused ? t.background : t.raised).text_color(q.paused ? t.dim : t.foreground)
            .when(!q.paused, (x) => x.cursor_pointer().hover((s) => s.bg(t.hover)).on_click((_e, cx) => {
              const parent = this.dispatchParent(cx, q.dir);
              if (parent) this.queueAction(cx, q.repo, 'cd "$1" && ' + drain, [q.dir, q.repo, parent]);
            }))
            .child(shown < q.pending ? "Run all" : "Run"))))
        .children(q.pending_items.map((item) => pending(q, item)));
    };
    const sectionHead = (label, n, ink) => h_flex().gap(8).items_center().px(4).pt(8).pb(3).font_family(MONO)
      .child(div().text_size(10.5).font_semibold().text_color(ink).child(label.toUpperCase()))
      .child(div().flex_1().h(1).bg(t.border))
      .child(div().text_size(10).text_color(t.muted).child(twoDigits(n)));
    const note = (text) => div().px(5).py(6).text_size(11).text_color(t.muted).child(text);
    const runSection = (key) => {
      if (key === "queue") {
        if (!queues.length && !filter) return [];
        return [sectionHead("Queue", counts.queue, t.muted), ...(queues.length ? queues.map(queue) : [note("No queues.")])];
      }
      const full = buckets[key];
      const rows = filter ? full : full.filter((r) => !grouped.has(r.dir));
      const slots = key === "running" ? Math.max(0, counts.running - full.length) : 0;
      if (!rows.length && !slots && !filter) return [];
      const label = !filter && features.length ? "Unlinked · " + LABEL[key] : LABEL[key];
      const compact = key === "attention" && !filter && !query.trim() && rows.length > 3;
      const content = (compact ? rows.slice(0, 2) : rows).map((r) => this.row(r, t));
      if (compact) content.push(link("ff-all-attention", `View all ${counts.attention} runs needing attention ›`,
        "Show every run needing attention", t, (cx) => { this.filter = "attention"; this.confirm = null; cx.notify(); }));
      if (slots) content.push(note(slots + " slots reserved by the scheduler"));
      return [sectionHead(label, rows.length + slots, stationColor(key, t)), ...(content.length ? content : [note("Nothing in this station.")])];
    };
    const history = features.filter((f) => f.section === "history");
    const finished = buckets.finished.filter((r) => !grouped.has(r.dir));
    const searching = !!query.trim();
    const historyOpen = this.historyOpen || searching;
    const noMatch = !features.length && !queues.length && !Object.values(counts).some(Boolean);
    const body = v_flex().gap(5);
    if (!data) body.child(note("Loading Factory…"));
    else if (filter) body.children(runSection(filter));
    else {
      body.child(h_flex().px(4).pt(6).gap(7).items_center()
        .child(div().text_size(14).font_semibold().child("Features"))
        .child(div().flex_1().text_size(11).font_family(MONO).text_color(t.muted).child(features.length ? String(features.length) : ""))
        .child(icon("ff-setup", this.setup ? "Close" : "+ Feature", (_e, cx) => {
          this.setup = !this.setup;
          this.copied = "";
          cx.notify();
        }).text_color(t.accent)));
      if (this.setup) body.child(this.featureSetup(t));
      else if (!features.length && !searching) body.child(note("Start a workflow in a feature chat to track it here automatically."));
      if (noMatch && (searching || this.repo)) body.child(note("No matching features, runs or queues."));
      for (const [section, label, ink] of [
        ["attention", "Needs you", t.blocked], ["active", "Active", t.working], ["watch", "Watching", t.accent],
      ]) {
        const cards = features.filter((f) => f.section === section);
        if (cards.length) body.child(sectionHead(label, cards.length, ink)).children(cards.map((f) => this.feature(f, t, queued)));
      }
      for (const key of ["running", "attention", "queue", "watch"]) body.children(runSection(key));
      if (history.length || finished.length) {
        const totals = [history.length && `${history.length} feature${history.length === 1 ? "" : "s"}`,
          finished.length && `${finished.length} run${finished.length === 1 ? "" : "s"}`].filter(Boolean).join(" · ");
        body.child(h_flex().id("ff-history").items_center().px(7).py(7).gap(6).rounded(6).bg(t.raised)
          .when(!searching, (el) => el.cursor_pointer().hover((x) => x.bg(t.hover)).on_click((_e, cx) => {
            this.historyOpen = !this.historyOpen;
            cx.notify();
          }))
          .child(div().text_size(12).font_medium().child(searching ? "History" : historyOpen ? "▾  History" : "▸  History"))
          .child(div().flex_1().min_w(0).text_right().truncate().text_size(11).text_color(t.muted).child(totals)));
        if (historyOpen) body.children(history.map((f) => this.feature(f, t, queued))).children(finished.map((r) => this.row(r, t)));
      }
    }
    const last = data?.at ? new Date(data.at) : null;
    const clock = last ? [last.getHours(), last.getMinutes()].map(twoDigits).join(":") : "";
    /** @type {Click} */
    const clear = (_e, cx) => {
      this.search.set_value("");
      this.repo = "";
      this.filter = null;
      this.confirm = null;
      cx.notify();
    };
    return v_flex().size_full().bg(t.chrome).text_color(t.foreground)
      .child(h_flex().flex_none().gap(4).px(8).h(72).bg("#171f27").items_center()
        .child(v_flex().min_w(0).gap(2)
          .child(div().truncate().font_family(MONO).text_color(AMBER).text_size(10).child("48H + ACTIVE PRs"))
          .child(div().truncate().text_size(16).font_semibold().text_color("#f4f5f6").child("Factory"))
          .child(div().truncate().text_size(10).text_color("#a8b5c1").child(clock ? `Updated at ${clock}` : "Waiting for data")))
        .child(h_flex().flex_1().min_w(0).justify_end().overflow_hidden()
          .child(image("mods/factory/line.svg").w(180).max_w_full().h(62)))
        .child(v_flex().gap(5).flex_none().items_end()
          .child(h_flex().gap(4)
            .child(icon("fb-analytics", "Stats", () => openOverlay({ mod: "factory", kind: "dialog", width: 744, height: 0.81, modal: true, props: { analytics: true } })))
            .child(icon("fb-refresh", this.loading ? "⋯" : "↻", (_e, cx) => this.refresh(cx)))
            .child(icon("fb-expand", "⤢", () => run("tab.new", { name: "Factory", mod: "factory" }))))
          .child(h_flex().gap(4)
            .child(icon("fb-reviews", "Reviews", () => openView("review-queue", "Reviews")))
            .child(icon("fb-sessions", "Sessions", () => openView("sessions", "Sessions"))))))
      .child(h_flex().flex_none().gap(5).px(8).py(6).items_center()
        .child(h_flex().flex_1().min_w(0).h(26).px(7).items_center().rounded(5).bg(t.background).border_1().border_color(t.input)
          .child(Input.new(this.search).text_size(11).text_color(t.foreground)))
        .child(this.repoPicker(repos, t))
        .when(!!(filter || this.repo || query), (el) => el.child(icon("fb-clear", "×", clear).tooltip("Clear all filters"))))
      .child(h_flex().flex_none().flex_wrap().bg(t.background).border_b(1).border_color(t.border)
        .children(STATIONS.map((key) => {
          const sel = filter === key;
          const ink = stationColor(key, t);
          return v_flex().id(`fb-st-${key}`).flex_1().min_w(62).gap(1).px(6).py(6).items_center().cursor_pointer()
            .border_t(2).border_color(sel || counts[key] ? ink : t.border)
            .when(sel, (x) => x.bg(tint(ink))).hover((x) => x.bg(t.hover))
            .on_click((_e, cx) => { this.filter = sel ? null : key; this.confirm = null; cx.notify(); })
            .child(div().font_family(MONO).text_size(17).font_semibold().text_color(sel || counts[key] ? ink : t.dim).child(twoDigits(counts[key])))
            .child(div().text_size(10).font_medium().text_color(sel ? ink : t.muted).child(LABEL[key]));
        })))
      .when(!!this.err, (el) => el.child(div().flex_none().px(12).py(6).bg(tint(t.blocked)).text_size(10.5).text_color(t.blocked).child(this.err)))
      .child(div().flex_1().min_h(0).overflow_y_scrollbar().child(v_flex().px(6).pb(8).child(body)));
  }

  // Queue the answer and wake the same checkout's runner.
  resume(cx) {
    const text = this.answer.value().trim();
    const r = this.r;
    if (!text) { this.err = "Write an answer first."; cx.notify(); return; }
    const parent = this.dispatchParent(cx, r.queue.dir);
    if (!parent) return;
    this.busy.answer = true;
    cx.notify();
    cx.spawn(async (cx) => {
      const a = await exec("zsh", ["-lc", 'cd "$1" && [[ "$(agent-state key)" == "$2" ]] && agent-queue answer "$4" "$5" && ' + drain,
        "_", r.queue.dir, r.repo, parent, r.queue.id, text], { timeout: 30000 });
      this.busy.answer = false;
      if (a.code !== 0) { this.err = a.stderr.trim().split("\n").pop() || `agent-queue exited ${a.code}`; cx.notify(); return; }
      closeOverlay(props().overlay);
    });
  }

  loadStats(cx, spend = false) {
    if (this.statsBusy) return;
    this.statsBusy = true;
    this.statsError = "";
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const args = this.analytics ? ["7"] : ["--run", this.r.dir];
        const result = await exec("agent-stats", [...args, "--json", ...(spend ? ["--spend"] : [])], { timeout: 45000 });
        if (result.code) throw new Error(result.stderr.trim().split("\n").pop() || "Cannot load metrics");
        this.stats = JSON.parse(result.stdout);
      } catch (e) {
        this.statsError = String(e?.message ?? e);
      } finally {
        this.statsBusy = false;
        cx.notify();
      }
    });
  }

  metrics(t) {
    const data = this.stats;
    const section = (title) => div().pt(5).text_size(10).font_family(MONO).text_color(t.muted).child(title);
    const note = (text) => div().text_size(11).text_color(t.muted).child(text);
    const action = (id, text, spend) => div().id(id).rounded(6).px(10).py(6).bg(t.raised).cursor_pointer()
      .text_size(11).text_color(t.foreground).hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => this.loadStats(cx, spend)).child(this.statsBusy ? "Loading…" : text);
    const body = v_flex().w_full().gap(12);
    if (this.statsError) body.child(note(this.statsError));
    if (!data) return body.child(action("fb-retry-stats", "Retry", false));
    const s = data.summary;
    if (!s.runs) return body.child(note("No runs started in this period."));
    const times = this.analytics ? s : data.run.time;
    const metric = (name, value) => v_flex().flex_1().min_w(0).p(11).gap(5).rounded(7).bg(t.raised)
      .child(note(name)).child(div().font_family(MONO).text_size(17).font_semibold().child(String(value)));
    body.child(section(this.analytics ? "COMPLETED RUNS  /  MEDIAN TIME" : "RUN TIME"))
      .child(h_flex().gap(8)
        .child(metric("Execution", duration(times?.active)))
        .child(metric("Blocked / retry", duration(times?.waiting)))
        .child(metric("Before launch", duration(times?.queue)))
        .child(metric(this.analytics ? "Timed / done" : "Review reports", this.analytics ? s.timed + " / " + (s.status.done || 0) : this.r.detail?.reviews.length ?? "—")))
      .child(note("Execution counts time in running state. PR monitoring is excluded. Dashes indicate missing history."));
    const cost = data.spend;
    body.child(h_flex().items_center().justify_between().child(section("MATCHED HELPER SPEND  /  PARTIAL"))
      .child(action("fb-spend", cost ? "Refresh spend" : "Load spend", true)))
      .child(note("Matches local Claude and Pi helper sessions with CodeBurn. Main sessions, ambiguous matches and other providers are excluded."));
    if (cost) body.child(note(cost.usd == null ? cost.error || "No matching helper sessions found." :
      usd(cost.usd) + " across " + cost.sessions + (cost.sessions === 1 ? " session" : " sessions") +
        (this.analytics ? " · " + cost.matched + " of " + s.runs + " runs covered" : "")));
    if (this.analytics) {
      const cell = (value, width) => div().w(width).text_size(11).font_family(MONO).child(String(value));
      const row = (name, total, done, blocks, replans, active) => h_flex().gap(6).items_center().py(7).border_b(1).border_color(t.border)
        .child(div().flex_1().truncate().text_size(11.5).child(name))
        .child(cell(total, 48)).child(cell(done, 48)).child(cell(blocks, 64)).child(cell(replans, 72)).child(cell(active, 64));
      body.child(v_flex().child(row("Workflow", "Runs", "Done", "BLOCKs", "Replans", "Active"))
        .children(Object.entries(data.workflows).map(([name, w]) =>
          row(name, w.runs, w.status.done || 0, w.blocks, w.replanned, duration(w.active)))));
    }
    body.child(section("REVIEW QUALITY"))
      .child(note(s.reviewed ? s.accepted + " of " + s.reviewed + " passed on the first recorded review · " +
        s.ac_failed + " missed criteria · " + s.review_blocks + " other blocks" : "No first-review decisions recorded. Older reports do not establish review order."))
      .child(note(s.blocks + " saved BLOCK reports · " + s.replanned + " replanned · " + (s.outcomes.merged || 0) + " merged"));
    if (cost?.usd == null) return body;
    body.child(section("SPEND BREAKDOWN"));
    if (this.analytics && cost.merged) body.child(note(usd(cost.per_merged) + " per merged PR · " + cost.merged + " matched"));
    for (const key of this.analytics ? ["roles", "models", "workflows", "repos"] : ["roles", "models"]) {
      body.child(section(key.toUpperCase()));
      body.child(v_flex().gap(7).children(Object.entries(cost[key]).map(([name, value]) =>
        h_flex().gap(10).items_center()
          .child(div().flex_1().truncate().text_size(11.5).child(name))
          .child(div().w(180).h(5).rounded(3).bg(t.raised)
            .child(div().w(180 * value / (cost.usd || 1)).h(5).rounded(3).bg(t.accent)))
          .child(div().w(72).font_family(MONO).text_size(11).child(usd(value))))));
    }
    return body;
  }

  renderStats() {
    const t = palette();
    return v_flex().id("fb-stats").track_focus(this.handle).size_full().bg(t.popover).text_color(t.foreground)
      .on_key_down((e, cx) => { if (e.key === "escape") { closeOverlay(props().overlay); cx.stop_propagation(); } })
      .child(h_flex().flex_none().items_center().px(22).py(16).gap(12)
        .child(div().text_size(17).font_semibold().child("Factory stats"))
        .child(div().flex_1().text_size(11).text_color(t.muted).child("Last 7 days · All repositories"))
        .child(div().id("fb-stats-close").cursor_pointer().text_size(11).px(10).py(6).rounded(6).bg(t.raised)
          .on_click(() => closeOverlay(props().overlay)).child("Close")))
      .child(div().flex_1().min_h(0).bg(t.background).overflow_y_scrollbar().child(v_flex().px(22).py(16).child(this.metrics(t))));
  }

  renderDialog(cx) {
    const t = palette();
    const r = { ...this.r, panes: withHelper(this.r, liveHelpers()).panes };
    const btn = (id, text, primary, action) => h_flex().id(id).h(34).px(16).items_center().rounded(9).border_1()
      .border_color(primary ? t.solid : t.input).bg(primary ? t.solid : t.raised)
      .text_color(primary ? t.solid_foreground : t.foreground).text_size(11).font_medium().cursor_pointer()
      .hover((s) => s.opacity(0.88)).on_click(action).child(text);
    const [station, word] = display(r);
    const ink = color(r, station, t);
    const canAnswer = canResume(r);
    const canCheck = ["missing", "unknown"].includes(r.watcher_health);
    const d = r.detail;
    const reviews = d?.reviews ?? [];
    const checks = d?.checks ?? [];
    const passed = checks.filter((item) => !item.exit).length;
    const tab = (key, count) => h_flex().id("fb-tab-" + key).items_center().gap(6).h(36).px(10)
      .cursor_pointer().text_size(11.5).font_medium().text_color(this.section === key ? t.foreground : t.muted)
      .border_b(2).border_color(this.section === key ? ink : t.popover).hover((s) => s.text_color(t.foreground))
      .on_click((_e, cx) => {
        this.section = key;
        if (key === "Metrics" && !this.stats?.spend) this.loadStats(cx);
        cx.notify();
      }).child(key)
      .when(count != null, (el) => el.child(div().font_family(MONO).text_size(10).text_color(t.dim).child(String(count))));
    const md = (id, text) => TextView.markdown(id, text).selectable().raw_html(false).scrollable(false)
      .on_link_click((url) => { if (/^https?:\/\//i.test(url)) exec("open", [url]); });
    const note = (text) => div().text_size(11.5).text_color(t.muted).child(text);
    const entry = (key, value) => h_flex().gap(12).py(6).border_b(1).border_color(t.border)
      .child(div().w(102).text_size(11).text_color(t.muted).child(key))
      .child(div().flex_1().min_w(0).text_size(11).font_family(MONO).child(String(value)));
    const body = v_flex().w_full().gap(12).px(22).py(16);
    if (!d) body.child(note(this.err ? "Run details unavailable." : "Loading run details…"));
    else if (this.section === "Metrics") body.child(this.metrics(t));
    else if (this.section === "Report") {
      if (d.report) body.child(md("fb-report", d.report));
      else body.child(note(r.status === "running" ? "Work in progress. The closing report will appear here." : "No closing report was saved."));
      if (reviews.length) body.child(btn("fb-findings", "Read reviewer findings →", false, (_e, cx) => { this.section = "Reviews"; cx.notify(); }));
    } else if (this.section === "Reviews") {
      const active = reviews.find((item) => item.name === this.review) ?? reviews[0];
      if (!active) body.child(note("No reviewer reports saved for this run."));
      else {
        body.child(h_flex().gap(5).flex_wrap().children(reviews.map((item) =>
          div().id("fb-review-" + item.name).px(9).py(5).rounded(6).cursor_pointer()
            .text_size(10.5).bg(active === item ? tint(ink) : t.raised).text_color(active === item ? ink : t.muted)
            .hover((s) => s.bg(t.hover)).on_click((_e, cx) => { this.review = item.name; this.refresh(cx); cx.notify(); })
            .child(item.name.replace(/-out\.md$/, "").replaceAll("-", " ")))));
        body.child(h_flex().items_center().gap(9)
          .when(!!active.verdict, (el) => el.child(div().text_size(11).font_semibold()
            .text_color(["BLOCK", "blocked", "error"].includes(active.verdict) ? t.blocked : ink).child(String(active.verdict))))
          .child(note("Saved " + ago(active.at) + " ago")));
        if (active.blocker) body.child(note(String(active.blocker)));
        if (active.body) body.child(md("fb-review-body-" + active.name, active.body));
        else body.child(note(active.body == null ? "Loading findings…" : "No written findings."));
      }
    } else if (this.section === "Checks") {
      if (d.partial_checks) body.child(note("Large log. Only the first 2 MB of recorded checks are shown."));
      body.child(note(checks.length ? passed + " passed · " + (checks.length - passed) + " failed across all attempts, newest first" : "No recorded check commands."));
      body.child(v_flex().children([...checks].reverse().map((check) =>
        h_flex().gap(10).py(7).border_b(1).border_color(t.border).font_family(MONO).text_size(10.5)
          .child(div().w(62).text_color(check.exit ? t.blocked : "#60bd91").child(check.exit ? "EXIT " + check.exit : "PASS"))
          .child(div().flex_1().min_w(0).child(check.command)))));
    } else {
      const fields = [["Started", d.created], ["Branch", d.branch], ["Worktree", r.worktree], ["Lane", d.lane],
        ["Review level", d.reviewer], ["Steward", d.steward || r.steward], ["Budget", budgetFacts(r)]];
      const pr = r.pr_status;
      if (pr?.state) {
        fields.push(["PR last seen", pr.state.replaceAll("_", " ")], ["PR head", pr.head?.slice(0, 12)]);
        if (pr.checks) fields.push(["PR checks", `${pr.checks} · ${pr.failed} failed · ${pr.pending} pending`],
          ["PR review", pr.review.toLowerCase().replaceAll("_", " ")], ["Open threads", String(pr.unresolved ?? "unknown")]);
      }
      body.child(v_flex().children(fields.filter(([, val]) => val).map(([key, val]) => entry(key, val))));
      const roles = Object.entries(d.timing);
      if (roles.length) {
        body.child(note("TIME BY ROLE"));
        body.child(v_flex().children(roles.map(([role, secs]) => entry(role.replaceAll("_", " "), Math.floor(secs / 60) + "m " + secs % 60 + "s"))));
      }
      if (d.decisions) body.child(note("DECISIONS")).child(md("fb-decisions", d.decisions));
    }
    const controls = v_flex().gap(8).max_h(180).overflow_y_scrollbar()
      .when(!!r.budget_block, (el) => el.child(v_flex().gap(2)
        .when(!!budgetFacts(r), (x) => x.child(div().text_size(10).text_color(t.dim).child(budgetFacts(r))))
        .when(!!r.budget_block, (x) => x.child(div().text_size(10).text_color(t.blocked).child(`Budget blocked: ${r.budget_block}`)))))
      .when(!!r.question && (!d?.report || r.steward === "blocked"), (el) => el.child(v_flex().gap(6)
        .child(div().text_size(10).text_color(t.dim).child(canAnswer ? "Question" : "Blocker"))
        .child(div().p(10).rounded(9).bg(t.background).text_size(11).child(r.question))))
      .when(canAnswer, (el) => el.child(Textarea.new(this.answer).p(10).rounded(9).border_1().border_color(t.input).bg(t.background).text_size(11.3)))
      .when(r.status === "blocked" && !canAnswer && !r.budget_block, (el) => el.child(note("Answer in the agent tab.")))
      .when(canCheck, (el) => el.child(div().text_size(11).text_color(t.muted).child("Check PR refreshes Run details from GitHub. It won’t restart the watcher or merge the PR.")))
      .when(r.watcher_health === "overdue", (el) => el.child(div().text_size(11).text_color(t.muted).child("The watcher is running but has missed several GitHub checks. See steward/log in the run folder.")))
      .when(!!this.err, (el) => el.child(div().text_size(10.5).text_color(t.blocked).child(this.err)));
    return v_flex().id("fb-dialog").track_focus(this.handle)
      .on_key_down((e, cx) => { if (e.key === "escape") { closeOverlay(props().overlay); cx.stop_propagation(); } })
      .size_full().bg(t.popover).text_color(t.foreground).border_t(3).border_color(ink)
      .child(v_flex().flex_none().px(22).pt(16).gap(8)
        .child(h_flex().items_center().gap(9)
          .child(div().px(7).py(3).rounded(5).bg(tint(ink)).font_family(MONO).text_size(10).font_semibold().text_color(ink).child(word.toUpperCase()))
          .child(div().flex_1().truncate().text_size(11).text_color(t.muted).child(r.workflow + "  /  " + r.repo))
          .child(note(ago(r.touched) + " ago"))
          .child(btn("fb-close", "Close", false, () => closeOverlay(props().overlay)).h(25).px(9)))
        .child(div().text_size(17).font_semibold().child(r.task || "(no task)"))
        .child(h_flex().gap(14).items_center().flex_wrap()
          .when(!!facts(r), (el) => el.child(note(facts(r))))
          .when(!!checks.length, (el) => el.child(div().text_size(11).text_color(passed === checks.length ? "#60bd91" : t.working)
            .child(passed + "/" + checks.length + (d?.partial_checks ? " shown checks passed" : " checks passed")))))
        .child(h_flex().gap(7).child(tab("Report")).child(tab("Reviews", reviews.length)).child(tab("Checks", checks.length)).child(tab("Metrics")).child(tab("Run details"))))
      .child(div().id("fb-scroll-" + this.section + this.review).flex_1().min_h(0).bg(t.background).overflow_y_scrollbar().child(body))
      .child(v_flex().flex_none().px(20).py(12).gap(6).child(controls)
      .child(h_flex().flex_wrap().gap(8).justify_end()
        .when(!!r.panes, (el) => el.child(btn("fb-panes", r.panes?.helper ? "Open helper" : `Panes (${r.panes?.panes})`, false, () => { closeOverlay(props().overlay); focusRun(r); })))
        .child(div().flex_1().min_w(0).truncate().font_family(MONO).text_size(10.5).text_color(t.muted).child(d?.branch || r.repo))
        .when(canOpenPR(r.pr), (el) => el.child(btn("fb-pr", (prNum(r) ? "PR #" + prNum(r) : "PR") + " ↗", true, () => exec("open", [r.pr]))))
        .when(canCheck, (el) => el.child(btn("fb-check", this.busy.check ? "Checking…" : "Check PR", true, (_e, cx) => this.queueAction(cx, "check", 'pr-steward reconcile "$1" "$2" "$3"', [r.dir, r.pr, r.steward_rev ?? "0"]))))
        .when(watching(r) && r.watcher_health !== "missing" && r.stop_requested, (el) => el.child(div().text_size(10).text_color(t.dim).child("Stopping at next poll")))
        .when(watching(r) && r.watcher_health !== "missing" && !!r.pr && !r.stop_requested, (el) => el.child(btn("fb-stop", this.busy.stop ? "Stopping…" : "Stop monitoring", false, (_e, cx) => this.queueAction(cx, "stop", 'pr-steward stop "$1" "$2" "$3"', [r.dir, r.pr, r.steward_rev ?? "0"]))))
        .when(canAnswer, (el) => el.child(btn("fb-answer", this.busy.answer ? "Resuming…" : "Answer and resume", true, (_e, cx) => !this.busy.answer && this.resume(cx))))));
  }

  render(cx) {
    if (this.analytics) return this.renderStats();
    return this.dialog ? this.renderDialog(cx) : this.renderPanel();
  }
}
