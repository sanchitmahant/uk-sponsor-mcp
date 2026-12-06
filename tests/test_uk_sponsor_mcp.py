"""Tests for GOV.UK CSV ETL, suffix normalization, FastAPI routes, and FastMCP tools."""
from __future__ import annotations

import json
from pathlib import Path
from fastapi.testclient import TestClient

from uk_sponsor_mcp import api as api_mod
from uk_sponsor_mcp import mcp_server as mcp_mod
from uk_sponsor_mcp.etl import SponsorStore, normalize_company_name

SAMPLE_CSV = """Organisation Name,Town/City,County,Type & Rating,Route
Monzo Bank Limited,London,,Worker (A rating),Skilled Worker
Arm Limited,Cambridge,Cambridgeshire,Worker (A rating),Skilled Worker
Sample Creative LLP,Manchester,,Worker (A rating),Global Business Mobility
"""


def test_normalize_company_name_handles_suffix_variants() -> None:
    assert normalize_company_name("Monzo Bank Ltd.") == "monzo bank"
    assert normalize_company_name("Monzo Bank Limited") == "monzo bank"
    assert normalize_company_name("Arm Holdings PLC") == "arm"


def test_csv_ingest_search_verify_and_api_mcp_roundtrip(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "sponsors_test.db"
    test_store = SponsorStore(db_file)
    inserted = test_store.ingest_csv_text(SAMPLE_CSV)
    assert inserted == 3
    assert test_store.count() == 3

    monkeypatch.setattr(api_mod, "store", test_store)
    monkeypatch.setattr(mcp_mod, "_STORE", test_store)
    client = TestClient(api_mod.app)

    # Search with "Ltd" matches "Limited" via normalized_name
    search_res = client.get("/sponsors/search", params={"q": "Monzo Bank Ltd", "city": "London"})
    assert search_res.status_code == 200
    assert search_res.json()["count"] == 1
    assert search_res.json()["results"][0]["organisation_name"] == "Monzo Bank Limited"

    # Skilled Worker filter excludes non-Skilled Worker routes by default
    gbm_res = client.get("/sponsors/search", params={"q": "Sample Creative", "skilled_only": True})
    assert gbm_res.json()["count"] == 0

    verify_res = client.get("/sponsors/verify", params={"company": "Arm Ltd"})
    assert verify_res.status_code == 200
    payload = verify_res.json()
    assert payload["is_licensed"] is True
    assert payload["is_skilled_worker_eligible"] is True
    assert payload["is_a_rating"] is True

    mcp_out = json.loads(mcp_mod.verify_uk_sponsor("Unknown Company XYZ"))
    assert mcp_out["status"] == "NOT_FOUND"
    assert mcp_out["is_licensed"] is False

    html = client.get("/")
    assert html.status_code == 200
    assert "UK Licensed Sponsor Explorer" in html.text
    assert client.get("/apps.css").status_code == 200
    assert client.get("/apps-common.js").status_code == 200


def test_bundled_sample_seeds_ephemeral_db_cleanly(tmp_path: Path) -> None:
    sample_db = tmp_path / "seeded.db"
    s = SponsorStore(sample_db)
    assert s.ensure_sample_loaded() is True
    assert s.count() == 1000
    hits = s.search("Monzo Bank Ltd")
    assert len(hits) >= 1
    assert "MONZO" in hits[0]["organisation_name"].upper()
