"""Download one edition of Japan Customs' 実行関税率表 (applied tariff schedule): every chapter page, Japanese and English.

Usage:  python3 -I scripts/tariff_fetch.py 2026_12_03 [data/hs/raw]
Writes data/hs/raw/<edition>/j_NN.htm and e_NN.htm (the bytes as served, CP932), plus index_ja.htm / index_en.htm
and fetch_log.json (url, status, bytes, sha256, fetched_at). Files that already exist are kept (re-run to resume).

Polite: one request at a time, 1.5 s apart, a plain User-Agent, three retries with back-off. The data is published
under the Public Data License 1.0 (commercial reuse allowed); this only controls how fast we ask for it.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE_JA = "https://www.customs.go.jp/tariff/{edition}/"
BASE_EN = "https://www.customs.go.jp/english/tariff/{edition}/"
UA = "Mozilla/5.0 (compatible; tariff-schedule-fetch/1.0)"
GAP_S = 1.5


def get(url: str) -> tuple[int, bytes]:
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.status, r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(4 * (attempt + 1))
    raise SystemExit(f"failed: {url}: {last}")


def main() -> None:
    edition = sys.argv[1]
    root = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("data/hs/raw")
    out = root / edition
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "fetch_log.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else {}

    def fetch(url: str, dest: Path) -> None:
        if dest.exists() and dest.stat().st_size > 0:
            return
        status, body = get(url)
        dest.write_bytes(body)
        log[dest.name] = {"url": url, "status": status, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(),
                          "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        log_path.write_text(json.dumps(log, indent=1, sort_keys=True))
        print(f"{dest.name:16} {len(body):>8} bytes", flush=True)
        time.sleep(GAP_S)

    fetch(BASE_JA.format(edition=edition) + "index.htm", out / "index_ja.htm")
    fetch(BASE_EN.format(edition=edition) + "index.htm", out / "index_en.htm")
    chapters = sorted(set(re.findall(r"data/j_(\d{2})\.htm", (out / "index_ja.htm").read_bytes().decode("cp932", "replace"))))
    if not chapters:
        raise SystemExit("no chapter links found in the index")
    print(f"edition {edition}: {len(chapters)} chapters", flush=True)
    for ch in chapters:
        fetch(BASE_JA.format(edition=edition) + f"data/j_{ch}.htm", out / f"j_{ch}.htm")
        fetch(BASE_EN.format(edition=edition) + f"data/e_{ch}.htm", out / f"e_{ch}.htm")
    (out / "chapters.txt").write_text(" ".join(chapters) + "\n")
    print(f"done: {len(chapters)} chapters in {out}", flush=True)


if __name__ == "__main__":
    main()
