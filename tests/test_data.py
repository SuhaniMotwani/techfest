"""Unit tests for agent.data start-up catalogue loader."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.data import load_rows  # noqa: E402

EXPECTED_COLUMNS = {
    "product_id",
    "title",
    "brand",
    "category",
    "colour",
    "size",
    "price",
    "description",
}


class TestData(unittest.TestCase):
    def test_load_rows_shape_and_types(self) -> None:
        rows = load_rows()
        self.assertEqual(len(rows), 1074)
        for row in rows:
            self.assertEqual(set(row.keys()), EXPECTED_COLUMNS)
            self.assertIsInstance(row["price"], int)

    def test_load_rows_is_cached(self) -> None:
        first = load_rows()
        second = load_rows()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
