"""Thin entrypoint shim exposing Agent for starter_kit/evaluate.py --agent."""
import sys
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from agent.agent import Agent  # noqa: E402, F401
