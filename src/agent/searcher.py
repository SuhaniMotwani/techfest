"""Counted search wrapper, final-answer resolver, and local narrowing helper."""
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from agent.config import Settings

FILTER_FIELDS: Tuple[str, ...] = ("category", "colour", "size", "brand")
VALID_FILTER_KEYS = frozenset(FILTER_FIELDS) | {"max_price", "min_price"}
RELAX_ORDER: Tuple[Optional[str], ...] = (
    None,
    "max_price",
    "size",
    "colour",
    "brand",
    "category",
)


def narrow(
    rows: Sequence[Mapping[str, Any]],
    filters: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Filter cached search result rows using search.py's exact filter semantics.

    Case-insensitive exact equality for category/colour/size/brand, numeric
    bounds for max_price/min_price, None values ignored, and ValueError on
    unknown filter keys.
    """
    clean = {k: v for k, v in (filters or {}).items() if v is not None}
    unknown = set(clean) - VALID_FILTER_KEYS
    if unknown:
        raise ValueError(f"unknown filters: {sorted(unknown)}")

    want_str = {k: str(clean[k]).lower() for k in FILTER_FIELDS if k in clean}
    max_price = clean.get("max_price")
    min_price = clean.get("min_price")

    out: List[Dict[str, Any]] = []
    for row in rows:
        if any(str(row[k]).lower() != v for k, v in want_str.items()):
            continue
        if max_price is not None and row["price"] > max_price:
            continue
        if min_price is not None and row["price"] < min_price:
            continue
        out.append(dict(row))
    return out


class Searcher:
    """Per-request counted wrapper over tools.search with caching and search-cap enforcement."""

    def __init__(self, tools: Any, settings: Settings) -> None:
        self._tools = tools
        self._settings = settings
        self.searches_made: int = 0
        self.last_filters: Optional[Dict[str, Any]] = None
        self.last_hits: List[Dict[str, Any]] = []
        self._cache: Dict[Tuple[Tuple[Tuple[str, Any], ...], int, str], List[Dict[str, Any]]] = {}
        self.last_finish_reused: bool = False
        self.last_finish_extra_search: bool = False
        self.last_finish_filters: Dict[str, Any] = {}
        self.last_finish_relaxed: Tuple[str, ...] = ()

    def reset(self) -> None:
        """Reset all per-request search counters and cached responses."""
        self.searches_made = 0
        self.last_filters = None
        self.last_hits = []
        self._cache.clear()
        self.last_finish_reused = False
        self.last_finish_extra_search = False
        self.last_finish_filters = {}
        self.last_finish_relaxed = ()

    def search(
        self,
        filters: Optional[Mapping[str, Any]] = None,
        k: int = 10,
        query: str = "",
        allow_over_budget: bool = False,
    ) -> List[Dict[str, Any]]:
        """Execute (or return cached) tools.search respecting max_searches_per_request unless allow_over_budget."""
        clean = {key: val for key, val in (filters or {}).items() if val is not None}
        cache_key = (tuple(sorted(clean.items())), k, query)
        cached = self._cache.get(cache_key)
        if cached is not None:
            self.last_filters = dict(clean)
            self.last_hits = list(cached)
            return list(cached)

        if not allow_over_budget and self.searches_made >= self._settings.max_searches_per_request:
            return []

        hits = list(self._tools.search(query=query, filters=clean, k=k))
        self.searches_made += 1
        self.last_filters = dict(clean)
        self.last_hits = list(hits)
        self._cache[cache_key] = list(hits)
        return list(hits)


def resolve_final_answer(
    searcher: Searcher,
    final_hf: Mapping[str, Any],
    query_text: str = "",
    fallback_pid: Optional[str] = None,
    k: int = 10,
) -> Optional[str]:
    """Resolve final product_id from final hard_filters, reusing cache or relaxing on miss."""
    clean = {key: val for key, val in final_hf.items() if val is not None}
    searcher.last_finish_filters = dict(clean)
    searcher.last_finish_relaxed = ()
    if (
        searcher.last_filters is not None
        and clean == searcher.last_filters
        and len(searcher.last_hits) == 1
    ):
        searcher.last_finish_reused = True
        searcher.last_finish_extra_search = False
        return searcher.last_hits[0]["product_id"]

    searcher.last_finish_reused = False
    before_searches = searcher.searches_made
    cand = dict(clean)
    relaxed: List[str] = []
    for drop in RELAX_ORDER:
        if drop is not None:
            if drop not in cand:
                continue
            cand.pop(drop, None)
            relaxed.append(drop)
        if not cand and drop is not None:
            continue
        hits = searcher.search(cand, k=k, query=query_text, allow_over_budget=True)
        if hits:
            searcher.last_finish_extra_search = searcher.searches_made > before_searches
            searcher.last_finish_relaxed = tuple(relaxed)
            return hits[0]["product_id"]

    searcher.last_finish_extra_search = searcher.searches_made > before_searches
    searcher.last_finish_relaxed = tuple(relaxed)
    return fallback_pid
