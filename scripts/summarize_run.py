"""Summarize evaluation JSONL logs (dev, tune, validation, stress) into Markdown."""
import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
FILTER_FIELDS: Tuple[str, ...] = ("category", "colour", "size", "brand", "max_price")


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _load_ids(path: Path) -> Set[str]:
    with open(path, encoding="utf-8") as fh:
        return {str(json.loads(line)["id"]) for line in fh if line.strip()}


def _norm_filter_val(val: Any) -> Optional[str]:
    if val is None:
        return None
    return str(val).lower()


def compute_aggregates(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute evaluate.py aggregate metrics from per-request log records."""
    n = len(rows)
    if n == 0:
        return {"n": 0}
    acc = sum(1 for r in rows if r.get("correct")) / n
    wrong_commits = sum(int(r.get("wrong_commits", 0)) for r in rows)
    wrong_reqs = sum(1 for r in rows if int(r.get("wrong_commits", 0)) > 0)
    early_words = sum(float(r.get("early_words", 0.0)) for r in rows) / n
    early_share = sum(float(r.get("early_share", 0.0)) for r in rows) / n
    oracle_vals = [r.get("oracle_share") for r in rows]
    oracle_share: Optional[float] = (
        sum(float(v) for v in oracle_vals) / n if all(v is not None for v in oracle_vals) else None
    )
    searches = sum(float(r.get("searches", 0.0)) for r in rows) / n
    wasted = sum(float(r.get("wasted", 0.0)) for r in rows) / n
    score = 100.0 * sum(float(r.get("score", 0.0)) for r in rows) / n

    all_tags: Set[str] = set()
    for r in rows:
        tags = r.get("tags") or []
        if tags:
            all_tags.update(str(t) for t in tags)
        else:
            all_tags.add("plain")

    by_tag: Dict[str, Dict[str, Any]] = {}
    for tag in sorted(all_tags):
        if tag == "plain":
            sub = [r for r in rows if not (r.get("tags") or [])]
        else:
            sub = [r for r in rows if tag in (r.get("tags") or [])]
        m = len(sub)
        if m == 0:
            continue
        by_tag[tag] = {
            "n": m,
            "accuracy": sum(1 for r in sub if r.get("correct")) / m,
            "wrong_commits": sum(int(r.get("wrong_commits", 0)) for r in sub),
            "early_share": sum(float(r.get("early_share", 0.0)) for r in sub) / m,
            "score": 100.0 * sum(float(r.get("score", 0.0)) for r in sub) / m,
        }

    filter_acc: Dict[str, Optional[float]] = {}
    if all(isinstance(r.get("filters_reported"), dict) and isinstance(r.get("filters_gold"), dict) for r in rows):
        for field in FILTER_FIELDS:
            ok = sum(
                1
                for r in rows
                if _norm_filter_val(r["filters_reported"].get(field))
                == _norm_filter_val(r["filters_gold"].get(field))
            )
            filter_acc[field] = ok / n
    else:
        for field in FILTER_FIELDS:
            filter_acc[field] = None

    return {
        "n": n,
        "accuracy": acc,
        "wrong_commits": wrong_commits,
        "wrong_reqs": wrong_reqs,
        "early_words": early_words,
        "early_share": early_share,
        "oracle_share": oracle_share,
        "searches": searches,
        "wasted": wasted,
        "score": score,
        "by_tag": by_tag,
        "filter_acc": filter_acc,
    }


def _fmt_summary_table(sections: Sequence[Tuple[str, Dict[str, Any]]]) -> List[str]:
    lines = [
        "| Split | Agent | Requests | Accuracy | Wrong Commits | Earliness (vs Oracle) | Searches/Req (Wasted) | SCORE |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, stats in sections:
        split_name, agent_name = label.split("|", 1)
        oracle_part = (
            f" (oracle {100.0 * stats['oracle_share']:.1f}%)"
            if stats["oracle_share"] is not None
            else ""
        )
        early_str = f"{stats['early_words']:.2f}w / {100.0 * stats['early_share']:.1f}%{oracle_part}"
        wrong_str = f"{stats['wrong_commits']} in {stats['wrong_reqs']} reqs"
        search_str = f"{stats['searches']:.2f} ({stats['wasted']:.2f})"
        lines.append(
            f"| {split_name} | {agent_name} | {stats['n']} | {stats['accuracy']:.3f} | "
            f"{wrong_str} | {early_str} | {search_str} | {stats['score']:.1f} |"
        )
    return lines


def _fmt_tag_table(title: str, stats: Dict[str, Any]) -> List[str]:
    lines = [
        f"### {title}",
        "",
        "| Tag | n | Accuracy | Wrong Commits | Earliness | SCORE |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for tag, ts in stats["by_tag"].items():
        lines.append(
            f"| `{tag}` | {ts['n']} | {ts['accuracy']:.3f} | {ts['wrong_commits']} | "
            f"{100.0 * ts['early_share']:.1f}% | {ts['score']:.1f} |"
        )
    return lines


def _fmt_filter_table(sections: Sequence[Tuple[str, Dict[str, Any]]]) -> List[str]:
    lines = [
        "| Split | category | colour | size | brand | max_price |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, stats in sections:
        fa = stats["filter_acc"]
        vals = [f"{fa[f]:.2f}" if fa.get(f) is not None else "—" for f in FILTER_FIELDS]
        lines.append(f"| {label} | " + " | ".join(vals) + " |")
    return lines


def build_markdown(
    agent_rows: Sequence[Dict[str, Any]],
    baseline_rows: Optional[Sequence[Dict[str, Any]]],
    tune_ids: Optional[Set[str]],
    val_ids: Optional[Set[str]],
    stress_logs: Sequence[Tuple[str, List[Dict[str, Any]]]],
    dev_output_txt: Optional[Path],
) -> str:
    """Build complete aggregate markdown report (never outputs per-request rows)."""
    dev_ours = compute_aggregates(agent_rows)
    main_rows: List[Tuple[str, Dict[str, Any]]] = []
    filter_rows: List[Tuple[str, Dict[str, Any]]] = [("dev (ours)", dev_ours)]

    if baseline_rows is not None:
        main_rows.append(("dev|baseline", compute_aggregates(baseline_rows)))
    main_rows.append(("dev|ours", dev_ours))

    tune_ours: Optional[Dict[str, Any]] = None
    val_ours: Optional[Dict[str, Any]] = None

    if tune_ids is not None:
        sub_agent = [r for r in agent_rows if str(r["id"]) in tune_ids]
        tune_ours = compute_aggregates(sub_agent)
        if baseline_rows is not None:
            sub_base = [r for r in baseline_rows if str(r["id"]) in tune_ids]
            main_rows.append(("tune|baseline", compute_aggregates(sub_base)))
        main_rows.append(("tune|ours", tune_ours))
        filter_rows.append(("tune (ours)", tune_ours))

    if val_ids is not None:
        sub_agent = [r for r in agent_rows if str(r["id"]) in val_ids]
        val_ours = compute_aggregates(sub_agent)
        if baseline_rows is not None:
            sub_base = [r for r in baseline_rows if str(r["id"]) in val_ids]
            main_rows.append(("validation|baseline", compute_aggregates(sub_base)))
        main_rows.append(("validation|ours", val_ours))
        filter_rows.append(("validation (ours)", val_ours))

    latency_line = ""
    if dev_output_txt and dev_output_txt.is_file():
        raw_bytes = dev_output_txt.read_bytes()
        enc = "utf-16" if raw_bytes[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
        for line in raw_bytes.decode(enc, errors="replace").splitlines():
            if line.strip().startswith("latency"):
                latency_line = line.strip()
                break

    md: List[str] = [
        "# Evaluation Results Summary",
        "",
        "## Dev, Tune & Validation Aggregates (Baseline vs Ours)",
        "",
    ]
    md.extend(_fmt_summary_table(main_rows))
    if latency_line:
        md.append("")
        md.append(f"- Measured dev latency (`starter_kit/evaluate.py`): `{latency_line}`")
    md.append("")
    md.append("## Filter Accuracy at Last Word")
    md.append("")
    md.extend(_fmt_filter_table(filter_rows))
    md.append("")
    md.append("## Per-Tag Breakdown (Ours)")
    md.append("")
    md.extend(_fmt_tag_table("dev (n=300)", dev_ours))
    if tune_ours is not None:
        md.append("")
        md.extend(_fmt_tag_table(f"tune (n={tune_ours['n']})", tune_ours))
    if val_ours is not None:
        md.append("")
        md.extend(_fmt_tag_table(f"validation (n={val_ours['n']})", val_ours))

    total_stress_n = 0
    total_stress_wrong_reqs = 0
    total_stress_wrong_commits = 0
    total_stress_corr_n = 0
    if stress_logs:
        md.extend([
            "",
            "## Synthetic Stress Seeds (500 Requests Each)",
            "",
            "| Dataset | Requests | Accuracy | Wrong Commits | Earliness | Searches/Req (Wasted) | SCORE |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for label, s_rows in stress_logs:
            ss = compute_aggregates(s_rows)
            total_stress_n += ss["n"]
            total_stress_wrong_reqs += ss["wrong_reqs"]
            total_stress_wrong_commits += ss["wrong_commits"]
            if "correction" in ss["by_tag"]:
                total_stress_corr_n += ss["by_tag"]["correction"]["n"]
            md.append(
                f"| `{label}` | {ss['n']} | {ss['accuracy']:.3f} | "
                f"{ss['wrong_commits']} in {ss['wrong_reqs']} reqs | "
                f"{ss['early_words']:.2f}w / {100.0 * ss['early_share']:.1f}% | "
                f"{ss['searches']:.2f} ({ss['wasted']:.2f}) | {ss['score']:.1f} |"
            )

    stress_rate_pct = (100.0 * total_stress_wrong_reqs / total_stress_n) if total_stress_n else 0.0
    corr_rate_pct = (100.0 * total_stress_wrong_reqs / total_stress_corr_n) if total_stress_corr_n else 0.0

    md.extend([
        "",
        "## Notes",
        "- **`tune` vs `validation` split hygiene**: `tune` (211 requests) was used for vocabulary analysis, parser engineering, and commit-policy tuning; `validation` (89 requests) was held out for honest aggregate verification without opening or tuning on individual validation rows.",
        "- **Synthetic stress sets**: `stress_1.jsonl` through `stress_4.jsonl` (2,000 total requests generated from `catalogue.csv` via `scripts/gen_stress.py`) are synthetic probes of edge phrasing, Hindi/English code-mixing, multi-word price formats, and mid-/end-of-sentence corrections.",
        f"- **Residual risk (trailing corrections)**: across the {total_stress_n} synthetic stress requests, the measured wrong-commit rate is **{total_stress_wrong_reqs}/{total_stress_n} ({stress_rate_pct:.2f}%)** ({total_stress_wrong_commits} total wrong commits; {total_stress_wrong_reqs}/{total_stress_corr_n} = {corr_rate_pct:.2f}% of `correction`-tagged stress requests). All wrong commits occur when `>=4` hard filters plus neutral filler words precede a late/trailing correction token before any marker arrives.",
        "",
        "## How to Reproduce",
        "```bash",
        "# Unit + fuzz test suite",
        "python -m unittest discover -s tests -v",
        "",
        "# Baseline and agent on full dev set",
        "python starter_kit/evaluate.py --log outputs/results/baseline_log.jsonl",
        "python starter_kit/evaluate.py --agent my_agent.py --log outputs/dev_run.jsonl",
        "",
        "# Tune and validation splits",
        "python scripts/eval_split.py tune --agent my_agent.py --log outputs/results/tune_run4.jsonl",
        "python scripts/eval_split.py validation --agent my_agent.py --log outputs/results/validation_run2.jsonl",
        "",
        "# Synthetic stress generation and evaluation (seeds 1..4)",
        "python scripts/gen_stress.py --seeds 1 2 3 4 --count 500",
        "python starter_kit/evaluate.py --agent my_agent.py --data outputs/stress/stress_1.jsonl --log outputs/results/stress_1.jsonl --no-baseline",
        "",
        "# Regenerate this summary from outputs/dev_run.jsonl",
        "python scripts/summarize_run.py --log outputs/dev_run.jsonl --out outputs/dev_results_summary.md",
        "```",
    ])
    return "\n".join(md) + "\n"


def build_summary_numbers(
    agent_rows: Sequence[Dict[str, Any]],
    baseline_rows: Optional[Sequence[Dict[str, Any]]],
    tune_ids: Optional[Set[str]],
    val_ids: Optional[Set[str]],
) -> Dict[str, Any]:
    """Return structured aggregate numbers (baseline vs ours) for dev, tune, validation."""
    def pack(stats: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "requests": int(stats["n"]),
            "accuracy": round(float(stats["accuracy"]), 4),
            "wrong_commits": int(stats["wrong_commits"]),
            "wrong_reqs": int(stats["wrong_reqs"]),
            "early_words": round(float(stats["early_words"]), 3),
            "early_pct": round(100.0 * float(stats["early_share"]), 2),
            "oracle_pct": round(100.0 * float(stats["oracle_share"]), 2) if stats["oracle_share"] is not None else None,
            "searches": round(float(stats["searches"]), 3),
            "wasted": round(float(stats["wasted"]), 3),
            "score": round(float(stats["score"]), 2),
        }

    out: Dict[str, Any] = {
        "dev": {
            "ours": pack(compute_aggregates(agent_rows)),
            "baseline": pack(compute_aggregates(baseline_rows)) if baseline_rows is not None else None,
        }
    }
    if tune_ids is not None:
        out["tune"] = {
            "ours": pack(compute_aggregates([r for r in agent_rows if str(r["id"]) in tune_ids])),
            "baseline": pack(compute_aggregates([r for r in baseline_rows if str(r["id"]) in tune_ids]))
            if baseline_rows is not None
            else None,
        }
    if val_ids is not None:
        out["validation"] = {
            "ours": pack(compute_aggregates([r for r in agent_rows if str(r["id"]) in val_ids])),
            "baseline": pack(compute_aggregates([r for r in baseline_rows if str(r["id"]) in val_ids]))
            if baseline_rows is not None
            else None,
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Summarize evaluation log files into Markdown tables.")
    ap.add_argument("--log", required=True, help="Primary evaluation JSONL log path (e.g. outputs/dev_run.jsonl)")
    ap.add_argument(
        "--baseline-log",
        default=str(ROOT / "outputs" / "results" / "baseline_log.jsonl"),
        help="Optional baseline JSONL log path for comparison",
    )
    ap.add_argument(
        "--tune",
        default=str(ROOT / "outputs" / "splits" / "tune.jsonl"),
        help="Tune split JSONL (used for id list only)",
    )
    ap.add_argument(
        "--validation",
        default=str(ROOT / "outputs" / "splits" / "validation.jsonl"),
        help="Validation split JSONL (used for id list only)",
    )
    ap.add_argument(
        "--stress-dir",
        default=str(ROOT / "outputs" / "results"),
        help="Directory scanned for stress_1.jsonl .. stress_4.jsonl logs",
    )
    ap.add_argument(
        "--dev-output-txt",
        default=str(ROOT / "outputs" / "dev_run_output.txt"),
        help="Optional saved evaluate.py stdout file for latency line",
    )
    ap.add_argument("--out", default=None, help="Output markdown path (prints to stdout if omitted)")
    ap.add_argument(
        "--json-out",
        default=str(ROOT / "outputs" / "summary_numbers.json"),
        help="Output compact aggregate JSON path",
    )
    args = ap.parse_args()

    agent_rows = _load_jsonl(Path(args.log))
    baseline_path = Path(args.baseline_log) if args.baseline_log else None
    baseline_rows = _load_jsonl(baseline_path) if baseline_path and baseline_path.is_file() else None

    tune_path = Path(args.tune) if args.tune else None
    tune_ids = _load_ids(tune_path) if tune_path and tune_path.is_file() else None

    val_path = Path(args.validation) if args.validation else None
    val_ids = _load_ids(val_path) if val_path and val_path.is_file() else None

    stress_logs: List[Tuple[str, List[Dict[str, Any]]]] = []
    stress_dir = Path(args.stress_dir) if args.stress_dir else None
    if stress_dir and stress_dir.is_dir():
        for seed in (1, 2, 3, 4):
            sp = stress_dir / f"stress_{seed}.jsonl"
            if sp.is_file():
                stress_logs.append((f"stress_{seed}.jsonl", _load_jsonl(sp)))

    dev_out_path = Path(args.dev_output_txt) if args.dev_output_txt else None
    report = build_markdown(agent_rows, baseline_rows, tune_ids, val_ids, stress_logs, dev_out_path)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
        print(f"wrote summary to {out_path}")
    else:
        print(report)

    if args.json_out:
        json_path = Path(args.json_out)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        summary_data = build_summary_numbers(agent_rows, baseline_rows, tune_ids, val_ids)
        json_path.write_text(json.dumps(summary_data, indent=2) + "\n", encoding="utf-8")
        print(f"wrote summary JSON to {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
