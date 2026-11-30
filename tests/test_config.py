"""Unit tests for agent.config (isolated from real .env)."""
from dataclasses import FrozenInstanceError
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.config import REPO_ROOT, Settings, load_settings  # noqa: E402


class TestConfig(unittest.TestCase):
    def test_repo_root_independent_of_cwd(self) -> None:
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.chdir(tmp)
                self.assertEqual(REPO_ROOT, ROOT)
            finally:
                os.chdir(old_cwd)

    def test_defaults_and_frozen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            s = load_settings(env_path=Path(tmp) / "missing.env", environ={})
        self.assertEqual(s.use_llm, False)
        self.assertEqual(s.llm_provider, "")
        self.assertEqual(s.llm_model, "")
        self.assertEqual(s.llm_api_key, "")
        self.assertEqual(s.min_fields, 4)
        self.assertEqual(s.stable_words, 1)
        self.assertEqual(s.stable_words_punct, 2)
        self.assertEqual(s.max_searches_per_request, 10)
        self.assertEqual(s.random_seed, 42)
        with self.assertRaises(FrozenInstanceError):
            s.random_seed = 99  # type: ignore[misc]

    def test_dotenv_parsing_and_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env.test"
            env_file.write_text(
                "\n"
                "# comment line\n"
                "USE_LLM = true\n"
                'LLM_PROVIDER="openai"\n'
                "LLM_MODEL = 'gpt-4o-mini'\n"
                "LLM_API_KEY=super-secret-value\n"
                "MIN_FIELDS=3\n"
                "STABLE_WORDS=2\n"
                "STABLE_WORDS_PUNCT=3\n"
                "MAX_SEARCHES_PER_REQUEST=5\n"
                "RANDOM_SEED=7\n"
                "INVALID_LINE_WITHOUT_EQUALS\n",
                encoding="utf-8",
            )
            s_file = load_settings(env_path=env_file, environ={})
            self.assertTrue(s_file.use_llm)
            self.assertEqual(s_file.llm_provider, "openai")
            self.assertEqual(s_file.llm_model, "gpt-4o-mini")
            self.assertEqual(s_file.llm_api_key, "super-secret-value")
            self.assertEqual(s_file.min_fields, 3)
            self.assertEqual(s_file.stable_words, 2)
            self.assertEqual(s_file.stable_words_punct, 3)
            self.assertEqual(s_file.max_searches_per_request, 5)
            self.assertEqual(s_file.random_seed, 7)

            # Environment variables override .env
            s_env = load_settings(
                env_path=env_file,
                environ={
                    "USE_LLM": "false",
                    "STABLE_WORDS": "4",
                    "RANDOM_SEED": "123",
                },
            )
            self.assertFalse(s_env.use_llm)
            self.assertEqual(s_env.stable_words, 4)
            self.assertEqual(s_env.random_seed, 123)
            self.assertEqual(s_env.llm_provider, "openai")

    def test_bad_values_fall_back_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env.bad"
            env_file.write_text(
                "USE_LLM=maybe\n"
                "MIN_FIELDS=not_an_int\n"
                "STABLE_WORDS=three\n"
                "MAX_SEARCHES_PER_REQUEST=1.5\n"
                "RANDOM_SEED=xyz\n",
                encoding="utf-8",
            )
            s = load_settings(env_path=env_file, environ={})
            defaults = Settings()
            self.assertEqual(s.use_llm, defaults.use_llm)
            self.assertEqual(s.min_fields, defaults.min_fields)
            self.assertEqual(s.stable_words, defaults.stable_words)
            self.assertEqual(s.max_searches_per_request, defaults.max_searches_per_request)
            self.assertEqual(s.random_seed, defaults.random_seed)

    def test_repr_hides_api_key(self) -> None:
        secret = "sk-test-1234567890"
        s = Settings(llm_api_key=secret)
        text = repr(s)
        self.assertNotIn(secret, text)
        self.assertIn("llm_api_key='***'", text)
        self.assertIn("llm_api_key=''", repr(Settings()))


if __name__ == "__main__":
    unittest.main()
