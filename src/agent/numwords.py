"""Streaming-safe parser for numbers, budgets, and sizes."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple, Union

from agent.data import load_rows
from agent.vocab import normalize_token, normalize_tokens

NUMBERS_HI_PATH = Path(__file__).resolve().parent / "data" / "numbers_hi.json"

_EN_UNITS: Dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_EN_TENS: Dict[str, int] = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_EN_SCALES: Dict[str, int] = {"hundred": 100, "thousand": 1000, "lakh": 100000}

_CURRENCY_TOKENS = frozenset({"rs", "inr", "₹"})
_PREFIX_BRIDGE_TOKENS = frozenset({"of", "is", "rs", "inr", "₹"})
_PREFIX_BUDGET_PHRASES: Dict[Tuple[str, ...], str] = {
    ("no", "more", "than"): "max",
    ("not", "more", "than"): "max",
    ("less", "than"): "max",
    ("up", "to"): "max",
    ("at", "most"): "max",
    ("not", "over"): "max",
    ("more", "than"): "min",
    ("at", "least"): "min",
    ("under",): "max",
    ("below",): "max",
    ("within",): "max",
    ("upto",): "max",
    ("max",): "max",
    ("maximum",): "max",
    ("budget",): "max",
    ("around",): "approx",
    ("about",): "approx",
    ("approximately",): "approx",
    ("approx",): "approx",
    ("nearly",): "approx",
    ("roughly",): "approx",
    ("over",): "min",
    ("above",): "min",
    ("min",): "min",
    ("minimum",): "min",
    ("for",): "weak",
}
_SUFFIX_BUDGET_PHRASES: Dict[Tuple[str, ...], str] = {
    ("or", "less"): "max",
    ("or", "below"): "max",
    ("or", "under"): "max",
    ("or", "more"): "min",
    ("or", "above"): "min",
    ("max",): "max",
    ("maximum",): "max",
    ("tops",): "max",
}

_SIZE_CUES_BEFORE: Tuple[Tuple[str, ...], ...] = (
    ("in", "size"),
    ("size", "uk"),
    ("uk", "size"),
    ("size",),
    ("uk",),
    ("waist",),
    ("sz",),
    ("naap",),
)
_SIZE_CUES_AFTER = frozenset({"uk", "size", "waist", "number", "naap"})
_SPOKEN_APPAREL_PHRASES: Dict[Tuple[str, ...], str] = {
    ("extra", "extra", "large"): "XXL",
    ("double", "extra", "large"): "XXL",
    ("double", "xl"): "XXL",
    ("xx", "large"): "XXL",
    ("extra", "large"): "XL",
    ("x", "large"): "XL",
    ("extra", "small"): "XS",
    ("x", "small"): "XS",
    ("xx-large",): "XXL",
    ("2xl",): "XXL",
    ("xxl",): "XXL",
    ("x-large",): "XL",
    ("xlarge",): "XL",
    ("xl",): "XL",
    ("x-small",): "XS",
    ("xsmall",): "XS",
    ("xs",): "XS",
    ("small",): "S",
    ("medium",): "M",
    ("med",): "M",
    ("large",): "L",
    ("s",): "S",
    ("m",): "M",
    ("l",): "L",
}
_BARE_SINGLE_LETTER_SIZES = frozenset({"s", "m", "l"})
_PENDING_SIZE_PREFIX_WORDS: Dict[str, str] = {"double": "XXL", "extra": "XL", "x": "XL"}
_GROWABLE_SIZE_TENS = frozenset({"twenty", "thirty"})

_RE_GROUPED_INT = re.compile(r"^\d{1,3}(?:,\d{3})+$|^\d{1,2}(?:,\d{2})*,\d{3}$")
_RE_PLAIN_INT = re.compile(r"^\d+$")
_RE_PLAIN_DECIMAL = re.compile(r"^\d+\.\d+$")
_RE_K_TOKEN = re.compile(r"^(\d+(?:\.\d+)?)k$")
_RE_CURRENCY_PREFIX = re.compile(r"^(?:₹|rs\.?|inr)(.+)$")
_RE_TRAIL_PUNCT = re.compile(r"[.,!?;:]+$")


@dataclass(frozen=True)
class NumberRead:
    """Parsed integer quantity with streaming completeness flags."""

    value: int
    start: int
    end: int
    complete: bool
    can_grow: bool


@dataclass(frozen=True)
class Budget:
    """Parsed budget constraint linked to a number read."""

    kind: str  # "max" | "approx" | "weak" | "min"
    value: int
    complete: bool
    can_grow: bool
    start: int
    end: int


@dataclass(frozen=True)
class SizeRead:
    """Parsed size mention with cue and confidence metadata."""

    value: str
    start: int
    end: int
    complete: bool
    confidence: str
    cue_present: bool
    can_grow: bool = False


@dataclass(frozen=True)
class _HindiNumberData:
    units: Dict[str, int]
    fractions: Dict[str, float]
    half_prefixes: FrozenSet[str]
    multipliers: Dict[str, int]
    prefix_markers: Dict[Tuple[str, ...], str]
    suffix_markers: Dict[Tuple[str, ...], str]


_hi_data_cache: Optional[_HindiNumberData] = None
_sizes_cache: Optional[Tuple[Dict[str, FrozenSet[str]], FrozenSet[str]]] = None


def _load_hindi_data(path: Path = NUMBERS_HI_PATH) -> _HindiNumberData:
    global _hi_data_cache
    if _hi_data_cache is not None and path == NUMBERS_HI_PATH:
        return _hi_data_cache
    if not path.is_file():
        data = _HindiNumberData({}, {}, frozenset({"saadhe"}), {}, {}, {})
    else:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        prefixes: Dict[Tuple[str, ...], str] = {}
        for phrase, kind in raw.get("prefix_markers", {}).items():
            parts = tuple(normalize_token(p) for p in phrase.split() if normalize_token(p))
            if parts:
                prefixes[parts] = str(kind)
        suffixes: Dict[Tuple[str, ...], str] = {}
        for phrase, kind in raw.get("suffix_markers", {}).items():
            parts = tuple(normalize_token(p) for p in phrase.split() if normalize_token(p))
            if parts:
                suffixes[parts] = str(kind)
        half_list = raw.get("half_prefixes")
        if isinstance(half_list, list):
            half_set = frozenset(normalize_token(x) for x in half_list if normalize_token(x))
        else:
            half_set = frozenset({normalize_token(raw.get("half_prefix", "saadhe"))})
        data = _HindiNumberData(
            units={normalize_token(k): int(v) for k, v in raw.get("units", {}).items()},
            fractions={normalize_token(k): float(v) for k, v in raw.get("fractions", {}).items()},
            half_prefixes=half_set,
            multipliers={normalize_token(k): int(v) for k, v in raw.get("multipliers", {}).items()},
            prefix_markers=prefixes,
            suffix_markers=suffixes,
        )
    if path == NUMBERS_HI_PATH:
        _hi_data_cache = data
    return data


def _load_catalogue_sizes() -> Tuple[Dict[str, FrozenSet[str]], FrozenSet[str]]:
    global _sizes_cache
    if _sizes_cache is not None:
        return _sizes_cache
    by_cat: Dict[str, Set[str]] = {}
    all_sizes: Set[str] = set()
    for row in load_rows():
        cat = row["category"].strip().lower()
        sz = row["size"].strip().upper()
        by_cat.setdefault(cat, set())
        if sz:
            by_cat[cat].add(sz)
            all_sizes.add(sz)
    frozen_by_cat = {k: frozenset(v) for k, v in by_cat.items()}
    _sizes_cache = (frozen_by_cat, frozenset(all_sizes))
    return _sizes_cache


def _parse_digit_core(tok: str) -> Tuple[Optional[int], bool, bool]:
    """Return (int_value, is_k_scaled, has_currency) for a single digit/currency token."""
    has_currency = False
    body = tok
    m_cur = _RE_CURRENCY_PREFIX.match(body)
    if m_cur:
        has_currency = True
        body = m_cur.group(1)
    m_k = _RE_K_TOKEN.match(body)
    if m_k:
        return int(round(float(m_k.group(1)) * 1000)), True, has_currency
    if _RE_GROUPED_INT.match(body):
        return int(body.replace(",", "")), False, has_currency
    if _RE_PLAIN_INT.match(body):
        return int(body), False, has_currency
    return None, False, has_currency


def _parse_decimal_core(tok: str) -> Tuple[Optional[float], bool]:
    """Return (float_value, has_currency) for a decimal awaiting 'k'/'thousand'."""
    has_currency = False
    body = tok
    m_cur = _RE_CURRENCY_PREFIX.match(body)
    if m_cur:
        has_currency = True
        body = m_cur.group(1)
    if _RE_PLAIN_DECIMAL.match(body):
        return float(body), has_currency
    return None, has_currency


def _parse_english_small(norm: Sequence[str], i: int) -> Tuple[Optional[int], int, bool]:
    """Parse 0..99 in English number words starting at i. Returns (val, end, ended_on_ten)."""
    tok = norm[i]
    if tok in _EN_UNITS:
        return _EN_UNITS[tok], i + 1, False
    if tok in _EN_TENS:
        val = _EN_TENS[tok]
        if i + 1 < len(norm) and norm[i + 1] in _EN_UNITS and 1 <= _EN_UNITS[norm[i + 1]] <= 9:
            return val + _EN_UNITS[norm[i + 1]], i + 2, False
        return val, i + 1, True
    return None, i, False


def _parse_english_compound(norm: Sequence[str], i: int) -> Tuple[Optional[int], int, bool]:
    """Parse English number words/mixed digits starting at i.

    Returns (value, end, may_extend_with_hundred_or_scale).
    """
    n = len(norm)
    tok = norm[i]

    # "a thousand" / "a hundred"
    if tok == "a" and i + 1 < n and norm[i + 1] in _EN_SCALES:
        base_val = _EN_SCALES[norm[i + 1]]
        j = i + 2
        can_add_sub = norm[i + 1] == "thousand"
        if can_add_sub:
            sub_val, j2, sub_can_grow = _parse_thousand_tail(norm, j)
            if sub_val is not None:
                return base_val + sub_val, j2, sub_can_grow
        return base_val, j, can_add_sub

    # Leading digit or English small number
    small_val, j, ended_ten = _parse_english_small(norm, i)
    if small_val is None:
        return None, i, False

    if j < n and norm[j] in _EN_SCALES:
        scale = _EN_SCALES[norm[j]]
        total = small_val * scale
        j += 1
        if scale == 1000:
            sub_val, j2, sub_can_grow = _parse_thousand_tail(norm, j)
            if sub_val is not None:
                return total + sub_val, j2, sub_can_grow
            return total, j, True
        return total, j, False

    # Small number alone can still grow into ten+unit / hundred / thousand
    _ = ended_ten
    return small_val, j, True


def _parse_thousand_tail(norm: Sequence[str], j: int) -> Tuple[Optional[int], int, bool]:
    """Parse optional '[and] <N> [hundred]' after 'thousand'.

    Returns (value, end, can_grow_if_missing_hundred).
    """
    n = len(norm)
    k = j
    had_and = False
    if k < n and norm[k] == "and":
        had_and = True
        k += 1
    if k >= n:
        return None, j, False
    dval, is_k, has_cur = _parse_digit_core(norm[k])
    if dval is not None and not is_k and not has_cur and 1 <= dval <= 999:
        if 1 <= dval <= 9 and k + 1 < n and norm[k + 1] == "hundred":
            return dval * 100, k + 2, False
        if dval < 100 and not had_and and k + 1 < n and norm[k + 1] in _SIZE_CUES_AFTER:
            return None, j, False
        return dval, k + 1, (not had_and and dval <= 9 and k + 1 == n)
    sub, k2, _ = _parse_english_small(norm, k)
    if sub is not None and 1 <= sub <= 99:
        if k2 < n and norm[k2] == "hundred":
            return sub * 100, k2 + 1, False
        if not had_and and k2 < n and norm[k2] in _SIZE_CUES_AFTER:
            return None, j, False
        return sub, k2, (k2 == n)
    return None, j, False


def _parse_hindi_number(
    norm: Sequence[str], i: int, hi: _HindiNumberData
) -> Tuple[Optional[int], int, bool]:
    """Parse Hindi number phrases starting at i.

    Hindi number words count only when adjacent to a multiplier (hazaar/sau)
    or in a recognised pattern, never as bare standalone tokens.
    """
    n = len(norm)
    tok = norm[i]

    # "saadhe <unit> <multiplier>"
    if tok in hi.half_prefixes and i + 1 < n and norm[i + 1] in hi.units:
        base = hi.units[norm[i + 1]] + 0.5
        if i + 2 < n and norm[i + 2] in hi.multipliers:
            return int(round(base * hi.multipliers[norm[i + 2]])), i + 3, False
        return None, i, False

    # "dedh/dhai <multiplier>"
    if tok in hi.fractions and i + 1 < n and norm[i + 1] in hi.multipliers:
        return int(round(hi.fractions[tok] * hi.multipliers[norm[i + 1]])), i + 2, False

    # "<unit> <multiplier> [<sub_unit> <hundred_mult>]" (also allow English scales after Hindi unit)
    if tok in hi.units and i + 1 < n:
        nxt = norm[i + 1]
        mult = hi.multipliers.get(nxt) or _EN_SCALES.get(nxt)
        if mult is not None:
            uval = hi.units[tok]
            total = uval * mult
            end = i + 2
            if mult == 1000:
                if end < n and norm[end] in hi.units and 1 <= hi.units[norm[end]] <= 9:
                    sub = hi.units[norm[end]]
                    if end + 1 < n and (
                        hi.multipliers.get(norm[end + 1]) == 100 or norm[end + 1] == "hundred"
                    ):
                        return total + sub * 100, end + 2, False
                    if end + 1 == n:
                        return total + sub, end + 1, True
                dval, is_k, has_cur = _parse_digit_core(norm[end]) if end < n else (None, False, False)
                if dval is not None and not is_k and not has_cur and 1 <= dval <= 999:
                    if 1 <= dval <= 9 and end + 1 < n and (
                        hi.multipliers.get(norm[end + 1]) == 100 or norm[end + 1] == "hundred"
                    ):
                        return total + dval * 100, end + 2, False
                    if dval < 100 and end + 1 < n and norm[end + 1] in _SIZE_CUES_AFTER:
                        return total, end, False
                    return total + dval, end + 1, False
                return total, end, True
            return total, end, False

    # Bare "hazaar" / "sau"
    if tok in hi.multipliers:
        mult = hi.multipliers[tok]
        return mult, i + 1, mult == 1000

    return None, i, False


def _raw_has_terminal_punct(raw_token: str) -> bool:
    return bool(_RE_TRAIL_PUNCT.search(raw_token.strip()))


def _scan_numbers(tokens: Sequence[str]) -> List[Tuple[NumberRead, bool, bool]]:
    """Internal number scanner returning (NumberRead, has_currency, is_scaled)."""
    norm = normalize_tokens(tokens)
    hi = _load_hindi_data()
    n = len(norm)
    out: List[Tuple[NumberRead, bool, bool]] = []
    i = 0

    while i < n:
        tok = norm[i]
        if not tok:
            i += 1
            continue

        # Check leading currency token before a digit/decimal token ("rs 4000", "₹ 1.5k").
        cur_prefix = tok in _CURRENCY_TOKENS and i + 1 < n
        cur_shift = 1 if cur_prefix else 0
        target_tok = norm[i + cur_shift]

        # 1. Decimal followed by "k" / "thousand" / "hazaar" / "lakh" (never parse "0.8" alone).
        dec_val, dec_cur = _parse_decimal_core(target_tok)
        if dec_val is not None:
            j = i + cur_shift + 1
            if j < n and (norm[j] == "k" or norm[j] in _EN_SCALES or norm[j] in hi.multipliers):
                scale = 1000 if norm[j] == "k" else _EN_SCALES.get(norm[j], hi.multipliers.get(norm[j], 1))
                val = int(round(dec_val * scale))
                out.append((NumberRead(val, i, j + 1, True, False), cur_prefix or dec_cur, True))
                i = j + 1
                continue
            i += 1
            continue

        # 2. Digit/k/currency single token, possibly followed by "k", "thousand", "hundred", "hazaar", "sau".
        dval, is_k, tok_cur = _parse_digit_core(target_tok)
        if dval is not None:
            has_cur = cur_prefix or tok_cur
            j = i + cur_shift + 1
            if not is_k and j < n:
                nxt = norm[j]
                if nxt == "k":
                    out.append((NumberRead(dval * 1000, i, j + 1, True, False), has_cur, True))
                    i = j + 1
                    continue
                if nxt in _EN_SCALES:
                    scale = _EN_SCALES[nxt]
                    total = dval * scale
                    end = j + 1
                    can_grow_tail = False
                    if scale == 1000:
                        sub_val, end2, sub_can_grow = _parse_thousand_tail(norm, end)
                        if sub_val is not None:
                            total += sub_val
                            end = end2
                            can_grow_tail = sub_can_grow and not _raw_has_terminal_punct(tokens[end - 1])
                        elif end == n and not _raw_has_terminal_punct(tokens[end - 1]):
                            can_grow_tail = True
                    out.append((NumberRead(total, i, end, not can_grow_tail, can_grow_tail), has_cur, True))
                    i = end
                    continue
                if nxt in hi.multipliers:
                    mult = hi.multipliers[nxt]
                    end = j + 1
                    can_grow_tail = end == n and mult == 1000 and not _raw_has_terminal_punct(tokens[end - 1])
                    out.append((NumberRead(dval * mult, i, end, not can_grow_tail, can_grow_tail), has_cur, True))
                    i = end
                    continue

            # Standalone digit token (possibly currency-prefixed or k-scaled)
            has_comma = "," in target_tok
            can_grow_tail = (
                not is_k
                and not has_comma
                and dval < 100
                and j == n
                and not _raw_has_terminal_punct(tokens[j - 1])
            )
            out.append((NumberRead(dval, i, j, not can_grow_tail, can_grow_tail), has_cur, is_k or dval >= 100))
            i = j
            continue

        # 3. English number words
        en_val, en_end, en_extensible = _parse_english_compound(norm, i)
        if en_val is not None:
            can_grow_tail = en_extensible and en_end == n and not _raw_has_terminal_punct(tokens[en_end - 1])
            out.append((NumberRead(en_val, i, en_end, not can_grow_tail, can_grow_tail), False, en_val >= 100))
            i = en_end
            continue

        # 4. Hindi number words
        hi_val, hi_end, hi_extensible = _parse_hindi_number(norm, i, hi)
        if hi_val is not None:
            can_grow_tail = hi_extensible and hi_end == n and not _raw_has_terminal_punct(tokens[hi_end - 1])
            out.append((NumberRead(hi_val, i, hi_end, not can_grow_tail, can_grow_tail), False, hi_val >= 100))
            i = hi_end
            continue

        i += 1

    return out


def read_numbers(tokens: Sequence[str]) -> List[NumberRead]:
    """Parse all numbers and number-word phrases from tokens in order."""
    return [nr for nr, _, _ in _scan_numbers(tokens)]


def _match_prefix_budget(
    norm: Sequence[str], num_start: int, prefix_hi: Dict[Tuple[str, ...], str]
) -> Tuple[Optional[str], int]:
    """Find a budget marker phrase immediately before num_start (skipping bridge tokens)."""
    idx = num_start
    while idx > 0 and norm[idx - 1] in _PREFIX_BRIDGE_TOKENS:
        idx -= 1
    all_prefixes = dict(_PREFIX_BUDGET_PHRASES)
    all_prefixes.update(prefix_hi)
    for length in (3, 2, 1):
        if idx >= length:
            span = tuple(norm[idx - length : idx])
            if span in all_prefixes:
                return all_prefixes[span], idx - length
    return None, num_start


def _match_suffix_budget(
    norm: Sequence[str], num_end: int, suffix_hi: Dict[Tuple[str, ...], str]
) -> Tuple[Optional[str], int]:
    """Find a budget marker phrase immediately after num_end."""
    n = len(norm)
    idx = num_end
    if idx < n and norm[idx] in ("rupees", "rs", "inr"):
        idx += 1
    all_suffixes = dict(_SUFFIX_BUDGET_PHRASES)
    all_suffixes.update(suffix_hi)
    for length in (3, 2, 1):
        if idx + length <= n:
            span = tuple(norm[idx : idx + length])
            if span in all_suffixes:
                return all_suffixes[span], idx + length
    return None, num_end


def _is_no_dot_token(raw_token: str) -> bool:
    return raw_token.strip().lower().rstrip(",;!?") == "no."


def _is_adjacent_size_number(
    tokens: Sequence[str], norm: Sequence[str], start: int, end: int, value: int, category: Optional[str]
) -> bool:
    """Return True if a small number span sits next to a size cue and looks like a size."""
    if value >= 100:
        return False
    has_before = (
        any(
            start >= len(cue) and tuple(norm[start - len(cue) : start]) == cue
            for cue in _SIZE_CUES_BEFORE
        )
        or (start > 0 and _is_no_dot_token(tokens[start - 1]))
    )
    has_after = end < len(norm) and (
        norm[end] in _SIZE_CUES_AFTER or _is_no_dot_token(tokens[end])
    )
    if not (has_before or has_after):
        return False
    if category is None:
        return True
    by_cat, _ = _load_catalogue_sizes()
    return str(value) in by_cat.get(category.lower(), frozenset())


def read_budgets(tokens: Sequence[str], category: Optional[str] = None) -> List[Budget]:
    """Parse budget constraints (max/approx/weak/min) from tokens in order."""
    norm = normalize_tokens(tokens)
    hi = _load_hindi_data()
    scanned = _scan_numbers(tokens)
    budgets: List[Budget] = []

    for nr, has_cur, is_scaled in scanned:
        if _is_adjacent_size_number(tokens, norm, nr.start, nr.end, nr.value, category):
            continue

        pre_kind, b_start = _match_prefix_budget(norm, nr.start, hi.prefix_markers)
        suf_kind, b_end = _match_suffix_budget(norm, nr.end, hi.suffix_markers)

        if pre_kind is None and suf_kind is None:
            continue

        if pre_kind is not None and pre_kind != "weak":
            kind = pre_kind
        elif suf_kind is not None:
            kind = suf_kind
            b_start = nr.start
        elif pre_kind is not None:
            kind = pre_kind
        else:
            kind = "max"
        # "for" (weak) requires a plausible rupee amount (>= 100) or currency marker.
        if kind == "weak" and not has_cur and not is_scaled and nr.value < 100:
            continue

        budgets.append(
            Budget(
                kind=kind,
                value=nr.value,
                complete=nr.complete,
                can_grow=nr.can_grow,
                start=b_start,
                end=b_end,
            )
        )
    return budgets


def _validate_size(
    val: str,
    category: Optional[str],
    base_conf: str,
) -> Optional[str]:
    """Return adjusted confidence if val is valid for category (or all_sizes), else None."""
    by_cat, all_sizes = _load_catalogue_sizes()
    if category is not None:
        valid = by_cat.get(category.lower(), frozenset())
        if val not in valid:
            return None
        return base_conf
    if val not in all_sizes:
        return None
    return "low"


def _match_cue_before(tokens: Sequence[str], norm: Sequence[str], i: int) -> Optional[int]:
    """If a before-cue precedes index i, return its start index, else None."""
    for cue in _SIZE_CUES_BEFORE:
        clen = len(cue)
        if i >= clen and tuple(norm[i - clen : i]) == cue:
            return i - clen
    if i > 0 and _is_no_dot_token(tokens[i - 1]):
        return i - 1
    return None


def _match_cue_after(tokens: Sequence[str], norm: Sequence[str], j: int) -> Tuple[Optional[str], int]:
    """If an after-cue follows index j, return (cue_token, new_end), else (None, j)."""
    if j < len(norm) and (norm[j] in _SIZE_CUES_AFTER or _is_no_dot_token(tokens[j])):
        return norm[j], j + 1
    return None, j


def read_sizes(tokens: Sequence[str], category: Optional[str] = None) -> List[SizeRead]:
    """Parse size mentions (with or without cues) and validate against catalogue sizes."""
    norm = normalize_tokens(tokens)
    hi = _load_hindi_data()
    n = len(norm)
    reads: List[SizeRead] = []

    # Pre-index numeric reads so spoken/digit numbers (e.g. "thirty two", "9") work uniformly.
    num_by_start: Dict[int, NumberRead] = {nr.start: nr for nr in read_numbers(tokens)}
    max_spoken_len = max(len(k) for k in _SPOKEN_APPAREL_PHRASES)

    i = 0
    while i < n:
        tok = norm[i]
        if not tok:
            i += 1
            continue

        # 1. Apparel size phrases ("extra large", "double xl", "XS", "small", "M", etc.)
        matched_val: Optional[str] = None
        matched_end = i
        matched_span: Tuple[str, ...] = ()
        for length in range(min(max_spoken_len, n - i), 0, -1):
            span = tuple(norm[i : i + length])
            if span in _SPOKEN_APPAREL_PHRASES:
                matched_val = _SPOKEN_APPAREL_PHRASES[span]
                matched_end = i + length
                matched_span = span
                break

        if matched_val is not None:
            cue_start = _match_cue_before(tokens, norm, i)
            after_cue, final_end = _match_cue_after(tokens, norm, matched_end)
            cue_present = cue_start is not None or after_cue is not None
            span_start = cue_start if cue_start is not None else i

            is_single_letter = len(matched_span) == 1 and matched_span[0] in _BARE_SINGLE_LETTER_SIZES
            if is_single_letter and not cue_present:
                base_conf = "low"
            else:
                base_conf = "high"

            conf = _validate_size(matched_val, category, base_conf)
            if conf is not None:
                reads.append(
                    SizeRead(
                        value=matched_val,
                        start=span_start,
                        end=final_end,
                        complete=True,
                        confidence=conf,
                        cue_present=cue_present,
                    )
                )
            i = final_end
            continue

        # 2. Incomplete trailing "double" / "extra" / "x" before a size word
        if i == n - 1 and tok in _PENDING_SIZE_PREFIX_WORDS:
            cue_start = _match_cue_before(tokens, norm, i)
            cue_present = cue_start is not None
            span_start = cue_start if cue_start is not None else i
            cand = _PENDING_SIZE_PREFIX_WORDS[tok]
            conf = _validate_size(cand, category, "low")
            if conf is not None:
                reads.append(
                    SizeRead(
                        value=cand,
                        start=span_start,
                        end=n,
                        complete=False,
                        confidence="low",
                        cue_present=cue_present,
                        can_grow=True,
                    )
                )
            i += 1
            continue

        # 3. Numeric sizes (require a before or after cue)
        nr = num_by_start.get(i)
        if nr is not None and nr.value < 100:
            cue_start = _match_cue_before(tokens, norm, nr.start)
            after_cue, final_end = _match_cue_after(tokens, norm, nr.end)
            cue_present = cue_start is not None or after_cue is not None
            if cue_present:
                span_start = cue_start if cue_start is not None else nr.start
                base_conf = "high"
                tail_tok = norm[nr.end - 1]
                tens_can_grow = nr.end == n and tail_tok in _GROWABLE_SIZE_TENS
                if tens_can_grow:
                    by_cat, _ = _load_catalogue_sizes()
                    allows_waist = category is None or any(
                        s.isdigit() and 20 <= int(s) <= 39
                        for s in by_cat.get(category.lower(), frozenset())
                    )
                    if allows_waist:
                        reads.append(
                            SizeRead(
                                value=str(nr.value),
                                start=span_start,
                                end=final_end,
                                complete=False,
                                confidence="low",
                                cue_present=True,
                                can_grow=True,
                            )
                        )
                        i = final_end
                        continue

                conf = _validate_size(str(nr.value), category, base_conf)
                if conf is not None:
                    reads.append(
                        SizeRead(
                            value=str(nr.value),
                            start=span_start,
                            end=final_end,
                            complete=True,
                            confidence=conf,
                            cue_present=True,
                            can_grow=False,
                        )
                    )
                i = final_end
                continue

        # 4. Hindi number words for sizes (valid ONLY when adjacent to a size cue)
        if tok in hi.units and hi.units[tok] < 100:
            cue_start = _match_cue_before(tokens, norm, i)
            after_cue, final_end = _match_cue_after(tokens, norm, i + 1)
            if cue_start is not None or after_cue is not None:
                span_start = cue_start if cue_start is not None else i
                val_str = str(hi.units[tok])
                conf = _validate_size(val_str, category, "high")
                if conf is not None:
                    reads.append(
                        SizeRead(
                            value=val_str,
                            start=span_start,
                            end=final_end,
                            complete=True,
                            confidence=conf,
                            cue_present=True,
                            can_grow=False,
                        )
                    )
                i = final_end
                continue

        i += 1

    return reads
