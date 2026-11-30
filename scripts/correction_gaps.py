"""Tooling: measure correction marker gaps and marker false positives on TUNE split only."""
import collections
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.corrections import (  # noqa: E402
    DEFAULT_CORRECTION_WINDOW,
    MarkerSpan,
    active_marker_clusters,
    find_markers,
    marker_covers_span,
)
from agent.extractor import extract  # noqa: E402
from agent.state import FILTER_FIELDS  # noqa: E402

TUNE_PATH = ROOT / "outputs" / "splits" / "tune.jsonl"


def summarize_dist(vals: List[int]) -> str:
    """Format min, max, and sorted counts per gap value."""
    if not vals:
        return "empty"
    counts = dict(sorted(collections.Counter(vals).items()))
    return f"n={len(vals)}, min={min(vals)}, max={max(vals)}, counts={counts}"


def main() -> None:
    """Analyze correction token gaps and non-correction false positives on tune.jsonl."""
    if not TUNE_PATH.is_file():
        raise FileNotFoundError(f"Missing {TUNE_PATH}. Run scripts/make_splits.py first.")

    with open(TUNE_PATH, encoding="utf-8") as fh:
        reqs = [json.loads(line) for line in fh if line.strip()]

    gap_superseded_to_marker: List[int] = []
    gap_marker_cluster_to_new: List[int] = []
    gap_first_marker_to_new: List[int] = []
    gap_new_to_end: List[int] = []
    field_counts: collections.Counter = collections.Counter()
    missed_corrections: List[Tuple[str, str]] = []
    false_positives: List[Tuple[str, List[str], MarkerSpan, str]] = []

    for req in reqs:
        words = req["words"]
        tags = req.get("tags", [])
        markers = find_markers(words)
        clusters = active_marker_clusters(markers)

        if "correction" not in tags:
            for m in markers:
                lo = max(0, m.start - 3)
                hi = min(len(words), m.end + 3)
                false_positives.append((req["id"], tags, m, " ".join(words[lo:hi])))
            continue

        st = extract(words)
        found_any = False
        for field in FILTER_FIELDS:
            fs = st.field(field)
            if not fs.corrected:
                continue
            # Find corrected transitions in mentions
            active = [m for m in fs.mentions if not m.negated]
            for prev_m, new_m in zip(active, active[1:]):
                if prev_m.value == new_m.value:
                    continue
                c_end = marker_covers_span(clusters, new_m.start, window=DEFAULT_CORRECTION_WINDOW)
                if c_end is None:
                    continue
                # Find cluster start and first MarkerSpan in that cluster
                cluster = next((c for c in clusters if c[1] == c_end), None)
                if cluster is None:
                    continue
                first_m = next((m for m in markers if m.start >= cluster[0] and m.end <= cluster[1]), None)
                if first_m is None:
                    continue
                found_any = True
                field_counts[field] += 1
                gap_superseded_to_marker.append(first_m.start - prev_m.end)
                gap_marker_cluster_to_new.append(new_m.start - c_end)
                gap_first_marker_to_new.append(new_m.start - first_m.end)
                gap_new_to_end.append(len(words) - new_m.end)

        if not found_any:
            missed_corrections.append((req["id"], req["text"]))

    print(f"Correction gap analysis on TUNE ({sum(1 for r in reqs if 'correction' in r.get('tags', []))} correction requests):")
    print("  corrected field counts:           ", dict(field_counts))
    print("  superseded end -> 1st marker:     ", summarize_dist(gap_superseded_to_marker))
    print("  marker cluster end -> new value:  ", summarize_dist(gap_marker_cluster_to_new))
    print("  first marker end -> new value:    ", summarize_dist(gap_first_marker_to_new))
    print("  new value end -> request end:     ", summarize_dist(gap_new_to_end))
    print(f"  correction requests with 0 resolved corrections: {len(missed_corrections)}")
    for rid, text in missed_corrections:
        print(f"    [{rid}] {text}")

    print(f"\nMarker false positives in NON-correction tune requests ({len(false_positives)}):")
    for rid, tags, m, ctx in false_positives:
        print(f"  [{rid} tags={tags}] marker={m.phrase!r} ({m.start}..{m.end}) | ... {ctx} ...")


if __name__ == "__main__":
    main()
