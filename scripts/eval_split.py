"""Evaluate baseline or an agent on tune, validation, or dev split."""
import argparse
import subprocess
import sys
from pathlib import Path
from typing import Dict

ROOT = Path(__file__).resolve().parent.parent
EVALUATE_PY = ROOT / "starter_kit" / "evaluate.py"
SPLIT_PATHS: Dict[str, Path] = {
    "dev": ROOT / "starter_kit" / "dev.jsonl",
    "tune": ROOT / "outputs" / "splits" / "tune.jsonl",
    "validation": ROOT / "outputs" / "splits" / "validation.jsonl",
}


def main() -> int:
    """Parse arguments and run starter_kit/evaluate.py on the chosen split."""
    ap = argparse.ArgumentParser(description="Evaluate an agent or baseline on dev, tune, or validation.")
    ap.add_argument("split", choices=("tune", "validation", "dev"), help="Which dataset split to evaluate")
    ap.add_argument("--agent", default=None, help="Path to agent.py[:ClassName] (omit for baseline)")
    ap.add_argument("--log", default=None, help="Optional output JSONL log path")
    args = ap.parse_args()

    data_path = SPLIT_PATHS[args.split]
    if not data_path.exists():
        print(f"Error: data file not found: {data_path}. Run scripts/make_splits.py first.", file=sys.stderr)
        return 1

    cmd = [sys.executable, str(EVALUATE_PY), "--data", str(data_path)]
    if args.agent:
        cmd.extend(["--agent", args.agent])
    if args.log:
        cmd.extend(["--log", args.log])

    proc = subprocess.run(cmd, cwd=str(ROOT))
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
