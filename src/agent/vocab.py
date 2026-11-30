"""Catalogue-derived vocabularies and token-level mention scanner."""
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple, Union

from agent.data import load_rows

ALIASES_PATH = Path(__file__).resolve().parent / "data" / "aliases.json"
ALIASES_HI_PATH = Path(__file__).resolve().parent / "data" / "aliases_hi.json"

_EDGE_PUNCT = ".,!?;:\"'()[]{}<>…“”‘’/-"
_INVARIANT_S_WORDS = frozenset({
    "xs", "jeans", "shorts", "pants", "trousers", "chinos", "joggers",
    "sneakers", "sandals", "headphones", "sunglasses", "glasses", "socks",
    "lowers", "runners", "kicks", "canvas", "less", "yes", "plus", "thus",
    "this", "his", "as", "is", "us", "vs", "rs",
})
_NON_COLOUR_PHRASES: FrozenSet[Tuple[str, ...]] = frozenset({
    ("white", "noise"),
    ("black", "tie"),
    ("black", "friday"),
    ("gold", "medal"),
    ("green", "tea"),
    ("silver", "lining"),
    ("spray", "tan"),
    ("fake", "tan"),
})
_PENDING_SIZE_PHRASES: Dict[Tuple[str, ...], str] = {
    ("double", "xl"): "XXL",
    ("extra", "large"): "XL",
    ("extra", "small"): "XS",
}
_COMMON_ENGLISH_WORDS = frozenset({
    "about", "above", "actually", "after", "almost", "already", "always",
    "another", "around", "asking", "because", "before", "being", "below",
    "black", "brand", "brands", "bright", "brown", "budget", "buying",
    "casual", "change", "cheap", "cheaper", "cheapest", "clean", "collar",
    "college", "color", "colour", "comes", "cotton", "could", "daily",
    "denim", "doing", "double", "dress", "eight", "either", "ethnic",
    "every", "extra", "father", "feels", "fifty", "finds", "first",
    "fitted", "flashy", "formal", "forty", "fresh", "getting", "girls",
    "gives", "going", "great", "green", "having", "heavy", "hello",
    "hooded", "house", "however", "hundred", "instead", "items", "jeans",
    "keeps", "kurta", "laptop", "large", "latest", "leather", "length",
    "light", "likes", "linen", "looking", "looks", "loose", "loves",
    "lower", "makes", "maroon", "maybe", "meant", "medium", "modern",
    "money", "month", "mother", "needs", "neither", "never", "newer",
    "ninety", "nothing", "offer", "office", "older", "olive", "order",
    "other", "pairs", "party", "piece", "place", "plain", "please",
    "pocket", "pockets", "prefer", "price", "prices", "print", "printed",
    "product", "products", "quite", "rather", "really", "right", "running",
    "sales", "school", "seems", "seven", "seventy", "shirt", "shirts",
    "shoes", "short", "shorts", "should", "shows", "simple", "since",
    "sister", "sixty", "sizes", "sleeve", "sleeves", "small", "smart",
    "solid", "someone", "something", "sorry", "sports", "stand", "start",
    "still", "store", "striped", "style", "styles", "suede", "summer",
    "super", "takes", "thank", "thanks", "their", "there", "these",
    "those", "though", "thousand", "three", "today", "track", "trail",
    "train", "travel", "trend", "truly", "trying", "under", "until",
    "using", "value", "wanted", "wanting", "wants", "watch", "water",
    "wearing", "wedding", "where", "which", "while", "white", "winter",
    "within", "woman", "women", "world", "would", "wrong", "yellow",
    "zipper",
    "aapke", "accha", "achha", "aur", "bas", "bhi", "chahiye", "dena",
    "dijiye", "dikha", "dikhaiye", "dikhao", "hain", "koi", "liye",
    "mein", "mere", "milega", "milegi", "mujhe", "paas", "sirf", "wala", "wali",
})
_HARD_FIELDS = frozenset({"category", "colour", "brand"})


@dataclass(frozen=True)
class Mention:
    """A single catalogue-vocabulary or alias match in a token sequence."""

    field: str
    value_or_candidates: Union[str, FrozenSet[str]]
    start: int
    end: int
    confidence: str
    pending: bool = False

    @property
    def is_set(self) -> bool:
        """True when this mention represents an ambiguous candidate set."""
        return isinstance(self.value_or_candidates, (set, frozenset))


@dataclass(frozen=True)
class _PhraseEntry:
    field: str
    value: Union[str, FrozenSet[str]]
    confidence: str


def normalize_token(token: str) -> str:
    """Lowercase and strip outer punctuation while keeping inner hyphens/numbers."""
    norm = token.strip().lower().strip(_EDGE_PUNCT)
    if norm in ("tshirt", "tshirts"):
        return "t-shirt"
    return norm


def normalize_tokens(tokens: Sequence[str]) -> List[str]:
    """Normalize a sequence of raw tokens."""
    return [normalize_token(t) for t in tokens]


def _singularize(word: str) -> str:
    """Return a conservative singular form of an English retail word."""
    if len(word) <= 3 or word in _INVARIANT_S_WORDS:
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "xes", "sses", "zes")) and len(word) > 4:
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _pluralize(word: str) -> str:
    """Return a conservative plural form for indexing single/last phrase tokens."""
    if len(word) <= 2 or word in _INVARIANT_S_WORDS:
        return word
    if word.endswith("s") and not word.endswith("ss"):
        return word
    if word.endswith("y") and len(word) > 2 and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("ch", "sh", "x", "z", "ss")):
        return word + "es"
    return word + "s"


def _token_forms(word: str) -> Set[str]:
    """Return exact and simple singular/plural variants of a normalized word."""
    forms = {word}
    sing = _singularize(word)
    forms.add(sing)
    forms.add(_pluralize(sing))
    return {f for f in forms if f}


def _edit_distance_le_1(a: str, b: str) -> bool:
    """Return True iff Levenshtein edit distance between a and b is <= 1."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(1 for ca, cb in zip(a, b) if ca != cb) <= 1
    if la > lb:
        a, b = b, a
        la, lb = lb, la
    i = j = edits = 0
    while i < la and j < lb:
        if a[i] == b[j]:
            i += 1
            j += 1
        else:
            edits += 1
            if edits > 1:
                return False
            j += 1
    return True


def hard_filters(mentions: Sequence[Mention]) -> List[Mention]:
    """Return high-confidence, single-value category/colour/brand mentions."""
    return [
        m
        for m in mentions
        if m.field in _HARD_FIELDS and m.confidence == "high" and not m.is_set
    ]


def soft_mentions(mentions: Sequence[Mention]) -> List[Mention]:
    """Return low-confidence or candidate-set mentions (for consistency checks only)."""
    return [m for m in mentions if m.confidence != "high" or m.is_set]


class Vocab:
    """Catalogue-derived vocabulary and phrase matcher."""

    def __init__(
        self,
        aliases_path: Path = ALIASES_PATH,
        aliases_hi_path: Optional[Path] = ALIASES_HI_PATH,
    ) -> None:
        rows = load_rows()
        self.categories: FrozenSet[str] = frozenset(
            r["category"].strip().lower() for r in rows if r["category"]
        )
        self.colours: FrozenSet[str] = frozenset(
            r["colour"].strip().lower() for r in rows if r["colour"]
        )
        brand_map: Dict[str, str] = {}
        for r in rows:
            b = r["brand"].strip()
            if b:
                brand_map[b.lower()] = b
        self.brands: Dict[str, str] = brand_map

        self._phrases: Dict[Tuple[str, ...], _PhraseEntry] = {}
        self._load_catalogue_phrases()
        self._load_aliases(aliases_path)
        if aliases_hi_path is not None:
            self._load_aliases(aliases_hi_path)
        self._max_phrase_len = max((len(k) for k in self._phrases), default=1)
        self._pending_continuations = self._build_pending_continuations()
        self._fuzzy_candidates = self._build_fuzzy_candidates()

    def _add_phrase(self, raw_phrase: str, entry: _PhraseEntry, inflect: bool = True) -> None:
        parts = tuple(normalize_token(p) for p in raw_phrase.split() if normalize_token(p))
        if not parts:
            return
        self._phrases.setdefault(parts, entry)
        if inflect and entry.field == "category":
            for variant in _token_forms(parts[-1]):
                self._phrases.setdefault(parts[:-1] + (variant,), entry)

    def _load_catalogue_phrases(self) -> None:
        for cat in sorted(self.categories):
            self._add_phrase(cat, _PhraseEntry("category", cat, "high"), inflect=True)
        for col in sorted(self.colours):
            self._add_phrase(col, _PhraseEntry("colour", col, "high"), inflect=False)
        for b_low, b_orig in sorted(self.brands.items()):
            self._add_phrase(b_low, _PhraseEntry("brand", b_orig, "high"), inflect=False)

    def _load_aliases(self, aliases_path: Path) -> None:
        if not aliases_path.is_file():
            return
        with open(aliases_path, encoding="utf-8") as fh:
            raw = json.load(fh)

        parsed: List[Tuple[Tuple[str, ...], _PhraseEntry]] = []
        for phrase, spec in raw.items():
            val_raw = spec["value"]
            val: Union[str, FrozenSet[str]] = (
                frozenset(val_raw) if isinstance(val_raw, list) else str(val_raw)
            )
            entry = _PhraseEntry(
                field=str(spec["field"]),
                value=val,
                confidence=str(spec["confidence"]),
            )
            parts = tuple(normalize_token(p) for p in phrase.split() if normalize_token(p))
            if parts:
                parsed.append((parts, entry))

        # Pass 1: register all explicit alias keys before inflections so e.g. "runner"(low)
        # cannot shadow explicit "runners"(high).
        for parts, entry in parsed:
            if parts not in self._phrases:
                self._phrases[parts] = entry

        # Pass 2: add category singular/plural variants where not explicitly defined.
        for parts, entry in parsed:
            if entry.field == "category":
                for variant in _token_forms(parts[-1]):
                    var_key = parts[:-1] + (variant,)
                    if var_key not in self._phrases:
                        self._phrases[var_key] = entry

    def _build_pending_continuations(self) -> Dict[Tuple[str, ...], List[_PhraseEntry]]:
        """Map proper prefixes of multi-word phrases to all longer phrase entries."""
        conts: Dict[Tuple[str, ...], List[_PhraseEntry]] = {}
        for phrase, entry in self._phrases.items():
            if len(phrase) < 2:
                continue
            for k in range(1, len(phrase)):
                prefix = phrase[:k]
                conts.setdefault(prefix, []).append(entry)
        for phrase, size_val in _PENDING_SIZE_PHRASES.items():
            for k in range(1, len(phrase)):
                prefix = phrase[:k]
                conts.setdefault(prefix, []).append(_PhraseEntry("size", size_val, "low"))
        return conts

    def _build_fuzzy_candidates(self) -> List[Tuple[str, _PhraseEntry]]:
        """Collect single-word canonical/alias keys of length >= 5 for typo matching."""
        cands: List[Tuple[str, _PhraseEntry]] = []
        for phrase, entry in self._phrases.items():
            if len(phrase) == 1 and len(phrase[0]) >= 5 and phrase[0].isalpha():
                cands.append((phrase[0], _PhraseEntry(entry.field, entry.value, "low")))
        return cands

    def _is_pending_tail(self, span: Tuple[str, ...], current: Optional[_PhraseEntry]) -> bool:
        """True iff span at end of input prefixes a longer phrase that changes/completes the value."""
        conts = self._pending_continuations.get(span)
        if not conts:
            return False
        if current is None:
            return True
        return any(
            c.field != current.field or c.value != current.value or c.confidence != current.confidence
            for c in conts
        )

    def _pending_entry_for_prefix(self, span: Tuple[str, ...]) -> Optional[_PhraseEntry]:
        conts = self._pending_continuations.get(span)
        if not conts:
            return None
        fields = {c.field for c in conts}
        if len(fields) != 1:
            return None
        field = next(iter(fields))
        vals: Set[str] = set()
        for c in conts:
            if isinstance(c.value, frozenset):
                vals.update(c.value)
            else:
                vals.add(c.value)
        value: Union[str, FrozenSet[str]] = next(iter(vals)) if len(vals) == 1 else frozenset(vals)
        return _PhraseEntry(field=field, value=value, confidence="low")

    def _fuzzy_match(self, token: str) -> Optional[_PhraseEntry]:
        if len(token) < 5 or not token.isalpha() or token in _COMMON_ENGLISH_WORDS:
            return None
        hits: List[_PhraseEntry] = []
        seen_vals: Set[Tuple[str, Union[str, FrozenSet[str]]]] = set()
        for key, entry in self._fuzzy_candidates:
            if abs(len(key) - len(token)) <= 1 and _edit_distance_le_1(token, key):
                sig = (entry.field, entry.value)
                if sig not in seen_vals:
                    seen_vals.add(sig)
                    hits.append(entry)
        if len(hits) == 1:
            return hits[0]
        return None

    def scan(self, tokens: Sequence[str], fuzzy: bool = False) -> List[Mention]:
        """Scan a token sequence and return ordered non-overlapping Mentions."""
        norm = normalize_tokens(tokens)
        n = len(norm)
        mentions: List[Mention] = []
        i = 0
        while i < n:
            if not norm[i]:
                i += 1
                continue

            # Guard against idiomatic non-colour phrases (e.g. "white noise").
            max_span = min(self._max_phrase_len, n - i)
            skip_len = 0
            for length in range(min(2, n - i), 1, -1):
                if tuple(norm[i : i + length]) in _NON_COLOUR_PHRASES:
                    skip_len = length
                    break
            if skip_len:
                i += skip_len
                continue

            matched: Optional[_PhraseEntry] = None
            match_end = i
            for length in range(max_span, 0, -1):
                span = tuple(norm[i : i + length])
                if span in self._phrases:
                    matched = self._phrases[span]
                    match_end = i + length
                    break

            if matched is not None:
                is_tail = match_end == n
                span = tuple(norm[i:match_end])
                pending = is_tail and self._is_pending_tail(span, matched)
                mentions.append(
                    Mention(
                        field=matched.field,
                        value_or_candidates=matched.value,
                        start=i,
                        end=match_end,
                        confidence=matched.confidence,
                        pending=pending,
                    )
                )
                i = match_end
                continue

            # No complete match: check if trailing tokens are an incomplete prefix of a longer phrase.
            tail_span = tuple(norm[i:n])
            if tail_span and self._is_pending_tail(tail_span, None):
                pend_entry = self._pending_entry_for_prefix(tail_span)
                if pend_entry is not None:
                    mentions.append(
                        Mention(
                            field=pend_entry.field,
                            value_or_candidates=pend_entry.value,
                            start=i,
                            end=n,
                            confidence="low",
                            pending=True,
                        )
                    )
                    break

            if fuzzy:
                f_entry = self._fuzzy_match(norm[i])
                if f_entry is not None:
                    mentions.append(
                        Mention(
                            field=f_entry.field,
                            value_or_candidates=f_entry.value,
                            start=i,
                            end=i + 1,
                            confidence="low",
                            pending=False,
                        )
                    )

            i += 1
        return mentions


_default_vocab: Optional[Vocab] = None


def get_vocab() -> Vocab:
    """Return cached default Vocab built from data.load_rows() and aliases.json."""
    global _default_vocab
    if _default_vocab is None:
        _default_vocab = Vocab()
    return _default_vocab


def scan(tokens: Sequence[str], fuzzy: bool = False) -> List[Mention]:
    """Scan tokens using the cached default Vocab."""
    return get_vocab().scan(tokens, fuzzy=fuzzy)
