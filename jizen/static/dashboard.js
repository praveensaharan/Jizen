/* Jizen · history dashboard. Reads /api/history, /api/history/summary, /api/history/export (see HISTORY_API.md).
   ?mock=1 (or an API that is not live yet) uses a deterministic synthetic history so the page can be shown anywhere.
   All untrusted text (names, invoice numbers) goes in through textContent. */
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const SVGNS = "http://www.w3.org/2000/svg";
  const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const params = new URLSearchParams(location.search);
  const PAGE = 12;
  const MONTHS_JA = ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"];
  const MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  /* one language at a time: <html lang> is "en" (default) or "ja", stored under the home page's key */
  const JA = () => document.documentElement.lang === "ja";
  const t = (ja, en) => (JA() ? ja : en);
  const BROKER_EN = { "田中": "Tanaka", "佐藤": "Sato", "鈴木": "Suzuki" };
  const brokerName = (ja, en) => (ja ? t(ja, en || BROKER_EN[ja] || ja) : "—");
  const importerName = (it) => t(shortName(it.importer_name_ja || it.name_ja), it.importer_name_en || it.name_en || "");

  const state = { year: 2026, quarter: "", month: "", importer: "", status: "all", q: "", sort: { key: "received_at", dir: -1 }, page: 0,
                  mock: params.get("mock") === "1", items: [], importers: [], animate: true };

  /* ---------------- formatting ---------------- */
  const fmtInt = (n) => Math.round(n || 0).toLocaleString("en-US");
  const fmtYen = (n) => "¥" + fmtInt(n);
  function fmtYenC(n) {
    n = n || 0; const a = Math.abs(n);
    if (a >= 1e8) return "¥" + (n / 1e6).toFixed(0) + "M";
    if (a >= 1e6) return "¥" + (n / 1e6).toFixed(a >= 1e7 ? 1 : 2).replace(/\.0+$/, "") + "M";
    if (a >= 1e4) return "¥" + Math.round(n / 1e3) + "K";
    return "¥" + fmtInt(n);
  }
  const fmtPct = (r) => (r == null ? "—" : Math.round(r * 100) + "%");
  const FMT = { int: fmtInt, yen: fmtYen, yenc: fmtYenC, pct: fmtPct };
  function tickYen(v) { if (v === 0) return "¥0"; if (v >= 1e6) return "¥" + (v / 1e6).toLocaleString("en-US", { maximumFractionDigits: 1 }) + "M"; if (v >= 1e3) return "¥" + (v / 1e3) + "K"; return "¥" + v; }
  function niceMax(v, steps = 4) {
    if (!v || v <= 0) return { max: 1, step: 0.25 };
    const raw = v / steps, p = Math.pow(10, Math.floor(Math.log10(raw)));
    const m = [1, 2, 2.5, 5, 10].find((x) => x * p >= raw) * p;
    return { max: m * steps, step: m };
  }
  const monthLabel = (ym) => { const m = +ym.slice(5, 7); return t(MONTHS_JA[m - 1], MONTHS_EN[m - 1]); };
  const monthLong = (ym) => { const m = +ym.slice(5, 7); return t(`${ym.slice(0, 4)}年${m}月`, `${MONTHS_EN[m - 1]} ${ym.slice(0, 4)}`); };
  const monthLabelEn = (ym) => MONTHS_EN[+ym.slice(5, 7) - 1];

  /* ---------------- tiny DOM helpers ---------------- */
  function h(tag, attrs = {}, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v; else if (k === "text") n.textContent = v; else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v === true ? "" : v);
    }
    for (const k of kids.flat()) if (k != null) n.append(k.nodeType ? k : document.createTextNode(String(k)));
    return n;
  }
  function s(tag, attrs = {}, ...kids) {
    const n = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs)) { if (v == null) continue; if (k === "text") n.textContent = v; else n.setAttribute(k, v); }
    for (const k of kids.flat()) if (k) n.append(k);
    return n;
  }
  const icon = (name) => h("i", { "data-lucide": name });
  const icons = () => { try { window.lucide && window.lucide.createIcons(); } catch (e) { /* icons are decoration */ } };

  /* ---------------- tooltip ---------------- */
  const tip = $("#tip");
  function showTip(evt, title, rows) {
    tip.replaceChildren(h("div", { class: "tt-title", text: title }),
      ...rows.map((r) => h("div", { class: "tt-row" }, r.color ? h("span", { class: "tt-key", style: `background:${r.color}` }) : null,
        h("span", { class: "tt-val", text: r.value }), h("span", { class: "tt-lab", text: r.label }))));
    tip.hidden = false;
    moveTip(evt);
  }
  function moveTip(evt) {
    let x, y;
    if (evt && evt.clientX != null && evt.type !== "focus") { x = evt.clientX; y = evt.clientY; }
    else { const b = evt.target.getBoundingClientRect(); x = b.left + b.width / 2; y = b.top; }
    const w = tip.offsetWidth, hgt = tip.offsetHeight;
    let left = x + 14, top = y - hgt - 12;
    if (left + w > innerWidth - 8) left = x - w - 14;
    if (top < 8) top = y + 16;
    tip.style.left = Math.max(8, left) + "px"; tip.style.top = top + "px";
  }
  const hideTip = () => { tip.hidden = true; };
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

  /* ---------------- synthetic demo history (mock) ---------------- */
  const MOCK_IMPORTERS = [
    { id: "kirari", code: "IM-101", name_ja: "株式会社きらり雑貨", name_en: "Kirari Zakka Co., Ltd." },
    { id: "minami", code: "IM-202", name_ja: "ミナミ電子工業株式会社", name_en: "Minami Denshi Kogyo Co., Ltd." },
    { id: "aoba", code: "IM-303", name_ja: "株式会社あおば商店", name_en: "Aoba Shoten Co., Ltd." },
  ];
  const CHAPTERS = { "39": "Plastics and articles thereof", "42": "Articles of leather; handbags and similar containers", "44": "Wood and articles of wood",
    "48": "Paper and paperboard", "63": "Other made up textile articles", "69": "Ceramic products", "70": "Glass and glassware",
    "73": "Articles of iron or steel", "84": "Machinery and mechanical appliances", "85": "Electrical machinery and equipment", "96": "Miscellaneous manufactured articles" };
  const CHAPTERS_JA = { "39": "プラスチック製品", "40": "ゴム製品", "42": "革製品・バッグ類", "44": "木材・木製品", "48": "紙・板紙", "63": "紡織用繊維のその他の製品",
    "69": "陶磁製品", "70": "ガラス・ガラス製品", "73": "鉄鋼製品", "84": "機械類", "85": "電気機器", "96": "雑品" };
  const chapterDesc = (r) => t(CHAPTERS_JA[r.chapter] || r.desc || "", (r.desc || "").split(/[;,]/)[0]);
  function buildMock() {
    let seed = 20261212;
    const rnd = () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; };
    const pick = (arr) => arr[Math.floor(rnd() * arr.length)];
    const prof = {
      kirari: { sup: [["Hanoi Craft Ceramics JSC", "HC"], ["Ningbo Evergreen Housewares Co., Ltd.", "NE"]], val: [250e3, 1.3e6], lines: [3, 6], ch: { "69": .45, "70": .2, "44": .12, "96": .1, "63": .08, "39": .05 } },
      minami: { sup: [["Shenzhen Brightway Electronics Co., Ltd.", "SB"], ["Dongguan Hengli Hardware Co., Ltd.", "HL"], ["Haiphong Precision Components Co., Ltd.", "HP"]], val: [1.6e6, 6.2e6], lines: [3, 5], ch: { "85": .78, "73": .14, "84": .08 } },
      aoba: { sup: [["Ningbo Evergreen Housewares Co., Ltd.", "NE"]], val: [120e3, 650e3], lines: [2, 4], ch: { "69": .55, "48": .35, "39": .1 } },
    };
    const items = [];
    let n = 0;
    for (let d = new Date(2026, 0, 5); d <= new Date(2026, 11, 11); d.setDate(d.getDate() + 2 + Math.floor(rnd() * 5))) {
      if (d.getDay() === 0 || d.getDay() === 6) continue;
      const imp = rnd() < 0.4 ? "kirari" : rnd() < 0.6 ? "minami" : "aoba";
      const p = prof[imp], m = d.getMonth() + 1;
      const [sup, sc] = pick(p.sup);
      const lines = p.lines[0] + Math.floor(rnd() * (p.lines[1] - p.lines[0] + 1));
      const rate = Math.min(0.92, 0.4 + 0.045 * (m - 1) + (rnd() - 0.5) * 0.18);
      const green = Math.max(0, Math.min(lines, Math.round(lines * rate)));
      const goods = Math.round((p.val[0] + rnd() * (p.val[1] - p.val[0])) / 1000) * 1000;
      const chapters = {};
      let left = goods;
      Object.entries(p.ch).forEach(([c, w], i, arr) => { const v = i === arr.length - 1 ? left : Math.round(goods * w * (0.7 + rnd() * 0.6) / 1000) * 1000; if (v > 0 && rnd() < 0.9 || i === 0) { chapters[c] = Math.min(v, left); left -= chapters[c]; } });
      if (left > 0) chapters[Object.keys(p.ch)[0]] = (chapters[Object.keys(p.ch)[0]] || 0) + left;
      const flags = imp === "aoba" ? [] : ["cif"];
      const hh = 9 + Math.floor(rnd() * 8), mm = Math.floor(rnd() * 60);
      const at = new Date(2026, m - 1, d.getDate(), hh, mm);
      items.push(mkItem(imp, sup, `INV-${sc}-${String(1000 + (++n) * 7).slice(-4)}`, at, lines, green, flags, goods, 0, 0, chapters, rnd() < 0.55 ? "田中" : "佐藤"));
    }
    // the 84% story: Minami pays Shenzhen Brightway outside the invoice in Q4
    const sb = "Shenzhen Brightway Electronics Co., Ltd.";
    items.push(mkItem("minami", sb, "INV-SB-0312", new Date(2026, 9, 20, 14, 5), 4, 3, ["addon:mould", "cif"], 2405000, 1800000, 1800000, { "85": 2405000 }, "佐藤"));
    items.push(mkItem("minami", sb, "INV-SB-0355", new Date(2026, 10, 28, 10, 40), 4, 3, ["addon:free_parts", "cif"], 2610000, 320000, 320000, { "85": 2610000 }, "田中"));
    items.push(mkItem("minami", sb, "INV-SB-0388", new Date(2026, 11, 8, 10, 15), 4, 3, ["addon:mould", "addon:free_parts", "cif"], 2835000, 1800000, 2120000, { "85": 2835000 }, "田中"));
    items.sort((a, b) => a.received_at.localeCompare(b.received_at));
    items.slice(-2).forEach((it) => { it.status = "draft"; it.broker = null; });
    return items;
    function mkItem(imp, sup, inv, at, lines, green, flags, goods, addon, flagged, chapters, broker) {
      const io = MOCK_IMPORTERS.find((i) => i.id === imp);
      const pad = (x) => String(x).padStart(2, "0");
      const iso = `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}T${pad(at.getHours())}:${pad(at.getMinutes())}:00+09:00`;
      return { decl_id: `${imp}-${iso.slice(0, 19).replace(/\D/g, "")}-${Math.floor(rnd() * 0xffffff).toString(16).padStart(6, "0")}`,
        received_at: iso, importer_id: imp, importer_name_ja: io.name_ja, importer_name_en: io.name_en, supplier_name: sup, invoice_no: inv, currency: "USD",
        lines, green, asked: lines - green, flags, goods_value_jpy: goods, addon_jpy: addon, outside_invoice_flagged_jpy: flagged, taxable_jpy: goods + addon,
        chapters, broker, broker_en: BROKER_EN[broker] || broker, status: "confirmed", seeded: true };
    }
  }
  let MOCK = null;
  const inPeriod = (it, f) => {
    const y = +it.received_at.slice(0, 4), m = +it.received_at.slice(5, 7);
    if (f.year && y !== +f.year) return false;
    if (f.quarter && Math.ceil(m / 3) !== +f.quarter) return false;
    if (f.month && m !== +f.month) return false;
    if (f.importer_id && it.importer_id !== f.importer_id) return false;
    return true;
  };
  function mockHistory(f) {
    const q = (f.q || "").toLowerCase();
    const items = MOCK.filter((it) => inPeriod(it, f) && (f.status === "all" || !f.status || it.status === f.status)
      && (!q || [it.invoice_no, it.supplier_name, it.importer_name_ja, it.importer_name_en].some((x) => (x || "").toLowerCase().includes(q))));
    return { count: items.length, items };
  }
  function periodMonths(f) {
    const y = +f.year || 2026;
    const ms = f.month ? [+f.month] : f.quarter ? [1, 2, 3].map((i) => (f.quarter - 1) * 3 + i) : [...Array(12)].map((_, i) => i + 1);
    return ms.map((m) => `${y}-${String(m).padStart(2, "0")}`);
  }
  function summarise(items, f) {
    const sum = (arr, k) => arr.reduce((a, x) => a + (x[k] || 0), 0);
    const conf = items.filter((x) => x.status === "confirmed");
    const lines = sum(items, "lines"), green = sum(items, "green");
    const questions = items.reduce((a, x) => a + x.asked + (x.flags || []).length, 0);
    const kpis = { declarations: items.length, confirmed: conf.length, drafts: items.length - conf.length, lines, auto_rate: lines ? green / lines : null, questions,
      goods_value_jpy: sum(items, "goods_value_jpy"), addon_jpy: sum(items, "addon_jpy"), outside_invoice_flagged_jpy: sum(items, "outside_invoice_flagged_jpy"), taxable_jpy: sum(items, "taxable_jpy") };
    const by_month = periodMonths(f).map((ym) => { const a = items.filter((x) => x.received_at.startsWith(ym)); const l = sum(a, "lines");
      return { month: ym, declarations: a.length, taxable_jpy: sum(a, "taxable_jpy"), addon_jpy: sum(a, "addon_jpy"), questions: a.reduce((t, x) => t + x.asked + x.flags.length, 0), auto_rate: l ? sum(a, "green") / l : null }; });
    const qs = f.quarter ? [+f.quarter] : [1, 2, 3, 4];
    const by_quarter = qs.map((q) => { const a = items.filter((x) => Math.ceil(+x.received_at.slice(5, 7) / 3) === q); const l = sum(a, "lines");
      return { quarter: `${f.year} Q${q}`, declarations: a.length, taxable_jpy: sum(a, "taxable_jpy"), addon_jpy: sum(a, "addon_jpy"), questions: a.reduce((t, x) => t + x.asked + x.flags.length, 0), auto_rate: l ? sum(a, "green") / l : null }; });
    const by_importer = MOCK_IMPORTERS.map((i) => { const a = items.filter((x) => x.importer_id === i.id); return { importer_id: i.id, name_ja: i.name_ja, name_en: i.name_en, declarations: a.length, taxable_jpy: sum(a, "taxable_jpy"), addon_jpy: sum(a, "addon_jpy") }; }).filter((r) => r.declarations);
    const chap = {};
    items.forEach((x) => Object.entries(x.chapters || {}).forEach(([c, v]) => { chap[c] = chap[c] || { chapter: c, desc: CHAPTERS[c] || "", value_jpy: 0, lines: 0 }; chap[c].value_jpy += v; chap[c].lines += 1; }));
    const br = {};
    conf.forEach((x) => { const b = x.broker || "?"; br[b] = br[b] || { name: b, name_en: BROKER_EN[b] || b, declarations: 0, lines_approved: 0 }; br[b].declarations++; br[b].lines_approved += x.lines; });
    const label = f.month ? `${f.year}-${String(f.month).padStart(2, "0")}` : f.quarter ? `${f.year} Q${f.quarter}` : `${f.year}`;
    return { period: { label, year: +f.year, quarter: f.quarter ? +f.quarter : null }, kpis, by_month, by_quarter, by_importer,
      by_chapter: Object.values(chap).sort((a, b) => b.value_jpy - a.value_jpy), by_broker: Object.values(br).sort((a, b) => b.lines_approved - a.lines_approved) };
  }
  const mockSummary = (f) => summarise(MOCK.filter((it) => inPeriod(it, f)), f);

  /* ---------------- API ---------------- */
  function qs(f, extra = {}) {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries({ ...f, ...extra })) if (v !== "" && v != null) p.set(k, v);
    return p.toString();
  }
  const baseFilters = () => ({ year: state.year, quarter: state.quarter, importer_id: state.importer });
  async function getJSON(url) { const r = await fetch(url, { headers: { accept: "application/json" } }); if (!r.ok) throw new Error(r.status); return r.json(); }
  async function api(kind, f) {
    if (state.mock) return kind === "summary" ? mockSummary(f) : mockHistory(f);
    return getJSON(`/api/history${kind === "summary" ? "/summary" : ""}?${qs(f)}`);
  }

  /* ---------------- KPI tiles (count up) ---------------- */
  function setKpis(k) {
    $$("[data-k]").forEach((node) => {
      const key = node.dataset.k, f = FMT[node.dataset.fmt] || fmtInt, to = k[key];
      if (to == null) { node.textContent = "—"; return; }
      const from = +(node.dataset.v || 0); node.dataset.v = to;
      if (REDUCED || !state.animate || from === to) { node.textContent = f(to); return; }
      const t0 = performance.now(), dur = 700;
      const step = (t) => { const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3); node.textContent = f(from + (to - from) * e); if (p < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  }

  /* ---------------- charts ---------------- */
  const delay = (i) => (REDUCED || !state.animate ? null : `animation-delay:${(i * 0.035).toFixed(3)}s`);
  const anim = (cls) => (REDUCED || !state.animate ? "" : " " + cls);
  function emptyChart(node, msg) { node.replaceChildren(h("div", { class: "chart-empty", text: msg })); }

  function monthChart(node, rows, selected) {
    const W = Math.max(280, node.clientWidth), H = 260, m = { t: 16, r: 8, b: 40, l: 52 };
    if (!rows.some((r) => r.taxable_jpy > 0)) return emptyChart(node, t("この期間のデータはありません", "No data in this period"));
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const { max, step } = niceMax(Math.max(...rows.map((r) => r.taxable_jpy)));
    const y = (v) => m.t + ih - (v / max) * ih;
    const band = iw / rows.length, bw = Math.min(24, band * 0.56);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, height: H });
    for (let v = 0; v <= max + 1e-6; v += step) {
      svg.append(s("line", { class: v === 0 ? "axis-line" : "grid-line", x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }));
      svg.append(s("text", { class: "tick", x: m.l - 8, y: y(v) + 3.5, "text-anchor": "end", text: tickYen(v) }));
    }
    rows.forEach((r, i) => {
      const cx = m.l + band * i + band / 2, x = cx - bw / 2;
      const goods = Math.max(0, r.taxable_jpy - (r.addon_jpy || 0)), add = r.addon_jpy || 0;
      const g = s("g", { class: "col" + (selected && r.month.endsWith("-" + String(selected).padStart(2, "0")) ? " sel" : selected ? " dim" : ""), tabindex: 0, role: "button",
        "aria-label": t(`${monthLong(r.month)}: 課税価格 ${fmtYen(r.taxable_jpy)}、インボイス外の加算 ${fmtYen(add)}`, `${monthLong(r.month)}: taxable ${fmtYen(r.taxable_jpy)}, added outside the invoice ${fmtYen(add)}`) });
      const yg = y(goods), ya = y(goods + add);
      const gap = add > 0 && goods > 0 ? 2 : 0; // 2px surface gap between stacked segments
      if (goods > 0) g.append(bar(x, yg, bw, y(0) - yg, add > 0 ? 0 : 4, "s1" + anim("grow-y"), delay(i)));
      if (add > 0) g.append(bar(x, ya, bw, Math.max(1, yg - ya - gap), 4, "s2" + anim("grow-y"), delay(i + 0.5)));
      if (band >= 34 || i % 2 === 0 || rows.length <= 6) g.append(s("text", { class: "tick month-label", x: cx, y: H - m.b + 16, "text-anchor": "middle", text: monthLabel(r.month) }));
      g.append(s("rect", { class: "hit", x: m.l + band * i, y: m.t, width: band, height: ih + 24 }));
      const tt = (e) => showTip(e, t(`${monthLong(r.month)} · 申告 ${r.declarations}件`, `${monthLong(r.month)} · ${r.declarations} declarations`), [
        { value: fmtYen(r.taxable_jpy), label: t("課税価格", "taxable value") },
        { value: fmtYen(goods), label: t("商品価格", "goods"), color: css("--series-1") },
        { value: fmtYen(add), label: t("インボイス外の加算", "added: outside the invoice"), color: css("--series-2") },
        { value: fmtPct(r.auto_rate), label: t("質問なしで通過", "passed without a question") }]);
      g.addEventListener("pointerenter", tt); g.addEventListener("pointermove", moveTip); g.addEventListener("pointerleave", hideTip);
      g.addEventListener("focus", tt); g.addEventListener("blur", hideTip);
      const pickMonth = () => { hideTip(); setMonth(+r.month.slice(5, 7)); };
      g.addEventListener("click", pickMonth);
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pickMonth(); } });
      svg.append(g);
    });
    // direct label on the tallest bar only (labels are selective)
    const top = rows.reduce((a, b) => (b.taxable_jpy > a.taxable_jpy ? b : a));
    const ti = rows.indexOf(top);
    svg.append(s("text", { class: "val" + anim("fade-in"), x: m.l + band * ti + band / 2, y: y(top.taxable_jpy) - 6, "text-anchor": "middle", text: fmtYenC(top.taxable_jpy) }));
    node.replaceChildren(svg);
  }
  // a column with a rounded data-end and a square baseline
  function bar(x, y0, w, hgt, r, cls, style) {
    if (hgt <= 0) return null;
    r = Math.min(r, w / 2, hgt);
    const d = r ? `M${x},${y0 + hgt}V${y0 + r}Q${x},${y0} ${x + r},${y0}H${x + w - r}Q${x + w},${y0} ${x + w},${y0 + r}V${y0 + hgt}Z`
      : `M${x},${y0 + hgt}V${y0}H${x + w}V${y0 + hgt}Z`;
    return s("path", { d, class: cls, style });
  }

  function rateChart(node, rows) {
    const pts = rows.filter((r) => r.auto_rate != null);
    if (!pts.length) return emptyChart(node, t("データなし", "No data"));
    const W = Math.max(240, node.clientWidth), H = 260, m = { t: 20, r: 40, b: 40, l: 40 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const x = (i) => m.l + (rows.length === 1 ? iw / 2 : (i / (rows.length - 1)) * iw);
    const y = (v) => m.t + ih - v * ih;
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, height: H });
    [0, 0.25, 0.5, 0.75, 1].forEach((v) => {
      svg.append(s("line", { class: v === 0 ? "axis-line" : "grid-line", x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }));
      svg.append(s("text", { class: "tick", x: m.l - 8, y: y(v) + 3.5, "text-anchor": "end", text: Math.round(v * 100) + "%" }));
    });
    const every = rows.length > 6 ? 2 : 1;
    rows.forEach((r, i) => { if ((rows.length - 1 - i) % every === 0) svg.append(s("text", { class: "tick", x: x(i), y: H - m.b + 16, "text-anchor": "middle", text: monthLabel(r.month) })); });
    // segments break where a month has no data
    let d = "", area = "", started = false, firstX = 0, lastX = 0;
    rows.forEach((r, i) => {
      if (r.auto_rate == null) { started = false; return; }
      d += `${started ? "L" : "M"}${x(i)},${y(r.auto_rate)}`;
      if (!started) firstX = x(i);
      lastX = x(i); started = true;
    });
    if (pts.length > 1 && rows.every((r) => r.auto_rate != null)) {
      area = `${d}L${lastX},${y(0)}L${firstX},${y(0)}Z`;
      svg.append(s("path", { class: "area" + anim("fade-in"), d: area }));
    }
    const path = s("path", { class: "line", d });
    svg.append(path);
    const li = rows.map((r, i) => [r, i]).filter(([r]) => r.auto_rate != null).pop();
    const [lr, lidx] = li;
    svg.append(s("circle", { class: "dot", cx: x(lidx), cy: y(lr.auto_rate), r: 4.5 }));
    svg.append(s("text", { class: "val", x: x(lidx) + 8, y: y(lr.auto_rate) - 8, text: fmtPct(lr.auto_rate) }));
    // crosshair finds the X
    const xh = s("line", { class: "xhair", y1: m.t, y2: m.t + ih, x1: -10, x2: -10, visibility: "hidden" });
    const hd = s("circle", { class: "dot", r: 4.5, cx: -10, cy: -10, visibility: "hidden" });
    svg.append(xh, hd);
    const hit = s("rect", { class: "hit", x: m.l - 10, y: m.t, width: iw + 20, height: ih, style: "cursor:crosshair" });
    hit.addEventListener("pointermove", (e) => {
      const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) * (W / b.width);
      let bi = 0, bd = Infinity; rows.forEach((_, i) => { const dd = Math.abs(x(i) - px); if (dd < bd) { bd = dd; bi = i; } });
      const r = rows[bi];
      xh.setAttribute("x1", x(bi)); xh.setAttribute("x2", x(bi)); xh.setAttribute("visibility", "visible");
      if (r.auto_rate != null) { hd.setAttribute("cx", x(bi)); hd.setAttribute("cy", y(r.auto_rate)); hd.setAttribute("visibility", "visible"); } else hd.setAttribute("visibility", "hidden");
      showTip(e, monthLong(r.month), [{ value: fmtPct(r.auto_rate), label: t("質問なしで通過", "passed without a question"), color: css("--series-1") }, { value: fmtInt(r.questions), label: t("質問", "questions") }, { value: fmtInt(r.declarations), label: t("申告", "declarations") }]);
    });
    hit.addEventListener("pointerleave", () => { xh.setAttribute("visibility", "hidden"); hd.setAttribute("visibility", "hidden"); hideTip(); });
    svg.append(hit);
    node.replaceChildren(svg);
    if (!REDUCED && state.animate) {
      const len = path.getTotalLength();
      path.style.strokeDasharray = len; path.style.strokeDashoffset = len;
      path.getBoundingClientRect();
      path.style.transition = "stroke-dashoffset .9s cubic-bezier(.16,1,.3,1)"; path.style.strokeDashoffset = 0;
    }
  }

  function hbar(node, rows, { label, sub, value, fmt, tipTitle, tipRows, max: maxN = 6 }) {
    rows = rows.filter((r) => value(r) > 0).slice(0, maxN);
    if (!rows.length) return emptyChart(node, t("データなし", "No data"));
    const W = Math.max(240, node.clientWidth), rowH = 40, m = { t: 4, r: 64, b: 4, l: 0 };
    const H = m.t + m.b + rows.length * rowH;
    const labelW = Math.min(150, W * 0.42), iw = W - labelW - m.r;
    const mx = Math.max(...rows.map(value));
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, height: H });
    svg.append(s("line", { class: "axis-line", x1: labelW, x2: labelW, y1: m.t, y2: H - m.b }));
    rows.forEach((r, i) => {
      const cy = m.t + i * rowH + rowH / 2, bh = 14, w = Math.max(2, (value(r) / mx) * iw);
      const g = s("g", { class: "col", tabindex: 0 });
      const lab = s("text", { class: "cat", x: 0, y: sub ? cy - 2 : cy + 4, text: label(r) });
      g.append(lab);
      const subT = sub ? s("text", { class: "tick", x: 0, y: cy + 12, text: sub(r) }) : null;
      if (subT) g.append(subT);
      const r4 = Math.min(4, w / 2);
      g.append(s("path", { class: "s1" + anim("grow-x"), style: delay(i), d: `M${labelW},${cy - bh / 2}H${labelW + w - r4}Q${labelW + w},${cy - bh / 2} ${labelW + w},${cy - bh / 2 + r4}V${cy + bh / 2 - r4}Q${labelW + w},${cy + bh / 2} ${labelW + w - r4},${cy + bh / 2}H${labelW}Z` }));
      g.append(s("text", { class: "val" + anim("fade-in"), x: labelW + w + 6, y: cy + 4, text: fmt(value(r)) }));
      g.append(s("rect", { class: "hit", x: 0, y: cy - rowH / 2, width: W, height: rowH }));
      const tt = (e) => showTip(e, tipTitle(r), tipRows(r));
      g.addEventListener("pointerenter", tt); g.addEventListener("pointermove", moveTip); g.addEventListener("pointerleave", hideTip);
      g.addEventListener("focus", tt); g.addEventListener("blur", hideTip);
      svg.append(g);
      // shorten a label that would run into the bar (measure first; never clip)
      requestAnimationFrame(() => { for (const tn of [lab, subT]) { if (!tn) continue; try { let t = tn.textContent; while (tn.getComputedTextLength() > labelW - 10 && t.length > 4) { t = t.slice(0, -2).trimEnd(); tn.textContent = t + "…"; } } catch (e) { /* detached */ } } });
    });
    node.replaceChildren(svg);
  }

  function tableView(node, head, rows) {
    node.replaceChildren(h("table", {}, h("thead", {}, h("tr", {}, head.map(([t, num]) => h("th", { class: num ? "num" : null, text: t })))),
      h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c, i) => h("td", { class: head[i][1] ? "num" : null, text: c })))))));
  }

  /* ---------------- declarations table ---------------- */
  function sortedItems() {
    const { key, dir } = state.sort;
    const val = (it) => key === "auto_ratio" ? (it.lines ? it.green / it.lines : 0) : key === "importer" ? importerName(it) : key === "broker" ? brokerName(it.broker, it.broker_en) : it[key] ?? "";
    return [...state.items].sort((a, b) => { const va = val(a), vb = val(b); return (typeof va === "number" && typeof vb === "number" ? va - vb : String(va).localeCompare(String(vb), "ja")) * dir; });
  }
  function renderTable() {
    const all = sortedItems(), pages = Math.max(1, Math.ceil(all.length / PAGE));
    state.page = Math.min(state.page, pages - 1);
    const rows = all.slice(state.page * PAGE, state.page * PAGE + PAGE);
    $("#table-count").textContent = t(`${fmtInt(all.length)}件 · 行をクリックすると審査画面で開きます`, `${fmtInt(all.length)} declarations · click a row to open it`);
    $("#empty").hidden = all.length > 0;
    $("#pg-text").textContent = `${state.page + 1} / ${pages}`;
    $("#pg-prev").disabled = state.page === 0; $("#pg-next").disabled = state.page >= pages - 1;
    $("#pager").hidden = pages <= 1;
    const body = $("#decl-body");
    body.replaceChildren(...rows.map((it, i) => {
      const dt = it.received_at.slice(2, 16).replace("T", " ");
      const ratio = it.lines ? it.green / it.lines : 0;
      const open = () => { location.href = "/app#" + encodeURIComponent(it.decl_id); };
      const tr = h("tr", { tabindex: 0, style: delay(i), title: t("審査画面で開く", "Open in the review app"), onclick: open,
        onkeydown: (e) => { if (e.key === "Enter") open(); } },
        h("td", { class: "mono", text: dt }),
        h("td", { class: "imp-name", title: importerName(it), text: importerName(it) }),
        h("td", { class: "hide-sm sup", title: it.supplier_name || "", text: it.supplier_name || "—" }),
        h("td", { class: "mono" }, it.invoice_no || "—", it.seeded ? h("span", { class: "seeded", title: t("合成デモ履歴", "synthetic demo history"), text: t("デモ", "demo") }) : null),
        h("td", { class: "num", text: fmtInt(it.lines) }),
        h("td", { class: "hide-sm" }, h("span", { class: "ratio" }, h("span", { class: "bar" }, h("i", { style: `width:${Math.round(ratio * 100)}%` })), h("span", { text: `${it.green} / ${it.asked}` }))),
        h("td", { class: "num", text: fmtYen(it.taxable_jpy) }),
        h("td", { class: "num" }, it.outside_invoice_flagged_jpy > 0 ? h("span", { class: "flagged" }, icon("shield-alert"), fmtYen(it.outside_invoice_flagged_jpy)) : h("span", { class: "zero", text: "—" })),
        h("td", { class: "hide-sm", text: brokerName(it.broker, it.broker_en) }),
        h("td", {}, it.status === "confirmed" ? h("span", { class: "status confirmed" }, icon("circle-check"), t("確定", "Confirmed")) : h("span", { class: "status draft" }, icon("pencil-line"), t("下書き", "Draft"))));
      return tr;
    }));
    $$("#decl-table th[data-sort]").forEach((th) => { if (th.dataset.sort === state.sort.key) th.setAttribute("aria-sort", state.sort.dir > 0 ? "ascending" : "descending"); else th.removeAttribute("aria-sort"); });
    icons();
  }
  const shortName = (n) => (n || "").replace(/株式会社|有限会社|合同会社/g, "").trim() || n || "—";

  /* ---------------- render everything ---------------- */
  let lastContext = null, lastFocus = null;
  function periodLabel() {
    const y = state.year;
    if (state.month) return t(`${y}年${state.month}月`, `${MONTHS_EN[state.month - 1]} ${y}`);
    if (state.quarter) return t(`${y}年 第${state.quarter}四半期 (Q${state.quarter})`, `Q${state.quarter} ${y}`);
    return t(`${y}年 通年`, `Full year ${y}`);
  }
  function renderCharts() {
    if (!lastContext || !lastFocus) return;
    monthChart($("#ch-month"), lastContext.by_month, state.month);
    rateChart($("#ch-rate"), lastContext.by_month);
    hbar($("#ch-importer"), lastFocus.by_importer || [], { label: (r) => importerName(r), sub: (r) => t(`申告 ${r.declarations}件`, `${r.declarations} declarations`), value: (r) => r.taxable_jpy, fmt: fmtYenC,
      tipTitle: (r) => t(r.name_ja, r.name_en), tipRows: (r) => [{ value: fmtYen(r.taxable_jpy), label: t("課税価格", "taxable value"), color: css("--series-1") }, { value: fmtYen(r.addon_jpy), label: t("インボイス外の加算", "added: outside the invoice") }, { value: fmtInt(r.declarations), label: t("申告", "declarations") }] });
    hbar($("#ch-chapter"), lastFocus.by_chapter || [], { label: (r) => t(`第${r.chapter}類`, `Ch.${r.chapter}`), sub: (r) => chapterDesc(r), value: (r) => r.value_jpy, fmt: fmtYenC,
      tipTitle: (r) => t(`第${r.chapter}類 ${CHAPTERS_JA[r.chapter] || ""}`, `Chapter ${r.chapter}`), tipRows: (r) => [{ value: fmtYen(r.value_jpy), label: t("商品価格", "goods value"), color: css("--series-1") }, { value: fmtInt(r.lines), label: t("行", "lines") }, ...(JA() ? [] : [{ value: "", label: r.desc || "" }])] });
    hbar($("#ch-broker"), lastFocus.by_broker || [], { label: (r) => brokerName(r.name, r.name_en), sub: (r) => t(`申告 ${r.declarations}件`, `${r.declarations} declarations`), value: (r) => r.lines_approved, fmt: (v) => t(`${fmtInt(v)}行`, `${fmtInt(v)} lines`),
      tipTitle: (r) => t(`通関士 ${r.name}`, `Broker ${brokerName(r.name, r.name_en)}`), tipRows: (r) => [{ value: fmtInt(r.lines_approved), label: t("承認した行", "lines approved"), color: css("--series-1") }, { value: fmtInt(r.declarations), label: t("申告", "declarations") }] });
    tableView($("#tb-month"), [[t("月", "Month")], [t("申告", "Declarations"), 1], [t("課税価格", "Taxable"), 1], [t("インボイス外の加算", "Added outside invoice"), 1], [t("質問なしで通過", "Passed without a question"), 1]],
      lastContext.by_month.map((r) => [monthLong(r.month), fmtInt(r.declarations), fmtYen(r.taxable_jpy), fmtYen(r.addon_jpy), fmtPct(r.auto_rate)]));
    tableView($("#tb-rate"), [[t("月", "Month")], [t("質問なしで通過", "Passed without a question"), 1], [t("質問", "Questions"), 1]], lastContext.by_month.map((r) => [monthLong(r.month), fmtPct(r.auto_rate), fmtInt(r.questions)]));
  }

  let seq = 0;
  async function load() {
    const my = ++seq;
    state.animate = true;
    $("#frame").classList.add("loading");
    const ctxF = baseFilters();
    const focF = { ...ctxF, month: state.month };
    try {
      const [ctx, foc, list] = await Promise.all([api("summary", ctxF), state.month ? api("summary", focF) : null, api("history", { ...focF, status: state.status, q: state.q })]);
      if (my !== seq) return;
      lastContext = ctx; lastFocus = foc || ctx;
      state.items = list.items || [];
      $("#period-label").textContent = periodLabel();
      setKpis(lastFocus.kpis || {});
      renderCharts();
      renderTable();
      updateExports();
    } catch (e) {
      if (my !== seq) return;
      if (!state.mock) { state.mock = true; MOCK = MOCK || buildMock(); setSource(); return load(); }
      toast(t("履歴を読み込めませんでした", "Could not load the history"));
    } finally {
      if (my === seq) $("#frame").classList.remove("loading");
      icons();
    }
  }

  /* ---------------- exports and report ---------------- */
  function exportFilters() { return { year: state.year, quarter: state.quarter, month: state.month, importer_id: state.importer, status: state.status, q: state.q, lang: JA() ? "ja" : "en" }; }
  function updateExports() {
    for (const [id, fmt] of [["#x-csv", "csv"], ["#x-lines", "lines"], ["#x-json", "json"]]) {
      const a = $(id);
      a.href = state.mock ? "#" : `/api/history/export?${qs(exportFilters(), { format: fmt })}`;
      a.dataset.fmt = fmt;
    }
  }
  function mockDownload(fmt) {
    const items = sortedItems(), label = (lastFocus?.period?.label || String(state.year)).replace(" ", "-");
    let body, type, ext;
    if (fmt === "json") { body = JSON.stringify({ period: lastFocus?.period, kpis: lastFocus?.kpis, items }, null, 1); type = "application/json"; ext = "json"; }
    else {
      const cols = fmt === "lines" ? ["decl_id", "received_at", "importer", "invoice_no", "chapter", "value_jpy", "broker"] : ["decl_id", "received_at", "importer", "supplier_name", "invoice_no", "currency", "goods_value_jpy", "addon_jpy", "taxable_jpy", "lines", "green", "asked", "broker", "status"];
      const base = items.map((it) => ({ ...it, importer: importerName(it), broker: it.broker ? brokerName(it.broker, it.broker_en) : "" }));
      const rows = fmt === "lines" ? base.flatMap((it) => Object.entries(it.chapters || {}).map(([c, v]) => ({ ...it, chapter: c, value_jpy: v }))) : base;
      const esc = (v) => { v = v == null ? "" : String(v); return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v; };
      body = "﻿" + [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\r\n"); type = "text/csv"; ext = "csv";
    }
    const a = h("a", { href: URL.createObjectURL(new Blob([body], { type })), download: `jizen_${label}${fmt === "lines" ? "_lines" : ""}.${ext}` });
    document.body.append(a); a.click(); a.remove();
    toast(t("デモデータを書き出しました", "Exported (demo data)"));
  }
  function buildReport() {
    const rep = $("#print-report"), k = lastFocus?.kpis || {};
    const impObj = state.importers.find((i) => i.id === state.importer);
    const imp = impObj ? t(impObj.name_ja, impObj.name_en) : t("全輸入者", "All importers");
    const statusTxt = { all: t("すべて", "all"), confirmed: t("確定", "confirmed"), draft: t("下書き", "draft") }[state.status];
    const table = (head, rows) => h("table", {}, h("thead", {}, h("tr", {}, head.map(([label, n]) => h("th", { class: n ? "num" : null, text: label })))), h("tbody", {}, rows.map((row) => h("tr", {}, row.map((c, i) => h("td", { class: head[i][1] ? "num" : null, text: c }))))));
    rep.replaceChildren(
      h("h1", { text: t(`輸入申告 事前チェック報告 · ${periodLabel()}`, `Import declarations: pre-audit report · ${periodLabel()}`) }),
      h("p", { class: "meta", text: t(`Jizen · ${imp} · 状態: ${statusTxt} · 作成 ${new Date().toLocaleString("ja-JP")}${state.mock ? " · デモデータ" : ""}`,
                                     `Jizen · ${imp} · status: ${statusTxt} · created ${new Date().toLocaleString("en-GB")}${state.mock ? " · demo data" : ""}`) }),
      h("div", { class: "kgrid" }, [[t("申告", "Declarations"), fmtInt(k.declarations)], [t("課税価格", "Taxable value"), fmtYen(k.taxable_jpy)], [t("インボイス外の支払いを指摘", "Outside-invoice payments caught"), fmtYen(k.outside_invoice_flagged_jpy)],
        [t("うち課税価格に加算", "Added to the taxable value"), fmtYen(k.addon_jpy)], [t("質問なしで通過", "Passed without a question"), fmtPct(k.auto_rate)], [t("質問", "Questions asked"), fmtInt(k.questions)]].map(([a, b]) => h("div", {}, a, h("b", { text: b })))),
      h("h2", { text: t("月別", "By month") }),
      table([[t("月", "Month")], [t("申告", "Declarations"), 1], [t("課税価格", "Taxable"), 1], [t("加算", "Added"), 1], [t("質問なしで通過", "Passed without a question"), 1]], (lastContext?.by_month || []).map((x) => [monthLong(x.month), fmtInt(x.declarations), fmtYen(x.taxable_jpy), fmtYen(x.addon_jpy), fmtPct(x.auto_rate)])),
      h("h2", { text: t("輸入者別", "By importer") }),
      table([[t("輸入者", "Importer")], [t("申告", "Declarations"), 1], [t("課税価格", "Taxable"), 1], [t("加算", "Added"), 1]], (lastFocus?.by_importer || []).map((x) => [t(x.name_ja, x.name_en), fmtInt(x.declarations), fmtYen(x.taxable_jpy), fmtYen(x.addon_jpy)])),
      h("h2", { text: t("HS類別", "By HS chapter") }),
      table([[t("類", "Chapter")], [t("品目", "Description")], [t("行", "Lines"), 1], [t("商品価格", "Goods value"), 1]], (lastFocus?.by_chapter || []).map((x) => [x.chapter, chapterDesc(x), fmtInt(x.lines), fmtYen(x.value_jpy)])),
      h("h2", { text: t(`申告一覧 (${state.items.length}件)`, `Declarations (${state.items.length})`) }),
      table([[t("日時", "Date")], [t("輸入者", "Importer")], [t("インボイス", "Invoice")], [t("行", "Lines"), 1], [t("課税価格", "Taxable"), 1], [t("インボイス外", "Outside invoice"), 1], [t("通関士", "Broker")], [t("状態", "Status")]],
        sortedItems().map((it) => [it.received_at.slice(0, 16).replace("T", " "), importerName(it), it.invoice_no || "", fmtInt(it.lines), fmtYen(it.taxable_jpy), fmtYen(it.outside_invoice_flagged_jpy), brokerName(it.broker, it.broker_en), it.status === "confirmed" ? t("確定", "Confirmed") : t("下書き", "Draft")])));
  }

  /* ---------------- controls ---------------- */
  function setMonth(m) { state.month = state.month === m ? "" : m; state.page = 0; syncMonthChip(); load(); }
  function syncMonthChip() {
    $("#month-chip-wrap").hidden = !state.month;
    if (state.month) $("#month-chip-text").textContent = t(MONTHS_JA[state.month - 1], MONTHS_EN[state.month - 1]);
  }
  function seg(groupSel, attr, onPick) {
    $$(`${groupSel} button`).forEach((b) => b.addEventListener("click", () => {
      $$(`${groupSel} button`).forEach((x) => x.setAttribute("aria-checked", String(x === b)));
      onPick(b.dataset[attr]);
    }));
  }
  function toast(msg) { const el = $("#toast"); el.textContent = msg; el.hidden = false; clearTimeout(toast._t); toast._t = setTimeout(() => { el.hidden = true; }, 2600); }
  function setSource() {
    const n = $("#source-note");
    n.className = "source " + (state.mock ? "mock" : "live");
    n.replaceChildren(icon(state.mock ? "flask-conical" : "database"),
      h("span", { text: state.mock ? t("デモデータ(合成)", "Demo data (synthetic)") : t("Neo4j に保存された申告", "Declarations stored in Neo4j") }));
    icons();
  }
  // everything that is written by script, in the current language
  function paintChrome() {
    document.title = t("申告履歴 · Jizen", "Declaration history · Jizen");
    $("#f-q").placeholder = t("インボイス番号・仕入先・品名", "Invoice no., supplier or item");
    const ySel = $("#f-year");
    $$("option", ySel).forEach((o) => { o.textContent = t(`${o.value}年`, o.value); });
    const iSel = $("#f-importer"), cur = state.importer;
    iSel.replaceChildren(h("option", { value: "", text: t("全輸入者", "All importers") }),
      ...state.importers.map((i) => h("option", { value: i.id, text: `${t(shortName(i.name_ja), i.name_en)} (${i.code || i.id})` })));
    iSel.value = cur;
    $("#period-label").textContent = periodLabel();
    $("#lang-toggle").setAttribute("aria-pressed", String(JA()));
    $("#lang-toggle").setAttribute("aria-label", t("Switch to English", "日本語に切り替え"));
    syncMonthChip();
    setSource();
  }
  function setLang(lang) {
    document.documentElement.lang = lang;
    try { localStorage.setItem("jizen-lang", lang); } catch (e) { /* private mode */ }
    paintChrome();
    if (lastContext) {
      const a = state.animate; state.animate = false;
      setKpis(lastFocus.kpis || {}); renderCharts(); renderTable(); updateExports();
      state.animate = a;
    }
    icons();
  }

  async function init() {
    if (state.mock) MOCK = buildMock();
    // years: this year and the two before
    const y0 = new Date().getFullYear();
    state.year = +(params.get("year") || y0);
    $("#f-year").replaceChildren(...[y0, y0 - 1, y0 - 2].map((y) => h("option", { value: y, text: String(y), selected: y === state.year })));
    try { state.importers = state.mock ? MOCK_IMPORTERS : await getJSON("/api/importers"); } catch (e) { state.importers = MOCK_IMPORTERS; }
    paintChrome();
    $("#lang-toggle").addEventListener("click", () => setLang(JA() ? "en" : "ja"));
    $("#f-year").addEventListener("change", (e) => { state.year = +e.target.value; state.month = ""; state.page = 0; syncMonthChip(); load(); });
    seg("#f-quarter", "q", (q) => { state.quarter = q; state.month = ""; state.page = 0; syncMonthChip(); load(); });
    seg("#f-status", "s", (st) => { state.status = st; state.page = 0; load(); });
    $("#f-importer").addEventListener("change", (e) => { state.importer = e.target.value; state.page = 0; load(); });
    let qt; $("#f-q").addEventListener("input", (e) => { clearTimeout(qt); qt = setTimeout(() => { state.q = e.target.value.trim(); state.page = 0; load(); }, 250); });
    $("#month-chip").addEventListener("click", () => setMonth(state.month));
    $$("#decl-table th[data-sort] button").forEach((b) => b.addEventListener("click", () => {
      const key = b.parentElement.dataset.sort;
      state.sort = { key, dir: state.sort.key === key ? -state.sort.dir : (["received_at", "taxable_jpy", "outside_invoice_flagged_jpy", "lines", "auto_ratio"].includes(key) ? -1 : 1) };
      state.page = 0; renderTable();
    }));
    $("#pg-prev").addEventListener("click", () => { state.page--; renderTable(); });
    $("#pg-next").addEventListener("click", () => { state.page++; renderTable(); });
    $$("[data-table-toggle]").forEach((b) => b.addEventListener("click", () => {
      const on = b.getAttribute("aria-pressed") !== "true"; b.setAttribute("aria-pressed", String(on));
      const which = b.dataset.tableToggle; $(`#tb-${which}`).hidden = !on; $(`#ch-${which}`).hidden = on;
    }));
    for (const id of ["#x-csv", "#x-lines", "#x-json"]) $(id).addEventListener("click", (e) => { if (state.mock) { e.preventDefault(); mockDownload($(id).dataset.fmt); } });
    $("#x-print").addEventListener("click", () => { buildReport(); window.print(); });
    // step 2 is the obvious next move: the jump link scrolls to the export buttons and nudges them
    $(".jump").addEventListener("click", (e) => {
      e.preventDefault();
      $("#t-decl").scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "start" });
      const ex = $(".export"); ex.classList.remove("pulse"); void ex.offsetWidth; ex.classList.add("pulse");
    });
    let rt; new ResizeObserver(() => { clearTimeout(rt); rt = setTimeout(() => { const a = state.animate; state.animate = false; renderCharts(); state.animate = a; }, 120); }).observe($(".grid"));
    icons();
    await load();
  }
  init();
})();
