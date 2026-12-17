// Old sessions from Claude Code, Codex, Grok and Antigravity in one list, newest first, with search and a
// harness filter. Click one to resume it in a new tab, in its folder. bin/sessions-index builds the list.
// Sessions started by a workflow (scout, worker, planner...) or a test are hidden until you turn on "Auto".
// Live lists the agents running in Herdr now, grouped by what they need from you; click one to jump to its tab.

import { View, div } from "gpui-kit";
import { v_flex, h_flex, InputState, Input } from "gpui-base";
import { exec, run, theme, checking, window, agents, home, shared, setShared } from "herdr";

const EVERY = 5 * 60 * 1000;
const STORE = "sessions.history";
const SHOWN = 120;
const HARNESS = {
  claude: { label: "Claude", color: "#d98f5b" },
  codex: { label: "Codex", color: "#5bb98b" },
  grok: { label: "Grok", color: "#c0c4cc" },
  agy: { label: "Agy", color: "#5b9fe8" },
};
const GREEN = "#7fd88f";
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const GROUPS = [["blocked", "Needs you"], ["working", "Working"], ["done", "Finished"], ["idle", "Idle"]];
const ORDER = ["claude", "codex", "grok", "agy"];

const ago = (ms) => {
  const m = Math.max(0, Math.round((Date.now() - ms) / 60000));
  return m < 60 ? `${m}m` : m < 48 * 60 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
};
const base = (p) => (p ? p.split("/").filter(Boolean).pop() ?? "/" : "~");

export default class Sessions extends View {
  init(_p, cx) {
    this.tab = localStorage.getItem("sessions.tab") ?? "history";
    this.showAuto = localStorage.getItem("sessions.showAuto") === "1";
    this.filter = localStorage.getItem("sessions.filter") ?? "all";
    this.loading = false;
    this.err = "";
    this.search = InputState.new({ placeholder: "Search sessions" });
    this.search.on("change", (_e, cx) => cx.notify());
    if (checking()) return;
    cx.timer.every(EVERY, (cx) => window()?.visible !== false && this.refresh(cx));
    this.refresh(cx);
  }

  refresh(cx) {
    if (this.loading) return;
    this.loading = true;
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const r = await exec("sessions-index", ["--limit", "1500"], { timeout: 90000 });
        if (r.code !== 0) throw new Error(r.stderr.trim().split("\n").pop() || `sessions-index exited ${r.code}`);
        setShared(STORE, { items: JSON.parse(r.stdout), at: Date.now() });
        this.err = "";
      } catch (e) {
        this.err = String(e?.message ?? e);
      }
      this.loading = false;
      cx.notify();
    });
  }

  setTab(tab, cx) { this.tab = tab; localStorage.setItem("sessions.tab", tab); cx.notify(); }
  setFilter(f, cx) { this.filter = f; localStorage.setItem("sessions.filter", f); cx.notify(); }

  resume(it) {
    const folder = it.cwd && !it.gone ? it.cwd : home();
    run("tab.new", { name: it.title.slice(0, 40) || HARNESS[it.harness].label, folder, argv: it.argv });
  }

  history() {
    const all = shared(STORE)?.items ?? [];
    const q = this.search.value().trim().toLowerCase();
    return all.filter((s) => (this.showAuto || !s.auto) && (this.filter === "all" || s.harness === this.filter)
      && (!q || `${s.title} ${s.cwd}`.toLowerCase().includes(q)));
  }

  historyRow(s, t) {
    const h = HARNESS[s.harness];
    const dead = s.gone;
    return h_flex().id(`ss-${s.harness}-${s.id}`).gap(8).px(8).py(6).rounded(8).items_center().when(!dead, (el) => el.cursor_pointer().hover((x) => x.bg(t.hover)))
      .on_click(() => !dead && this.resume(s))
      .child(div().w(52).h(20).flex().flex_none().items_center().justify_center().rounded(5).text_size(10).text_color(h.color).bg(t.surface).child(h.label))
      .child(v_flex().flex_1().min_w(0).gap(1)
        .child(div().truncate().text_size(11).text_color(dead ? t.muted : t.foreground).child(s.title || "(no title)"))
        .child(div().truncate().text_size(9.5).text_color(t.dim).child(`${s.cwd ? base(s.cwd) : "any folder"}${dead ? " (folder gone)" : ""} · ${ago(s.updated)}`)));
  }

  liveRow(a, t) {
    const color = a.status === "blocked" ? t.blocked : a.status === "working" ? t.working : a.status === "done" ? GREEN : t.idle;
    return h_flex().id(`lv-${a.address}`).gap(8).px(8).py(5).rounded(8).items_center().cursor_pointer().hover((x) => x.bg(t.hover))
      .on_click(() => run("tab.select", { id: a.tab }))
      .child(div().w(12).flex_none().text_size(10).text_color(color).when(a.status === "working", (el) => el.frames(SPIN, 90)).when(a.status !== "working", (el) => el.child("●")))
      .child(v_flex().flex_1().min_w(0).gap(1)
        .child(div().truncate().text_size(11).child(a.tab_name || a.title || a.address))
        .child(div().truncate().text_size(9.5).text_color(t.dim).child(`${a.program.name} · ${a.space_name}${a.since ? ` · ${ago(a.since)}` : ""}`)));
  }

  render(cx) {
    const t = theme();
    const data = shared(STORE);
    const list = this.tab === "history" ? this.history() : [];
    const live = agents();
    const chip = (key, label, color) => div().id(`ss-f-${key}`).px(7).h(22).flex().items_center().rounded(11).cursor_pointer().text_size(9.5)
      .bg(this.filter === key ? t.raised : t.surface).text_color(this.filter === key ? (color ?? t.foreground) : t.dim)
      .hover((s) => s.bg(t.hover)).on_click((_e, cx) => this.setFilter(key, cx)).child(label);
    const icon = (id, text, action, on = false) => div().id(id).px(6).h(22).rounded(5).cursor_pointer()
      .text_color(on ? t.accent : t.dim).hover((s) => s.bg(t.hover).text_color(t.foreground)).on_click(action).child(text);

    const tabBtn = (key, label, n) => h_flex().id(`ss-tab-${key}`).gap(5).px(9).h(24).items_center().rounded(6).cursor_pointer().text_size(11)
      .bg(this.tab === key ? t.raised : t.surface).text_color(this.tab === key ? t.foreground : t.muted)
      .hover((x) => x.bg(t.hover)).on_click((_e, cx) => this.setTab(key, cx))
      .child(label).child(div().text_color(t.dim).child(String(n)));
    const liveBody = live.length === 0
      ? div().p(10).text_size(11).text_color(t.muted).child("No agents running.")
      : v_flex().gap(1).children(GROUPS.flatMap(([status, label]) => {
        const rows = live.filter((a) => a.status === status);
        return rows.length ? [div().px(8).pt(8).pb(2).text_size(10).text_color(t.dim).child(`${label} · ${rows.length}`), ...rows.map((a) => this.liveRow(a, t))] : [];
      }));
    const body = this.tab === "live" ? liveBody : this.err
      ? div().p(10).text_size(11).text_color(t.blocked).child(this.err)
      : !data
        ? div().p(10).text_size(11).text_color(t.muted).child("Loading sessions…")
        : list.length === 0
          ? div().p(10).text_size(11).text_color(t.muted).child("No sessions match.")
          : v_flex().gap(1).children(list.slice(0, SHOWN).map((s) => this.historyRow(s, t)))
            .when(list.length > SHOWN, (el) => el.child(div().p(8).text_size(10).text_color(t.dim).child(`${list.length - SHOWN} more: search to narrow`)));

    return v_flex().size_full().bg(t.chrome).text_color(t.foreground)
      .child(h_flex().h(30).flex_none().px(8).items_center().justify_between().text_size(10).font_medium().text_color(t.dim)
        .child("Sessions")
        .child(h_flex().gap(2)
          .child(icon("ss-auto", "Auto", (_e, cx) => { this.showAuto = !this.showAuto; localStorage.setItem("sessions.showAuto", this.showAuto ? "1" : "0"); cx.notify(); }, this.showAuto))
          .child(icon("ss-refresh", this.loading ? "⋯" : "↻", (_e, cx) => this.refresh(cx)))
          .child(icon("ss-expand", "⤢", () => run("tab.new", { name: "Sessions", mod: "sessions" })))))
      .child(h_flex().px(8).pb(6).gap(4).items_center()
        .child(tabBtn("history", "History", (data?.items ?? []).filter((x) => this.showAuto || !x.auto).length)).child(tabBtn("live", "Live", live.length)))
      .when(this.tab === "history", (el) => el
        .child(div().px(8).pb(6).child(div().h(26).px(8).flex().items_center().rounded(6).bg(t.surface).text_xs().child(Input.new(this.search).text_xs())))
        .child(h_flex().px(8).pb(6).gap(4).flex_wrap()
          .child(chip("all", "All")).children(ORDER.map((k) => chip(k, HARNESS[k].label, HARNESS[k].color)))))
      .child(div().flex_1().min_h(0).overflow_y_scrollbar().px(4).child(body));
  }
}
