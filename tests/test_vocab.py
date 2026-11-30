"""Unit tests for agent.vocab (invented examples only)."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.vocab import (  # noqa: E402
    ALIASES_PATH,
    Mention,
    Vocab,
    _pluralize,
    _singularize,
    hard_filters,
    normalize_token,
    scan,
    soft_mentions,
)


class TestVocab(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.vocab = Vocab()
        with open(ALIASES_PATH, encoding="utf-8") as fh:
            cls.aliases = json.load(fh)

    def test_normalize_token_punctuation_and_numbers(self) -> None:
        self.assertEqual(normalize_token("M,"), "m")
        self.assertEqual(normalize_token("UK,"), "uk")
        self.assertEqual(normalize_token("2,000,"), "2,000")
        self.assertEqual(normalize_token("1500."), "1500")
        self.assertEqual(normalize_token("milega?"), "milega")
        self.assertEqual(normalize_token("₹1,250,"), "₹1,250")
        self.assertEqual(normalize_token("0.8k"), "0.8k")
        self.assertEqual(normalize_token("T-Shirt,"), "t-shirt")
        self.assertEqual(normalize_token("tshirt"), "t-shirt")
        self.assertEqual(normalize_token("1,000/-,"), "1,000")
        self.assertEqual(normalize_token("Rs.2,500/-"), "rs.2,500")

    def test_tshirt_variants_and_single_mention(self) -> None:
        for tokens in (
            ["t-shirt"],
            ["tshirt"],
            ["t", "shirt"],
            ["tee"],
            ["tees"],
            ["tee", "shirt"],
            ["tee", "shirts"],
            ["tee-shirt"],
        ):
            mentions = self.vocab.scan(tokens)
            self.assertEqual(len(mentions), 1, f"expected 1 mention on {tokens}, got {mentions}")
            self.assertEqual(mentions[0].field, "category")
            self.assertEqual(mentions[0].value_or_candidates, "t-shirts")
            self.assertEqual(mentions[0].confidence, "high")

    def test_every_alias_and_canonical_plural_singular(self) -> None:
        skip_non_noun_tail = {"in-ear", "on-ear", "over-ear", "ear", "down", "up"}
        for phrase, spec in self.aliases.items():
            if spec["field"] != "category":
                continue
            words = phrase.split()
            if words[-1] in skip_non_noun_tail:
                continue
            expected = frozenset(spec["value"]) if isinstance(spec["value"], list) else spec["value"]
            sing = _singularize(words[-1])
            plur = _pluralize(sing)
            for form in {phrase, " ".join(words[:-1] + [sing]), " ".join(words[:-1] + [plur])}:
                mentions = self.vocab.scan(form.split())
                self.assertEqual(len(mentions), 1, f"failed on {form!r} from {phrase!r}")
                self.assertEqual(mentions[0].value_or_candidates, expected, f"failed on {form!r}")

        # Explicit plural/singular spot checks and every canonical category/colour/brand
        for word, expected in (
            ("slides", "sandals"),
            ("floaters", "sandals"),
            ("kurtis", "kurtas"),
            ("earbuds", "headphones"),
            ("lowers", "track pants"),
            ("trackies", "track pants"),
            ("tees", "t-shirts"),
            ("hoodies", "hoodies"),
            ("hoody", "hoodies"),
        ):
            mentions = self.vocab.scan([word])
            self.assertEqual(len(mentions), 1, f"failed on {word}")
            self.assertEqual(mentions[0].value_or_candidates, expected)

        for cat in self.vocab.categories:
            words = cat.split()
            sing = _singularize(words[-1])
            plur = _pluralize(sing)
            for form in {cat, " ".join(words[:-1] + [sing]), " ".join(words[:-1] + [plur])}:
                mentions = self.vocab.scan(form.split())
                self.assertEqual(len(mentions), 1, f"canonical category failed on {form!r}")
                self.assertEqual(mentions[0].value_or_candidates, cat)

        for col in self.vocab.colours:
            mentions = self.vocab.scan([col])
            self.assertEqual(len(mentions), 1)
            self.assertEqual(mentions[0].value_or_candidates, col)

        for brand_orig in self.vocab.brands.values():
            mentions = self.vocab.scan(brand_orig.split())
            self.assertEqual(len(mentions), 1)
            self.assertEqual(mentions[0].value_or_candidates, brand_orig)

    def test_longest_match_and_denim_phrases(self) -> None:
        mentions = self.vocab.scan(["olive", "green", "Kesar", "Loom", "hooded", "sweatshirt"])
        self.assertEqual(
            mentions,
            [
                Mention("colour", "olive", 0, 2, "high", False),
                Mention("brand", "Kesar Loom", 2, 4, "high", False),
                Mention("category", "hoodies", 4, 6, "high", False),
            ],
        )

        dj = self.vocab.scan(["denim", "jacket"])
        self.assertEqual(dj, [Mention("category", "jackets", 0, 2, "high", False)])

        ds = self.vocab.scan(["denim", "shirts"])
        self.assertEqual(ds, [Mention("category", "shirts", 0, 2, "high", False)])

        bare_denim = self.vocab.scan(["denim", "under", "2000"])
        self.assertEqual(bare_denim, [Mention("category", "jeans", 0, 1, "low", False)])

        for tokens, expected in (
            ("looking for a black shirt dress under 1500".split(), "dresses"),
            ("got any shirt dresses in red".split(), "dresses"),
            ("need a white dress shirt size M".split(), "shirts"),
        ):
            cats = [m for m in self.vocab.scan(tokens) if m.field == "category"]
            self.assertEqual(len(cats), 1, f"failed on {tokens}: {cats}")
            self.assertEqual(cats[0].value_or_candidates, expected)
            self.assertEqual(cats[0].confidence, "high")

    def test_pending_phrases(self) -> None:
        for tail in ("running", "hooded", "track", "kesar", "double", "extra"):
            mentions = self.vocab.scan(["black", tail])
            self.assertEqual(len(mentions), 2, f"expected pending mention for {tail}")
            self.assertFalse(mentions[0].pending)
            self.assertTrue(mentions[1].pending, f"expected pending=True for {tail}")

        for complete in ("navy", "olive"):
            mentions = self.vocab.scan(["want", complete])
            self.assertEqual(len(mentions), 1)
            self.assertFalse(mentions[0].pending, f"{complete} should not be pending")

    def test_ambiguous_sets_and_unmapped_words(self) -> None:
        # Unmapped non-catalogue items and "lower price" produce NO mention
        for tokens in (
            ["loafers"],
            ["boots"],
            ["shorts"],
            ["sweater"],
            ["saree"],
            ["lower", "price"],
            ["lower", "budget"],
        ):
            self.assertEqual(self.vocab.scan(tokens), [], f"expected no mention for {tokens}")
            self.assertEqual(self.vocab.scan(tokens, fuzzy=True), [], f"fuzzy hit on {tokens}")

        # Candidate-set mentions expose is_set=True and confidence="low"
        for word, expected_set in (
            ("shoes", frozenset({"running shoes", "sneakers"})),
            ("sports shoes", frozenset({"running shoes", "sneakers"})),
            ("pants", frozenset({"jeans", "track pants"})),
            ("trousers", frozenset({"jeans", "track pants"})),
        ):
            mentions = self.vocab.scan(word.split())
            self.assertEqual(len(mentions), 1)
            self.assertTrue(mentions[0].is_set)
            self.assertEqual(mentions[0].confidence, "low")
            self.assertEqual(mentions[0].value_or_candidates, expected_set)

    def test_colour_aliases_and_ignored_modifiers(self) -> None:
        for tokens, expected, conf in (
            (["dark", "blue"], "blue", "high"),
            (["light", "grey"], "grey", "high"),
            (["deep", "maroon"], "maroon", "high"),
            (["pale", "pink"], "pink", "high"),
            (["bright", "red"], "red", "high"),
            (["sky", "blue"], "blue", "high"),
            (["royal", "blue"], "blue", "high"),
            (["bottle", "green"], "green", "high"),
            (["baby", "pink"], "pink", "high"),
            (["hot", "pink"], "pink", "high"),
            (["mustard"], "yellow", "low"),
            (["chocolate"], "brown", "low"),
            (["coffee"], "brown", "low"),
            (["nude"], "beige", "low"),
        ):
            mentions = self.vocab.scan(tokens)
            self.assertEqual(len(mentions), 1, f"failed on {tokens}")
            self.assertEqual(mentions[0].field, "colour")
            self.assertEqual(mentions[0].value_or_candidates, expected)
            self.assertEqual(mentions[0].confidence, conf)

    def test_hard_filters_and_soft_mentions_split(self) -> None:
        mentions = self.vocab.scan(["mustard", "Audora", "bag", "shoes"])
        hard = hard_filters(mentions)
        soft = soft_mentions(mentions)
        self.assertEqual(hard, [Mention("brand", "Audora", 1, 2, "high", False)])
        self.assertEqual(
            soft,
            [
                Mention("colour", "yellow", 0, 1, "low", False),
                Mention("category", "backpacks", 2, 3, "low", False),
                Mention("category", frozenset({"running shoes", "sneakers"}), 3, 4, "low", False),
            ],
        )

    def test_two_colour_mentions_in_order(self) -> None:
        mentions = self.vocab.scan(["need", "black,", "no", "grey", "cap"])
        colours = [m for m in mentions if m.field == "colour"]
        self.assertEqual([m.value_or_candidates for m in colours], ["black", "grey"])
        self.assertLess(colours[0].start, colours[1].start)

    def test_modifiers_and_non_colour_phrases(self) -> None:
        mentions = self.vocab.scan(["light", "blue", "white", "noise", "headset"])
        self.assertEqual(
            mentions,
            [
                Mention("colour", "blue", 1, 2, "high", False),
                Mention("category", "headphones", 4, 5, "high", False),
            ],
        )

    def test_fuzzy_matching_switchable(self) -> None:
        self.assertEqual(scan(["Pacebo", "sneakrs"]), [])
        mentions = scan(["Pacebo", "sneakrs"], fuzzy=True)
        self.assertEqual(
            mentions,
            [
                Mention("brand", "Pacevo", 0, 1, "low", False),
                Mention("category", "sneakers", 1, 2, "low", False),
            ],
        )
        self.assertEqual(scan(["short", "rd"], fuzzy=True), [])


if __name__ == "__main__":
    unittest.main()
