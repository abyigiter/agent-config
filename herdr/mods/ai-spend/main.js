// AI spend across every agent CodeBurn reads (Claude Code, Codex, Cursor, Pi, ...). The bar shows today's
// total; clicking it opens a popover with today's spend per model and the month so far. Data comes from
// `codeburn today --format json` and `codeburn status --format json`, every 5 minutes while the window
// is visible, and is shared with the popover through shared state.

import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, run, theme, checking, window, props, shared, setShared, openOverlay } from "herdr";

const EVERY = 5 * 60 * 1000;
const STORE = "ai-spend.data";
const GREEN = "#7fd88f";

// Formatted by hand: this runtime ignores toLocaleString options.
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

async function codeburn(args) {
  // A month of session files can take a while to price on the first run.
  const r = await exec("codeburn", [...args, "--format", "json"], { timeout: 180000 });
  if (r.code !== 0) throw new Error(r.stderr.trim().split("\n").pop() || `codeburn exited ${r.code}`);
  return JSON.parse(r.stdout);
}

export default class AiSpend extends View {
  init(_p, cx) {
    const p = props() ?? {};
    this.popup = !!p?.popup;
    this.loading = false;
    if (this.popup || checking()) return;
    cx.timer.every(EVERY, (cx) => window()?.visible !== false && this.refresh(cx));
    cx.timer.every(60000, (cx) => cx.notify()); // "Updated Nm ago"
    this.refresh(cx);
  }

  refresh(cx) {
    if (this.loading) return;
    this.loading = true;
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const [today, status] = await Promise.all([codeburn(["today"]), codeburn(["status"])]);
        const models = (today.models ?? []).filter((m) => m.cost > 0.005).sort((a, b) => b.cost - a.cost)
          .map((m) => ({ name: m.name, cost: m.cost, calls: m.calls }));
        setShared(STORE, {
          currency: status.currency ?? today.currency ?? "USD",
          today: status.today?.cost ?? today.overview?.cost ?? 0,
          calls: status.today?.calls ?? today.overview?.calls ?? 0,
          month: status.month?.cost ?? 0,
          models, at: Date.now(), error: "",
        });
      } catch (e) {
        const msg = String(e?.message ?? e);
        const missing = /not found|No such file|cannot start|ENOENT|127/i.test(msg);
        setShared(STORE, { ...(shared(STORE) ?? {}), error: missing ? "codeburn missing: npm i -g codeburn" : msg });
      }
      this.loading = false;
      cx.notify();
    });
  }

  renderBar(cx) {
    const t = theme();
    const d = shared(STORE) ?? {};
    const text = d.error && !d.at ? "$ ?" : d.at ? money(d.today, d.currency) : "$…";
    const failed = d.error && !d.at;
    return h_flex().size_full().pt(12).gap(0).items_center().justify_center().text_size(14)
      .child(h_flex().id("ai-sessions").px(7).h(26).items_center().rounded(6).cursor_pointer().gap(6).text_color(t.muted)
        .hover((s) => s.bg(t.hover).text_color(t.foreground))
        .on_click(() => run("tab.new", { name: "Sessions", mod: "sessions" }))
        .child("↺").child("Sessions"))
      .child(h_flex().id("ai-spend").px(7).h(26).gap(6).items_center().rounded(6).cursor_pointer()
        .text_color(failed ? t.blocked : GREEN)
        .hover((s) => s.bg(t.hover))
        .on_mouse_down("left", (e) => { this.downX = e.position.x; })
        .on_click((_e, cx) => {
          // Below the header, under the total: the pointer's own spot would cover the top bar.
          const x = Math.max(8, (this.downX ?? 600) - 300);
          openOverlay({ mod: "ai-spend", kind: "popup", width: 320, at: { x, y: 54 }, props: { popup: true } });
          if (!this.loading && Date.now() - (d.at ?? 0) > 60000) this.refresh(cx);
        })
        .child(text)
        .when(this.loading, (el) => el.child(div().text_size(11).text_color(t.dim).frames(["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"], 90))));
  }

  renderPopup() {
    const t = theme();
    const d = shared(STORE) ?? {};
    const max = Math.max(...(d.models ?? []).map((m) => m.cost), 0.01);
    const mins = d.at ? Math.round((Date.now() - d.at) / 60000) : null;
    return v_flex().w_full().p(20).gap(16).bg(t.popover).text_color(t.foreground)
      .child(v_flex().gap(4)
        .child(h_flex().justify_between().items_baseline()
          .child(div().text_size(28).font_semibold().text_color(GREEN).child(d.at ? money(d.today, d.currency) : "…"))
          .child(div().text_size(12).text_color(t.dim).child("Today")))
        .child(div().text_size(12).text_color(t.dim)
          .child(d.at ? `${d.calls.toLocaleString("en-US")} calls · ${money(d.month, d.currency)} this month` : "")))
      .child(v_flex().gap(14).children((d.models ?? []).slice(0, 6).map((m) => v_flex().gap(6)
        .child(h_flex().justify_between().gap(12).text_size(13)
          .child(div().truncate().child(prettyModel(m.name)))
          .child(div().flex_none().text_color(t.muted).child(money(m.cost, d.currency))))
        .child(div().w_full().h(4).rounded(2).bg(t.raised)
          .child(div().h_full().rounded(2).bg(t.accent).w(`${Math.max(2, (m.cost / max) * 100)}%`))))))
      .when(!!d.error, (el) => el.child(div().text_size(11.5).text_color(t.blocked).child(d.error)))
      .child(div().text_size(11.5).text_color(t.dim)
        .child(mins == null ? "Loading…" : mins < 1 ? "Updated just now" : `Updated ${mins}m ago`));
  }

  render(cx) {
    return this.popup ? this.renderPopup() : this.renderBar(cx);
  }
}
