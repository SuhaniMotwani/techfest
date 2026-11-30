"""Tooling: print incremental FilterState word by word for CLI input text."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent.extractor import Extractor, hard_filters, report_filters  # noqa: E402


def main() -> int:
    """Trace FilterState word by word for the command-line text."""
    if len(sys.argv) < 2:
        print("Usage: python scripts/trace.py <request text...>", file=sys.stderr)
        return 1
    words = " ".join(sys.argv[1:]).split()
    ext = Extractor()
    for t, word in enumerate(words, 1):
        st = ext.push(word)
        flags = []
        if st.any_pending:
            flags.append("pending")
        if st.any_conflict:
            flags.append("conflict")
        if st.negation:
            flags.append("negation")
        if st.min_price is not None:
            flags.append(f"min_price={st.min_price}")
        flag_str = ",".join(flags) if flags else "-"
        print(
            f"[{t:2d}] {word:16} | hard={hard_filters(st)} | "
            f"report={report_filters(st)} | flags={flag_str}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
