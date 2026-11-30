"""Unit tests for agent.searcher.narrow against starter_kit/search.py."""
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
STARTER_KIT = ROOT / "starter_kit"
for p in (str(SRC_DIR), str(STARTER_KIT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import search as sk_search  # noqa: E402
from agent.searcher import narrow  # noqa: E402


class TestSearcher(unittest.TestCase):
    def test_narrow_matches_search_over_200_combinations(self) -> None:
        cat = sk_search.load_catalogue()
        categories = sorted({r["category"] for r in cat if r["category"]})
        colours = sorted({r["colour"] for r in cat if r["colour"]})
        sizes = sorted({r["size"] for r in cat if r["size"]})
        brands = sorted({r["brand"] for r in cat if r["brand"]})
        prices = [500, 800, 1200, 1500, 2000, 2500, 3500, 5000, 8000]

        rng = random.Random(42)
        tested = 0
        while tested < 200:
            # Build random filters_a and filters_b from real catalogue values (including None & casing)
            pool = {
                "category": rng.choice(categories),
                "colour": rng.choice(colours),
                "size": rng.choice(sizes),
                "brand": rng.choice(brands),
                "max_price": rng.choice(prices),
            }
            keys_a = rng.sample(list(pool), k=rng.randint(1, 2))
            keys_b = rng.sample([k for k in pool if k not in keys_a], k=rng.randint(1, 3))

            filters_a = {
                k: (pool[k].upper() if isinstance(pool[k], str) and rng.random() < 0.3 else pool[k])
                for k in keys_a
            }
            filters_b = {
                k: (pool[k].upper() if isinstance(pool[k], str) and rng.random() < 0.3 else pool[k])
                for k in keys_b
            }
            if rng.random() < 0.2:
                filters_b["min_price"] = None

            merged = dict(filters_a)
            merged.update(filters_b)

            base_rows = sk_search.search("", filters_a, k=2000)
            narrowed = narrow(base_rows, filters_b)
            direct = sk_search.search("", merged, k=2000)

            self.assertEqual(
                [r["product_id"] for r in narrowed],
                [r["product_id"] for r in direct],
                f"mismatch on a={filters_a} b={filters_b}",
            )
            tested += 1

    def test_narrow_unknown_key_and_min_price(self) -> None:
        cat = sk_search.load_catalogue()
        with self.assertRaises(ValueError):
            narrow(cat, {"material": "cotton"})

        res = narrow(cat, {"category": "CAPS", "min_price": 400, "max_price": 600, "brand": None})
        self.assertTrue(all(r["category"] == "caps" and 400 <= r["price"] <= 600 for r in res))


if __name__ == "__main__":
    unittest.main()
