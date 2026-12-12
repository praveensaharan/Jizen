/* /market: who Jizen is for (glossary, import chain, segments + bubble chart), competitors (ahead/lag, matrix, cards),
   challenges at scale, and measured results. Content comes from /static/content/*.json; this file only renders it.
   Bilingual by paired spans (.t[lang]) so the language toggle never re-renders. Lucide SVG icons only. */
"use strict";
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const JA = () => document.documentElement.lang === "ja";
  const T = (en, ja) => `<span class="t" lang="en">${esc(en)}</span><span class="t" lang="ja">${esc(ja ?? en)}</span>`;
  const TT = (o) => (o ? T(o.en, o.ja) : "");
  const ic = (n, cls = "") => `<i data-lucide="${esc(n)}"${cls ? ` class="${cls}"` : ""}></i>`;
  const icons = () => { if (window.lucide) window.lucide.createIcons({ attrs: { "stroke-width": 1.75 } }); };
  const REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const num = (n) => Number(n).toLocaleString("en-US");
  const pct = (v) => (v == null ? "–" : `${Math.round(v * 1000) / 10}%`);
  const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (e) { return "source"; } };
  const getJSON = async (u) => { try { const r = await fetch(u, { cache: "no-cache" }); return r.ok ? await r.json() : null; } catch (e) { return null; } };

  // ---------- language toggle, scroll progress ----------
  // On /market this file owns the language toggle and the scroll bar; on the home page home.js does, and these
  // sections only follow the language (the bubble chart redraws, everything else is paired spans).
  const OWN = document.body.classList.contains("page-market");
  const toggle = $("#lang-toggle");
  if (OWN && toggle) {
    toggle.setAttribute("aria-pressed", String(JA()));
    toggle.addEventListener("click", () => {
      document.documentElement.lang = JA() ? "en" : "ja";
      toggle.setAttribute("aria-pressed", String(JA()));
      try { localStorage.setItem("jizen-lang", document.documentElement.lang); } catch (e) { /* private mode */ }
    });
    const bar = $(".scroll-progress i");
    const onScroll = () => { const h = document.documentElement; bar.style.transform = `scaleX(${h.scrollTop / Math.max(1, h.scrollHeight - h.clientHeight)})`; };
    document.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }
  new MutationObserver(() => { if (lastBubble) drawBubble(lastBubble); }).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });

  // ---------- motion helpers ----------
  let io = null;
  function reveal() {
    const els = $$(".reveal:not(.in)");
    if (!("IntersectionObserver" in window) || REDUCED) { els.forEach((e) => e.classList.add("in")); return; }
    io = io || new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { const t = e.target; t.classList.add("in"); io.unobserve(t); setTimeout(() => t.classList.add("settled"), 1400); } }), { threshold: 0.1, rootMargin: "0px 0px -40px 0px" });
    els.forEach((e) => io.observe(e));
  }
  function countUp(root = document) {
    const els = $$("[data-count]:not([data-counted])", root);
    const fmt = (el, v) => {
      const dec = Number(el.dataset.dec || 0);
      const t = dec ? v.toFixed(dec) : Math.round(v).toLocaleString("en-US");
      return (el.dataset.prefix || "") + t + (el.dataset.suffix || "");
    };
    const run = (el) => {
      const end = Number(el.dataset.count), t0 = performance.now(), dur = 1200;
      const step = (t) => { const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3); el.textContent = fmt(el, end * e); if (k < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    };
    els.forEach((el) => el.setAttribute("data-counted", ""));
    if (!("IntersectionObserver" in window) || REDUCED) { els.forEach((el) => (el.textContent = fmt(el, Number(el.dataset.count)))); return; }
    const o = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { run(e.target); o.unobserve(e.target); } }), { threshold: 0.5 });
    els.forEach((el) => { el.textContent = fmt(el, 0); o.observe(el); });
  }

  // ---------- words we use (our own copy: the terms a newcomer trips on) ----------
  const GLOSSARY = [
    { term: "通関士", en_term: "Licensed customs broker", read: "tsūkanshi", icon: "badge-check",
      en: "Passes a national exam, then reviews and signs each declaration. 8,372 in Japan.",
      ja: "国家試験に合格し、申告書を審査・記名する有資格者。国内8,372人。" },
    { term: "通関業者", en_term: "Customs broker firm", read: "tsūkan gyōsha", icon: "building-2",
      en: "A licensed company that files declarations for importers. 988 firms in Japan.",
      ja: "輸入者に代わって申告する許可を持つ会社。国内988社。" },
    { term: "輸入者", en_term: "Importer", read: "yunyūsha", icon: "factory",
      en: "Owns the goods and pays the duty, including the back tax when an audit finds an error.",
      ja: "貨物の持ち主で、関税を払う人。事後調査で誤りが見つかれば追徴税も払う。" },
    { term: "事後調査", en_term: "Post-clearance audit", read: "jigo chōsa", icon: "search-check",
      en: "Customs re-checks past declarations months later. 72.3% of audited importers had under-declared.",
      ja: "許可の数か月後に税関が過去の申告を調べること。調査対象の72.3%に申告漏れ等。" },
    { term: "加算要素", en_term: "Add-ons (US: assists)", read: "kasan yōso", icon: "hand-coins",
      en: "Money paid to the supplier outside the invoice, like moulds or free parts, that belongs in the customs value.",
      ja: "インボイス外で仕入先に払った金型代や無償提供部品など、課税価格に含めるべき費用。" },
    { term: "HSコード", en_term: "HS code", read: "Harmonized System", icon: "network",
      en: "The world's product classification. The first 6 digits are shared by 212 economies; Japan adds 3, the US 4.",
      ja: "世界共通の品目分類。最初の6桁は212の国・地域で共通。日本は3桁、米国は4桁を追加。" },
    { term: "CIF / FOB", en_term: "CIF / FOB", read: "valuation basis", icon: "ship",
      en: "Whether freight and insurance are in the customs value. Japan, the EU and the UK include them (CIF); the US does not (FOB).",
      ja: "運賃・保険料を課税価格に含めるか。日本・EU・英国は含む (CIF)、米国は含まない (FOB)。" },
  ];
  function renderGlossary() {
    if (!$("#glossary")) return;
    $("#glossary").innerHTML = GLOSSARY.map((g, i) => `
      <div class="gl" style="--i:${i}">
        <dt>${ic(g.icon)}<span class="gl-term">${T(g.en_term, g.term)}</span><span class="gl-read t" lang="en">${esc(g.read)}</span></dt>
        <dd>${T(g.en, g.ja)}</dd>
      </div>`).join("");
  }

  // ---------- where they sit in one import ----------
  const CHAIN = [
    { id: "supplier", icon: "factory", en: "Supplier", ja: "海外の仕入先", segs: [],
      who: ["Makes and ships the goods, and issues the invoice.", "商品を作って出荷し、インボイスを発行する。"],
      fear: ["Not their problem: the invoice is usually right.", "当事者ではない。インボイス自体はたいてい正しい。"],
      gives: ["Nothing to install. A phone photo of their invoice is enough.", "導入不要。インボイスをスマホで撮るだけ。"] },
    { id: "importer", icon: "building-2", en: "Importer", ja: "輸入者", segs: ["import_team", "self_filer", "ec_platform"],
      who: ["Owns the goods. Pays the supplier for the invoice, and sometimes separately for moulds or free parts.", "貨物の持ち主。インボイス代金のほか、金型代や無償部品を別に払うことがある。"],
      fear: ["Paying back tax and penalties when an audit finds an add-on that was left out.", "事後調査で加算漏れが見つかり、追徴税と加算税を払うこと。"],
      gives: ["Every payment made outside the invoice is kept per supplier and raised on the next declaration.", "インボイス外の支払いを仕入先ごとに記憶し、次の申告で必ず確認。"] },
    { id: "broker", icon: "badge-check", en: "Broker firm · licensed broker", ja: "通関業者 · 通関士", jizen: true, segs: ["broker_firm", "us_broker", "uk_declarant"],
      who: ["Turns the invoice into a declaration: codes, values, add-ons. A licensed broker reviews and signs it.", "インボイスを申告書にする (税番・価格・加算)。通関士が審査して記名。"],
      fear: ["Six times the volume with the same people, and a wrong declaration in their name.", "人数は同じで件数は6倍。自分の名前で誤った申告を出すこと。"],
      gives: ["Each line checked against this importer's own approvals; only new items become questions.", "各行をその輸入者の承認履歴と照合。新しい品目だけが質問になる。"] },
    { id: "customs", icon: "landmark", en: "Customs · NACCS", ja: "税関 · NACCS", segs: [],
      who: ["Receives the declaration electronically and grants the permit, often within hours.", "電子申告を受け、多くは数時間で許可。"],
      fear: ["Under-declared value that is only found later.", "後になって見つかる課税価格の申告漏れ。"],
      gives: ["A cleaner declaration: entry CSV today, direct filing next.", "より正確な申告。今は申告入力CSV、次は直接連携。"] },
    { id: "audit", icon: "search-check", en: "Audit, months later", ja: "数か月後の事後調査", segs: [],
      who: ["Customs re-checks past declarations at the importer's office.", "税関が輸入者を訪ね、過去の申告を調べる。"],
      fear: ["72.3% of audited importers had under-declared; ¥12.7bn collected in one year.", "調査対象の72.3%に申告漏れ等。1年で約127億円を追徴。"],
      gives: ["Who approved each line, and when: ready before the auditor asks.", "どの行を誰がいつ承認したか。調査官に聞かれる前に用意できる。"] },
  ];
  let segById = {};
  function renderChain() {
    const el = $("#chain");
    if (!el) return;
    el.innerHTML = `
      <ol class="ch-steps" role="tablist" aria-label="${JA() ? "輸入の流れ" : "Steps of one import"}">
        ${CHAIN.map((c, i) => `
          <li class="ch-step${c.jizen ? " ch-step--jizen" : ""}" style="--i:${i}">
            <button type="button" role="tab" id="ch-tab-${c.id}" aria-controls="ch-panel" aria-selected="false" data-step="${c.id}">
              <span class="ch-ico">${ic(c.icon)}</span>
              <span class="ch-n">${i + 1}</span>
              <span class="ch-name">${T(c.en, c.ja)}</span>
            </button>
            ${c.jizen ? `<span class="ch-jizen" aria-hidden="true">${ic("scan-line")}${T("Jizen checks here", "Jizenが確認")}<b>84%</b></span>` : ""}
          </li>`).join("")}
      </ol>
      <div class="ch-track" aria-hidden="true"><i class="ch-doc">${ic("file-text")}</i></div>
      <div class="ch-panel" id="ch-panel" role="tabpanel" aria-live="polite"></div>`;
    const pick = (id, focus) => {
      const c = CHAIN.find((x) => x.id === id);
      $$(".ch-steps button", el).forEach((b) => { const on = b.dataset.step === id; b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1; if (on && focus) b.focus(); });
      const segs = c.segs.map((s) => segById[s]).filter(Boolean);
      const p = $("#ch-panel");
      p.setAttribute("aria-labelledby", `ch-tab-${id}`);
      p.innerHTML = `
        <div class="chp-col"><h4>${ic("user-round")}${T("Who is here", "ここにいる人")}</h4><p>${T(c.who[0], c.who[1])}</p></div>
        <div class="chp-col"><h4>${ic("triangle-alert")}${T("What they fear", "困りごと")}</h4><p>${T(c.fear[0], c.fear[1])}</p></div>
        <div class="chp-col chp-col--give"><h4>${ic("sparkles")}${T("What Jizen gives them", "Jizenが渡すもの")}</h4><p>${T(c.gives[0], c.gives[1])}</p></div>
        ${segs.length ? `<div class="chp-segs"><span>${T("Customers here:", "この段階の顧客:")}</span>${segs.map((s) => `<a href="#seg-${esc(s.id)}" data-seg="${esc(s.id)}">${ic(s.icon)}${T(s.name_en, s.name_ja)}</a>`).join("")}</div>` : ""}`;
      p.classList.remove("swap"); void p.offsetWidth; p.classList.add("swap");
      icons();
    };
    el.addEventListener("click", (e) => { const b = e.target.closest(".ch-steps button"); if (b) pick(b.dataset.step); });
    el.addEventListener("keydown", (e) => {
      const b = e.target.closest(".ch-steps button"); if (!b) return;
      const i = CHAIN.findIndex((c) => c.id === b.dataset.step);
      const k = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
      if (k) { e.preventDefault(); pick(CHAIN[(i + k + CHAIN.length) % CHAIN.length].id, true); }
    });
    pick("broker");
  }

  // ---------- segments + bubble chart ----------
  const STAGE = (p) => (p <= 2 ? { en: "Now", ja: "今", cls: "now" } : p <= 4 ? { en: "Next", ja: "次", cls: "next" } : { en: "Later", ja: "後で", cls: "later" });
  const pips = (v) => `<span class="pips" aria-hidden="true">${[1, 2, 3, 4, 5].map((k) => `<i class="${k <= v ? "on" : ""}" style="--k:${k}"></i>`).join("")}</span>`;
  function renderSegments(c) {
    const segs = [...c.segments].sort((a, b) => a.priority - b.priority);
    segById = Object.fromEntries(segs.map((s) => [s.id, s]));
    $("#segments").innerHTML = segs.map((s, i) => {
      const st = STAGE(s.priority);
      const size = s.size || {};
      const sizeHtml = size.value == null
        ? `<span class="sz-v sz-v--na">–</span><span class="sz-u">${T(size.unit_en, size.unit_ja)}</span>`
        : `<span class="sz-v" data-count="${Number(size.value)}">${num(size.value)}</span><span class="sz-u">${T(size.unit_en, size.unit_ja)}</span>`;
      return `
      <article class="seg-card seg-card--${st.cls} reveal" id="seg-${esc(s.id)}" data-seg="${esc(s.id)}" style="--i:${i}" tabindex="-1">
        <header>
          <span class="seg-ico">${ic(s.icon)}</span>
          <div class="seg-names"><h4>${T(s.name_en, s.name_ja)}</h4><span class="seg-alt t" lang="ja">${esc(s.name_en)}</span></div>
          <span class="seg-stage">${T(st.en, st.ja)}<b>#${s.priority}</b></span>
        </header>
        <p class="seg-who">${T(s.who_en, s.who_ja)}</p>
        <p class="seg-persona">${ic("user-round")}${T(s.persona_en, s.persona_ja)}</p>
        <div class="seg-size">${sizeHtml}<small>${T(size.note_en, size.note_ja)}</small></div>
        <dl class="seg-scores">
          <div><dt>${T("Pain", "困りごと")}</dt><dd>${pips(s.pain_score)}<span class="sr">${s.pain_score}/5</span></dd></div>
          <div><dt>${T("Will pay", "支払意欲")}</dt><dd>${pips(s.wtp_score)}<span class="sr">${s.wtp_score}/5</span></dd></div>
          <div><dt>${T("Reach", "到達")}</dt><dd>${pips(s.reach_score)}<span class="sr">${s.reach_score}/5</span></dd></div>
        </dl>
        <details class="seg-more">
          <summary>${ic("chevron-down")}${T("Pain and pricing", "課題と価格")}</summary>
          <p><b>${T("Pain", "課題")}</b> ${T(s.pain_en, s.pain_ja)}</p>
          <p><b>${T("How they pay", "課金")}</b> ${T(s.pricing_en, s.pricing_ja)}</p>
          ${s.plan_id ? `<a class="inline-link" href="/#export">${ic("arrow-right")}${T(`Plan: ${s.plan_id === "enterprise" ? "Enterprise" : "Individual"}`, `プラン: ${s.plan_id === "enterprise" ? "企業・チーム" : "個人・小規模"}`)}</a>` : ""}
        </details>
      </article>`;
    }).join("");
    // the alt name flips with the language (the other language's name is "what we call them" there)
    $$(".seg-card").forEach((card) => {
      card.addEventListener("mouseenter", () => hiBubble(card.dataset.seg, true));
      card.addEventListener("mouseleave", () => hiBubble(card.dataset.seg, false));
    });
    $("#seg-rank").innerHTML = segs.map((s) => {
      const st = STAGE(s.priority);
      return `<li class="rk rk--${st.cls}" data-seg="${esc(s.id)}"><a href="#seg-${esc(s.id)}">
        <span class="rk-n">${s.priority}</span><span class="rk-ico">${ic(s.icon)}</span>
        <span class="rk-t"><b>${T(s.name_en, s.name_ja)}</b><small>${T(s.persona_en, s.persona_ja)}</small></span>
        <span class="rk-st">${T(st.en, st.ja)}</span></a></li>`;
    }).join("");
    $$("#seg-rank .rk").forEach((li) => {
      li.addEventListener("mouseenter", () => hiBubble(li.dataset.seg, true, true));
      li.addEventListener("mouseleave", () => hiBubble(li.dataset.seg, false, true));
      li.querySelector("a").addEventListener("click", (e) => { e.preventDefault(); const card = $(`#seg-${li.dataset.seg}`); card.scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "center" }); card.classList.remove("flash"); void card.offsetWidth; card.classList.add("flash"); });
    });
    $("#bubble-note").innerHTML = T(c.chart.note_en, c.chart.note_ja) + (c.note ? ` <span class="bc-judge">${TT(c.note)}</span>` : "");
    lastBubble = c;
    drawBubble(c);
    let rt = null;
    window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => drawBubble(c), 120); });
    // table view of the same data
    const tb = $("#bubble-table");
    tb.innerHTML = `<table class="mk-table"><thead><tr><th scope="col">${T("Customer", "顧客")}</th><th scope="col">${T("Pain", "困りごと")}</th><th scope="col">${T("Will pay", "支払意欲")}</th><th scope="col">${T("Reach", "到達")}</th><th scope="col">${T("Size", "規模")}</th><th scope="col">${T("Priority", "優先")}</th></tr></thead><tbody>${segs.map((s) => `<tr><th scope="row">${T(s.name_en, s.name_ja)}</th><td>${s.pain_score}</td><td>${s.wtp_score}</td><td>${s.reach_score}</td><td>${s.size && s.size.value != null ? `${num(s.size.value)} ${T(s.size.unit_en, s.size.unit_ja)}` : "–"}</td><td>#${s.priority}</td></tr>`).join("")}</tbody></table>`;
    $("#bubble-table-toggle").addEventListener("click", (e) => {
      const b = e.currentTarget, open = b.getAttribute("aria-expanded") !== "true";
      b.setAttribute("aria-expanded", String(open)); tb.hidden = !open;
    });
  }

  let lastBubble = null, bubbleDrawn = false;
  function drawBubble(c) {
    const wrap = $("#bubble");
    const W = Math.max(300, Math.round(wrap.clientWidth || 560));
    const narrow = W < 480;
    const H = Math.round(W * (narrow ? 0.95 : 0.62));
    const m = { l: narrow ? 40 : 56, r: 16, t: 18, b: narrow ? 44 : 52 };
    const x0 = 0.5, x1 = 5.6, y0 = 0.5, y1 = 5.6;
    const X = (v) => m.l + ((v - x0) / (x1 - x0)) * (W - m.l - m.r);
    const Y = (v) => H - m.b - ((v - y0) / (y1 - y0)) * (H - m.t - m.b);
    const R = (v) => (narrow ? 9 : 12) + v * (narrow ? 3.2 : 4.6);
    const segs = [...c.segments].sort((a, b) => a.priority - b.priority);
    // spread segments that share a score pair, so no bubble hides another
    const groups = {};
    segs.forEach((s) => { const k = `${s.pain_score},${s.wtp_score}`; (groups[k] = groups[k] || []).push(s); });
    const pos = {};
    Object.values(groups).forEach((g) => g.forEach((s, i) => {
      const off = g.length === 1 ? 0 : (i - (g.length - 1) / 2) * 0.46;
      const side = g.length > 1 ? (i === 0 ? "left" : "right") : s.pain_score >= 4.5 ? "left" : s.pain_score <= 1.5 ? "right" : "below";
      pos[s.id] = { x: s.pain_score + off, y: s.wtp_score, side };
    }));
    const ja = JA();
    const lab = (o) => (o ? (ja ? o.ja : o.en) : "");
    const grid = [1, 2, 3, 4, 5].map((v) => `
      <line class="bg-grid" x1="${X(v)}" x2="${X(v)}" y1="${Y(y0)}" y2="${Y(y1)}"/>
      <line class="bg-grid" x1="${X(x0)}" x2="${X(x1)}" y1="${Y(v)}" y2="${Y(v)}"/>
      <text class="bg-tick" x="${X(v)}" y="${Y(y0) + 18}" text-anchor="middle">${v}</text>
      <text class="bg-tick" x="${X(x0) - 10}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`).join("");
    const qx = X(3.5), qy = Y(3.5);
    const quad = `<rect class="bg-quad" x="${qx}" y="${Y(y1)}" width="${X(x1) - qx}" height="${qy - Y(y1)}" rx="10"/>
      <text class="bg-quad-l" x="${X(x1) - 10}" y="${qy - 10}" text-anchor="end">${esc(ja ? "ここから始める" : "Start here")}</text>`;
    const axes = `
      <line class="bg-axis" x1="${X(x0)}" x2="${X(x1)}" y1="${Y(y0)}" y2="${Y(y0)}"/>
      <line class="bg-axis" x1="${X(x0)}" x2="${X(x0)}" y1="${Y(y0)}" y2="${Y(y1)}"/>
      <text class="bg-label" x="${(X(x0) + X(x1)) / 2}" y="${H - 8}" text-anchor="middle">${esc(lab(c.chart.x_label))} →</text>
      <text class="bg-label" transform="translate(13 ${(Y(y0) + Y(y1)) / 2}) rotate(-90)" text-anchor="middle">${esc(lab(c.chart.y_label))} →</text>`;
    const dots = segs.map((s, i) => {
      const p = pos[s.id], cx = X(p.x), cy = Y(p.y), r = R(s.reach_score);
      const name = ja ? s.name_ja : s.name_en;
      const short = name.length > 26 ? name.slice(0, 25) + "…" : name;
      let tx = cx, ty = cy + r + 15, anchor = "middle";
      if (p.side === "left") { tx = cx - r - 6; ty = cy + 4; anchor = "end"; }
      if (p.side === "right") { tx = cx + r + 6; ty = cy + 4; anchor = "start"; }
      if (anchor === "middle") { const half = short.length * (ja ? 6.5 : 3.6); if (tx + half > W - 4) { anchor = "end"; tx = W - 4; } if (tx - half < m.l) { anchor = "start"; tx = m.l + 2; } }
      const first = s.priority === 1;
      return `<g class="bub${first ? " bub--first" : ""}" data-seg="${esc(s.id)}" tabindex="0" role="button" style="--i:${i}"
          aria-label="${esc(name)}: ${esc(ja ? "困りごと" : "pain")} ${s.pain_score}/5, ${esc(ja ? "支払意欲" : "willingness to pay")} ${s.wtp_score}/5, ${esc(ja ? "到達" : "reach")} ${s.reach_score}/5">
        <circle class="bub-hit" cx="${cx}" cy="${cy}" r="${Math.max(r, 14) + 4}"/>
        <circle class="bub-c" cx="${cx}" cy="${cy}" r="${r}" style="transform-origin:${cx}px ${cy}px"/>
        <text class="bub-n" x="${cx}" y="${cy + 4}" text-anchor="middle">${s.priority}</text>
        ${narrow ? "" : `<text class="bub-l" x="${tx}" y="${ty}" text-anchor="${anchor}">${esc(short)}</text>`}
      </g>`;
    }).join("");
    wrap.innerHTML = `<svg class="bubble-svg${bubbleDrawn || REDUCED ? " drawn" : ""}" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(ja ? "困りごと × 支払意欲の散布図。円の大きさは到達しやすさ。" : "Bubble chart of customer segments: pain against willingness to pay, bubble size is reach.")}">${quad}${grid}${axes}${dots}</svg>
      <p class="bubble-key">${ic("circle")}${T(`Bubble size: ${c.chart.r_label ? c.chart.r_label.en : "reach"}. The number is the priority${narrow ? ", as in the list below" : ""}.`, `円の大きさ: ${c.chart.r_label ? c.chart.r_label.ja : "到達しやすさ"}。数字は優先順位${narrow ? " (下の一覧と同じ)" : ""}。`)}</p>`;
    icons();
    const svg = $("svg", wrap);
    if (!bubbleDrawn && !REDUCED && "IntersectionObserver" in window) {
      const o = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { svg.classList.add("drawn"); bubbleDrawn = true; o.disconnect(); } }), { threshold: 0.35 });
      o.observe(svg);
    } else bubbleDrawn = true;
    const tip = $("#bubble-tip");
    const show = (g, ev) => {
      const s = segById[g.dataset.seg]; if (!s) return;
      tip.innerHTML = `<b>${esc(ja ? s.name_ja : s.name_en)}</b><span>${esc(ja ? s.who_ja : s.who_en)}</span>
        <span class="tip-row">${esc(ja ? "困りごと" : "Pain")} <b>${s.pain_score}</b> · ${esc(ja ? "支払意欲" : "Will pay")} <b>${s.wtp_score}</b> · ${esc(ja ? "到達" : "Reach")} <b>${s.reach_score}</b></span>`;
      tip.hidden = false;
      const r = g.querySelector(".bub-c").getBoundingClientRect();
      const tw = tip.offsetWidth, th = tip.offsetHeight;
      let left = r.left + r.width / 2 - tw / 2, top = r.top - th - 10;
      left = Math.max(8, Math.min(left, window.innerWidth - tw - 8));
      if (top < 8) top = r.bottom + 10;
      tip.style.left = `${left}px`; tip.style.top = `${top}px`;
      hiBubble(s.id, true, true);
    };
    const hide = (g) => { tip.hidden = true; hiBubble(g.dataset.seg, false, true); };
    $$(".bub", wrap).forEach((g) => {
      g.addEventListener("mouseenter", (e) => show(g, e));
      g.addEventListener("mouseleave", () => hide(g));
      g.addEventListener("focus", (e) => show(g, e));
      g.addEventListener("blur", () => hide(g));
      const go = () => { const card = $(`#seg-${g.dataset.seg}`); if (!card) return; card.scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "center" }); card.classList.remove("flash"); void card.offsetWidth; card.classList.add("flash"); };
      g.addEventListener("click", go);
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
  }
  function hiBubble(id, on, fromChart) {
    $$(".bub").forEach((g) => g.classList.toggle("dim", on && g.dataset.seg !== id));
    const g = $(`.bub[data-seg="${id}"]`); if (g) g.classList.toggle("hi", on);
    if (fromChart) { const card = $(`#seg-${id}`); if (card) card.classList.toggle("hi", on); }
    const rk = $(`#seg-rank .rk[data-seg="${id}"]`); if (rk) rk.classList.toggle("hi", on);
  }

  // ---------- competitors ----------
  function renderCompetitors(c) {
    $("#ahead-lag").innerHTML = `
      <section class="al al--ahead reveal" aria-labelledby="al-ahead">
        <h3 id="al-ahead">${ic("trophy")}${T("Where we're ahead", "勝っているところ")}</h3>
        <ul>${c.us.strengths.map((s, i) => `<li style="--i:${i}">${ic("circle-check-big")}<span>${TT(s)}</span></li>`).join("")}</ul>
      </section>
      <section class="al al--lag reveal d1" aria-labelledby="al-lag">
        <h3 id="al-lag">${ic("hourglass")}${T("Where we lag", "負けているところ")}</h3>
        <ul>${c.us.gaps.map((s, i) => `<li style="--i:${i}">${ic("circle-alert")}<span>${TT(s)}</span></li>`).join("")}</ul>
      </section>`;
    // matrix: criteria down, players across; Jizen first
    const rows = c.matrix.rows;
    const crit = c.matrix.criteria;
    const word = { 2: ["Yes", "あり"], 1: ["Partly", "一部"], 0: ["No public claim", "公表なし"] };
    const short = (n) => n.replace(/\s*AI税番判定サポート/, "").replace(/ AI Tariff Classification Support/, "").replace(/ Tariff Code Classification/, "").replace(/ Classify$/, "");
    $("#matrix").innerHTML = `<table class="matrix">
      <caption class="sr">${T("Feature comparison", "機能比較")}</caption>
      <thead><tr><th scope="col" class="mx-crit">${T("What it does", "できること")}</th>${rows.map((r, j) => `<th scope="col" class="${r.competitor_id === "jizen" ? "mx-us" : ""}" data-col="${j}"><button type="button" data-comp="${esc(r.competitor_id)}" title="${esc(r.name)}">${esc(short(r.name))}</button></th>`).join("")}</tr></thead>
      <tbody>${crit.map((cr, i) => `<tr><th scope="row" class="mx-crit">${T(cr.en, cr.ja)}</th>${rows.map((r, j) => {
        const v = r.scores[cr.id] ?? 0;
        return `<td class="${r.competitor_id === "jizen" ? "mx-us" : ""}" data-col="${j}" style="--d:${(j * 9 + i) * 14}ms"><span class="mg mg-${v}" aria-hidden="true"></span><span class="sr">${T(word[v][0], word[v][1])}</span></td>`;
      }).join("")}</tr>`).join("")}</tbody></table>`;
    const mx = $("#matrix table");
    mx.addEventListener("mouseover", (e) => { const td = e.target.closest("[data-col]"); $$("[data-col]", mx).forEach((x) => x.classList.toggle("col-hi", !!td && x.dataset.col === td.dataset.col)); });
    mx.addEventListener("mouseleave", () => $$(".col-hi", mx).forEach((x) => x.classList.remove("col-hi")));
    mx.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-comp]"); if (!b) return;
      const id = b.dataset.comp;
      const target = id === "jizen" ? $("#ahead-lag") : $(`#comp-${id}`);
      if (id !== "jizen") setFilter("all");
      if (target) { target.scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "center" }); target.classList.remove("flash"); void target.offsetWidth; target.classList.add("flash"); }
    });
    if ("IntersectionObserver" in window && !REDUCED) {
      const o = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { mx.classList.add("lit"); o.disconnect(); } }), { threshold: 0.25 });
      o.observe(mx);
    } else mx.classList.add("lit");
    $("#matrix-note").innerHTML = `${ic("info")}<span>${TT(c.matrix.note)} ${TT(c.note)}<span class="mx-scroll"> ${T("Swipe the table sideways to see every competitor.", "表は横にスクロールできます。")}</span></span>`;

    const region = (k) => (/^JP/.test(k.country) ? "jp" : /^US/.test(k.country) ? "us" : "eu");
    const FILTERS = [["all", "All", "すべて"], ["jp", "Japan", "日本"], ["us", "United States", "米国"], ["eu", "Europe", "欧州"]];
    $("#comp-filter").innerHTML = FILTERS.map(([id, en, ja]) => `<button type="button" class="fchip" data-f="${id}" aria-pressed="${id === "all"}">${T(en, ja)}<b>${id === "all" ? c.competitors.length : c.competitors.filter((k) => region(k) === id).length}</b></button>`).join("");
    const srcById = Object.fromEntries(c.sources.map((s) => [s.id, s]));
    $("#comps").innerHTML = c.competitors.map((k, i) => `
      <article class="comp reveal" id="comp-${esc(k.id)}" data-region="${region(k)}" style="--i:${i % 3}" tabindex="-1">
        <header>
          <div><h4>${k.url ? `<a href="${esc(k.url)}" target="_blank" rel="noopener">${T(k.name, k.name_ja || k.name)}${ic("arrow-up-right")}</a>` : T(k.name, k.name_ja || k.name)}</h4>
            <p class="comp-kind">${TT(k.kind)}</p></div>
          <span class="chip chip--country">${ic("map-pin")}${esc(k.country)}</span>
        </header>
        <p class="comp-what">${T(k.what_en, k.what_ja)}</p>
        <div class="comp-cols">
          <div class="cc-them"><h5>${ic("trending-up")}${T("They beat us", "相手が上")}</h5><ul>${k.they_beat_us.map((x) => `<li>${TT(x)}</li>`).join("")}</ul></div>
          <div class="cc-us"><h5>${ic("shield-check")}${T("We beat them", "Jizenが上")}</h5><ul>${k.we_beat_them.map((x) => `<li>${TT(x)}</li>`).join("")}</ul></div>
        </div>
        ${(k.source_ids || []).length ? `<p class="comp-src">${ic("link")}${k.source_ids.map((id) => srcById[id]).filter(Boolean).map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener" title="${esc(s.title)}">${esc(host(s.url))}</a>`).join("")}</p>` : ""}
      </article>`).join("");
    const setFilter = (f) => {
      $$("#comp-filter .fchip").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.f === f)));
      $$("#comps .comp").forEach((a) => { const show = f === "all" || a.dataset.region === f; a.hidden = !show; if (show) a.classList.add("in"); });
    };
    $("#comp-filter").addEventListener("click", (e) => { const b = e.target.closest(".fchip"); if (b) setFilter(b.dataset.f); });
    return c.sources;
  }

  // ---------- at a glance: Jizen against the three closest tools, six rows (from the same matrix data) ----------
  const GLANCE_PLAYERS = [["jizen", "Jizen", "Jizen"], ["nec", "NEC", "NEC"], ["shippio", "Shippio", "Shippio"], ["digicust", "Digicust (EU)", "Digicust (EU)"]];
  const GLANCE_ROWS = [
    ["reads_invoice", "Reads the invoice", "インボイスを読む"],
    ["hs_suggest", "Suggests HS codes", "HSコードを提案"],
    ["filing", "Files directly to customs", "税関へ直接申告"],
    ["approval_memory", "Remembers approvals (who, when)", "承認を記憶 (誰が・いつ)"],
    ["outside_invoice", "Checks money paid outside the invoice", "インボイス外の支払いを確認"],
    ["two_readers", "Independent second reader", "独立した2つ目の読み取り"],
  ];
  function renderGlance(c) {
    const el = $("#glance");
    if (!el || !c.matrix) return;
    const rows = Object.fromEntries(c.matrix.rows.map((r) => [r.competitor_id, r.scores]));
    const players = GLANCE_PLAYERS.filter(([id]) => rows[id]);
    const mark = (v) => v === 2 ? `<span class="gm gm-2">${ic("check")}<span>${T("Yes", "あり")}</span></span>`
      : v === 1 ? `<span class="gm gm-1"><i class="half" aria-hidden="true"></i><span>${T("Partly", "一部")}</span></span>`
      : `<span class="gm gm-0">${ic("x")}<span>${T("No", "なし")}</span></span>`;
    // rows only Jizen has: every competitor here scores 0 (no public claim)
    const only = (id) => (rows.jizen || {})[id] === 2 && players.every(([p]) => p === "jizen" || !(rows[p] || {})[id]);
    const shared = GLANCE_ROWS.filter(([id]) => !only(id)), unique = GLANCE_ROWS.filter(([id]) => only(id));
    const tr = ([id, en, ja], i) => `<tr style="--d:${i * 70}ms"><th scope="row">${T(en, ja)}</th>${players.map(([p]) => `<td class="${p === "jizen" ? "gl-us" : ""}">${mark((rows[p] || {})[id] ?? 0)}</td>`).join("")}</tr>`;
    el.innerHTML = `<h3 class="mk-sub">${ic("table-2")}${T("At a glance", "ひと目で比較")}</h3>
      <div class="table-wrap"><table class="glance-t">
        <thead><tr><th scope="col"><span class="sr">${T("What it does", "できること")}</span></th>${players.map(([p, en, ja]) => `<th scope="col" class="${p === "jizen" ? "gl-us" : ""}">${T(en, ja)}</th>`).join("")}</tr></thead>
        <tbody>${shared.map(tr).join("")}</tbody>
        ${unique.length ? `<tbody class="gl-only"><tr class="gl-only-h"><td colspan="${players.length + 1}">${ic("sparkles")}${T("No competitor publicly claims these", "公開情報で同じ機能を示す競合はありません")}</td></tr>${unique.map((r, i) => tr(r, shared.length + i)).join("")}</tbody>` : ""}
      </table></div>
      <p class="mk-fine">${ic("info")}<span>${T("From each product's public pages and press, 2026-12-12. \u201cNo\u201d means no public claim, not proof the feature is missing. The full table with seven tools is below.", "各社の公開情報 (2026-12-12) に基づく。「なし」は公開情報に記載がないという意味で、機能がないことの証明ではありません。7社の全体表は下にあります。")}</span></p>`;
  }

  // ---------- challenges at scale ----------
  const SEV = { high: { en: "High", ja: "高", icon: "triangle-alert" }, med: { en: "Medium", ja: "中", icon: "circle-alert" }, low: { en: "Low", ja: "低", icon: "info" } };
  const WHEN = [["now", "Now", "今すぐ", "Before the first paying customer", "最初の有料顧客の前に"], ["6m", "Within 6 months", "6か月以内", "As the first firms go live", "最初の数社が本番利用するころ"], ["12m+", "12 months and later", "12か月以降", "Many countries, many firms", "多国・多数の会社へ"]];
  function renderScale(s) {
    const ch = s.challenges;
    const sevOrder = { high: 0, med: 1, low: 2 };
    $("#scale-filter").innerHTML = `
      <div class="sf-group">${[["all", "All", "すべて"], ["high", "High risk only", "高リスクのみ"]].map(([id, en, ja]) => `<button type="button" class="fchip fchip--dark" data-sev="${id}" aria-pressed="${id === "all"}">${T(en, ja)}<b>${id === "all" ? ch.length : ch.filter((c) => c.severity === "high").length}</b></button>`).join("")}</div>
      <ul class="sev-key">${Object.entries(SEV).map(([k, v]) => `<li class="sev sev--${k}">${ic(v.icon)}${T(v.en, v.ja)}</li>`).join("")}</ul>`;
    $("#scale-board").innerHTML = WHEN.map(([w, en, ja, sub_en, sub_ja], li) => {
      const items = ch.filter((c) => c.when === w).sort((a, b) => sevOrder[a.severity] - sevOrder[b.severity]);
      return `<section class="lane reveal" style="--i:${li}" aria-labelledby="lane-${w}">
        <header><span class="lane-dot" aria-hidden="true"></span><h3 id="lane-${w}">${T(en, ja)}<b>${items.length}</b></h3><p>${T(sub_en, sub_ja)}</p></header>
        <ol>${items.map((c, i) => `
          <li class="chal" data-sev="${c.severity}" style="--i:${i}">
            <button type="button" aria-expanded="false" aria-controls="chal-${esc(c.id)}">
              <span class="chal-ico">${ic(c.icon || "circle")}</span>
              <span class="chal-t"><span class="chal-area">${esc(c.area)}</span>${T(c.title_en, c.title_ja)}</span>
              <span class="sev sev--${c.severity}">${ic(SEV[c.severity].icon)}${T(SEV[c.severity].en, SEV[c.severity].ja)}</span>
              <span class="chal-chev">${ic("chevron-down")}</span>
            </button>
            <div class="chal-body" id="chal-${esc(c.id)}"><div>
              <p><b>${T("Problem", "問題")}</b>${T(c.problem_en, c.problem_ja)}</p>
              <p class="chal-fix"><b>${T("What we'd do", "対策")}</b>${T(c.mitigation_en, c.mitigation_ja)}</p>
              ${(c.source_ids || []).length ? "" : `<p class="chal-own">${T("Our own analysis", "当チームの分析")}</p>`}
            </div></div>
          </li>`).join("")}</ol>
      </section>`;
    }).join("");
    $("#scale-board").addEventListener("click", (e) => {
      const b = e.target.closest(".chal > button"); if (!b) return;
      const open = b.getAttribute("aria-expanded") !== "true";
      b.setAttribute("aria-expanded", String(open)); b.parentElement.classList.toggle("open", open);
    });
    $("#scale-filter").addEventListener("click", (e) => {
      const b = e.target.closest(".fchip"); if (!b) return;
      $$("#scale-filter .fchip").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      $$(".chal").forEach((li) => li.classList.toggle("faded", b.dataset.sev === "high" && li.dataset.sev !== "high"));
    });
    return s.sources;
  }

  // ---------- measured results (written by the test run) ----------
  function renderResults(r) {
    const el = $("#results-body");
    if (!el) return;
    if (!r || !r.headline) {
      el.innerHTML = `<p class="res-empty reveal">${ic("flask-conical")}${T("The next test run publishes its numbers here. Until then, see the measured removal table on the home page.", "次の試験結果がここに表示されます。それまではホームの「外すと」表をご覧ください。")} <a class="inline-link" href="/#remove">${T("Open it", "開く")}</a></p>`;
      return;
    }
    const h = r.headline;
    const tiles = [
      { k: "false_greens", icon: "shield-check", v: h.false_greens, fmt: "int", en: "Wrong lines marked green", ja: "緑なのに誤り", good: h.false_greens === 0, big: true,
        sub: [`out of ${num(h.lines)} lines on ${num(h.documents)} documents${h.wrong_values === 0 ? "; 0 wrong values passed" : ""}`, `${num(h.documents)}枚・${num(h.lines)}行中${h.wrong_values === 0 ? "。誤った数値の通過も0" : ""}`] },
      { k: "docs", icon: "files", v: h.documents, fmt: "int", en: "Documents tested", ja: "試験した書類", sub: [`${num(h.lines)} lines in ${(r.groups || []).length} test sets`, `${num(h.lines)}行・${(r.groups || []).length}セット`] },
      { k: "number_accuracy", icon: "calculator", v: h.number_accuracy, fmt: "pct", en: "Numbers read correctly", ja: "数値の読み取り正解率", sub: ["qty, unit price, amount", "数量・単価・金額"] },
      { k: "line_recall", icon: "list-checks", v: h.line_recall, fmt: "pct", en: "Invoice lines found", ja: "明細行の検出率", sub: ["lines on the paper that Jizen found", "紙の明細のうち検出できた行"] },
      { k: "flags", icon: "hand-coins", v: h.flags_caught, fmt: "int", of: h.flags_expected, en: "Documents with every expected check raised", ja: "想定どおり全チェックが出た書類", sub: [`of ${h.flags_expected ?? "–"} documents`, `${h.flags_expected ?? "–"}枚中`] },
      { k: "q", icon: "message-circle-question", v: h.questions_per_declaration, fmt: "dec", en: "Questions per declaration", ja: "申告1件あたりの質問", sub: ["what the broker answers", "通関士が答える数"] },
      { k: "t", icon: "timer", v: h.median_read_s, fmt: "sec", en: "Median read time", ja: "読み取り時間 (中央値)", sub: [`p90 ${h.p90_read_s ?? "–"} s`, `90%点 ${h.p90_read_s ?? "–"} 秒`] },
    ];
    const val = (t) => {
      if (t.v == null) return `<span class="rt-v">–</span>`;
      if (t.fmt === "pct") return `<span class="rt-v" data-count="${(t.v * 100).toFixed(1)}" data-dec="1" data-suffix="%">${pct(t.v)}</span>`;
      if (t.fmt === "dec") return `<span class="rt-v" data-count="${t.v}" data-dec="1">${t.v}</span>`;
      if (t.fmt === "sec") return `<span class="rt-v" data-count="${t.v}" data-dec="1" data-suffix=" s">${t.v} s</span>`;
      return `<span class="rt-v" data-count="${t.v}">${num(t.v)}</span>`;
    };
    const when = r.generated_at ? r.generated_at.replace("T", " ").slice(0, 16) : "";
    el.innerHTML = `
      <div class="res-tiles">${tiles.map((t, i) => `
        <div class="rt reveal${t.big ? " rt--big" : ""}${t.good ? " rt--good" : ""}" style="--i:${i}">
          <span class="rt-ico">${ic(t.icon)}</span>${val(t)}
          <span class="rt-l">${T(t.en, t.ja)}</span><small>${T(t.sub[0], t.sub[1])}</small>
        </div>`).join("")}</div>
      ${twoReaders(r)}
      ${r.truth_note_en ? `<p class="res-truth reveal">${ic("info")}${T(r.truth_note_en, r.truth_note_ja)}</p>` : ""}
      <p class="res-meta reveal">${ic("flask-conical")}<span>${T(`${r.mode === "live" ? "Live run" : "Replay"} ${when}`, `${r.mode === "live" ? "実機実行" : "再生"} ${when}`)}${(r.readers || []).length ? ` · ${(r.readers || []).map(esc).join(" + ")}` : ""}${r.how_en ? ` · ${T(r.how_en, r.how_ja)}` : ""}</span></p>
      ${(r.groups || []).length ? `<div class="table-wrap reveal"><table class="mk-table res-groups">
        <thead><tr><th scope="col">${T("Test set", "試験セット")}</th><th scope="col">${T("Docs", "枚")}</th><th scope="col">${T("Lines", "行")}</th><th scope="col">${T("Found", "検出")}</th><th scope="col">${T("Qty", "数量")}</th><th scope="col">${T("Price", "単価")}</th><th scope="col">${T("Amount", "金額")}</th><th scope="col">${T("Green · ask · fix", "緑・確認・要修正")}</th><th scope="col">${T("Wrong green", "緑の誤り")}</th></tr></thead>
        <tbody>${r.groups.map((g) => {
          const tot = (g.green || 0) + (g.amber || 0) + (g.red || 0);
          const w = (n) => (tot ? (100 * (n || 0)) / tot : 0);
          return `<tr><th scope="row">${T(g.label_en, g.label_ja)}</th><td>${g.documents ?? "–"}</td><td>${g.lines ?? "–"}</td><td>${pct(g.line_recall)}</td><td>${pct(g.qty_acc)}</td><td>${pct(g.price_acc)}</td><td>${pct(g.amount_acc)}</td>
            <td>${tot ? `<span class="gar" title="${g.green} / ${g.amber} / ${g.red}"><i class="g" style="width:${w(g.green)}%"></i><i class="a" style="width:${w(g.amber)}%"></i><i class="r" style="width:${w(g.red)}%"></i></span><span class="gar-n">${g.green ?? 0} · ${g.amber ?? 0} · ${g.red ?? 0}</span>` : "–"}</td>
            <td class="${g.false_greens === 0 ? "fg-0" : g.false_greens ? "fg-n" : ""}">${g.false_greens ?? "–"}</td></tr>`;
        }).join("")}</tbody></table></div>` : ""}
`;
  }

  // the measured case for two readers from two vendors
  function twoReaders(r) {
    const ms = Object.fromEntries((r.models || []).map((m) => [m.id, m]));
    const a = ms.reader_a, b = ms.reader_b;
    if (!a || !b || !b.measured || !b.measured.lines_read_by_both) return "";
    const ma = a.measured || {}, mb = b.measured;
    const agreed = mb.lines_where_both_agreed_on_wrong_numbers || 0;
    const stopped = mb.of_which_stopped_by_another_check ?? (agreed ? 0 : 0);
    const passed = Math.max(0, agreed - stopped);
    const cell = (m, label) => `<div class="tr-reader"><span class="tr-l">${label}</span><code>${esc(m.model)}</code>
      <span class="tr-n">${m.measured && m.measured.numbers_correct != null ? `${(m.measured.numbers_correct * 100).toFixed(1)}%` : "–"}</span><small>${T("numbers right on its own", "単独での数値正解率")}${m.measured && m.measured.median_read_s != null ? ` · ${m.measured.median_read_s} s` : ""}</small></div>`;
    return `<section class="tr reveal" aria-labelledby="tr-title">
      <h3 class="mk-sub" id="tr-title">${ic("git-compare-arrows")}${T("Why two readers from two vendors", "別ベンダーの2つの読み取りを使う理由")}</h3>
      <div class="tr-grid">
        ${cell(a, T("Reader A", "読み取りA"))}
        ${cell(b, T("Reader B", "読み取りB"))}
        <div class="tr-both"><span class="tr-n" data-count="${passed}">${passed}</span>
          <span>${T(`wrong numbers got past both readers and the checks, in ${mb.lines_read_by_both} lines read by both`, `両方が読んだ${mb.lines_read_by_both}行のうち、2つの読み取りと検算をすり抜けた誤った数字`)}</span>
          <small>${T(`They disagreed ${mb.disagreements} times; each time one of them had misread (${mb.disagreements_that_were_real_misreads} of ${mb.disagreements}), so it became a question. Both agreed on a wrong number ${agreed} ${agreed === 1 ? "time" : "times"}${agreed ? `, and ${stopped === agreed ? (agreed === 1 ? "it was" : `all ${agreed} were`) : `${stopped} were`} stopped by the arithmetic check (red)` : ""}. A line is green only when both agree and the numbers add up.`,
            `意見が割れた${mb.disagreements}回は毎回どちらかの読み間違い (${mb.disagreements_that_were_real_misreads}/${mb.disagreements}) で、質問になりました。両方が同じ誤りをしたのは${agreed}回${agreed ? `で、${stopped === agreed ? `${agreed}回とも` : `うち${stopped}回が`}計算チェックで赤になりました` : ""}。緑になるのは、両方が一致し、計算も合う行だけです。`)}</small></div>
      </div>
      ${mb.scope_en ? `<p class="tr-scope">${ic("info")}${T(`Reader numbers measured on ${mb.scope_en}.`, `読み取りの数値の対象: ${mb.scope_ja || mb.scope_en}。`)}</p>` : ""}
      <ul class="tr-why">${(r.models || []).map((m) => `<li><b>${esc(m.model)}</b><span>${T(m.role_en, m.role_ja)}</span><p>${T(m.why_en, m.why_ja)}</p></li>`).join("")}</ul>
    </section>`;
  }

  // ---------- hero doors ----------
  function renderDoors(cu, co, sc, re) {
    if (!$("#mk-doors")) return;
    const doors = [
      { href: "#customers", icon: "users-round", n: cu ? cu.segments.length : null, en: "customer types, and what we call them", ja: "種類の顧客と、その呼び名" },
      { href: "#competitors", icon: "swords", n: co ? co.competitors.length : null, en: "competitors compared, honestly", ja: "社の競合と正直に比較" },
      { href: "#scale", icon: "trending-up", n: sc ? sc.challenges.length : null, en: "challenges at scale, with a plan for each", ja: "の拡大時の課題と対策" },
      { href: "#results", icon: "flask-conical", n: re && re.headline ? re.headline.false_greens : null, en: "wrong lines marked green in testing", ja: "件: 試験で緑なのに誤り", good: true },
    ];
    $("#mk-doors").innerHTML = doors.map((d, i) => `
      <a class="door${d.good ? " door--good" : ""}" href="${d.href}" style="--i:${i}">
        <span class="door-ico">${ic(d.icon)}</span>
        <span class="door-n"${d.n != null ? ` data-count="${d.n}"` : ""}>${d.n ?? "–"}</span>
        <span class="door-l">${T(d.en, d.ja)}</span>
        <span class="door-go">${ic("arrow-down")}</span>
      </a>`).join("");
  }

  function renderSources(lists) {
    if (!$("#sources")) return;
    const seen = new Set(), out = [];
    lists.flat().filter(Boolean).forEach((s) => { if (s.url && !seen.has(s.url)) { seen.add(s.url); out.push(s); } });
    $("#sources").innerHTML = out.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${T(s.title, s.title_ja || s.title)}</a></li>`).join("");
  }

  async function main() {
    renderGlossary();
    const [cu, co, sc, re] = await Promise.all(["customers", "competitors", "scale", "results"].map((n) => getJSON(`/static/content/${n}.json`)));
    const fail = (sel) => { if (!$(sel)) return; $(sel).innerHTML = `<p class="res-empty">${ic("circle-alert")}${T("This part could not be loaded. Reload the page.", "読み込めませんでした。再読み込みしてください。")}</p>`; };
    if (cu && $("#segments")) renderSegments(cu); else fail("#segments");
    renderChain();
    if (co) renderGlance(co);
    const s1 = co && $("#ahead-lag") ? renderCompetitors(co) : (fail("#matrix"), []);
    const s2 = sc && $("#scale-board") ? renderScale(sc) : (fail("#scale-board"), []);
    renderResults(re);
    renderDoors(cu, co, sc, re);
    renderSources([cu ? cu.sources : [], s1, s2]);
    icons();
    reveal();
    countUp();
    if (location.hash) { const t = document.getElementById(location.hash.slice(1)); if (t) setTimeout(() => t.scrollIntoView(), 50); }
  }
  main();
})();
