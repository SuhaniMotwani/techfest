"""Tooling: simulate A (fresh), B (punctuation), and C (cached-narrowing) policies on TUNE only."""
import collections
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
STARTER_KIT = ROOT / "starter_kit"
for p in (str(SRC_DIR), str(STARTER_KIT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from evaluate import P_WASTE, P_WRONG, W_CORRECT, W_EARLY  # noqa: E402
import search as sk_search  # noqa: E402
from agent.config import Settings  # noqa: E402
from agent.corrections import find_markers  # noqa: E402
from agent.extractor import Extractor, hard_filters  # noqa: E402
from agent.searcher import Searcher, narrow, resolve_final_answer  # noqa: E402
from agent.vocab import normalize_tokens  # noqa: E402

TUNE_PATH = ROOT / "outputs" / "splits" / "tune.jsonl"
TAG_BUCKETS = ("plain", "correction", "late_constraint", "code_mixed")
TRAIL_PUNCT = set(",.;?!")


class _SimTools:
    """Minimal tools shim for Searcher in policy_sim."""

    def search(self, query: str = "", filters: Optional[Dict[str, Any]] = None, k: int = 10) -> List[Dict[str, Any]]:
        return sk_search.search(query=query, filters=filters, k=k)


def req_tags(req: Dict[str, Any]) -> List[str]:
    tags = list(req.get("tags", []))
    return tags if tags else ["plain"]


def window_fixed(w: int) -> Callable[[List[str], Any, Dict[str, Any]], int]:
    """Fixed stability window W."""
    def _fn(words: List[str], st: Any, hf: Dict[str, Any]) -> int:
        return w
    return _fn


def window_punct(w_punct: int) -> Callable[[List[str], Any, Dict[str, Any]], int]:
    """W=1 unless the token setting the most recent hard-filter change ends in ,.;?!."""
    def _fn(words: List[str], st: Any, hf: Dict[str, Any]) -> int:
        max_lc = max(st.field(f).last_changed for f in hf)
        tok = words[max_lc - 1]
        return w_punct if (tok and tok[-1] in TRAIL_PUNCT) else 1
    return _fn


def rank_cached_rows(rows: List[Dict[str, Any]], query_text: str) -> str:
    """Rank locally narrowed rows identically to search.py (-token_overlap, price)."""
    if len(rows) == 1:
        return rows[0]["product_id"]
    q = set(sk_search.tokens(query_text))
    scored = []
    for p in rows:
        item_words = set(
            sk_search.tokens(
                " ".join(str(p[k]) for k in ("title", "brand", "category", "colour", "size", "description"))
            )
        )
        scored.append((-len(q & item_words), p["price"], p["product_id"]))
    scored.sort(key=lambda x: x[:2])
    return scored[0][2]


def score_request(
    req: Dict[str, Any],
    commits: List[Tuple[int, str]],
    final_pid: Optional[str],
    searches: int,
) -> Dict[str, Any]:
    """Score one request using exact weights imported from starter_kit/evaluate.py."""
    n = len(req["words"])
    target = req["target"]
    correct = final_pid == target
    wrong = sum(1 for _, c in commits if c != target)
    first_right = next((t for t, c in commits if c == target), None)
    early = (n - first_right) if (correct and not wrong and first_right is not None) else 0
    wasted = max(0, searches - 1)
    score = (
        (W_CORRECT + W_EARLY * early / n if correct else 0.0)
        - P_WRONG * wrong
        - P_WASTE * min(wasted, 10)
    )
    return {
        "id": req["id"],
        "tags": req_tags(req),
        "correct": correct,
        "wrong_commits": wrong,
        "early_share": early / n,
        "searches": searches,
        "wasted": wasted,
        "score": score,
    }


def simulate_fresh(
    req: Dict[str, Any],
    w_fn: Callable[[List[str], Any, Dict[str, Any]], int],
    min_fields: int,
    ext: Extractor,
) -> Tuple[Dict[str, Any], Optional[Tuple[int, Dict[str, Any], str]]]:
    """Fresh-search simulation (variants A and B) sharing resolve_final_answer."""
    ext.reset()
    words = req["words"]
    searcher = Searcher(_SimTools(), Settings(max_searches_per_request=99))
    commits: List[Tuple[int, str]] = []
    current_commit: Optional[str] = None
    first_commit_info: Optional[Tuple[int, Dict[str, Any], str]] = None
    final_state = None

    for t, word in enumerate(words, 1):
        st = ext.push(word)
        final_state = st
        hf = hard_filters(st)

        if hf != searcher.last_filters and len(hf) >= min_fields:
            searcher.search(hf, k=2)

        if (
            not commits
            and searcher.last_filters == hf
            and len(hf) >= min_fields
            and len(searcher.last_hits) == 1
            and not st.marker_open
            and not st.any_pending
        ):
            max_lc = max(st.field(f).last_changed for f in hf)
            if (t - max_lc) >= w_fn(words, st, hf):
                pid = searcher.last_hits[0]["product_id"]
                if pid != current_commit:
                    current_commit = pid
                    commits.append((t, pid))
                    first_commit_info = (t, dict(hf), pid)

    assert final_state is not None
    final_hf = hard_filters(final_state)
    query_text = " ".join(normalize_tokens(words))
    final_pid = resolve_final_answer(
        searcher,
        final_hf,
        query_text=query_text,
        fallback_pid=current_commit,
        k=10,
    )

    res = score_request(req, commits, final_pid, searcher.searches_made)
    return res, first_commit_info


def simulate_cached_narrow(
    req: Dict[str, Any],
    w_fn: Callable[[List[str], Any, Dict[str, Any]], int],
    f0: int,
    ext: Extractor,
) -> Tuple[Dict[str, Any], bool]:
    """Cached-narrowing simulation (variant C). Returns (score_dict, did_re_search)."""
    ext.reset()
    words = req["words"]
    searches = 0
    observe_searches = 0
    cache_base_filters: Optional[Dict[str, Any]] = None
    cache_base_rows: Optional[List[Dict[str, Any]]] = None
    last_hf: Dict[str, Any] = {}
    current_rows: List[Dict[str, Any]] = []
    commits: List[Tuple[int, str]] = []
    current_commit: Optional[str] = None
    final_state = None

    for t, word in enumerate(words, 1):
        st = ext.push(word)
        final_state = st
        hf = hard_filters(st)

        changed_or_removed = any(k not in hf or hf[k] != v for k, v in last_hf.items())
        if len(hf) == 0:
            current_rows = []
            if changed_or_removed:
                cache_base_filters = None
                cache_base_rows = None
        elif cache_base_filters is None:
            if len(hf) >= f0:
                cache_base_filters = dict(hf)
                cache_base_rows = sk_search.search("", hf, k=2000)
                searches += 1
                observe_searches += 1
                current_rows = cache_base_rows
            else:
                current_rows = []
        elif changed_or_removed:
            if len(hf) >= f0:
                cache_base_filters = dict(hf)
                cache_base_rows = sk_search.search("", hf, k=2000)
                searches += 1
                observe_searches += 1
                current_rows = cache_base_rows
            else:
                cache_base_filters = None
                cache_base_rows = None
                current_rows = []
        else:
            assert cache_base_rows is not None
            current_rows = narrow(cache_base_rows, hf)

        last_hf = dict(hf)

        if (
            not commits
            and cache_base_filters is not None
            and len(hf) >= f0
            and len(current_rows) == 1
            and not st.marker_open
            and not st.any_pending
        ):
            max_lc = max(st.field(f).last_changed for f in hf)
            if (t - max_lc) >= w_fn(words, st, hf):
                pid = current_rows[0]["product_id"]
                if pid != current_commit:
                    current_commit = pid
                    commits.append((t, pid))

    assert final_state is not None
    final_hf = hard_filters(final_state)
    query_text = " ".join(normalize_tokens(words))
    final_pid: Optional[str] = None

    cache_covers = (
        cache_base_filters is not None
        and cache_base_rows is not None
        and all(final_hf.get(k) == v for k, v in cache_base_filters.items())
    )
    if cache_covers and len(current_rows) >= 1:
        final_pid = rank_cached_rows(current_rows, query_text)
    else:
        cand_filters = dict(final_hf)
        for drop in (None, "max_price", "size", "colour", "brand", "category"):
            if drop is not None:
                if drop not in cand_filters:
                    continue
                cand_filters.pop(drop, None)
            if not cand_filters:
                continue
            hits = sk_search.search(query_text, cand_filters, k=1)
            searches += 1
            if hits:
                final_pid = hits[0]["product_id"]
                break

    return score_request(req, commits, final_pid or current_commit, searches), (observe_searches > 1)


def summarise(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    return {
        "acc": sum(1 for r in rows if r["correct"]) / n,
        "req_wrong": sum(1 for r in rows if r["wrong_commits"] > 0),
        "wrong": sum(r["wrong_commits"] for r in rows),
        "early": sum(r["early_share"] for r in rows) / n,
        "searches": sum(r["searches"] for r in rows) / n,
        "wasted": sum(r["wasted"] for r in rows) / n,
        "score": 100.0 * sum(r["score"] for r in rows) / n,
    }


def print_row(label: str, rows: List[Dict[str, Any]]) -> None:
    s = summarise(rows)
    tag_scores = []
    for tg in TAG_BUCKETS:
        trows = [r for r in rows if tg in r["tags"]]
        tag_scores.append(summarise(trows)["score"] if trows else 0.0)
    print(
        f"{label:28} {s['acc']:5.3f} {s['req_wrong']:4d} {s['wrong']:5d} "
        f"{s['early']:5.1%} {s['searches']:5.2f} {s['wasted']:6.2f} {s['score']:6.1f}  "
        + "  ".join(f"{ts:6.1f}" for ts in tag_scores)
    )


def describe_wrong_commit(
    req: Dict[str, Any],
    commit_t: int,
    hf: Dict[str, Any],
    pid: str,
) -> None:
    """Print detailed context and marker position relative to the wrong commit."""
    words = req["words"]
    markers = find_markers(words)
    marker_pos = [(m.phrase, m.start + 1, m.end) for m in markers]
    st_at_c = Extractor()
    st_c = None
    for w in words[:commit_t]:
        st_c = st_at_c.push(w)
    assert st_c is not None
    max_lc = max(st_c.field(f).last_changed for f in hf)
    last_tok = words[max_lc - 1]
    rel = (
        f"marker at 1-based {marker_pos[0][1]}..{marker_pos[0][2]} ({marker_pos[0][0]!r}) "
        f"appears AFTER commit t={commit_t} (gap={marker_pos[0][1] - commit_t} words)"
        if marker_pos and marker_pos[0][1] > commit_t
        else f"markers={marker_pos}"
    )
    print(
        f"  [{req['id']} tags={req['tags']}] commit_t={commit_t}, got={pid} != {req['target']}, "
        f"last_changed={max_lc} ({last_tok!r})\n"
        f"    hard_filters={hf}\n"
        f"    {rel}\n"
        f"    words={words}"
    )


def main() -> None:
    if not TUNE_PATH.is_file():
        raise FileNotFoundError(f"Missing {TUNE_PATH}. Run scripts/make_splits.py first.")

    with open(TUNE_PATH, encoding="utf-8") as fh:
        reqs = [json.loads(line) for line in fh if line.strip()]

    ext = Extractor()
    print(
        f"Policy simulation on TUNE ({len(reqs)} requests) "
        f"[W_CORRECT={W_CORRECT}, W_EARLY={W_EARLY}, P_WRONG={P_WRONG}, P_WASTE={P_WASTE}]"
    )
    header = (
        f"{'Variant':28} {'acc':>5} {'reqW':>4} {'wrong':>5} {'early':>6} {'srch':>5} {'waste':>6} {'SCORE':>6}  "
        + "  ".join(f"{t[:6]:>6}" for t in TAG_BUCKETS)
    )
    print(header)

    # A) Fresh-search mode: W in {1, 2}, MIN_FIELDS in {2, 3, 4}
    for w in (1, 2):
        for mf in (2, 3, 4):
            rows = [simulate_fresh(req, window_fixed(w), mf, ext)[0] for req in reqs]
            print_row(f"A: W={w}, MF={mf}", rows)

    # B) Punctuation-tightened window: W=1 else W_punct in {2, 3}, MIN_FIELDS in {2, 3, 4}
    for wp in (2, 3):
        for mf in (2, 3, 4):
            rows = [simulate_fresh(req, window_punct(wp), mf, ext)[0] for req in reqs]
            print_row(f"B: W=1/punct={wp}, MF={mf}", rows)

    # C) Cached-narrowing mode: F0 in {1, 2} crossed with A (W=1,2) and B (W_punct=2,3)
    c_stats: List[Tuple[str, int, Dict[int, int]]] = []
    for f0 in (1, 2):
        for w_label, w_fn in (
            ("W=1", window_fixed(1)),
            ("W=2", window_fixed(2)),
            ("W=1/p2", window_punct(2)),
            ("W=1/p3", window_punct(3)),
        ):
            out_pairs = [simulate_cached_narrow(req, w_fn, f0, ext) for req in reqs]
            rows = [r for r, _ in out_pairs]
            re_cnt = sum(1 for _, rs in out_pairs if rs)
            srch_dist = dict(sorted(collections.Counter(r["searches"] for r in rows).items()))
            label = f"C: F0={f0}, {w_label}"
            print_row(label, rows)
            c_stats.append((label, re_cnt, srch_dist))

    # 3(a) Wrong requests in A with W=1, MIN_FIELDS=4
    print("\n=== 3(a) Wrong commits in A (W=1, MIN_FIELDS=4) ===")
    for req in reqs:
        res, cinfo = simulate_fresh(req, window_fixed(1), 4, ext)
        if res["wrong_commits"] > 0 and cinfo is not None:
            describe_wrong_commit(req, cinfo[0], cinfo[1], cinfo[2])

    # 3(b) Wrong requests at W=0, MIN_FIELDS=4 whose last_changed token has NO punctuation
    print("\n=== 3(b) Wrong commits at W=0, MIN_FIELDS=4 with NO trailing punctuation on last_changed ===")
    cnt_3b = 0
    for req in reqs:
        res, cinfo = simulate_fresh(req, window_fixed(0), 4, ext)
        if res["wrong_commits"] > 0 and cinfo is not None:
            commit_t, hf, pid = cinfo
            st_c = Extractor()
            st_obj = None
            for w in req["words"][:commit_t]:
                st_obj = st_c.push(w)
            assert st_obj is not None
            max_lc = max(st_obj.field(f).last_changed for f in hf)
            last_tok = req["words"][max_lc - 1]
            if not last_tok or last_tok[-1] not in TRAIL_PUNCT:
                cnt_3b += 1
                describe_wrong_commit(req, commit_t, hf, pid)
    print(f"Total 3(b): {cnt_3b}")

    # 4. Cached-narrowing re-search counts and search distributions
    print("\n=== 4. Cached-narrowing re-search counts and searches/request distribution ===")
    for label, re_cnt, srch_dist in c_stats:
        print(f"  {label:20} | re-searched: {re_cnt}/{len(reqs)} | searches dist: {srch_dist}")


if __name__ == "__main__":
    main()
