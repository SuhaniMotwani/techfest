"""Create deterministic stratified 70/30 tune and validation splits from dev.jsonl."""
import collections
import json
import random
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEV_PATH = ROOT / "starter_kit" / "dev.jsonl"
SPLITS_DIR = ROOT / "outputs" / "splits"
TUNE_PATH = SPLITS_DIR / "tune.jsonl"
VAL_PATH = SPLITS_DIR / "validation.jsonl"

SEED = 42
TUNE_RATIO = 0.70


def tag_combo(tags: List[str]) -> str:
    """Return canonical label for a request's tag combination."""
    if not tags:
        return "plain"
    return "+".join(sorted(tags))


def main() -> None:
    """Stratify dev.jsonl by tag combination into tune and validation splits."""
    with open(DEV_PATH, encoding="utf-8") as fh:
        raw_lines = [line.strip() for line in fh if line.strip()]

    by_combo: Dict[str, List[str]] = collections.defaultdict(list)
    for line in raw_lines:
        rec = json.loads(line)
        by_combo[tag_combo(rec.get("tags", []))].append(line)

    rng = random.Random(SEED)
    tune_lines: List[str] = []
    val_lines: List[str] = []
    tune_counts: Dict[str, int] = {}
    val_counts: Dict[str, int] = {}

    for combo in sorted(by_combo):
        items = list(by_combo[combo])
        rng.shuffle(items)
        if len(items) < 2:
            raise RuntimeError(f"Stratum '{combo}' has <2 items ({len(items)}); cannot appear in both splits.")
        n_tune = max(1, min(len(items) - 1, round(len(items) * TUNE_RATIO)))
        tune_part = items[:n_tune]
        val_part = items[n_tune:]
        tune_lines.extend(tune_part)
        val_lines.extend(val_part)
        tune_counts[combo] = len(tune_part)
        val_counts[combo] = len(val_part)

    # Preserve deterministic request order by original id for clean reading.
    tune_lines.sort(key=lambda s: json.loads(s)["id"])
    val_lines.sort(key=lambda s: json.loads(s)["id"])

    # Verify every dev combination appears in both splits.
    dev_combos = set(by_combo)
    if set(tune_counts) != dev_combos or set(val_counts) != dev_combos:
        raise AssertionError("Not every tag combination from dev appears in both splits.")
    if any(tune_counts[c] == 0 or val_counts[c] == 0 for c in dev_combos):
        raise AssertionError("Zero-count stratum detected in tune or validation.")

    SPLITS_DIR.mkdir(parents=True, exist_ok=True)
    TUNE_PATH.write_text("\n".join(tune_lines) + "\n", encoding="utf-8")
    VAL_PATH.write_text("\n".join(val_lines) + "\n", encoding="utf-8")

    print(f"Seed: {SEED} | Total: {len(raw_lines)} | Tune: {len(tune_lines)} | Validation: {len(val_lines)}")
    print(f"{'tag_combo':30} {'dev':>5} {'tune':>6} {'validation':>11}")
    for combo in sorted(dev_combos):
        print(f"{combo:30} {len(by_combo[combo]):5d} {tune_counts[combo]:6d} {val_counts[combo]:11d}")
    print("OK: every dev tag combination appears in both tune and validation.")


if __name__ == "__main__":
    main()
