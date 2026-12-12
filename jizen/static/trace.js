/* Live "behind the scenes" view of one scan. Used by the review app, the phone page and the home page.
 * JizenTrace.newId() → id to send as form field trace_id; JizenTrace.live(el, id, {image}) polls /api/trace/{id};
 * JizenTrace.show(el, snapshot) renders a finished trace (GET /api/declarations/{id}/trace). */
"use strict";
(function () {
  const LANES = [
    ["intake", "受付", "Intake", "code"],
    ["reader_a", "読み取りA", "Reader A", "model"],
    ["reader_b", "読み取りB", "Reader B", "model"],
    ["align", "照合", "Align", "code"],
    ["memory", "承認履歴", "Memory", "graph"],
    ["search", "HS検索", "HS search", "model"],
    ["pick", "分類の提案", "Classifier", "model"],
    ["checks", "検算", "Checks", "code"],
    ["valuation", "課税価格", "Valuation", "graph"],
    ["result", "通関士へ", "Broker", "human"],
  ];
  const KIND = { model: ["AIが提案", "AI proposes"], graph: ["グラフが記憶", "graph remembers"], code: ["コードが検証", "code proves"], human: ["人が決める", "a person decides"] };
  // one language at a time: paired spans, shown by html[lang] (English by default)
  const NAMES = { "田中": "Tanaka", "佐藤": "Sato", "鈴木": "Suzuki", "山田": "Yamada", "高橋": "Takahashi" };
  const enNames = (t) => String(t ?? "").replace(/田中|佐藤|鈴木|山田|高橋/g, (m) => NAMES[m]);
  const T = (en, ja) => `<span class="t" lang="en">${esc(enNames(en))}</span><span class="t" lang="ja">${esc(ja ?? en)}</span>`;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const sec = (ms) => (ms / 1000).toFixed(1) + "s";
  const short = (m) => String(m || "").split("/").pop();
  // lane indicator: a ring that spins while the step runs, then draws a check (or a cross)
  const IND = `<span class="ind" aria-hidden="true"><svg viewBox="0 0 16 16"><path class="ck" d="M4 8.4l2.6 2.6L12 5.6"/><path class="xx" d="M5.5 5.5l5 5M10.5 5.5l-5 5"/></svg></span>`;

  function newId() {
    return (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2)).replace(/-/g, "");
  }

  function skeleton(el, opts) {
    el.classList.add("jt");
    el.innerHTML = `
      <div class="jt-top">
        ${opts.image ? `<div class="jt-scan"><img src="${esc(opts.image)}" alt=""><i class="jt-grid"></i><i class="jt-beam"></i><i class="jt-corners"></i></div>` : ""}
        <div class="jt-main">
          <div class="jt-title"><b>${T(opts.title_en || "What is happening", opts.title_ja || "処理の様子")}</b>
            <span class="jt-clock">0.0s</span></div>
          <div class="jt-models"></div>
          <ol class="jt-lanes">${LANES.map(([id, ja, en, kind]) =>
            `<li class="jt-lane k-${kind}" data-lane="${id}">${IND}<b>${T(en, ja)}</b><small class="lm"></small></li>`).join("")}</ol>
          <div class="jt-legend">${Object.entries(KIND).map(([k, v]) => `<span class="k-${k}"><i></i>${T(v[1], v[0])}</span>`).join("")}</div>
        </div>
      </div>
      <ol class="jt-log"></ol>`;
  }

  function models(el, m) {
    if (!m || !m.reader_a) return;
    const box = el.querySelector(".jt-models");
    if (box.dataset.done) return;
    box.dataset.done = "1";
    box.innerHTML = [
      ["k-model", ["Reader A", "読み取りA"], m.reader_a], ["k-model", ["Reader B", "読み取りB"], m.reader_b],
      ["k-model", ["Search", "検索"], m.embed], ["k-model", ["Classifier", "提案"], m.pick], ["k-graph", ["Memory", "記憶"], m.graph],
    ].map(([k, l, v]) => `<span class="${k}"><small>${T(l[0], l[1])}</small>${esc(v)}</span>`).join("");
  }

  function add(el, evs) {
    const log = el.querySelector(".jt-log");
    for (const e of evs) {
      const lane = el.querySelector(`[data-lane="${e.agent}"]`);
      if (lane) {
        lane.classList.remove("start", "done", "info", "fail");
        lane.classList.add(e.status === "start" ? "start" : e.status);
        lane.classList.add("seen");
        const lm = lane.querySelector(".lm");
        if (lm && (e.model || e.ms != null)) {
          const name = e.model ? short(e.model) : (lm.dataset.model || "");
          if (e.model) lm.dataset.model = name;
          lm.innerHTML = `${name ? `<code>${esc(name)}</code>` : ""}${e.ms != null ? `<em>${sec(e.ms)}</em>` : ""}`;
        }
      }
      const li = document.createElement("li");
      li.className = `k-${e.kind} s-${e.status}`;
      li.innerHTML = `<time>${sec(e.t_ms)}</time><span class="who">${T(e.agent_en, e.agent_ja)}</span>
        <span class="what">${T(e.en, e.ja)}</span>
        <span class="meta">${e.model ? `<code>${esc(e.model)}</code>` : ""}${e.ms != null ? `<em>${sec(e.ms)}</em>` : ""}</span>`;
      log.appendChild(li);
    }
    log.scrollTop = log.scrollHeight;
  }

  function finish(el, snap) {
    el.classList.add("jt-done");
    el.querySelectorAll(".jt-lane.start").forEach((l) => { l.classList.remove("start"); l.classList.add("done"); });
    const c = el.querySelector(".jt-clock");
    if (c && snap) c.textContent = sec(snap.elapsed_ms);
  }

  function live(el, id, opts = {}) {
    skeleton(el, opts);
    let next = 0, stopped = false, t0 = Date.now();
    const clock = setInterval(() => { const c = el.querySelector(".jt-clock"); if (c && !stopped) c.textContent = sec(Date.now() - t0); }, 100);
    async function tick() {
      if (stopped) return;
      try {
        const r = await fetch(`/api/trace/${encodeURIComponent(id)}?since=${next}`);
        if (r.ok) {
          const s = await r.json();
          models(el, s.models);
          add(el, s.events || []);
          next = s.next ?? next;
          if (s.done) { stopped = true; clearInterval(clock); finish(el, s); return; }
        }
      } catch (e) { /* keep polling */ }
      setTimeout(tick, 350);
    }
    tick();
    return {
      async stop() {  // pull the last events, then stop
        if (stopped) return;
        stopped = true;
        clearInterval(clock);
        try {
          const r = await fetch(`/api/trace/${encodeURIComponent(id)}?since=${next}`);
          if (r.ok) { const s = await r.json(); models(el, s.models); add(el, s.events || []); finish(el, s); }
        } catch (e) { finish(el, null); }
      },
    };
  }

  function show(el, snap, opts = {}) {
    skeleton(el, opts);
    models(el, snap.models);
    add(el, snap.events || []);
    finish(el, snap);
  }

  window.JizenTrace = { newId, live, show };
})();
