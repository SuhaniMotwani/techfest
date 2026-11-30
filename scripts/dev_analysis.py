"""Reproducible analysis of starter_kit/catalogue.csv and starter_kit/dev.jsonl."""
import collections
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
STARTER_KIT = ROOT / "starter_kit"
if str(STARTER_KIT) not in sys.path:
    sys.path.insert(0, str(STARTER_KIT))

import evaluate as sk_eval  # noqa: E402
import search as sk_search  # noqa: E402


def analyse_catalogue(cat: List[Dict[str, Any]]) -> None:
    """Print catalogue statistics and unique field value lists."""
    print("=== CATALOGUE ===")
    print(f"rows: {len(cat)}")
    print(f"unique product_ids: {len({r['product_id'] for r in cat})}")

    groups: Dict[Tuple[Any, ...], List[str]] = collections.defaultdict(list)
    by_4: Dict[Tuple[str, str, str, str], List[Dict[str, Any]]] = collections.defaultdict(list)
    cat_sizes: Dict[str, set] = collections.defaultdict(set)
    for r in cat:
        groups[(r["title"], r["brand"], r["category"], r["colour"], r["price"], r["description"])].append(r["size"])
        by_4[(r["category"], r["colour"], r["size"], r["brand"])].append(r)
        cat_sizes[r["category"]].add(r["size"])

    print(f"product groups (distinct items across sizes): {len(groups)}")
    print(f"group size distribution: {dict(sorted(collections.Counter(len(v) for v in groups.values()).items()))}")
    print(f"(category, colour, size, brand) tuples: {len(by_4)} (multi-row: {sum(1 for v in by_4.values() if len(v) > 1)})")

    categories = sorted({r["category"] for r in cat})
    colours = sorted({r["colour"] for r in cat})
    brands = sorted({r["brand"] for r in cat})
    sizes = sorted({r["size"] for r in cat})
    prices = [r["price"] for r in cat]
    print(f"price range: {min(prices)}..{max(prices)}")
    print(f"categories ({len(categories)}): {categories}")
    print(f"colours ({len(colours)}): {colours}")
    print(f"brands ({len(brands)}): {brands}")
    print(f"sizes ({len(sizes)}): {sizes}")
    print("sizes by category:")
    for c, s in sorted(cat_sizes.items()):
        print(f"  {c}: {sorted(s)}")


def analyse_dev(reqs: List[Dict[str, Any]]) -> None:
    """Print dev.jsonl tag counts, filter uniqueness, and baseline mismatch stats."""
    print("\n=== DEV.JSONL ===")
    print(f"requests: {len(reqs)}")

    tag_counts: collections.Counter = collections.Counter()
    combo_counts: collections.Counter = collections.Counter()
    for r in reqs:
        tags = r.get("tags", [])
        combo_counts[tuple(sorted(tags))] += 1
        if not tags:
            tag_counts["plain"] += 1
        for t in tags:
            tag_counts[t] += 1
    print(f"tag counts: {dict(tag_counts)}")
    print(f"tag combinations: {dict(combo_counts)}")

    pin_1 = multi = zero = multi_no_price = 0
    for r in reqs:
        hits = sk_search.search("", r["filters"], k=2000)
        if len(hits) == 1:
            pin_1 += 1
        elif len(hits) > 1:
            multi += 1
        else:
            zero += 1
        f_no_price = {k: v for k, v in r["filters"].items() if k != "max_price"}
        if len(sk_search.search("", f_no_price, k=2000)) > 1:
            multi_no_price += 1
    print(f"full gold filters -> 1 row: {pin_1}, >1 rows: {multi}, 0 rows: {zero}")
    print(f"requests needing max_price to disambiguate (>1 row without max_price): {multi_no_price}")

    # Baseline filter extraction mismatch counts across all requests
    base = sk_eval.BaselineAgent(sk_eval.Tools())
    mismatch: collections.Counter = collections.Counter()
    for r in reqs:
        text = r["text"].lower()
        pred: Dict[str, Any] = {}
        for field, values in base.vocab.items():
            spots = []
            for v in values:
                forms = [v, v[:-1]] if field == "category" and v.endswith("s") else [v]
                spots += [(m.start(), v) for f in forms for m in re.finditer(rf"\b{re.escape(f)}\b", text)]
            if spots:
                pred[field] = max(spots)[1]
        sizes = re.findall(r"\b(?:size|uk|waist)\s+([a-z0-9]+)\b", text)
        if sizes and sizes[-1] in base.sizes:
            pred["size"] = base.sizes[sizes[-1]]
        budget = re.findall(r"\b(?:under|below|less than|within|max|up to|budget)\s+(?:rs\.?\s*|₹)?([\d,]+)\b", text)
        if budget:
            pred["max_price"] = int(budget[-1].replace(",", ""))
        for k in ("category", "colour", "brand", "size", "max_price"):
            if str(r["filters"].get(k)).lower() != str(pred.get(k)).lower():
                mismatch[k] += 1
    print(f"baseline filter mismatches (all {len(reqs)} requests): {dict(mismatch)}")

    # Correction marker gap check
    markers = ("oops", "sorry", "i mean", "i meant", "wait", "actually", "no wait", "rather")
    end_corr = 0
    for r in reqs:
        if "correction" in r.get("tags", []):
            low = r["text"].lower()
            last_idx = max((i for i, w in enumerate(r["words"]) if any(m in w.lower() for m in markers)), default=-1)
            if last_idx >= len(r["words"]) - 5 and any(m in low for m in markers):
                end_corr += 1
    print(f"correction requests with marker in last 5 words: {end_corr}/{tag_counts['correction']}")


def main() -> None:
    """Run catalogue and dev analyses."""
    cat = sk_search.load_catalogue()
    with open(STARTER_KIT / "dev.jsonl", encoding="utf-8") as fh:
        reqs = [json.loads(line) for line in fh if line.strip()]
    analyse_catalogue(cat)
    analyse_dev(reqs)


if __name__ == "__main__":
    main()
