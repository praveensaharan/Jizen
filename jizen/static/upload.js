/* Phone upload page: shoot → POST /api/declarations/image → link to the review screen. */
"use strict";

const $ = (s) => document.querySelector(s);
let lastFile = null;
let timer = null;
const ic = (n) => `<i data-lucide="${n}"></i>`;
const JA = () => document.documentElement.lang === "ja";
const T = (en, ja) => `<span class="t" lang="en">${en}</span><span class="t" lang="ja">${ja ?? en}</span>`;
function applyLang() { document.querySelectorAll("option[data-en]").forEach((o) => { o.textContent = JA() ? o.dataset.ja : o.dataset.en; }); }
function icons() { if (window.lucide && lucide.createIcons) { try { lucide.createIcons(); } catch (e) { /* decoration */ } } }
const CHECK_SVG = `<span class="check"><svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></span>`;

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function status(html, kind = "") {
  const el = $("#status");
  el.className = "status " + kind;
  el.innerHTML = html;
  el.hidden = false;
  if (kind === "err") $("#preview").classList.add("halt");
  else $("#preview").classList.remove("halt");
  icons();
}
function stopTimer() { if (timer) { clearInterval(timer); timer = null; } }
function detailOf(data) {
  const d = data && data.detail;
  if (!d) return { code: "", message_ja: "エラー", message_en: "Error" };
  if (typeof d === "string") return { code: "", message_ja: d, message_en: d };
  return d;
}

const COUNTRY_KEY = "jizen.country";
async function loadCountries() {
  try {
    const r = await fetch("/api/countries");
    if (!r.ok) return;
    const d = await r.json();
    const list = d.countries || [];
    if (!list.length) return;
    let saved = null;
    try { saved = localStorage.getItem(COUNTRY_KEY); } catch (e) { saved = null; }
    const pick = list.some((c) => c.code === saved) ? saved : (d.default || list[0].code);
    $("#country").innerHTML = list.map((c) => `<option value="${esc(c.code)}" data-en="${esc(c.code)} · ${esc(c.name_en)} (${esc(c.basis)})" data-ja="${esc(c.code)} · ${esc(c.name_ja)} (${esc(c.basis)})"></option>`).join("");
    applyLang();
    $("#country").value = pick;
  } catch (e) { /* offline: server default */ }
}

async function loadImporters() {
  try {
    const r = await fetch("/api/importers");
    if (!r.ok) return;
    const list = await r.json();
    $("#importer").insertAdjacentHTML("beforeend", list.map((i) =>
      `<option value="${esc(i.id)}" data-en="${esc(String(i.name_en || i.name_ja).replace(/,?\s*Co\.,?\s*Ltd\.?$/i, ""))} (${esc(i.code)})" data-ja="${esc(String(i.name_ja).replace(/株式会社|有限会社/g, ""))} (${esc(i.code)})"></option>`).join(""));
    applyLang();
  } catch (e) { /* offline: auto-detect only */ }
}

async function send(file) {
  lastFile = file;
  $("#importer").classList.remove("need");
  document.body.classList.add("busy");
  $("#preview").classList.remove("done");
  const t0 = Date.now();
  status(`<div class="spinner"></div><h2>${T("Reading…", "読み取り中…")}</h2><div>${T("Two AIs read it independently", "2つのAIが別々に読んでいます")}</div>
    <div class="en">Reading… two AIs read it independently</div><div class="secs" id="secs">0 s</div><div id="ptrace"></div>`);
  stopTimer();
  timer = setInterval(() => { const s = $("#secs"); if (s) s.textContent = Math.floor((Date.now() - t0) / 1000) + " s"; }, 250);
  const fd = new FormData();
  fd.append("file", file, file.name || "invoice.jpg");
  let live = null;
  if (window.JizenTrace) {
    const tid = JizenTrace.newId();
    fd.append("trace_id", tid);
    live = JizenTrace.live($("#ptrace"), tid, { title_ja: "裏側で起きていること", title_en: "Behind the scenes" });  // trace.js shows one language
  }
  const imp = $("#importer").value;
  if (imp) fd.append("importer_id", imp);
  const country = $("#country").value;
  if (country) fd.append("country", country);
  let res, data = null;
  try {
    res = await fetch("/api/declarations/image", { method: "POST", body: fd });
    try { data = await res.json(); } catch (e) { data = null; }
  } catch (e) {
    stopTimer();
    status(`<h2>${ic("wifi-off")}${T("Network error", "通信エラー")}</h2><div class="en">${T("Check the connection and try again.", "接続を確認してください")}</div>
      <button class="btn primary" id="retry">${ic("rotate-ccw")}${T("Try again", "再試行")}</button>`, "err");
    $("#retry").onclick = () => send(lastFile);
    return;
  }
  stopTimer();
  if (live) { await live.stop(); }
  const traceHtml = $("#ptrace") ? $("#ptrace").outerHTML : "";
  if (res.ok && data) {
    const c = { green: 0, amber: 0, red: 0 };
    (data.lines || []).forEach((l) => { c[l.status] = (c[l.status] || 0) + 1; });
    const flags = (data.flags || []).length;
    const secs = ((Date.now() - t0) / 1000).toFixed(1);
    $("#preview").classList.add("done");
    const impEn = data.importer ? String(data.importer.name_en || "").replace(/,?\s*Co\.,?\s*Ltd\.?$/i, "") : "";
    const impJa = data.importer ? String(data.importer.name_ja).replace(/株式会社/g, "") : "";
    status(`${CHECK_SVG}<h2>${T("Sent", "送信完了")}</h2>
      <div>${T(esc(impEn), esc(impJa))} · ${esc(data.invoice_no || "")}</div>
      <div class="chips">
        <span class="chip green">${ic("circle-check")}${c.green} OK</span>${c.amber ? `<span class="chip amber">${ic("circle-help")}${c.amber} ${T("questions", "要確認")}</span>` : ""}
        ${c.red ? `<span class="chip red">${ic("octagon-alert")}${c.red} ${T("need a code", "要対応")}</span>` : ""}${flags ? `<span class="chip flag">${ic("file-search")}${flags} ${T("document checks", "書類")}</span>` : ""}
      </div>
      <div class="en" style="margin-top:6px">${secs} s · ${T("It is now on the laptop screen", "ノートPCの画面に表示されます")}</div>
      <a class="btn primary" href="/app#${encodeURIComponent(data.decl_id)}">${ic("scan-search")}${T("Open the review", "審査画面を開く")}</a>
      <button class="btn" id="again">${ic("camera")}${T("Photograph another", "もう1枚撮影")}</button>
      <details class="ptrace-done"><summary>${T("What happened behind the scenes", "裏側で起きたこと")}</summary>${traceHtml}</details>`, "ok");
    $("#again").onclick = () => $("#file").click();
    return;
  }
  const det = detailOf(data);
  if (res.status === 422 && det.code === "importer_needed") {
    $("#importer").classList.add("need");
    status(`<h2>${ic("building-2")}${T("Which importer is this for?", "輸入者コードが読めませんでした")}</h2>
      <div class="en">${T("The importer code could not be read. Pick the importer above, then send again.", "上で輸入者を選んで、もう一度送信してください")}</div>
      <button class="btn primary" id="resend">${ic("send")}${T("Send again", "再送信")}</button>`, "err");
    $("#importer").scrollIntoView({ behavior: "smooth", block: "center" });
    $("#resend").onclick = () => {
      if (!$("#importer").value) { $("#importer").focus(); return; }
      send(lastFile);
    };
    return;
  }
  status(`<h2>${ic("octagon-alert")}${T("Reading failed", "読み取りに失敗しました")}</h2>
    <div class="en">${T(esc(det.message_en || "The invoice could not be read."), esc(det.message_ja || det.message_en || ""))}</div>
    <button class="btn primary" id="retry">${ic("rotate-ccw")}${T("Try again", "再試行")}</button>`, "err");
  $("#retry").onclick = () => send(lastFile);
}

$("#file").addEventListener("change", (ev) => {
  const f = ev.target.files && ev.target.files[0];
  ev.target.value = "";
  if (!f) return;
  const url = URL.createObjectURL(f);
  $("#preview-img").src = url;
  $("#preview").hidden = false;
  send(f);
});
$("#importer").addEventListener("change", () => $("#importer").classList.remove("need"));
$("#country").addEventListener("change", () => { try { localStorage.setItem(COUNTRY_KEY, $("#country").value); } catch (e) { /* private mode */ } });
$("#lang-toggle").addEventListener("click", () => {
  document.documentElement.lang = JA() ? "en" : "ja";
  try { localStorage.setItem("jizen-lang", document.documentElement.lang); } catch (e) { /* private mode */ }
  applyLang();
});
applyLang();
loadCountries();
loadImporters();
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", icons, { once: true }); else icons();
