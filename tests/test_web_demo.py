"""Integration tests for demo.web_demo local HTTP server, sessions, gates, and budget."""
import http.client
import json
from pathlib import Path
import sys
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from demo.helpers import EXAMPLE_REQUESTS  # noqa: E402
from demo.web_demo import create_server  # noqa: E402


class TestWebDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = create_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def _request(
        self,
        method: str,
        path: str,
        body: bytes = b"",
        headers: dict = None,
        port: int = None,
    ) -> tuple:
        conn = http.client.HTTPConnection("127.0.0.1", port or self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, raw
        finally:
            conn.close()

    def _post_json(self, path: str, payload: dict, port: int = None) -> tuple:
        raw = json.dumps(payload).encode("utf-8")
        return self._request(
            "POST",
            path,
            body=raw,
            headers={"Content-Type": "application/json", "Content-Length": str(len(raw))},
            port=port,
        )

    def test_index_examples_summary_and_budget_endpoints(self) -> None:
        status, headers, raw = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("content-type", ""))
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertNotIn("access-control-allow-origin", headers)
        html_text = raw.decode("utf-8")
        self.assertIn("Anticipatory Shopping Agent", html_text)
        self.assertNotIn("innerHTML", html_text)

        st_ex, h_ex, r_ex = self._request("GET", "/api/examples")
        self.assertEqual(st_ex, 200)
        self.assertIn("application/json", h_ex.get("content-type", ""))
        self.assertEqual(h_ex.get("cache-control"), "no-store")
        self.assertNotIn("access-control-allow-origin", h_ex)
        ex_payload = json.loads(r_ex.decode("utf-8"))
        self.assertEqual(len(ex_payload["examples"]), 9)
        self.assertIsInstance(ex_payload["default_max_wasted"], int)

        st_sum, h_sum, r_sum = self._request("GET", "/api/summary")
        self.assertEqual(st_sum, 200)
        self.assertIn("application/json", h_sum.get("content-type", ""))
        self.assertEqual(h_sum.get("cache-control"), "no-store")
        self.assertIn("available", json.loads(r_sum.decode("utf-8")))

        st_bud, h_bud, r_bud = self._request("GET", "/api/budget")
        self.assertEqual(st_bud, 200)
        self.assertIn("application/json", h_bud.get("content-type", ""))
        self.assertEqual(h_bud.get("cache-control"), "no-store")
        self.assertIn("available", json.loads(r_bud.decode("utf-8")))

    def test_gates_confidence_determinism_and_session_parity(self) -> None:
        expected_gate_names = [
            "enough_hard_filters",
            "exactly_one_row",
            "no_open_marker",
            "nothing_pending",
            "no_negation",
            "no_conflict",
            "stable_long_enough",
            "soft_mentions_consistent",
            "search_budget_available",
            "not_already_committed",
        ]

        # Run all 8 core examples via both /api/run and /api/session and assert exact parity.
        for ex in EXAMPLE_REQUESTS:
            st1, h1, raw1 = self._post_json("/api/run", {"text": ex["text"]})
            self.assertEqual(st1, 200, f"failed on {ex['label']}: {raw1}")
            self.assertIn("application/json", h1.get("content-type", ""))
            self.assertEqual(h1.get("cache-control"), "no-store")
            data1 = json.loads(raw1.decode("utf-8"))

            commits = [s for s in data1["steps"] if s["commit"] is not None]
            self.assertLessEqual(len(commits), 1)
            if data1["committed_at"] is not None:
                self.assertGreaterEqual(data1["words_early"], 0)
            self.assertIsInstance(data1["committed_equals_final"], bool)
            self.assertIn("final_check", data1)
            self.assertIn("wasted_searches", data1)
            self.assertIn("budget_exhausted_at_word", data1)
            self.assertIn("baseline", data1)

            for step in data1["steps"]:
                self.assertIn("gates", step)
                self.assertIn("confidence", step)
                self.assertEqual([g["name"] for g in step["gates"]], expected_gate_names)
                self.assertGreaterEqual(step["confidence"], 0.0)
                self.assertLessEqual(step["confidence"], 1.0)
                for g in step["gates"]:
                    self.assertIsInstance(g["passed"], bool)
                    self.assertIsInstance(g["detail"], str)

            # Determinism: /api/run twice -> identical JSON
            st2, _, raw2 = self._post_json("/api/run", {"text": ex["text"]})
            self.assertEqual(st2, 200)
            self.assertEqual(json.loads(raw2.decode("utf-8")), data1)

            # Session API produces identical word events & final result as /api/run
            st_sess, _, raw_sess = self._post_json("/api/session", {})
            self.assertEqual(st_sess, 200)
            sid = json.loads(raw_sess.decode("utf-8"))["session_id"]

            sess_steps = []
            for w in ex["text"].split():
                st_w, _, raw_w = self._post_json(f"/api/session/{sid}/word", {"word": w})
                self.assertEqual(st_w, 200)
                sess_steps.append(json.loads(raw_w.decode("utf-8")))
            self.assertEqual(sess_steps, data1["steps"])

            st_fin, _, raw_fin = self._post_json(f"/api/session/{sid}/finish", {})
            self.assertEqual(st_fin, 200)
            self.assertEqual(json.loads(raw_fin.decode("utf-8")), data1)

            # Session is deleted after finish -> 404
            st_after, _, _ = self._post_json(f"/api/session/{sid}/finish", {})
            self.assertEqual(st_after, 404)

    def test_max_wasted_honoured_on_examples_and_budget_demo(self) -> None:
        _, _, r_ex = self._request("GET", "/api/examples")
        all_examples = json.loads(r_ex.decode("utf-8"))["examples"]

        for w_cap in (0, 3):
            for ex in all_examples:
                st, _, raw = self._post_json("/api/run", {"text": ex["text"], "max_wasted": w_cap})
                self.assertEqual(st, 200)
                res = json.loads(raw.decode("utf-8"))
                # Total counted searches <= W + 1 normally, or <= W + 2 when finish() runs guaranteed final search
                extra = 1 if res["final_check"]["extra_search_made"] else 0
                self.assertLessEqual(res["searches_total"], w_cap + 1 + extra, ex["label"])

        # Specifically verify example #9 ("Search budget demo") differs visibly between W=0 and W=3
        budget_text = all_examples[-1]["text"]
        _, _, r0 = self._post_json("/api/run", {"text": budget_text, "max_wasted": 0})
        _, _, r3 = self._post_json("/api/run", {"text": budget_text, "max_wasted": 3})
        d0 = json.loads(r0.decode("utf-8"))
        d3 = json.loads(r3.decode("utf-8"))
        self.assertIsNotNone(d0["budget_exhausted_at_word"])
        self.assertIsNone(d0["committed_at"])
        self.assertTrue(d0["final_check"]["extra_search_made"])
        self.assertIsNone(d3["budget_exhausted_at_word"])
        self.assertIsNotNone(d3["committed_at"])
        self.assertTrue(d3["final_check"]["reused_last_search"])
        self.assertEqual(d0["final"]["id"], d3["final"]["id"])

    def test_session_limits_expiry_and_404(self) -> None:
        srv = create_server("127.0.0.1", 0, session_timeout_sec=0.08, max_sessions=2, max_session_words=2)
        p = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # Unknown session id -> 404
            st_unk, _, _ = self._post_json("/api/session/deadbeef/word", {"word": "black"}, port=p)
            self.assertEqual(st_unk, 404)
            st_unk_fin, _, _ = self._post_json("/api/session/deadbeef/finish", {}, port=p)
            self.assertEqual(st_unk_fin, 404)

            # Concurrency limit (max 2) -> 3rd returns 429
            st1, _, r1 = self._post_json("/api/session", {}, port=p)
            st2, _, r2 = self._post_json("/api/session", {}, port=p)
            st3, _, _ = self._post_json("/api/session", {}, port=p)
            self.assertEqual(st1, 200)
            self.assertEqual(st2, 200)
            self.assertEqual(st3, 429)

            sid1 = json.loads(r1.decode("utf-8"))["session_id"]
            # Word cap (max 2 words) -> 3rd word returns 400
            self.assertEqual(self._post_json(f"/api/session/{sid1}/word", {"word": "black"}, port=p)[0], 200)
            self.assertEqual(self._post_json(f"/api/session/{sid1}/word", {"word": "caps"}, port=p)[0], 200)
            self.assertEqual(self._post_json(f"/api/session/{sid1}/word", {"word": "extra"}, port=p)[0], 400)

            # Finish sid1 frees a slot
            self.assertEqual(self._post_json(f"/api/session/{sid1}/finish", {}, port=p)[0], 200)

            # Idle timeout expiry -> 404
            sid2 = json.loads(r2.decode("utf-8"))["session_id"]
            time.sleep(0.12)
            self.assertEqual(self._post_json(f"/api/session/{sid2}/word", {"word": "black"}, port=p)[0], 404)
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=3)

    def test_rejects_bad_inputs_traversal_and_stays_alive(self) -> None:
        self.assertEqual(self._post_json("/api/run", {"text": "   "})[0], 400)

        big_body = json.dumps({"text": "x" * 5000}).encode("utf-8")
        st_big, _, _ = self._request(
            "POST",
            "/api/run",
            body=big_body,
            headers={"Content-Type": "application/json", "Content-Length": str(len(big_body))},
        )
        self.assertEqual(st_big, 413)

        self.assertEqual(self._post_json("/api/run", {"text": "a" * 601})[0], 400)
        self.assertEqual(self._post_json("/api/run", {"text": " ".join(["shoe"] * 101)})[0], 400)
        self.assertEqual(self._post_json("/api/run", {"text": "black shoes", "max_wasted": 11})[0], 400)
        self.assertEqual(self._post_json("/api/run", {"text": "black shoes", "max_wasted": True})[0], 400)

        for bad_path in ("/../AGENTS.md", "/static/../x", "/..\\AGENTS.md", "/demo/web_demo.py"):
            st_bad, _, _ = self._request("GET", bad_path)
            self.assertIn(st_bad, (400, 403, 404))

        xss_text = "<script>alert(1)</script> black shoes"
        st_xss, h_xss, r_xss = self._post_json("/api/run", {"text": xss_text})
        self.assertEqual(st_xss, 200)
        self.assertIn("application/json", h_xss.get("content-type", ""))
        self.assertEqual(json.loads(r_xss.decode("utf-8"))["words"][0], "<script>alert(1)</script>")

        # Server remains alive
        self.assertEqual(self._post_json("/api/run", {"text": "green Strydo running shoes size 9"})[0], 200)


if __name__ == "__main__":
    unittest.main()
