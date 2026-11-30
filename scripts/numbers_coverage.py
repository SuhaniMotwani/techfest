"""Tooling: evaluate numwords.py size/budget coverage on the tune split only."""
import collections
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.numwords import Budget, SizeRead, read_budgets, read_numbers, read_sizes  # noqa: E402

TUNE_PATH = ROOT / "outputs" / "splits" / "tune.jsonl"


def last_max_budget(budgets: List[Budget]) -> Optional[int]:
    """Return value of the last max/approx/weak budget (excluding min)."""
    for b in reversed(budgets):
        if b.kind in ("max", "approx", "weak"):
            return b.value
    return None


def last_size(sizes: List[SizeRead]) -> Optional[str]:
    """Return value of the last complete size read."""
    for s in reversed(sizes):
        if s.complete:
            return s.value
    return None


def main() -> None:
    """Measure size and max_price recall on tune.jsonl and count trailing can_grow=True."""
    if not TUNE_PATH.is_file():
        raise FileNotFoundError(f"Missing {TUNE_PATH}. Run scripts/make_splits.py first.")

    with open(TUNE_PATH, encoding="utf-8") as fh:
        reqs = [json.loads(line) for line in fh if line.strip()]

    size_ok = size_null_ok = size_total = size_null_total = 0
    price_ok = price_null_ok = price_total = price_null_total = 0
    size_misses: List[Tuple[str, Any, Any, str]] = []
    price_misses: List[Tuple[str, Any, Any, str]] = []
    trailing_can_grow: List[Tuple[str, Any, str]] = []

    for req in reqs:
        words = req["words"]
        gold = req["filters"]
        gold_cat = gold.get("category")

        sizes = read_sizes(words, category=gold_cat)
        pred_size = last_size(sizes)
        g_size = gold.get("size")
        if g_size is None:
            size_null_total += 1
            if pred_size is None:
                size_null_ok += 1
            else:
                size_misses.append((req["id"], g_size, pred_size, req["text"]))
        else:
            size_total += 1
            if pred_size == g_size:
                size_ok += 1
            else:
                size_misses.append((req["id"], g_size, pred_size, req["text"]))

        budgets = read_budgets(words, category=gold_cat)
        pred_price = last_max_budget(budgets)
        g_price = gold.get("max_price")
        if g_price is None:
            price_null_total += 1
            if pred_price is None:
                price_null_ok += 1
            else:
                price_misses.append((req["id"], g_price, pred_price, req["text"]))
        else:
            price_total += 1
            if pred_price == g_price:
                price_ok += 1
            else:
                price_misses.append((req["id"], g_price, pred_price, req["text"]))

        nums = read_numbers(words)
        if any(nr.can_grow and nr.end == len(words) for nr in nums):
            trailing_can_grow.append((req["id"], nums[-1], req["text"]))

    print(f"Tune split numbers coverage ({len(reqs)} requests):")
    print(f"  size (non-null):  {size_ok}/{size_total} ({size_ok/size_total:.1%})")
    print(f"  size (null):      {size_null_ok}/{size_null_total} ({size_null_ok/size_null_total:.1%})")
    print(f"  max_price (!=None): {price_ok}/{price_total} ({price_ok/price_total:.1%})")
    print(f"  max_price (null):   {price_null_ok}/{price_null_total} ({price_null_ok/price_null_total:.1%})")
    print(f"  can_grow=True at final token of request: {len(trailing_can_grow)}/{len(reqs)}")

    if size_misses:
        print(f"\nSize misses ({len(size_misses)}):")
        for rid, g, p, text in size_misses[:25]:
            print(f"  [{rid}] gold={g!r} pred={p!r} | {text}")
    if price_misses:
        print(f"\nMax price misses ({len(price_misses)}):")
        for rid, g, p, text in price_misses[:25]:
            print(f"  [{rid}] gold={g!r} pred={p!r} | {text}")
    if trailing_can_grow:
        print(f"\nTrailing can_grow=True ({len(trailing_can_grow)}):")
        for rid, nr, text in trailing_can_grow[:10]:
            print(f"  [{rid}] {nr} | {text}")


if __name__ == "__main__":
    main()
