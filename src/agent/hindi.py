"""Hindi-English (Hinglish) filler and late-constraint definitions."""
from typing import FrozenSet, Sequence

from agent.vocab import normalize_tokens

FILLERS_HI: FrozenSet[str] = frozenset({
    "chahiye", "milega", "milegi", "hai", "hain", "dikhao", "dikhaiye",
    "dikha", "do", "dena", "dijiye", "mujhe", "mere", "liye", "kya",
    "aapke", "paas", "ek", "koi", "achha", "accha", "wala", "wali",
    "ka", "ki", "ke", "ko", "se", "me", "mein", "ya", "aur", "bhi",
    "bas", "sirf", "please", "thanks",
})

LATE_CONSTRAINT_CONNECTORS_HI: FrozenSet[str] = frozenset({"aur", "bhi"})


def is_hindi_filler(token: str) -> bool:
    """Return True if normalized token is a Hinglish conversational filler."""
    return token in FILLERS_HI


def has_late_constraint_connector(tokens: Sequence[str]) -> bool:
    """Return True if tokens contain a Hinglish late-constraint connector ('aur', 'bhi')."""
    return any(t in LATE_CONSTRAINT_CONNECTORS_HI for t in normalize_tokens(tokens))
