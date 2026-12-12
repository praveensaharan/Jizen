"""Live HTTP smoke test: start a private Jizen server (in-memory graph, port 8611), drive the real API, stop it.

  .venv/bin/python -I testset/jizen_regression/http_smoke.py [--port 8611] [--keep]

Real Nebius models; readings come from the regression read cache when present (same photos), so it is cheap.
ITSUMONO_GRAPH=memory: Neo4j, the :8600 server and Cloud Run are never touched (history stays in memory too).
Also checks that every /static asset referenced by the HTML pages exists. Writes http_smoke.json; exit 1 on failure.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GEN = HERE / "gen"
results: list[dict] = []


def check(name: str, ok: bool, detail: str = "", ms: int | None = None):
    results.append({"check": name, "ok": bool(ok), "detail": detail, "ms": ms})
    print(f"{'ok  ' if ok else 'FAIL'} {name:<58} {detail[:110]}", flush=True)


def timed(fn):
    t = time.monotonic()
    r = fn()
    return r, int((time.monotonic() - t) * 1000)


def live(url: str, uploads: bool) -> int:
    """Read-only checks against a deployed URL (+ optional sample uploads, never a confirm)."""
    c = httpx.Client(base_url=url.rstrip("/"), timeout=120, follow_redirects=True)
    h = c.get("/api/health").json()
    check("health", h.get("ok") is True, str(h))
    m = c.get("/api/models").json()
    check("models", bool(m.get("reader_a")) and bool(m.get("reader_b")), json.dumps(m, ensure_ascii=False)[:110])
    st, ms = timed(lambda: c.get("/api/selftest").json())
    check("selftest: all probes ok/warn", all(p["status"] in ("ok", "warn") for p in st),
          "; ".join(f"{p['id']}={p['status']}({p['ms']}ms)" for p in st), ms)
    for page in ("/", "/app", "/upload", "/dashboard", "/architecture", "/market"):
        r = c.get(page)
        if page == "/market" and r.status_code == 404:
            continue
        check(f"page {page}", r.status_code == 200 and "<html" in r.text.lower(), f"HTTP {r.status_code}")
        if r.status_code == 200:
            refs = set(re.findall(r'(?:src|href)="(/static/[^"#?]+)', r.text))
            missing = [u for u in sorted(refs) if c.get(u).status_code != 200]
            check(f"page {page}: {len(refs)} static refs resolve", not missing, ", ".join(missing))
    r = c.get("/static/content/results.json")
    if r.status_code == 200:
        check("public results.json has no bug list", "findings" not in r.json(), "")
    check("importers", len(c.get("/api/importers").json()) >= 3)
    check("countries", "countries" in c.get("/api/countries").json())
    sm = c.get("/api/samples").json()
    check("samples listed", len(sm) >= 3, ", ".join(x["id"] for x in sm))
    r, ms = timed(lambda: c.get("/api/hs/search", params={"q": "stainless steel hex bolt"}).json())
    check("HS search: steel bolt → 7318.15 in top 5", any(x["hs"] == "731815" for x in r[:5]), ", ".join(x["hs"] for x in r[:5]), ms)
    g = c.get("/api/graph/minami").json()
    check("graph minami", len(g.get("nodes", [])) > 5, f"{len(g.get('nodes', []))} nodes")
    check("audit + team", c.get("/api/audit").status_code == 200 and c.get("/api/team").status_code == 200)
    s = c.get("/api/history/summary").json()
    check("history summary", {"period", "kpis", "by_month"} <= set(s), json.dumps(s.get("kpis", {}))[:100])
    check("history list", "items" in c.get("/api/history", params={"limit": 5}).json())
    check("qr", c.get("/api/qr").status_code == 200)
    if uploads:
        def sample(sid, **form):
            return timed(lambda: c.post("/api/declarations/image", data={"sample": sid, **form}))
        r, ms = sample("kirari-1207")
        d = r.json()
        sts = [l["status"] for l in d.get("lines", [])]
        check("sample kirari-1207: 5 lines, ≥4 green, cif", r.status_code == 201 and len(sts) == 5 and sts.count("green") >= 4
              and "cif" in [f["id"] for f in d["flags"]], f"{sts} {[f['id'] for f in d.get('flags', [])]}", ms)
        if r.status_code == 201:
            i = d["decl_id"]
            check("declaration readable", c.get(f"/api/declarations/{i}").status_code == 200)
            check("image readable", c.get(f"/api/declarations/{i}/image").status_code == 200)
            check("export csv", c.get(f"/api/declarations/{i}/export", params={"format": "csv"}).status_code == 200)
        r, ms = sample("minami-0388")
        d = r.json()
        fl = sorted(f["id"] for f in d.get("flags", []))
        led = [l["status"] for l in d.get("lines", []) if "LED" in l["aligned"]["desc"]]
        check("sample minami-0388: mould + free parts + cif, LED conflict amber",
              {"addon:mould", "addon:free_parts", "cif"} <= set(fl) and led == ["amber"], f"{fl} LED={led}", ms)
        r, ms = sample("set-c", country="US")
        d = r.json()
        sts = {l["aligned"]["desc"]: l["status"] for l in d.get("lines", [])}
        fl = sorted(f["id"] for f in d.get("flags", []))
        check("sample set-c in US mode: AC adapter red, mould + free parts flagged",
              r.status_code == 201 and sts.get("AC adapter 65W") == "red" and {"addon:mould", "addon:free_parts"} <= set(fl)
              and d.get("country", "US") == "US", f"{sts} {fl} country={d.get('country')}", ms)
    (HERE / "http_smoke_live.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = [r for r in results if not r["ok"]]
    print(f"\n{len(results) - len(bad)}/{len(results)} checks passed against {url}")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8611)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--url", help="check a deployed server instead (read-only, nothing confirmed)")
    ap.add_argument("--uploads", action="store_true", help="with --url: also upload 3 bundled samples (creates drafts)")
    a = ap.parse_args()
    if a.url:
        return live(a.url, a.uploads)
    env = {**os.environ, "ITSUMONO_GRAPH": "memory", "READ_CACHE_DIR": str(HERE / "cache"), "PORT": str(a.port),
           "PUBLIC_BASE_URL": f"http://localhost:{a.port}"}
    log = open(HERE / "http_smoke_server.log", "w")
    srv = subprocess.Popen([str(ROOT / ".venv/bin/uvicorn"), "--factory", "jizen.app:create_app", "--host", "127.0.0.1",
                            "--port", str(a.port)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{a.port}"
    c = httpx.Client(base_url=base, timeout=120)
    try:
        for _ in range(120):
            try:
                if c.get("/api/health").status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            check("server starts", False, "no /api/health after 60 s")
            return 1
        h = c.get("/api/health").json()
        check("health: memory graph + nebius", h == {"ok": True, "graph": "memory", "llm": "nebius"}, str(h))

        st, ms = timed(lambda: c.get("/api/selftest").json())
        check("selftest: all probes ok/warn", all(p["status"] in ("ok", "warn") for p in st),
              "; ".join(f"{p['id']}={p['status']}" for p in st), ms)

        # pages + every referenced static asset
        for page in ("/", "/app", "/upload", "/dashboard", "/architecture"):
            r = c.get(page)
            check(f"page {page}", r.status_code == 200 and "<html" in r.text.lower(), f"HTTP {r.status_code}")
            if r.status_code == 200:
                refs = set(re.findall(r'(?:src|href)="(/static/[^"#?]+)', r.text))
                missing = [u for u in sorted(refs) if c.get(u).status_code != 200]
                check(f"page {page}: {len(refs)} static refs resolve", not missing, ", ".join(missing))

        def up(path, ctype, **form):
            with open(path, "rb") as f:
                return timed(lambda: c.post("/api/declarations/image", files={"file": (Path(path).name, f.read(), ctype)}, data=form))

        r, ms = up(GEN / "g01_kirari_all_green.png", "image/png")
        d = r.json()
        check("upload g01 → 201, 4 green, cif", r.status_code == 201 and [l["status"] for l in d["lines"]] == ["green"] * 4
              and [f["id"] for f in d["flags"]] == ["cif"], f"HTTP {r.status_code}", ms)
        g01 = d.get("decl_id")

        r, ms = up(GEN / "g11_no_importer_code.png", "image/png")
        check("upload without importer code → 422 importer_needed", r.status_code == 422
              and r.json()["detail"]["code"] == "importer_needed", f"HTTP {r.status_code}", ms)
        r, ms = up(GEN / "g11_no_importer_code.png", "image/png", importer_id="kirari")
        check("same photo + importer_id=kirari → 201", r.status_code == 201 and r.json()["importer"]["id"] == "kirari",
              f"HTTP {r.status_code}", ms)

        r, ms = up(GEN / "v_g01_heic.heic", "image/heic")
        check("HEIC phone photo → 201", r.status_code == 201, f"HTTP {r.status_code}", ms)
        r, ms = up(GEN / "v_g01_exif90.jpg", "image/jpeg")
        check("EXIF-rotated JPEG → 201 all green", r.status_code == 201 and all(l["status"] == "green" for l in r.json()["lines"]),
              f"HTTP {r.status_code}", ms)
        r = c.post("/api/declarations/image", files={"file": ("x.pdf", b"%PDF-1.4 nope", "application/pdf")})
        check("PDF / non-image → 400 bad_image", r.status_code == 400, f"HTTP {r.status_code} {r.text[:80]}")
        r = c.post("/api/declarations/image", files={"file": ("e.png", b"", "image/png")})
        check("empty file → 413", r.status_code == 413, f"HTTP {r.status_code}")

        # the table demo, through HTTP: 1207 (judge's line) → confirm → 1214 green
        r, ms = timed(lambda: c.post("/api/declarations/image", data={"sample": "kirari-1207", "trace_id": "smoke-1207"}))
        d = r.json()
        amb = [l for l in d.get("lines", []) if l["status"] != "green"]
        check("sample kirari-1207 → 4 green + 1 question", r.status_code == 201 and len(d["lines"]) == 5 and len(amb) == 1,
              f"HTTP {r.status_code} {[l['status'] for l in d.get('lines', [])]}", ms)
        tr = c.get("/api/trace/smoke-1207").json()
        check("live trace has reader events", tr.get("done") and any(e.get("agent") == "reader_a" for e in tr.get("events", [])),
              f"{len(tr.get('events', []))} events")
        i1207 = d.get("decl_id")
        r = c.post(f"/api/declarations/{i1207}/confirm", json={"broker": "回帰テスト"})
        check("confirm without answers → 400 not_ready", r.status_code == 400, str(r.json().get("detail", {}).get("missing")))
        body = {"broker": "回帰テスト", "decisions": [{"idx": amb[0]["idx"], "hs": "6912.00"}] if amb else [],
                "flags": [{"id": f["id"], "answer": f["answers"][0]["id"]} for f in d.get("flags", [])]}
        r, ms = timed(lambda: c.post(f"/api/declarations/{i1207}/confirm", json=body))
        check("confirm 1207 → learned Ceramic mug", r.status_code == 200 and any(x["desc"] == "Ceramic mug" for x in r.json()["learned"]),
              json.dumps(r.json().get("learned"), ensure_ascii=False)[:100], ms)
        r = c.post(f"/api/declarations/{i1207}/confirm", json=body)
        check("second confirm → already_confirmed", r.json().get("already_confirmed") is True)
        r, ms = timed(lambda: c.post("/api/declarations/image", data={"sample": "kirari-1214"}))
        d = r.json()
        check("sample kirari-1214 after learning → all green", r.status_code == 201 and all(l["status"] == "green" for l in d["lines"]),
              str([l["status"] for l in d.get("lines", [])]), ms)

        # the 84% case
        r, ms = timed(lambda: c.post("/api/declarations/image", data={"sample": "minami-0388"}))
        fl = sorted(f["id"] for f in r.json().get("flags", []))
        check("sample minami-0388 → mould + free parts + cif", fl == ["addon:free_parts", "addon:mould", "cif"], str(fl), ms)

        # reads
        inbox = c.get("/api/declarations").json()
        check("inbox lists the uploads", len(inbox) >= 6, f"{len(inbox)} items")
        for fmt in ("csv", "entry", "json"):
            r = c.get(f"/api/declarations/{i1207}/export?format={fmt}")
            check(f"export {fmt}", r.status_code == 200 and "attachment" in r.headers.get("content-disposition", ""), f"HTTP {r.status_code}")
        r = c.get(f"/api/declarations/{g01}/image")
        check("declaration image is JPEG", r.status_code == 200 and r.content[:2] == b"\xff\xd8", f"{len(r.content)} bytes")
        r, ms = timed(lambda: c.get("/api/hs/search", params={"q": "stainless steel hex bolt"}).json())
        check("HS search (live embedding) finds 7318.15", any(x["hs"] == "731815" for x in r[:10]), ", ".join(x["hs"] for x in r[:5]), ms)
        g = c.get("/api/graph/kirari").json()
        check("graph shows the learned edge", any(n["label"] == "Ceramic mug" for n in g["nodes"]), f"{len(g['nodes'])} nodes")
        check("audit + team", c.get("/api/audit").status_code == 200 and c.get("/api/team").status_code == 200)
        time.sleep(1.0)  # history writes run in a background thread
        hi = c.get("/api/history", params={"year": 2026}).json()
        check("history has the uploads (memory)", hi["count"] >= 6 and any(x["status"] == "confirmed" for x in hi["items"]),
              f"count={hi['count']}")
        s = c.get("/api/history/summary", params={"year": 2026}).json()
        check("history summary keys", {"period", "kpis", "by_month", "by_quarter", "by_importer", "by_chapter", "by_broker"} <= set(s))
        r = c.get("/api/history/export", params={"format": "csv", "year": 2026})
        check("history CSV export with BOM", r.status_code == 200 and r.content[:3] == b"\xef\xbb\xbf", f"HTTP {r.status_code}")
        check("qr", c.get("/api/qr").status_code == 200)
    finally:
        if not a.keep:
            srv.terminate()
            try:
                srv.wait(10)
            except subprocess.TimeoutExpired:
                srv.kill()
        log.close()
    (HERE / "http_smoke.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = [r for r in results if not r["ok"]]
    print(f"\n{len(results) - len(bad)}/{len(results)} checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
