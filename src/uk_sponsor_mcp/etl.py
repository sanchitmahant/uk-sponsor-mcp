"""GOV.UK Licensed Sponsors CSV ETL, SQLite indexing, and legal-suffix normalization."""
from __future__ import annotations

import csv
import gzip
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

GOV_UK_API_URL = "https://www.gov.uk/api/content/government/publications/register-of-licensed-sponsors-workers"
PACKAGE_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_CSV_PATH = PACKAGE_ROOT / "data" / "govuk_sample_1000.csv"
FULL_GZ_DB_PATH = PACKAGE_ROOT / "data" / "uk_sponsors.db.gz"


def resolve_default_db_path() -> Path:
    env_path = os.getenv("UK_SPONSORS_DB_PATH", "").strip()
    if env_path:
        return Path(env_path)
    repo_db = PACKAGE_ROOT / "data" / "uk_sponsors.db"
    if repo_db.exists():
        return repo_db
    # Decompress bundled 126k GOV.UK SQLite index into writable /tmp (serverless-friendly)
    if FULL_GZ_DB_PATH.exists():
        data_dir = PACKAGE_ROOT / "data"
        target_db = repo_db if (data_dir.exists() and os.access(str(data_dir), os.W_OK)) else Path(tempfile.gettempdir()) / "uk_sponsors.db"
        if not target_db.exists() or target_db.stat().st_size < 1_000_000:
            tmp_part = target_db.with_suffix(".db.tmp")
            with gzip.open(FULL_GZ_DB_PATH, "rb") as src, open(tmp_part, "wb") as dst:
                shutil.copyfileobj(src, dst)
            tmp_part.replace(target_db)
        return target_db
    data_dir = PACKAGE_ROOT / "data"
    if data_dir.exists() and os.access(str(data_dir), os.W_OK):
        return repo_db
    return Path(tempfile.gettempdir()) / "uk_sponsors.db"


DEFAULT_DB_PATH = resolve_default_db_path()

_SUFFIX_RE = re.compile(r"\b(?:limited|ltd|llp|plc|inc|incorporated|uk|group|holdings)\b\.?", re.I)


def normalize_company_name(name: str) -> str:
    """Strip punctuation and common legal suffixes so 'Foo Ltd' matches 'Foo Limited'."""
    cleaned = _SUFFIX_RE.sub(" ", name.lower())
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return " ".join(cleaned.split())


class SponsorStore:
    """SQLite-backed UK Home Office Licensed Sponsor register query store."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.seeded_from_sample = False

    def ensure_sample_loaded(self, sample_csv: Path = SAMPLE_CSV_PATH) -> bool:
        """Populate ephemeral sample DB if no SQLite DB exists yet (never alters populated DBs)."""
        if self.count() > 0 or not sample_csv.exists():
            return False
        csv_text = sample_csv.read_text(encoding="utf-8", errors="replace")
        self.ingest_csv_text(csv_text)
        self.seeded_from_sample = True
        return True

    def dataset_scope(self) -> str:
        n = self.count()
        if n == 0:
            return "EMPTY"
        if self.seeded_from_sample or n <= 1000:
            return f"GOVUK_SAMPLE_{n}"
        return "FULL_GOVUK_REGISTER"

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS uk_sponsors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    organisation_name TEXT NOT NULL,
                    normalized_name TEXT NOT NULL,
                    town_city TEXT,
                    county TEXT,
                    type_rating TEXT,
                    route TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sponsor_org ON uk_sponsors(organisation_name);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sponsor_norm ON uk_sponsors(normalized_name);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sponsor_city ON uk_sponsors(town_city);")
            conn.commit()

    def ingest_csv_text(self, csv_text: str) -> int:
        """Parse GOV.UK register CSV text and replace the local SQLite table atomically."""
        self.init_schema()
        reader = csv.reader(io.StringIO(csv_text))
        next(reader, None)  # skip header row

        rows = []
        for row in reader:
            if len(row) >= 5 and row[0].strip():
                org = row[0].strip()
                rows.append(
                    (
                        org,
                        normalize_company_name(org),
                        row[1].strip(),
                        row[2].strip(),
                        row[3].strip(),
                        row[4].strip(),
                    )
                )

        with self._connect() as conn:
            conn.execute("DELETE FROM uk_sponsors;")
            conn.executemany(
                """
                INSERT INTO uk_sponsors (
                    organisation_name, normalized_name, town_city, county, type_rating, route
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()
        return len(rows)

    def sync_from_gov_uk(self) -> int:
        """Download the latest CSV from GOV.UK Content API and index into SQLite."""
        req = urllib.request.Request(GOV_UK_API_URL, headers={"User-Agent": "uk-sponsor-mcp/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        csv_url = next(
            (att.get("url", "") for att in meta.get("details", {}).get("attachments", []) if att.get("url", "").endswith(".csv")),
            "",
        )
        if not csv_url:
            raise RuntimeError("GOV.UK metadata did not include a CSV attachment URL")

        csv_req = urllib.request.Request(csv_url, headers={"User-Agent": "uk-sponsor-mcp/1.0"})
        with urllib.request.urlopen(csv_req, timeout=60) as resp:
            csv_text = resp.read().decode("utf-8", errors="replace")
        return self.ingest_csv_text(csv_text)

    def count(self) -> int:
        if not self.db_path.exists():
            return 0
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM uk_sponsors").fetchone()
            return int(row[0]) if row else 0

    def search(
        self,
        query: str = "",
        city: Optional[str] = None,
        skilled_only: bool = True,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        if not self.db_path.exists():
            return []
        norm_q = normalize_company_name(query) if query else ""
        sql = "SELECT organisation_name, town_city, county, type_rating, route FROM uk_sponsors WHERE 1=1"
        params: List[Any] = []

        if query:
            if norm_q:
                sql += " AND (organisation_name LIKE ? OR normalized_name LIKE ?)"
                params.extend([f"%{query.strip()}%", f"%{norm_q}%"])
            else:
                sql += " AND organisation_name LIKE ?"
                params.append(f"%{query.strip()}%")
        if city:
            sql += " AND town_city LIKE ?"
            params.append(f"%{city.strip()}%")
        if skilled_only:
            sql += " AND route LIKE '%Skilled Worker%'"

        sql += " ORDER BY organisation_name ASC LIMIT ?"
        params.append(max(1, min(limit, 100)))

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def verify_company(self, company_name: str) -> Dict[str, Any]:
        if not self.db_path.exists():
            return {
                "status": "DB_NOT_INITIALIZED",
                "query": company_name,
                "is_licensed": False,
                "is_skilled_worker_eligible": False,
                "is_a_rating": False,
                "matches": [],
            }
        matches = self.search(query=company_name, skilled_only=False, limit=5)
        is_licensed = len(matches) > 0
        is_skilled = any("Skilled Worker" in (m.get("route") or "") for m in matches)
        is_a = any("A rating" in (m.get("type_rating") or "") for m in matches)
        return {
            "status": "VERIFIED" if is_licensed else "NOT_FOUND",
            "query": company_name,
            "normalized_query": normalize_company_name(company_name),
            "is_licensed": is_licensed,
            "is_skilled_worker_eligible": is_skilled,
            "is_a_rating": is_a,
            "matches": matches,
        }
