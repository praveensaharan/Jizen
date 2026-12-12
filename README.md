# Jizen 事前

**Catches the mistakes customs auditors find, before the declaration is filed.**
税関の事後調査で見つかる申告ミスを、申告する前に見つける。

Jizen helps a licensed customs broker check an import declaration the way customs will audit it. Two AI models read a photo of the supplier's invoice independently. A Neo4j graph remembers what each importer's broker approved before, and any money the importer paid the supplier outside the invoice. A person answers only what is new.

**Live demo:** https://jizen-894526891132.asia-northeast1.run.app · **Slides:** [Jizen presentation (PDF, 21 slides)](docs/Jizen-presentation.pdf) · Built by **Team Jizen** · All companies and people in the demo are fictional.

![Jizen review screen: the invoice photo on the left; on the right, a ¥1,800,000 mould paid outside the invoice, asked as one question](docs/images/review.png)

---

## Contents

[The problem](#the-problem) · [Who it is for](#who-it-is-for) · [How it works](#how-it-works) · [Screenshots](#screenshots) · [Results](#results) · [How we compare](#how-we-compare) · [Architecture](#architecture) · [Japan 9-digit tariff data](#japan-9-digit-tariff-data) · [Tech stack](#tech-stack) · [Quick start](#quick-start) · [Tests](#tests) · [Project structure](#project-structure) · [API](#api) · [Limits](#honest-limits) · [Roadmap](#roadmap) · [Credits](#team-and-credits)

## The problem

Japan's Ministry of Finance published its post-clearance audit results on 2026-11-11 (audit year July 2025 – June 2026):

| Number | What it means |
|---|---|
| **72.3%** | of the 3,657 importers audited had under-declared |
| **¥12.7bn** | collected in back tax and penalties |
| **84.0%** | of errors: *the invoice was correct, the declaration was wrong* |

The errors are not on the supplier's paper. They happen at the desk, when a person turns a correct invoice into a declaration. The ministry's main example: a mould the importer paid for separately, outside the invoice, left out of the taxable value. Meanwhile import permits have grown about six times since 2016, and the number of licensed brokers has stayed flat.

## Who it is for

| | Who | Why they care |
|---|---|---|
| **User** | Licensed customs broker (通関士) at a broker firm | Six times the volume with the same people. One missed mould cost becomes the client's back tax. |
| **Payer** | In-house import team at a manufacturer or trader | The importer pays the back tax, and the mould payments sit in its own books. |
| **Also** | Small importer filing its own declarations | No expert on staff. Open a URL and photograph the invoice. |

## How it works

1. **Photograph the invoice.** A phone photo works, including handwriting.
2. **Two AIs read it separately.** Two vision models read the same photo without seeing each other. Any disagreement becomes a question.
3. **The graph remembers.** Neo4j holds this importer's approved codes (who approved them, and when) and payments to the supplier outside the invoice.
4. **Code checks, a person decides.** Arithmetic, CIF/FOB basis and the supplier's printed code are checked. The broker answers the questions and confirms. Each answer is stored with the broker's name, so the next invoice with the same words is green.

```mermaid
flowchart LR
  A[Phone photo] --> B[Reader A<br/>Qwen3.8-27B]
  A --> C[Reader B<br/>Nemotron-3.5-Super-VL]
  B --> D[Align and compare]
  C --> D
  D --> E[(Neo4j<br/>approvals, HS tree,<br/>outside-invoice payments)]
  E --> F[Checks:<br/>maths, CIF/FOB, printed code]
  F --> G{Broker<br/>answers and confirms}
  G -->|learned with name and date| E
```

### The green rule: never a silent wrong line

A line is **green** only when all four hold:

- the code is **this importer's own approved code** for these exact words;
- **both AI readers agree** on the words, quantity, unit price and amount;
- **quantity × unit price = amount**;
- if the supplier printed a code, **it matches the approved one**.

Otherwise the line is **amber** (one tap resolves it) or **red** (no candidate, arithmetic failure or unreadable numbers). A model's pick is never green.

## Screenshots

![Phone to laptop: the phone page with a Take a photo button, and the same invoice checked on the laptop seconds later](docs/images/phone-to-laptop.png)

![The review app, working: inbox, the invoice photo, and a ¥1,800,000 mould paid outside the invoice asked as one question, with a Confirm bar](docs/images/app-working.png)

| | |
|---|---|
| ![Home page](docs/images/home.png) **Home:** the whole story on one page, in English: the problem, who's who, how it works, proof, customers, competitors, scale and plans. | ![Live trace](docs/images/trace.png) **Behind the scenes:** each model, graph query and check, live. |
| ![Graph](docs/images/graph.png) **Graph:** words on the invoice → approved HS code, with who approved it; red dashed edges are payments outside the invoice. | ![Dashboard](docs/images/dashboard.png) **Dashboard:** every past declaration, totals by month, quarter and year, with export. |
| ![Architecture](docs/images/architecture.png) **Architecture:** an interactive data-flow diagram; switch a part off to see what breaks. | ![Customers and competitors](docs/images/market.png) **Customers and competitors:** who pays, who else is in the market, and what breaks at scale, with sources (on the home page). |

<p align="center"><img src="docs/images/phone.png" alt="Phone upload page with a large camera button" width="280"><br><b>Phone:</b> photograph the invoice; it appears on the broker's screen in seconds.</p>

## Results

**Live test run** (2026-12-12, both readers on Nebius; aggregates from `jizen/static/content/results.json`):

| Measure | Result |
|---|---|
| Documents / invoice lines | 117 / 346 |
| Wrong lines marked green | **0** |
| Wrong yen values | **0** |
| Outside-invoice and freight checks caught | **111 of 111** |
| Numbers read exactly | 97.3% |
| Median read time | 2.9 s (90th percentile 6.5 s) |
| Questions per declaration | 4.6 |

The set covers synthetic invoices (clean and photo-damaged), a public benchmark with synthetic handwriting, 29 public real-world photos, 11 generated supplier-style phone photos (`testset/user_data/make_user_photos.py`: euro decimal commas, RMB, NT$, a pen-added line, a wrong total, a missing consignee code) and phone photos of the demo invoices. Two readers from two vendors: on 290 lines read by both they agreed on a wrong number 3 times, and the arithmetic check turned all 3 red. Answer keys for the real photos were transcribed by an AI and spot-checked; they are not yet verified by a person, and no broker's own invoices have been tested.

**Take one part away** (6 demo invoices, 24 lines, live models; `scripts/ablation_jizen.py`):

| Removed | Passed, no question | Questions | Wrong but passed | Left undeclared |
|---|---:|---:|---:|---:|
| Nothing: full Jizen | 16 | 18 | **0** | ¥0 |
| The approval memory (Neo4j) | 0 | 34 | 0 | ¥0 |
| The second reader | 0 | 34 | 0 | ¥0 |
| The outside-invoice check (graph) | 16 | 14 | 0 | **¥4,240,000** |
| Everything: copy the supplier's HS code | 24 | 0 | **6** | ¥4,240,000 |
| The person: let the AI decide | 24 | 0 | **8 of 24** | ¥4,240,000 |

## How we compare

From each product's public pages and press (2026-12-12). "No" means no public claim, not proof the feature is missing. The full seven-tool table, with sources, is on the home page.

| | Jizen | NEC | Shippio | Digicust (EU) |
|---|---|---|---|---|
| Reads the invoice | Yes | Yes | Yes | Yes |
| Suggests HS codes | Yes | Yes | Partly | Yes |
| Files directly to customs | No | Partly | Partly | Yes |
| Remembers approvals (who, when) | Yes | Partly | Partly | Partly |
| **Checks money paid outside the invoice** | **Yes** | No | No | No |
| **Independent second reader** | **Yes** | No | No | No |

The last two rows: no competitor publicly claims these.

## Architecture

![Architecture: phone or laptop, a FastAPI app on Google Cloud Run (Tokyo), four models on Nebius Token Factory that propose, Neo4j Aura that remembers, and a licensed broker who decides; answers are written back to Neo4j](docs/images/stack.png)

The interactive version is on the home page: press Play to follow one scan through every part, or switch a part off to see what breaks.

## Japan 9-digit tariff data

Japan declares 9 digits (6 HS digits + 3 national). The full applied tariff schedule is now downloaded, cleaned and versioned by edition:

| Step | Command | Result |
|---|---|---|
| Download one edition (polite: one page every 1.5 s, resumable, sha256 logged) | `python3 -I scripts/tariff_fetch.py 2026_12_03` | 96 chapters, Japanese and English pages (chapter 77 is reserved) |
| Clean | `python3 -I scripts/tariff_build.py 2026_12_03` | `data/hs/2026_12_03/codes.csv`: **9,651** nine-digit codes under 5,611 subheadings, with Japanese and English descriptions, general / WTO / GSP / LDC and every EPA rate, units, other-law codes, and a manifest of counts and checks |
| Compare two editions | `python3 -I scripts/tariff_diff.py OLD/codes.csv NEW/codes.csv --approvals approvals.csv` | codes split, renumbered, removed, added or changed, and the saved approvals to re-check, each with one question and the new options |

Seasonal duties (bananas, oranges, grapes) are kept as one code with each rate labelled by its period. Status: the data and the edition diff are done; storing approvals at 9 digits in Neo4j (e.g. "Minami's bolt = 7318.15-011, approved by Tanaka"), the "which one?" question when a code splits, and the edition re-check are being wired in next. A model's pick will still never be green.

## Tech stack

| Layer | What we use |
|---|---|
| Vision readers | **Nebius Token Factory:** Qwen3.8-27B and Nemotron-3.5-Super-VL, run in parallel |
| HS search | **Nebius:** Qwen3-Embedding-8B over all 5,613 HS2022 subheadings, plus gpt-oss-120b to name candidate headings and the one fact to confirm |
| Memory | **Neo4j:** the HS tree with a native vector index, approvals with provenance, outside-invoice payments |
| Backend | Python, FastAPI, Pydantic |
| Frontend | Vanilla HTML, CSS and JavaScript; Lucide icons; vis-network for the graph |
| Deploy | Docker on Google Cloud Run (Tokyo, asia-northeast1) |
| Tariff data | Japan Customs applied tariff schedule, 2026-12-03 edition (`data/hs/`) |

## Quick start

Requires Python 3.12 (the version the Dockerfile uses).

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # fill in what you have; see below
./run_jizen.sh              # http://localhost:8600
```

Open `/` for the home page, `/app` for the review screen and `/upload` on a phone.

| Variable | Purpose |
|---|---|
| `NEBIUS_API_KEY`, `NEBIUS_BASE_URL` | Nebius Token Factory access |
| `READER_A_MODEL`, `READER_B_MODEL`, `TEXT_MODEL`, `EMBED_MODEL` | Model names |
| `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` | Neo4j (Aura works) |
| `ITSUMONO_GRAPH` | `neo4j` or `memory`. Defaults to `memory` when no `NEO4J_URI` is set |
| `ITSUMONO_LLM` | `nebius` or `fake`. Defaults to `fake` when no `NEBIUS_API_KEY` is set |

With no keys at all, Jizen runs on an in-memory graph and a fake model, which is enough to explore the UI and run the tests. To seed Neo4j, see `scripts/seed_jizen.py`. Before a demo, `./reset_demo.sh` clears learned items. `deploy_jizen.sh` builds and deploys to Cloud Run.

## Tests

```bash
.venv/bin/python -m pytest
```

`pytest.ini` skips the live tests by default (markers `neo4j` and `nebius`). Run them on purpose with `-m neo4j` or `-m nebius` when the keys are set.

## Project structure

```
.
├── jizen/                  # the Jizen app
│   ├── app.py              # FastAPI routes
│   ├── pipeline.py         # photo → readings → lines → checks → declaration; confirm → learn
│   ├── reader.py           # the two vision readers
│   ├── align.py            # line-by-line comparison of the two readings
│   ├── resolver.py         # HS candidates: approvals, vector search, model pick
│   ├── graph.py            # Neo4j and in-memory graph (same contract)
│   ├── countries.py        # country profiles: CIF/FOB basis, national digits, law
│   ├── history.py, export.py, team.py, trace.py
│   ├── data/               # HS2022 list, demo importers, suppliers, approvals, embeddings
│   ├── forms/              # generator for the synthetic demo invoices
│   ├── static/             # home (incl. customers & competitors), review app, phone page, dashboard, architecture
│   ├── SPEC.md             # behaviour and API
│   └── PITCH.md            # the pitch and demo script
├── itsumono/               # the read-twice engine Jizen grew out of (config, LLM, images)
├── scripts/                # seeding, embeddings, ablation, form generation, tariff fetch / build / diff
├── data/hs/                # Japan tariff schedule: 9-digit codes by edition (2026_12_03/)
├── tests/                  # pytest suite
├── testset/                # synthetic regression invoices and answer keys
├── out/                    # generated synthetic demo invoices
├── Dockerfile, deploy_jizen.sh, run_jizen.sh, reset_demo.sh
└── NOTICE                  # third-party material and licences
```

## API

Full details in [`jizen/SPEC.md`](jizen/SPEC.md) and [`jizen/HISTORY_API.md`](jizen/HISTORY_API.md).

| Method | Path | What it does |
|---|---|---|
| POST | `/api/declarations/image` | Upload an invoice photo (or `sample=<id>`). Returns the checked declaration |
| GET | `/api/declarations` · `/{id}` | Inbox list, and one declaration |
| POST | `/api/declarations/{id}/confirm` | The broker's answers. Learns approvals; idempotent |
| GET | `/api/declarations/{id}/export?format=csv\|entry\|json` | Line CSV, entry CSV for broker software, or JSON |
| GET | `/api/hs/search?q=` | Search HS codes for a line with no candidate |
| GET | `/api/graph/{importer_id}` | The importer's graph, for vis-network |
| GET | `/api/trace/{trace_id}` | Live record of one scan |
| GET | `/api/history`, `/api/history/summary` | Past declarations and totals for the dashboard |
| GET | `/api/countries`, `/api/health`, `/api/selftest` | Country profiles, health and the system check |

## Honest limits

- Approvals are stored at 6 digits today. The 9-digit table with duty and EPA rates is cleaned for all 96 chapters but not yet used by the app.
- The exchange rate is a fixed demo rate.
- Data is synthetic and the companies are fictional; the HS nomenclature is the public HS2022 list.
- It suggests and checks. The licensed customs broker decides and signs.

## Roadmap

- **Weekly customs exchange rate** from Japan Customs' published CSV, in place of the demo rate.
- **Japan 9-digit codes, duty and EPA rates:** the data is done (above); next, 9-digit approvals, the split question and the edition re-check, then duty, consumption-tax, EPA and other-law questions.
- **Published customs rulings** as a second tier of suggestions (never green on their own).
- **Accounting link** (freee, MoneyForward) to find payments made outside the invoice in the importer's own books.
- **Direct filing**: prepare the import declaration through the Cyber Port NACCS API; the broker still sends it.

## Team and credits

Built by **Team Jizen** for a hackathon, with **Nebius Token Factory** and **Neo4j**.

All companies, people and invoices in this repository are fictional. Third-party material and its licences are listed in [NOTICE](NOTICE): the HS2022 nomenclature dataset, Lucide icons, vis-network and Japan Customs tariff extracts.
