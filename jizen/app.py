"""FastAPI app for Jizen. Run: ./run_jizen.sh"""
from __future__ import annotations

import io
import os
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from itsumono.config import load_settings
from itsumono.llm import make_llm
from jizen.data import load_importers, norm_desc
from jizen.embed import Embedder
from jizen.graph import make_graph
from jizen.models import Candidate, ConfirmRequest
from jizen.pipeline import DeclStore, Deps, ImporterNeeded, NotReady, confirm, process_image
from jizen.reader import ReaderError
from jizen.resolver import _cand
from jizen.trace import TraceStore
from jizen import export as jexport
from jizen.history import History, export as hist_export, summary as hist_summary

STATIC = Path(__file__).resolve().parent / "static"
MAX_UPLOAD = 25 * 1024 * 1024


def build_deps() -> Deps:
    s = load_settings()
    llm = make_llm(s)
    return Deps(settings=s, llm=llm, graph=make_graph(s), embedder=Embedder(s, llm), store=DeclStore())


def create_app(deps: Deps | None = None) -> FastAPI:
    deps = deps or build_deps()
    app = FastAPI(title="Jizen")
    sem = threading.Semaphore(int(os.getenv("JIZEN_MAX_PARALLEL", "6")))  # reading is I/O-bound (remote models)
    traces = TraceStore()
    confirms: dict[str, tuple[ConfirmRequest, str]] = {}  # decl_id -> (request, broker), for exports
    history = History(deps.graph)

    from concurrent.futures import ThreadPoolExecutor as _TPE
    _hist_pool = _TPE(1, thread_name_prefix="history")  # one writer: a draft save can never land after its confirm

    def _bg(fn):
        _hist_pool.submit(_safe, fn)

    def _safe(fn):
        try:
            fn()
        except Exception as e:  # history is a record; it must never break an upload or a confirm
            print(f"history write failed: {type(e).__name__}: {e}", flush=True)

    def _load(decl_id: str):
        """In-memory first, then persisted history. A persisted draft is put back in the inbox so it can be confirmed."""
        d = deps.store.get(decl_id)
        if d is not None:
            return d, ("confirmed" if deps.store.confirmed(decl_id) else "draft")
        h = history.get(decl_id)
        if h is None:
            return None, None
        d, img, req, status = h
        if status == "confirmed" and req is not None:
            confirms.setdefault(decl_id, (req, ""))
        if status == "draft":
            deps.store.put(d, img or b"")
        return d, status

    def models() -> dict:
        s = deps.settings
        return {"reader_a": s.reader_a, "reader_b": s.reader_b, "embed": s.embed_model,
                "pick": os.getenv("JIZEN_PICK_MODEL", "openai/gpt-oss-120b"),
                "graph": "Neo4j" if s.graph == "neo4j" else "in-memory graph", "llm": s.llm}

    @app.get("/api/countries")
    def countries():
        from jizen.countries import default_country, public_list
        return {"default": default_country(), "countries": public_list()}

    @app.get("/api/models")
    def get_models():
        return models()

    @app.get("/api/health")
    def health():
        return {"ok": True, "graph": deps.settings.graph, "llm": deps.settings.llm}

    @app.get("/api/importers")
    def importers():
        return [i.model_dump() for i in load_importers().values()]

    @app.post("/api/declarations/image", status_code=201)
    async def upload(file: UploadFile | None = File(None), importer_id: str | None = Form(None),
                     trace_id: str | None = Form(None), sample: str | None = Form(None), country: str | None = Form(None)):
        if sample:
            try:
                from jizen.samples import load_sample
                data, ctype = load_sample(sample), "image/png"
            except (ImportError, KeyError):
                raise HTTPException(404, {"code": "no_sample", "message_ja": "サンプルがありません", "message_en": f"no sample {sample!r}"})
        elif file is not None:
            data, ctype = await file.read(), file.content_type or ""
        else:
            raise HTTPException(422, {"code": "no_file", "message_ja": "画像がありません", "message_en": "no image"})
        trace = traces.new((trace_id or uuid.uuid4().hex)[:64], models())
        if not data or len(data) > MAX_UPLOAD:
            trace.finish(error="file empty or too large")
            raise HTTPException(413, {"code": "bad_file", "message_ja": "ファイルが空か大きすぎます", "message_en": "file empty or too large"})
        if importer_id and importer_id not in load_importers():
            importer_id = None
        import anyio
        # acquire in a worker thread: a blocking acquire on the event loop would freeze every request (load test)
        if not await anyio.to_thread.run_sync(lambda: sem.acquire(timeout=60)):
            raise HTTPException(503, {"code": "busy", "message_ja": "混雑中です。もう一度", "message_en": "busy, retry"})
        try:
            import anyio
            d = await anyio.to_thread.run_sync(lambda: process_image(data, ctype, deps, importer_id, trace, country))
        except ImporterNeeded:
            trace.finish(error="importer code unreadable: pick the importer")
            raise HTTPException(422, {"code": "importer_needed", "message_ja": "輸入者コードが読めません。輸入者を選んでください",
                                      "message_en": "Couldn't read the importer code. Pick the importer."})
        except ReaderError as e:
            trace.finish(error=f"both readers failed: {e}")
            raise HTTPException(503, {"code": "reader_failed", "message_ja": "読み取りに失敗しました。もう一度撮影してください",
                                      "message_en": f"Reading failed ({e}). Retake the photo."})
        except Exception as e:  # unreadable image etc.
            trace.finish(error=f"cannot process image ({type(e).__name__})")
            raise HTTPException(400, {"code": "bad_image", "message_ja": "画像を処理できません", "message_en": f"cannot process image ({type(e).__name__})"})
        finally:
            sem.release()
        traces.link(d.decl_id, trace.id)
        trace.finish(d.decl_id)
        _bg(lambda: history.save(d, deps.store.image(d.decl_id)))
        return JSONResponse({**d.model_dump(mode="json"), "trace_id": trace.id}, status_code=201)

    @app.get("/api/trace/{trace_id}")
    def get_trace(trace_id: str, since: int = 0):
        t = traces.get(trace_id)
        if t is None:  # the client starts polling before the upload has arrived
            return {"trace_id": trace_id, "done": False, "decl_id": None, "models": models(), "elapsed_ms": 0, "events": [], "next": since}
        return t.snapshot(since)

    @app.get("/api/declarations/{decl_id}/trace")
    def decl_trace(decl_id: str):
        t = traces.for_decl(decl_id)
        if t is None:
            raise HTTPException(404, {"code": "no_trace", "message_ja": "この申告の記録はありません", "message_en": "no trace for this declaration"})
        return t.snapshot(0)

    @app.get("/api/declarations/{decl_id}/export")
    def do_export(decl_id: str, format: str = "csv", lang: str = "ja"):
        d, _ = _load(decl_id)
        if d is None:
            raise HTTPException(404, {"code": "not_found"})
        req, broker = confirms.get(decl_id, (None, None))
        base = f"jizen_{d.invoice_no or decl_id}".replace("/", "_")
        if format == "json":
            t = traces.for_decl(decl_id)
            return JSONResponse(jexport.to_json(d, req, broker, t.snapshot(0) if t else None),
                                headers={"Content-Disposition": f'attachment; filename="{base}.json"'})
        if format == "entry":
            body, name = jexport.to_entry_csv(d, req, broker, "en" if lang == "en" else "ja"), f"{base}_entry.csv"
        elif format == "csv":
            body, name = jexport.to_csv(d, req, broker), f"{base}_lines.csv"
        else:
            raise HTTPException(400, {"code": "bad_format", "message_en": "format must be csv, entry or json"})
        return Response(body, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/selftest")
    async def selftest():
        try:
            from jizen.selftest import run as selftest_run
        except ImportError:
            raise HTTPException(404, {"code": "no_selftest"})
        import anyio
        return await anyio.to_thread.run_sync(lambda: selftest_run(deps))

    @app.get("/api/audit")
    def audit(importer_id: str | None = None, limit: int = 50):
        try:
            from jizen.team import audit_log
        except ImportError:
            raise HTTPException(404, {"code": "no_team"})
        if importer_id and importer_id not in load_importers():
            raise HTTPException(404, {"code": "not_found"})
        return audit_log(deps.graph, importer_id, max(1, min(limit, 500)))

    @app.get("/api/team")
    def team():
        try:
            from jizen.team import team_stats
        except ImportError:
            raise HTTPException(404, {"code": "no_team"})
        return team_stats(deps.graph)

    @app.get("/api/samples")
    def samples():
        try:
            from jizen.samples import list_samples
        except ImportError:
            return []
        return list_samples()

    @app.get("/api/declarations")
    def listing():
        out = []
        for d in deps.store.all():
            counts = {"green": 0, "amber": 0, "red": 0}
            for l in d.lines:
                counts[l.status] += 1
            out.append({"decl_id": d.decl_id, "importer": d.importer.model_dump(), "supplier_name": d.supplier.name if d.supplier else None,
                        "invoice_no": d.invoice_no, "received_at": d.received_at.isoformat(), "counts": counts,
                        "flags": len(d.flags), "confirmed": deps.store.confirmed(d.decl_id) is not None, "duplicate": d.duplicate})
        return out

    @app.get("/api/declarations/{decl_id}")
    def get_decl(decl_id: str):
        d, status = _load(decl_id)
        if d is None:
            raise HTTPException(404, {"code": "not_found"})
        return {**d.model_dump(mode="json"), "history_status": status}

    @app.get("/api/declarations/{decl_id}/image")
    def get_image(decl_id: str):
        img = deps.store.image(decl_id)
        if not img:
            h = history.get(decl_id)
            img = h[1] if h else None
        if not img:
            raise HTTPException(404, {"code": "not_found"})
        return Response(img, media_type="image/jpeg")

    @app.post("/api/declarations/{decl_id}/confirm")
    def do_confirm(decl_id: str, req: ConfirmRequest):
        try:
            if deps.store.get(decl_id) is None:
                d0, status = _load(decl_id)
                if d0 is None:
                    raise KeyError(decl_id)
                if status == "confirmed":
                    r0, b0 = confirms.get(decl_id, (None, ""))
                    return {"decl_id": decl_id, "learned": [], "csv": jexport.to_csv(d0, r0, b0), "report_ja": "確定済みの申告です",
                            "report_en": "This declaration was already confirmed", "already_confirmed": True}
            res = confirm(decl_id, req, deps)
            if not res.already_confirmed:
                broker = (req.broker or "田中").strip()[:20] or "田中"
                confirms[decl_id] = (req, broker)
                d = deps.store.get(decl_id)
                _bg(lambda: history.save(d, deps.store.image(decl_id), req, broker, res))
            return res.model_dump(mode="json")
        except KeyError:
            raise HTTPException(404, {"code": "not_found"})
        except NotReady as e:
            raise HTTPException(400, {"code": "not_ready", "missing": e.missing,
                                      "message_ja": "未回答の項目があります", "message_en": "Some items still need an answer"})

    @app.get("/api/hs/search")
    def hs_search(q: str = "", importer_id: str | None = None):
        q = q.strip()
        if not q:
            return []
        from jizen.data import hs_tree
        digits = "".join(ch for ch in q if ch.isdigit())
        out: list[Candidate] = []
        if len(digits) >= 4:
            for code, n in hs_tree().items():
                if n.level == 6 and code.startswith(digits[:6]):
                    c = _cand(code, "manual", reason="code search")
                    if c:
                        out.append(c)
                if len(out) >= 10:
                    break
            return [c.model_dump() for c in out]
        try:
            from jizen.resolver import search_hs
            hits = search_hs(q, deps.graph, deps.embedder, deps.llm, 10, headings_first=True)[:12]
        except Exception:
            hits = []
        words = [w for w in q.lower().split() if len(w) > 2]
        if not hits:
            hits = [(code, 0.0) for code, n in hs_tree().items() if n.level == 6 and all(w in n.desc.lower() for w in words)][:10]
        for code, sc in hits:
            c = _cand(code, "manual", score=round(sc, 3), reason="search")
            if c:
                out.append(c)
        return [c.model_dump() for c in out]

    @app.get("/api/graph/{importer_id}")
    def graph(importer_id: str):
        if importer_id not in load_importers():
            raise HTTPException(404, {"code": "not_found"})
        return deps.graph.subgraph(importer_id)

    @app.get("/api/qr")
    def qr():
        import qrcode
        url = deps.settings.public_base_url.rstrip("/") + "/upload"
        buf = io.BytesIO()
        qrcode.make(url, box_size=8, border=2).save(buf, format="PNG")
        return Response(buf.getvalue(), media_type="image/png", headers={"X-Upload-URL": url})

    def _filters(year, quarter, month, importer_id, status, country=None):
        from jizen.countries import COUNTRIES
        if importer_id and importer_id not in load_importers():
            importer_id = None
        return dict(year=year, quarter=quarter if quarter in (1, 2, 3, 4) else None,
                    month=month if month and 1 <= month <= 12 else None, importer_id=importer_id,
                    status=status if status in ("confirmed", "draft") else "all",
                    country=(country or "").upper() if (country or "").upper() in COUNTRIES else None)

    @app.get("/api/history")
    def hist_list(year: int | None = None, quarter: int | None = None, month: int | None = None, importer_id: str | None = None,
                  status: str = "all", q: str | None = None, limit: int = 500, country: str | None = None):
        from jizen.history import period
        f = _filters(year, quarter, month, importer_id, status, country)
        f["year"] = period(f["year"], f["quarter"], f["month"])["year"]
        if f["year"] is None:
            f["quarter"] = f["month"] = None
        items = [{k: v for k, v in i.items() if k != "_rows"} for i in history.items(**f, q=(q or "").strip() or None,
                                                                                         limit=max(1, min(limit, 2000)))]
        return {"count": len(items), "items": items}

    @app.get("/api/history/summary")
    def hist_sum(year: int | None = None, quarter: int | None = None, month: int | None = None, importer_id: str | None = None,
                 status: str = "all", country: str | None = None):
        return hist_summary(history, **_filters(year, quarter, month, importer_id, status, country))

    @app.get("/api/history/export")
    def hist_exp(format: str = "csv", year: int | None = None, quarter: int | None = None, month: int | None = None,
                 importer_id: str | None = None, status: str = "all", q: str | None = None, country: str | None = None,
                 lang: str = "ja"):
        if format not in ("csv", "lines", "json"):
            raise HTTPException(400, {"code": "bad_format", "message_en": "format must be csv, lines or json"})
        body, media, name = hist_export(history, format, **_filters(year, quarter, month, importer_id, status, country), q=(q or None),
                                        lang="en" if lang == "en" else "ja")
        return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/dashboard")
    def dashboard_page():
        return FileResponse(STATIC / "dashboard.html")

    @app.get("/market")
    def market_page():
        return FileResponse(STATIC / "market.html")

    @app.get("/architecture")
    def architecture_page():
        return FileResponse(STATIC / "architecture.html")

    @app.get("/")
    def home():
        return FileResponse(STATIC / "home.html")

    @app.get("/app")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/upload")
    def upload_page():
        return FileResponse(STATIC / "upload.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
