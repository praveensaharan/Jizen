/* Home page: live model names, samples run inline with the live record, the system check, the measured table. */
"use strict";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const yen = (n) => (n == null ? "" : "¥" + Number(n).toLocaleString("en-US"));
const JA = () => document.documentElement.lang === "ja";
const L = (en, ja) => (JA() ? ja : en);
const icons = () => { if (window.lucide) window.lucide.createIcons({ attrs: { "stroke-width": 1.75 } }); };
const REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------- language: English or Japanese, remembered on this device ----------
const toggle = $("#lang-toggle");
if (toggle) {
  toggle.hidden = false;
  toggle.setAttribute("aria-pressed", String(JA()));
  toggle.addEventListener("click", () => {
    document.documentElement.lang = JA() ? "en" : "ja";
    toggle.setAttribute("aria-pressed", String(JA()));
    try { localStorage.setItem("jizen-lang", document.documentElement.lang); } catch (e) { /* private mode */ }
  });
}

async function getJSON(url) {
  try { const r = await fetch(url); return r.ok ? await r.json() : null; } catch (e) { return null; }
}

// ---------- the models actually running ----------
async function liveModels() {
  const m = await getJSON("/api/models");
  if (!m) return;
  document.querySelectorAll("[data-model]").forEach((el) => { if (m[el.dataset.model]) el.textContent = m[el.dataset.model]; });
  const span = $("#live-models .live");
  if (span) span.innerHTML = m.llm === "nebius" ? `<span class="t" lang="en">live now</span><span class="t" lang="ja">稼働中</span>`
    : `<span class="t" lang="en">offline (${esc(m.llm)})</span><span class="t" lang="ja">オフライン (${esc(m.llm)})</span>`;
}

// ---------- samples: run one on the server and stream its record here ----------
let busy = false;
let samples = [];
async function runSample(id, link, opts = {}) {
  if (busy) return;
  busy = true;
  document.querySelectorAll(".sample, #global-run").forEach((a) => a.removeAttribute("aria-busy"));
  link.setAttribute("aria-busy", "true");
  const s = samples.find((x) => x.id === id) || { id, thumb: `/static/samples/${id}.png`, title_en: link.textContent };
  const stage = opts.stage || $("#try-trace");
  stage.hidden = false;
  stage.innerHTML = `<div class="tt"></div><div class="tt-done"></div>`;
  const tid = JizenTrace.newId();
  const nb = link.querySelector(`.s-text b .t[lang="${JA() ? "ja" : "en"}"], .t[lang="${JA() ? "ja" : "en"}"]`) || link.querySelector(".s-text b");
  const name = opts.title || (nb ? nb.textContent : link.textContent);
  const run = link.querySelector(".run") || link;
  run.dataset.label = run.innerHTML;
  run.innerHTML = `<i class="spin" data-lucide="loader-circle"></i>${L("Running", "実行中")}`;
  icons();
  const live = JizenTrace.live(stage.querySelector(".tt"), tid, { image: s.thumb, title_ja: "処理中", title_en: name });
  const fd = new FormData();
  fd.append("sample", id);
  fd.append("trace_id", tid);
  if (opts.country) fd.append("country", opts.country);
  let data = null, ok = false;
  try {
    const r = await fetch("/api/declarations/image", { method: "POST", body: fd });
    ok = r.ok;
    data = await r.json();
  } catch (e) { data = null; }
  await live.stop();
  busy = false;
  link.removeAttribute("aria-busy");
  if (run.dataset.label) { run.innerHTML = run.dataset.label; icons(); }
  const done = stage.querySelector(".tt-done");
  if (!ok || !data || !data.decl_id) {
    const d = (data && data.detail) || {};
    done.innerHTML = `<p class="try-error">${L(`The run failed: ${esc(d.message_en || "the server did not answer")}. Try again, or run the system check.`, `処理に失敗しました: ${esc(d.message_ja || "サーバーが応答しません")}。もう一度、または動作確認を。`)}</p>`;
    return;
  }
  const c = { green: 0, amber: 0, red: 0 };
  (data.lines || []).forEach((l) => { c[l.status] = (c[l.status] || 0) + 1; });
  const flags = (data.flags || []).length;
  const did = encodeURIComponent(data.decl_id);
  const flagList = opts.country ? `<ul class="flag-list">${(data.flags || []).map((f) => `<li class="${esc(f.status)}"><i data-lucide="${f.status === "red" ? "circle-alert" : "triangle-alert"}"></i>${esc(L(f.title_en, f.title_ja))}</li>`).join("")}</ul>` : "";
  done.innerHTML = `${flagList}<div class="try-result">
    ${data.country ? `<span class="chip chip--country"><i data-lucide="globe"></i>${esc(data.country)} · ${esc(data.valuation_basis || "")}</span>` : ""}
    <span class="chip chip--green">${c.green} ${L("green", "緑")}</span><span class="chip chip--amber">${c.amber} ${L("to confirm", "要確認")}</span>
    <span class="chip chip--red">${c.red} ${L("to fix", "要対応")}</span>${flags ? `<span class="chip chip--amber">${flags} ${L(flags === 1 ? "document check" : "document checks", "書類チェック")}</span>` : ""}
    <a class="btn" href="/app#${did}"><i data-lucide="arrow-right"></i>${L("Answer in the review app", "審査画面で回答する")}</a>
    <a class="btn btn--quiet" href="/api/declarations/${did}/export?format=csv" download><i data-lucide="file-spreadsheet"></i>Excel CSV</a>
    <a class="btn btn--quiet" href="/api/declarations/${did}/export?format=json" download><i data-lucide="braces"></i>JSON</a></div>`;
  icons();
}

async function loadSamples() {
  samples = (await getJSON("/api/samples")) || [];
  const ul = $("#samples");
  const have = new Set([...ul.querySelectorAll("[data-sample]")].map((a) => a.dataset.sample));
  samples.filter((s) => !have.has(s.id)).forEach((s) => {
    ul.insertAdjacentHTML("beforeend", `<li><a class="sample" href="/app?sample=${encodeURIComponent(s.id)}" data-sample="${esc(s.id)}">
      <img src="${esc(s.thumb)}" width="48" height="64" alt="" loading="lazy"><span class="s-text"><b><span class="t" lang="en">${esc(s.title_en)}</span><span class="t" lang="ja">${esc(s.title_ja)}</span></b></span>
      <span class="run"><i data-lucide="play"></i><span class="t" lang="en">Run</span><span class="t" lang="ja">実行</span></span></a></li>`);
  });
  icons();
}
document.addEventListener("click", (ev) => {
  const a = ev.target.closest("a.sample[data-sample]");
  if (!a || !window.JizenTrace) return;
  ev.preventDefault();
  runSample(a.dataset.sample, a);
});

// ---------- system check ----------
const ST = () => ({ ok: "OK", warn: L("Fallback", "代替中"), fail: L("Failed", "失敗") });
async function selftest() {
  const btn = $("#selftest-btn");
  const ul = $("#selftest");
  btn.setAttribute("aria-busy", "true");
  btn.disabled = true;
  ul.hidden = false;
  ul.innerHTML = `<li><span class="st"><i class="spin" data-lucide="loader-circle"></i>${L("Checking", "確認中")}</span><span>${L("Calling every model and Neo4j at once", "各モデルとNeo4jを同時に呼び出しています")}</span><em></em></li>`;
  icons();
  const t0 = Date.now();
  const rows = await getJSON("/api/selftest");
  btn.removeAttribute("aria-busy");
  btn.disabled = false;
  if (!rows) { ul.innerHTML = `<li class="fail"><span class="st">${L("Failed", "失敗")}</span><span>${L("The system check did not answer", "動作確認が応答しません")}</span><em></em></li>`; return; }
  ul.innerHTML = rows.map((r) => {
    const status = r.status || (r.ok ? "ok" : "fail");
    const detail = typeof r.detail === "string" ? r.detail : (r.detail ? JSON.stringify(r.detail) : "");
    const ico = { ok: "circle-check", warn: "triangle-alert", fail: "circle-x" }[status] || "circle";
    return `<li class="${esc(status)}"><span class="st"><i data-lucide="${ico}"></i>${ST()[status] || esc(status)}</span>
      <span>${esc(L(r.name_en, r.name_ja || r.name_en))}<small>${esc(r.model || "")}${detail ? `: ${esc(detail)}` : ""}</small></span>
      <em>${r.ms != null ? (r.ms / 1000).toFixed(1) + " s" : ""}</em></li>`;
  }).join("") + `<li><span class="st">${L("Total", "合計")}</span><span>${rows.filter((r) => (r.status || (r.ok ? "ok" : "fail")) !== "fail").length} / ${rows.length} ${L("working", "正常")}</span><em>${((Date.now() - t0) / 1000).toFixed(1)} s</em></li>`;
  icons();
}
$("#selftest-btn").addEventListener("click", selftest);

// ---------- the measured table: refresh the figures from /static/ablation.json ----------
async function ablation() {
  const a = await getJSON("/static/ablation.json");
  if (!a || !Array.isArray(a.rows)) return;
  a.rows.forEach((r) => {
    const tr = document.querySelector(`#ablation tr[data-row="${CSS.escape(r.id)}"]`);
    if (!tr) return;
    const td = tr.querySelectorAll("td.num");
    if (td.length < 4) return;
    td[0].textContent = r.green; td[1].textContent = r.questions; td[2].textContent = r.silent_errors; td[3].textContent = yen(r.missed_jpy);
    td[2].classList.toggle("bad", r.silent_errors > 0); td[3].classList.toggle("bad", r.missed_jpy > 0);
    if (Array.isArray(r.details) && r.details.length) tr.title = r.details.join("\n");
  });
}

// ---------- global: the same valuation rule in every port, one country at a time ----------
let COUNTRIES = {};
function countryCard(c) {
  const cif = c.basis === "CIF";
  return `<header class="cc-head"><span class="cc-code">${esc(c.code)}</span><h3><span class="t" lang="en">${esc(c.name_en)}</span><span class="t" lang="ja">${esc(c.name_ja)}</span></h3>
      ${c.verified ? `<span class="cc-tag ok"><i data-lucide="badge-check"></i>${L("verified", "確認済み")}</span>` : `<span class="cc-tag un"><i data-lucide="circle-help"></i>${L("unverified", "未検証")}</span>`}</header>
    <div class="cc-basis ${cif ? "cif" : "fob"}">
      <div class="bv"><span class="bv-goods">${L("goods", "商品")}</span><span class="bv-fr">${L("freight", "運賃")}</span><span class="bv-ins">${L("ins.", "保険")}</span></div>
      <p><b>${esc(c.basis)}</b> ${cif ? L("value includes freight and insurance: Jizen asks you to add them to a FOB invoice.", "運賃・保険料を含む価格: FOBインボイスなら加算を確認します。")
        : L("value leaves international freight out: Jizen asks you to deduct it from a CIF invoice.", "国際運賃を含まない価格: CIFインボイスなら控除を確認します。")}</p>
    </div>
    <dl class="cc-grid">
      <div><dt><i data-lucide="hash"></i>${L("National code", "国内コード")}</dt><dd><b>${esc(c.national_digits)}</b> ${L("digits", "桁")}<small>${esc(L(c.code_name_en, c.code_name_ja))}</small></dd></div>
      <div><dt><i data-lucide="send"></i>${L("Filing system", "申告システム")}</dt><dd>${esc(c.filing)}</dd></div>
      <div><dt><i data-lucide="scale"></i>${L("Law (assists, royalties)", "法令 (加算要素)")}</dt><dd>${esc(L(c.law_en, c.law_ja))}</dd></div>
      <div><dt><i data-lucide="landmark"></i>${L("Authority", "当局")}</dt><dd>${esc(L(c.authority_en, c.authority_ja))}</dd></div>
    </dl>
    ${c.case_en ? `<p class="cc-case"><i data-lucide="quote"></i><span>${esc(L(c.case_en, c.case_ja))}</span></p>` : ""}
    ${c.note_en ? `<p class="cc-note"><i data-lucide="info"></i>${esc(L(c.note_en, c.note_ja))}</p>` : ""}`;
}
let currentCountry = null;
function pickCountry(code, fromRoute) {
  const c = COUNTRIES[code];
  if (!c) return;
  currentCountry = code;
  document.querySelectorAll("#country-seg button[data-c]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.c === code)));
  document.querySelectorAll(".route-ports li").forEach((li) => li.classList.toggle("on", li.dataset.c === code));
  const card = $("#country-card");
  card.classList.remove("swap"); void card.offsetWidth; card.classList.add("swap");
  card.innerHTML = countryCard(c);
  icons();
  document.dispatchEvent(new CustomEvent("jizen:country", { detail: code }));
}
async function globalSection() {
  const d = await getJSON("/api/countries");
  const seg = document.querySelector("#country-seg .seg-btns");
  if (!d || !Array.isArray(d.countries) || !seg) { const g = $("#global .globe-left"); if (g) g.querySelector(".seg").hidden = true; return; }
  COUNTRIES = Object.fromEntries(d.countries.map((c) => [c.code, c]));
  seg.innerHTML = d.countries.map((c) => `<button type="button" data-c="${esc(c.code)}" aria-pressed="false" title="${esc(c.name_en)} / ${esc(c.name_ja)}"><b>${esc(c.code)}</b><small>${esc(c.basis)}</small></button>`).join("");
  seg.addEventListener("click", (ev) => { const b = ev.target.closest("button[data-c]"); if (b) pickCountry(b.dataset.c); });
  // ports along the route line
  const path = document.getElementById("route-path");
  const ports = $(".route-ports");
  if (path && ports) {
    const len = path.getTotalLength();
    ports.innerHTML = d.countries.map((c, i) => {
      const p = path.getPointAtLength(len * (0.04 + 0.92 * i / Math.max(1, d.countries.length - 1)));
      return `<li data-c="${esc(c.code)}" style="left:${(p.x / 12).toFixed(2)}%;top:${(p.y / 1.2).toFixed(2)}%"><button type="button" aria-label="${esc(c.name_en)}"><i></i><b>${esc(c.code)}</b></button></li>`;
    }).join("") + `<li class="ship" aria-hidden="true"><i data-lucide="ship"></i></li>`;
    ports.addEventListener("click", (ev) => { const li = ev.target.closest("li[data-c]"); if (li) pickCountry(li.dataset.c, true); });
    const ship = ports.querySelector(".ship");
    if (!REDUCED && ship) {
      const t0 = performance.now();
      (function sail(t) {
        const k = ((t - t0) / 14000) % 1;
        const p = path.getPointAtLength(len * k);
        ship.style.left = (p.x / 12) + "%"; ship.style.top = (p.y / 1.2) + "%";
        requestAnimationFrame(sail);
      })(t0);
    } else if (ship) ship.hidden = true;
  }
  pickCountry(d.default || d.countries[0].code);
  // re-render the card text when the language changes
  new MutationObserver(() => { if (currentCountry) { $("#country-card").innerHTML = countryCard(COUNTRIES[currentCountry]); icons(); } })
    .observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
}
const gRun = $("#global-run");
if (gRun) gRun.addEventListener("click", () => {
  if (!window.JizenTrace) return;
  runSample(gRun.dataset.sample, gRun, { country: gRun.dataset.country, stage: $("#global-trace"), title: L("SET-C as a U.S. entry", "SET-C を米国の申告として") });
});

// ---------- plans: from /static/plans.json (roadmap items are labelled "next") ----------
async function plans() {
  const p = await getJSON("/static/plans.json");
  const box = $("#plans");
  if (!p || !Array.isArray(p.plans) || !box) return;
  const ico = { individual: "user", enterprise: "building-2" };
  box.innerHTML = p.plans.map((pl, i) => `<article class="plan reveal in${i ? " d1" : ""}" data-plan="${esc(pl.id)}">
    <span class="plan-ico"><i data-lucide="${ico[pl.id] || "briefcase"}"></i></span>
    <h3><span class="t" lang="en">${esc(pl.name_en)}</span><span class="t" lang="ja">${esc(pl.name_ja)}</span> <span lang="ja">${esc(pl.name_ja)}</span></h3>
    <p class="plan-for"><span class="t" lang="en">${esc(pl.for_en)}</span><span class="t" lang="ja">${esc(pl.for_ja)}</span></p>
    ${pl.start_en ? `<p class="plan-start"><i data-lucide="rocket"></i><span class="t" lang="en">${esc(pl.start_en)}</span><span class="t" lang="ja">${esc(pl.start_ja)}</span></p>` : ""}
    <ul>${(pl.features || []).map((f) => `<li class="${f.next ? "next" : ""}"><i data-lucide="${f.next ? "clock" : "check"}"></i><span><span class="t" lang="en">${esc(f.en)}</span><span class="t" lang="ja">${esc(f.ja)}</span></span>${f.next ? `<em>${L("next", "次に")}</em>` : ""}</li>`).join("")}</ul>
  </article>`).join("");
  icons();
}

// ---------- motion: reveal on scroll, numbers count up, steps light in turn, hero chips ----------
function reveal() {
  const els = document.querySelectorAll(".reveal:not(.in)");
  if (!("IntersectionObserver" in window) || REDUCED) { els.forEach((e) => e.classList.add("in")); return; }
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }), { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
  els.forEach((e) => io.observe(e));
}
function countUp() {
  const els = document.querySelectorAll("[data-count]");
  const fmt = (el, v) => {
    const dec = Number(el.dataset.dec || 0);
    let t = dec ? v.toFixed(dec) : Math.round(v).toString();
    if (el.dataset.sep) t = Number(t).toLocaleString("en-US");
    return (el.dataset.prefix || "") + t + (el.dataset.suffix || "");
  };
  const run = (el) => {
    const end = Number(el.dataset.count), t0 = performance.now(), dur = 1300;
    const step = (t) => { const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3); el.textContent = fmt(el, end * e); if (k < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  };
  if (!("IntersectionObserver" in window) || REDUCED) return;
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { run(e.target); io.unobserve(e.target); } }), { threshold: 0.6 });
  els.forEach((el) => { el.textContent = fmt(el, 0); io.observe(el); });
}
function stepsLoop() {
  const ol = $("#steps");
  if (!ol || REDUCED) { if (ol) ol.querySelectorAll("li").forEach((l) => l.classList.add("done")); return; }
  const lis = [...ol.querySelectorAll("li")];
  let i = 0, timer = null, visible = false;
  const tick = () => {
    if (!visible) return;
    if (i === lis.length) { timer = setTimeout(() => { lis.forEach((l) => l.classList.remove("on", "done")); i = 0; tick(); }, 2200); return; }
    lis.forEach((l, j) => { l.classList.toggle("on", j === i); if (j < i) l.classList.add("done"); });
    i++;
    timer = setTimeout(tick, 950);
  };
  new IntersectionObserver((es) => es.forEach((e) => { visible = e.isIntersecting; clearTimeout(timer); if (visible) tick(); }), { threshold: 0.4 }).observe(ol);
}
function heroChips() {
  const stage = $("#hero-stage");
  if (!stage) return;
  const chips = [...stage.querySelectorAll(".stage-chips li")];
  if (REDUCED) { chips.forEach((c) => c.classList.add("show")); return; }
  let i = 0;
  const tick = () => {
    if (i < chips.length) { chips[i].classList.add("show"); i++; setTimeout(tick, i === 2 ? 900 : 1300); }
    else setTimeout(() => { chips.forEach((c) => c.classList.remove("show")); i = 0; setTimeout(tick, 900); }, 3600);
  };
  setTimeout(tick, 700);
}
function scrollProgress() {
  const bar = document.querySelector(".scroll-progress i");
  if (!bar) return;
  const on = () => { const h = document.documentElement; const k = h.scrollTop / Math.max(1, h.scrollHeight - h.clientHeight); bar.style.transform = `scaleX(${k})`; };
  document.addEventListener("scroll", on, { passive: true });
  on();
}
document.querySelectorAll("tr[data-arch-remove]").forEach((tr) => tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); tr.click(); } }));

icons();
reveal();
countUp();
stepsLoop();
heroChips();
scrollProgress();
liveModels();
modelWhy();
loadSamples();
ablation();
plans();
globalSection();

// ---------- why each model: one line per model row, plus the measured two-reader case (from the test run) ----------
async function modelWhy() {
  const r = await getJSON("/static/content/results.json");
  const models = (r && r.models) || [];
  models.forEach((m) => {
    const code = document.querySelector(`.agents code[data-model="${m.id}"]`);
    const li = code && code.closest("li");
    if (!li || li.querySelector(".ag-why")) return;
    const ms = m.measured || {};
    const chips = [];
    if (ms.numbers_correct != null) chips.push([`${(ms.numbers_correct * 100).toFixed(1)}% numbers right`, `数値正解 ${(ms.numbers_correct * 100).toFixed(1)}%`]);
    if (ms.median_read_s != null) chips.push([`${ms.median_read_s} s median`, `中央値 ${ms.median_read_s}秒`]);
    const div = document.createElement("div");
    div.className = "ag-why";
    div.innerHTML = `<span class="ag-why-l"><i data-lucide="lightbulb"></i><span class="t" lang="en">Why this model</span><span class="t" lang="ja">このモデルの理由</span></span>
      <span class="ag-why-t"><span class="t" lang="en">${esc(m.why_en)}</span><span class="t" lang="ja">${esc(m.why_ja)}</span></span>
      ${chips.length ? `<span class="ag-why-m">${chips.map(([en, ja]) => `<b><span class="t" lang="en">${esc(en)}</span><span class="t" lang="ja">${esc(ja)}</span></b>`).join("")}</span>` : ""}`;
    li.appendChild(div);
  });
  const b = (models.find((m) => m.id === "reader_b") || {}).measured;
  const a = (models.find((m) => m.id === "reader_a") || {}).measured;
  const p = $("#two-readers");
  if (p && b && b.lines_read_by_both) {
    const pa = a && a.numbers_correct != null ? Math.round(a.numbers_correct * 100) : null;
    const pb = b.numbers_correct != null ? Math.round(b.numbers_correct * 100) : null;
    p.innerHTML = `<i data-lucide="git-compare-arrows"></i><span><span class="t" lang="en"><b>Why two readers from two vendors:</b> each is ${pa ?? pb}% right on its own, but they miss different lines. All ${b.disagreements} times they disagreed, one of them had misread${b.disagreements_that_were_real_misreads === b.disagreements ? "" : ` (${b.disagreements_that_were_real_misreads} real)`}. On ${b.lines_read_by_both} lines read by both, they agreed on a wrong number <b>${b.lines_where_both_agreed_on_wrong_numbers} times</b>. So a line is green only when both agree.</span><span class="t" lang="ja"><b>別ベンダーの2つの読み取りを使う理由:</b> 単独ではどちらも約${pa ?? pb}%正解ですが、間違える行が違います。意見が割れた${b.disagreements}回はすべて、どちらかの読み間違いでした。両方が読んだ${b.lines_read_by_both}行で、2つがそろって同じ誤った数字を返したのは<b>${b.lines_where_both_agreed_on_wrong_numbers}回</b>。だから両方が一致した行だけを緑にします。</span></span>`;
    p.hidden = false;
  }
  icons();
}
