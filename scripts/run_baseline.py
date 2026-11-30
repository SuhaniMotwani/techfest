"""Run the starter-kit baseline on dev.jsonl and save its output and log."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALUATE_PY = ROOT / "starter_kit" / "evaluate.py"
RESULTS_DIR = ROOT / "outputs" / "results"
LOG_PATH = RESULTS_DIR / "baseline_log.jsonl"
OUT_PATH = RESULTS_DIR / "baseline.txt"


def main() -> int:
    """Execute baseline evaluation and write stdout to baseline.txt."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        str(EVALUATE_PY),
        "--log",
        str(LOG_PATH),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.stdout:
        print(proc.stdout, end="")
    if proc.stderr:
        print(proc.stderr, file=sys.stderr, end="")
    if proc.returncode != 0:
        return proc.returncode
    OUT_PATH.write_text(proc.stdout, encoding="utf-8")
    print(f"saved baseline summary: {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
