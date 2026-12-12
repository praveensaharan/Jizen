# Jizen (事前): the audit before customs' audit

Jizen helps a licensed customs broker (通関士) check an import declaration before customs does.

Take a phone photo of a commercial invoice. Two vision models on Nebius Token Factory read it independently, and any disagreement becomes a question. Each line gets an HS code from the importer's own approved history in Neo4j, or a question. Document-level checks look for costs paid outside the invoice (moulds, free parts) and for the CIF basis. The broker taps the answers. Each answer is stored with who approved it, so the next invoice with the same words is green.

A line is green only when it matches this importer's own approved history and both readers agree. Model picks are never green. Anything else is amber (one tap resolves it) or red.

Why: in Japan's Ministry of Finance post-clearance audits (published 2026-11-11), 72.3% of audited importers under-declared, ¥12.7bn was collected, and 84.0% of the errors were "invoice correct, declaration wrong".

Live demo: https://jizen-894526891132.asia-northeast1.run.app (`/` home page, `/app` review screen, `/upload` phone upload)

## Run

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env      # fill in the values
./run_jizen.sh            # http://localhost:8600
```

Variables in `.env` (see `.env.example`):

- Nebius Token Factory: `NEBIUS_API_KEY`, `NEBIUS_BASE_URL`, `READER_A_MODEL`, `READER_B_MODEL`, `TEXT_MODEL`, `EMBED_MODEL`
- Neo4j: `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`
- Mode: `ITSUMONO_GRAPH` (`neo4j` or `memory`), `ITSUMONO_LLM` (`nebius` or `fake`)
- Other: `CUTOFF`, `READ_TIMEOUT_S`, `DEFAULT_CLERK`, `PUBLIC_BASE_URL`, `READ_CACHE_DIR`, `AZURE_AI_ENDPOINT`, `AZURE_AI_API_KEY`, `MODEL_DEPLOYMENT`

The API and UI are described in [jizen/SPEC.md](jizen/SPEC.md). The pitch and the measured what-if table are in [jizen/PITCH.md](jizen/PITCH.md).

## Tests

```bash
.venv/bin/python -m pytest -m "not neo4j"
```

`-m "not neo4j"` replaces the default in `pytest.ini` (`not neo4j and not nebius`), so it also runs the live Nebius test, which needs `NEBIUS_API_KEY`.

## Layout

- `jizen/`: the FastAPI app, static UI (`jizen/static/`), data and printable forms
- `itsumono/`: the earlier engine Jizen grew out of (read twice, ask don't guess, learn with provenance; first used on wholesaler FAX orders)
- `scripts/`, `tests/`, `testset/`, `templates/`, `data/`

## Data

All names are fictional. The data is synthetic and the companies are fictional; the HS nomenclature is the public WCO list (HS2022). Japan's 9-digit national codes and duty rates are not included (6-digit HS only), and the exchange rate is a fixed demo rate. Jizen suggests and checks; the 通関士 decides. Third-party material is listed in [NOTICE](NOTICE).

## Sponsors

- **Nebius Token Factory**: two vision readers (Qwen3.8-27B and Nemotron-3.5-Super-VL), Qwen3-Embedding-8B for all 5,613 HS2022 subheadings, and gpt-oss-120b to propose a code with the one fact the broker must confirm.
- **Neo4j**: the source of truth. It holds the HS tree with a native vector index, each importer's approved classifications with who approved them and when, and money paid to a supplier outside the invoice.
