"""Evaluate agent across MAX_WASTED_SEARCHES W in {0, 1, 2, 3, 5, 10} on tune and stress 1-2."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
EVALUATE_PY = ROOT / "starter_kit" / "evaluate.py"
OUT_JSON = ROOT / "outputs" / "search_budget.json"
OUT_MD = ROOT / "outputs" / "search_budget.md"

W_VALUES: Tuple[int, ...] = (0, 1, 2, 3, 5, 10)
DATASETS: Tuple[Tuple[str, Path], ...] = (
    ("tune", ROOT / "outputs" / "splits" / "tune.jsonl"),
    ("stress_1", ROOT / "outputs" / "stress" / "stress_1.jsonl"),
    ("stress_2", ROOT / "outputs" / "stress" / "stress_2.jsonl"),
)


def _compute_metrics(log_path: Path) -> Dict[str, Any]:
    rows = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    n = len(rows)
    acc = sum(1 for r in rows if r["correct"]) / n
    wrong = sum(int(r["wrong_commits"]) for r in rows)
    wrong_reqs = sum(1 for r in rows if int(r["wrong_commits"]) > 0)
    early_share = sum(float(r["early_share"]) for r in rows) / n
    searches = sum(float(r["searches"]) for r in rows) / n
    wasted = sum(float(r["wasted"]) for r in rows) / n
    score = 100.0 * sum(float(r["score"]) for r in rows) / n
    max_searches = max(int(r["searches"]) for r in rows) if rows else 0
    return {
        "requests": n,
        "accuracy": round(acc, 4),
        "wrong_commits": wrong,
        "wrong_reqs": wrong_reqs,
        "early_pct": round(100.0 * early_share, 2),
        "searches_per_req": round(searches, 3),
        "wasted_per_req": round(wasted, 3),
        "max_searches_observed": max_searches,
        "score": round(score, 2),
    }


def main() -> int:
    rows_out: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        for ds_name, ds_path in DATASETS:
            if not ds_path.is_file():
                print(f"Missing dataset {ds_path}", file=sys.stderr)
                return 1
            for w in W_VALUES:
                log_file = tmp_path / f"{ds_name}_W{w}.jsonl"
                env = dict(os.environ)
                env["MAX_WASTED_SEARCHES"] = str(w)
                env.pop("MAX_SEARCHES_PER_REQUEST", None)
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(EVALUATE_PY),
                        "--agent",
                        "my_agent.py",
                        "--data",
                        str(ds_path),
                        "--log",
                        str(log_file),
                        "--no-baseline",
                    ],
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                )
                metrics = _compute_metrics(log_file)
                rec = {"dataset": ds_name, "max_wasted": w, **metrics}
                rows_out.append(rec)
                _ = proc.stdout  # captured cleanly; metrics computed directly from log JSONL

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "w_values": list(W_VALUES),
        "datasets": [d[0] for d in DATASETS],
        "note": "Total early-search cap = W + 1; finish() final search is always allowed so accuracy stays >= baseline (rarely total = W + 2).",
        "rows": rows_out,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    md_lines = [
        "# Search Budget Sweep (`MAX_WASTED_SEARCHES`)",
        "",
        "Total early-search cap = `W + 1`. Final-answer verification in `finish()` is always allowed so accuracy never drops below baseline (making total `W + 2` in rare correction/late-constraint cases).",
        "",
        "| Dataset | W (max wasted) | Accuracy | Wrong Commits | Earliness | Searches/Req | Wasted/Req | Max Searches | SCORE |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in rows_out:
        md_lines.append(
            f"| `{r['dataset']}` | {r['max_wasted']} | {r['accuracy']:.3f} | "
            f"{r['wrong_commits']} ({r['wrong_reqs']}) | {r['early_pct']:.1f}% | "
            f"{r['searches_per_req']:.2f} | {r['wasted_per_req']:.2f} | {r['max_searches_observed']} | {r['score']:.1f} |"
        )
    OUT_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print("\n".join(md_lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
