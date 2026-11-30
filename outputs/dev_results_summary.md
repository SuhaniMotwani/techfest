# Evaluation Results Summary

## Dev, Tune & Validation Aggregates (Baseline vs Ours)

| Split | Agent | Requests | Accuracy | Wrong Commits | Earliness (vs Oracle) | Searches/Req (Wasted) | SCORE |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dev | baseline | 300 | 0.527 | 0 in 0 reqs | 0.00w / 0.0% (oracle 16.3%) | 1.53 (0.53) | 20.0 |
| dev | ours | 300 | 1.000 | 0 in 0 reqs | 1.03w / 7.3% (oracle 16.3%) | 1.69 (0.69) | 43.0 |
| tune | baseline | 211 | 0.545 | 0 in 0 reqs | 0.00w / 0.0% (oracle 15.3%) | 1.50 (0.50) | 20.8 |
| tune | ours | 211 | 1.000 | 0 in 0 reqs | 0.98w / 6.9% (oracle 15.3%) | 1.66 (0.66) | 42.8 |
| validation | baseline | 89 | 0.483 | 0 in 0 reqs | 0.00w / 0.0% (oracle 18.6%) | 1.61 (0.61) | 18.1 |
| validation | ours | 89 | 1.000 | 0 in 0 reqs | 1.13w / 8.1% (oracle 18.6%) | 1.78 (0.78) | 43.3 |

- Measured dev latency (`starter_kit/evaluate.py`): `latency             0.14 ms/word, p95 0.43 ms`

## Filter Accuracy at Last Word

| Split | category | colour | size | brand | max_price |
| --- | ---: | ---: | ---: | ---: | ---: |
| dev (ours) | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| tune (ours) | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| validation (ours) | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |

## Per-Tag Breakdown (Ours)

### dev (n=300)

| Tag | n | Accuracy | Wrong Commits | Earliness | SCORE |
| --- | ---: | ---: | ---: | ---: | ---: |
| `code_mixed` | 25 | 1.000 | 0 | 6.2% | 42.5 |
| `correction` | 55 | 1.000 | 0 | 6.1% | 41.2 |
| `late_constraint` | 50 | 1.000 | 0 | 5.5% | 42.1 |
| `plain` | 177 | 1.000 | 0 | 8.2% | 43.8 |

### tune (n=211)

| Tag | n | Accuracy | Wrong Commits | Earliness | SCORE |
| --- | ---: | ---: | ---: | ---: | ---: |
| `code_mixed` | 18 | 1.000 | 0 | 5.7% | 42.4 |
| `correction` | 39 | 1.000 | 0 | 5.3% | 40.7 |
| `late_constraint` | 35 | 1.000 | 0 | 5.8% | 42.4 |
| `plain` | 124 | 1.000 | 0 | 7.9% | 43.7 |

### validation (n=89)

| Tag | n | Accuracy | Wrong Commits | Earliness | SCORE |
| --- | ---: | ---: | ---: | ---: | ---: |
| `code_mixed` | 7 | 1.000 | 0 | 7.6% | 42.6 |
| `correction` | 16 | 1.000 | 0 | 7.9% | 42.5 |
| `late_constraint` | 15 | 1.000 | 0 | 5.0% | 41.4 |
| `plain` | 53 | 1.000 | 0 | 9.0% | 44.1 |

## Synthetic Stress Seeds (500 Requests Each)

| Dataset | Requests | Accuracy | Wrong Commits | Earliness | Searches/Req (Wasted) | SCORE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `stress_1.jsonl` | 500 | 1.000 | 3 in 3 reqs | 0.87w / 5.2% | 1.71 (0.71) | 41.1 |
| `stress_2.jsonl` | 500 | 1.000 | 3 in 3 reqs | 0.78w / 4.8% | 1.68 (0.68) | 40.9 |
| `stress_3.jsonl` | 500 | 1.000 | 0 in 0 reqs | 0.88w / 5.3% | 1.67 (0.67) | 41.8 |
| `stress_4.jsonl` | 500 | 1.000 | 0 in 0 reqs | 0.84w / 5.2% | 1.69 (0.69) | 41.7 |

## Notes
- **`tune` vs `validation` split hygiene**: `tune` (211 requests) was used for vocabulary analysis, parser engineering, and commit-policy tuning; `validation` (89 requests) was held out for honest aggregate verification without opening or tuning on individual validation rows.
- **Synthetic stress sets**: `stress_1.jsonl` through `stress_4.jsonl` (2,000 total requests generated from `catalogue.csv` via `scripts/gen_stress.py`) are synthetic probes of edge phrasing, Hindi/English code-mixing, multi-word price formats, and mid-/end-of-sentence corrections.
- **Residual risk (trailing corrections)**: across the 2000 synthetic stress requests, the measured wrong-commit rate is **6/2000 (0.30%)** (6 total wrong commits; 6/354 = 1.69% of `correction`-tagged stress requests). All wrong commits occur when `>=4` hard filters plus neutral filler words precede a late/trailing correction token before any marker arrives.

## How to Reproduce
```bash
# Unit + fuzz test suite
python -m unittest discover -s tests -v

# Baseline and agent on full dev set
python starter_kit/evaluate.py --log outputs/results/baseline_log.jsonl
python starter_kit/evaluate.py --agent my_agent.py --log outputs/dev_run.jsonl

# Tune and validation splits
python scripts/eval_split.py tune --agent my_agent.py --log outputs/results/tune_run4.jsonl
python scripts/eval_split.py validation --agent my_agent.py --log outputs/results/validation_run2.jsonl

# Synthetic stress generation and evaluation (seeds 1..4)
python scripts/gen_stress.py --seeds 1 2 3 4 --count 500
python starter_kit/evaluate.py --agent my_agent.py --data outputs/stress/stress_1.jsonl --log outputs/results/stress_1.jsonl --no-baseline

# Regenerate this summary from outputs/dev_run.jsonl
python scripts/summarize_run.py --log outputs/dev_run.jsonl --out outputs/dev_results_summary.md
```
