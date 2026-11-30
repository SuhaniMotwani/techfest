"""Incremental word-by-word filter extractor producing FilterState."""
import re
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple, Union

from agent.corrections import (
    DEFAULT_CORRECTION_WINDOW,
    DEFAULT_MARKER_OPEN_WINDOW,
    active_marker_clusters,
    compute_marker_open,
    find_markers,
    has_marker_covering_window,
    is_not_x_but_y,
    promote_bare_reads_after_markers,
)
from agent.numwords import (
    Budget,
    SizeRead,
    _is_no_dot_token,
    _load_hindi_data,
    read_budgets,
    read_numbers,
    read_sizes,
)
from agent.state import (
    FieldMention,
    FieldState,
    FilterState,
    finish_filters,
    hard_filters,
    report_filters,
)
from agent.vocab import Mention, normalize_tokens, scan

_NEGATION_SINGLE = frozenset({
    "not", "except", "excluding", "without", "never", "isnt", "isn't", "dont", "don't",
})
_NEGATION_MULTI: Tuple[Tuple[str, ...], ...] = (
    ("do", "not", "want"),
    ("other", "than"),
    ("anything", "but"),
    ("but", "not"),
    ("dont", "want"),
    ("don't", "want"),
    ("do", "not"),
)
_NEGATION_BRIDGE = frozenset({"a", "an", "the", "in", "from", "by", "of", "any"})

_PENDING_BUDGET_PREFIXES: Tuple[Tuple[str, ...], ...] = (
    ("no", "more", "than"),
    ("not", "more", "than"),
    ("less", "than"),
    ("up", "to"),
    ("at", "most"),
    ("not", "over"),
    ("under",),
    ("below",),
    ("within",),
    ("upto",),
    ("max",),
    ("maximum",),
    ("budget",),
)
_CURRENCY_TAIL = frozenset({"rs", "inr", "₹"})
_RE_TRAIL_DECIMAL = re.compile(r"^(?:₹|rs\.?|inr)?\d+\.\d+$")
_PENDING_SIZE_CUES: Tuple[Tuple[str, ...], ...] = (
    ("in", "size"),
    ("size", "uk"),
    ("uk", "size"),
    ("size",),
    ("uk",),
    ("waist",),
    ("sz",),
    ("naap",),
)


def _is_negated(norm: Sequence[str], mention_start: int) -> bool:
    """Return True if a negation cue immediately precedes mention_start (bare 'no' excluded)."""
    idx = mention_start
    if idx > 0 and norm[idx - 1] in _NEGATION_BRIDGE:
        idx -= 1
    for phrase in _NEGATION_MULTI:
        plen = len(phrase)
        if idx >= plen and tuple(norm[idx - plen : idx]) == phrase:
            return True
    if idx > 0 and norm[idx - 1] in _NEGATION_SINGLE:
        return True
    return False


_TRAIL_PUNCT = frozenset({",", ".", ";", "?", "!"})


def _ends_with_punct(raw_tokens: Sequence[str], one_based_idx: int) -> bool:
    if one_based_idx <= 0 or one_based_idx > len(raw_tokens):
        return False
    tok = raw_tokens[one_based_idx - 1].strip()
    return bool(tok and tok[-1] in _TRAIL_PUNCT)


def _resolve_field_records(
    records: Sequence[FieldMention],
    clusters: Sequence[Tuple[int, int]],
    norm: Sequence[str],
    raw_tokens: Sequence[str],
    window: int,
    trailing_pending: bool = False,
    value_kinds: Optional[FrozenSet[str]] = None,
) -> Tuple[FieldState, bool]:
    """Resolve mentions in order with correction markers and 'not X but Y' handling."""
    if not records:
        return FieldState(pending=trailing_pending), False

    cur_val: Optional[Union[str, int]] = None
    cur_cands: Optional[FrozenSet[str]] = None
    cur_conf = "low"
    last_changed = 0
    conflict = False
    corrected = False
    corrected_at = 0
    last_pending = False

    pending_neg: Optional[FieldMention] = None
    unresolved_neg = False

    for r in records:
        if r.negated:
            pending_neg = r
            unresolved_neg = True
            continue

        if value_kinds is not None and r.kind not in value_kinds:
            continue

        # "not X but Y" / "not X, Y" retracts X and installs Y as a resolved correction.
        if pending_neg is not None and is_not_x_but_y(norm, pending_neg.end, r.start, window=window):
            unresolved_neg = False
            pending_neg = None
            if isinstance(r.value, frozenset):
                cur_val = None
                cur_cands = r.value
                cur_conf = "low"
            else:
                cur_val = r.value
                cur_cands = None
                cur_conf = r.confidence
            conflict = False
            corrected = True
            corrected_at = r.end
            last_changed = r.end
            last_pending = r.pending
            continue

        pending_neg = None

        if cur_val is None and cur_cands is None:
            if isinstance(r.value, frozenset):
                cur_val = None
                cur_cands = r.value
                cur_conf = "low"
            else:
                cur_val = r.value
                cur_cands = None
                cur_conf = r.confidence
            last_changed = r.end
            last_pending = r.pending
            continue

        # Prior value/candidates already existed.
        if isinstance(r.value, frozenset):
            if cur_cands == r.value:
                last_pending = r.pending
                continue
            has_marker = has_marker_covering_window(clusters, r.start, window=window)
            compatible = cur_val is not None and cur_val in r.value
            if has_marker:
                conflict = False
                corrected = True
                corrected_at = r.end
            elif not compatible:
                conflict = True
            cur_val = None
            cur_cands = r.value
            cur_conf = "low"
            last_changed = r.end
            last_pending = r.pending
            continue

        # Single-value mention
        if cur_cands is None and r.value == cur_val:
            # Same value repeated; upgrade confidence if newly validated, keep last_changed.
            if r.confidence == "high":
                cur_conf = "high"
            last_pending = r.pending
            continue

        # Different single value or refinement from candidate set
        has_marker = has_marker_covering_window(clusters, r.start, window=window)
        if cur_cands is not None and r.value in cur_cands:
            if has_marker:
                corrected = True
                corrected_at = r.end
            conflict = False
        elif has_marker:
            conflict = False
            corrected = True
            corrected_at = r.end
        else:
            conflict = True

        cur_val = r.value
        cur_cands = None
        cur_conf = r.confidence
        last_changed = r.end
        last_pending = r.pending

    pending = last_pending or trailing_pending
    if pending:
        cur_conf = "low"

    return (
        FieldState(
            value=cur_val,
            confidence=cur_conf,
            candidates=cur_cands,
            mentions=tuple(records),
            conflict=conflict,
            last_changed=last_changed,
            ends_punct=_ends_with_punct(raw_tokens, last_changed),
            pending=pending,
            corrected=corrected,
            corrected_at=corrected_at,
        ),
        unresolved_neg,
    )


def _has_trailing_pending_size_cue(
    raw_tokens: Sequence[str],
    norm: Sequence[str],
    size_reads: Sequence[SizeRead],
) -> bool:
    """True when tokens end on an unconsumed size cue (e.g. 'size', 'uk', 'waist', 'naap', 'no.')."""
    n = len(norm)
    if size_reads and size_reads[-1].end == n:
        return False
    if n > 0 and _is_no_dot_token(raw_tokens[-1]):
        return True
    return any(
        n >= len(cue) and tuple(norm[n - len(cue) : n]) == cue
        for cue in _PENDING_SIZE_CUES
    )


def _has_trailing_pending_budget(norm: Sequence[str]) -> bool:
    """True when tokens end on an unfinished budget marker, decimal awaiting 'k', or Hindi half-phrase."""
    n = len(norm)
    hi = _load_hindi_data()
    if n > 0 and (norm[-1] in hi.half_prefixes or norm[-1] in hi.fractions):
        return True
    if n >= 2 and norm[-2] in hi.half_prefixes and norm[-1] in hi.units:
        return True
    idx = n
    if idx > 0 and _RE_TRAIL_DECIMAL.match(norm[idx - 1]):
        idx -= 1
    if idx > 0 and norm[idx - 1] in _CURRENCY_TAIL:
        idx -= 1
    return any(
        idx >= len(cue) and tuple(norm[idx - len(cue) : idx]) == cue
        for cue in _PENDING_BUDGET_PREFIXES
    )


def extract(
    tokens: Sequence[str],
    window: int = DEFAULT_CORRECTION_WINDOW,
    open_window: int = DEFAULT_MARKER_OPEN_WINDOW,
    final: bool = False,
) -> FilterState:
    """Pure function: extract FilterState from tokens and resolve marker corrections."""
    tok_list = list(tokens)
    norm = normalize_tokens(tok_list)
    markers = find_markers(tok_list)
    clusters = active_marker_clusters(markers)
    vocab_mentions = scan(tok_list)

    by_field: Dict[str, List[FieldMention]] = {"category": [], "colour": [], "brand": []}
    mention_starts: List[int] = []
    for m in vocab_mentions:
        if m.field in by_field:
            neg = _is_negated(norm, m.start)
            by_field[m.field].append(
                FieldMention(
                    value=m.value_or_candidates,
                    start=m.start,
                    end=m.end,
                    confidence=m.confidence,
                    kind="set" if m.is_set else "exact",
                    negated=neg,
                    pending=m.pending,
                )
            )
            if not neg:
                mention_starts.append(m.start)

    cat_state, neg_cat = _resolve_field_records(by_field["category"], clusters, norm, tok_list, window)
    col_state, neg_col = _resolve_field_records(by_field["colour"], clusters, norm, tok_list, window)
    brand_state, neg_brand = _resolve_field_records(by_field["brand"], clusters, norm, tok_list, window)

    cat_for_size: Optional[str] = (
        str(cat_state.value)
        if cat_state.value is not None and cat_state.candidates is None and (not cat_state.pending or final)
        else None
    )

    raw_sizes: List[SizeRead] = read_sizes(tok_list, category=cat_for_size)
    raw_budgets: List[Budget] = read_budgets(tok_list, category=cat_for_size)
    num_reads = read_numbers(tok_list)

    size_reads, budgets = promote_bare_reads_after_markers(
        tok_list,
        clusters,
        raw_sizes,
        raw_budgets,
        num_reads,
        category=cat_for_size,
        window=window,
    )

    size_records: List[FieldMention] = []
    for s in size_reads:
        neg = _is_negated(norm, s.start)
        size_records.append(
            FieldMention(
                value=s.value,
                start=s.start,
                end=s.end,
                confidence=s.confidence,
                kind="cue" if s.cue_present else "bare",
                negated=neg,
                pending=(not s.complete) or s.can_grow,
            )
        )
        if not neg:
            mention_starts.append(s.start)

    size_state, neg_size = _resolve_field_records(
        size_records,
        clusters,
        norm,
        tok_list,
        window,
        trailing_pending=_has_trailing_pending_size_cue(tok_list, norm, size_reads),
    )

    price_records: List[FieldMention] = []
    min_price: Optional[int] = None
    neg_min_price = False
    for b in budgets:
        neg = _is_negated(norm, b.start)
        if b.kind == "min":
            if neg:
                neg_min_price = True
            else:
                min_price = b.value
            continue
        conf = "high" if (b.kind == "max" and b.complete and not b.can_grow) else "low"
        price_records.append(
            FieldMention(
                value=b.value,
                start=b.start,
                end=b.end,
                confidence=conf,
                kind=b.kind,
                negated=neg,
                pending=(not b.complete) or b.can_grow,
            )
        )
        if not neg and b.kind == "max":
            mention_starts.append(b.start)

    price_state, neg_price = _resolve_field_records(
        price_records,
        clusters,
        norm,
        tok_list,
        window,
        trailing_pending=_has_trailing_pending_budget(norm),
        value_kinds=frozenset({"max"}),
    )

    marker_open, last_marker_index = compute_marker_open(
        tok_list, clusters, mention_starts, open_window=open_window
    )
    negation = neg_cat or neg_col or neg_brand or neg_size or neg_price or neg_min_price
    any_pending = (
        cat_state.pending
        or col_state.pending
        or size_state.pending
        or brand_state.pending
        or price_state.pending
    )
    any_conflict = (
        cat_state.conflict
        or col_state.conflict
        or size_state.conflict
        or brand_state.conflict
        or price_state.conflict
    )

    return FilterState(
        category=cat_state,
        colour=col_state,
        size=size_state,
        brand=brand_state,
        max_price=price_state,
        min_price=min_price,
        negation=negation,
        any_pending=any_pending,
        any_conflict=any_conflict,
        marker_open=marker_open,
        last_marker_index=last_marker_index,
        n_tokens=len(tok_list),
    )


class Extractor:
    """Stateful word-by-word wrapper around extract() with prefix caching."""

    def __init__(
        self,
        window: int = DEFAULT_CORRECTION_WINDOW,
        open_window: int = DEFAULT_MARKER_OPEN_WINDOW,
    ) -> None:
        self._window = window
        self._open_window = open_window
        self._tokens: List[str] = []
        self._cache: Dict[Tuple[str, ...], FilterState] = {}
        self.state: FilterState = FilterState()

    def reset(self) -> None:
        """Clear all per-request tokens and prefix cache."""
        self._tokens.clear()
        self._cache.clear()
        self.state = FilterState()

    def push(self, word: str) -> FilterState:
        """Append one word and return the updated FilterState."""
        self._tokens.append(word)
        key = tuple(self._tokens)
        cached = self._cache.get(key)
        if cached is not None:
            self.state = cached
            return cached
        state = extract(self._tokens, window=self._window, open_window=self._open_window)
        self._cache[key] = state
        self.state = state
        return state


__all__ = ["Extractor", "extract", "finish_filters", "hard_filters", "report_filters"]
