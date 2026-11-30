"""Per-request filter state dataclasses and hard/report filter projections."""
from dataclasses import dataclass
from typing import Dict, FrozenSet, Optional, Tuple, Union

FILTER_FIELDS: Tuple[str, ...] = ("category", "colour", "size", "brand", "max_price")


@dataclass(frozen=True)
class FieldMention:
    """Single observed mention contributing to (or negated for) a field."""

    value: Union[str, int, FrozenSet[str]]
    start: int
    end: int
    confidence: str
    kind: str = "exact"
    negated: bool = False
    pending: bool = False


@dataclass(frozen=True)
class FieldState:
    """Current incremental state for one filter field."""

    value: Optional[Union[str, int]] = None
    confidence: str = "low"
    candidates: Optional[FrozenSet[str]] = None
    mentions: Tuple[FieldMention, ...] = ()
    conflict: bool = False
    last_changed: int = 0
    ends_punct: bool = False
    pending: bool = False
    corrected: bool = False
    corrected_at: int = 0


@dataclass(frozen=True)
class FilterState:
    """Complete incremental extraction state across all fields."""

    category: FieldState = FieldState()
    colour: FieldState = FieldState()
    size: FieldState = FieldState()
    brand: FieldState = FieldState()
    max_price: FieldState = FieldState()
    min_price: Optional[int] = None
    negation: bool = False
    any_pending: bool = False
    any_conflict: bool = False
    marker_open: bool = False
    last_marker_index: int = 0
    n_tokens: int = 0

    def field(self, name: str) -> FieldState:
        """Return FieldState by canonical filter name."""
        return getattr(self, name)


def hard_filters(state: FilterState) -> Dict[str, Union[str, int]]:
    """Return high-confidence, single-valued, complete, non-pending, non-conflicting filters."""
    out: Dict[str, Union[str, int]] = {}
    for name in FILTER_FIELDS:
        fs = state.field(name)
        if (
            fs.value is None
            or fs.candidates is not None
            or fs.confidence != "high"
            or fs.pending
            or fs.conflict
        ):
            continue
        out[name] = int(fs.value) if name == "max_price" else str(fs.value)
    return out


def finish_filters(state: FilterState) -> Dict[str, Union[str, int]]:
    """Return filters usable in finish() where no further tokens can arrive.

    Includes complete high-confidence phrases that were only marked pending mid-stream
    because a longer phrase could have followed (e.g. trailing 'dress' before 'dress shirt'),
    as well as scaled budgets >= 100 that could only grow by adding smaller units.
    """
    out = hard_filters(state)
    for name in FILTER_FIELDS:
        if name in out:
            continue
        fs = state.field(name)
        if fs.value is None or fs.candidates is not None or fs.conflict or not fs.pending:
            continue
        active = [m for m in fs.mentions if not m.negated]
        if not active:
            continue
        last_m = active[-1]
        if last_m.confidence == "high" or (name == "max_price" and int(fs.value) >= 100):
            out[name] = int(fs.value) if name == "max_price" else str(fs.value)
    return out


def report_filters(state: FilterState) -> Dict[str, Optional[Union[str, int]]]:
    """Return best-guess diagnostic filters dict (None when unknown)."""
    out: Dict[str, Optional[Union[str, int]]] = {}
    for name in FILTER_FIELDS:
        fs = state.field(name)
        if fs.value is None:
            out[name] = None
        elif name == "max_price":
            out[name] = int(fs.value)
        else:
            out[name] = str(fs.value)
    return out
