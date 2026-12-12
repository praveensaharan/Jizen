"""Jizen HTTP API contract, offline: FastAPI TestClient + FakeLLM + MemoryGraph (History in memory). No network, no Neo4j.

Covers every route in jizen/app.py: upload errors and successes, inbox, declaration/image/trace, exports, confirm
(not ready, bad code, success, idempotent), learning, HS search, graph, audit/team, history (list/summary/export),
QR, static pages. Owned by the test session; see testset/jizen_regression/ for the live regression run.
"""
from __future__ import annotations

import io
import time
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from itsumono.config import load_settings
from itsumono.llm import FakeLLM
from jizen.app import STATIC, create_app
from jizen.data import JST
from jizen.embed import Embedder, _fake_vec
from jizen.graph import MemoryGraph
from jizen.pipeline import DeclStore, Deps

KIRARI = ("IM-101", "Hanoi Craft Ceramics JSC")
MINAMI = ("IM-202", "Shenzhen Brightway Electronics Co., Ltd.")


def _img(color=(255, 255, 255), fmt="PNG", size=(60, 40), **save) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, fmt, **save)
    return b.getvalue()


def _line(desc, qty, price, amount, hs=None, row=None, hw=False):
    return {"desc": desc, "qty": qty, "unit": "pcs", "unit_price": price, "amount": amount, "hs": hs, "row": row, "handwritten": hw}


def _reading(code, supplier, lines, terms="FOB Haiphong", total=None, invoice_no="INV-API-1"):
    return {"importer_code": code, "supplier_name": supplier, "invoice_no": invoice_no, "currency": "USD",
            "incoterms": terms, "total": total, "lines": lines}


GREEN_ONLY = _reading(*KIRARI, [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1)])
WITH_NEW = _reading(*KIRARI, [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1),
                              _line("Ceramic teapot 1L", 50, 4.80, 240.0, None, 2, True)])


@pytest.fixture
def env(tmp_path):
    s = load_settings()
    llm = FakeLLM()
    t = [0]

    def clock():  # every upload gets its own second, like real use
        t[0] += 1
        return datetime(2026, 12, 12, 14, 0, t[0] % 60, tzinfo=JST)

    deps = Deps(settings=s, llm=llm, graph=MemoryGraph(fake_embed=_fake_vec), embedder=Embedder(s, llm),
                store=DeclStore(tmp_path / "j.jsonl"), clock=clock)
    return deps, TestClient(create_app(deps))


def queue(deps, a, b=None):
    deps.llm.script.setdefault(deps.settings.reader_a, []).append(a)
    deps.llm.script.setdefault(deps.settings.reader_b, []).append(b if b is not None else a)


def post(client, data=None, ctype="image/png", name="invoice.png", **form):
    files = {"file": (name, data, ctype)} if data is not None else None
    return client.post("/api/declarations/image", files=files, data=form or None)


def upload_ok(deps, client, reading=GREEN_ONLY, color=(255, 255, 255), **form):
    queue(deps, reading)
    r = post(client, _img(color), **form)
    assert r.status_code == 201, r.text
    return r.json()


def wait_for(fn, timeout=3.0):
    """History writes run in a background thread after upload/confirm."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.05)
    return fn()


# ----------------------------------------------------------------------------- basics
def test_health_models_importers_countries(env):
    deps, c = env
    assert c.get("/api/health").json() == {"ok": True, "graph": "memory", "llm": "fake"}
    m = c.get("/api/models").json()
    assert m["reader_a"] == deps.settings.reader_a and m["reader_b"] == deps.settings.reader_b and m["graph"] == "in-memory graph"
    ids = {i["id"]: i["code"] for i in c.get("/api/importers").json()}
    assert ids == {"kirari": "IM-101", "minami": "IM-202", "aoba": "IM-303"}
    co = c.get("/api/countries").json()
    assert co["default"] and any(x["code"] == "JP" for x in co["countries"])


def test_samples_list_and_thumbs(env):
    _, c = env
    s = c.get("/api/samples").json()
    assert [x["id"] for x in s][:3] == ["kirari-1207", "kirari-1214", "minami-0388"]
    assert all("truth" not in x for x in s)
    assert c.get(s[0]["thumb"]).status_code == 200


@pytest.mark.parametrize("path", ["/", "/app", "/upload", "/dashboard", "/architecture"])
def test_static_pages(env, path):
    _, c = env
    target = {"/": "home.html", "/app": "index.html", "/upload": "upload.html", "/dashboard": "dashboard.html",
              "/architecture": "architecture.html"}[path]
    if not (STATIC / target).is_file():
        pytest.skip(f"{target} not written yet")
    r = c.get(path)
    assert r.status_code == 200 and "<html" in r.text.lower()


def test_qr_png(env):
    _, c = env
    r = c.get("/api/qr")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.headers["x-upload-url"].endswith("/upload")
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"


# ----------------------------------------------------------------------------- upload errors
def test_upload_without_file_is_422_no_file(env):
    _, c = env
    r = c.post("/api/declarations/image")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_file"


def test_upload_empty_file_is_413(env):
    _, c = env
    r = post(c, b"")
    assert r.status_code == 413 and r.json()["detail"]["code"] == "bad_file"


def test_upload_over_25mb_is_413(env):
    _, c = env
    r = post(c, b"\0" * (25 * 1024 * 1024 + 1))
    assert r.status_code == 413


def test_upload_not_an_image_is_400_bad_image(env):
    _, c = env
    r = post(c, b"%PDF-1.7 this is not a photo", ctype="application/pdf", name="x.pdf")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_image"


def test_unknown_sample_is_404(env):
    _, c = env
    r = c.post("/api/declarations/image", data={"sample": "nope"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "no_sample"


def test_unreadable_importer_is_422_then_picking_the_importer_works(env):
    deps, c = env
    queue(deps, _reading(None, KIRARI[1], [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1)]))
    r = post(c, _img())
    assert r.status_code == 422 and r.json()["detail"]["code"] == "importer_needed"
    queue(deps, _reading(None, KIRARI[1], [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1)]))
    r = post(c, _img(), importer_id="kirari")
    assert r.status_code == 201 and r.json()["importer"]["id"] == "kirari"


def test_readers_disagreeing_on_importer_is_422(env):
    deps, c = env
    queue(deps, _reading("IM-101", KIRARI[1], [_line("Stoneware mug 350ml", 1, 1.0, 1.0)]),
          _reading("IM-202", KIRARI[1], [_line("Stoneware mug 350ml", 1, 1.0, 1.0)]))
    assert post(c, _img()).status_code == 422


def test_unknown_importer_id_is_ignored_and_the_code_is_used(env):
    deps, c = env
    queue(deps, GREEN_ONLY)
    r = post(c, _img(), importer_id="not-a-client")
    assert r.status_code == 201 and r.json()["importer"]["id"] == "kirari"


def test_both_readers_failing_is_503(env):
    _, c = env  # nothing scripted: both FakeLLM readers raise
    r = post(c, _img())
    assert r.status_code == 503 and r.json()["detail"]["code"] == "reader_failed"


def test_one_reader_failing_still_files_but_nothing_is_green(env):
    deps, c = env
    deps.llm.script[deps.settings.reader_a] = [GREEN_ONLY]
    r = post(c, _img())
    assert r.status_code == 201
    d = r.json()
    assert d["readers_ok"] == 1 and all(l["status"] != "green" for l in d["lines"])


@pytest.mark.parametrize("fmt,ctype", [("JPEG", "image/jpeg"), ("HEIF", "image/heic"), ("WEBP", "image/webp")])
def test_phone_formats_are_accepted(env, fmt, ctype):
    deps, c = env
    import pillow_heif
    pillow_heif.register_heif_opener()
    queue(deps, GREEN_ONLY)
    r = post(c, _img(fmt=fmt), ctype=ctype, name=f"p.{fmt.lower()}")
    assert r.status_code == 201, r.text
    img = c.get(f"/api/declarations/{r.json()['decl_id']}/image")
    assert img.headers["content-type"] == "image/jpeg" and img.content[:2] == b"\xff\xd8"


def test_exif_rotated_photo_is_stored_upright(env):
    deps, c = env
    ex = Image.Exif()
    ex[0x0112] = 6  # stored sideways, viewer rotates 90° clockwise
    queue(deps, GREEN_ONLY)
    r = post(c, _img(size=(40, 80), fmt="JPEG", exif=ex), ctype="image/jpeg", name="side.jpg")
    assert r.status_code == 201
    stored = Image.open(io.BytesIO(c.get(f"/api/declarations/{r.json()['decl_id']}/image").content))
    assert stored.size == (80, 40)


def test_huge_photo_is_downscaled(env):
    deps, c = env
    queue(deps, GREEN_ONLY)
    r = post(c, _img(size=(4800, 3600), fmt="JPEG", quality=60), ctype="image/jpeg", name="big.jpg")
    assert r.status_code == 201
    stored = Image.open(io.BytesIO(c.get(f"/api/declarations/{r.json()['decl_id']}/image").content))
    assert max(stored.size) == 2000


def test_sample_upload_uses_the_bundled_image(env):
    deps, c = env
    queue(deps, _reading(*MINAMI, [_line("USB-C cable 1m", 4000, 0.62, 2480.0, "8544.42", 1)], terms="CIF Tokyo"))
    r = c.post("/api/declarations/image", data={"sample": "set-c"})
    assert r.status_code == 201
    assert {f["id"] for f in r.json()["flags"]} == {"addon:mould", "addon:free_parts"}


# ----------------------------------------------------------------------------- inbox, declaration, trace
def test_inbox_lists_newest_first_with_counts(env):
    deps, c = env
    d1 = upload_ok(deps, c, GREEN_ONLY, (255, 255, 255))
    d2 = upload_ok(deps, c, WITH_NEW, (250, 250, 250))
    inbox = c.get("/api/declarations").json()
    assert [x["decl_id"] for x in inbox] == [d2["decl_id"], d1["decl_id"]]
    assert inbox[0]["counts"] == {"green": 1, "amber": 1, "red": 0} and inbox[0]["flags"] == 1 and not inbox[0]["confirmed"]


def test_declaration_image_trace_and_404s(env):
    deps, c = env
    d = upload_ok(deps, c, trace_id="t-api-1")
    assert d["trace_id"] == "t-api-1"
    got = c.get(f"/api/declarations/{d['decl_id']}").json()
    assert got["decl_id"] == d["decl_id"] and got["history_status"] == "draft"
    assert c.get(f"/api/declarations/{d['decl_id']}/image").status_code == 200
    tr = c.get(f"/api/declarations/{d['decl_id']}/trace").json()
    assert tr["done"] and tr["decl_id"] == d["decl_id"] and any(e["agent"] == "reader_a" for e in tr["events"])
    live = c.get("/api/trace/t-api-1?since=0").json()
    assert live["done"] and live["events"]
    assert c.get("/api/trace/not-started-yet").json()["events"] == []
    for path in ("/api/declarations/nope", "/api/declarations/nope/image", "/api/declarations/nope/trace",
                 "/api/declarations/nope/export"):
        assert c.get(path).status_code == 404, path
    assert c.post("/api/declarations/nope/confirm", json={"broker": "田中"}).status_code == 404


def test_same_photo_twice_is_marked_duplicate(env):
    deps, c = env
    a = upload_ok(deps, c)
    b = upload_ok(deps, c)
    assert not a["duplicate"] and b["duplicate"]


# ----------------------------------------------------------------------------- exports
def test_exports_before_and_after_confirm(env):
    deps, c = env
    d = upload_ok(deps, c, WITH_NEW)
    i = d["decl_id"]
    r = c.get(f"/api/declarations/{i}/export?format=csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and "INV-API-1" in r.headers["content-disposition"]
    assert r.content.startswith(b"\xef\xbb\xbf") and "Stoneware mug 350ml" in r.text
    assert c.get(f"/api/declarations/{i}/export?format=entry").status_code == 200
    j = c.get(f"/api/declarations/{i}/export?format=json").json()
    assert j["confirmed"] is False and j["declaration"]["decl_id"] == i
    assert c.get(f"/api/declarations/{i}/export?format=xml").status_code == 400
    c.post(f"/api/declarations/{i}/confirm", json={"broker": "佐藤", "decisions": [{"idx": 1, "hs": "6912.00"}],
                                                  "flags": [{"id": "cif", "answer": "added"}]})
    j = c.get(f"/api/declarations/{i}/export?format=json").json()
    assert j["confirmed"] is True and "佐藤" in str(j)


# ----------------------------------------------------------------------------- confirm + learning
def test_confirm_not_ready_lists_what_is_missing(env):
    deps, c = env
    d = upload_ok(deps, c, WITH_NEW)
    r = c.post(f"/api/declarations/{d['decl_id']}/confirm", json={"broker": "田中"})
    assert r.status_code == 400
    det = r.json()["detail"]
    assert det["code"] == "not_ready" and "line 2" in det["missing"] and "flag cif" in det["missing"]


def test_confirm_rejects_a_code_that_is_not_an_hs6(env):
    deps, c = env
    d = upload_ok(deps, c, WITH_NEW)
    for bad in ("6912", "123456", "000000", "abc"):
        r = c.post(f"/api/declarations/{d['decl_id']}/confirm",
                   json={"decisions": [{"idx": 1, "hs": bad}], "flags": [{"id": "cif", "answer": "added"}]})
        assert r.status_code == 400, bad


def test_confirm_rejects_the_wco_total_pseudo_code_999999(env):
    deps, c = env
    d = upload_ok(deps, c, WITH_NEW)
    r = c.post(f"/api/declarations/{d['decl_id']}/confirm",
               json={"decisions": [{"idx": 1, "hs": "9999.99"}], "flags": [{"id": "cif", "answer": "added"}]})
    assert r.status_code == 400


def test_confirm_learns_is_idempotent_and_next_invoice_is_green(env):
    deps, c = env
    d = upload_ok(deps, c, WITH_NEW)
    body = {"broker": "田中", "decisions": [{"idx": 1, "hs": "6912.00"}], "flags": [{"id": "cif", "answer": "added"}]}
    r = c.post(f"/api/declarations/{d['decl_id']}/confirm", json=body).json()
    assert r["learned"] == [{"desc": "Ceramic teapot 1L", "hs": "6912.00", "importer": "kirari", "importer_name": "株式会社きらり雑貨",
                             "approved_by": "田中", "n": 1}]
    assert r["already_confirmed"] is False and r["csv"].count("\n") == 3
    again = c.post(f"/api/declarations/{d['decl_id']}/confirm", json=body).json()
    assert again["already_confirmed"] is True and again["learned"] == []
    assert c.get(f"/api/declarations/{d['decl_id']}").json()["history_status"] == "confirmed"
    assert c.get("/api/declarations").json()[0]["confirmed"] is True
    nxt = upload_ok(deps, c, _reading(*KIRARI, [_line("ceramic teapot 1l", 20, 4.80, 96.0, None, 1, True)], invoice_no="INV-API-2"),
                    (10, 10, 10))
    assert nxt["lines"][0]["status"] == "green" and nxt["lines"][0]["candidates"][0]["approved_by"] == "田中"
    # the graph view shows the new approval
    g = c.get("/api/graph/kirari").json()
    assert any(n["label"] == "Ceramic teapot 1L" for n in g["nodes"])


def test_addon_answer_add_is_allocated_in_the_csv(env):
    deps, c = env
    d = upload_ok(deps, c, _reading(*MINAMI, [_line("USB-C cable 1m", 5000, 0.62, 3100.0, "8544.42", 1)], terms="CIF Tokyo"))
    r = c.post(f"/api/declarations/{d['decl_id']}/confirm",
               json={"flags": [{"id": "addon:mould", "answer": "add"}, {"id": "addon:free_parts", "answer": "add"}]}).json()
    row = r["csv"].splitlines()[1].split(",")
    assert row[10] == "2120000" and "¥2,120,000" in r["report_ja"]


# ----------------------------------------------------------------------------- HS search, graph, team
def test_hs_search_by_code_text_and_empty(env):
    _, c = env
    hits = c.get("/api/hs/search?q=6912").json()
    assert hits and all(h["hs"].startswith("6912") for h in hits) and hits[0]["step"] == "manual"
    assert c.get("/api/hs/search?q=").json() == []
    txt = c.get("/api/hs/search?q=ceramic tableware").json()
    assert txt and all(len(h["hs"]) == 6 for h in txt)


def test_graph_endpoint_shape_and_404(env):
    _, c = env
    g = c.get("/api/graph/minami").json()
    groups = {n["group"] for n in g["nodes"]}
    assert {"importer", "supplier", "desc", "hs6", "hs4", "hs2", "addon"} <= groups
    ids = {n["id"] for n in g["nodes"]}
    assert all(e["from"] in ids and e["to"] in ids for e in g["edges"])
    assert c.get("/api/graph/nobody").status_code == 404


def test_audit_and_team(env):
    _, c = env
    a = c.get("/api/audit?importer_id=kirari&limit=3").json()
    assert len(a) == 3 and all(r["importer_id"] == "kirari" for r in a)
    assert c.get("/api/audit?importer_id=nobody").status_code == 404
    t = c.get("/api/team").json()
    assert t["totals"]["importers"] == 3 and {b["name"] for b in t["brokers"]} >= {"田中", "佐藤"}


# ----------------------------------------------------------------------------- history (HISTORY_API.md)
def test_history_draft_then_confirmed_summary_and_exports(env):
    deps, c = env
    d = upload_ok(deps, c, WITH_NEW)
    i = d["decl_id"]
    items = wait_for(lambda: [x for x in c.get("/api/history?year=2026").json()["items"] if x["decl_id"] == i])
    assert items and items[0]["status"] == "draft" and items[0]["lines"] == 2
    c.post(f"/api/declarations/{i}/confirm", json={"broker": "田中", "decisions": [{"idx": 1, "hs": "6912.00"}],
                                                  "flags": [{"id": "cif", "answer": "added"}]})
    conf = wait_for(lambda: [x for x in c.get("/api/history?year=2026&status=confirmed").json()["items"] if x["decl_id"] == i])
    assert conf and conf[0]["broker"] == "田中" and conf[0]["goods_value_jpy"] == round((440 + 240) * 150)
    h = c.get("/api/history?year=2026&q=teapot").json()
    assert h["count"] >= 1
    s = c.get("/api/history/summary?year=2026").json()
    assert set(s) >= {"period", "kpis", "by_month", "by_quarter", "by_importer", "by_chapter", "by_broker"}
    assert len(s["by_month"]) == 12 and len(s["by_quarter"]) == 4
    q4 = c.get("/api/history/summary?year=2026&quarter=4").json()
    assert q4["period"]["quarter"] == 4 and [m["month"] for m in q4["by_month"]] == ["2026-10", "2026-11", "2026-12"]
    csv_ = c.get("/api/history/export?format=csv&year=2026")
    assert csv_.status_code == 200 and csv_.content.startswith(b"\xef\xbb\xbf") and "attachment" in csv_.headers["content-disposition"]
    assert c.get("/api/history/export?format=lines&year=2026").status_code == 200
    assert c.get("/api/history/export?format=json&year=2026").status_code == 200
    assert c.get("/api/history/export?format=pdf").status_code == 400


def test_history_filters_ignore_bad_values(env):
    _, c = env
    assert c.get("/api/history?quarter=9&month=13&importer_id=nobody&status=weird").status_code == 200
    assert c.get("/api/history/summary?quarter=0").status_code == 200
