"""Mid-request and trailing correction marker detection and resolution."""
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from agent.numwords import Budget, NumberRead, SizeRead, _load_catalogue_sizes
from agent.vocab import normalize_token, normalize_tokens

MARKERS_PATH = Path(__file__).resolve().parent / "data" / "correction_markers.json"
DEFAULT_CORRECTION_WINDOW = 4
DEFAULT_MARKER_OPEN_WINDOW = 6

_SPOKEN_SINGLE_LETTERS: Dict[str, str] = {"s": "S", "m": "M", "l": "L"}
_CONNECTORS_AFTER_NEG = frozenset({"but", "instead"})


@dataclass(frozen=True)
class MarkerSpan:
    """A detected correction marker in normalized token coordinates."""

    phrase: str
    start: int
    end: int  # 1-based word index of final marker token


_markers_cache: Optional[Tuple[Tuple[str, ...], ...]] = None
_prefixes_cache: Optional[FrozenSet[Tuple[str, ...]]] = None


def _load_marker_data(
    path: Path = MARKERS_PATH,
) -> Tuple[Tuple[Tuple[str, ...], ...], FrozenSet[Tuple[str, ...]]]:
    """Load English + Hindi correction markers and all proper prefixes."""
    global _markers_cache, _prefixes_cache
    if _markers_cache is not None and _prefixes_cache is not None and path == MARKERS_PATH:
        return _markers_cache, _prefixes_cache
    if not path.is_file():
        phrases: Tuple[Tuple[str, ...], ...] = ()
        prefixes: FrozenSet[Tuple[str, ...]] = frozenset()
    else:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        parsed = []
        for section in ("markers", "hindi_markers"):
            for item in raw.get(section, []):
                parts = tuple(normalize_token(p) for p in str(item).split() if normalize_token(p))
                if parts:
                    parsed.append(parts)
        phrases = tuple(sorted(set(parsed), key=lambda p: (-len(p), p)))
        phrase_set = set(phrases)
        pref_set: Set[Tuple[str, ...]] = set()
        for p in phrases:
            for k in range(1, len(p)):
                if p[:k] not in phrase_set:
                    pref_set.add(p[:k])
        prefixes = frozenset(pref_set)
    if path == MARKERS_PATH:
        _markers_cache = phrases
        _prefixes_cache = prefixes
    return phrases, prefixes


def load_markers(path: Path = MARKERS_PATH) -> Tuple[Tuple[str, ...], ...]:
    """Load correction marker phrases sorted longest-first."""
    phrases, _ = _load_marker_data(path)
    return phrases


def find_markers(tokens: Sequence[str], path: Path = MARKERS_PATH) -> List[MarkerSpan]:
    """Scan normalized tokens for non-overlapping longest-match correction markers."""
    norm = normalize_tokens(tokens)
    phrases, _ = _load_marker_data(path)
    phrase_set = set(phrases)
    max_len = max((len(p) for p in phrases), default=0)
    n = len(norm)
    spans: List[MarkerSpan] = []
    i = 0
    while i < n:
        if not norm[i]:
            i += 1
            continue
        matched: Optional[Tuple[str, ...]] = None
        for length in range(min(max_len, n - i), 0, -1):
            cand = tuple(norm[i : i + length])
            if cand in phrase_set:
                matched = cand
                break
        if matched is not None:
            spans.append(
                MarkerSpan(
                    phrase=" ".join(matched),
                    start=i,
                    end=i + len(matched),
                )
            )
            i += len(matched)
        else:
            i += 1
    return spans


def has_trailing_pending_marker(
    tokens: Sequence[str],
    clusters: Sequence[Tuple[int, int]],
    path: Path = MARKERS_PATH,
) -> bool:
    """True when the trailing tokens form an unfinished prefix of a known marker."""
    norm = normalize_tokens(tokens)
    n = len(norm)
    if n == 0:
        return False
    _, prefixes = _load_marker_data(path)
    max_pref = max((len(p) for p in prefixes), default=0)
    min_start = clusters[-1][1] if clusters else 0
    for start in range(max(min_start, n - max_pref), n):
        if tuple(norm[start:n]) in prefixes:
            return True
    return False


def active_marker_clusters(
    markers: Sequence[MarkerSpan],
) -> List[Tuple[int, int]]:
    """Merge consecutive/adjacent markers (e.g. 'wait, I meant') into (start, end) spans."""
    if not markers:
        return []
    clusters: List[Tuple[int, int]] = [(markers[0].start, markers[0].end)]
    for m in markers[1:]:
        prev_start, prev_end = clusters[-1]
        if m.start - prev_end <= 1:
            clusters[-1] = (prev_start, m.end)
        else:
            clusters.append((m.start, m.end))
    return clusters


def marker_covers_span(
    clusters: Sequence[Tuple[int, int]],
    mention_start: int,
    window: int = DEFAULT_CORRECTION_WINDOW,
) -> Optional[int]:
    """Return cluster end if a correction marker cluster precedes mention_start within window."""
    best_end: Optional[int] = None
    for _, c_end in clusters:
        gap = mention_start - c_end
        if 0 <= gap <= window:
            best_end = c_end
    return best_end


def has_marker_covering_window(
    clusters: Sequence[Tuple[int, int]],
    mention_start: int,
    window: int = DEFAULT_CORRECTION_WINDOW,
) -> bool:
    """Convenience boolean check for marker_covers_span."""
    return marker_covers_span(clusters, mention_start, window=window) is not None


def _is_valid_bare_size_number(
    val_str: str,
    category: Optional[str],
    prior_size: Optional[str],
) -> bool:
    """Check if numeric val_str is plausible as a bare size correction."""
    by_cat, all_sizes = _load_catalogue_sizes()
    if category is not None:
        return val_str in by_cat.get(category.lower(), frozenset())
    if val_str not in all_sizes:
        return False
    if prior_size is not None and prior_size.isdigit():
        return True
    return False


def promote_bare_reads_after_markers(
    tokens: Sequence[str],
    clusters: Sequence[Tuple[int, int]],
    existing_sizes: Sequence[SizeRead],
    existing_budgets: Sequence[Budget],
    number_reads: Sequence[NumberRead],
    category: Optional[str],
    window: int = DEFAULT_CORRECTION_WINDOW,
) -> Tuple[List[SizeRead], List[Budget]]:
    """Promote bare sizes or bare prices that follow a correction marker within window."""
    norm = normalize_tokens(tokens)
    covered_budget_spans: List[Tuple[int, int]] = [(b.start, b.end) for b in existing_budgets]

    def overlaps_budget(nr: NumberRead) -> bool:
        return any(not (nr.end <= bs or nr.start >= be) for bs, be in covered_budget_spans)

    def overlaps_size(nr: NumberRead) -> bool:
        return any(not (nr.end <= s.start or nr.start >= s.end) for s in existing_sizes)

    extra_sizes: List[SizeRead] = list(existing_sizes)
    extra_budgets: List[Budget] = list(existing_budgets)

    for _, c_end in clusters:
        prior_sizes = [s for s in extra_sizes if s.end <= c_end and s.complete]
        prior_max_budgets = [b for b in extra_budgets if b.end <= c_end and b.kind == "max"]

        promoted_size_spans: List[Tuple[int, int]] = []
        if prior_sizes:
            prior_val = prior_sizes[-1].value
            for nr in number_reads:
                if nr.start < c_end or nr.start - c_end > window:
                    continue
                if overlaps_size(nr) or overlaps_budget(nr):
                    continue
                val_str = str(nr.value)
                if _is_valid_bare_size_number(val_str, category, prior_val):
                    conf = "high" if category is not None else "low"
                    extra_sizes.append(
                        SizeRead(
                            value=val_str,
                            start=nr.start,
                            end=nr.end,
                            complete=True,
                            confidence=conf,
                            cue_present=False,
                            can_grow=False,
                        )
                    )
                    promoted_size_spans.append((nr.start, nr.end))

        if prior_max_budgets:
            for nr in number_reads:
                if nr.start < c_end or nr.start - c_end > window:
                    continue
                if overlaps_budget(nr) or overlaps_size(nr):
                    continue
                if any(not (nr.end <= ps or nr.start >= pe) for ps, pe in promoted_size_spans):
                    continue
                if nr.value >= 100 or nr.can_grow:
                    extra_budgets.append(
                        Budget(
                            kind="max",
                            value=nr.value,
                            complete=nr.complete,
                            can_grow=nr.can_grow,
                            start=nr.start,
                            end=nr.end,
                        )
                    )
                    covered_budget_spans.append((nr.start, nr.end))

    upgraded_sizes: List[SizeRead] = []
    extra_sizes.sort(key=lambda s: (s.start, s.end))
    for idx, s in enumerate(extra_sizes):
        if (
            s.confidence == "low"
            and not s.cue_present
            and s.complete
            and category is not None
            and any(prev.end <= s.start for prev in extra_sizes[:idx])
            and has_marker_covering_window(clusters, s.start, window=window)
            and norm[s.start] in _SPOKEN_SINGLE_LETTERS
        ):
            upgraded_sizes.append(
                SizeRead(
                    value=s.value,
                    start=s.start,
                    end=s.end,
                    complete=s.complete,
                    confidence="high",
                    cue_present=s.cue_present,
                    can_grow=s.can_grow,
                )
            )
        else:
            upgraded_sizes.append(s)

    extra_budgets.sort(key=lambda b: (b.start, b.end))
    return upgraded_sizes, extra_budgets


def compute_marker_open(
    tokens: Sequence[str],
    clusters: Sequence[Tuple[int, int]],
    mention_starts: Sequence[int],
    open_window: int = DEFAULT_MARKER_OPEN_WINDOW,
) -> Tuple[bool, int]:
    """Return (marker_open, last_marker_index).

    Sticky across multi-word marker phrases and pending marker prefixes until any
    filter mention arrives at/after the marker or `open_window` tokens pass.
    """
    n_tokens = len(tokens)
    pending_prefix = has_trailing_pending_marker(tokens, clusters)
    if not clusters:
        if pending_prefix:
            return True, n_tokens
        return False, 0

    _, last_end = clusters[-1]
    if pending_prefix:
        return True, last_end
    if any(ms >= last_end for ms in mention_starts):
        return False, last_end
    if (n_tokens - last_end) < open_window:
        return True, last_end
    return False, last_end


def is_not_x_but_y(
    norm: Sequence[str],
    negated_end: int,
    next_start: int,
    window: int = DEFAULT_CORRECTION_WINDOW,
) -> bool:
    """Return True if a negated mention is followed closely by a replacement mention."""
    gap = next_start - negated_end
    if gap < 0 or gap > window:
        return False
    between = [t for t in norm[negated_end:next_start] if t]
    if not between:
        return True
    return all(t in _CONNECTORS_AFTER_NEG for t in between)
