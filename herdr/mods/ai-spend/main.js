// AI spend across every agent CodeBurn reads (Claude Code, Codex, Cursor, Pi, ...). The bar shows today's
// total; clicking it opens a popover with today's spend per model and the month so far. Data comes from
// `codeburn today --format json` and `codeburn status --format json`, every 5 minutes while the window
// is visible, and is shared with the popover through shared state.

import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, run, spaces, panes, theme, checking, window, props, shared, setShared, openOverlay } from "herdr";

/** @import { Color, Context, AsyncContext } from "gpui-kit" */
/** @typedef {Record<string, Color>} Theme */

const EVERY = 5 * 60 * 1000;
const STORE = "ai-spend.data";
const GREEN = "#7fd88f";
const MONO = "Geist Mono";
/** @type {Color[]} */
const COLORS = ["#65cbbf", "#9faafa", "#ecb76b", "#ec8b99", "#8dc6f4", "#bc97e7"];

/** @typedef {{name: string, cost: number}} Model */
/** @typedef {{currency: string, today: number, month: number, calls: number, models: Model[], at: number, error: string}} Spend */
const snapshot = () => /** @type {Partial<Spend>} */ (shared(STORE) ?? {});

/** @param {Model[]} models */
function breakdown(models) {
  const rows = models.slice(0, COLORS.length);
  const rest = models.slice(COLORS.length);
  if (rest.length) rows.push({ name: `Other (${rest.length})`, cost: rest.reduce((sum, m) => sum + m.cost, 0) });
  const total = rows.reduce((sum, m) => sum + m.cost, 0);
  return rows.map((m, i) => ({ ...m, color: COLORS[i] ?? "#929da6", share: 100 * m.cost / total }));
}

// Formatted by hand: this runtime ignores toLocaleString options.
/** @param {number} n */
function money(n, currency = "USD") {
  const sym = { USD: "$", EUR: "€", GBP: "£" }[currency];
  const [int, dec] = (n ?? 0).toFixed(Math.abs(n) >= 1000 ? 0 : 2).split(".");
  const v = int.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (dec ? `.${dec}` : "");
  return sym ? `${sym}${v}` : `${v} ${currency}`;
}

// codeburn names Claude models nicely but passes OpenRouter ids through: "deepseek-v4.1-flash-1214:nitro".
function prettyModel(name = "") {
  const n = name.replace(/:nitro$/, "");
  let m;
  if ((m = n.match(/^deepseek-v([\d.]+)-(flash|pro)/i))) return `DeepSeek V${m[1]} ${m[2][0].toUpperCase()}${m[2].slice(1)}`;
  if ((m = n.match(/^gemini-(\d+)-(\w+)/i))) return `Gemini ${m[1]} ${m[2][0].toUpperCase()}${m[2].slice(1)}`;
  return n;
}

/** @param {string[]} args */
async function codeburn(args) {
  // A month of session files can take a while to price on the first run.
  const r = await exec("codeburn", [...args, "--format", "json"], { timeout: 180000 });
  if (r.code !== 0) throw new Error(r.stderr.trim().split("\n").pop() || `codeburn exited ${r.code}`);
  return JSON.parse(r.stdout);
}

export default class AiSpend extends View {
  labeled = false;

  /** @param {unknown} _p @param {AsyncContext} cx */
  init(_p, cx) {
    const p = props() ?? {};
    this.popup = !!p?.popup;
    this.loading = false;
    if (this.popup || checking()) return;
    cx.timer.every(EVERY, (cx) => window()?.visible !== false && this.refresh(cx));
    cx.timer.every(60000, (cx) => cx.notify()); // "Updated Nm ago"
    this.refresh(cx);
  }

  /** @param {Context} cx */
  refresh(cx) {
    if (this.loading) return;
    this.loading = true;
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const [today, status] = await Promise.all([codeburn(["today"]), codeburn(["status"])]);
        const raw = /** @type {Model[]} */ (today.models ?? []);
        const models = raw.filter((m) => m.cost > 0).sort((a, b) => b.cost - a.cost)
          .map((m) => ({ name: m.name, cost: m.cost }));
        setShared(STORE, {
          currency: status.currency ?? today.currency ?? "USD",
          today: status.today?.cost ?? today.overview?.cost ?? 0,
          calls: status.today?.calls ?? today.overview?.calls ?? 0,
          month: status.month?.cost ?? 0,
          models, at: Date.now(), error: "",
        });
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e);
        const missing = /not found|No such file|cannot start|ENOENT|127/i.test(msg);
        setShared(STORE, { ...snapshot(), error: missing ? "codeburn missing: npm i -g codeburn" : msg });
      }
      this.loading = false;
      cx.notify();
    });
  }

  renderBar() {
    const t = /** @type {Theme} */ (theme());
    const d = snapshot();
    const text = d.at ? money(d.today, d.currency) : d.error ? "$ ?" : "$…";
    const tabs = spaces().find(s => s.active)?.tabs ?? [];
    const all = panes();
    /** @param {string} mod @param {string} label @param {string} icon */
    const shortcut = (mod, label, icon) => {
      const tab = tabs.find(tab => (tab.active || tab.panes === 1) && all.some(p => p.tab === tab.id && p.mod === mod && (!tab.zoomed || p.zoomed)));
      return h_flex().id(`ai-${mod}`).h(28).px(8).gap(6).flex_none().items_center().rounded(7)
        .accessibility_label(label).when(!this.labeled, el => el.tooltip(label)).cursor_pointer()
        .text_color(tab?.active ? t.foreground : t.muted).when(tab?.active, el => el.bg(t.selected))
        .hover(s => s.bg(t.hover).text_color(t.foreground))
        .on_click(() => tab ? run("tab.select", { id: tab.id }) : run("tab.new", { name: label, mod }))
        .child(svg(icon).size(14)).when(this.labeled, el => el.child(label));
    };
    return h_flex().size_full().items_end().justify_end().pr(8).text_size(12.5)
      .on_size_change(({ width }, cx) => {
        const labeled = width >= 256;
        if (labeled !== this.labeled) { this.labeled = labeled; cx.notify(); }
      })
      .child(h_flex().h(35).items_center()
        .child(shortcut("sessions", "Sessions", "mods/workspace-chrome/clock.svg").mr(9))
        .child(shortcut("factory", "Factory", "mods/ai-spend/factory.svg"))
        .child(div().w(1).h(14).mx(5).bg(t.input))
        .child(h_flex().id("ai-spend").h(28).px(8).items_center().rounded(7).cursor_pointer()
          .accessibility_label("AI spend today").tooltip(d.error || "AI spend today")
          .text_color(d.error ? t.blocked : GREEN).hover(s => s.bg(t.hover))
          .on_mouse_down("left", e => { this.downX = e.position.x; })
          .on_click((_e, cx) => {
            const x = Math.max(8, (this.downX ?? 600) - 324);
            openOverlay({ mod: "ai-spend", kind: "popup", width: 352, at: { x, y: 50 }, props: { popup: true } });
            if (!this.loading && Date.now() - (d.at ?? 0) > 60000) this.refresh(cx);
          })
          .child(div().font_family(MONO).font_medium().truncate().child(text))));
  }

  renderPopup() {
    const t = /** @type {Theme} */ (theme());
    const d = snapshot();
    const rows = breakdown(d.models ?? []);
    const mins = d.at ? Math.round((Date.now() - d.at) / 60000) : null;
    /** @param {string} text */
    const label = text => div().text_size(11).text_color(t.muted).child(text);
    return v_flex().w_full().bg(t.popover).text_color(t.foreground)
      .child(v_flex().p(18).gap(14)
        .child(h_flex().justify_between().items_center()
          .child(div().text_size(14).font_semibold().child("AI spend"))
          .child(label(d.at ? `${String(d.calls).replace(/\B(?=(\d{3})+(?!\d))/g, ",")} calls today` : "")))
        .child(h_flex().items_end().justify_between()
          .child(v_flex().gap(3).child(label("Today"))
            .child(div().text_size(27).font_semibold().text_color(GREEN).child(d.at ? money(d.today, d.currency) : "…")))
          .child(v_flex().items_end().gap(3).child(label("This month"))
            .child(div().text_size(18).font_medium().child(d.at ? money(d.month, d.currency) : "…"))))
        .when(rows.length > 0, el => el.child(h_flex().w_full().h(9).rounded(4).overflow_hidden()
          .children(rows.map(m => div().h_full().bg(m.color).w(`${m.share}%`))))))
      .when(rows.length > 0, el => el.child(v_flex().px(18).pb(12)
        .child(h_flex().gap(9).pb(6).child(div().flex_1().child(label("Model"))).child(label("Share"))
          .child(div().w(72).text_right().child(label("Cost"))))
        .children(rows.map(m => h_flex().h(29).gap(9).items_center().text_size(12.5)
          .child(div().size(8).flex_none().rounded(2).bg(m.color))
          .child(div().flex_1().min_w(0).truncate().child(prettyModel(m.name)))
          .child(div().font_family(MONO).text_size(11).text_color(t.muted).child(m.share < 1 ? "<1%" : `${Math.round(m.share)}%`))
          .child(div().w(72).flex_none().font_family(MONO).text_right().whitespace_nowrap().child(money(m.cost, d.currency)))))))
      .when(!!d.at && !rows.length, el => el.child(div().px(18).pb(14).child(label("No model costs recorded today."))))
      .when(!!d.error, el => el.child(div().px(18).pb(10).text_size(12).text_color(t.blocked).child(d.error)))
      .child(h_flex().px(18).py(10).border_t(1).border_color(t.input).items_center().justify_between()
        .child(label("CodeBurn"))
        .child(label(mins == null ? d.error ? "Unavailable" : "Loading…" : mins < 1 ? "Updated just now" : `Updated ${mins}m ago`)));
  }

  render() {
    return this.popup ? this.renderPopup() : this.renderBar();
  }
}
