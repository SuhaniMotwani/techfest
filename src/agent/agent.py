"""Anticipatory shopping agent integrating Extractor, Searcher, and Policy."""
from typing import Any, Dict, List, Optional, Union

from agent.config import Settings, load_settings
from agent.extractor import Extractor, extract, finish_filters, hard_filters, report_filters
from agent.policy import Decision, decide
from agent.searcher import Searcher, resolve_final_answer
from agent.state import FilterState
from agent.vocab import get_vocab, normalize_tokens

MAX_TOKEN_CHARS = 128
MAX_EARLY_WORDS = 200


def _sanitize_word(word: Any, max_len: int = MAX_TOKEN_CHARS) -> str:
    """Coerce arbitrary incoming token to a clean bounded str without control chars."""
    if word is None:
        return ""
    raw = word if isinstance(word, str) else str(word)
    cleaned = "".join(
        ch if (ord(ch) >= 32 and ord(ch) != 127) else " "
        for ch in raw
    ).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
    return cleaned


class Agent:
    """Word-by-word anticipatory shopping agent matching evaluate.py's interface."""

    def __init__(self, tools: Any, settings: Optional[Settings] = None) -> None:
        self.tools = tools
        self.settings = settings if settings is not None else load_settings()
        get_vocab()  # ensure shared catalogue vocabulary is cached across Agent instances
        self.extractor = Extractor()
        self.searcher = Searcher(tools, self.settings)
        self._request_id: str = ""
        self._t: int = 0
        self._words: List[str] = []
        self._committed_id: Optional[str] = None
        self._last_reported: Optional[Dict[str, Optional[Union[str, int]]]] = None
        self._last_confidence: Optional[float] = None
        self._last_decision: Optional[Decision] = None
        self._budget_exhausted_at_word: Optional[int] = None
        self._last_state: Optional[FilterState] = None
        self._degraded: bool = False
        self._request_degraded_events: int = 0
        self._total_degraded_events: int = 0
        self._total_degraded_requests: int = 0

    @property
    def stats(self) -> Dict[str, Any]:
        """In-memory degraded-event counters for diagnostics (no I/O)."""
        return {
            "degraded": self._degraded,
            "request_degraded_events": self._request_degraded_events,
            "degraded_events": self._total_degraded_events,
            "degraded_requests": self._total_degraded_requests,
        }

    def _mark_degraded(self) -> None:
        if not self._degraded:
            self._total_degraded_requests += 1
        self._degraded = True
        self._request_degraded_events += 1
        self._total_degraded_events += 1

    def start(self, request_id: str) -> None:
        """Reset all per-request state before a new request."""
        self._request_id = str(request_id)
        self._t = 0
        self._words.clear()
        self._committed_id = None
        self._last_reported = None
        self._last_confidence = None
        self._last_decision = None
        self._budget_exhausted_at_word = None
        self._last_state = None
        self._degraded = False
        self._request_degraded_events = 0
        self.extractor.reset()
        self.searcher.reset()

    def observe(self, word: Any) -> Optional[Union[str, Dict[str, Any]]]:
        """Consume one incoming word safely and optionally report filters and/or commit."""
        self._t += 1
        try:
            clean = _sanitize_word(word)
            self._words.append(clean)
            if self._degraded or self._t > MAX_EARLY_WORDS:
                return None

            state = self.extractor.push(clean)
            self._last_state = state

            hf = hard_filters(state)
            hits: List[Dict[str, Any]] = []
            budget_blocked = False
            if self._committed_id is None and len(hf) >= self.settings.min_fields:
                if hf != self.searcher.last_filters:
                    if self.searcher.searches_made >= self.settings.max_searches_per_request:
                        budget_blocked = True
                        if self._budget_exhausted_at_word is None:
                            self._budget_exhausted_at_word = self._t
                    hits = self.searcher.search(hf, k=self.settings.early_search_k)
                else:
                    hits = self.searcher.last_hits

            decision = decide(
                state,
                self._t,
                hits,
                self.settings,
                searches_made=self.searcher.searches_made,
                already_committed=(self._committed_id is not None),
                budget_blocked=budget_blocked,
            )
            self._last_decision = decision

            out: Dict[str, Any] = {}
            rep = report_filters(state)
            readiness = decision.readiness
            if rep != self._last_reported or readiness != self._last_confidence:
                self._last_reported = dict(rep)
                self._last_confidence = readiness
                out["filters"] = rep
                out["confidence"] = readiness

            if self._committed_id is None and decision.commit and decision.product_id is not None:
                self._committed_id = decision.product_id
                out["commit"] = decision.product_id
                if "filters" not in out:
                    out["filters"] = dict(rep)
                if "confidence" not in out:
                    out["confidence"] = readiness

            return out if out else None
        except Exception:
            self._mark_degraded()
            return None

    def _fallback_finish(self) -> Optional[str]:
        """Ordered safe fallback: last commit -> plain full-text search -> None."""
        if self._committed_id is not None:
            return self._committed_id
        try:
            query = " ".join(w for w in normalize_tokens(self._words) if w)
            hits = self.searcher.search({}, k=1, query=query)
            if hits:
                return hits[0]["product_id"]
        except Exception:
            pass
        return None

    def finish(self) -> Optional[str]:
        """Verify final full-request filters safely and return final product_id."""
        try:
            if self._degraded:
                return self._fallback_finish()
            if not self._words:
                return self._committed_id
            if self._t > MAX_EARLY_WORDS or self._last_state is None:
                tail = self._words[-MAX_EARLY_WORDS:] if len(self._words) > MAX_EARLY_WORDS else self._words
                state = extract(tail, final=True)
            else:
                state = extract(self._words, final=True) if self._last_state.category.pending else self._last_state
            final_hf = finish_filters(state)
            query_text = " ".join(normalize_tokens(self._words))
            return resolve_final_answer(
                self.searcher,
                final_hf,
                query_text=query_text,
                fallback_pid=self._committed_id,
                k=10,
            )
        except Exception:
            self._mark_degraded()
            return self._fallback_finish()
