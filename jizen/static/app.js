/* Jizen review app. Vanilla JS; talks to the API in jizen/SPEC.md. ?mock=1 uses static/mock_declaration.json. */
"use strict";

const MOCK = new URLSearchParams(location.search).has("mock");
const POLL_MS = 3000;

const state = {
  list: [],              // summaries
  known: new Set(),      // decl ids seen so far
  firstPoll: true,
  current: null,         // full Declaration
  confirmedIds: new Set(),
  choices: {},           // idx -> hs6
  flagAns: {},           // flag id -> answer id
  searchOpen: {},        // idx -> bool
  searchResults: {},     // idx -> [Candidate]
  extraCands: {},        // hs6 -> Candidate (from search results)
  result: null,          // ConfirmResult for current
  importers: [],
  view: "review",
  graphImporter: null,
  network: null,
  highlight: new Set(),  // desc labels learned this session
  mock: null,
  mockResults: {},
  arrived: new Set(),    // inbox items to slide in once
  countries: [],         // GET /api/countries profiles
  country: null,         // selected country code, remembered in localStorage
  animateNext: false,    // stagger + count-up on the next render only (a declaration was just opened)
};
const REDUCE = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

const $ = (sel) => document.querySelector(sel);
// ---------- language: English by default; Japanese after the toggle (localStorage 'jizen-lang', shared with the home page) ----------
const JA = () => document.documentElement.lang === "ja";
const BROKER_EN = { "田中": "Tanaka", "佐藤": "Sato", "鈴木": "Suzuki", "山田": "Yamada", "高橋": "Takahashi" };
const enNames = (t) => (typeof t === "string" ? t.replace(/田中|佐藤|鈴木|山田|高橋/g, (m) => BROKER_EN[m]) : t);
const L = (en, ja) => (JA() ? (ja ?? en) : enNames(en));
const BROKER_JA = Object.fromEntries(Object.entries(BROKER_EN).map(([j, e]) => [e.toLowerCase(), j]));
function brokerName(n, en) { if (!n) return ""; return JA() ? n : (en || BROKER_EN[n] || n); }
function brokerToStore(n) { const v = String(n || "").trim(); return BROKER_JA[v.toLowerCase()] || v; }
function shortEn(name) { return String(name || "").replace(/,?\s*(Co\.,?\s*Ltd\.?|Inc\.?|LLC|Ltd\.?|JSC)$/i, "").trim(); }
function impName(imp) { if (!imp) return ""; return JA() ? shortJa(imp.name_ja) : shortEn(imp.name_en || imp.name_ja); }
function applyLang() {
  document.querySelectorAll("[data-title-en]").forEach((e) => { e.title = L(e.dataset.titleEn, e.dataset.titleJa); });
  document.querySelectorAll("[data-aria-en]").forEach((e) => { e.setAttribute("aria-label", L(e.dataset.ariaEn, e.dataset.ariaJa)); });
  document.querySelectorAll("option[data-en]").forEach((o) => { o.textContent = L(o.dataset.en, o.dataset.ja); });
  document.title = L("Jizen — check an import declaration before customs does", "事前 Jizen — 申告前チェック");
  const b = $("#broker");
  if (b) { const v = brokerToStore(b.value); b.value = brokerName(v); }
}
const ic = (name) => `<i data-lucide="${name}"></i>`;
function icons() { if (window.lucide && lucide.createIcons) { try { lucide.createIcons(); } catch (e) { /* icons are decoration */ } } }
function countUp(root) {
  root.querySelectorAll("[data-count]").forEach((el) => {
    const target = Number(el.dataset.count);
    if (!isFinite(target)) return;
    if (REDUCE) { el.textContent = fmtYen(target); return; }
    const t0 = performance.now(), dur = 900;
    el.textContent = fmtYen(0);
    const step = (t) => {
      if (!el.isConnected) return;
      const p = Math.min(1, (t - t0) / dur);
      el.textContent = fmtYen(target * (1 - Math.pow(1 - p, 3)));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
}

// ---------- formatting ----------
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmtHS(code) {
  if (!code) return "";
  const c = String(code).replace(/\D/g, "");
  if (c.length === 2) return "Ch." + c;
  if (c.length === 4) return c;
  if (c.length >= 6) return c.slice(0, 4) + "." + c.slice(4, 6);
  return c;
}
function fmtMoney(n, cur) {
  if (n === null || n === undefined) return "—";
  const s = Number(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return cur ? `${s} ${esc(cur)}` : s;
}
function fmtNum(n) {
  if (n === null || n === undefined) return "—";
  return Number(n).toLocaleString("en-US", { maximumFractionDigits: 3 });
}
function fmtYen(n) {
  if (n === null || n === undefined) return "—";
  return "¥" + Math.round(n).toLocaleString("ja-JP");
}
function mmdd(d) {
  if (!d) return "";
  const m = String(d).match(/\d{4}-(\d{2})-(\d{2})/);
  return m ? `${m[1]}/${m[2]}` : String(d);
}
function hhmm(iso) {
  const d = new Date(iso);
  if (isNaN(d)) return "";
  return d.toLocaleTimeString("ja-JP", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Tokyo" });
}
function shortJa(name) {
  return String(name || "").replace(/株式会社|有限会社|合同会社/g, "").trim();
}
const STATUS_LABEL = {
  green: ["OK", "OK"],
  amber: ["要確認", "Question"],
  red: ["要対応", "Needs a code"],
};
const STEP_LABEL = {
  precedent: ["この輸入者の承認済み", "Approved before for this importer"],
  printed: ["仕入先の記載", "Printed by the supplier"],
  other_importer: ["他の顧客の承認", "Approved for another client"],
  vector: ["AIの候補", "AI suggestion"],
  manual: ["検索", "Search result"],
};
const lab = (pair) => L(pair[1], pair[0]);

// ---------- toasts / overlay ----------
const TOAST_ICON = { learn: "git-branch-plus", warn: "triangle-alert", err: "octagon-alert", info: "inbox", "": "circle-check" };
function toast(ja, en, kind = "", ms = 7000) {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.innerHTML = `${ic(TOAST_ICON[kind] || "info")}<div>${esc(L(en || ja, ja))}</div>`;
  $("#toasts").appendChild(el);
  icons();
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 380); }, ms);
}
let overlayTimer = null;
function showOverlay(html, wide = false) {
  $("#overlay-card").innerHTML = html;
  $("#overlay-card").classList.toggle("wide", wide);
  $("#overlay").hidden = false;
  icons();
}
function hideOverlay() {
  $("#overlay").hidden = true;
  if (overlayTimer) { clearInterval(overlayTimer); overlayTimer = null; }
}
// Live "behind the scenes" panel while the two readers, the graph and the checks run (trace.js).
let liveTrace = null;
function scanOverlay(traceId, imageUrl) {
  showOverlay(`<div id="live-trace"></div>
    <div class="foot en">${ic("info")}${L("The review opens by itself when this finishes", "終わると審査画面に切り替わります")}</div>`, true);
  liveTrace = window.JizenTrace ? JizenTrace.live($("#live-trace"), traceId, {
    image: imageUrl, title_ja: "読み取り中… 2つのAIが別々に読んでいます", title_en: "Reading: two AIs read it independently, then the graph and the code check it",
  }) : null;
}
async function showTrace(declId) {
  const r = await api("GET", `/api/declarations/${encodeURIComponent(declId)}/trace`);
  if (!r.ok) { toast("この申告の処理記録はありません (サーバー再起動前の申告)", "No record for this declaration (it was made before a restart)", "warn"); return; }
  showOverlay(`<div id="done-trace"></div><div class="foot"><button class="btn" type="button" data-action="close-overlay">${ic("x")}${L("Close", "閉じる")}</button></div>`, true);
  JizenTrace.show($("#done-trace"), r.data, { image: `/api/declarations/${encodeURIComponent(declId)}/image`,
    title_ja: "この申告の処理の記録", title_en: "How this declaration was read and checked" });
}
function readingOverlay() {
  const t0 = Date.now();
  showOverlay(`<div class="spinner"></div>
    <h3>${L("Reading… two AIs read it independently", "読み取り中… 2つのAIが別々に読んでいます")}</h3>
    <div class="secs" id="secs">0 s</div>`);
  overlayTimer = setInterval(() => {
    const s = $("#secs");
    if (s) s.textContent = Math.floor((Date.now() - t0) / 1000) + " s";
  }, 250);
}

// ---------- API (real or mock) ----------
async function api(method, path, body, isForm = false) {
  if (MOCK) return mockApi(method, path, body);
  const opts = { method, headers: {} };
  if (body !== undefined) {
    if (isForm) opts.body = body;
    else { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (e) {
    return { ok: false, status: 0, data: { detail: { code: "network", message_ja: "通信エラー", message_en: "Network error" } } };
  }
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  return { ok: res.ok, status: res.status, data };
}
function detailOf(data) {
  const d = data && data.detail;
  if (!d) return { code: "", message_ja: "エラー", message_en: "Error" };
  if (typeof d === "string") return { code: "", message_ja: d, message_en: d };
  if (Array.isArray(d)) return { code: "validation", message_ja: "入力エラー", message_en: JSON.stringify(d) };
  return d;
}

// ---------- mock backend ----------
async function loadMock() {
  if (state.mock) return state.mock;
  const r = await fetch("/static/mock_declaration.json");
  state.mock = await r.json();
  return state.mock;
}
function mockSummary(d) {
  const counts = { green: 0, amber: 0, red: 0 };
  d.lines.forEach((l) => counts[l.status]++);
  return {
    decl_id: d.decl_id, importer: d.importer, supplier_name: d.supplier ? d.supplier.name : null,
    invoice_no: d.invoice_no, received_at: d.received_at, counts, flags: d.flags.length,
    confirmed: !!state.mockResults[d.decl_id],
  };
}
function mockGraph(importerId) {
  const g = state.mock.graph;
  const out = new Map();
  g.edges.forEach((e) => { if (!out.has(e.from)) out.set(e.from, []); out.get(e.from).push(e); });
  const keep = new Set(["imp:" + importerId]);
  const queue = ["imp:" + importerId];
  while (queue.length) {
    const n = queue.shift();
    (out.get(n) || []).forEach((e) => { if (!keep.has(e.to)) { keep.add(e.to); queue.push(e.to); } });
  }
  return {
    nodes: g.nodes.filter((n) => keep.has(n.id)),
    edges: g.edges.filter((e) => keep.has(e.from) && keep.has(e.to)),
  };
}
async function mockApi(method, path, body) {
  const m = await loadMock();
  await new Promise((r) => setTimeout(r, 120));
  const ok = (data, status = 200) => ({ ok: true, status, data });
  if (path === "/api/health") return ok({ ok: true, graph: "mock", llm: "mock" });
  if (path === "/api/importers") return ok(m.importers);
  if (path === "/api/declarations" && method === "GET") return ok(m.declarations.map(mockSummary));
  if (path === "/api/declarations/image") {
    await new Promise((r) => setTimeout(r, 1500));
    return ok(m.declarations[m.declarations.length - 1], 201);
  }
  let mm = path.match(/^\/api\/declarations\/([^/]+)\/confirm$/);
  if (mm) {
    const d = m.declarations.find((x) => x.decl_id === mm[1]);
    if (state.mockResults[d.decl_id]) return ok({ ...state.mockResults[d.decl_id], already_confirmed: true, learned: [] });
    const learned = [];
    (body.decisions || []).forEach((dec) => {
      const line = d.lines.find((l) => l.idx === dec.idx);
      learned.push({ desc: line.aligned.desc, hs: dec.hs, importer: d.importer.id, approved_by: body.broker, n: 1 });
      const did = "desc:" + d.importer.id + ":" + line.aligned.desc;
      if (!m.graph.nodes.find((n) => n.id === did)) {
        m.graph.nodes.push({ id: did, label: line.aligned.desc, group: "desc", title: "learned" });
        m.graph.edges.push({ from: "imp:" + d.importer.id, to: did, label: "" });
      }
      const hid = "hs:" + dec.hs;
      if (!m.graph.nodes.find((n) => n.id === hid)) m.graph.nodes.push({ id: hid, label: fmtHS(dec.hs), group: "hs6", title: "" });
      m.graph.edges.push({ from: did, to: hid, label: `n=1 · ${body.broker} · 12/12` });
    });
    const rows = ["line,description,hs,qty,amount,currency,value_jpy"].concat(d.lines.map((l) => {
      const dec = (body.decisions || []).find((x) => x.idx === l.idx);
      const hs = dec ? dec.hs : (l.candidates[0] || {}).hs;
      return [l.idx + 1, `"${l.aligned.desc}"`, fmtHS(hs), l.aligned.qty, l.aligned.amount, d.currency, l.value_jpy].join(",");
    }));
    const flagTxt = (body.flags || []).map((f) => `- ${f.id}: ${f.answer}`).join("\n");
    const res = {
      decl_id: d.decl_id, learned, csv: rows.join("\n") + "\n",
      report_ja: `事前チェック報告 (モック)\n輸入者: ${d.importer.name_ja}\nインボイス: ${d.invoice_no}\n承認: ${body.broker}\n確認事項:\n${flagTxt}`,
      report_en: `Pre-audit report (mock)\nImporter: ${d.importer.name_en}\nInvoice: ${d.invoice_no}\nApproved by: ${body.broker}\nChecks:\n${flagTxt}`,
      already_confirmed: false,
    };
    state.mockResults[d.decl_id] = res;
    return ok(res);
  }
  mm = path.match(/^\/api\/declarations\/([^/]+)$/);
  if (mm) {
    const d = m.declarations.find((x) => x.decl_id === mm[1]);
    return d ? ok(d) : { ok: false, status: 404, data: { detail: "not found" } };
  }
  mm = path.match(/^\/api\/hs\/search\?q=(.*)$/);
  if (mm) {
    const q = decodeURIComponent(mm[1]).toLowerCase();
    const pool = new Map();
    m.declarations.forEach((d) => d.lines.forEach((l) => l.candidates.forEach((c) => pool.set(c.hs, c))));
    const res = [...pool.values()].filter((c) => c.desc.toLowerCase().includes(q) || c.hs.startsWith(q.replace(/\D/g, "") || "x"))
      .map((c) => ({ ...c, step: "manual", reason: "", approved_by: null, n: 0 }));
    return ok(res.slice(0, 8));
  }
  mm = path.match(/^\/api\/graph\/([^/]+)$/);
  if (mm) return ok(mockGraph(mm[1]));
  return { ok: false, status: 404, data: { detail: "mock: no route " + path } };
}
function mockInvoiceImage(d) {
  const W = 820, rowH = 46;
  const rows = d.lines.map((l, i) => {
    const a = l.aligned, y = 330 + i * rowH;
    const hand = a.handwritten;
    const font = hand ? `font-family="Segoe Script, 'Comic Sans MS', cursive" fill="#1d3fa8" font-size="20"` : `font-family="Arial" font-size="15"`;
    return `<g ${font}>
      <text x="40" y="${y}">${esc(a.desc)}</text>
      <text x="400" y="${y}">${esc(fmtNum(a.qty))} ${esc(a.unit || "")}</text>
      <text x="520" y="${y}">${esc(fmtMoney(a.unit_price))}</text>
      <text x="630" y="${y}">${esc(fmtMoney(a.amount))}</text>
      ${a.hs ? `<text x="740" y="${y}" font-size="13" font-family="Arial" fill="#111">${esc(fmtHS(a.hs))}</text>` : ""}
    </g><line x1="30" x2="${W - 30}" y1="${y + 14}" y2="${y + 14}" stroke="#ccc"/>`;
  }).join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="1060" viewBox="0 0 ${W} 1060">
    <rect width="100%" height="100%" fill="#fffef8"/>
    <text x="40" y="70" font-family="Arial" font-size="30" font-weight="bold">COMMERCIAL INVOICE</text>
    <text x="40" y="110" font-family="Arial" font-size="16">${esc(d.supplier ? d.supplier.name : "")}</text>
    <text x="520" y="70" font-family="Arial" font-size="15">Invoice No. ${esc(d.invoice_no || "")}</text>
    <text x="520" y="95" font-family="Arial" font-size="15">${esc(d.incoterms || "")} · ${esc(d.currency || "")}</text>
    <rect x="40" y="140" width="360" height="90" fill="none" stroke="#333"/>
    <text x="52" y="165" font-family="Arial" font-size="13">Consignee / 輸入者</text>
    <text x="52" y="192" font-family="Arial" font-size="16">${esc(d.importer.name_en)}</text>
    <text x="52" y="217" font-family="Arial" font-size="15">Code / 輸入者コード: ${esc(d.importer.code)}</text>
    <g font-family="Arial" font-size="13" font-weight="bold">
      <text x="40" y="290">Description</text><text x="400" y="290">Qty</text><text x="520" y="290">Unit price</text>
      <text x="630" y="290">Amount</text><text x="740" y="290">HS</text></g>
    <line x1="30" x2="${W - 30}" y1="300" y2="300" stroke="#333" stroke-width="2"/>
    ${rows}
    <text x="40" y="1020" font-family="Arial" font-size="12" fill="#999">MOCK IMAGE — ?mock=1</text>
  </svg>`;
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
}

// ---------- country (GET /api/countries; sent as `country` on upload) ----------
const COUNTRY_KEY = "jizen.country";
function profileOf(code) {
  return state.countries.find((c) => c.code === code) || null;
}
async function loadCountries() {
  if (MOCK) return;
  const r = await api("GET", "/api/countries");
  if (!r.ok || !r.data || !Array.isArray(r.data.countries)) return;
  state.countries = r.data.countries;
  let saved = null;
  try { saved = localStorage.getItem(COUNTRY_KEY); } catch (e) { saved = null; }
  state.country = profileOf(saved) ? saved : (r.data.default || (state.countries[0] || {}).code);
  const sel = $("#country");
  sel.innerHTML = state.countries.map((c) => `<option value="${esc(c.code)}" title="${esc(c.name_en)} · ${esc(c.basis)} · ${esc(c.filing)}" data-en="${esc(c.code)} · ${esc(c.name_en)} (${esc(c.basis)})" data-ja="${esc(c.code)} · ${esc(c.name_ja)} (${esc(c.basis)})">${esc(L(`${c.code} · ${c.name_en} (${c.basis})`, `${c.code} · ${c.name_ja} (${c.basis})`))}</option>`).join("");
  sel.value = state.country;
  $("#country-box").hidden = false;
}
function countryChip(d) {
  const p = profileOf(d.country || state.country);
  if (!p) return "";
  const basis = d.valuation_basis || p.basis;
  return `<span class="country-chip" title="${esc(L(p.authority_en, p.authority_ja) || "")} · ${esc(L(p.note_en, p.note_ja) || "")}">${ic("globe")}<b>${esc(L(p.name_en, p.name_ja))}</b>
    <span class="sep">·</span>${esc(basis)}<span class="sep">·</span>${esc(p.filing)}${p.verified === false ? `<span class="unv" title="${L("Profile not yet verified", "未検証のプロファイル")}">${ic("circle-alert")}</span>` : ""}</span>`;
}
function nationalHtml(d) {
  const p = profileOf(d.country || state.country);
  if (!p || !p.code_name_ja) return "";
  return `<div class="natl">${ic("hash")}<span>${esc(L(p.code_name_en, p.code_name_ja))}: ${L("to confirm", "要確認")}</span></div>`;
}

// ---------- start a check: sample tiles, upload a file, or the phone ----------
function sampleParts(s) {
  const title = L(s.title_en, s.title_ja) || s.id;
  const m = title.match(/^\s*(\d+)[.．、]?\s*(.*)$/);
  const rest = m ? m[2] : title;
  const cut = rest.split(/[:：]\s*/);
  return { n: m ? m[1] : "", who: cut.length > 1 ? cut[0] : "", what: cut.length > 1 ? cut.slice(1).join(": ") : rest };
}
function startPanelHtml() {
  const tiles = (state.samples || []).map((s) => {
    const p = sampleParts(s);
    return `<button class="sample-tile" type="button" data-action="run-sample" data-sample="${esc(s.id)}">
      ${s.thumb ? `<img src="${esc(s.thumb)}" alt="" loading="lazy">` : ""}
      <span><b>${p.n ? `<i class="sn">${esc(p.n)}</i>` : ""}${esc(p.who)}</b><small>${esc(p.what)}</small></span>
      <span class="go">${ic("play")}${L("Run", "実行")}</span></button>`;
  }).join("");
  return `<div class="start">
    <h3>${ic("sparkles")}${L("Start a check", "チェックを始める")}</h3>
    <p class="start-lead">${L("Pick a sample invoice to see Jizen read and check it in about 10 seconds, or use your own.", "サンプルを選ぶと約10秒で読み取りとチェックを確認できます。自分のインボイスでも試せます。")}</p>
    ${tiles ? `<div class="sample-grid">${tiles}</div>` : ""}
    <div class="start-other">
      <label class="start-card" for="laptop-file">${ic("upload")}<span><b>${L("Upload an invoice image", "画像をアップロード")}</b><small>${L("JPEG, PNG or HEIC from this computer", "このPCのJPEG・PNG・HEIC")}</small></span></label>
      <a class="start-card" href="/upload" target="_blank" rel="noopener">${ic("smartphone")}<span><b>${L("Use your phone", "スマホで撮影")}</b><small>${L("Scan the QR code in the inbox, or open /upload", "受信欄のQRを読むか /upload を開く")}</small></span></a>
    </div>
  </div>`;
}
function renderStartInline() {
  const el = $("#start-inline");
  if (el) { el.innerHTML = state.samples && state.samples.length ? startPanelHtml() : ""; icons(); }
}

// ---------- inbox ----------
function renderInbox() {
  const ul = $("#inbox-list");
  if (!state.list.length) {
    ul.innerHTML = `<li class="empty">${L("No declarations yet. Try a sample above, or use your phone.", "申告はまだありません")}</li>`;
    return;
  }
  $("#inbox-count").textContent = state.list.length ? String(state.list.length) : "";
  ul.innerHTML = state.list.map((s) => {
    const c = s.counts || {};
    const active = state.current && state.current.decl_id === s.decl_id ? " active" : "";
    const arrive = state.arrived.has(s.decl_id) ? " arrive" : "";
    const confirmed = s.confirmed || state.confirmedIds.has(s.decl_id);
    return `<li class="inbox-item${active}${arrive}" data-id="${esc(s.decl_id)}">
      <div class="who">${esc(impName(s.importer))}<span class="time">${esc(hhmm(s.received_at))}</span></div>
      <div class="meta">${esc(s.invoice_no || "—")} · ${esc(s.supplier_name || "")}</div>
      <div class="chips">
        ${c.green ? `<span class="mini green">${ic("circle-check")}${c.green}</span>` : ""}
        ${c.amber ? `<span class="mini amber">${ic("circle-help")}${c.amber}</span>` : ""}
        ${c.red ? `<span class="mini red">${ic("octagon-alert")}${c.red}</span>` : ""}
        ${s.flags ? `<span class="mini flag">${ic("file-search")}${s.flags}</span>` : ""}
        ${confirmed ? `<span class="mini done">${ic("lock")}${L("Confirmed", "確定")}</span>` : ""}
      </div>
    </li>`;
  }).join("");
  state.arrived.clear();  // slide in once
  icons();
}
async function pollList() {
  const r = await api("GET", "/api/declarations");
  if (!r.ok || !Array.isArray(r.data)) return;
  state.list = r.data;
  const fresh = r.data.filter((s) => !state.known.has(s.decl_id));
  r.data.forEach((s) => state.known.add(s.decl_id));
  r.data.forEach((s) => { if (s.confirmed) state.confirmedIds.add(s.decl_id); });
  if (state.firstPoll) {
    state.firstPoll = false;
    const want = decodeURIComponent(location.hash.slice(1));
    if (!state.current) {
      // a hash may name a past declaration (from /dashboard) that is not in today's inbox
      const ok = want ? await openDecl(want, true) : false;
      if (!ok && r.data[0]) await openDecl(r.data[0].decl_id);
    }
  } else if (fresh.length) {
    fresh.forEach((s) => state.arrived.add(s.decl_id));
    const newest = fresh[0];
    toast(`新しい申告: ${shortJa(newest.importer.name_ja)} ${newest.invoice_no || ""}`, `New declaration: ${shortEn(newest.importer.name_en)} ${newest.invoice_no || ""}`, "info", 4000);
    await openDecl(newest.decl_id);
  }
  renderInbox();
}

// ---------- review ----------
async function openDecl(id, quiet = false) {
  const r = await api("GET", "/api/declarations/" + encodeURIComponent(id));
  if (!r.ok) { if (!quiet) toast("申告を開けません", "Could not open declaration", "err"); return false; }
  setCurrent(r.data);
  return true;
}
function setCurrent(decl) {
  state.current = decl;
  state.choices = {};
  state.flagAns = {};
  state.searchOpen = {};
  state.searchResults = {};
  state.result = null;
  state.known.add(decl.decl_id);
  history.replaceState(null, "", location.pathname + location.search + "#" + encodeURIComponent(decl.decl_id));
  if (decl.history_status === "confirmed") state.confirmedIds.add(decl.decl_id);
  state.animateNext = true;
  const img = $("#invoice-img");
  $("#imgpane").classList.remove("zoomed", "noimg");
  img.onerror = () => $("#imgpane").classList.add("noimg");
  img.onload = () => $("#imgpane").classList.remove("noimg");
  img.src = MOCK ? mockInvoiceImage(decl) : `/api/declarations/${encodeURIComponent(decl.decl_id)}/image`;
  $("#review-empty").hidden = true;
  $("#review").hidden = false;
  $("#confirmbar").hidden = false;
  $("#detail").scrollTop = 0;
  renderReview();
  renderInbox();
  if (state.view === "graph") loadGraph(decl.importer.id);
  else state.graphImporter = decl.importer.id;
}
function topCand(line) {
  return (line.candidates && line.candidates[0]) || null;
}
function candFor(line, hs) {
  return (line.candidates || []).find((c) => c.hs === hs) || state.extraCands[hs] || null;
}
function pathHtml(c) {
  if (!c || !c.path || !c.path.length) return "";
  return c.path.map((p) => `<span title="${esc(p.desc)}">${esc(fmtHS(p.code))}</span>`).join(" › ");
}
function whoHtml(c) {
  if (!c) return "";
  const [ja, en] = STEP_LABEL[c.step] || ["", ""];
  if (c.step === "precedent" || c.step === "other_importer") {
    const other = c.step === "other_importer";
    const who = brokerName(c.approved_by);
    const by = c.approved_by
      ? L(`${other ? "Another client: " : ""}approved by ${who} on ${mmdd(c.approved_at)} · used ${c.n}×`, `${other ? "他の顧客で " : ""}承認 ${who} · ${mmdd(c.approved_at)} · n=${c.n}`)
      : L(en, ja);
    return `<div class="who">${ic(other ? "users" : "badge-check")}<span>${esc(by)}</span></div>`;
  }
  return `<div class="who model">${ic(c.step === "printed" ? "printer" : c.step === "manual" ? "search" : "sparkles")}<span>${esc(L(en, ja))}</span></div>`;
}
function linesNeedingChoice(d) {
  return d.lines.filter((l) => l.status !== "green");
}
function confirmed() {
  const d = state.current;
  return d && (d.history_status === "confirmed" || state.confirmedIds.has(d.decl_id) || (state.result && state.result.decl_id === d.decl_id));
}
const locked = confirmed;  // a confirmed declaration is read-only
function renderReview() {
  const d = state.current;
  if (!d) return;
  const det = $("#detail");
  const keepScroll = det.scrollTop;
  const anim = state.animateNext;
  state.animateNext = false;
  const ro = locked();
  const past = d.history_status === "confirmed" && !(state.result && state.result.decl_id === d.decl_id);
  const sumYen = d.lines.reduce((a, l) => a + (l.value_jpy || 0), 0);
  let i = 0;  // stagger index
  const st = () => `stagger" style="--i:${i++}`;
  const exportBtns = ["csv", "entry", "json"].map((f) => `<a class="btn" href="/api/declarations/${encodeURIComponent(d.decl_id)}/export?format=${f}" download
        title="${f === "csv" ? L("One row per line, opens in Excel", "明細CSV (Excel)") : f === "entry" ? L("Entry CSV for customs broker software", "申告入力用CSV (通関ソフトへ)") : L("Full JSON for other systems", "API形式のJSON (他システム連携)")}">${ic(f === "json" ? "file-json" : f === "entry" ? "file-input" : "file-spreadsheet")}${f === "csv" ? "Excel CSV" : f === "entry" ? L("Entry CSV", "申告入力CSV") : "JSON"}</a>`).join("").replace(/format=entry/g, JA() ? "format=entry" : "format=entry&amp;lang=en");
  let html = `<div class="decl-head ${st()}">
    <span class="imp">${esc(impName(d.importer))}<small>${esc(JA() ? d.importer.name_en : d.importer.code)}${JA() ? " · " + esc(d.importer.code) : ""}</small></span>
    <span class="kv">${L("Supplier", "仕入先")} <b>${esc(d.supplier ? d.supplier.name : L("unknown", "不明"))}</b></span>
    <span class="kv">${L("Invoice", "インボイス")} <b>${esc(d.invoice_no || "—")}</b></span>
    <span class="kv">${L("Terms", "条件")} <b>${esc(d.incoterms || "—")}</b></span>
    <span class="kv">${L("Currency", "通貨")} <b>${esc(d.currency || "—")} @ ¥${esc(d.fx_rate)}</b> <span class="en">(${L("demo rate", "デモレート")})</span></span>
    ${countryChip(d)}
    <span class="total"><span class="yen"${anim ? ` data-count="${sumYen}"` : ""}>${fmtYen(sumYen)}</span><span class="en">${L("goods value", "価格合計")}</span></span>
  </div>
  <div class="decl-tools">
    ${MOCK || past ? "" : `<button class="btn" data-action="show-trace" type="button">${ic("activity")}${L("How it was read", "処理の記録")}</button>`}
    <span class="export">${L("Export", "書き出し")}: ${exportBtns}</span>
  </div>`;
  if (past) html += `<div class="banner locked">${ic("lock")}<span>${L("Confirmed, read-only", "確定済み・閲覧のみ")}${d.received_at ? ` · ${esc(String(d.received_at).slice(0, 10))}` : ""}</span><span class="stamp">${L("DONE", "確定済")}</span></div>`;
  if (d.duplicate) html += `<div class="banner warn">${ic("copy")}<span>${L("This image was already submitted (duplicate).", "同じ画像が既に送信されています (重複)")}</span></div>`;
  if (d.readers_ok < 2) html += `<div class="banner warn">${ic("eye-off")}<span>${L("Only one of the two AI readers succeeded, so no line can be green.", "1つのAIしか読めませんでした。緑にはなりません")}</span></div>`;
  if (ro && !past) html += `<div class="banner ok">${ic("circle-check")}<span>${L("Confirmed", "確定済み")}${state.result && state.result.already_confirmed ? L(" — already confirmed before, nothing new learned", " — 学習は二重に数えません") : ""}</span></div>`;

  // what to do: one sentence and three numbered steps that tick off as the broker answers
  const askLines = linesNeedingChoice(d);
  const doneFlags = d.flags.filter((f) => state.flagAns[f.id]).length;
  const doneLines = askLines.filter((l) => state.choices[l.idx]).length;
  if (!ro) {
    const stepLi = (num, done, en, ja, cnt) => `<li class="${done ? "done" : ""}"><span class="gn">${done ? ic("check") : num}</span><span><b>${L(en, ja)}</b><small>${cnt}</small></span></li>`;
    html += `<div class="guide ${st()}">
      <p class="guide-lead">${ic("compass")}<span>${L("Green lines are already confirmed. Answer each question below, then press Confirm.", "緑の明細は確認済み。下の質問に答えてから「確定」を押してください。")}</span></p>
      <ol class="guide-steps">
        ${stepLi(1, doneFlags === d.flags.length, "Answer the document checks", "書類チェックに回答", d.flags.length ? `${doneFlags} / ${d.flags.length}` : L("none", "なし"))}
        ${stepLi(2, doneLines === askLines.length, "Pick a code for each question", "質問の明細でコードを選ぶ", askLines.length ? `${doneLines} / ${askLines.length}` : L("none", "なし"))}
        ${stepLi(3, false, "Confirm with your name", "名前を入れて確定", L("saved as your approval", "承認として記録"))}
      </ol>
    </div>`;
  }

  // flags
  if (d.flags.length) {
    html += `<h3 class="section">${ic("file-search")}<b>${L("1 · Document checks", "1 · 書類全体のチェック")}</b> <span class="sub">${L("Things customs audits look for on the whole invoice", "事後調査で確認される書類全体の点")}</span></h3>`;
    html += d.flags.map((f) => flagHtml(f, st(), ro, anim)).join("");
  }
  // lines
  const counts = { green: 0, amber: 0, red: 0 };
  d.lines.forEach((l) => counts[l.status]++);
  html += `<h3 class="section">${ic("list-checks")}<b>${L("2 · Invoice lines", "2 · 明細")}</b> <span class="counts">
    <span class="mini green">${ic("circle-check")}${counts.green} OK</span>
    ${counts.amber ? `<span class="mini amber">${ic("circle-help")}${counts.amber} ${L(counts.amber === 1 ? "question" : "questions", "要確認")}</span>` : ""}
    ${counts.red ? `<span class="mini red">${ic("octagon-alert")}${counts.red} ${L("need a code", "要対応")}</span>` : ""}</span></h3>`;
  // questions first, then the lines Jizen already confirmed as slim rows, so the broker sees only what needs them
  const okLines = d.lines.filter((l) => l.status === "green");
  const openLines = d.lines.filter((l) => l.status !== "green");
  html += openLines.map((l) => lineHtml(d, l, st(), ro, anim)).join("");
  if (okLines.length) {
    html += `<p class="ok-head ${st()}">${ic("circle-check")}${L(`${okLines.length} line${okLines.length === 1 ? "" : "s"} already confirmed from this importer's approved history`, `${okLines.length}件は承認履歴と一致 (確認済み)`)}</p>`;
    html += okLines.map((l) => okLineHtml(d, l, st())).join("");
  }
  if (state.result && state.result.decl_id === d.decl_id) html += resultHtml(state.result);
  det.innerHTML = html;
  det.classList.toggle("enter", anim && !REDUCE);
  det.scrollTop = anim ? 0 : keepScroll;
  icons();
  if (anim) countUp(det);
  updateConfirmBar();
}
function mofCase(t) {
  if (JA()) return t;
  const m = String(t).match(/MOF\s*輸入事後調査\s*事例\s*(\d+)/);
  if (m) return `Japan MOF post-clearance audit, case ${m[1]}`;
  return /[\u3040-\u30ff\u4e00-\u9fff]/.test(t) ? "Japan MOF post-clearance audit case" : t;
}
function flagHtml(f, cls, ro, anim) {
  const addon = f.id.startsWith("addon:");
  const ev = f.evidence || {};
  const sel = state.flagAns[f.id];
  const evBits = [];
  if (ev.ref) evBits.push(`${L("Ref", "参照")} <b>${esc(ev.ref)}</b>`);
  if (ev.paid_at) evBits.push(`${L("Paid", "支払日")} <b>${esc(ev.paid_at)}</b>`);
  if (ev.rule) evBits.push(`${L("Rule", "根拠")} <b>${esc(ev.rule)}</b>`);
  if (ev.mof_case) evBits.push(`<b>${esc(mofCase(ev.mof_case))}</b>`);
  const lawTxt = L(ev.law_en || ev.law_ja, ev.law_ja || ev.law_en);
  const law = lawTxt ? `<div class="law">${ic("landmark")}<span>${L("Law", "根拠法")}: <b>${esc(lawTxt)}</b></span></div>` : "";
  return `<div class="flag-card ${esc(f.status)}${addon ? " addon" : ""}${sel ? " answered" : ""} ${cls}">
    <div class="ftitle">${addon ? `<span class="tag">${ic("hand-coins")}${L("PAID OUTSIDE THE INVOICE", "インボイス外")}</span>` : ""}<span>${esc(L(f.title_en, f.title_ja))}</span></div>
    ${f.amount_jpy ? `<div class="amount"${anim ? ` data-count="${f.amount_jpy}"` : ""}>${fmtYen(f.amount_jpy)}</div>` : ""}
    <p class="q">${esc(L(f.question_en, f.question_ja))}</p>
    ${ev.note_ja || ev.note_en ? `<div class="evidence">${esc(L(ev.note_en || ev.note_ja, ev.note_ja || ev.note_en))}</div>` : ""}
    ${evBits.length ? `<div class="evidence">${evBits.join("<span>·</span>")}</div>` : ""}
    ${law}
    ${addon && (!ev.country || ev.country === "JP") ? `<div class="why84">${ic("scale")}${L("Why this matters: 84% of the errors Japan's customs audits find are “invoice right, declaration wrong” (Ministry of Finance, 2026-11-11).", "税関の事後調査で見つかる申告漏れの84%は「インボイスは正しいが申告が誤り」(財務省 2026-11-11)")}</div>` : ""}
    <div class="answers">${(f.answers || []).map((a) => `<button class="ans${sel === a.id ? " sel" : ""}" type="button" data-action="flag" data-flag="${esc(f.id)}" data-ans="${esc(a.id)}"${ro ? " disabled" : ""}>${esc(L(a.en, a.ja))}<span class="tick">${ic("check")}</span></button>`).join("")}</div>
  </div>`;
}
function numsHtml(d, l, anim) {
  const a = l.aligned;
  const diff = (x, y) => y !== null && y !== undefined && x !== y;
  const part = (x, y, f) => diff(x, y) ? `<span class="diff" title="A: ${esc(f(x))} / B: ${esc(f(y))}">${esc(f(x))} / ${esc(f(y))}</span>` : esc(f(x));
  return `<div class="nums">
    ${part(a.qty, a.qty_b, fmtNum)} ${esc(a.unit || "")} × ${part(a.unit_price, a.unit_price_b, (v) => fmtMoney(v))}<br>
    = ${part(a.amount, a.amount_b, (v) => fmtMoney(v))} ${esc(d.currency || "")}
    <span class="yen"${anim && l.value_jpy ? ` data-count="${l.value_jpy}"` : ""}>${fmtYen(l.value_jpy)}</span>
  </div>`;
}
const STATUS_ICON = { green: "circle-check", amber: "circle-help", red: "octagon-alert" };
function okLineHtml(d, l, cls) {
  const a = l.aligned, c = topCand(l) || {};
  const who = c.approved_by ? L(`approved by ${brokerName(c.approved_by)} ${mmdd(c.approved_at)}`, `承認 ${brokerName(c.approved_by)} ${mmdd(c.approved_at)}`) : "";
  return `<div class="line-card green compact ${cls}">
    <span class="chip green">${ic("circle-check")}OK</span>
    <span class="ok-desc"><span class="rowno">#${l.idx + 1}</span>${esc(a.desc)}${a.handwritten ? `<span class="badge-hand">${ic("pen-line")}${L("handwritten", "手書き")}</span>` : ""}</span>
    <span class="ok-nums">${esc(fmtNum(a.qty))} ${esc(a.unit || "")} × ${esc(fmtMoney(a.unit_price))} = ${esc(fmtMoney(a.amount))}</span>
    <span class="ok-yen">${fmtYen(l.value_jpy)}</span>
    <span class="ok-code">${esc(fmtHS(c.hs || ""))}<small>${esc(who)}</small></span>
  </div>`;
}
function lineHtml(d, l, cls, ro, anim) {
  const a = l.aligned;
  const chosen = state.choices[l.idx];
  const shown = chosen ? candFor(l, chosen) : topCand(l);
  const [sja, sen] = STATUS_LABEL[l.status];
  const needs = l.status !== "green";
  const ask = needs && !ro;
  let hs = "";
  if (ask && !chosen) {
    hs = `<div class="hsbox"><div class="code pending">${shown ? L("Maybe ", "候補 ") + esc(fmtHS(shown.hs)) + "?" : L("No code yet", "未決定")}</div>
      ${shown ? `<div class="path">${pathHtml(shown)}</div>${whoHtml(shown)}${shown.reason ? `<div class="reason">${esc(shown.reason)}</div>` : ""}` : ""}${nationalHtml(d)}</div>`;
  } else if (shown || chosen) {
    const c = shown || { hs: chosen, path: [], step: "manual" };
    hs = `<div class="hsbox"><div class="code">${esc(fmtHS(c.hs))}</div><div class="path">${pathHtml(c)}</div>
      ${chosen ? `<div class="who chosen">${ic("mouse-pointer-click")}<span>${L("Your choice", "選択済み")}</span></div>` : whoHtml(c)}
      ${c.reason && c.step !== "precedent" ? `<div class="reason">${esc(c.reason)}</div>` : ""}${nationalHtml(d)}</div>`;
  }
  const bad = (l.checks || []).filter((c) => !c.ok);
  const goodMath = (l.checks || []).find((c) => c.ok && c.id === "math");
  const checks = `<div class="checks">
    ${bad.map((c) => `<div class="check bad">${ic("x")}${esc(L(c.msg_en, c.msg_ja))}</div>`).join("")}
    ${goodMath && !bad.length ? `<div class="check ok">${ic("calculator")}${esc(L(goodMath.msg_en, goodMath.msg_ja))}</div>` : ""}
  </div>`;
  let q = "";
  if (ask) {
    let opts = (l.options && l.options.length ? l.options : (l.candidates || []).map((c) => c.hs)).slice(0, 4);
    const extra = (state.searchResults[l.idx] || []).map((c) => c.hs).filter((h) => !opts.includes(h));
    const optBtn = (h) => {
      const c = candFor(l, h) || { hs: h, desc: "", step: "manual" };
      const [stj, ste] = STEP_LABEL[c.step] || ["", ""];
      const extraInfo = c.step === "precedent" || c.step === "other_importer" ? ` · ${esc(brokerName(c.approved_by))} ${esc(mmdd(c.approved_at))}` : "";
      const sIcon = c.step === "precedent" ? "badge-check" : c.step === "other_importer" ? "users" : c.step === "manual" ? "search" : c.step === "printed" ? "printer" : "sparkles";
      return `<button class="opt${chosen === h ? " sel" : ""}" type="button" data-action="choose" data-idx="${l.idx}" data-hs="${esc(h)}">
        <span class="code">${esc(fmtHS(h))}</span><span class="odesc">${esc(c.desc || "")}</span>
        <span class="ostep">${ic(sIcon)}${esc(L(ste, stj))}${extraInfo}</span><span class="tick">${ic("check")}</span></button>`;
    };
    const showSearch = l.status === "red" || state.searchOpen[l.idx];
    q = `<div class="lq">
      ${l.question_en || l.question_ja ? `<div class="q">${ic("message-circle-question")}${esc(L(l.question_en || l.question_ja, l.question_ja || l.question_en))}</div>` : `<div class="q">${ic("message-circle-question")}${L("Which code is right for this line?", "この明細の税番はどれですか？")}</div>`}
      ${opts.length || extra.length ? `<div class="options">${opts.map(optBtn).join("")}${extra.map(optBtn).join("")}</div>` : ""}
      ${showSearch ? `<div class="search"><input type="search" data-search="${l.idx}" placeholder="${L("Search by product words or HS code", "品名やHSコードで検索")}" value="">
        <button class="btn" type="button" data-action="search" data-idx="${l.idx}">${ic("search")}${L("Search", "検索")}</button></div>`
        : `<button class="linkish" type="button" data-action="opensearch" data-idx="${l.idx}">${ic("search")}${L("None of these? Search another code", "別のコードを検索")}</button>`}
    </div>`;
  }
  const chipCls = chosen ? "chosen" : l.status;
  return `<div class="line-card ${esc(l.status)}${needs ? " needs" : ""}${chosen ? " decided" : ""} ${cls}">
    <div class="line-grid">
      <div><span class="chip ${esc(chipCls)}">${ic(chosen ? "check" : STATUS_ICON[l.status])}${chosen ? L("Chosen", "選択済") : esc(L(sen, sja))}</span></div>
      <div>
        <div class="ldesc"><span class="rowno">#${l.idx + 1}</span>${esc(a.desc)}${a.handwritten ? `<span class="badge-hand">${ic("pen-line")}${L("handwritten", "手書き")}</span>` : ""}</div>
        ${a.desc_b && a.desc_b !== a.desc ? `<div class="descb">${L("Second AI read", "2つ目のAI")}: ${esc(a.desc_b)}</div>` : ""}
        ${a.origin ? `<div class="origin">${L("Origin", "原産地")} ${esc(a.origin)}</div>` : ""}
      </div>
      ${numsHtml(d, l, anim)}
      ${hs}
    </div>
    ${checks}
    ${q}
  </div>`;
}
function resultHtml(r) {
  if (r.already_confirmed) return "";
  const csvUrl = URL.createObjectURL(new Blob([r.csv], { type: "text/csv" }));
  const name = (state.current && state.current.invoice_no ? state.current.invoice_no : r.decl_id) + "_declaration.csv";
  return `<div class="result">
    <h4>${ic("circle-check-big")}${L("Confirmed. Jizen learned your answers.", "確定しました")}</h4>
    ${r.learned.length ? `<ul>${r.learned.map((x, i) => `<li style="--i:${i}">${ic("git-branch-plus")}<span>${JA()
      ? `学習: 「${esc(x.desc)}」= <b>${esc(fmtHS(x.hs))}</b> (承認 ${esc(x.approved_by)}, n=${esc(x.n)})`
      : `Learned: “${esc(x.desc)}” = <b>${esc(fmtHS(x.hs))}</b>, approved by ${esc(brokerName(x.approved_by))}. Next time these words are green.`}</span></li>`).join("")}</ul>` : ""}
    <p><a class="btn" href="${csvUrl}" download="${esc(name)}">${ic("download")}${L("Download CSV", "CSVをダウンロード")}</a>
       <button class="btn" type="button" data-action="goto-graph">${ic("network")}${L("See it in the memory graph", "グラフで見る")}</button></p>
    <details open><summary>${L("Pre-audit report", "事前チェック報告")}</summary>
      <pre>${esc(L(r.report_en, r.report_ja))}</pre>
    </details>
  </div>`;
}
function updateConfirmBar() {
  const d = state.current;
  if (!d) return;
  const btn = $("#confirm-btn");
  const rem = $("#remaining");
  if (locked()) {
    rem.className = "remaining all";
    rem.innerHTML = `${ic("lock")}${L("Confirmed, read-only", "確定済み・閲覧のみ")}`;
    btn.disabled = true;
    btn.classList.add("done");
    btn.innerHTML = `${ic("circle-check")}${L("Confirmed", "確定済み")}`;
    $("#broker").disabled = true;
    icons();
    return;
  }
  btn.classList.remove("done");
  $("#broker").disabled = false;
  const need = linesNeedingChoice(d).length + d.flags.length;
  const missLines = linesNeedingChoice(d).filter((l) => !state.choices[l.idx]).length;
  const missFlags = d.flags.filter((f) => !state.flagAns[f.id]).length;
  const left = missLines + missFlags;
  const pct = need ? Math.round(((need - left) / need) * 100) : 100;
  rem.className = "remaining" + (left ? "" : " all");
  rem.innerHTML = (left
    ? L(`<b>${left}</b> to answer (${missFlags} document · ${missLines} line)`, `残り <b>${left}</b> 件 (明細 ${missLines} · 書類 ${missFlags})`)
    : `${ic("circle-check")}${L("All answered. Ready to confirm", "すべて回答済み")}`) + `<span class="meter"><i style="width:${pct}%"></i></span>`;
  btn.disabled = left > 0;
  btn.innerHTML = `${ic("stamp")}${L("Confirm", "確定")}`;
  icons();
}

async function doConfirm() {
  const d = state.current;
  if (!d) return;
  const broker = brokerToStore($("#broker").value) || "田中";
  const body = {
    broker,
    decisions: Object.entries(state.choices).map(([idx, hs]) => ({ idx: Number(idx), hs })),
    flags: Object.entries(state.flagAns).map(([id, answer]) => ({ id, answer })),
  };
  $("#confirm-btn").disabled = true;
  $("#confirm-btn").innerHTML = `<span class="spinner" style="width:18px;height:18px;border-width:3px;margin:0"></span>${L("Confirming…", "確定中…")}`;
  const r = await api("POST", `/api/declarations/${encodeURIComponent(d.decl_id)}/confirm`, body);
  if (!r.ok) {
    const det = detailOf(r.data);
    toast(det.message_ja || "確定できませんでした", det.message_en || "Confirm failed", "err");
    updateConfirmBar();
    return;
  }
  const res = r.data;
  state.result = res;
  state.confirmedIds.add(d.decl_id);
  if (res.already_confirmed) {
    toast("確定済みです。学習は二重に数えません", "Already confirmed earlier, so nothing new was learned", "warn");
  } else {
    const imp = shortJa(d.importer.name_ja);
    res.learned.forEach((x, i) => {
      state.highlight.add(x.desc);
      setTimeout(() => toast(`学習: ${imp}「${x.desc}」= ${fmtHS(x.hs)} (承認 ${x.approved_by})`,
        `Learned: ${shortEn(d.importer.name_en)} “${x.desc}” = ${fmtHS(x.hs)} (approved by ${brokerName(x.approved_by)})`, "learn", 9000), 250 + i * 450);
    });
    if (!res.learned.length) toast("確定しました", "Confirmed", "", 4000);
  }
  renderReview();
  const det = $("#detail"), res2 = det.querySelector(".result");
  if (res2) res2.scrollIntoView({ behavior: REDUCE ? "auto" : "smooth", block: "nearest" });
  pollList();
  if (state.view === "graph" || state.graphImporter === d.importer.id) state.graphStale = true;
}

async function doSearch(idx) {
  const input = document.querySelector(`input[data-search="${idx}"]`);
  const q = input ? input.value.trim() : "";
  if (!q) return;
  const r = await api("GET", "/api/hs/search?q=" + encodeURIComponent(q));
  if (!r.ok) { toast("検索できません", "Search failed", "err"); return; }
  state.searchResults[idx] = r.data || [];
  (r.data || []).forEach((c) => { state.extraCands[c.hs] = c; });
  if (!(r.data || []).length) toast("該当なし", "No match", "warn", 3000);
  renderReview();
  const again = document.querySelector(`input[data-search="${idx}"]`);
  if (again) again.value = q;
}

// ---------- upload (laptop) ----------
let pendingFile = null;
async function uploadFile(file, importerId) {
  pendingFile = file;
  const fd = new FormData();
  let image = null;
  if (file && file.sample) {
    fd.append("sample", file.sample);
    image = file.thumb || null;
  } else {
    fd.append("file", file, file.name || "invoice.jpg");
    try { image = URL.createObjectURL(file); } catch (e) { image = null; }
  }
  if (importerId) fd.append("importer_id", importerId);
  if (state.country) fd.append("country", state.country);
  const traceId = window.JizenTrace ? JizenTrace.newId() : "";
  if (MOCK || !window.JizenTrace) readingOverlay();
  else { fd.append("trace_id", traceId); scanOverlay(traceId, image); }
  const r = await api("POST", "/api/declarations/image", fd, true);
  if (liveTrace) { await liveTrace.stop(); liveTrace = null; }
  if (r.ok) {
    if (!MOCK && window.JizenTrace) await new Promise((res) => setTimeout(res, 1400));  // let the finished trace be seen
    hideOverlay();
    pendingFile = null;
    state.known.add(r.data.decl_id);
    setCurrent(r.data);
    pollList();
    return;
  }
  if (overlayTimer) { clearInterval(overlayTimer); overlayTimer = null; }
  const det = detailOf(r.data);
  if (r.status === 422 && det.code === "importer_needed") {
    showOverlay(`<h3>${ic("building-2")} ${L("Which importer is this for?", "輸入者コードが読めませんでした")}</h3><p class="en">${L("The importer code on the invoice could not be read. Pick the importer.", "輸入者を選んでください")}</p>
      <div class="pick">${state.importers.map((i) => `<button class="btn" type="button" data-action="pick-importer" data-imp="${esc(i.id)}">${esc(impName(i))}<span class="en">${esc(i.code)}</span></button>`).join("")}</div>
      <p><button class="linkish" type="button" data-action="close-overlay">${L("Cancel", "キャンセル")}</button></p>`);
    return;
  }
  showOverlay(`<h3>${ic("octagon-alert")} ${L("Reading failed", "読み取りに失敗しました")}</h3><p class="en">${esc(L(det.message_en || "The invoice could not be read.", det.message_ja || det.message_en || ""))}</p>
    <div class="pick"><button class="btn btn-primary" type="button" data-action="retry-upload">${ic("rotate-ccw")}${L("Try again", "再試行")}</button>
    <button class="btn" type="button" data-action="close-overlay">${L("Close", "閉じる")}</button></div>`);
}

// ---------- graph ----------
const GFONT = "Noto Sans JP, sans-serif";
const GROUPS = {
  importer: { shape: "box", color: { background: "#1c2f45", border: "#1c2f45", highlight: { background: "#25405e", border: "#1c2f45" } }, font: { color: "#f6f1e7", size: 18, face: GFONT }, margin: 12, shapeProperties: { borderRadius: 8 } },
  supplier: { shape: "box", color: { background: "#e6e2f3", border: "#6b5ca5" }, font: { size: 14, face: GFONT, color: "#2a2540" }, margin: 9, shapeProperties: { borderRadius: 8 } },
  desc: { shape: "box", color: { background: "#fbf1da", border: "#b7791f" }, font: { size: 15, face: GFONT, color: "#2b2418" }, margin: 9, shapeProperties: { borderRadius: 8 } },
  hs6: { shape: "box", color: { background: "#2f855a", border: "#22643f" }, font: { color: "#fff", size: 16, face: "JetBrains Mono, monospace" }, margin: 9, shapeProperties: { borderRadius: 6 } },
  hs4: { shape: "box", color: { background: "#cfe9da", border: "#2f855a" }, font: { size: 14, face: "JetBrains Mono, monospace", color: "#1d3b2a" }, margin: 8, shapeProperties: { borderRadius: 6 } },
  hs2: { shape: "box", color: { background: "#f1f8f3", border: "#9ac7ab" }, font: { size: 13, face: GFONT, color: "#1d3b2a" }, margin: 8, shapeProperties: { borderRadius: 6 } },
  addon: { shape: "box", color: { background: "#c8381f", border: "#8f2414" }, font: { color: "#fff", size: 15, face: GFONT }, margin: 10, shapeProperties: { borderRadius: 6 } },
  learned: { shape: "box", borderWidth: 3, color: { background: "#eaf2fb", border: "#2f6fb3", highlight: { background: "#eaf2fb", border: "#2f6fb3" } }, font: { size: 17, face: GFONT, color: "#163a63" }, margin: 10, shapeProperties: { borderRadius: 8 } },
};
const LEARN = "#2f6fb3";
let pulseTimer = null;
function pulseLearned(data, edgeIds, nodeIds) {
  if (pulseTimer) { clearInterval(pulseTimer); pulseTimer = null; }
  if (!edgeIds.length || REDUCE) return;
  let k = 0;
  pulseTimer = setInterval(() => {
    const on = k % 2 === 0;
    data.edges.update(edgeIds.map((id) => ({ id, width: on ? 7 : 3, color: { color: on ? "#5b9be0" : LEARN } })));
    data.nodes.update(nodeIds.map((id) => ({ id, borderWidth: on ? 7 : 3, shadow: { enabled: on, color: "rgba(47,111,179,.45)", size: 18, x: 0, y: 0 } })));
    if (++k > 11) { clearInterval(pulseTimer); pulseTimer = null; }
  }, 450);
}
// English labels for the graph the server draws in Japanese (importer names, payments outside the invoice, broker names)
const ADDON_EN = { "金型代金": "Mould cost", "無償提供部品": "Free parts", "ロイヤルティ": "Royalty", "手数料": "Commission" };
function graphLabel(n) {
  if (JA() || !n.label) return n.label;
  if (n.group === "importer") {
    const imp = state.importers.find((i) => "imp:" + i.id === n.id);
    const code = (n.label.split("\n")[1] || "");
    return imp ? `${shortEn(imp.name_en)}\n${code}` : (n.title || n.label);
  }
  if (n.group === "addon") {
    return n.label.replace(/^([^\s¥]+)/, (m) => ADDON_EN[m] || (/[\u3040-\u30ff\u4e00-\u9fff]/.test(m) ? "Paid outside" : m));
  }
  return n.label;
}
function edgeLabel(t) {
  if (!t || JA()) return t;
  if (t.includes(" / ")) return t.split(" / ").pop();
  return t.replace(/[\u4e00-\u9fff]{1,4}/g, (m) => BROKER_EN[m] || m);
}
async function loadGraph(importerId) {
  if (!importerId) return;
  state.graphImporter = importerId;
  state.graphStale = false;
  const sel = $("#graph-importer");
  if (sel.value !== importerId) sel.value = importerId;
  const msg = $("#graph-msg");
  if (typeof vis === "undefined") {
    msg.hidden = false;
    msg.textContent = L("The graph library failed to load (offline?)", "グラフ表示ライブラリを読み込めません (オフライン?)");
    return;
  }
  const r = await api("GET", "/api/graph/" + encodeURIComponent(importerId));
  if (!r.ok) { msg.hidden = false; msg.textContent = L("Could not load the graph", "グラフを取得できません"); return; }
  msg.hidden = !!(r.data.nodes && r.data.nodes.length);
  if (!msg.hidden) msg.textContent = L("No data yet", "データがありません");
  const groupOf = new Map(r.data.nodes.map((n) => [n.id, n.group]));
  const nodes = r.data.nodes.map((n) => {
    const learned = n.group === "desc" && state.highlight.has(n.label);
    return { id: n.id, label: graphLabel(n), group: learned ? "learned" : n.group, title: n.title || undefined };
  });
  const edges = r.data.edges.map((e, i) => {
    const addon = groupOf.get(e.from) === "addon" || groupOf.get(e.to) === "addon";
    const learned = groupOf.get(e.from) === "desc" && state.highlight.has((r.data.nodes.find((n) => n.id === e.from) || {}).label);
    const supplierEdge = groupOf.get(e.from) === "importer" && groupOf.get(e.to) === "supplier";
    return {
      id: "e" + i, from: e.from, to: e.to, label: supplierEdge ? undefined : (edgeLabel(e.label) || undefined), arrows: "to",
      dashes: !!e.dashes || addon,
      color: addon ? { color: "#c8381f" } : learned ? { color: LEARN } : { color: "#a5afbd" },
      width: addon || learned ? 3 : 1.5,
      font: { size: 12, align: "middle", color: addon ? "#8f2414" : learned ? "#163a63" : "#3c4656", strokeWidth: 4, strokeColor: "#faf7f0", face: GFONT },
    };
  });
  const data = { nodes: new vis.DataSet(nodes), edges: new vis.DataSet(edges) };
  const options = {
    groups: GROUPS,
    layout: { hierarchical: { enabled: true, direction: "LR", sortMethod: "directed", levelSeparation: 260, nodeSpacing: 46, treeSpacing: 80 } },
    physics: false,
    interaction: { hover: true, navigationButtons: true, keyboard: false },
    nodes: { widthConstraint: { maximum: 230 } },
    edges: { smooth: { type: "cubicBezier", forceDirection: "horizontal", roundness: 0.4 } },
  };
  if (state.network) state.network.destroy();
  state.network = new vis.Network($("#graph"), data, options);
  state.network.once("afterDrawing", () => state.network.fit({ animation: false }));
  const learnedNodes = nodes.filter((n) => n.group === "learned").map((n) => n.id);
  const learnedEdges = edges.filter((e) => learnedNodes.includes(e.from) && (groupOf.get(e.to) === "hs6")).map((e) => e.id);
  pulseLearned(data, learnedEdges, learnedNodes);
}

// ---------- team: brokers, importers and the audit log (GET /api/team, /api/audit) ----------
async function loadTeam() {
  const msg = $("#team-msg");
  msg.hidden = true;
  const [t, log] = await Promise.all([api("GET", "/api/team"), api("GET", "/api/audit?limit=200")]);
  if (!t.ok || !log.ok) {
    msg.textContent = L("Team data unavailable", "チーム情報を読めません");
    msg.hidden = false;
    return;
  }
  const brokers = (t.data.brokers || []);
  $("#team-brokers tbody").innerHTML = brokers.length ? brokers.map((b) => `<tr><td><b>${esc(brokerName(b.name, b.name_en))}</b></td><td class="num">${esc(b.items)}</td>
    <td class="num">${esc(b.uses)}</td><td>${esc(b.last_at || "")}</td></tr>`).join("") : `<tr><td colspan="4">${L("No approvals yet", "まだ承認はありません")}</td></tr>`;
  $("#team-importers tbody").innerHTML = (t.data.importers || []).map((i) => `<tr><td><b>${esc(impName(i))}</b> <span class="en">${esc(i.code)}</span></td>
    <td class="num">${esc(i.approved_items)}</td><td>${esc((i.brokers || []).map((b) => brokerName(b)).join(", "))}</td>
    <td class="num">${esc(typeof i.outside_invoice_payments === "number" ? i.outside_invoice_payments : (i.outside_invoice_payments || []).length)}</td></tr>`).join("");
  const rows = log.data || [];
  $("#team-count").textContent = L(`${rows.length} entries`, `${rows.length} 件`);
  $("#team-log tbody").innerHTML = rows.map((r) => `<tr><td>${esc(r.approved_at || "")}</td><td><b>${esc(brokerName(r.approved_by, r.approved_by_en) || "?")}</b></td>
    <td>${esc(JA() ? shortJa(r.importer_name_ja) : shortEn(r.importer_name_en || r.importer_name_ja))}</td><td>${esc(r.desc)}</td><td class="num">${esc(r.hs)}</td><td class="num">${esc(r.n)}</td></tr>`).join("");
  icons();
}

// ---------- view switching ----------
function setView(v) {
  state.view = v;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === v));
  document.querySelectorAll(".view").forEach((s) => s.classList.toggle("active", s.id === "view-" + v));
  if (v === "graph") {
    const imp = (state.current && state.current.importer.id) || state.graphImporter || (state.importers[0] || {}).id;
    loadGraph(imp);
  }
  if (v === "team" && !MOCK) loadTeam();
}

// ---------- events ----------
document.addEventListener("click", async (ev) => {
  const t = ev.target.closest("[data-action], .tab, .inbox-item");
  if (!t) return;
  if (t.classList.contains("tab")) return setView(t.dataset.view);
  if (t.classList.contains("inbox-item")) { if (state.view !== "review") setView("review"); return openDecl(t.dataset.id); }
  const a = t.dataset.action;
  if (a === "flag") { const first = !state.flagAns[t.dataset.flag]; state.flagAns[t.dataset.flag] = t.dataset.ans; renderReview(); if (first) nextOpen(); }
  else if (a === "choose") {
    const idx = Number(t.dataset.idx);
    state.choices[idx] = state.choices[idx] === t.dataset.hs ? undefined : t.dataset.hs;
    if (!state.choices[idx]) delete state.choices[idx];
    renderReview();
    if (state.choices[idx]) nextOpen();
  }
  else if (a === "new-check") { showOverlay(`${startPanelHtml()}<div class="foot"><button class="btn" type="button" data-action="close-overlay">${ic("x")}${L("Close", "閉じる")}</button></div>`, true); }
  else if (a === "run-sample") {
    const s = (state.samples || []).find((x) => x.id === t.dataset.sample);
    if (s) { hideOverlay(); uploadFile({ sample: s.id, thumb: s.thumb, name: s.id }, $("#upload-importer").value); }
  }
  else if (a === "opensearch") { state.searchOpen[Number(t.dataset.idx)] = true; renderReview(); const i = document.querySelector(`input[data-search="${t.dataset.idx}"]`); if (i) i.focus(); }
  else if (a === "search") doSearch(Number(t.dataset.idx));
  else if (a === "pick-importer") { if (pendingFile) uploadFile(pendingFile, t.dataset.imp); }
  else if (a === "retry-upload") { if (pendingFile) uploadFile(pendingFile, $("#upload-importer").value); }
  else if (a === "close-overlay") { hideOverlay(); pendingFile = null; }
  else if (a === "show-trace") { if (state.current) showTrace(state.current.decl_id); }
  else if (a === "goto-graph") setView("graph");
});
// after an answer, bring the next unanswered item into view (or the Confirm button when all are answered)
function nextOpen() {
  const next = document.querySelector("#detail .flag-card:not(.answered), #detail .line-card.needs:not(.decided)");
  const opts = { behavior: REDUCE ? "auto" : "smooth", block: "center" };
  setTimeout(() => { if (next) next.scrollIntoView(opts); else $("#confirm-btn").focus({ preventScroll: true }); }, 120);
}
document.addEventListener("keydown", (ev) => {
  const t = ev.target;
  if (ev.key === "Enter" && t.matches && t.matches("input[data-search]")) { ev.preventDefault(); doSearch(Number(t.dataset.search)); }
});
$("#confirm-btn").addEventListener("click", doConfirm);
$("#imgpane").addEventListener("click", (ev) => { if (ev.target.tagName === "IMG") $("#imgpane").classList.toggle("zoomed"); });
$("#laptop-file").addEventListener("change", (ev) => {
  const f = ev.target.files && ev.target.files[0];
  ev.target.value = "";
  if (f) uploadFile(f, $("#upload-importer").value);
});
$("#graph-importer").addEventListener("change", (ev) => loadGraph(ev.target.value));
$("#country").addEventListener("change", (ev) => {
  state.country = ev.target.value;
  try { localStorage.setItem(COUNTRY_KEY, state.country); } catch (e) { /* private mode */ }
  const p = profileOf(state.country);
  if (p) toast(`申告国: ${p.name_ja} · ${p.basis} · ${p.filing}`, `Country set to ${p.name_en}: ${p.basis} basis, filed via ${p.filing}. Applies to the next upload`, "info", 4500);
});
$("#sample-pick").addEventListener("change", (ev) => {
  const id = ev.target.value;
  ev.target.value = "";
  const s = (state.samples || []).find((x) => x.id === id);
  if (s) uploadFile({ sample: s.id, thumb: s.thumb, name: s.id }, $("#upload-importer").value);
});
$("#graph-reload").addEventListener("click", () => loadGraph($("#graph-importer").value));
$("#lang-toggle").addEventListener("click", () => {
  document.documentElement.lang = JA() ? "en" : "ja";
  try { localStorage.setItem("jizen-lang", document.documentElement.lang); } catch (e) { /* private mode */ }
  applyLang();
  renderInbox();
  renderStartInline();
  if (state.current) renderReview();
  if (state.view === "team" && !MOCK) loadTeam();
  if (state.view === "graph") loadGraph($("#graph-importer").value);
  icons();
});
$("#team-reload").addEventListener("click", loadTeam);
$("#qr-img").addEventListener("error", () => { $("#qr-box").hidden = true; });
window.addEventListener("hashchange", () => {
  const id = decodeURIComponent(location.hash.slice(1));
  if (id && (!state.current || state.current.decl_id !== id)) openDecl(id);
});

// ---------- boot ----------
async function boot() {
  if (document.readyState === "loading") await new Promise((r) => document.addEventListener("DOMContentLoaded", r, { once: true }));
  applyLang();
  icons();
  if (MOCK) { $("#qr-box").hidden = true; document.title = "[MOCK] " + document.title; }
  else { $("#qr-img").src = $("#qr-img").dataset.src; }
  const h = await api("GET", "/api/health");
  const he = $("#health");
  if (h.ok && h.data) {
    he.textContent = `${h.data.graph} · ${h.data.llm}`;
    const degraded = h.data.graph === "memory" || h.data.llm === "fake";
    he.className = "health " + (!h.data.ok ? "bad" : degraded ? "warn" : "ok");
    he.title = degraded ? L("Fallback mode (offline)", "予備モード (オフライン)") : "graph · llm";
  } else { he.textContent = "offline"; he.className = "health bad"; }
  await loadCountries();
  const imps = await api("GET", "/api/importers");
  state.importers = imps.ok && Array.isArray(imps.data) ? imps.data : [];
  const opts = state.importers.map((i) => `<option value="${esc(i.id)}" data-en="${esc(shortEn(i.name_en))} (${esc(i.code)})" data-ja="${esc(shortJa(i.name_ja))} (${esc(i.code)})">${esc(impName(i))} (${esc(i.code)})</option>`).join("");
  $("#upload-importer").insertAdjacentHTML("beforeend", opts);
  $("#graph-importer").innerHTML = opts;
  const sm = MOCK ? { ok: false } : await api("GET", "/api/samples");
  state.samples = sm.ok && Array.isArray(sm.data) ? sm.data : [];
  if (state.samples.length) {
    $("#sample-pick").insertAdjacentHTML("beforeend", state.samples.map((x) =>
      `<option value="${esc(x.id)}" data-en="${esc(x.title_en)}" data-ja="${esc(x.title_ja)}">${esc(L(x.title_en, x.title_ja))}</option>`).join(""));
    $("#sample-pick").hidden = false;
  }
  renderStartInline();
  await pollList();
  setInterval(pollList, POLL_MS);
  const want = new URLSearchParams(location.search).get("sample");
  if (want) {
    history.replaceState(null, "", location.pathname + location.hash);
    const s = state.samples.find((x) => x.id === want);
    if (s) uploadFile({ sample: s.id, thumb: s.thumb, name: s.id }, "");
  }
}
boot();
