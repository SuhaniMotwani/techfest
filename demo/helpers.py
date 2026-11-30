"""Non-UI streaming simulation, session management, and baseline comparison helpers."""
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
STARTER_KIT_DIR = ROOT / "starter_kit"
for _p in (str(SRC_DIR), str(STARTER_KIT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import evaluate as sk_eval  # noqa: E402
from agent.agent import Agent  # noqa: E402
from agent.config import Settings, load_settings  # noqa: E402
from agent.extractor import report_filters  # noqa: E402
from agent.policy import Decision  # noqa: E402
from agent.state import FILTER_FIELDS, FilterState  # noqa: E402

SUMMARY_JSON_PATH = ROOT / "outputs" / "summary_numbers.json"
SEARCH_BUDGET_JSON_PATH = ROOT / "outputs" / "search_budget.json"

EXAMPLE_REQUESTS: List[Dict[str, str]] = [
    {
        "label": "1. Plain",
        "text": "looking for green Strydo running shoes size 9 for morning jogging please",
    },
    {
        "label": "2. Number words ('forty five hundred')",
        "text": "could you show me brown Northweft windcheater jacket size M under forty five hundred for travel please",
    },
    {
        "label": "3. Correction (mid-request)",
        "text": "need beige, oops, white Loomsy sneakers size 9 under three thousand for college please",
    },
    {
        "label": "4. Trailing correction",
        "text": "want maroon Tanaro kurta under fifteen hundred size XL, oops, size L",
    },
    {
        "label": "5. Late constraint",
        "text": "show me navy hoodie size M under fifteen hundred for daily wear by Urbanyx",
    },
    {
        "label": "6. Hinglish (code-mixed #1)",
        "text": "mujhe hara Strydo running shoes 8 number chhe hazaar ke andar daily wear ke liye chahiye",
    },
    {
        "label": "7. Hinglish (code-mixed #2)",
        "text": "mere liye bhoora Northweft jacket L size chaar hazaar tak dikhao please",
    },
    {
        "label": "8. Unknown word ('loafers')",
        "text": "instead of loafers show olive Urbanyx sandals size 10 under 1000 for weekend travel please",
    },
]

SEARCH_BUDGET_EXAMPLE: Dict[str, str] = {
    "label": "9. Search budget demo (W=0 vs W=3)",
    "text": "Urbanyx black sandals size 10 under 850 for daily wear please",
}

WEB_EXAMPLE_REQUESTS: List[Dict[str, str]] = EXAMPLE_REQUESTS + [SEARCH_BUDGET_EXAMPLE]


class DemoTools(sk_eval.Tools):
    """Counting Tools wrapper capturing only results returned by agent's real searches."""

    def __init__(self) -> None:
        super().__init__()
        self.last_hits: List[Dict[str, Any]] = []
        self.last_k: int = 0
        self.last_filters: Optional[Dict[str, Any]] = None
        self.hits_by_id: Dict[str, Dict[str, Any]] = {}

    def reset_for_request(self) -> None:
        """Reset counted search statistics and cached hits before a new request."""
        self.searches = 0
        self.last_hits = []
        self.last_k = 0
        self.last_filters = None
        self.hits_by_id = {}

    def search(self, query: str = "", filters: Optional[Dict[str, Any]] = None, k: int = 10) -> List[Dict[str, Any]]:
        hits = super().search(query, filters, k)
        self.last_hits = list(hits)
        self.last_k = k
        self.last_filters = dict(filters) if filters is not None else {}
        for row in hits:
            pid = row.get("product_id")
            if pid:
                self.hits_by_id[str(pid)] = dict(row)
        return hits


@dataclass(frozen=True)
class FieldView:
    """Display state for a single filter field after one incoming token."""

    name: str
    value: Optional[Any]
    confidence: str
    candidates: Optional[Tuple[str, ...]]
    corrected: bool
    value_changed: bool
    pending: bool
    conflict: bool


@dataclass(frozen=True)
class StepSnapshot:
    """Complete UI snapshot after observing token `t`."""

    t: int
    total_words: int
    word: str
    words_so_far: Tuple[str, ...]
    fields: Dict[str, FieldView]
    notices: Tuple[str, ...]
    searches_so_far: int
    matching_rows_label: str
    committed_now: bool
    commit_pid: Optional[str]
    commit_row: Optional[Dict[str, Any]]
    words_remaining: int


@dataclass(frozen=True)
class RunTrace:
    """Full streaming trace for both our Agent and the starter BaselineAgent."""

    text: str
    words: Tuple[str, ...]
    steps: Tuple[StepSnapshot, ...]
    committed_at_word: Optional[int]
    committed_pid: Optional[str]
    committed_row: Optional[Dict[str, Any]]
    final_pid: Optional[str]
    final_row: Optional[Dict[str, Any]]
    total_searches: int
    matches_committed: Optional[bool]
    baseline_pid: Optional[str]
    baseline_row: Optional[Dict[str, Any]]
    baseline_searches: int
    baseline_filters_preview: Optional[Dict[str, Any]] = None


def _build_notices(state: Optional[FilterState]) -> Tuple[str, ...]:
    if state is None:
        return ()
    notes: List[str] = []
    if state.marker_open:
        notes.append("Waiting for a correction replacement (correction marker open)")
    if state.max_price.pending:
        notes.append("Unfinished number / budget phrase")
    unfinished_other = [
        name
        for name in ("category", "colour", "size", "brand")
        if state.field(name).pending
    ]
    if unfinished_other:
        notes.append("Unfinished phrase (" + ", ".join(unfinished_other) + ")")
    if state.negation:
        notes.append("Negation active (excluded value ignored)")
    if state.any_conflict:
        notes.append("Conflicting filter values detected (waiting)")
    return tuple(notes)


def _matching_label(tools: DemoTools) -> str:
    if tools.searches == 0:
        return "Not searched yet (< 4 hard fields)"
    n = len(tools.last_hits)
    if tools.last_k > 0 and n >= tools.last_k:
        return f"{n}+ matches (search cap k={tools.last_k})"
    if n == 1:
        return "1 matching row"
    return f"{n} matching rows"


def _extract_field_views(
    state: Optional[FilterState],
    prev_values: Dict[str, Optional[Any]],
) -> Tuple[Dict[str, FieldView], Dict[str, Optional[Any]]]:
    views: Dict[str, FieldView] = {}
    new_values: Dict[str, Optional[Any]] = {}
    for name in FILTER_FIELDS:
        if state is None:
            views[name] = FieldView(name, None, "low", None, False, False, False, False)
            new_values[name] = None
            continue
        fs = state.field(name)
        cands = tuple(sorted(fs.candidates)) if fs.candidates else None
        changed = fs.value != prev_values.get(name) and prev_values.get(name) is not None and fs.value is not None
        views[name] = FieldView(
            name=name,
            value=fs.value,
            confidence=fs.confidence,
            candidates=cands,
            corrected=bool(fs.corrected),
            value_changed=bool(changed or fs.corrected),
            pending=bool(fs.pending),
            conflict=bool(fs.conflict),
        )
        new_values[name] = fs.value
    return views, new_values


def run_trace(text: str, request_id: str = "demo-req") -> RunTrace:
    """Run one request word-by-word through both our Agent and starter BaselineAgent."""
    words = tuple(w for w in text.strip().split() if w)
    tools = DemoTools()
    agent = Agent(tools)
    agent.start(request_id)

    base_tools = DemoTools()
    baseline = sk_eval.BaselineAgent(base_tools)
    baseline.start(request_id)

    steps: List[StepSnapshot] = []
    committed_pid: Optional[str] = None
    committed_at_word: Optional[int] = None
    committed_row: Optional[Dict[str, Any]] = None
    prev_values: Dict[str, Optional[Any]] = {k: None for k in FILTER_FIELDS}

    total = len(words)
    for idx, word in enumerate(words, 1):
        out = agent.observe(word)
        baseline.observe(word)

        commit_now_pid: Optional[str] = None
        if isinstance(out, str):
            commit_now_pid = out
        elif isinstance(out, dict) and out.get("commit"):
            commit_now_pid = str(out["commit"])

        committed_now = False
        if commit_now_pid and commit_now_pid != committed_pid:
            committed_pid = commit_now_pid
            committed_at_word = idx
            committed_row = tools.hits_by_id.get(committed_pid)
            committed_now = True

        state: Optional[FilterState] = getattr(agent, "_last_state", None)
        fields, prev_values = _extract_field_views(state, prev_values)
        notices = _build_notices(state)
        steps.append(
            StepSnapshot(
                t=idx,
                total_words=total,
                word=word,
                words_so_far=words[:idx],
                fields=fields,
                notices=notices,
                searches_so_far=tools.searches,
                matching_rows_label=_matching_label(tools),
                committed_now=committed_now,
                commit_pid=committed_pid if committed_now else None,
                commit_row=committed_row if committed_now else None,
                words_remaining=total - idx,
            )
        )

    final_pid = agent.finish() or committed_pid
    final_row = tools.hits_by_id.get(str(final_pid)) if final_pid else None
    matches_committed: Optional[bool] = None
    if committed_pid is not None and final_pid is not None:
        matches_committed = final_pid == committed_pid

    baseline_pid = baseline.finish()
    baseline_row = base_tools.hits_by_id.get(str(baseline_pid)) if baseline_pid else None

    return RunTrace(
        text=text.strip(),
        words=words,
        steps=tuple(steps),
        committed_at_word=committed_at_word,
        committed_pid=committed_pid,
        committed_row=committed_row,
        final_pid=final_pid,
        final_row=final_row,
        total_searches=tools.searches,
        matches_committed=matches_committed,
        baseline_pid=baseline_pid,
        baseline_row=baseline_row,
        baseline_searches=base_tools.searches,
        baseline_filters_preview=base_tools.last_filters,
    )


def _load_json_if_exists(path: Path) -> Optional[Dict[str, Any]]:
    if not path.is_file():
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_summary_numbers(path: Path = SUMMARY_JSON_PATH) -> Optional[Dict[str, Any]]:
    """Load precomputed aggregate metrics JSON produced by scripts/summarize_run.py."""
    return _load_json_if_exists(path)


def load_search_budget_numbers(path: Path = SEARCH_BUDGET_JSON_PATH) -> Optional[Dict[str, Any]]:
    """Load search budget sweep JSON produced by scripts/search_budget.py."""
    return _load_json_if_exists(path)


MAX_BODY_BYTES = 4096
MAX_TEXT_CHARS = 600
MAX_REQUEST_WORDS = 100
MAX_CONCURRENT_SESSIONS = 4
SESSION_IDLE_TIMEOUT_SEC = 120.0


def _serialize_product(row: Optional[Dict[str, Any]], pid: Optional[str]) -> Optional[Dict[str, Any]]:
    if not pid:
        return None
    if not row:
        return {
            "id": str(pid),
            "title": str(pid),
            "brand": "",
            "colour": "",
            "size": "",
            "price": None,
        }
    return {
        "id": str(row.get("product_id", pid)),
        "title": str(row.get("title", pid)),
        "brand": str(row.get("brand", "")),
        "colour": str(row.get("colour", "")),
        "size": str(row.get("size", "")),
        "price": row.get("price"),
    }


def _match_status(tools: DemoTools) -> str:
    if tools.searches == 0:
        return "not_searched"
    n = len(tools.last_hits)
    if n == 0:
        return "none"
    if n == 1:
        return "one"
    return "more_than_one"


def validate_request_text(text: Any) -> Tuple[Optional[str], Optional[str], int]:
    """Validate incoming request text and return (clean_text, error_msg, http_status)."""
    if not isinstance(text, str):
        return None, "Request field 'text' must be a string.", 400
    cleaned = text.strip()
    if not cleaned:
        return None, "Type a request or pick an example.", 400
    if len(cleaned) > MAX_TEXT_CHARS:
        return None, f"Request is too long (maximum {MAX_TEXT_CHARS} characters).", 400
    words = cleaned.split()
    if len(words) > MAX_REQUEST_WORDS:
        return None, f"Request has too many words (maximum {MAX_REQUEST_WORDS} words).", 400
    return cleaned, None, 200


def validate_max_wasted(raw: Any) -> Tuple[Optional[int], Optional[str]]:
    """Validate optional max_wasted (0..10 int, never bool)."""
    if raw is None:
        return None, None
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None, "Allowed wasted searches must be an integer between 0 and 10."
    if raw < 0 or raw > 10:
        return None, "Allowed wasted searches must be between 0 and 10."
    return raw, None


def _build_settings(base: Settings, max_wasted: Optional[int]) -> Settings:
    if max_wasted is None:
        return base
    return replace(base, max_searches_per_request=max(0, max_wasted) + 1)


class _StreamExecutor:
    """Shared word-by-word and finish executor backing both /api/run and /api/session."""

    def __init__(self, settings: Settings) -> None:
        self.base_settings = settings
        self.tools = DemoTools()
        self.agent = Agent(self.tools, settings=settings)
        self.base_tools = DemoTools()
        self.baseline = sk_eval.BaselineAgent(self.base_tools)
        self.reset("web-demo", settings.max_wasted_searches)

    def reset(self, request_id: str, max_wasted: Optional[int]) -> None:
        eff = _build_settings(self.base_settings, max_wasted)
        self.agent.settings = eff
        self.agent.searcher._settings = eff
        self.tools.reset_for_request()
        self.agent.start(request_id)
        self.base_tools.reset_for_request()
        self.baseline.start(request_id)
        self.prev_filters: Dict[str, Optional[Any]] = {k: None for k in FILTER_FIELDS}
        self.prior_distinct: Dict[str, Optional[Any]] = {k: None for k in FILTER_FIELDS}
        self.committed_pid: Optional[str] = None
        self.committed_at: Optional[int] = None
        self.words: List[str] = []
        self.steps_out: List[Dict[str, Any]] = []

    def step(self, word: str) -> Dict[str, Any]:
        idx = len(self.words) + 1
        self.words.append(word)
        searches_before = self.tools.searches
        out = self.agent.observe(word)
        self.baseline.observe(word)

        state: Optional[FilterState] = getattr(self.agent, "_last_state", None)
        rep = report_filters(state) if state is not None else {k: None for k in FILTER_FIELDS}

        corrected_fields: List[str] = []
        field_meta: Dict[str, Dict[str, Any]] = {}
        for field in FILTER_FIELDS:
            cur_val = rep.get(field)
            old_val = self.prev_filters.get(field)
            if cur_val != old_val and old_val is not None and cur_val is not None:
                self.prior_distinct[field] = old_val
            fs = state.field(field) if state is not None else None
            is_corrected = bool(fs and fs.corrected)
            if is_corrected or (cur_val != old_val and old_val is not None and cur_val is not None):
                corrected_fields.append(field)
            field_meta[field] = {
                "value": cur_val,
                "previous_value": self.prior_distinct[field] if is_corrected else None,
                "confidence": fs.confidence if fs is not None else "low",
                "candidates": sorted(fs.candidates) if (fs is not None and fs.candidates) else None,
                "corrected": is_corrected,
                "pending": bool(fs and fs.pending),
                "conflict": bool(fs and fs.conflict),
            }
            self.prev_filters[field] = cur_val

        commit_now_pid: Optional[str] = None
        if isinstance(out, str):
            commit_now_pid = out
        elif isinstance(out, dict) and out.get("commit"):
            commit_now_pid = str(out["commit"])

        commit_payload: Optional[Dict[str, Any]] = None
        if commit_now_pid and commit_now_pid != self.committed_pid:
            self.committed_pid = commit_now_pid
            self.committed_at = idx
            commit_payload = _serialize_product(
                self.tools.hits_by_id.get(self.committed_pid),
                self.committed_pid,
            )

        decision: Optional[Decision] = getattr(self.agent, "_last_decision", None)
        gates_list = (
            [{"name": g.name, "passed": g.passed, "detail": g.detail} for g in decision.gates]
            if decision is not None
            else []
        )
        readiness = float(decision.readiness) if decision is not None else 0.0
        exhausted_at = getattr(self.agent, "_budget_exhausted_at_word", None)

        flags = {
            "marker_open": bool(state and state.marker_open),
            "pending_number": bool(state and state.max_price.pending),
            "pending_phrase": bool(
                state and any(state.field(f).pending for f in ("category", "colour", "size", "brand"))
            ),
            "conflict": bool(state and state.any_conflict),
            "negation": bool(state and state.negation),
            "searched_this_word": bool(self.tools.searches > searches_before),
            "budget_exhausted": bool(exhausted_at is not None),
        }

        step_obj: Dict[str, Any] = {
            "index": idx,
            "word": word,
            "filters": rep,
            "field_meta": field_meta,
            "corrected_fields": corrected_fields,
            "flags": flags,
            "gates": gates_list,
            "confidence": readiness,
            "searches_so_far": self.tools.searches,
            "wasted_so_far": max(0, self.tools.searches - 1),
            "max_wasted": self.agent.settings.max_wasted_searches,
            "matches": _match_status(self.tools),
            "commit": commit_payload,
        }
        self.steps_out.append(step_obj)
        return step_obj

    def finish(self) -> Dict[str, Any]:
        final_pid = self.agent.finish() or self.committed_pid
        final_payload = _serialize_product(
            self.tools.hits_by_id.get(str(final_pid)) if final_pid else None,
            final_pid,
        )
        words_early: Optional[int] = (
            len(self.words) - self.committed_at if self.committed_at is not None else None
        )
        committed_equals_final = bool(
            self.committed_pid is not None and final_pid is not None and self.committed_pid == final_pid
        )
        exhausted_at = getattr(self.agent, "_budget_exhausted_at_word", None)
        searcher = self.agent.searcher

        base_pid = self.baseline.finish()
        base_payload = _serialize_product(
            self.base_tools.hits_by_id.get(str(base_pid)) if base_pid else None,
            base_pid,
        )

        return {
            "text": " ".join(self.words),
            "words": list(self.words),
            "steps": list(self.steps_out),
            "final": final_payload,
            "final_check": {
                "reused_last_search": bool(searcher.last_finish_reused),
                "extra_search_made": bool(searcher.last_finish_extra_search),
                "filters_used": dict(searcher.last_finish_filters),
                "relaxed_filters": list(searcher.last_finish_relaxed),
            },
            "searches_total": self.tools.searches,
            "wasted_searches": max(0, self.tools.searches - 1),
            "max_wasted": self.agent.settings.max_wasted_searches,
            "default_max_wasted": self.base_settings.max_wasted_searches,
            "budget_exhausted_at_word": exhausted_at,
            "committed_at": self.committed_at,
            "committed_equals_final": committed_equals_final,
            "words_early": words_early,
            "baseline": {
                "final": base_payload,
                "searches_total": self.base_tools.searches,
                "filters": self._safe_base_filters(),
            },
        }

    def _safe_base_filters(self) -> Optional[Dict[str, Any]]:
        return dict(self.base_tools.last_filters) if self.base_tools.last_filters is not None else None


class WebDemoRunner:
    """Thread-safe runner holding one persistent Agent and BaselineAgent instance."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._base_settings = load_settings()
        self._executor = _StreamExecutor(self._base_settings)

    @property
    def default_max_wasted(self) -> int:
        return self._base_settings.max_wasted_searches

    def run_request(
        self,
        text: str,
        request_id: str = "web-demo",
        max_wasted: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run validated text word-by-word through Agent and BaselineAgent safely."""
        with self._lock:
            self._executor.reset(request_id, max_wasted)
            for word in text.split():
                self._executor.step(word)
            return self._executor.finish()


class _LiveSession:
    """One concurrent live session owning its own Agent, Tools, BaselineAgent, and lock."""

    def __init__(self, session_id: str, settings: Settings, max_wasted: Optional[int]) -> None:
        self.session_id = session_id
        self.lock = threading.Lock()
        self.executor = _StreamExecutor(settings)
        self.executor.reset(session_id, max_wasted)
        self.last_active = time.monotonic()


class SessionManager:
    """Bounded in-memory manager for live microphone word-by-word sessions."""

    def __init__(
        self,
        max_sessions: int = MAX_CONCURRENT_SESSIONS,
        idle_timeout_sec: float = SESSION_IDLE_TIMEOUT_SEC,
        max_words: int = MAX_REQUEST_WORDS,
    ) -> None:
        self._guard = threading.Lock()
        self._base_settings = load_settings()
        self._max_sessions = max_sessions
        self._idle_timeout_sec = idle_timeout_sec
        self._max_words = max_words
        self._sessions: Dict[str, _LiveSession] = {}

    def _purge_expired_locked(self, now: float) -> None:
        expired = [
            sid
            for sid, sess in self._sessions.items()
            if (now - sess.last_active) > self._idle_timeout_sec
        ]
        for sid in expired:
            del self._sessions[sid]

    def create_session(self, max_wasted: Optional[int] = None) -> Tuple[Optional[Dict[str, Any]], Optional[str], int]:
        now = time.monotonic()
        with self._guard:
            self._purge_expired_locked(now)
            if len(self._sessions) >= self._max_sessions:
                return None, f"Too many concurrent sessions (maximum {self._max_sessions}).", 429
            sid = uuid.uuid4().hex[:16]
            sess = _LiveSession(sid, self._base_settings, max_wasted)
            self._sessions[sid] = sess
            return {
                "session_id": sid,
                "max_wasted": sess.executor.agent.settings.max_wasted_searches,
                "default_max_wasted": self._base_settings.max_wasted_searches,
                "max_words": self._max_words,
                "idle_timeout_sec": int(self._idle_timeout_sec),
            }, None, 200

    def _get_active_session(self, session_id: str) -> Optional[_LiveSession]:
        now = time.monotonic()
        with self._guard:
            self._purge_expired_locked(now)
            sess = self._sessions.get(session_id)
            if sess is not None:
                sess.last_active = now
            return sess

    def feed_word(self, session_id: str, word: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str], int]:
        if not isinstance(word, str):
            return None, "Field 'word' must be a string.", 400
        cleaned = " ".join(word.strip().split())
        if not cleaned or " " in cleaned:
            return None, "Send exactly one non-empty word token.", 400
        if len(cleaned) > MAX_TEXT_CHARS:
            return None, "Word token is too long.", 400

        sess = self._get_active_session(session_id)
        if sess is None:
            return None, "Session not found or expired. Press Restart to start a new session.", 404

        with sess.lock:
            if len(sess.executor.words) >= self._max_words:
                return None, f"Session exceeded maximum of {self._max_words} words.", 400
            sess.last_active = time.monotonic()
            step_obj = sess.executor.step(cleaned)
            return step_obj, None, 200

    def finish_session(self, session_id: str) -> Tuple[Optional[Dict[str, Any]], Optional[str], int]:
        with self._guard:
            self._purge_expired_locked(time.monotonic())
            sess = self._sessions.pop(session_id, None)
        if sess is None:
            return None, "Session not found or expired.", 404
        with sess.lock:
            return sess.executor.finish(), None, 200
