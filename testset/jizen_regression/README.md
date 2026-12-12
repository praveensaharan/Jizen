# Jizen regression set

Test data and runners for Jizen. Nothing here changes Jizen code, and nothing touches Neo4j: every run uses a fresh in-memory graph seeded from `jizen/data`.

## What's here

| Path | What it is |
|---|---|
| `make_cases.py` | Builds `gen/` (invoices in Jizen's own layout, one per rule, plus photo-damage variants) and `cases.json` (the truth and what Jizen must do). |
| `cases.json` | 60 cases: 23 rule cases, 24 photo variants, the 6 demo samples, 3 wrong documents (packing list, B/L, tooling invoice) and 4 non-documents. |
| `real_truth/` | Answer keys for 44 real photos in `all/research/samples`: 15 IPP benchmark invoices (official key plus qty/price), 18 modern real documents, and 11 stress documents (Japanese slips, 1857–1918 bills). Labelled from the images by Claude; not checked by a person. |
| `ipp_manifest_v1.json` | The official answer key of the IPP benchmark (CC BY 4.0). |
| `run_regression.py` | The live run: Nebius readers plus HS search, scored against the truth. Writes `report.md`, `report.json` and `golden.json`. |
| `test_replay.py` | Offline pytest. Replays the cached readings through the current code and compares the result with `golden.json`. |
| `http_smoke.py` | Starts a private server (port 8611, memory graph), drives every API route and checks static links. |
| `cache/` | Reader outputs keyed by image hash, so re-runs cost nothing for the readers. |
| `tests/test_jizen_api.py` | Offline API contract tests (TestClient, FakeLLM). This one lives in the repo's `tests/`. |

## Run

```bash
.venv/bin/python -I testset/jizen_regression/make_cases.py            # rebuild images + cases.json (needs Playwright)
.venv/bin/python -I testset/jizen_regression/run_regression.py        # live, all 104 cases + 3 sequences (~5 min uncached)
.venv/bin/python -I testset/jizen_regression/run_regression.py --only g05,d_set --workers 4
.venv/bin/python -I testset/jizen_regression/run_regression.py --offline   # no network
.venv/bin/python -m pytest -q testset/jizen_regression/test_replay.py tests/test_jizen_api.py
.venv/bin/python -I testset/jizen_regression/http_smoke.py
```

## How cases are scored

**Hard failures** (exit code 1) are broken promises:

- a wrong green: green, but the qty, price, amount or HS code differs from the paper, or a green phantom line;
- a missing document check (`cif`, `addon:*`, `supplier_new` or `total`);
- the wrong importer or supplier match;
- a planted arithmetic error that isn't red;
- a dropped line with no total flag to warn about it;
- an unexpected HTTP outcome;
- a broken learn, duplicate or confirm step in a sequence.

**Warnings**:

- misread header fields;
- extra flags;
- phantom non-green lines;
- a line that should be green but a reader misread turned amber (safe, but the demo line isn't green);
- slow reads;
- results on probe cases (known design questions, such as near-identical supplier names).

## Load
`load_smoke.py --n 6` sends 6 uploads at once to a private server (port 8612, no read cache) and records what each person waits for. Use it after any change to the upload path.

## Results for the UI
Every live run (or `run_regression.py --summary-only`) writes `summary.json`, plus a copy at `jizen/static/content/results.json` (served at `/static/content/results.json`). Curated findings live in `findings.json`.

## Experiments
`run_regression.py --cache-dir <dir> --out-suffix _name` writes only `report_name.json`. It doesn't touch the golden snapshot, the summary or the public file. Set `NO_THINK_MODELS=...` to test models with reasoning switched off. Kept caches:
- `cache_prompt_v1/`: the first prompt;
- `cache_prompt_v2_think/`: the charges prompt with reader B thinking;
- `cache_exp_nothink_ab/`: both readers without thinking.

`cache/` holds the current production setting: reader B without thinking, since 14:52.
