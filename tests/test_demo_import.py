"""Smoke tests for demo helpers and optional voice utilities (no Streamlit required)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from demo.helpers import EXAMPLE_REQUESTS, load_summary_numbers, run_trace  # noqa: E402
from demo.voice import WHISPER_MODEL_SIZES, detect_asr_backend, strip_asr_punctuation  # noqa: E402


class TestDemoImport(unittest.TestCase):
    def test_eight_examples_run_without_exception_and_commit_at_most_once(self) -> None:
        self.assertEqual(len(EXAMPLE_REQUESTS), 8)
        for i, ex in enumerate(EXAMPLE_REQUESTS):
            trace = run_trace(ex["text"], request_id=f"smoke-{i}")
            self.assertGreater(len(trace.steps), 0)
            self.assertIsNotNone(trace.final_pid, f"missing final_pid for {ex['label']}")
            commit_events = [s for s in trace.steps if s.committed_now]
            self.assertLessEqual(len(commit_events), 1, f"multiple commits on {ex['label']}")
            self.assertGreaterEqual(trace.total_searches, 1)

    def test_unpunctuated_asr_transcript_and_voice_helpers(self) -> None:
        raw = "need beige, oops, white Loomsy sneakers size 9 under three thousand for college please."
        no_punct = strip_asr_punctuation(raw)
        self.assertNotIn(",", no_punct)
        self.assertNotIn(".", no_punct)
        trace = run_trace(no_punct, request_id="asr-smoke")
        self.assertLessEqual(sum(1 for s in trace.steps if s.committed_now), 1)
        self.assertEqual(trace.final_pid, "P0083")

        backend = detect_asr_backend()
        self.assertIn(backend, (None, "faster_whisper", "whisper"))
        self.assertIn("base", WHISPER_MODEL_SIZES)

    def test_summary_numbers_and_no_src_demo_coupling(self) -> None:
        data = load_summary_numbers()
        if data is not None:
            for split in ("dev", "tune", "validation"):
                self.assertIn(split, data)
                self.assertIn("ours", data[split])
                self.assertIn("baseline", data[split])

        for py_file in (ROOT / "src").rglob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            self.assertNotIn("import demo", content, f"{py_file} imports demo")
            self.assertNotIn("from demo", content, f"{py_file} imports from demo")


if __name__ == "__main__":
    unittest.main()
