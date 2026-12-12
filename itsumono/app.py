"""FastAPI app factory. Task 11 adds the Deps type and the real wiring."""

from __future__ import annotations

from fastapi import FastAPI

from itsumono.config import load_settings


def create_app(deps=None) -> FastAPI:
    settings = load_settings()
    app = FastAPI(title="Itsumono")

    @app.get("/api/health")
    def health():
        return {"ok": True, "graph": settings.graph, "llm": settings.llm}

    return app
