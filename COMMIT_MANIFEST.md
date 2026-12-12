# Commit manifest for Jizen

Generated 2026-12-12 14:28 JST by collect_repo.sh from `/home/azureuser/hackathons/itsumono`. Target: https://github.com/praveensaharan/Jizen.git.
This file is for your review before the first commit. Commit it or delete it, as you prefer.

**Total: 306 files, 57MB** (before this manifest was written).

## Included

| Path | Files | Size | Note |
|---|---:|---:|---|
| `.dockerignore` | 1 | 141B |  |
| `.env.example` | 1 | 306B |  |
| `.gcloudignore` | 1 | 189B |  |
| `.gitignore` | 1 | 1.1KB | written by collect_repo.sh |
| `Dockerfile` | 1 | 526B |  |
| `NOTICE` | 1 | 1.8KB | written by collect_repo.sh |
| `README.md` | 1 | 3.4KB | written by collect_repo.sh (no README.md in the source) |
| `data/` | 8 | 1.2MB | partial: see below |
| `deploy_jizen.sh` | 1 | 2.2KB |  |
| `itsumono/` | 21 | 84KB |  |
| `jizen/` | 84 | 28MB | includes data/embeddings/*.f32 (23 MB): needed by the Docker build |
| `out/` | 35 | 10MB | partial: see below |
| `pytest.ini` | 1 | 189B |  |
| `requirements-dev.txt` | 1 | 19B |  |
| `requirements.txt` | 1 | 190B |  |
| `reset_demo.sh` | 1 | 585B |  |
| `run.sh` | 1 | 128B |  |
| `run_jizen.sh` | 1 | 136B |  |
| `scripts/` | 10 | 73KB |  |
| `templates/` | 3 | 7.6KB |  |
| `tests/` | 24 | 122KB |  |
| `testset/` | 107 | 18MB | partial: see below |

### Partial folders

| Path | Files | Size |
|---|---:|---:|
| `data/aliases.csv` | 1 | 2.9KB |
| `data/catalog.csv` | 1 | 24KB |
| `data/customers.json` | 1 | 1.1KB |
| `data/history.jsonl` | 1 | 44KB |
| `data/hs/` | 3 | 1.1MB |
| `data/text_orders.json` | 1 | 4.4KB |
| `testset/photos/` | 10 | 5.8MB |
| `testset/scripts/` | 1 | 4.2KB |
| `testset/truth/` | 30 | 24KB |
| `testset/user_data/` | 1 | 2.5KB |
| `testset/jizen_regression/README.md` | 1 | 3.4KB |
| `testset/jizen_regression/cases.json` | 1 | 136KB |
| `testset/jizen_regression/gen/` | 55 | 12MB |
| `testset/jizen_regression/http_smoke.json` | 1 | 4.3KB |
| `testset/jizen_regression/http_smoke.py` | 1 | 15KB |
| `testset/jizen_regression/http_smoke_live.json` | 1 | 3.5KB |
| `testset/jizen_regression/load_smoke.json` | 1 | 1.9KB |
| `testset/jizen_regression/load_smoke.py` | 1 | 3.7KB |
| `testset/jizen_regression/make_cases.py` | 1 | 38KB |
| `testset/jizen_regression/run_regression.py` | 1 | 47KB |
| `testset/jizen_regression/test_replay.py` | 1 | 2.7KB |
| `out/forms/` | 5 | 2.9MB |
| `out/jizen_forms/` | 9 | 2.3MB |
| `out/jizen_sets/` | 21 | 4.9MB |

## Excluded

| Path | Size in source | Reason |
|---|---:|---|
| `.env` | 581B | Secrets (API keys, Neo4j credentials). Never copied; `.env.example` has empty values and is included. |
| `.venv` | 390MB | Local virtualenv. Recreate it from requirements*.txt. |
| `.claude` | 175B | Local Claude Code settings. |
| `.pytest_cache` | 36KB | Test cache. `__pycache__/`, `*.pyc`, `*.log` and `.DS_Store` are also left out everywhere. |
| `logs` | 898KB | Runtime logs (server log, declaration log). |
| `out/forms` | 2.9MB | The out/ rule (only out/jizen_forms and out/jizen_sets are kept). Flagged below: a test checks these files. |
| `.hallmark` | 6.0MB | Output of a local screenshot-comparison tool. |
| `.superpowers` | 4.1MB | Coding-agent build-plan snapshots (old copies of the code). |
| `all` | 36MB | Whole folder, by the team rule: all/research/samples holds real third-party photos with unclear licences. The research notes go with it. |
| `data/embeddings` | 35MB | 35 MB Itsumono embedding cache, rebuilt on first run with a real embedding model; tests don't use it. Flagged below. |
| `data/hs/raw` | 4.9MB | Japan Customs pages and PDFs, only needed to rebuild data/hs/*.csv. Flagged below. |
| `data/hs/notes` | 44KB | Text extracted from those PDFs. Flagged below. |
| `testset/jizen_cache` | 9.7KB | Read cache (model outputs keyed by image hash). |
| `testset/jizen_regression/cache` | 168KB | Reader outputs, including readings of the real photos (team rule). Without it, test_replay.py skips most cases. |
| `testset/jizen_regression/cache_prompt_v1` | 151KB | Older reader cache, including real photos (team rule). |
| `testset/jizen_regression/real_truth` | 86KB | Answer keys transcribed from the real photos (team rule). |
| `testset/jizen_regression/ipp_manifest_v1.json` | 371KB | Answer key for the IPP benchmark images in all/research/samples (derived from excluded images; CC BY 4.0). |
| `testset/jizen_regression/report.md` | 137KB | Run report that quotes text read from the real photos. |
| `testset/jizen_regression/report.json` | 423KB | Same report as JSON. |
| `testset/jizen_regression/results.json` | 405KB | Per-case results, including real-photo rows with their text. |
| `testset/jizen_regression/golden.json` | 41KB | Snapshot whose real-photo rows quote line text. test_replay.py skips without it; a live run of run_regression.py rebuilds it. |
| `testset/jizen_regression/summary.json` | 13KB | Its findings name documents and shops seen in the real photos. The aggregate copy, jizen/static/content/results.json, is included. |
| `testset/jizen_regression/findings.json` | 5.2KB | Same findings (names from the real photos). |
| `testset/user_data/photos` | 3.2MB | Your own phone photos for regression runs (the README is kept). Not copied; flagged below. Ignored by .gitignore. |
| `testset/user_data/truth` | 9.2KB | Answer keys for those photos. Not copied; flagged below. Ignored by .gitignore. |

## Flagged: your decision

1. **jizen/data/embeddings/Qwen_Qwen3-Embedding-8B-1024.f32 (23MB): included** by the team rule, because the Docker build copies jizen/ and the vector search needs it. That is over 20 MB but under GitHub's 50 MB warning and 100 MB limit. The alternatives are Git LFS, or regenerating it with scripts/embed_hs.py (needs a Nebius key).
2. **data/embeddings/ (35MB): left out.** The Itsumono embedding cache (one 35 MB JSON). Include it with `INCLUDE_DATA_EMBEDDINGS=1`.
3. **out/forms/ (2.9MB): left out** under the out/ rule. These are synthetic PDFs, but `tests/test_forms.py::test_outputs_exist` checks that they exist, so that test fails without them. Regenerate them with `scripts/make_forms.py` (needs Playwright), or include them with `INCLUDE_OUT_FORMS=1`.
4. **data/hs/raw/ and data/hs/notes/ (4.9MB + 44KB): left out.** These are Japan Customs documents whose terms of use haven't been checked. The CSVs built from them are included. Include the documents with `INCLUDE_HS_RAW=1`.
5. **testset/photos/ (5.8MB): included.** These are not real photos: `scripts/make_forms.py` renders them from handwriting fonts and degrades them. tests/test_forms.py needs them.
6. **No LICENSE file.** A public repository without one is "all rights reserved". Pick a licence before you push. NOTICE lists the third-party licences to keep.
7. **The HS dataset licence** (ODC-PDDL-1.0) comes from the datahub.io page. The GitHub copy and the upstream WCO / UN Comtrade terms are still to verify (see NOTICE).
8. **test_replay.py** (not in the default `pytest` run, which only collects tests/) skips almost every case, because the regression cache and golden.json are left out. A live `run_regression.py` rebuilds both locally, and .gitignore keeps them out of the repo.
9. **testset/user_data/photos/ (11 files, 3.2MB) and truth/ (11 files): left out.** These are your own phone photos of the demo invoices and their answer keys. Phone photos can carry EXIF data (GPS location, device). If you want them in the repo, strip EXIF first, then remove the two lines from .gitignore and add them to the filter.

## Checks on this copy

- .env files in the copy: 0 (only `.env.example` is allowed).
- Symlinks in the copy: 0.
- Secret scan of the copy: no hits. Patterns: Nebius, Azure and Neo4j values, Neo4j URIs with credentials, sk-, AWS, GitHub, Slack and Google keys, private keys, bearer tokens and generic key/token/password assignments, plus the values of the secret keys in the source .env and the gcloud project id.
- Files over 20 MB: jizen/data/embeddings/Qwen_Qwen3-Embedding-8B-1024.f32 (22990848 bytes).
- testset/jizen_regression/cases.json refers to 64 images; 0 are missing from this copy.
- This is a snapshot. Other sessions were editing the source while it ran, so re-run `bash collect_repo.sh` after they finish (15:10 JST) and before you commit.
