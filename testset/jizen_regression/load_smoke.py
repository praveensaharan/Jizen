"""Several people photograph invoices at once: N concurrent uploads, real (uncached) reads, private server on :8612.

  .venv/bin/python -I testset/jizen_regression/load_smoke.py [--n 6]

Memory graph, no read cache: measures what a judge waits for at the table. Writes load_smoke.json.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
IMAGES = ["gen/g01_kirari_all_green.png", "gen/g05_minami_conflict_addons.png", "gen/g08_handwritten_new.png",
          "gen/v_g01_combo.jpg", "gen/g15_many_lines.png", "gen/v_g08_shadow.jpg", "gen/g13_cny_fca.png", "gen/g18_big_numbers.png"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--port", type=int, default=8612)
    a = ap.parse_args()
    env = {**os.environ, "ITSUMONO_GRAPH": "memory", "READ_CACHE_DIR": "", "PUBLIC_BASE_URL": f"http://localhost:{a.port}"}
    log = open(HERE / "load_smoke_server.log", "w")
    srv = subprocess.Popen([str(ROOT / ".venv/bin/uvicorn"), "--factory", "jizen.app:create_app", "--host", "127.0.0.1",
                            "--port", str(a.port)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{a.port}"
    out = []
    try:
        c = httpx.Client(base_url=base, timeout=180)
        for _ in range(120):
            try:
                if c.get("/api/health").status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)

        def one(i):
            p = HERE / IMAGES[i % len(IMAGES)]
            ctype = "image/png" if p.suffix == ".png" else "image/jpeg"
            t = time.monotonic()
            with httpx.Client(base_url=base, timeout=180) as cc:
                r = cc.post("/api/declarations/image", files={"file": (p.name, p.read_bytes(), ctype)})
            ms = int((time.monotonic() - t) * 1000)
            d = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            return {"i": i, "image": p.name, "http": r.status_code, "client_ms": ms, "timings_ms": d.get("timings_ms"),
                    "readers_ok": d.get("readers_ok"), "counts": {s: sum(l["status"] == s for l in d.get("lines", []))
                                                                 for s in ("green", "amber", "red")} if d.get("lines") else None,
                    "error": None if r.status_code == 201 else r.text[:200]}

        t0 = time.monotonic()
        with ThreadPoolExecutor(a.n) as pool:
            out = list(pool.map(one, range(a.n)))
        wall = int((time.monotonic() - t0) * 1000)
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
        log.close()
    for r in out:
        print(f"{r['http']} {r['client_ms'] / 1000:5.1f}s readers_ok={r['readers_ok']} {r['counts']} {r['image']} {r['error'] or ''}")
    ok = [r for r in out if r["http"] == 201]
    lat = sorted(r["client_ms"] for r in ok)
    summary = {"n": a.n, "ok": len(ok), "wall_ms": wall, "max_ms": lat[-1] if lat else None,
               "median_ms": lat[len(lat) // 2] if lat else None, "one_reader": sum(1 for r in ok if r["readers_ok"] == 1)}
    print(summary)
    (HERE / "load_smoke.json").write_text(json.dumps({"summary": summary, "uploads": out}, indent=1), encoding="utf-8")
    return 0 if len(ok) == a.n else 1


if __name__ == "__main__":
    sys.exit(main())
