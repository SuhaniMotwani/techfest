"""Commit/wait decision policy over FilterState, search hits, and transparent safety gates."""
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

from agent.config import Settings
from agent.state import FilterState, hard_filters


@dataclass(frozen=True)
class Gate:
    """Single named commit-safety check evaluated at each incoming token."""

    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class Decision:
    """Outcome of evaluating whether to commit at the current word."""

    commit: bool
    product_id: Optional[str]
    reason: str
    gates: Tuple[Gate, ...] = ()
    readiness: float = 0.0


def _has_soft_constraints(state: FilterState) -> bool:
    if state.min_price is not None:
        return True
    if state.category.candidates is not None:
        return True
    for name in ("category", "colour", "size", "brand"):
        fs = state.field(name)
        if fs.value is not None and fs.candidates is None and fs.confidence != "high":
            return True
    mp = state.max_price
    return mp.value is not None and mp.confidence != "high"


def _row_matches_soft_constraints(row: Mapping[str, Any], state: FilterState) -> Optional[str]:
    """Return failure reason if row contradicts any soft mention or min_price, else None."""
    if state.min_price is not None and row["price"] < state.min_price:
        return "contradicts_min_price"

    cat = state.category
    if cat.candidates is not None and str(row["category"]).lower() not in cat.candidates:
        return "contradicts_soft_category"

    for name in ("category", "colour", "size", "brand"):
        fs = state.field(name)
        if fs.value is not None and fs.candidates is None and fs.confidence != "high":
            if str(row[name]).lower() != str(fs.value).lower():
                return f"contradicts_soft_{name}"

    mp = state.max_price
    if mp.value is not None and mp.confidence != "high":
        if row["price"] > int(mp.value):
            return "contradicts_soft_max_price"

    return None


def decide(
    state: FilterState,
    t: int,
    hits: Sequence[Mapping[str, Any]],
    settings: Settings,
    searches_made: int = 0,
    already_committed: bool = False,
    budget_blocked: bool = False,
) -> Decision:
    """Pure commit/wait decision returning Decision with ordered gates and readiness score."""
    hf = hard_filters(state)
    enough_hf = len(hf) >= settings.min_fields
    one_row = len(hits) == 1
    no_marker = not state.marker_open
    nothing_pending = not state.any_pending
    no_negation = not state.negation
    no_conflict = not state.any_conflict
    budget_ok = (not budget_blocked) and (searches_made <= settings.max_searches_per_request)
    not_committed = not already_committed

    if hf:
        max_lc = max(state.field(f).last_changed for f in hf)
        has_punct = any(
            state.field(f).last_changed == max_lc and state.field(f).ends_punct
            for f in hf
        )
        req_stable = settings.stable_words_punct if has_punct else settings.stable_words
        age = t - max_lc
        stable_ok = age >= req_stable
        punct_note = " (punct window)" if has_punct else ""
        stable_detail = (
            f"stable {age}/{req_stable}w{punct_note}"
            if stable_ok
            else f"waited {age}/{req_stable}w{punct_note}"
        )
    else:
        stable_ok = False
        stable_detail = (
            f"0 hard fields (window {settings.stable_words}w, {settings.stable_words_punct}w on punct)"
        )

    soft_err: Optional[str] = None
    if one_row:
        soft_err = _row_matches_soft_constraints(hits[0], state)
        soft_ok = soft_err is None
        soft_detail = "consistent with row" if soft_ok else soft_err
    else:
        if _has_soft_constraints(state):
            soft_ok = False
            soft_detail = "awaiting single matching row"
        else:
            soft_ok = True
            soft_detail = "no soft constraints"

    row_detail = (
        "1 product fits"
        if one_row
        else ("not searched yet" if (not enough_hf or searches_made == 0) else f"{len(hits)} products fit")
    )

    gates: Tuple[Gate, ...] = (
        Gate(
            "enough_hard_filters",
            enough_hf,
            f"{len(hf)}/{settings.min_fields} hard fields",
        ),
        Gate("exactly_one_row", one_row, row_detail),
        Gate(
            "no_open_marker",
            no_marker,
            "clear" if no_marker else "correction marker open",
        ),
        Gate(
            "nothing_pending",
            nothing_pending,
            "complete" if nothing_pending else "unfinished number or phrase",
        ),
        Gate(
            "no_negation",
            no_negation,
            "clear" if no_negation else "negation active",
        ),
        Gate(
            "no_conflict",
            no_conflict,
            "clear" if no_conflict else "conflicting values",
        ),
        Gate("stable_long_enough", stable_ok, stable_detail),
        Gate("soft_mentions_consistent", soft_ok, soft_detail),
        Gate(
            "search_budget_available",
            budget_ok,
            (
                f"{searches_made}/{settings.max_searches_per_request} searches used (budget exhausted)"
                if not budget_ok
                else f"{searches_made}/{settings.max_searches_per_request} searches used"
            ),
        ),
        Gate(
            "not_already_committed",
            not_committed,
            "ready" if not_committed else "already committed",
        ),
    )

    passed = sum(1 for g in gates if g.passed)
    readiness = round(passed / len(gates), 4)

    # Preserve exact original reason priority & commit logic.
    if already_committed:
        return Decision(False, None, "already_committed", gates=gates, readiness=readiness)
    if not budget_ok:
        return Decision(False, None, "search_cap_reached", gates=gates, readiness=readiness)
    if state.marker_open:
        return Decision(False, None, "marker_open", gates=gates, readiness=readiness)
    if state.any_pending:
        return Decision(False, None, "pending", gates=gates, readiness=readiness)
    if state.negation:
        return Decision(False, None, "negation", gates=gates, readiness=readiness)
    if state.any_conflict:
        return Decision(False, None, "conflict", gates=gates, readiness=readiness)
    if not enough_hf:
        return Decision(False, None, "too_few_hard_fields", gates=gates, readiness=readiness)
    if len(hits) == 0:
        return Decision(False, None, "no_hits", gates=gates, readiness=readiness)
    if len(hits) > 1:
        return Decision(False, None, "not_unique", gates=gates, readiness=readiness)
    if not stable_ok:
        return Decision(False, None, "unstable", gates=gates, readiness=readiness)
    if soft_err is not None:
        return Decision(False, None, soft_err, gates=gates, readiness=readiness)

    return Decision(True, str(hits[0]["product_id"]), "commit", gates=gates, readiness=readiness)
