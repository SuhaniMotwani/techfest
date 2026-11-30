"""Unit tests for agent.numwords (invented examples only)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.numwords import (  # noqa: E402
    Budget,
    NumberRead,
    SizeRead,
    read_budgets,
    read_numbers,
    read_sizes,
)


class TestNumwords(unittest.TestCase):
    def test_all_english_number_formats(self) -> None:
        cases = [
            (["4000"], 4000),
            (["4,000"], 4000),
            (["2,000,"], 2000),
            (["₹4000"], 4000),
            (["rs", "4000"], 4000),
            (["Rs.4000"], 4000),
            (["rs4000"], 4000),
            (["4k"], 4000),
            (["1.1k"], 1100),
            (["0.8k"], 800),
            (["4", "k"], 4000),
            (["0.8", "k"], 800),
            (["one", "thousand"], 1000),
            (["two", "thousand", "five", "hundred"], 2500),
            (["twenty", "five", "hundred"], 2500),
            (["forty", "five", "hundred"], 4500),
            (["a", "thousand"], 1000),
            (["1", "thousand"], 1000),
            (["2", "thousand"], 2000),
            (["fifteen", "hundred"], 1500),
            (["under", "2", "thousand", "500"], 2500),
            (["nine"], 9),
            (["eleven"], 11),
            (["thirty", "two"], 32),
        ]
        for tokens, expected in cases:
            reads = read_numbers(tokens)
            self.assertEqual(len(reads), 1, f"failed on {tokens}: {reads}")
            self.assertEqual(reads[0].value, expected, f"failed on {tokens}")

    def test_hindi_numbers_and_zero_point_eight_guard(self) -> None:
        # Never turn "0.8" alone (before "k") into 0
        self.assertEqual(read_numbers(["under", "0.8"]), [])
        self.assertEqual(read_budgets(["under", "0.8"]), [])

        for tokens, expected in (
            (["saadhe", "teen", "hazaar"], 3500),
            (["dedh", "hazaar"], 1500),
            (["dhai", "hazaar"], 2500),
            (["do", "hazaar"], 2000),
            (["teen", "hazaar"], 3000),
            (["paanch", "hazaar"], 5000),
            (["hazaar"], 1000),
            (["sau"], 100),
        ):
            reads = read_numbers(tokens)
            self.assertEqual(len(reads), 1, f"failed on {tokens}: {reads}")
            self.assertEqual(reads[0].value, expected, f"failed on {tokens}")

    def test_incomplete_can_grow_and_comma_completeness(self) -> None:
        for tail_tokens, expected in (
            (["under", "two"], 2),
            (["under", "four"], 4),
            (["under", "twenty"], 20),
            (["under", "1"], 1),
            (["under", "two", "thousand"], 2000),
            (["under", "2", "thousand"], 2000),
            (["under", "two", "thousand", "five"], 2005),
            (["under", "2", "thousand", "five"], 2005),
        ):
            reads = read_numbers(tail_tokens)
            self.assertEqual(len(reads), 1)
            self.assertEqual(reads[0].value, expected)
            self.assertFalse(reads[0].complete, f"expected complete=False on {tail_tokens}")
            self.assertTrue(reads[0].can_grow, f"expected can_grow=True on {tail_tokens}")

        # Once another word follows or a comma-grouped/k-scaled token is complete:
        for done_tokens in (
            ["under", "two", "thousand", "please"],
            ["budget", "2,000,"],
            ["max", "1500."],
            ["under", "0.8k"],
            ["under", "2", "thousand", "500"],
        ):
            reads = read_numbers(done_tokens)
            self.assertEqual(len(reads), 1)
            self.assertTrue(reads[0].complete, f"expected complete=True on {done_tokens}")
            self.assertFalse(reads[0].can_grow, f"expected can_grow=False on {done_tokens}")

    def test_budget_markers_and_non_budgets(self) -> None:
        prefix_cases = [
            (["under", "1.1k"], "max", 1100),
            (["below", "Rs.", "3000"], "max", 3000),
            (["less", "than", "2,000"], "max", 2000),
            (["within", "₹1500"], "max", 1500),
            (["up", "to", "1500."], "max", 1500),
            (["upto", "2500"], "max", 2500),
            (["max", "1500"], "max", 1500),
            (["maximum", "3500"], "max", 3500),
            (["at", "most", "4000"], "max", 4000),
            (["no", "more", "than", "forty", "five", "hundred"], "max", 4500),
            (["not", "more", "than", "2,000,"], "max", 2000),
            (["budget", "one", "thousand"], "max", 1000),
            (["around", "2000"], "approx", 2000),
            (["about", "1500"], "approx", 1500),
            (["approximately", "3000"], "approx", 3000),
            (["for", "2500"], "weak", 2500),
            (["over", "2000"], "min", 2000),
            (["above", "3000"], "min", 3000),
            (["more", "than", "1500"], "min", 1500),
            (["2000", "or", "less"], "max", 2000),
            (["2000", "or", "below"], "max", 2000),
            (["2000", "max"], "max", 2000),
            (["2000", "tops"], "max", 2000),
            (["2000", "tak"], "max", 2000),
            (["saadhe", "teen", "hazaar", "tak"], "max", 3500),
        ]
        for tokens, kind, val in prefix_cases:
            bs = read_budgets(tokens)
            self.assertEqual(len(bs), 1, f"failed on {tokens}: {bs}")
            self.assertEqual(bs[0].kind, kind, f"failed kind on {tokens}")
            self.assertEqual(bs[0].value, val, f"failed value on {tokens}")

        # "only" is NOT a budget marker; bare >=100, size numbers, and model numbers are NOT budgets.
        for non_budget in (
            ["2000", "only"],
            ["3500"],
            ["size", "8", "jacket"],
            ["Pacevo", "5", "shoes"],
            ["for", "2", "days"],
        ):
            self.assertEqual(read_budgets(non_budget, category="running shoes"), [], f"false budget on {non_budget}")

    def test_sizes_cues_spoken_and_validation(self) -> None:
        # Both cue orders
        s1 = read_sizes(["size", "8", "UK,"], category="running shoes")
        s2 = read_sizes(["8", "UK"], category="running shoes")
        self.assertEqual(len(s1), 1)
        self.assertEqual(len(s2), 1)
        self.assertEqual(s1[0].value, "8")
        self.assertEqual(s2[0].value, "8")
        self.assertTrue(s1[0].cue_present)
        self.assertTrue(s2[0].cue_present)

        self.assertEqual(read_sizes(["M", "size"], category="shirts")[0].confidence, "high")
        self.assertEqual(read_sizes(["sz", "L"], category="shirts")[0].value, "L")
        self.assertEqual(read_sizes(["in", "size", "nine"], category="sandals")[0].value, "9")
        self.assertEqual(read_sizes(["waist", "thirty", "two"], category="jeans")[0].value, "32")
        self.assertEqual(read_sizes(["30", "waist"], category="jeans")[0].value, "30")

        num_cue = read_sizes(["9", "number"], category="sneakers")
        self.assertEqual(len(num_cue), 1)
        self.assertEqual(num_cue[0].value, "9")
        self.assertTrue(num_cue[0].cue_present)
        self.assertEqual(num_cue[0].confidence, "high")
        self.assertEqual(read_sizes(["9", "number"], category=None)[0].confidence, "low")

        # Spoken apparel mappings
        for tokens, expected in (
            (["small"], "S"),
            (["medium"], "M"),
            (["large"], "L"),
            (["extra", "large"], "XL"),
            (["x", "large"], "XL"),
            (["xlarge"], "XL"),
            (["extra", "small"], "XS"),
            (["double", "xl"], "XXL"),
            (["double", "extra", "large"], "XXL"),
            (["xx", "large"], "XXL"),
            (["2xl"], "XXL"),
            (["xxl"], "XXL"),
            (["extra", "extra", "large"], "XXL"),
        ):
            res = read_sizes(tokens, category="hoodies")
            self.assertEqual(len(res), 1, f"failed on {tokens}")
            self.assertEqual(res[0].value, expected, f"failed on {tokens}")
            self.assertTrue(res[0].complete)

        # Bare XS/XL/XXL high vs bare M low without cue
        self.assertEqual(read_sizes(["XS"], category="dresses")[0].confidence, "high")
        self.assertEqual(read_sizes(["XL"], category="dresses")[0].confidence, "high")
        self.assertEqual(read_sizes(["XXL"], category="shirts")[0].confidence, "high")
        bare_m = read_sizes(["M"], category="shirts")[0]
        self.assertEqual(bare_m.confidence, "low")
        self.assertFalse(bare_m.cue_present)

        # Category validation & unknown category lower confidence
        self.assertEqual(read_sizes(["size", "40"], category="sneakers"), [])
        self.assertEqual(read_sizes(["size", "M"], category="backpacks"), [])
        unknown_cat = read_sizes(["size", "9"], category=None)
        self.assertEqual(len(unknown_cat), 1)
        self.assertEqual(unknown_cat[0].confidence, "low")

        # Pending "double" / "extra" / "x" and growable waist tens "twenty" / "thirty"
        for tok in ("double", "extra", "x"):
            pend = read_sizes(["jacket", tok], category="jackets")
            self.assertEqual(len(pend), 1)
            self.assertFalse(pend[0].complete)
            self.assertTrue(pend[0].can_grow, f"expected can_grow=True for {tok}")

        for tens in ("twenty", "thirty"):
            pend = read_sizes(["waist", tens], category="jeans")
            self.assertEqual(len(pend), 1)
            self.assertFalse(pend[0].complete)
            self.assertTrue(pend[0].can_grow, f"expected can_grow=True for {tens}")

        # Complete digit sizes and complete spoken number words NEVER set can_grow=True
        for done_tokens, cat in (
            (["size", "9"], "running shoes"),
            (["size", "nine"], "running shoes"),
            (["waist", "28"], "jeans"),
            (["waist", "30"], "jeans"),
            (["waist", "thirty", "two"], "jeans"),
            (["jacket", "XL"], "jackets"),
        ):
            done = read_sizes(done_tokens, category=cat)
            self.assertEqual(len(done), 1, f"failed on {done_tokens}")
            self.assertTrue(done[0].complete)
            self.assertFalse(done[0].can_grow, f"expected can_grow=False for {done_tokens}")

    def test_two_size_reads_in_order(self) -> None:
        r1 = read_sizes(["size", "M,", "oops,", "XS"], category="shirts")
        self.assertEqual([s.value for s in r1], ["M", "XS"])

        r2 = read_sizes(["size", "8", "UK,", "sorry,", "size", "7"], category="sandals")
        self.assertEqual([s.value for s in r2], ["8", "7"])

    def test_slash_dash_compound_hundred_size_tail_and_weak_prefix_suffix(self) -> None:
        # Indian rupee "/-" notation
        bs_rs = read_budgets(["below", "Rs.", "2,000/-,"])
        self.assertEqual(len(bs_rs), 1)
        self.assertEqual((bs_rs[0].kind, bs_rs[0].value), ("max", 2000))

        # Digit "<N> thousand <M> hundred" and "<M> sau"
        self.assertEqual(read_numbers(["1", "thousand", "5", "hundred"])[0].value, 1500)
        self.assertEqual(read_numbers(["do", "hazaar", "5", "sau"])[0].value, 2500)
        bs_comp = read_budgets(["1", "thousand", "5", "hundred", "or", "less,"])
        self.assertEqual(len(bs_comp), 1)
        self.assertEqual((bs_comp[0].kind, bs_comp[0].value), ("max", 1500))

        # Adjacent size cue must not be swallowed into "thousand"
        toks = ["not", "more", "than", "three", "thousand", "10", "UK", "sandals"]
        self.assertEqual([b.value for b in read_budgets(toks, category="sandals")], [3000])
        self.assertEqual([s.value for s in read_sizes(toks, category="sandals")], ["10"])

        # Explicit suffix constraint overrides weak "for" prefix
        bs_for = read_budgets(["looking", "for", "Rs", "800", "or", "less"])
        self.assertEqual(len(bs_for), 1)
        self.assertEqual((bs_for[0].kind, bs_for[0].value), ("max", 800))


if __name__ == "__main__":
    unittest.main()
