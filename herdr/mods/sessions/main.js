// Old sessions from Claude Code, Codex, Pi, Grok and Antigravity in one list, newest first, with search and a
// harness filter. Click one to resume it in a new tab, in its folder. bin/sessions-index builds the list.
// Sessions started by a workflow (scout, worker, planner...) or a test are hidden until you enable "Automated".
// Live lists the agents running in Herdr now, grouped by what they need from you; click one to jump to its tab.

import { View, div, svg, image } from "gpui-kit";
import { v_flex, h_flex, InputState, Input } from "gpui-base";
import { exec, run, theme, checking, window, agents, home, shared, setShared } from "herdr";

/** @import { Color, Context, AsyncContext } from "gpui-kit" */
/** @typedef {Record<string, Color>} Theme */

const EVERY = 5 * 60 * 1000;
const STORE = "sessions.history";
const SHOWN = 120;
const HARNESS = /** @type {const} */ ({
  claude: { label: "Claude", color: "#d98f5b" },
  codex: { label: "Codex", color: "#5bb98b" },
  pi: { label: "Pi", color: "#bba1fa" },
  grok: { label: "Grok", color: "#c0c4cc" },
  agy: { label: "Agy", color: "#5b9fe8" },
});
/** @type {Color} */
const GREEN = "#7fd88f";
/** @type {[import("herdr").Status, string][]} */
const GROUPS = [["blocked", "Needs you"], ["working", "Working"], ["done", "Finished"], ["idle", "Idle"]];
const MONO = "Geist Mono";
/** @param {string} name */
const glyph = (name, size = 14) => svg(`mods/workspace-chrome/${name}.svg`).size(size).flex_none();

/** @typedef {{id: string, harness: keyof typeof HARNESS, title: string, cwd: string, updated: number, argv: string[], auto?: boolean, gone?: boolean}} Session */
/** @param {number} ms */
const ago = (ms) => {
  const m = Math.max(0, Math.round((Date.now() - ms) / 60000));
  return !m ? "now" : m < 60 ? `${m}m` : m < 48 * 60 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
};
/** @param {string} p */
const base = (p) => (p ? p.split("/").filter(Boolean).pop() ?? "/" : "~");

export default class Sessions extends View {
  /** @param {unknown} _p @param {AsyncContext} cx */
  init(_p, cx) {
    this.tab = localStorage.getItem("sessions.tab") ?? "history";
    this.showAuto = localStorage.getItem("sessions.showAuto") === "1";
    this.filter = localStorage.getItem("sessions.filter") ?? "all";
    this.loading = false;
    this.err = "";
    this.search = InputState.new({ placeholder: "Search titles or folders" });
    this.search.on("change", (_e, cx) => cx.notify());
    if (checking()) return;
    cx.timer.every(EVERY, (cx) => window()?.visible !== false && this.refresh(cx));
    this.refresh(cx);
  }

  /** @param {Context} cx */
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
        this.err = e instanceof Error ? e.message : String(e);
      }
      this.loading = false;
      cx.notify();
    });
  }

  /** @param {string} tab @param {Context} cx */
  setTab(tab, cx) { this.tab = tab; localStorage.setItem("sessions.tab", tab); cx.notify(); }
  /** @param {string} f @param {Context} cx */
  setFilter(f, cx) { this.filter = f; localStorage.setItem("sessions.filter", f); cx.notify(); }

  /** @param {Session} it */
  resume(it) {
    const folder = it.cwd && !it.gone ? it.cwd : home();
    run("tab.new", { name: it.title.slice(0, 40) || HARNESS[it.harness].label, folder, argv: it.argv });
  }

  /** @param {Session[]} all */
  history(all) {
    const q = this.search.value().trim().toLowerCase();
    return all.filter((s) => (this.showAuto || !s.auto) && (this.filter === "all" || s.harness === this.filter)
      && (!q || `${s.title} ${s.cwd}`.toLowerCase().includes(q)));
  }

  /** @param {Session} s @param {Theme} t */
  historyRow(s, t) {
    const h = HARNESS[s.harness];
    return h_flex().id(`ss-${s.harness}-${s.id}`).gap(11).px(10).py(9).rounded(8).items_center()
      .tooltip([s.title, s.cwd].filter(Boolean).join("\n"))
      .when(!s.gone, el => el.cursor_pointer().hover(x => x.bg(t.hover)).on_click(() => this.resume(s)))
      .child(div().size(31).flex_none().flex().items_center().justify_center().rounded(8)
        .text_color(s.gone ? t.dim : h.color).bg(s.gone ? t.surface : `${h.color}18`)
        .child(s.harness === "codex" || s.harness === "agy"
          ? image(`icons/${s.harness === "agy" ? "antigravity" : "codex"}.svg`).w(18).h(18)
          : svg(`icons/${s.harness}.svg`).size(17)))
      .child(v_flex().flex_1().min_w(0).gap(3)
        .child(div().truncate().text_size(13).font_medium().text_color(s.gone ? t.muted : t.foreground).child(s.title || "(no title)"))
        .child(h_flex().items_center().gap(6).text_size(11).text_color(t.muted)
          .child(div().text_color(s.gone ? t.dim : h.color).child(h.label))
          .child("·").child(div().truncate().child(s.cwd ? base(s.cwd) : "Any folder"))
          .when(s.auto, el => el.child("· Auto"))
          .when(s.gone, el => el.child(div().flex_none().text_color(t.blocked).child("Folder gone")))))
      .child(div().flex_none().font_family(MONO).text_size(11).text_color(t.muted).child(ago(s.updated)))
      .child(div().text_color(t.dim).child(glyph(s.gone ? "minus" : "chevron-right", 12)));
  }

  /** @param {import("herdr").AgentInfo} a @param {Theme} t @param {Color} color */
  liveRow(a, t, color) {
    return h_flex().id(`lv-${a.address}`).gap(11).px(10).py(9).rounded(8).items_center().cursor_pointer()
      .hover(x => x.bg(t.hover)).on_click(() => run("tab.select", { id: a.tab }))
      .child(div().size(31).flex_none().flex().items_center().justify_center().rounded(8).bg(t.surface).text_color(color)
        .when(a.status === "working", el => el.child(glyph("spinner", 16).spin(900)))
        .when(a.status !== "working", el => el.child(glyph(a.status === "done" ? "circle-check" : a.status === "blocked" ? "terminal" : "clock", 16))))
      .child(v_flex().flex_1().min_w(0).gap(3)
        .child(div().truncate().text_size(13).font_medium().child(a.tab_name || a.title || a.address))
        .child(div().truncate().text_size(11).text_color(t.muted).child(`${a.program.name} · ${a.space_name}`)))
      .child(div().flex_none().font_family(MONO).text_size(11).text_color(t.muted).child(a.since ? ago(a.since) : ""))
      .child(div().text_color(t.dim).child(glyph("chevron-right", 12)));
  }

  render() {
    const t = /** @type {Theme} */ (theme());
    const data = /** @type {{items: Session[]}} */ (shared(STORE));
    const history = this.tab === "history";
    const list = this.history(data?.items ?? []);
    const live = agents();
    const colors = { blocked: t.blocked, working: t.working, done: GREEN, idle: t.muted };
    /** @param {string} key @param {string} label @param {Color} [color] */
    const chip = (key, label, color) => h_flex().id(`ss-f-${key}`).px(9).h(25).gap(5).items_center().rounded(6).cursor_pointer().text_size(11.5)
      .when(this.filter === key, el => el.bg(t.selected)).text_color(this.filter === key ? t.foreground : t.muted)
      .hover(s => s.bg(t.hover)).on_click((_e, cx) => this.setFilter(key, cx))
      .when(!!color, el => el.child(div().size(6).rounded(3).bg(color))).child(label);
    /** @param {string} id @param {string} name @param {string} label @param {(e: import("gpui-kit").ClickEvent, cx: Context) => void} action */
    const icon = (id, name, label, action) => h_flex().id(id).size(27).items_center().justify_center().rounded(6).cursor_pointer()
      .tooltip(label).accessibility_label(label).text_color(t.muted).hover(s => s.bg(t.hover).text_color(t.foreground))
      .on_click(action).child(name === "refresh" ? div().text_size(16).child("↻") : glyph(name).when(name === "spinner", el => el.spin(900)));
    /** @param {string} key @param {string} label @param {number} n */
    const tabBtn = (key, label, n) => h_flex().id(`ss-tab-${key}`).gap(7).px(10).h(33).items_center().cursor_pointer().text_size(12.5)
      .border_b(2).border_color(this.tab === key ? t.accent : t.chrome).text_color(this.tab === key ? t.foreground : t.muted)
      .hover(x => x.text_color(t.foreground)).on_click((_e, cx) => this.setTab(key, cx))
      .child(label).child(div().bg(t.raised).rounded(5).px(5).text_size(10.5).font_family(MONO).child(String(n)));
    /** @param {string} label */
    const section = (label, color = t.muted) => div().px(10).pt(13).pb(5).text_size(10.5).font_family(MONO)
      .font_medium().text_color(color).child(label.toUpperCase());
    /** @param {string} text */
    const notice = (text, color = t.muted) => div().p(16).text_size(12).text_color(color).child(text);
    const body = v_flex();
    if (!history) {
      if (!live.length) body.child(notice("No agents running."));
      for (const [status, label] of GROUPS) {
        const rows = live.filter(a => a.status === status);
        if (rows.length) body.child(section(`${label} · ${rows.length}`, colors[status])).children(rows.map(a => this.liveRow(a, t, colors[status])));
      }
    } else {
      if (this.err) body.child(notice(this.err, t.blocked));
      if (!this.err && !list.length) body.child(notice(data ? "No sessions match." : "Loading sessions…"));
      const today = new Date().setHours(0, 0, 0, 0);
      const yesterday = new Date(today);
      yesterday.setDate(yesterday.getDate() - 1);
      let previous;
      for (const s of list.slice(0, SHOWN)) {
        const day = s.updated >= today ? "Today" : s.updated >= yesterday.getTime() ? "Yesterday" : "Earlier";
        if (day !== previous) body.child(section(day));
        previous = day;
        body.child(this.historyRow(s, t));
      }
      if (list.length > SHOWN) body.child(notice(`${list.length - SHOWN} more. Search to narrow the list.`));
    }

    return v_flex().size_full().bg(t.background).text_color(t.foreground)
      .child(v_flex().flex_none().bg(t.chrome).pt(12).px(14).gap(8).border_b(1).border_color(t.input)
        .child(h_flex().items_center().gap(6)
          .child(div().flex_1().text_size(17).font_semibold().child("Sessions"))
          .when(history, el => el.child(icon("ss-refresh", this.loading ? "spinner" : "refresh", "Refresh history", (_e, cx) => this.refresh(cx))))
          .child(icon("ss-expand", "layers", "Open in new tab", () => run("tab.new", { name: "Sessions", mod: "sessions" }))))
        .child(h_flex().items_center().gap(6)
          .child(tabBtn("history", "History", list.length))
          .child(tabBtn("live", "Live", live.length))))
      .when(history, el => el.child(v_flex().flex_none().px(14).pt(12).pb(6).gap(8)
        .child(h_flex().h(33).gap(8).px(10).items_center().rounded(7).bg(t.chrome).border_1().border_color(t.input).text_color(t.muted)
          .child(glyph("search")).child(Input.new(this.search).text_sm().text_color(t.foreground)))
        .child(h_flex().gap(3).flex_wrap().items_center()
          .child(chip("all", "All")).children(Object.entries(HARNESS).map(([k, h]) => chip(k, h.label, h.color)))
          .child(div().flex_1())
          .child(h_flex().id("ss-auto").h(25).px(7).items_center().gap(6).rounded(6).cursor_pointer()
            .text_size(11.5).text_color(this.showAuto ? t.foreground : t.muted).tooltip("Include workflow and test sessions")
            .hover(s => s.bg(t.hover)).on_click((_e, cx) => {
              this.showAuto = !this.showAuto;
              localStorage.setItem("sessions.showAuto", this.showAuto ? "1" : "0");
              cx.notify();
            })
            .child(div().size(13).rounded(3).border_1().border_color(this.showAuto ? t.accent : t.dim)
              .when(this.showAuto, x => x.bg(t.accent).text_color(t.background).child(glyph("check", 11))))
            .child("Automated")))))
      .child(div().flex_1().min_h(0).overflow_y_scrollbar().px(6).pb(10).child(body));
  }
}
