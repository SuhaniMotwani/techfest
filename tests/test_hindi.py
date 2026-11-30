"""Unit tests for Hinglish (Roman script) support (invented examples only)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.config import Settings  # noqa: E402
from agent.extractor import Extractor, extract, hard_filters  # noqa: E402
from agent.hindi import FILLERS_HI, has_late_constraint_connector  # noqa: E402
from agent.numwords import read_budgets, read_numbers, read_sizes  # noqa: E402
from agent.policy import decide  # noqa: E402
from agent.vocab import scan  # noqa: E402


class TestHindi(unittest.TestCase):
    def test_colour_variants_and_confidence(self) -> None:
        high_cases = [
            ("kaala", "black"), ("kala", "black"), ("kaalaa", "black"),
            ("kaale", "black"), ("kali", "black"),
            ("safed", "white"), ("safaid", "white"),
            ("laal", "red"), ("lal", "red"),
            ("neela", "blue"), ("nila", "blue"), ("neele", "blue"),
            ("hara", "green"), ("haraa", "green"), ("hare", "green"),
            ("peela", "yellow"), ("pila", "yellow"),
            ("gulabi", "pink"), ("gulaabi", "pink"),
            ("bhura", "brown"), ("bhoora", "brown"),
            ("sunehri", "gold"),
            ("chandi", "silver"), ("chaandi", "silver"),
        ]
        for tok, expected in high_cases:
            st = extract([tok, "wala", "cap"])
            self.assertEqual(st.colour.value, expected, f"failed on {tok}")
            self.assertEqual(st.colour.confidence, "high", f"failed conf on {tok}")

        for tok, expected in (("sleti", "grey"), ("dhusar", "grey"), ("badami", "brown")):
            st = extract([tok, "cap"])
            self.assertEqual(st.colour.value, expected)
            self.assertEqual(st.colour.confidence, "low")
            self.assertNotIn("colour", hard_filters(st))

    def test_categories_and_unmapped_hindi_items(self) -> None:
        for tok in ("joote", "jootey", "jootein", "joota"):
            ms = scan([tok])
            self.assertEqual(len(ms), 1)
            self.assertEqual(ms[0].value_or_candidates, frozenset({"running shoes", "sneakers"}))
            self.assertEqual(ms[0].confidence, "low")
            self.assertTrue(ms[0].is_set)

        self.assertEqual(scan(["topi"])[0].value_or_candidates, "caps")
        self.assertEqual(scan(["ghadi"])[0].value_or_candidates, "watches")
        self.assertEqual(scan(["ghadiyan"])[0].value_or_candidates, "watches")
        self.assertEqual(scan(["kameez"])[0].value_or_candidates, "kurtas")
        self.assertEqual(scan(["kameez"])[0].confidence, "low")
        self.assertEqual(scan(["thaila"])[0].value_or_candidates, "backpacks")
        self.assertEqual(scan(["thaila"])[0].confidence, "low")

        for unmapped in (["lehenga"], ["dupatta"], ["salwar"], ["mojari"]):
            self.assertEqual(scan(unmapped), [])

    def test_hindi_numbers_and_ambiguity_guards(self) -> None:
        for tokens, expected in (
            (["pandrah", "sau"], 1500),
            (["saadhe", "teen", "hazaar"], 3500),
            (["dedh", "hazaar"], 1500),
            (["dhai", "hazaar"], 2500),
            (["teen", "hazaar", "paanch", "sau"], 3500),
            (["do", "hazaar"], 2000),
            (["pachaas", "sau"], 5000),
        ):
            reads = read_numbers(tokens)
            self.assertEqual(len(reads), 1, f"failed on {tokens}: {reads}")
            self.assertEqual(reads[0].value, expected, f"failed on {tokens}")

        # Ambiguous standalone Hindi/English words must NEVER read as numbers
        for non_num in (
            ["do", "you", "have", "caps"],
            ["dikha", "do"],
            ["ek", "cap"],
            ["teen", "caps"],
            ["do"],
        ):
            self.assertEqual(read_numbers(non_num), [], f"false number on {non_num}")

    def test_hindi_budget_suffix_and_prefix_markers(self) -> None:
        cases = [
            (["2000", "tak"], "max", 2000),
            (["pandrah", "sau", "se", "kam"], "max", 1500),
            (["teen", "hazaar", "ke", "andar"], "max", 3000),
            (["2500", "se", "neeche"], "max", 2500),
            (["3000", "tak", "ka"], "max", 3000),
            (["1500", "se", "zyada", "nahi"], "max", 1500),
            (["2000", "ya", "usse", "kam"], "max", 2000),
            (["2000", "se", "zyada"], "min", 2000),
            (["kharcha", "2000"], "weak", 2000),
        ]
        for tokens, kind, val in cases:
            bs = read_budgets(tokens)
            self.assertEqual(len(bs), 1, f"failed on {tokens}: {bs}")
            self.assertEqual(bs[0].kind, kind)
            self.assertEqual(bs[0].value, val)

    def test_hindi_size_cues_and_numbers(self) -> None:
        for tokens, expected in (
            (["das", "number"], "10"),
            (["naap", "aath"], "8"),
            (["no.", "9"], "9"),
            (["size", "nau"], "9"),
            (["chhe", "number"], "6"),
            (["saat", "uk"], "7"),
            (["gyarah", "size"], "11"),
        ):
            sz = read_sizes(tokens, category="sneakers")
            self.assertEqual(len(sz), 1, f"failed on {tokens}: {sz}")
            self.assertEqual(sz[0].value, expected)
            self.assertEqual(sz[0].confidence, "high")

        # Bare Hindi size numbers without a cue must produce NO size read
        self.assertEqual(read_sizes(["das", "aath", "nau"], category="sneakers"), [])

    def test_fillers_and_stability(self) -> None:
        filler_tokens = [
            "mujhe", "mere", "liye", "kya", "aapke", "paas", "ek", "koi",
            "achha", "accha", "wala", "wali", "ka", "ki", "ke", "ko",
            "se", "me", "mein", "aur", "bhi", "bas", "sirf", "dikhao",
            "dikhaiye", "dikha", "do", "dena", "dijiye", "chahiye",
            "please", "milega", "milegi", "hai", "hain", "thanks",
        ]
        st = extract(filler_tokens)
        self.assertEqual(hard_filters(st), {})
        self.assertFalse(st.any_pending)
        self.assertFalse(st.any_conflict)
        self.assertFalse(st.marker_open)
        self.assertTrue(all(f in FILLERS_HI for f in ("chahiye", "milega", "dikhao", "wala", "aur", "bhi")))

    def test_hindi_corrections_and_late_constraints(self) -> None:
        for marker in ("nahi", "matlab", "ruko", "galti", "arre", "ya phir", "nahi nahi"):
            tokens = ["kaala", marker.split()[0]] + marker.split()[1:] + ["neela", "topi"]
            st = extract(tokens)
            self.assertEqual(st.colour.value, "blue", f"failed on marker {marker!r}")
            self.assertTrue(st.colour.corrected, f"expected corrected=True on {marker!r}")
            self.assertFalse(st.colour.conflict)

        # "aur" and "bhi" mark late constraint, not correction
        late = ["kaala", "Urbanyx", "jacket", "aur", "bhi", "M", "size"]
        self.assertTrue(has_late_constraint_connector(late))
        st_late = extract(late)
        self.assertFalse(st_late.colour.corrected)
        self.assertFalse(st_late.any_conflict)
        self.assertEqual(
            hard_filters(st_late),
            {"colour": "black", "brand": "Urbanyx", "category": "jackets", "size": "M"},
        )

    def test_word_by_word_trace_pending_saadhe_never_commits(self) -> None:
        settings = Settings(min_fields=4, stable_words=1, stable_words_punct=2)
        ext = Extractor()
        row = [{
            "product_id": "P9901",
            "category": "jackets",
            "colour": "black",
            "size": "M",
            "brand": "Urbanyx",
            "price": 3000,
        }]

        # Feed 4 fields first (unstable at t=4), then immediately start "saadhe teen hazaar tak"
        words = ["kaala", "Urbanyx", "jacket", "M", "size", "budget", "saadhe", "teen", "hazaar", "tak", "chahiye"]
        decisions = []
        for t, w in enumerate(words, 1):
            st = ext.push(w)
            d = decide(st, t, row, settings)
            decisions.append((w, st.max_price.pending, st.any_pending, d.commit, d.reason))

        # While "budget", "saadhe", "saadhe teen" are pending, policy must NOT commit
        by_word = {w: (mp_pend, any_pend, com, rsn) for w, mp_pend, any_pend, com, rsn in decisions}
        self.assertTrue(by_word["saadhe"][0])
        self.assertFalse(by_word["saadhe"][2])
        self.assertEqual(by_word["saadhe"][3], "pending")

        self.assertTrue(by_word["teen"][0])
        self.assertFalse(by_word["teen"][2])
        self.assertEqual(by_word["teen"][3], "pending")

        # Once "hazaar" arrives, 3500 is complete (last_changed=9), stable at "tak" or "chahiye"
        self.assertFalse(by_word["hazaar"][0])
        self.assertTrue(by_word["tak"][2] or by_word["chahiye"][2])


if __name__ == "__main__":
    unittest.main()
