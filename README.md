# UK Licensed Sponsor MCP Server & Explorer (SQLite + FastAPI + FastMCP)

<p align="center"><a href="https://sanchitkaushal.com/apps/uk-sponsor-explorer/"><img src="https://img.shields.io/badge/RUN_LIVE_DEMO-Interactive_Studio-10b981?style=for-the-badge" alt="Live Demo"/></a></p>

<p align="center"><img src="./assets/demo.gif" alt="uk-sponsor-mcp interactive walkthrough" width="100%"/></p>


Clean Python ETL pipeline, **SQLite** lookup store, **FastAPI** REST + Web Explorer, and **Model Context Protocol (`FastMCP`)** tool server enabling AI agents to verify official **GOV.UK Register of Licensed Sponsors** employers deterministically without hallucinating sponsorship status.

## System Architecture

```mermaid
flowchart LR
    GOV[GOV.UK Content API / Official CSV] --> ETL[Legal Suffix Normalization ETL]
    ETL --> DB[(Indexed SQLite DB)]
    Q[Agent / User Query: Monzo Bank Ltd] --> NORM[Strip Ltd / Limited / LLP / PLC]
    NORM --> DB
    DB --> MCP[FastMCP stdio @mcp.tool verify_uk_sponsor]
    DB --> API[FastAPI REST /sponsors/search + Web Explorer]
```

## How This System Handles Failures

| Failure Mode | Enforcement Mechanism | Observed Outcome |
| :--- | :--- | :--- |
| Company suffix mismatch (`Ltd` vs `Limited`) | `normalize_company_name()` indexes stripped suffix tokens | Resolves `"Monzo Bank Ltd"` cleanly to `"MONZO BANK LIMITED"` |
| Missing local SQLite DB in read-only cloud env | `resolve_default_db_path()` + bundled 1,000-row sample CSV | Seeds ephemeral `/tmp/uk_sponsors.db` and reports `GOVUK_SAMPLE_1000` honestly |
| Empty or unknown employer name | Explicit `NOT_FOUND` + `is_licensed: false` contract | Agents never hallucinate sponsorship eligibility |

## Quickstart & Interactive Explorer

```bash
pip install -e ".[dev]"
pytest -v
uvicorn uk_sponsor_mcp.api:app --host 127.0.0.1 --port 8085
# Open http://127.0.0.1:8085 for the live SQLite + FastMCP JSON Explorer
```

Run FastMCP stdio server for Claude Desktop / Cursor / Antigravity:

```bash
python -m uk_sponsor_mcp.mcp_server
```

### Sync Full Official GOV.UK Register (~126k+ rows)

```python
from uk_sponsor_mcp.etl import SponsorStore
store = SponsorStore("data/uk_sponsors.db")
count = store.sync_from_gov_uk()
print(f"Indexed {count:,} UK licensed sponsors")
```
