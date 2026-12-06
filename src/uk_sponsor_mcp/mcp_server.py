"""FastMCP server exposing GOV.UK Licensed Sponsor verification tools."""
from __future__ import annotations

import json
import sys
from typing import Optional

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:
    from mcp.server.fastmcp import FastMCP

from .etl import DEFAULT_DB_PATH, SponsorStore

mcp = FastMCP("UKSponsorRegistryMCP")
_STORE = SponsorStore(DEFAULT_DB_PATH)


@mcp.tool()
def search_uk_sponsors(query: str, city: Optional[str] = None, limit: int = 15) -> str:
    """Search the SQLite UK Home Office sponsor register with legal-suffix normalization."""
    results = _STORE.search(query=query, city=city, skilled_only=True, limit=limit)
    return json.dumps({"query": query, "count": len(results), "results": results}, indent=2)


@mcp.tool()
def verify_uk_sponsor(company_name: str) -> str:
    """Check whether a UK employer holds an A-rated Skilled Worker sponsor license."""
    return json.dumps(_STORE.verify_company(company_name), indent=2)


if __name__ == "__main__":
    if "--demo" in sys.argv:
        print(json.dumps({"db_path": str(_STORE.db_path), "indexed_rows": _STORE.count()}, indent=2))
    else:
        mcp.run()
