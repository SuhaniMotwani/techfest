"""Tooling: evaluate vocab.scan() coverage on the tune split only."""
import collections
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.vocab import Mention, Vocab  # noqa: E402

TUNE_PATH = ROOT / "outputs" / "splits" / "tune.jsonl"
FIELDS = ("category", "colour", "brand")


def last_mention_value(mentions: List[Mention], field: str) -> Optional[Any]:
    """Return value_or_candidates of the last mention for field (full-request view)."""
    for m in reversed(mentions):
        if m.field == field:
            return m.value_or_candidates
    return None


def main() -> None:
    """Measure per-field recall on tune.jsonl and print unmatched misses."""
    if not TUNE_PATH.is_file():
        raise FileNotFoundError(f"Missing {TUNE_PATH}. Run scripts/make_splits.py first.")

    vocab = Vocab()
    with open(TUNE_PATH, encoding="utf-8") as fh:
        reqs = [json.loads(line) for line in fh if line.strip()]

    totals: collections.Counter = collections.Counter()
    exact_hits: collections.Counter = collections.Counter()
    cand_hits: collections.Counter = collections.Counter()
    misses: Dict[str, List[Tuple[str, Any, Any, str]]] = {f: [] for f in FIELDS}

    for req in reqs:
        mentions = vocab.scan(req["words"])
        gold = req["filters"]
        for field in FIELDS:
            gval = gold.get(field)
            if gval is None:
                continue
            totals[field] += 1
            pred = last_mention_value(mentions, field)
            if pred == gval:
                exact_hits[field] += 1
            elif isinstance(pred, frozenset) and gval in pred:
                cand_hits[field] += 1
            else:
                misses[field].append((req["id"], gval, pred, req["text"]))

    print(f"Tune split coverage ({len(reqs)} requests):")
    for field in FIELDS:
        n = totals[field]
        e = exact_hits[field]
        c = cand_hits[field]
        print(f"  {field:10} exact {e}/{n} ({e/n:.1%}), +ambiguous {e+c}/{n} ({(e+c)/n:.1%}), misses {len(misses[field])}")

    for field in FIELDS:
        if misses[field]:
            print(f"\nMisses for {field} ({len(misses[field])}):")
            for rid, gval, pred, text in misses[field][:25]:
                print(f"  [{rid}] gold={gval!r} pred={pred!r} | {text}")


if __name__ == "__main__":
    main()
