"""Deterministic 2,000-request fuzz suite and error-degradation tests for Agent."""
from pathlib import Path
import random
import sys
import unittest
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
STARTER_KIT = ROOT / "starter_kit"
for p in (str(SRC_DIR), str(STARTER_KIT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import search as sk_search  # noqa: E402
from agent.agent import Agent  # noqa: E402


class CountingTools:
    """Real-catalogue tools wrapper enforcing and counting every search call."""

    def __init__(self) -> None:
        self.searches = 0

    def search(
        self,
        query: str = "",
        filters: Optional[Dict[str, Any]] = None,
        k: int = 10,
    ) -> List[Dict[str, Any]]:
        self.searches += 1
        return sk_search.search(query=query, filters=filters, k=k)

    def record_search(self, n: int = 1) -> None:
        self.searches += n


class RaisingTools:
    """Tools mock that raises after an optional number of calls."""

    def __init__(self, fail_after: int = 0) -> None:
        self.fail_after = fail_after
        self.searches = 0

    def search(
        self,
        query: str = "",
        filters: Optional[Dict[str, Any]] = None,
        k: int = 10,
    ) -> List[Dict[str, Any]]:
        self.searches += 1
        if self.searches > self.fail_after:
            raise RuntimeError("simulated search backend failure")
        return [
            {
                "product_id": "P0001",
                "title": "Stub Shoe",
                "brand": "Strydo",
                "category": "running shoes",
                "colour": "green",
                "size": "7",
                "price": 5599,
                "description": "Stub",
            }
        ]


class TestFuzz(unittest.TestCase):
    def test_2000_random_fuzz_requests_and_determinism(self) -> None:
        cat = sk_search.load_catalogue()
        valid_pids = {r["product_id"] for r in cat}
        vocab_tokens = sorted(
            {
                w
                for r in cat
                for w in (r["category"].split() + [r["colour"]] + r["brand"].split() + [r["size"]])
                if w
            }
        )
        junk_tokens: List[Any] = [
            "", "   ", "\t\n", "...", "—", ",,,", "??!!",
            "a" * 10000, "9" * 10000, "👟", "🔥🛍️", "जूते", "काला",
            "\x00red\x07", "\x1b[31mblue", None, 123, 45.6,
            "0", "42", "999999", "size", "UK", "waist", "under", "max",
            "oops", "sorry,", "nahi", "no,", "change", "that", "to",
            "not", "anything", "but", "without", "please", "thanks",
        ]
        pool = vocab_tokens + junk_tokens

        rng = random.Random(42)
        tools = CountingTools()
        agent = Agent(tools)

        def run_once(req_id: str, words: List[Any]) -> tuple:
            tools.searches = 0
            agent.start(req_id)
            commits = []
            outputs = []
            for w in words:
                out = agent.observe(w)
                outputs.append(out)
                if isinstance(out, dict) and out.get("commit"):
                    commits.append(out["commit"])
            final = agent.finish()
            return outputs, commits, final, tools.searches

        for i in range(2000):
            if i < 20:
                length = 300
            else:
                length = rng.randint(1, 25)
            words = [rng.choice(pool) for _ in range(length)]
            if i % 5 == 0 and length >= 2:
                words[0] = rng.choice(["oops", "sorry", "nahi", "not"])
                words[-1] = rng.choice(["oops", "make", "change", "saadhe"])
            if i % 7 == 0 and length >= 4:
                tok = rng.choice(pool)
                words[1] = tok
                words[2] = tok

            out1, commits1, final1, srch1 = run_once(f"fuzz-{i}", words)
            self.assertLessEqual(len(commits1), 1, f"multiple commits on fuzz-{i}")
            self.assertLessEqual(srch1, 11, f"search cap exceeded on fuzz-{i}")
            if final1 is not None:
                self.assertIn(final1, valid_pids, f"invalid product_id on fuzz-{i}")
            self.assertEqual(agent.stats["request_degraded_events"], 0, f"degraded on fuzz-{i}")

            # Re-running same request on the same Agent must give identical outputs
            if i % 10 == 0:
                out2, commits2, final2, srch2 = run_once(f"fuzz-{i}-repeat", words)
                self.assertEqual(out1, out2)
                self.assertEqual(commits1, commits2)
                self.assertEqual(final1, final2)
                self.assertEqual(srch1, srch2)

    def test_tools_search_exception_degrades_gracefully(self) -> None:
        tools = RaisingTools(fail_after=0)
        agent = Agent(tools)
        agent.start("fail-1")
        for w in ["green", "Strydo", "running", "shoes", "size", "7", "please"]:
            out = agent.observe(w)
            if out is not None:
                self.assertNotIn("commit", out)
        final = agent.finish()
        self.assertIsNone(final)
        self.assertTrue(agent.stats["degraded"])
        self.assertGreaterEqual(agent.stats["degraded_events"], 1)

        # Next request clears degraded flag via start()
        tools_ok = CountingTools()
        agent_ok = Agent(tools_ok)
        agent_ok.start("ok-1")
        self.assertFalse(agent_ok.stats["degraded"])
        agent.start("cleared-1")
        self.assertFalse(agent.stats["degraded"])
        self.assertEqual(agent.stats["request_degraded_events"], 0)


if __name__ == "__main__":
    unittest.main()
