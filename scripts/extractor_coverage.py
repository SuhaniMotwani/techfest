"""Tooling: evaluate Extractor accuracy, precision, risk, potential, and stability windows on TUNE only."""
import collections
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
STARTER_KIT = ROOT / "starter_kit"
for p in (str(SRC_DIR), str(STARTER_KIT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import search as sk_search  # noqa: E402
from agent.corrections import find_markers  # noqa: E402
from agent.extractor import Extractor, hard_filters, report_filters  # noqa: E402
from agent.state import FILTER_FIELDS  # noqa: E402

TUNE_PATH = ROOT / "outputs" / "splits" / "tune.jsonl"
TAG_BUCKETS = ("plain", "correction", "late_constraint", "code_mixed")


def req_tags(req: Dict[str, Any]) -> List[str]:
    """Return tag buckets matching evaluate.py breakdown."""
    tags = list(req.get("tags", []))
    return tags if tags else ["plain"]


def vals_equal(pred: Any, gold: Any) -> bool:
    """Compare filter values consistently with evaluate.py."""
    return str(pred).lower() == str(gold).lower()


def main() -> None:
    """Run prefix-by-prefix extractor diagnostics over outputs/splits/tune.jsonl only."""
    if not TUNE_PATH.is_file():
        raise FileNotFoundError(f"Missing {TUNE_PATH}. Run scripts/make_splits.py first.")

    with open(TUNE_PATH, encoding="utf-8") as fh:
        reqs = [json.loads(line) for line in fh if line.strip()]

    search_cache: Dict[Tuple[Tuple[str, Any], ...], List[Dict[str, Any]]] = {}

    def cached_search(hf: Dict[str, Any]) -> List[Dict[str, Any]]:
        key = tuple(sorted(hf.items()))
        if key not in search_cache:
            search_cache[key] = sk_search.search("", hf, k=2) if hf else []
        return search_cache[key]

    # (a) Final state report_filters accuracy
    final_ok: Dict[str, collections.Counter] = {t: collections.Counter() for t in ("ALL",) + TAG_BUCKETS}
    final_tot: collections.Counter = collections.Counter()

    # (b) Hard-filter precision disagreements
    disagree_by_tag: collections.Counter = collections.Counter()
    disagree_by_field: collections.Counter = collections.Counter()
    post_new_corr_disagrees: List[Tuple[str, int, str, Any, Any, List[str], List[str]]] = []
    non_corr_disagrees: List[Tuple[str, int, str, Any, Any, List[str], List[str]]] = []

    # (c) Risk: len(search(hard_filters)) == 1 and != target
    risk_by_tag: collections.Counter = collections.Counter()
    risk_before_marker = 0
    risk_at_or_after_marker: List[Tuple[str, int, List[str], List[str], Dict[str, Any], str, str, str]] = []

    # (d) Potential
    first_target_words_left: List[int] = []
    first_target_shares: List[float] = []
    oracle_shares: List[float] = []
    reached_count = 0

    # Stability windows W = 0, 1, 2, 3
    windows = (0, 1, 2, 3)
    w_wrong_total: Dict[int, int] = {w: 0 for w in windows}
    w_wrong_by_tag: Dict[int, collections.Counter] = {w: collections.Counter() for w in windows}
    w_safe_reqs: Dict[int, int] = {w: 0 for w in windows}
    w_words_left: Dict[int, List[int]] = {w: [] for w in windows}
    w_shares: Dict[int, List[float]] = {w: [] for w in windows}

    ext = Extractor()
    for req in reqs:
        words = req["words"]
        n = len(words)
        gold = req["filters"]
        target = req["target"]
        tags = req_tags(req)
        is_corr = "correction" in tags

        markers = find_markers(words)
        first_marker_1based = (markers[0].start + 1) if markers else (n + 1)

        # Precompute final corrected_at per field for (b) post-new-value check
        ext.reset()
        full_states = [ext.push(w) for w in words]
        final_state = full_states[-1]

        first_hit_t: Optional[int] = None
        w_had_wrong: Dict[int, bool] = {w: False for w in windows}
        w_first_hit: Dict[int, Optional[int]] = {w: None for w in windows}

        for t, st in enumerate(full_states, 1):
            hf = hard_filters(st)

            # (b) Hard-filter disagreements
            for field, hval in hf.items():
                if not vals_equal(hval, gold.get(field)):
                    disagree_by_field[field] += 1
                    for tg in tags:
                        disagree_by_tag[tg] += 1
                    if not is_corr:
                        non_corr_disagrees.append(
                            (req["id"], t, field, hval, gold.get(field), tags, words[:t])
                        )
                    else:
                        f_final = final_state.field(field)
                        if f_final.corrected and t >= f_final.corrected_at:
                            post_new_corr_disagrees.append(
                                (req["id"], t, field, hval, gold.get(field), tags, words[:t])
                            )

            # (c) & (d) Search with hard_filters
            hits = cached_search(hf)
            is_unique_wrong = len(hits) == 1 and hits[0]["product_id"] != target
            is_unique_right = len(hits) == 1 and hits[0]["product_id"] == target
            is_committable_base = bool(hf) and (not st.marker_open) and (not st.any_pending)

            if is_unique_wrong and is_committable_base:
                for tg in tags:
                    risk_by_tag[tg] += 1
                if is_corr and t < first_marker_1based:
                    risk_before_marker += 1
                else:
                    risk_at_or_after_marker.append(
                        (req["id"], t, tags, words[:t], hf, hits[0]["product_id"], hits[0]["title"], target)
                    )
            elif is_unique_right and first_hit_t is None:
                first_hit_t = t

            # Stability windows W = 0, 1, 2, 3
            if is_committable_base:
                max_lc = max(st.field(f).last_changed for f in hf)
                stable_for = t - max_lc
            else:
                stable_for = -1

            for w in windows:
                if stable_for >= w:
                    if is_unique_wrong:
                        w_wrong_total[w] += 1
                        w_had_wrong[w] = True
                        for tg in tags:
                            w_wrong_by_tag[w][tg] += 1
                    elif is_unique_right and w_first_hit[w] is None and not w_had_wrong[w]:
                        w_first_hit[w] = t

        # Record (a)
        last_rep = report_filters(final_state)
        final_tot["ALL"] += 1
        for tg in tags:
            final_tot[tg] += 1
        for field in FILTER_FIELDS:
            if vals_equal(last_rep.get(field), gold.get(field)):
                final_ok["ALL"][field] += 1
                for tg in tags:
                    final_ok[tg][field] += 1

        # Record (d)
        oracle_shares.append((n - req["earliest"]) / n)
        if first_hit_t is not None:
            reached_count += 1
            first_target_words_left.append(n - first_hit_t)
            first_target_shares.append((n - first_hit_t) / n)
        else:
            first_target_words_left.append(0)
            first_target_shares.append(0.0)

        # Record W metrics
        for w in windows:
            if w_first_hit[w] is not None and not w_had_wrong[w]:
                w_safe_reqs[w] += 1
                w_words_left[w].append(n - w_first_hit[w])
                w_shares[w].append((n - w_first_hit[w]) / n)
            else:
                w_words_left[w].append(0)
                w_shares[w].append(0.0)

    print(f"=== (a) FINAL STATE report_filters accuracy on TUNE ({len(reqs)} requests) ===")
    header = f"{'tag':16} {'n':>4}  " + "  ".join(f"{f:>9}" for f in FILTER_FIELDS)
    print(header)
    for bucket in ("ALL",) + TAG_BUCKETS:
        cnt = final_tot[bucket]
        if not cnt:
            continue
        cols = "  ".join(f"{final_ok[bucket][f]/cnt:9.1%}" for f in FILTER_FIELDS)
        print(f"{bucket:16} {cnt:4d}  {cols}")

    print("\n=== (b) HARD-FILTER PRECISION disagreements (prefixes) ===")
    print("by field:", dict(disagree_by_field))
    print("by tag:  ", dict(disagree_by_tag))
    print(f"non-correction disagreements ({len(non_corr_disagrees)}):")
    for rid, t, field, hval, gval, tags, wslice in non_corr_disagrees:
        print(f"  [{rid} t={t} tags={tags}] {field}: hard={hval!r} != gold={gval!r} | {' '.join(wslice)}")
    print(f"correction disagreements at/after new value ({len(post_new_corr_disagrees)}):")
    for rid, t, field, hval, gval, tags, wslice in post_new_corr_disagrees:
        print(f"  [{rid} t={t} tags={tags}] {field}: hard={hval!r} != gold={gval!r} | {' '.join(wslice)}")

    total_risk = risk_before_marker + len(risk_at_or_after_marker)
    print(f"\n=== (c) RISK: unique wrong row from search(hard_filters) ({total_risk} prefixes) ===")
    print("by tag:", dict(risk_by_tag))
    print(f"  (i)  before marker appears: {risk_before_marker}")
    print(f"  (ii) at/after marker (or non-correction): {len(risk_at_or_after_marker)}")
    for rid, t, tags, wslice, hf, pid, title, target in risk_at_or_after_marker:
        print(
            f"    [{rid} t={t} tags={tags}] got {pid} ({title}) != {target} "
            f"| hard={hf} | {' '.join(wslice)}"
        )

    print("\n=== (d) POTENTIAL (tune split) ===")
    print(f"requests hitting unique target via hard_filters: {reached_count}/{len(reqs)} ({reached_count/len(reqs):.1%})")
    print(f"avg words before end: {statistics.mean(first_target_words_left):.2f}")
    print(
        f"potential earliness share: {statistics.mean(first_target_shares):.1%} "
        f"(oracle share: {statistics.mean(oracle_shares):.1%})"
    )

    print("\n=== STABILITY WINDOW TABLE (marker_open=False, t - max_last_changed >= W) ===")
    print(f"{'W':>2}  {'wrong_prefixes':>14}  {'wrong_by_tag':28}  {'safe_reqs':>11}  {'avg_words_left':>14}  {'earliness':>9}")
    for w in windows:
        tag_str = str(dict(w_wrong_by_tag[w]))
        print(
            f"{w:2d}  {w_wrong_total[w]:14d}  {tag_str:28}  "
            f"{w_safe_reqs[w]:4d}/{len(reqs):<6d}  {statistics.mean(w_words_left[w]):14.2f}  "
            f"{statistics.mean(w_shares[w]):8.1%}"
        )


if __name__ == "__main__":
    main()
