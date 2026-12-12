/* Jizen architecture: an interactive data-flow diagram (inline SVG, Lucide icons only).
 * JizenArch.mount(el) builds: toolbar (Play a scan, reset, legend), the diagram, a side panel and a timeline.
 * Wide screens get the SVG; under 900 px the same nodes stack as a list. Language follows html[lang] ("en" | "ja"). */
"use strict";
(function () {
  const W = 160, H = 64;
  const KIND = {
    model: { en: "Model (Nebius)", ja: "モデル (Nebius)", icon: "cpu" },
    graph: { en: "Graph (Neo4j)", ja: "グラフ (Neo4j)", icon: "share-2" },
    code: { en: "Code (Python)", ja: "コード (Python)", icon: "code-xml" },
    human: { en: "Person", ja: "人", icon: "user-check" },
    input: { en: "Input", ja: "入力", icon: "smartphone" },
  };

  // x, y = top-left in a 1200 x 812 viewBox. Row 1 left→right, row 2 right→left, row 3 left→right.
  const NODES = [
    { id: "phone", kind: "input", icon: "smartphone", x: 40, y: 138, ja: "スマホで撮影", en: "Phone photo", tech: "camera · /upload · PNG/JPEG/HEIC",
      what: ["The broker photographs the supplier's invoice, or picks a file.", "通関士が仕入先のインボイスを撮影、またはファイルを選ぶ。"],
      why: ["Paper and PDFs are still how invoices arrive.", "インボイスはいまも紙やPDFで届く。"] },
    { id: "intake", kind: "code", icon: "image", x: 232, y: 138, ja: "受付", en: "Intake", tech: "Pillow · EXIF rotate · ≤2000 px JPEG · SHA-256",
      what: ["Turns the photo upright, shrinks it, and fingerprints it so a double tap is caught.", "写真の向きを直し、縮小し、指紋を取って二重送信を見つける。"],
      why: ["Phones send sideways 12 MP photos; models read upright ones better.", "スマホ写真は横向き・大きすぎることが多い。"] },
    { id: "readerA", kind: "model", icon: "scan-eye", x: 424, y: 96, ja: "読み取りA", en: "Reader A", tech: "Nebius · Qwen/Qwen3.8-27B",
      what: ["Transcribes every line as JSON: words, qty, price, amount, the supplier's HS code.", "各行をJSONで書き起こす: 品名・数量・単価・金額・仕入先のHSコード。"],
      why: ["Strong document vision. It never sees Reader B's answer.", "帳票に強い視覚モデル。Bの答えは見ない。"] },
    { id: "readerB", kind: "model", icon: "scan-text", x: 424, y: 188, ja: "読み取りB", en: "Reader B", tech: "Nebius · nvidia/Nemotron-3.5-Super-VL",
      what: ["Reads the same photo independently, in parallel with A.", "同じ写真をAと並行して、別々に読む。"],
      why: ["A different model family makes different mistakes, so agreement means something.", "別系統のモデルは別の間違いをする。だから一致に意味がある。"], remove: "one_reader" },
    { id: "align", kind: "code", icon: "git-compare-arrows", x: 616, y: 138, ja: "照合", en: "Align", tech: "Python · difflib · exact number match",
      what: ["Pairs the two readings line by line. Any difference in words or numbers becomes a question.", "2つの読みを行ごとに照合。品名や数字の違いは質問になる。"],
      why: ["A misread digit must never pass silently.", "読み違いの数字を黙って通さない。"] },
    { id: "parties", kind: "code", icon: "building-2", x: 808, y: 138, ja: "輸入者・仕入先", en: "Importer & supplier", tech: "Python · consignee code IM-xxx · fuzzy supplier name",
      what: ["Finds the importer from the code box and the supplier by name. Unknown? It asks, never guesses.", "輸入者コードと仕入先名から特定。分からなければ推測せず質問。"],
      why: ["Memory and outside-invoice payments are per importer and supplier.", "記憶もインボイス外の支払いも、輸入者・仕入先ごと。"] },
    { id: "memory", kind: "graph", icon: "database", x: 1000, y: 368, ja: "承認履歴", en: "Memory", tech: "Neo4j · Importer–WRITES→Desc–CLASSIFIED_AS{who, when, n}→HS6",
      what: ["For each line: did this importer's broker approve these exact words before? With whom and when.", "各行について: この輸入者のこの言葉を、以前に誰がいつ承認したか。"],
      why: ["Only a past human approval can make a line green.", "緑にできるのは、過去の人の承認だけ。"], remove: "no_memory" },
    { id: "search", kind: "model", icon: "search", x: 770, y: 368, ja: "HS検索", en: "HS search", tech: "Qwen3-Embedding-8B + Neo4j vector index (5,613 HS6) ∥ gpt-oss-120b headings → HS tree",
      what: ["New words only: two searches in parallel, embedding + vector index, and model-named headings expanded through the HS tree.", "新しい言葉だけ: 埋め込み＋ベクトル索引と、モデルが挙げた項からHSの木をたどる検索を並行。"],
      why: ["If the embedding is slow, the tree search still gives candidates within 9 s.", "埋め込みが遅くても、木の検索で9秒以内に候補が出る。"] },
    { id: "classifier", kind: "model", icon: "sparkles", x: 540, y: 368, ja: "分類の提案", en: "Classifier", tech: "Nebius · openai/gpt-oss-120b",
      what: ["Picks among the candidates and writes the one question that decides it (e.g. porcelain or not).", "候補から選び、決め手となる質問を1つ書く (例: 磁器かどうか)。"],
      why: ["It proposes; it can never make a line green.", "提案するだけ。緑にはできない。"] },
    { id: "checks", kind: "code", icon: "calculator", x: 310, y: 368, ja: "検算", en: "Checks", tech: "Python · qty × price = amount · totals · CIF/FOB · code vs approval",
      what: ["Arithmetic, totals, FOB terms (add freight), and a supplier code that contradicts your approval.", "計算・合計・FOB条件 (運賃加算)・承認と違う仕入先コード。"],
      why: ["The same answer every time; an auditor can follow it.", "毎回同じ答え。監査で説明できる。"] },
    { id: "valuation", kind: "graph", icon: "banknote", x: 80, y: 368, sub: 1, ja: "課税価格", en: "Valuation", tech: "Neo4j · Importer–PAID_OUTSIDE_INVOICE→Supplier",
      what: ["Moulds, free parts: money this importer paid this supplier outside the invoice. Asked on every declaration.", "金型代・無償提供部品: インボイス外の支払いを毎回確認。"],
      why: ["84.0% of the errors customs finds: the invoice was right, the declaration was wrong.", "税関が見つける誤りの84.0%は「インボイスは正しいが申告が誤り」。"], remove: "no_addons" },
    { id: "gate", kind: "code", icon: "shield-check", x: 80, y: 578, ja: "緑のルール", en: "Green rule", tech: "Python · status = green | amber | red",
      what: ["Green only if: this importer's approval, both readers agree, the sums hold, and no code conflict.", "緑の条件: 自社の承認・2つの読みが一致・検算OK・税番の矛盾なし。"],
      why: ["A model's pick is never green. Measured: 0 wrong lines passed.", "AIの提案は緑にならない。計測: 誤りの通過は0。"] },
    { id: "broker", kind: "human", icon: "user-check", x: 310, y: 578, ja: "通関士", en: "Licensed broker", tech: "one tap per question · name on every answer",
      what: ["Answers only the questions: new items, disagreements, outside-invoice payments.", "質問にだけ答える: 新しい品目・食い違い・インボイス外の支払い。"],
      why: ["The licensed person decides and is accountable.", "決めるのは資格を持つ人。"], remove: "trust_model" },
    { id: "learn", kind: "graph", icon: "book-marked", x: 540, y: 578, ja: "学習", en: "Learn", tech: "Neo4j · MERGE CLASSIFIED_AS {approved_by, last_at, n+1}",
      what: ["Writes each answer back with the broker's name and the date. Next time the same words are green.", "回答を名前と日付つきでグラフに書き戻す。次回、同じ言葉は緑。"],
      why: ["The memory belongs to the team, with an audit trail.", "記憶はチームのもの。監査の記録も残る。"] },
    { id: "exports", kind: "code", icon: "file-spreadsheet", x: 770, y: 540, sub: 1, ja: "書き出し", en: "Exports", tech: "Excel CSV · entry CSV · JSON · API",
      what: ["One declaration out as Excel CSV, a Japanese-heading entry CSV, or JSON for other software.", "Excel用CSV・申告入力CSV・JSONで他のソフトへ。"],
      why: ["Brokers already use NACCS software and ERPs.", "通関ソフトやERPにつなぐため。"] },
    { id: "history", kind: "graph", icon: "layout-dashboard", x: 770, y: 628, ja: "履歴・ダッシュボード", en: "History & dashboard", tech: "Neo4j · (:Declaration) · /dashboard",
      what: ["Every declaration is kept: totals by month, quarter, importer and HS chapter, exported for a report.", "すべての申告を保存。月・四半期・輸入者・類ごとに集計し、報告用に書き出し。"],
      why: ["Quarter and year reports in one click.", "四半期・年の報告がワンクリック。"] },
  ];
  const N = Object.fromEntries(NODES.map((n) => [n.id, n]));
  const cx = (n) => n.x + W / 2, cy = (n) => n.y + H / 2;

  // data-flow edges: [from, to, path, label?]
  const EDGES = [
    ["phone", "intake", () => `M${N.phone.x + W} ${cy(N.phone)} H${N.intake.x}`],
    ["intake", "readerA", () => `M${N.intake.x + W} ${cy(N.intake)} C${N.intake.x + W + 24} ${cy(N.intake)} ${N.readerA.x - 24} ${cy(N.readerA)} ${N.readerA.x} ${cy(N.readerA)}`],
    ["intake", "readerB", () => `M${N.intake.x + W} ${cy(N.intake)} C${N.intake.x + W + 24} ${cy(N.intake)} ${N.readerB.x - 24} ${cy(N.readerB)} ${N.readerB.x} ${cy(N.readerB)}`],
    ["readerA", "align", () => `M${N.readerA.x + W} ${cy(N.readerA)} C${N.readerA.x + W + 24} ${cy(N.readerA)} ${N.align.x - 24} ${cy(N.align)} ${N.align.x} ${cy(N.align)}`],
    ["readerB", "align", () => `M${N.readerB.x + W} ${cy(N.readerB)} C${N.readerB.x + W + 24} ${cy(N.readerB)} ${N.align.x - 24} ${cy(N.align)} ${N.align.x} ${cy(N.align)}`],
    ["align", "parties", () => `M${N.align.x + W} ${cy(N.align)} H${N.parties.x}`],
    ["parties", "memory", () => `M${N.parties.x + W} ${cy(N.parties)} C${cx(N.memory)} ${cy(N.parties)} ${cx(N.memory)} ${cy(N.parties)} ${cx(N.memory)} ${N.memory.y}`],
    ["memory", "search", () => `M${N.memory.x} ${cy(N.memory)} H${N.search.x + W}`, ["new words", "新しい言葉"]],
    ["memory", "checks", () => `M${N.memory.x + 40} ${N.memory.y} V330 H${N.checks.x + 80} V${N.checks.y}`, ["approved before: skip the search", "承認済み: 検索しない"]],
    ["search", "classifier", () => `M${N.search.x} ${cy(N.search)} H${N.classifier.x + W}`],
    ["classifier", "checks", () => `M${N.classifier.x} ${cy(N.classifier)} H${N.checks.x + W}`],
    ["checks", "valuation", () => `M${N.checks.x} ${cy(N.checks)} H${N.valuation.x + W}`],
    ["valuation", "gate", () => `M${cx(N.valuation)} ${N.valuation.y + H} V${N.gate.y}`],
    ["gate", "broker", () => `M${N.gate.x + W} ${cy(N.gate)} H${N.broker.x}`],
    ["broker", "learn", () => `M${N.broker.x + W} ${cy(N.broker)} H${N.learn.x}`],
    ["learn", "exports", () => `M${N.learn.x + W} ${cy(N.learn)} C${N.learn.x + W + 30} ${cy(N.learn)} ${N.exports.x - 30} ${cy(N.exports)} ${N.exports.x} ${cy(N.exports)}`],
    ["learn", "history", () => `M${N.learn.x + W} ${cy(N.learn)} C${N.learn.x + W + 30} ${cy(N.learn)} ${N.history.x - 30} ${cy(N.history)} ${N.history.x} ${cy(N.history)}`],
    ["learn", "memory", () => `M${cx(N.learn)} ${N.learn.y + H} V724 H${cx(N.memory) + 30} V${N.memory.y + H}`, ["next time: green", "次回は緑"], "loop"],
  ];

  // one realistic scan (Kirari INV-HC-1207, a new handwritten mug), real ms from the live trace
  const PLAY = [
    { n: ["phone"], ms: 0, en: "Photo received from the phone", ja: "スマホから写真を受信" },
    { n: ["intake"], ms: 180, en: "Upright JPEG, 1,241 × 1,755, fingerprint 25e7c8", ja: "正しい向きのJPEGに変換、指紋 25e7c8" },
    { n: ["readerA", "readerB"], ms: 5600, en: "Both readers: 5 lines, importer IM-101, FOB Haiphong", ja: "2つのAIとも: 5行、輸入者 IM-101、FOB Haiphong" },
    { n: ["align"], ms: 12, en: "5 pairs, 0 disagreements", ja: "5組、食い違い0" },
    { n: ["parties"], ms: 40, en: "IM-101 → Kirari Zakka · supplier on file", ja: "IM-101 → きらり雑貨・仕入先は登録済み" },
    { n: ["memory"], ms: 320, en: "4 of 5 lines approved before (田中 08/21, 佐藤 09/03)", ja: "5行中4行は承認済み (田中 08/21、佐藤 09/03)" },
    { n: ["search"], ms: 2100, en: "New: 'Ceramic mug' → 6912.00, 6911.10, 6911.90 …", ja: "新規: 「Ceramic mug」→ 6912.00、6911.10 …" },
    { n: ["classifier"], ms: 1200, en: "Asks: porcelain/china, or other ceramic?", ja: "質問: 磁器か、それ以外の陶磁器か?" },
    { n: ["checks"], ms: 8, en: "qty × price = amount on all lines · FOB: add freight", ja: "全行で数量×単価=金額 · FOB: 運賃を加算" },
    { n: ["valuation"], ms: 240, en: "No payments outside the invoice for this supplier", ja: "この仕入先へのインボイス外の支払いなし" },
    { n: ["gate"], ms: 1, en: "4 green · 1 question · 1 document check", ja: "緑4 · 質問1 · 書類チェック1" },
    { n: ["broker"], ms: 0, en: "田中 taps 6912.00 and confirms", ja: "田中さんが 6912.00 を選び確定" },
    { n: ["learn"], ms: 210, en: "Ceramic mug → 6912.00 · 田中 · 12/12 written to Neo4j", ja: "Ceramic mug → 6912.00 · 田中 · 12/12 をNeo4jへ" },
    { n: ["exports", "history"], ms: 30, en: "CSV · entry CSV · JSON ready; added to the dashboard", ja: "CSV・申告入力CSV・JSON、ダッシュボードに追加" },
  ];

  const ABL_LABEL = {
    one_reader: ["Without Reader B", "読み取りBを外すと"], no_memory: ["Without the memory", "承認履歴を外すと"],
    no_addons: ["Without the outside-invoice check", "インボイス外の支払いチェックを外すと"], trust_model: ["If the AI decides instead of the broker", "通関士の代わりにAIが決めると"],
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const tt = (en, ja) => `<span class="t" lang="en">${esc(en)}</span><span class="t" lang="ja">${esc(ja)}</span>`;
  const yen = (n) => "¥" + Number(n || 0).toLocaleString("en-US");
  const icons = () => { if (window.lucide) window.lucide.createIcons({ attrs: { "stroke-width": 1.75 } }); };
  const reduced = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const SVGNS = "http://www.w3.org/2000/svg";

  function svgMarkup() {
    const edges = EDGES.map(([a, b, d, label, cls], i) => {
      const p = d();
      return `<path id="je-${i}" class="ja-edge ${cls || ""}" data-from="${a}" data-to="${b}" d="${p}" marker-end="url(#ja-arrow)"/>` +
        (label ? `<text class="ja-elabel" data-edge="${i}" text-anchor="middle"><tspan class="t" lang="en">${esc(label[0])}</tspan><tspan class="t" lang="ja">${esc(label[1])}</tspan></text>` : "");
    }).join("");
    const nodes = NODES.map((n) => `
      <g class="ja-node k-${n.kind}" data-node="${n.id}" tabindex="0" role="button" aria-label="${esc(n.en)}" transform="translate(${n.x} ${n.y})">
        <rect class="ja-box" width="${W}" height="${H}" rx="12"/>
        <rect class="ja-kindbar" width="5" height="${H - 20}" x="0" y="10" rx="2.5"/>
        <foreignObject x="12" y="0" width="${W - 16}" height="${H}">
          <div xmlns="http://www.w3.org/1999/xhtml" class="ja-fo"><i data-lucide="${n.icon}"></i><span class="ja-txt"><b class="t" lang="ja">${esc(n.ja)}</b><b class="t" lang="en">${esc(n.en)}</b>${n.sub ? `<small class="ja-sub"></small>` : ""}</span></div>
        </foreignObject>
        <circle class="ja-pulse" cx="${W - 12}" cy="12" r="4"/>
      </g>`).join("");
    return `<svg class="ja-svg" viewBox="0 0 1200 812" role="img" aria-label="Jizen architecture: data flow from the phone photo to the broker's answer and back into Neo4j">
      <defs>
        <marker id="ja-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" class="ja-arrowhead"/></marker>
        <filter id="ja-glow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
      </defs>
      <g class="ja-band ja-band--nebius" data-band="model">
        <rect x="40" y="16" width="1120" height="52" rx="12"/>
        <foreignObject x="56" y="16" width="1100" height="52"><div xmlns="http://www.w3.org/1999/xhtml" class="ja-bandtxt"><i data-lucide="cpu"></i><b>Nebius Token Factory</b>
          <span class="ja-chip k-model">Qwen3.8-27B</span><span class="ja-chip k-model">Nemotron-3.5-Super-VL</span><span class="ja-chip k-model">Qwen3-Embedding-8B</span><span class="ja-chip k-model">gpt-oss-120b</span></div></foreignObject>
      </g>
      ${edges}
      <g class="ja-dots"></g>
      ${nodes}
      <g class="ja-band ja-band--neo4j" data-band="graph">
        <rect x="40" y="744" width="1120" height="52" rx="12"/>
        <foreignObject x="56" y="744" width="1100" height="52"><div xmlns="http://www.w3.org/1999/xhtml" class="ja-bandtxt"><i data-lucide="share-2"></i><b>Neo4j Aura</b>
          <span class="ja-chip k-graph">${tt("HS tree · 6,939", "HSの木 · 6,939")}</span><span class="ja-chip k-graph">${tt("vector index · 5,613", "ベクトル索引 · 5,613")}</span><span class="ja-chip k-graph">${tt("approvals (who · when)", "承認 (誰が・いつ)")}</span><span class="ja-chip k-graph">${tt("outside-invoice payments", "インボイス外の支払い")}</span><span class="ja-chip k-graph">${tt("declarations", "申告の履歴")}</span></div></foreignObject>
      </g>
    </svg>`;
  }

  function listMarkup() {
    const order = ["phone", "intake", "readerA", "readerB", "align", "parties", "memory", "search", "classifier", "checks", "valuation", "gate", "broker", "learn", "exports", "history"];
    return `<ol class="ja-list">${order.map((id) => { const n = N[id]; return `<li class="ja-item k-${n.kind}" data-node="${id}" tabindex="0" role="button">
      <i data-lucide="${n.icon}"></i><span><b>${tt(n.en, n.ja)}</b><small>${esc(n.tech)}</small></span></li>`; }).join("")}</ol>`;
  }

  function mount(root) {
    if (!root || root.dataset.mounted) return;
    root.dataset.mounted = "1";
    root.classList.add("ja");
    root.innerHTML = `
      <div class="ja-bar">
        <button type="button" class="ja-play"><i data-lucide="play"></i>${tt("Play a scan", "スキャンを再生")}</button>
        <button type="button" class="ja-reset" hidden><i data-lucide="rotate-ccw"></i>${tt("Reset", "リセット")}</button>
        <span class="ja-clock" aria-live="off">0.0 s</span>
        <span class="ja-speed">${tt("shown about 4× faster than real time", "実時間の約4倍速で表示")}</span>
        <div class="ja-country" role="group" aria-label="Country of import"><span class="ja-country-l"><i data-lucide="globe"></i>${tt("Country", "輸入国")}</span><span class="ja-seg"></span></div>
        <ul class="ja-legend">${["model", "graph", "code", "human"].map((k) => `<li class="k-${k}"><i></i>${tt(KIND[k].en, KIND[k].ja)}</li>`).join("")}</ul>
      </div>
      <div class="ja-banner" hidden></div>
      <div class="ja-grid">
        <div class="ja-canvas">${svgMarkup()}${listMarkup()}</div>
        <aside class="ja-side" aria-live="polite">
          <div class="ja-panel"></div>
          <ol class="ja-timeline" hidden></ol>
        </aside>
      </div>`;
    icons();
    // edge labels sit above the middle of their path (never upside down)
    root.querySelectorAll(".ja-elabel").forEach((t) => {
      try {
        const p = root.querySelector(`#je-${t.dataset.edge}`), len = p.getTotalLength(), pt = p.getPointAtLength(len / 2);
        t.setAttribute("x", pt.x); t.setAttribute("y", pt.y - 9);
      } catch (e) { /* hidden on narrow screens */ }
    });
    const st = { removed: null, abl: null, playing: false, timer: null, sel: null, country: "JP", countries: {} };
    const $ = (s) => root.querySelector(s);
    const all = (s) => root.querySelectorAll(s);

    // country of import: changes the Valuation rule (CIF adds freight, FOB deducts it) and the filing system
    const BASE = { vt: N.valuation.tech, vw: N.valuation.what, et: N.exports.tech, ew: N.exports.what };
    const SHORT_FILING = { EU: "ATLAS · DMS · DELTA …" };
    function setCountry(c) {
      st.country = c.code;
      all(".ja-seg button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.c === c.code)));
      const cif = c.basis === "CIF";
      N.valuation.tech = `${c.law_en} · ${c.basis} · ${BASE.vt}`;
      N.valuation.what = [
        (cif ? `${c.name_en} values imports on a CIF basis: freight and insurance must be added. ` : `${c.name_en} values imports on a FOB basis: international freight on a CIF invoice must be deducted. `) + `Payments outside the invoice (moulds, free parts, royalties) are added under ${c.law_en}.`,
        (cif ? `${c.name_ja}はCIF基準: 運賃・保険料を加算。` : `${c.name_ja}はFOB基準: CIFインボイスの国際運賃を控除。`) + `インボイス外の支払い (金型・無償提供部品・ロイヤルティ) は${c.law_ja}で加算。`];
      N.exports.tech = `${c.filing} · ${c.code_name_en} · ${BASE.et}`;
      N.exports.what = [`Filed through ${c.filing} with ${c.authority_en}. ${BASE.ew[0]}`, `${c.authority_ja}へ ${c.filing} で申告。${BASE.ew[1]}`];
      const vsub = cif ? tt(`CIF · +freight`, `CIF · 運賃加算`) : tt(`FOB · −freight`, `FOB · 運賃控除`);
      const esub = esc(SHORT_FILING[c.code] || c.filing);
      root.querySelectorAll('[data-node="valuation"] .ja-sub').forEach((el) => { el.innerHTML = vsub; });
      root.querySelectorAll('[data-node="exports"] .ja-sub').forEach((el) => { el.innerHTML = esub; });
      root.querySelectorAll('.ja-list [data-node="valuation"] small').forEach((el) => { el.textContent = N.valuation.tech; });
      root.querySelectorAll('.ja-list [data-node="exports"] small').forEach((el) => { el.textContent = N.exports.tech; });
      ["valuation", "exports"].forEach((id) => root.querySelectorAll(`[data-node="${id}"]`).forEach((g) => { g.classList.remove("flash"); void g.getBoundingClientRect(); g.classList.add("flash"); }));
      if (st.sel === "valuation" || st.sel === "exports") select(st.sel);
    }
    fetch("/api/countries").then((r) => (r.ok ? r.json() : null)).then((d) => {
      if (!d || !Array.isArray(d.countries)) { root.querySelector(".ja-country").hidden = true; return; }
      const seg = root.querySelector(".ja-seg");
      seg.innerHTML = d.countries.map((c) => `<button type="button" data-c="${esc(c.code)}" title="${esc(c.name_en)} / ${esc(c.name_ja)}" aria-pressed="false">${esc(c.code)}</button>`).join("");
      st.countries = Object.fromEntries(d.countries.map((c) => [c.code, c]));
      seg.addEventListener("click", (ev) => { const b = ev.target.closest("button[data-c]"); if (b) setCountry(st.countries[b.dataset.c]); });
      setCountry(st.countries[d.default] || d.countries[0]);
      document.addEventListener("jizen:country", (ev) => { if (st.countries[ev.detail]) setCountry(st.countries[ev.detail]); });
    }).catch(() => { root.querySelector(".ja-country").hidden = true; });
    fetch("/static/ablation.json").then((r) => (r.ok ? r.json() : null)).then((a) => { if (a) st.abl = Object.fromEntries(a.rows.map((r) => [r.id, r])); if (st.sel) select(st.sel); }).catch(() => {});

    function ablLine(id) {
      const r = st.abl && st.abl[id];
      if (!r) return "";
      const full = st.abl.full || { green: 16, questions: 18, silent_errors: 0, missed_jpy: 0 };
      return `<dl class="ja-abl">
        <div><dt>${tt("passed without a question", "質問なしで通過")}</dt><dd>${r.green}<small> / ${r.lines}</small></dd><em>${tt(`full: ${full.green}`, `通常: ${full.green}`)}</em></div>
        <div><dt>${tt("questions", "質問")}</dt><dd>${r.questions}</dd><em>${tt(`full: ${full.questions}`, `通常: ${full.questions}`)}</em></div>
        <div class="${r.silent_errors ? "bad" : ""}"><dt>${tt("wrong but passed", "誤りのまま通過")}</dt><dd>${r.silent_errors}</dd><em>${tt(`full: ${full.silent_errors}`, `通常: ${full.silent_errors}`)}</em></div>
        <div class="${r.missed_jpy ? "bad" : ""}"><dt>${tt("left undeclared", "申告漏れ")}</dt><dd>${yen(r.missed_jpy)}</dd><em>${tt(`full: ${yen(full.missed_jpy)}`, `通常: ${yen(full.missed_jpy)}`)}</em></div>
      </dl><p class="ja-note">${tt(r.note_en || "", r.note_ja || "")}</p>`;
    }

    function select(id) {
      st.sel = id;
      const n = N[id];
      all("[data-node]").forEach((g) => g.classList.toggle("sel", g.dataset.node === id));
      all(".ja-edge").forEach((e) => e.classList.toggle("lit", e.dataset.from === id || e.dataset.to === id));
      const k = KIND[n.kind];
      const removable = !!n.remove;
      $(".ja-panel").innerHTML = `
        <p class="ja-kind k-${n.kind}"><i data-lucide="${k.icon}"></i>${tt(k.en, k.ja)}</p>
        <h3><i data-lucide="${n.icon}"></i>${tt(n.en, n.ja)}</h3>
        <p class="ja-tech">${esc(n.tech)}</p>
        <h4>${tt("What it does", "やること")}</h4><p>${tt(n.what[0], n.what[1])}</p>
        <h4>${tt("Why it is there", "なぜ必要か")}</h4><p>${tt(n.why[0], n.why[1])}</p>
        ${removable ? `<h4>${tt("Take it away (measured, 6 invoices · 24 lines)", "外すと (計測: 6枚・24行)")}</h4>
          <label class="ja-switch"><input type="checkbox" ${st.removed === id ? "checked" : ""}><span class="ja-track"><i></i></span>${tt("Remove this part", "この部分を外す")}</label>
          <div class="ja-abl-wrap">${ablLine(n.remove)}</div>` : `<p class="ja-always"><i data-lucide="lock"></i>${tt("Always on: the other parts depend on it.", "常に必要: 他の部分がこれに依存する。")}</p>`}`;
      const sw = $(".ja-panel .ja-switch input");
      if (sw) sw.addEventListener("change", () => removePart(sw.checked ? id : null));
      icons();
    }

    function removePart(id) {
      st.removed = id;
      all("[data-node]").forEach((g) => g.classList.toggle("removed", g.dataset.node === id));
      all(".ja-edge").forEach((e) => e.classList.toggle("cut", !!id && (e.dataset.from === id || e.dataset.to === id)));
      const b = $(".ja-banner");
      if (!id) { b.hidden = true; root.classList.remove("has-removed"); return; }
      root.classList.add("has-removed");
      const key = N[id].remove, r = st.abl && st.abl[key], lab = ABL_LABEL[key];
      b.hidden = false;
      b.innerHTML = `<i data-lucide="triangle-alert"></i><b>${tt(lab[0], lab[1])}:</b> ` + (r ? tt(
        `${r.green} of ${r.lines} lines pass on their own, ${r.questions} questions, ${r.silent_errors} wrong lines passed, ${yen(r.missed_jpy)} left undeclared.`,
        `24行中${r.green}行が自動で通過、質問${r.questions}、誤りの通過${r.silent_errors}行、申告漏れ${yen(r.missed_jpy)}。`) : "") +
        `<button type="button" class="ja-undo"><i data-lucide="undo-2"></i>${tt("Put it back", "元に戻す")}</button>`;
      b.querySelector(".ja-undo").addEventListener("click", () => { removePart(null); if (st.sel) select(st.sel); });
      icons();
    }

    // a dot that travels along an edge path (wide screens only)
    function travel(edgeEl, dur) {
      const dots = root.querySelector(".ja-dots");
      if (!dots || !edgeEl || reduced() || getComputedStyle(root.querySelector(".ja-svg")).display === "none") return;
      const len = edgeEl.getTotalLength();
      const c = document.createElementNS(SVGNS, "circle");
      c.setAttribute("r", "6"); c.setAttribute("class", "ja-dot");
      dots.appendChild(c);
      const t0 = performance.now();
      (function step(t) {
        const k = Math.min(1, (t - t0) / dur);
        const p = edgeEl.getPointAtLength(len * k);
        c.setAttribute("cx", p.x); c.setAttribute("cy", p.y);
        if (k < 1) requestAnimationFrame(step); else c.remove();
      })(t0);
    }

    function stop() {
      st.playing = false;
      clearTimeout(st.timer);
      root.classList.remove("playing");
      $(".ja-play").disabled = false;
    }
    function reset() {
      stop();
      all("[data-node]").forEach((g) => g.classList.remove("on", "done"));
      all(".ja-edge").forEach((e) => e.classList.remove("hot", "done"));
      $(".ja-timeline").hidden = true; $(".ja-timeline").innerHTML = "";
      $(".ja-clock").textContent = "0.0 s";
      $(".ja-reset").hidden = true;
    }
    function play() {
      reset();
      removePart(null);
      st.playing = true;
      root.classList.add("playing");
      $(".ja-play").disabled = true;
      $(".ja-reset").hidden = false;
      const tl = $(".ja-timeline");
      tl.hidden = false;
      let i = 0, clock = 0, prev = [];
      const SPEED = 0.25; // shown time = real time × SPEED (min 420 ms a step)
      const next = () => {
        if (!st.playing) return;
        if (i >= PLAY.length) {
          stop();
          tl.insertAdjacentHTML("beforeend", `<li class="ja-done"><i data-lucide="circle-check"></i>${tt(`Ready for the broker in ${(clock / 1000).toFixed(1)} s`, `${(clock / 1000).toFixed(1)}秒で通関士へ`)}</li>`);
          icons();
          return;
        }
        const s = PLAY[i++];
        const dur = Math.max(420, s.ms * SPEED);
        prev.forEach((id) => { const g = root.querySelector(`.ja-svg [data-node="${id}"]`); if (g) g.classList.replace("on", "done"); const li = root.querySelector(`.ja-list [data-node="${id}"]`); if (li) li.classList.replace("on", "done"); });
        s.n.forEach((id) => {
          root.querySelectorAll(`[data-node="${id}"]`).forEach((g) => g.classList.add("on"));
          all(`.ja-edge[data-to="${id}"]`).forEach((e) => { if (prev.includes(e.dataset.from) || (id === "checks" && e.dataset.from === "classifier")) { e.classList.add("hot"); travel(e, dur); } });
        });
        clock += s.ms;
        $(".ja-clock").textContent = (clock / 1000).toFixed(1) + " s";
        tl.insertAdjacentHTML("beforeend", `<li><span class="ja-t">${s.ms >= 1000 ? (s.ms / 1000).toFixed(1) + " s" : s.ms + " ms"}</span><span><b>${s.n.map((id) => tt(N[id].en, N[id].ja)).join(" ∥ ")}</b>${tt(s.en, s.ja)}</span></li>`);
        tl.scrollTop = tl.scrollHeight;
        select(s.n[0]);
        prev = s.n;
        st.timer = setTimeout(next, dur);
      };
      next();
    }

    root.addEventListener("click", (ev) => {
      const g = ev.target.closest("[data-node]");
      if (g && !st.playing) select(g.dataset.node);
    });
    root.addEventListener("keydown", (ev) => {
      const g = ev.target.closest("[data-node]");
      if (g && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); if (!st.playing) select(g.dataset.node); }
    });
    root.addEventListener("mouseover", (ev) => {
      const band = ev.target.closest("[data-band]");
      all("[data-node]").forEach((g) => g.classList.toggle("dim", !!band && !g.classList.contains(`k-${band.dataset.band}`)));
    });
    root.addEventListener("mouseleave", () => all("[data-node]").forEach((g) => g.classList.remove("dim")));
    $(".ja-play").addEventListener("click", play);
    $(".ja-reset").addEventListener("click", () => { reset(); select("phone"); });
    select("memory");
    // remove-a-part links elsewhere on the page: <a data-arch-remove="memory">
    document.addEventListener("click", (ev) => {
      const a = ev.target.closest("[data-arch-remove]");
      if (!a) return;
      ev.preventDefault();
      root.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
      reset(); select(a.dataset.archRemove); removePart(a.dataset.archRemove);
    });
    return { play, select, removePart };
  }

  window.JizenArch = { mount };
  document.querySelectorAll("[data-arch]").forEach((el) => mount(el));
})();
