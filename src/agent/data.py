"""Start-up-only catalogue loader for building vocabularies in Agent.__init__."""
# HARD RULE: Never perform catalogue lookups at run time except through tools.search.
import csv
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CATALOGUE_CSV = REPO_ROOT / "starter_kit" / "catalogue.csv"

_rows_cache: Optional[List[Dict[str, Any]]] = None


def load_rows() -> List[Dict[str, Any]]:
    """Return cached catalogue rows with integer prices, for start-up vocab building only."""
    global _rows_cache
    if _rows_cache is not None:
        return _rows_cache

    try:
        from search import load_catalogue
        rows = load_catalogue()
    except ImportError:
        with open(CATALOGUE_CSV, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        for row in rows:
            row["price"] = int(row["price"])

    _rows_cache = rows
    return _rows_cache
