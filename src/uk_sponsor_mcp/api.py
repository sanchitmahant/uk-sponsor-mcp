"""FastAPI REST API for searching and verifying UK Home Office Licensed Sponsors."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .etl import DEFAULT_DB_PATH, SponsorStore

app = FastAPI(title="UK Licensed Sponsor Registry API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

WEB_DIR = Path(__file__).resolve().parents[2] / "web"
store = SponsorStore(DEFAULT_DB_PATH)
_DEFAULT_STORE = store


def _ready_store() -> SponsorStore:
    if store is _DEFAULT_STORE:
        store.ensure_sample_loaded()
    return store


@app.get("/")
def web_index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/apps.css")
def web_css() -> FileResponse:
    return FileResponse(WEB_DIR / "apps.css", media_type="text/css")


@app.get("/apps-common.js")
def web_common_js() -> FileResponse:
    return FileResponse(WEB_DIR / "apps-common.js", media_type="application/javascript")


@app.get("/health")
def health() -> Dict[str, Any]:
    s = _ready_store()
    total = s.count()
    return {
        "status": "ok",
        "db_exists": s.db_path.exists(),
        "indexed_rows": total,
        "dataset_scope": s.dataset_scope(),
    }


@app.get("/sponsors/search")
def search_sponsors(
    q: str = Query(default="", max_length=120),
    city: Optional[str] = Query(default=None, max_length=80),
    skilled_only: bool = True,
    limit: int = Query(default=20, ge=1, le=100),
) -> Dict[str, Any]:
    s = _ready_store()
    hits = s.search(query=q, city=city, skilled_only=skilled_only, limit=limit)
    return {
        "query": q,
        "count": len(hits),
        "total_indexed": s.count(),
        "dataset_scope": s.dataset_scope(),
        "results": hits,
    }


@app.get("/sponsors/verify")
def verify_sponsor(company: str = Query(..., min_length=2, max_length=160)) -> Dict[str, Any]:
    return _ready_store().verify_company(company)
