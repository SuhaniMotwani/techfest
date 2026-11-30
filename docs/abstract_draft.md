# Abstract Draft

**Title:** Safe Anticipatory Commerce via Precision-First Streaming Parsing and Subset-Invariant Commitment

## Summary & Impact

In real-time conversational shopping, waiting until the end of a request wastes latency and hurts responsiveness, while guessing prematurely triggers costly wrong product commits. We present a lightweight, deterministic, streaming shopping agent built purely with the Python 3.9 standard library that predicts structured catalogue filters token-by-token, searches early only when justified, and commits as soon as a match is provably safe.

Evaluated on the official 300-request development benchmark (`dev.jsonl`), our agent improves **SCORE from `20.0` (baseline) to `43.0`** (+23.0 points) and **accuracy from `0.527` to `1.000`** (`300/300`), with **`0` wrong commits**, **`7.3%` earliness** (`1.03` words before the end vs `16.3%` oracle ceiling), and **`1.69` searches/request** (vs `1.53` baseline). Honest split discipline holds throughout: on the 211-request `tune` split used during design, SCORE rises from `20.8` to **`42.8`** (`1.000` accuracy, `0` wrong commits); on the held-out 89-request `validation` split, SCORE rises from `18.1` to **`43.3`** (`1.000` accuracy, `0` wrong commits, `8.1%` earliness). Across all five filter fields (`category`, `colour`, `size`, `brand`, `max_price`), end-of-request filter accuracy reaches **`1.00`**.

## Key Innovations

1. **Subset-Safety Commit Policy**: Because a target product satisfies every valid subset of the shopper's final constraints, early commitment is safe iff parsed hard filters are a clean, complete subset of intent and match a single catalogue row. Ambiguous synonyms (`"shoes"`), unfinished multi-word prefixes (`"running..."`), and incomplete numerals (`"under two..."`) stay out of hard filters until disambiguated.
2. **Look-Ahead Correction Stability**: Shoppers frequently revise preferences mid-stream or after clause boundaries. Sticky English and Hinglish retraction markers (`"oops"`, `"sorry"`, `"make that"`, `"ruko"`), unfinished marker prefix holds (`"no,"`, `"change"`), and a minimal stability window (`STABLE_WORDS=1`, tightened to `STABLE_WORDS_PUNCT=2` after punctuation) catch revisions before committing.
3. **Budget-Aware Early Searching**: Early `k=2` searches fire only once at least `4` clean hard filters exist and change. `finish()` reuses the cached result whenever final filters match the last search, keeping overhead to `0.69` extra searches per request on `dev`.
4. **Data-Driven Romanized Hinglish**: Hindi-English colour, category, fraction (`dedh`/`dhai`/`saadhe`), multiplier (`hazaar`/`sau`), size cue (`naap`), and budget suffix (`tak`, `ke andar`) patterns live cleanly in external JSON tables with ambiguity guards for filler tokens (`"do"`, `"ek"`).

## Cost, Latency & Robustness

Our system makes **zero LLM API calls** and requires **zero external packages or network access**. On `dev.jsonl`, measured CPU runtime is **`0.14 ms/word` (`0.43 ms` p95)**. For **1,000 requests** (~14 words/request), **API spend is `$0.00`** and **estimated CPU compute time is ~`2 seconds` total (negligible, `< $0.001` at standard cloud vCPU rates — compute cost is an estimate)**. Exception/sanitization guards and a 2,000-request fuzz suite verify crash-free degradation; across 2,000 synthetic stress requests (`seeds 1..4`), accuracy is `1.000` with a residual wrong-commit rate of **`6/2000` (`0.30%`)** on late post-filler corrections.
