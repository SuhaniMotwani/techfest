# Search Budget Sweep (`MAX_WASTED_SEARCHES`)

Total early-search cap = `W + 1`. Final-answer verification in `finish()` is always allowed so accuracy never drops below baseline (making total `W + 2` in rare correction/late-constraint cases).

| Dataset | W (max wasted) | Accuracy | Wrong Commits | Earliness | Searches/Req | Wasted/Req | Max Searches | SCORE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `tune` | 0 | 1.000 | 0 (0) | 4.0% | 1.57 | 0.57 | 2 | 41.3 |
| `tune` | 1 | 1.000 | 0 (0) | 6.4% | 1.66 | 0.66 | 3 | 42.5 |
| `tune` | 2 | 1.000 | 0 (0) | 6.9% | 1.66 | 0.66 | 3 | 42.8 |
| `tune` | 3 | 1.000 | 0 (0) | 6.9% | 1.66 | 0.66 | 3 | 42.8 |
| `tune` | 5 | 1.000 | 0 (0) | 6.9% | 1.66 | 0.66 | 3 | 42.8 |
| `tune` | 10 | 1.000 | 0 (0) | 6.9% | 1.66 | 0.66 | 3 | 42.8 |
| `stress_1` | 0 | 1.000 | 2 (2) | 3.6% | 1.63 | 0.63 | 2 | 40.5 |
| `stress_1` | 1 | 1.000 | 3 (3) | 5.1% | 1.71 | 0.71 | 3 | 41.1 |
| `stress_1` | 2 | 1.000 | 3 (3) | 5.2% | 1.71 | 0.71 | 4 | 41.1 |
| `stress_1` | 3 | 1.000 | 3 (3) | 5.2% | 1.71 | 0.71 | 4 | 41.1 |
| `stress_1` | 5 | 1.000 | 3 (3) | 5.2% | 1.71 | 0.71 | 4 | 41.1 |
| `stress_1` | 10 | 1.000 | 3 (3) | 5.2% | 1.71 | 0.71 | 4 | 41.1 |
| `stress_2` | 0 | 1.000 | 2 (2) | 3.2% | 1.61 | 0.61 | 2 | 40.3 |
| `stress_2` | 1 | 1.000 | 3 (3) | 4.8% | 1.67 | 0.67 | 3 | 40.9 |
| `stress_2` | 2 | 1.000 | 3 (3) | 4.8% | 1.68 | 0.68 | 4 | 41.0 |
| `stress_2` | 3 | 1.000 | 3 (3) | 4.8% | 1.68 | 0.68 | 4 | 41.0 |
| `stress_2` | 5 | 1.000 | 3 (3) | 4.8% | 1.68 | 0.68 | 4 | 41.0 |
| `stress_2` | 10 | 1.000 | 3 (3) | 4.8% | 1.68 | 0.68 | 4 | 41.0 |
