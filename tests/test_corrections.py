"""Unit tests for agent.corrections and Extractor correction resolution (invented examples only)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.corrections import find_markers  # noqa: E402
from agent.extractor import Extractor, extract, hard_filters, report_filters  # noqa: E402


class TestCorrections(unittest.TestCase):
    def test_colour_brand_category_corrections(self) -> None:
        st_col = extract(["need", "black", "oops", "grey", "cap"])
        self.assertEqual(st_col.colour.value, "grey")
        self.assertTrue(st_col.colour.corrected)
        self.assertEqual(st_col.colour.corrected_at, 4)
        self.assertEqual(st_col.colour.last_changed, 4)
        self.assertFalse(st_col.colour.conflict)
        self.assertEqual(hard_filters(st_col), {"colour": "grey", "category": "caps"})

        st_brand = extract(["want", "Audora", "watch", "sorry,", "Pacevo"])
        self.assertEqual(st_brand.brand.value, "Pacevo")
        self.assertTrue(st_brand.brand.corrected)
        self.assertEqual(st_brand.brand.corrected_at, 5)
        self.assertEqual(hard_filters(st_brand), {"brand": "Pacevo", "category": "watches"})

        st_cat = extract(["navy", "shirt", "no,", "change", "that", "to", "dress"])
        self.assertEqual(st_cat.category.value, "dresses")
        self.assertTrue(st_cat.category.corrected)
        self.assertFalse(st_cat.negation)
        self.assertFalse(st_cat.category.conflict)

    def test_size_corrections_both_cue_orders_and_bare(self) -> None:
        # Cue before -> cue before
        s1 = extract(["sandals", "size", "8", "UK,", "sorry,", "size", "7"])
        self.assertEqual(s1.size.value, "7")
        self.assertTrue(s1.size.corrected)
        self.assertEqual(s1.size.last_changed, 7)
        self.assertEqual(hard_filters(s1), {"category": "sandals", "size": "7"})

        # Cue before -> bare number
        s2 = extract(["sandals", "size", "eight", "actually", "six"])
        self.assertEqual(s2.size.value, "6")
        self.assertTrue(s2.size.corrected)
        self.assertEqual(hard_filters(s2), {"category": "sandals", "size": "6"})

        # Cue after -> bare number
        s3 = extract(["sandals", "8", "UK,", "sorry,", "7"])
        self.assertEqual(s3.size.value, "7")
        self.assertTrue(s3.size.corrected)
        self.assertEqual(hard_filters(s3), {"category": "sandals", "size": "7"})

        # Cue before -> bare apparel XS / S
        s4 = extract(["kurta", "size", "M,", "oops,", "XS"])
        self.assertEqual(s4.size.value, "XS")
        self.assertTrue(s4.size.corrected)
        self.assertEqual(hard_filters(s4), {"category": "kurtas", "size": "XS"})

        s5 = extract(["kurta", "size", "M,", "oops,", "S"])
        self.assertEqual(s5.size.value, "S")
        self.assertTrue(s5.size.corrected)
        self.assertEqual(hard_filters(s5), {"category": "kurtas", "size": "S"})

    def test_budget_corrections_with_and_without_marker_word(self) -> None:
        b1 = extract(["jacket", "under", "2000,", "oops,", "1500"])
        self.assertEqual(b1.max_price.value, 1500)
        self.assertTrue(b1.max_price.corrected)
        self.assertEqual(b1.max_price.last_changed, 5)
        self.assertEqual(hard_filters(b1), {"category": "jackets", "max_price": 1500})

        # Bare number after marker does NOT become budget if max_price had no prior value
        b_no_prior = extract(["jacket", "actually", "1500"])
        self.assertIsNone(b_no_prior.max_price.value)
        self.assertFalse(b_no_prior.max_price.corrected)

    def test_not_x_but_y_and_negation_preserved(self) -> None:
        from agent.extractor import finish_filters

        st_rep = extract(["not", "black", "but", "white", "shirt"])
        self.assertEqual(st_rep.colour.value, "white")
        self.assertTrue(st_rep.colour.corrected)
        self.assertFalse(st_rep.negation)
        self.assertEqual(finish_filters(st_rep), {"colour": "white", "category": "shirts"})
        st_rep_done = extract(["not", "black", "but", "white", "shirt", "please"])
        self.assertEqual(hard_filters(st_rep_done), {"colour": "white", "category": "shirts"})

        st_neg = extract(["jacket", "anything", "but", "black"])
        self.assertTrue(st_neg.negation)
        self.assertIsNone(st_neg.colour.value)
        self.assertEqual(hard_filters(st_neg), {"category": "jackets"})

        st_nw = extract(["black", "no", "wait", "navy", "cap"])
        self.assertFalse(st_nw.negation)
        self.assertEqual(st_nw.colour.value, "navy")
        self.assertTrue(st_nw.colour.corrected)

    def test_marker_open_and_non_corrective_marker_clearing(self) -> None:
        ext = Extractor()
        ext.push("black")
        ext.push("cap")
        st_open = ext.push("oops,")
        self.assertTrue(st_open.marker_open)
        self.assertEqual(st_open.last_marker_index, 3)

        st_open2 = ext.push("I")
        st_open3 = ext.push("mean")
        self.assertTrue(st_open2.marker_open)
        self.assertTrue(st_open3.marker_open)
        self.assertEqual(st_open3.last_marker_index, 5)

        st_resolved = ext.push("navy")
        self.assertFalse(st_resolved.marker_open)
        self.assertEqual(st_resolved.colour.value, "navy")
        self.assertTrue(st_resolved.colour.corrected)

        # Non-corrective marker ("actually I need a jacket")
        st_non_corr = extract(["actually", "I", "need", "a", "jacket"])
        self.assertEqual(st_non_corr.category.value, "jackets")
        self.assertFalse(st_non_corr.category.corrected)
        self.assertFalse(st_non_corr.marker_open)

        # Marker with no filter mention clears after default sticky open_window (6) tokens
        ext2 = Extractor()
        self.assertTrue(ext2.push("actually").marker_open)
        for tok in ("just", "browsing", "around", "the", "store"):
            self.assertTrue(ext2.push(tok).marker_open)
        self.assertFalse(ext2.push("today").marker_open)

    def test_sticky_markers_pending_prefixes_and_hindi_markers(self) -> None:
        # "black, I mean white"
        st1 = extract(["black,", "I", "mean", "white", "cap"])
        self.assertEqual(st1.colour.value, "white")
        self.assertTrue(st1.colour.corrected)
        self.assertFalse(st1.marker_open)

        # "size 8 UK. sorry, I meant 7"
        st2 = extract(["sandals", "size", "8", "UK.", "sorry,", "I", "meant", "7"])
        self.assertEqual(st2.size.value, "7")
        self.assertTrue(st2.size.corrected)

        # "in white make that blue"
        st3 = extract(["shirt", "in", "white", "make", "that", "blue"])
        self.assertEqual(st3.colour.value, "blue")
        self.assertTrue(st3.colour.corrected)

        # "no, change that to 9"
        st4 = extract(["sandals", "size", "8", "no,", "change", "that", "to", "9"])
        self.assertEqual(st4.size.value, "9")
        self.assertTrue(st4.size.corrected)

        # "...budget 3000, nahi 2500"
        st5 = extract(["hoodie", "budget", "3000,", "nahi", "2500"])
        self.assertEqual(st5.max_price.value, 2500)
        self.assertTrue(st5.max_price.corrected)

        # Other Hindi markers: matlab, ruko, ya phir
        self.assertEqual(extract(["Audora", "matlab", "Pacevo", "cap"]).brand.value, "Pacevo")
        self.assertEqual(extract(["green", "ruko", "olive", "cap"]).colour.value, "olive")
        self.assertEqual(extract(["size", "M", "ya", "phir", "L", "shirt"]).size.value, "L")

        # Sticky marker_open across inner tokens & bare pending "make" / "change" at end
        for prefix_tokens in (
            ["black", "cap", "make"],
            ["black", "cap", "change"],
            ["black", "cap", "no,", "change"],
            ["black", "cap", "no,", "change", "that", "to"],
            ["black", "cap", "make", "that", "in"],
            ["black", "cap", "sorry,", "I", "meant", "in"],
        ):
            self.assertTrue(extract(prefix_tokens).marker_open, f"expected marker_open on {prefix_tokens}")

    def test_multiple_corrections_and_conflict_without_marker(self) -> None:
        st_multi = extract(["black", "oops,", "grey", "no", "wait", "navy", "shirt", "size", "S", "sorry", "M"])
        self.assertEqual(st_multi.colour.value, "navy")
        self.assertTrue(st_multi.colour.corrected)
        self.assertEqual(st_multi.colour.corrected_at, 6)
        self.assertEqual(st_multi.size.value, "M")
        self.assertTrue(st_multi.size.corrected)
        self.assertEqual(st_multi.size.corrected_at, 11)
        self.assertFalse(st_multi.any_conflict)
        self.assertEqual(
            hard_filters(st_multi),
            {"colour": "navy", "category": "shirts", "size": "M"},
        )

        # Bare "no" alone is NOT a marker; two different values without a marker stay conflict=True
        self.assertEqual(find_markers(["black", "no", "grey"]), [])
        st_conf = extract(["black", "no", "grey", "cap"])
        self.assertTrue(st_conf.colour.conflict)
        self.assertNotIn("colour", hard_filters(st_conf))
        self.assertEqual(report_filters(st_conf)["colour"], "grey")


if __name__ == "__main__":
    unittest.main()
