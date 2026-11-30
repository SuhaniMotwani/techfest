"""Unit tests for agent.state and agent.extractor (invented examples only)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.extractor import Extractor, extract, hard_filters, report_filters  # noqa: E402


class TestExtractor(unittest.TestCase):
    def test_word_by_word_traces_four_invented_requests(self) -> None:
        ext = Extractor()

        # 1. Plain multi-word request with compound colour & budget
        words1 = ["want", "olive", "green", "Kesar", "Loom", "hoodie", "size", "M", "under", "2000"]
        states1 = [ext.push(w) for w in words1]
        self.assertEqual(hard_filters(states1[1]), {"colour": "olive"})
        self.assertEqual(hard_filters(states1[2]), {"colour": "olive"})
        self.assertTrue(states1[3].brand.pending)
        self.assertEqual(hard_filters(states1[4]), {"colour": "olive", "brand": "Kesar Loom"})
        self.assertEqual(
            hard_filters(states1[-1]),
            {"colour": "olive", "brand": "Kesar Loom", "category": "hoodies", "size": "M", "max_price": 2000},
        )
        self.assertEqual(states1[-1].colour.last_changed, 3)
        self.assertEqual(states1[-1].brand.last_changed, 5)
        self.assertEqual(states1[-1].size.last_changed, 8)
        self.assertEqual(states1[-1].max_price.last_changed, 10)

        # 2. Reset clears previous request completely
        ext.reset()
        self.assertEqual(ext.state.n_tokens, 0)
        self.assertEqual(hard_filters(ext.state), {})

        # 3. Late category re-validating size + approx budget never in hard_filters
        words2 = ["need", "size", "9", "around", "3000", "sneakers"]
        states2 = [ext.push(w) for w in words2]
        # Before category arrives, size 9 is low confidence
        self.assertEqual(states2[2].size.value, "9")
        self.assertEqual(states2[2].size.confidence, "low")
        self.assertNotIn("size", hard_filters(states2[2]))
        # approx budget stored in mentions, never sets max_price.value
        self.assertIsNone(states2[4].max_price.value)
        self.assertEqual(len(states2[4].max_price.mentions), 1)
        self.assertEqual(states2[4].max_price.mentions[0].kind, "approx")
        # Once sneakers arrives, size 9 is validated to high confidence
        self.assertEqual(states2[-1].size.confidence, "high")
        self.assertEqual(hard_filters(states2[-1]), {"category": "sneakers", "size": "9"})

        # 4. Min price + noise words
        ext.reset()
        words3 = ["Audora", "watches", "over", "2500", "for", "my", "brother", "wedding", "gift"]
        st3 = [ext.push(w) for w in words3][-1]
        self.assertEqual(st3.min_price, 2500)
        self.assertIsNone(st3.max_price.value)
        self.assertEqual(hard_filters(st3), {"brand": "Audora", "category": "watches"})

        # 5. Unresolved conflict without a correction marker
        ext.reset()
        words4 = ["need", "black", "grey", "cap"]
        st4 = [ext.push(w) for w in words4][-1]
        self.assertEqual(st4.colour.value, "grey")
        self.assertTrue(st4.colour.conflict)
        self.assertFalse(st4.colour.corrected)
        self.assertTrue(st4.any_conflict)
        self.assertEqual([m.value for m in st4.colour.mentions], ["black", "grey"])
        self.assertEqual(st4.colour.last_changed, 3)
        self.assertEqual(hard_filters(st4), {"category": "caps"})
        self.assertEqual(report_filters(st4)["colour"], "grey")

    def test_size_invalidated_when_incompatible_category_arrives_late(self) -> None:
        ext = Extractor()
        st1 = ext.push("size")
        st2 = ext.push("M")
        self.assertEqual(st2.size.value, "M")
        self.assertEqual(st2.size.confidence, "low")
        st3 = ext.push("backpack")
        self.assertIsNone(st3.size.value)
        self.assertEqual(hard_filters(st3), {"category": "backpacks"})

    def test_candidate_set_category_excluded_from_hard_filters(self) -> None:
        st = extract(["blue", "shoes", "size", "8"])
        self.assertIsNone(st.category.value)
        self.assertEqual(st.category.candidates, frozenset({"running shoes", "sneakers"}))
        self.assertEqual(st.size.confidence, "low")
        self.assertEqual(hard_filters(st), {"colour": "blue"})

    def test_pending_phrases_and_incomplete_numbers(self) -> None:
        st_run = extract(["black", "running"])
        self.assertTrue(st_run.category.pending)
        self.assertTrue(st_run.any_pending)
        self.assertEqual(hard_filters(st_run), {"colour": "black"})

        st_num = extract(["black", "cap", "under", "two"])
        self.assertTrue(st_num.max_price.pending)
        self.assertTrue(st_num.any_pending)
        self.assertEqual(hard_filters(st_num), {"colour": "black", "category": "caps"})

        st_marker = extract(["black", "cap", "under"])
        self.assertTrue(st_marker.max_price.pending)
        self.assertIsNone(st_marker.max_price.value)

        st_dec = extract(["black", "cap", "under", "0.8"])
        self.assertTrue(st_dec.max_price.pending)
        self.assertIsNone(st_dec.max_price.value)

    def test_negation_and_bare_no_exception(self) -> None:
        st1 = extract(["jacket", "anything", "but", "black"])
        self.assertTrue(st1.negation)
        self.assertIsNone(st1.colour.value)
        self.assertEqual(hard_filters(st1), {"category": "jackets"})

        st2 = extract(["running", "shoes", "not", "Pacevo"])
        self.assertTrue(st2.negation)
        self.assertIsNone(st2.brand.value)
        self.assertEqual(hard_filters(st2), {"category": "running shoes"})

        st3 = extract(["dont", "want", "maroon", "without", "Loomsy", "kurta"])
        self.assertTrue(st3.negation)
        self.assertIsNone(st3.colour.value)
        self.assertIsNone(st3.brand.value)
        self.assertEqual(hard_filters(st3), {"category": "kurtas"})

        # Bare "no" before wait/correction must NOT set state.negation
        st4 = extract(["black", "no", "wait", "grey", "cap"])
        self.assertFalse(st4.negation)
        self.assertEqual(st4.colour.value, "grey")
        self.assertFalse(st4.colour.conflict)
        self.assertTrue(st4.colour.corrected)

    def test_noise_occasion_and_person_words_ignored(self) -> None:
        st = extract(["for", "my", "brother", "for", "the", "gym", "wedding", "gift"])
        self.assertEqual(hard_filters(st), {})
        self.assertEqual(
            report_filters(st),
            {"category": None, "colour": None, "size": None, "brand": None, "max_price": None},
        )
        self.assertFalse(st.any_pending)
        self.assertFalse(st.any_conflict)
        self.assertFalse(st.negation)

    def test_shirt_dress_longest_match_and_shirt_and_dress_conflict(self) -> None:
        st_sd = extract("looking for a black shirt dress under 1500".split())
        self.assertEqual(hard_filters(st_sd).get("category"), "dresses")
        self.assertFalse(st_sd.category.conflict)

        st_sds = extract("got any shirt dresses in red".split())
        self.assertEqual(hard_filters(st_sds).get("category"), "dresses")
        self.assertFalse(st_sds.category.conflict)

        st_ds = extract("need a white dress shirt size M".split())
        self.assertEqual(hard_filters(st_ds).get("category"), "shirts")
        self.assertFalse(st_ds.category.conflict)

        st_conf = extract("a shirt and a dress".split())
        self.assertEqual([m.value for m in st_conf.category.mentions], ["shirts", "dresses"])
        self.assertTrue(st_conf.category.conflict)
        self.assertTrue(st_conf.any_conflict)
        self.assertNotIn("category", hard_filters(st_conf))

        # Trailing "shirt" is pending (prefix of "shirt dress"), so final=True validates prior size
        from agent.extractor import finish_filters
        st_tail_shirt = extract("black size M Pacevo shirt".split(), final=True)
        self.assertEqual(finish_filters(st_tail_shirt).get("size"), "M")
        self.assertEqual(finish_filters(st_tail_shirt).get("category"), "shirts")


if __name__ == "__main__":
    unittest.main()
