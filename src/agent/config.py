"""Configuration loader for agent settings and environment variables."""
from dataclasses import dataclass
import math
import os
from pathlib import Path
from typing import Dict, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for the shopping agent."""

    use_llm: bool = False
    llm_provider: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    min_fields: int = 4
    stable_words: int = 1
    stable_words_punct: int = 2
    early_search_k: int = 2
    max_searches_per_request: int = 10
    random_seed: int = 42

    @property
    def max_wasted_searches(self) -> int:
        """Maximum wasted searches allowed before finish() fallback (total cap - 1)."""
        return max(0, self.max_searches_per_request - 1)

    def __repr__(self) -> str:
        masked_key = "***" if self.llm_api_key else ""
        return (
            f"Settings(use_llm={self.use_llm!r}, "
            f"llm_provider={self.llm_provider!r}, "
            f"llm_model={self.llm_model!r}, "
            f"llm_api_key={masked_key!r}, "
            f"min_fields={self.min_fields!r}, "
            f"stable_words={self.stable_words!r}, "
            f"stable_words_punct={self.stable_words_punct!r}, "
            f"early_search_k={self.early_search_k!r}, "
            f"max_searches_per_request={self.max_searches_per_request!r}, "
            f"random_seed={self.random_seed!r})"
        )


def _parse_dotenv(env_path: Path) -> Dict[str, str]:
    """Parse KEY=VALUE lines from a .env file, ignoring blanks and # comments."""
    parsed: Dict[str, str] = {}
    if not env_path.is_file():
        return parsed
    with open(env_path, encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            if not key:
                continue
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            parsed[key] = val
    return parsed


def _parse_bool(raw: Optional[str], default: bool) -> bool:
    if raw is None:
        return default
    norm = raw.strip().lower()
    if norm in ("true", "1", "yes", "on"):
        return True
    if norm in ("false", "0", "no", "off"):
        return False
    return default


def _parse_float(raw: Optional[str], default: float) -> float:
    if raw is None:
        return default
    try:
        val = float(raw.strip())
    except ValueError:
        return default
    return val if math.isfinite(val) else default


def _parse_int(raw: Optional[str], default: int) -> int:
    if raw is None:
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def load_settings(
    env_path: Optional[Path] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Settings:
    """Load Settings from os.environ overriding an optional .env file at repo root."""
    defaults = Settings()
    target_env = REPO_ROOT / ".env" if env_path is None else env_path
    file_vals = _parse_dotenv(target_env)
    env_vals = os.environ if environ is None else environ

    def get_raw(key: str) -> Optional[str]:
        if key in env_vals:
            return env_vals[key]
        return file_vals.get(key)

    raw_wasted = env_vals.get("MAX_WASTED_SEARCHES")
    if raw_wasted is None and "MAX_SEARCHES_PER_REQUEST" not in env_vals:
        raw_wasted = file_vals.get("MAX_WASTED_SEARCHES")
    if raw_wasted is not None:
        wasted_val = _parse_int(raw_wasted, defaults.max_wasted_searches)
        max_searches = max(0, wasted_val) + 1
    else:
        max_searches = max(
            1,
            _parse_int(get_raw("MAX_SEARCHES_PER_REQUEST"), defaults.max_searches_per_request),
        )

    return Settings(
        use_llm=_parse_bool(get_raw("USE_LLM"), defaults.use_llm),
        llm_provider=get_raw("LLM_PROVIDER") if get_raw("LLM_PROVIDER") is not None else defaults.llm_provider,
        llm_model=get_raw("LLM_MODEL") if get_raw("LLM_MODEL") is not None else defaults.llm_model,
        llm_api_key=get_raw("LLM_API_KEY") if get_raw("LLM_API_KEY") is not None else defaults.llm_api_key,
        min_fields=_parse_int(get_raw("MIN_FIELDS"), defaults.min_fields),
        stable_words=_parse_int(get_raw("STABLE_WORDS"), defaults.stable_words),
        stable_words_punct=_parse_int(get_raw("STABLE_WORDS_PUNCT"), defaults.stable_words_punct),
        early_search_k=_parse_int(get_raw("EARLY_SEARCH_K"), defaults.early_search_k),
        max_searches_per_request=max_searches,
        random_seed=_parse_int(get_raw("RANDOM_SEED"), defaults.random_seed),
    )
