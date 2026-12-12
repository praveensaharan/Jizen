/* Home: who buys, where we stand, what breaks at scale. Renders #hm-root from content/customers.json,
   competitors.json and scale.json (written in jizen/static/content/). Bilingual through paired .t spans,
   like the rest of the home page. The full versions live on /market. */
"use strict";
(function () {
  const root = document.getElementById("hm-root");
  if (!root) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const T = (en, ja) => `<span class="t" lang="en">${esc(en)}</span><span class="t" lang="ja">${esc(ja ?? en)}</span>`;
  const TT = (o) => T(o && o.en, o && o.ja);
  const ic = (n) => `<i data-lucide="${esc(n)}"></i>`;
  const icons = () => { if (window.lucide) window.lucide.createIcons({ attrs: { "stroke-width": 1.75 } }); };
  const REDUCED = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const JA = () => document.documentElement.lang === "ja";
  const num = (v) => Number(v).toLocaleString("en-US");
  const get = (u) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);

  function sizeText(s) {
    if (!s || s.value == null) return { v: "—", en: (s && s.unit_en) || "", ja: (s && s.unit_ja) || "" };
    const v = s.value >= 1e6 ? (s.value / 1e6).toLocaleString("en-US", { maximumFractionDigits: 0 }) + "M" : num(s.value);
    return { v, en: s.unit_en, ja: s.unit_ja };
  }

  // ---------- customers: bubble chart (pain × willingness to pay, size = reach) + list ----------
  function customers(c) {
    const segs = [...c.segments].sort((a, b) => a.priority - b.priority);
    const W = 560, H = 380, m = { l: 52, r: 24, t: 20, b: 46 };
    const x = (v) => m.l + ((v - 0.5) / 5) * (W - m.l - m.r);
    const y = (v) => H - m.b - ((v - 0.5) / 5) * (H - m.t - m.b);
    const r = (v) => 9 + v * 6;
    // segments that share a (pain, wtp) point are nudged apart horizontally so both stay visible
    const seen = {};
    const pos = segs.map((s) => {
      const k = s.pain_score + "," + s.wtp_score;
      seen[k] = (seen[k] || 0) + 1;
      return { s, k };
    });
    const count = {}; pos.forEach((p) => { count[p.k] = (count[p.k] || 0) + 1; });
    const idx = {};
    pos.forEach((p) => {
      const n = count[p.k], i = (idx[p.k] = (idx[p.k] ?? -1) + 1);
      p.px = x(p.s.pain_score + (n > 1 ? (i - (n - 1) / 2) * 0.5 : 0));
      p.py = y(p.s.wtp_score);
      p.rad = r(p.s.reach_score);
    });
    const ticks = [1, 2, 3, 4, 5];
    const grid = ticks.map((t) => `<line x1="${x(t)}" x2="${x(t)}" y1="${m.t}" y2="${H - m.b}"/><line x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}"/>`).join("");
    const axis = ticks.map((t) => `<text x="${x(t)}" y="${H - m.b + 18}" text-anchor="middle">${t}</text><text x="${m.l - 12}" y="${y(t) + 4}" text-anchor="end">${t}</text>`).join("");
    const ch = c.chart || {};
    const zone = `<rect class="hm-zone" x="${x(3.5)}" y="${y(5.5)}" width="${x(5.5) - x(3.5)}" height="${y(3.5) - y(5.5)}" rx="10"/>
      <text class="hm-zone-l" x="${x(5.5)}" y="${y(5.5) - 6}" text-anchor="end"><tspan class="t" lang="en">START HERE</tspan><tspan class="t" lang="ja">ここから</tspan></text>`;
    // label side: away from the right edge, and away from a neighbour on the same row
    const dots = pos.map((p, i) => {
      const left = p.px > x(3.5) || pos.some((q) => q !== p && Math.abs(q.py - p.py) < 1 && q.px > p.px && q.px - p.px < 260);
      const lx = left ? p.px - p.rad - 8 : p.px + p.rad + 8;
      const anchor = left ? "end" : "start";
      return `<g class="hm-dot" tabindex="0" role="img" data-seg="${esc(p.s.id)}" style="--i:${i}"
          aria-label="${esc(p.s.name_en)} / ${esc(p.s.name_ja)}: pain ${p.s.pain_score}, willingness to pay ${p.s.wtp_score}, reach ${p.s.reach_score}">
        <circle cx="${p.px}" cy="${p.py}" r="${p.rad}"/>
        <text class="hm-rank" x="${p.px}" y="${p.py + 4}" text-anchor="middle">${p.s.priority}</text>
        <text x="${lx}" y="${p.py + 4}" text-anchor="${anchor}"><tspan class="t" lang="en">${esc(p.s.name_en)}</tspan><tspan class="t" lang="ja">${esc(p.s.name_ja)}</tspan></text>
      </g>`;
    }).join("");
    const xl = ch.x_label || { en: "Pain (1–5)", ja: "課題の大きさ (1〜5)" };
    const yl = ch.y_label || { en: "Willingness to pay (1–5)", ja: "支払意欲 (1〜5)" };
    const rl = ch.r_label || { en: "Bubble size: how easily we reach them", ja: "円の大きさ: 到達しやすさ" };
    const svg = `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="Customer segments: pain against willingness to pay">
      <g class="hm-grid">${grid}</g>${zone}<g class="hm-axis">${axis}</g>
      <text class="hm-axis-l" x="${(m.l + W - m.r) / 2}" y="${H - 8}" text-anchor="middle"><tspan class="t" lang="en">${esc(xl.en)} →</tspan><tspan class="t" lang="ja">${esc(xl.ja)} →</tspan></text>
      <text class="hm-axis-l" transform="translate(14 ${(m.t + H - m.b) / 2}) rotate(-90)" text-anchor="middle"><tspan class="t" lang="en">${esc(yl.en)} →</tspan><tspan class="t" lang="ja">${esc(yl.ja)} →</tspan></text>
      ${dots}</svg>`;
    const list = segs.map((s) => {
      const z = sizeText(s.size);
      return `<li class="hm-seg" data-seg="${esc(s.id)}">
        <span class="hm-seg-ico">${ic(s.icon || "users")}</span>
        <span><b><span class="hm-rankb">${s.priority}</span>${T(s.name_en, s.name_ja)}${s.plan_id ? `<span class="hm-plan">${esc(s.plan_id === "enterprise" ? "Enterprise" : "Individual")}</span>` : ""}</b>
          <span class="hm-persona">${T(s.persona_en, s.persona_ja)}</span></span>
        <span class="hm-size"><strong>${esc(z.v)}</strong><small>${T(z.en, z.ja)}</small></span>
      </li>`;
    }).join("");
    return `<div class="hm-cust">
      <div>
        <div class="hm-chart reveal" id="hm-chart">${svg}<div class="hm-tip" id="hm-tip" role="tooltip"></div></div>
        <div class="hm-axes-note"><span>${TT(rl)}</span><span>${T("Scores are our judgement, not survey data", "スコアは当チームの判断 (調査データではありません)")}</span></div>
        ${ch.note_en ? `<p class="hm-note">${T(ch.note_en, ch.note_ja)}</p>` : ""}
      </div>
      <div>
        <h3 class="hm-h3">${ic("users")}${T("Who would pay", "誰が払うか")}</h3>
        <ul class="hm-segs">${list}</ul>
        <a class="hm-more" href="/market#customers">${T("All segments, sizes and sources", "全セグメント・規模・出典を見る")}${ic("arrow-right")}</a>
      </div>
    </div>`;
  }
  function wireCustomers(c) {
    const chart = document.getElementById("hm-chart");
    const tip = document.getElementById("hm-tip");
    if (!chart || !tip) return;
    const byId = Object.fromEntries(c.segments.map((s) => [s.id, s]));
    const on = (id, show, ev) => {
      root.querySelectorAll(`[data-seg="${CSS.escape(id)}"]`).forEach((e) => e.classList.toggle("is-on", show));
      if (!show) { tip.classList.remove("on"); return; }
      const s = byId[id], z = sizeText(s.size);
      tip.innerHTML = `<b>${esc(JA() ? s.name_ja : s.name_en)}</b><span class="hm-tip-k">${esc(JA() ? s.persona_ja : s.persona_en)}</span>
        <div>${esc(z.v)} ${esc(JA() ? z.ja : z.en)}</div>
        <div class="hm-tip-row"><span>${JA() ? "課題" : "Pain"} ${s.pain_score}</span><span>${JA() ? "支払意欲" : "WTP"} ${s.wtp_score}</span><span>${JA() ? "到達" : "Reach"} ${s.reach_score}</span></div>`;
      const dot = chart.querySelector(`.hm-dot[data-seg="${CSS.escape(id)}"] circle`);
      if (!dot) return;
      const cr = chart.getBoundingClientRect(), dr = dot.getBoundingClientRect();
      let left = dr.left - cr.left + dr.width / 2 + 14, top = dr.top - cr.top - 10;
      if (left + 290 > cr.width) left = dr.left - cr.left - 290 - 8;
      tip.style.left = Math.max(8, left) + "px";
      tip.style.top = Math.max(8, top) + "px";
      tip.classList.add("on");
    };
    root.querySelectorAll(".hm-dot, .hm-seg").forEach((el) => {
      const id = el.dataset.seg;
      el.addEventListener("mouseenter", () => on(id, true));
      el.addEventListener("mouseleave", () => on(id, false));
      el.addEventListener("focus", () => on(id, true));
      el.addEventListener("blur", () => on(id, false));
    });
  }

  // ---------- competitors: matrix + our strengths and gaps ----------
  const SC = {
    2: `<svg class="hm-sc s2" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6.2"/><circle class="hm-fill" cx="8" cy="8" r="6.2"/></svg>`,
    1: `<svg class="hm-sc s1" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6.2"/><path class="hm-fill" d="M8 1.8a6.2 6.2 0 0 1 0 12.4z"/></svg>`,
    0: `<svg class="hm-sc s0" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6.2"/></svg>`,
  };
  const SC_LABEL = { 2: ["core feature", "主要機能"], 1: ["partial or in development", "一部・開発中"], 0: ["no public claim", "公開情報に記載なし"] };
  function competitors(k) {
    const mx = k.matrix;
    const byId = Object.fromEntries(k.competitors.map((x) => [x.id, x]));
    const head = `<tr><th scope="col"></th>${mx.criteria.map((cr) => `<th scope="col">${T(cr.en, cr.ja)}</th>`).join("")}</tr>`;
    const rows = mx.rows.map((row) => {
      const comp = byId[row.competitor_id];
      const us = row.competitor_id === "jizen";
      const sub = us ? T("this demo", "このデモ") : comp ? TT(comp.kind) : "";
      return `<tr class="${us ? "hm-us" : ""}"><th scope="row">${esc(row.name)}<small>${sub}</small></th>${mx.criteria.map((cr) => {
        const v = row.scores[cr.id] ?? 0;
        return `<td title="${esc(cr.en)}: ${esc(SC_LABEL[v][0])} / ${esc(SC_LABEL[v][1])}"><span class="visually-hidden">${v}/2</span>${SC[v]}</td>`;
      }).join("")}</tr>`;
    }).join("");
    const legend = [2, 1, 0].map((v) => `<span>${SC[v]}${T(SC_LABEL[v][0], SC_LABEL[v][1])}</span>`).join("");
    const top = (arr) => arr.slice(0, 4);
    return `<div class="hm-tablewrap reveal"><table class="hm-matrix"><thead>${head}</thead><tbody>${rows}</tbody></table></div>
      <div class="hm-legend">${legend}</div>
      ${mx.note ? `<p class="hm-note">${TT(mx.note)}</p>` : ""}
      <div class="hm-sg">
        <div class="hm-win reveal"><h3 class="hm-h3">${ic("trophy")}${T("Where we lead", "勝っているところ")}</h3>
          <ul>${top(k.us.strengths).map((s) => `<li>${ic("circle-check")}<span>${TT(s)}</span></li>`).join("")}</ul></div>
        <div class="hm-lag reveal d1"><h3 class="hm-h3">${ic("construction")}${T("Where we lag, honestly", "正直に言うと、負けているところ")}</h3>
          <ul>${top(k.us.gaps).map((s) => `<li>${ic("circle-minus")}<span>${TT(s)}</span></li>`).join("")}</ul></div>
      </div>
      <a class="hm-more" href="/market#competitors">${T("Every competitor, with sources", "全競合と出典を見る")}${ic("arrow-right")}</a>`;
  }

  // ---------- scale: the challenges that bite first ----------
  const SEV = { high: ["High", "高", "triangle-alert"], med: ["Medium", "中", "circle-alert"], low: ["Low", "低", "info"] };
  const WHEN = { now: ["Now", "今すぐ"], "6m": ["Within 6 months", "6か月以内"], "12m+": ["12 months+", "12か月以降"] };
  function scale(s) {
    const order = { high: 0, med: 1, low: 2 }, worder = { now: 0, "6m": 1, "12m+": 2 };
    const list = [...s.challenges].sort((a, b) => order[a.severity] - order[b.severity] || worder[a.when] - worder[b.when]).slice(0, 6);
    const cards = list.map((c, i) => {
      const sv = SEV[c.severity] || SEV.med, wn = WHEN[c.when] || [c.when, c.when];
      return `<article class="hm-chal reveal${i % 3 ? " d" + (i % 3) : ""}">
        <div class="hm-chal-top"><span class="hm-chal-ico">${ic(c.icon || "circle-dot")}</span><h4>${T(c.title_en, c.title_ja)}</h4></div>
        <div class="hm-chips"><span class="hm-chip sev-${esc(c.severity)}">${ic(sv[2])}${T(sv[0], "影響 " + sv[1])}</span><span class="hm-chip">${ic("clock")}${T(wn[0], wn[1])}</span></div>
        <p>${T(c.problem_en, c.problem_ja)}</p>
        <details><summary>${ic("chevron-right")}${T("What we would do", "対策")}</summary><p>${T(c.mitigation_en, c.mitigation_ja)}</p></details>
      </article>`;
    }).join("");
    return `<div class="hm-chals">${cards}</div>
      ${s.note ? `<p class="hm-note">${TT(s.note)}</p>` : ""}
      <a class="hm-more" href="/market#scale">${T(`All ${s.challenges.length} challenges and sources`, `全${s.challenges.length}件の課題と出典を見る`)}${ic("arrow-right")}</a>`;
  }

  function reveal() {
    const els = root.querySelectorAll(".reveal:not(.in)");
    if (!("IntersectionObserver" in window) || REDUCED) { els.forEach((e) => e.classList.add("in")); return; }
    const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }),
      { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
    els.forEach((e) => io.observe(e));
  }

  async function boot() {
    const [cust, comp, sc] = await Promise.all([get("/static/content/customers.json"), get("/static/content/competitors.json"), get("/static/content/scale.json")]);
    const tabs = [];
    if (cust) tabs.push({ id: "customers", icon: "users", en: "Customers", ja: "顧客", n: cust.segments.length, html: () => customers(cust), wire: () => wireCustomers(cust) });
    if (comp) tabs.push({ id: "competitors", icon: "swords", en: "Competitors", ja: "競合", n: comp.competitors.length, html: () => competitors(comp) });
    if (sc) tabs.push({ id: "scale", icon: "trending-up", en: "Challenges at scale", ja: "拡大時の課題", n: sc.challenges.length, html: () => scale(sc) });
    if (!tabs.length) {
      root.innerHTML = `<p class="hm-note">${T("Could not load the market notes.", "市場の資料を読み込めませんでした。")} <a href="/market">/market</a></p>`;
      return;
    }
    root.innerHTML = `<div class="hm-tabs" role="tablist" aria-label="Market / 市場">${tabs.map((t, i) =>
      `<button class="hm-tab" type="button" role="tab" id="hm-tab-${t.id}" aria-controls="hm-p-${t.id}" aria-selected="${i === 0}" tabindex="${i === 0 ? 0 : -1}">${ic(t.icon)}${T(t.en, t.ja)}<span class="hm-n">${t.n}</span></button>`).join("")}</div>
      ${tabs.map((t, i) => `<div class="hm-panel" role="tabpanel" id="hm-p-${t.id}" aria-labelledby="hm-tab-${t.id}"${i ? " hidden" : ""}>${t.html()}</div>`).join("")}`;
    tabs.forEach((t) => t.wire && t.wire());
    const btns = [...root.querySelectorAll(".hm-tab")];
    const select = (b) => {
      btns.forEach((x) => { const on = x === b; x.setAttribute("aria-selected", String(on)); x.tabIndex = on ? 0 : -1; });
      root.querySelectorAll(".hm-panel").forEach((p) => { p.hidden = p.id !== b.getAttribute("aria-controls"); });
      reveal();
    };
    btns.forEach((b, i) => {
      b.addEventListener("click", () => select(b));
      b.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
        const n = btns[(i + (e.key === "ArrowRight" ? 1 : btns.length - 1)) % btns.length];
        n.focus(); select(n);
      });
    });
    icons();
    reveal();
  }
  boot();
})();
