"""Unit tests for agent.policy, agent.searcher.Searcher, and agent.agent.Agent."""
from pathlib import Path
import sys
import unittest
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.agent import Agent  # noqa: E402
from agent.config import Settings  # noqa: E402
from agent.extractor import extract  # noqa: E402
from agent.policy import decide  # noqa: E402
from agent.searcher import Searcher  # noqa: E402


class FakeTools:
    """Fake tools object recording every search call over an invented mini-catalogue."""

    def __init__(self, rows: Optional[List[Dict[str, Any]]] = None) -> None:
        self.rows = rows or [
            {
                "product_id": "P9001",
                "title": "Fake Black Running Shoes",
                "brand": "Pacevo",
                "category": "running shoes",
                "colour": "black",
                "size": "9",
                "price": 3200,
                "description": "Black running shoes",
            },
            {
                "product_id": "P9002",
                "title": "Fake Grey Running Shoes",
                "brand": "Pacevo",
                "category": "running shoes",
                "colour": "grey",
                "size": "9",
                "price": 3200,
                "description": "Grey running shoes",
            },
            {
                "product_id": "P9003",
                "title": "Fake Navy Sandals",
                "brand": "Strydo",
                "category": "sandals",
                "colour": "navy",
                "size": "8",
                "price": 900,
                "description": "Navy sandals",
            },
        ]
        self.calls: List[Dict[str, Any]] = []

    @property
    def search_count(self) -> int:
        return len(self.calls)

    def search(
        self,
        query: str = "",
        filters: Optional[Dict[str, Any]] = None,
        k: int = 10,
    ) -> List[Dict[str, Any]]:
        self.calls.append({"query": query, "filters": dict(filters or {}), "k": k})
        f = filters or {}
        hits = []
        for r in self.rows:
            ok = True
            for key in ("category", "colour", "size", "brand"):
                if key in f and f[key] is not None and str(r[key]).lower() != str(f[key]).lower():
                    ok = False
                    break
            if ok and f.get("max_price") is not None and r["price"] > f["max_price"]:
                ok = False
            if ok:
                hits.append(dict(r))
        return hits[:k]


class TestPolicyAndAgent(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = Settings(
            min_fields=4,
            stable_words=1,
            stable_words_punct=2,
            early_search_k=2,
            max_searches_per_request=10,
        )

    def test_decide_commit_when_unique_and_stable(self) -> None:
        words = ["black", "Pacevo", "running", "shoes", "size", "9", "please"]
        st = extract(words)
        hit = [{"product_id": "P9001", "category": "running shoes", "colour": "black", "size": "9", "brand": "Pacevo", "price": 3200}]
        # At t=6 (same word as last_changed=6), unstable
        d_wait = decide(st, 6, hit, self.settings)
        self.assertFalse(d_wait.commit)
        self.assertEqual(d_wait.reason, "unstable")
        # At t=7 (1 word stable, no punct), commits
        d_go = decide(st, 7, hit, self.settings)
        self.assertTrue(d_go.commit)
        self.assertEqual(d_go.product_id, "P9001")
        self.assertEqual(d_go.reason, "commit")

    def test_decide_waits_on_marker_open_pending_and_punct(self) -> None:
        hit = [{"product_id": "P9001", "category": "running shoes", "colour": "black", "size": "9", "brand": "Pacevo", "price": 3200}]

        st_marker = extract(["black", "Pacevo", "running", "shoes", "size", "9", "oops,"])
        d_m = decide(st_marker, 7, hit, self.settings)
        self.assertFalse(d_m.commit)
        self.assertEqual(d_m.reason, "marker_open")

        st_pend = extract(["black", "Pacevo", "running", "shoes", "size", "9", "under", "two"])
        d_p = decide(st_pend, 8, hit, self.settings)
        self.assertFalse(d_p.commit)
        self.assertEqual(d_p.reason, "pending")

        # Trailing punctuation on last_changed ("9,") requires STABLE_WORDS_PUNCT=2
        st_punct = extract(["black", "Pacevo", "running", "shoes", "size", "9,", "now"])
        self.assertFalse(decide(st_punct, 7, hit, self.settings).commit)
        self.assertEqual(decide(st_punct, 7, hit, self.settings).reason, "unstable")
        st_punct2 = extract(["black", "Pacevo", "running", "shoes", "size", "9,", "now", "please"])
        self.assertTrue(decide(st_punct2, 8, hit, self.settings).commit)

    def test_decide_waits_when_soft_mention_or_min_price_contradicts_row(self) -> None:
        # Low-confidence colour "mustard" (yellow) contradicts a black row
        st_soft_col = extract(["mustard", "Pacevo", "running", "shoes", "size", "9", "under", "4000", "please"])
        row_black = [{"product_id": "P9001", "category": "running shoes", "colour": "black", "size": "9", "brand": "Pacevo", "price": 3200}]
        d_col = decide(st_soft_col, 9, row_black, self.settings)
        self.assertFalse(d_col.commit)
        self.assertEqual(d_col.reason, "contradicts_soft_colour")

        # Candidate-set category "shoes" contradicts a sandals row (with 3 hard fields: colour, brand, max_price)
        st_soft_cat = extract(["shoes", "navy", "Strydo", "under", "1000", "please"])
        row_sandals = [{"product_id": "P9003", "category": "sandals", "colour": "navy", "size": "8", "brand": "Strydo", "price": 900}]
        d_cat = decide(st_soft_cat, 6, row_sandals, Settings(min_fields=3, stable_words=1))
        self.assertFalse(d_cat.commit)
        self.assertEqual(d_cat.reason, "contradicts_soft_category")

        # min_price contradicts cheaper row
        st_min = extract(["black", "Pacevo", "running", "shoes", "size", "9", "over", "5000", "please"])
        d_min = decide(st_min, 9, row_black, self.settings)
        self.assertFalse(d_min.commit)
        self.assertEqual(d_min.reason, "contradicts_min_price")

    def test_agent_commits_once_resets_and_finish_reuses_cache(self) -> None:
        tools = FakeTools()
        agent = Agent(tools, settings=self.settings)

        # Request 1: commits once early, later correction updates finish() without re-committing
        agent.start("req-1")
        commits = []
        for w in ["black", "Pacevo", "running", "shoes", "size", "9", "now", "oops", "grey", "please"]:
            out = agent.observe(w)
            if isinstance(out, dict) and out.get("commit"):
                commits.append(out["commit"])
        self.assertEqual(commits, ["P9001"])  # committed at most once
        final1 = agent.finish()
        self.assertEqual(final1, "P9002")  # finish() fixes answer independently of early commit

        # Request 2: start() resets all state, and finish() reuses cache when filters unchanged
        tools.calls.clear()
        agent.start("req-2")
        commits2 = []
        for w in ["navy", "Strydo", "sandals", "size", "8", "please"]:
            out = agent.observe(w)
            if isinstance(out, dict) and out.get("commit"):
                commits2.append(out["commit"])
        self.assertEqual(commits2, ["P9003"])
        count_before_finish = tools.search_count
        self.assertEqual(count_before_finish, 1)
        final2 = agent.finish()
        self.assertEqual(final2, "P9003")
        self.assertEqual(tools.search_count, count_before_finish)  # reused cache, 0 extra searches!

    def test_finish_runs_one_search_when_filters_changed_or_below_min_fields(self) -> None:
        tools = FakeTools()
        agent = Agent(tools, settings=self.settings)
        agent.start("req-3")
        for w in ["navy", "Strydo", "sandals"]:
            self.assertIsNone((agent.observe(w) or {}).get("commit"))
        self.assertEqual(tools.search_count, 0)  # < MIN_FIELDS during observe
        final = agent.finish()
        self.assertEqual(final, "P9003")
        self.assertEqual(tools.search_count, 1)  # one verification search in finish()

    def test_searcher_respects_search_cap(self) -> None:
        tools = FakeTools()
        cap_settings = Settings(max_searches_per_request=2)
        searcher = Searcher(tools, cap_settings)
        searcher.search({"brand": "Pacevo"}, k=2)
        searcher.search({"brand": "Strydo"}, k=2)
        third = searcher.search({"colour": "black"}, k=2)
        self.assertEqual(third, [])
        self.assertEqual(tools.search_count, 2)
        self.assertEqual(searcher.searches_made, 2)

    def test_shirt_and_dress_conflict_waits_with_no_commit(self) -> None:
        rows = [
            {
                "product_id": "P9101",
                "title": "Pacevo Classic Dress",
                "brand": "Pacevo",
                "category": "dresses",
                "colour": "black",
                "size": "M",
                "price": 1400,
                "description": "Black dress",
            },
            {
                "product_id": "P9102",
                "title": "Pacevo Classic Shirt",
                "brand": "Pacevo",
                "category": "shirts",
                "colour": "black",
                "size": "M",
                "price": 1200,
                "description": "Black shirt",
            },
        ]
        tools = FakeTools(rows=rows)
        agent = Agent(tools, settings=self.settings)
        agent.start("req-conflict")
        commits = []
        for w in ["looking", "for", "a", "shirt", "and", "a", "dress", "from", "Pacevo", "black", "size", "M", "under", "2000", "please"]:
            out = agent.observe(w)
            if isinstance(out, dict) and out.get("commit"):
                commits.append(out["commit"])
        self.assertEqual(commits, [])

    def test_gates_readiness_confidence_emission_and_w_zero_finish_allowed(self) -> None:
        from agent.config import load_settings
        import tempfile

        hit = [{"product_id": "P9001", "category": "running shoes", "colour": "black", "size": "9", "brand": "Pacevo", "price": 3200}]
        st = extract(["black", "Pacevo", "running", "shoes", "size", "9", "please"])
        d_go = decide(st, 7, hit, self.settings)
        self.assertEqual(len(d_go.gates), 10)
        self.assertTrue(all(g.passed for g in d_go.gates))
        self.assertAlmostEqual(d_go.readiness, 1.0)

        # W=0 maps to max_searches_per_request=1; finish() still resolves accurately via allow_over_budget=True
        with tempfile.TemporaryDirectory() as tmp:
            s0 = load_settings(env_path=Path(tmp) / "missing.env", environ={"MAX_WASTED_SEARCHES": "0"})
        self.assertEqual(s0.max_wasted_searches, 0)
        self.assertEqual(s0.max_searches_per_request, 1)

        tools = FakeTools()
        ag = Agent(tools, settings=s0)
        ag.start("req-w0")
        # 4 fields -> 1 early search hits both black/grey if grey isn't specified? Wait: FakeTools has P9001 black & P9002 grey
        # Feed 4 fields yielding >1 row (Pacevo running shoes size 9 under 4000), then late colour black!
        emissions = []
        for w in ["Pacevo", "running", "shoes", "size", "9", "under", "4000", "black", "please"]:
            out = ag.observe(w)
            if out is not None:
                emissions.append(out)
        self.assertTrue(any("confidence" in e for e in emissions if isinstance(e, dict)))
        # Early search cap W+1=1 spent on word 7, late "black" blocked from early search, finish() runs 2nd search & answers P9001
        self.assertEqual(ag.finish(), "P9001")
        self.assertEqual(tools.search_count, 2)


if __name__ == "__main__":
    unittest.main()
