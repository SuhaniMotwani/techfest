# Starter Kit & Dev Findings

Verified against `starter_kit/` via [scripts/dev_analysis.py](file:///c:/Projects/agentx-anticipatory-commerce/scripts/dev_analysis.py).

## 1. Harness & Agent Interface (`evaluate.py`)
- **Loading**: `--agent file.py` loads class `Agent`; `--agent file.py:ClassName` loads `ClassName` (resolved relative to `cwd`).
- **Paths**: `evaluate.py` resolves `dev.jsonl` (`--data` default) and `catalogue.csv` relative to `starter_kit/` via `Path(__file__)`, so it runs from any working directory.
- **Methods**:
  - `__init__(self, tools)` — `tools.search(query="", filters=None, k=10)` and `tools.record_search(n=1)`.
  - `start(self, request_id)` — reset all per-request state.
  - `observe(self, word)` — `t` is 1-based (`1..n`). Return `None` to wait, a `str` (normalized to `{"commit": str}`), or a `dict` with `"commit"`, `"filters"`, `"confidence"`.
  - `finish(self)` — return final `product_id`; `None` falls back to `current` (`final = agent.finish() or current`).
- **Commit & Filter Scoring**:
  - Re-committing `current` is ignored; committing a different product appends `(t, current)`.
  - `filter_accuracy` compares the **last non-`None`** `out["filters"]` against gold across `("category", "colour", "size", "brand", "max_price")` using `str(v).lower()`.
  - `score = (0.4 + 0.6 * early / n if correct else 0) - 1.0 * wrong - 0.02 * min(wasted, 10)` (averaged, ×100), where `wasted = max(0, searches - 1)` and `early = n - first_right` only if `correct and not wrong and first_right`.
  - Baseline on `dev.jsonl`: accuracy `0.527` (158/300), `SCORE = 20.0`, searches/request `1.53`.

## 2. Search Behaviour (`search.py`)
- Supported filter keys: `category`, `colour`, `size`, `brand`, `max_price`, `min_price`.
- **`None` values** in `filters` are ignored; **any unknown filter key raises `ValueError`**.
- `category`, `colour`, `size`, `brand` are matched by **exact, case-insensitive** string equality (`str(v).lower()`).
- `max_price` and `min_price` are **numeric** range comparisons (`p["price"] > filters["max_price"]`, `p["price"] < filters["min_price"]`) — `max_price` must be `int`/`float`, never a string.
- Query ranking counts unique lowercase `[a-z0-9]+` tokens matching across `title, brand, category, colour, size, description`; ties break by **lowest `price`**. Returned dicts include an added `"score"` field.

## 3. Catalogue Stats & Values (`catalogue.csv`)
- **Rows**: 1,074 rows, 1,074 unique `product_id`s, 416 product groups (195 single-size with `size == ""`, 63 with 3 sizes, 100 with 4, 58 with 5).
- **Multi-row tuples**: 259 of 715 `(category, colour, size, brand)` tuples have >1 row (different models/titles at different prices).
- **Price range**: ₹350 to ₹8,899.
- **Categories (16)**: `backpacks`, `caps`, `dresses`, `headphones`, `hoodies`, `jackets`, `jeans`, `kurtas`, `running shoes`, `sandals`, `shirts`, `sneakers`, `t-shirts`, `track pants`, `wallets`, `watches`.
- **Colours (16)**: `beige`, `black`, `blue`, `brown`, `gold`, `green`, `grey`, `maroon`, `navy`, `olive`, `pink`, `red`, `silver`, `tan`, `white`, `yellow`.
- **Brands (18)**: `Audora`, `Carrafel`, `Horavo`, `Kesar Loom`, `Kudova`, `Ledgerly`, `Loomsy`, `Mehrin`, `Northweft`, `Pacevo`, `Packwise`, `Sonquil`, `Strydo`, `Tanaro`, `Tikkra`, `Urbanyx`, `Wavlo`, `Zentrail`.
- **Sizes (18, by category)**:
  - `backpacks`, `caps`, `headphones`, `wallets`, `watches`: `""`
  - `running shoes`, `sandals`, `sneakers`: `6`, `7`, `8`, `9`, `10`, `11`
  - `jeans`: `28`, `30`, `32`, `34`, `36`
  - `dresses`: `XS`, `S`, `M`, `L`, `XL`
  - `hoodies`, `jackets`, `kurtas`, `shirts`, `t-shirts`, `track pants`: `XS`, `S`, `M`, `L`, `XL`, `XXL`

## 4. `dev.jsonl` Distributions & Disambiguation
- **Total requests**: 300.
- **Tag counts** (non-exclusive): `plain` 177, `correction` 55, `late_constraint` 50, `code_mixed` 25 (`code_mixed+correction`: 4, `code_mixed+late_constraint`: 3).
- **0 multi-row result**: Under full gold `filters`, **300/300** requests return **exactly 1 row** (`>1`: 0, `0`: 0).
- **Price disambiguation**: **127/300** requests return `>1` row when `max_price` is dropped from gold `filters` and require `max_price` to pin down the single target.

## 5. Parsing Pitfalls
1. **Attached punctuation**: tokens arrive with trailing commas, periods, or question marks (`"hi,"`, `"M,"`, `"7,500,"`, `"milega?"`).
2. **Plural / alias categories**: `"hooded sweatshirt"` (`hoodies`), `"floaters"` / `"slides"` (`sandals`), `"casual shoes"` (`sneakers`), `"runners"` (`running shoes`), `"tee"` / `"t shirt"` without hyphen (`t-shirts` — naive `\bshirt\b` misclassifies as `shirts`).
3. **Compound colours**: `"olive green"` means `olive` (rightmost-match overwrites `"olive"` with `"green"` if longest/compound matches aren't prioritized).
4. **Multi-word brand**: `"Kesar Loom"` spans two `observe()` words.
5. **Size phrasings**: `"double XL"` (`XXL`), `"extra large"` (`XL`), `"small"` (`S`), and bare size tokens (`"XS"`, `"M"`) without a preceding `"size"`, `"uk"`, or `"waist"` keyword.
6. **Money formats**: decimal `k` (`1.1k`, `0.8k` -> naive integer regex reads `0`), English number words (`"forty five hundred"`), Hindi number/budget phrases (`"saadhe teen hazaar"`, `"2000 tak"`), currency symbols/commas (`₹1500`, `7,500`).
7. **Ambiguous `"shoes"`**: can match `running shoes`, `sneakers`, or `sandals` — never commit on `"shoes"` alone without disambiguating modifiers or brand/price narrowing.
8. **Corrections**: correction markers (`"oops"`, `"sorry"`, `"I mean"`, `"I meant"`, `"wait"`, `"no wait"`, `"actually"`) often follow the retracted value within 1 to 3 words, including at the very end of the request (`8/55` correction requests have the marker in the last 5 words, e.g. `"...sorry, I meant size ten"`).

## 6. Parser Precision Principle
Precision beats recall in the parser: a missed mention only delays a commit, a misread mention can cause a wrong commit. Ambiguous or low-confidence values are never used as hard search filters; drop them from the search and use them only as a consistency check on the single returned row (if the row contradicts them, wait).

## 7. Hinglish (`code_mixed`) Facts
- **Script**: `0/300` requests in `dev.jsonl` contain Devanagari; all `code_mixed` requests are Romanized Hindi + English.
- **Ambiguous number words**: Hindi number words (`ek`, `do`, `teen`, `das`, etc.) must only produce numbers when adjacent to a multiplier (`sau`/`sao`, `hazaar`/`hazar`/`hajaar`) or in `saadhe <unit> <mult>` / `dedh`/`dhai <mult>` patterns, and for sizes only when adjacent to a size cue (`size`, `number`, `no.`, `naap`, `uk`, `waist`, `sz`). Standalone `"do"` (`"do you have"`, `"dikha do"`) and `"ek"` (`"ek aur baat"`) are fillers.
- **Data files**: `src/agent/data/aliases_hi.json` (Hinglish colour/category aliases), `src/agent/data/numbers_hi.json` (units `1..99`, fractions, half prefixes, multipliers, prefix/suffix budget markers), `src/agent/data/correction_markers.json` (`hindi_markers`), and `src/agent/hindi.py` (`FILLERS_HI`, `LATE_CONSTRAINT_CONNECTORS_HI`).

## 8. Stress-Test & Hardening Findings
- **`finish_filters()` vs `hard_filters()`**: Trailing high-confidence tokens that are proper prefixes of a multi-word alias (e.g. final `"dress"` which is a prefix of `"dress shirt"`) stay `pending=True` during streaming `observe()`, so `hard_filters()` excludes them while waiting; at `finish()` no more tokens can arrive, so `finish_filters()` includes complete pending phrases and scaled budgets `>= 100`.
- **Indian rupee `/-` notation**: Adding `/` to `_EDGE_PUNCT` strips trailing `/-` (e.g. `"Rs. 2,000/-,"` -> `"2,000"`).
- **Mixed digit-word compounds & adjacent size cues**: `"1 thousand 5 hundred"` and `"do hazaar 5 sau"` require scaling single-digit `<sub_1_9>` by `100` when `"hundred"`/`"sau"` follows; `<100` numbers followed by `_SIZE_CUES_AFTER` (e.g. `"three thousand 10 UK"`) must not be absorbed into `"thousand"`.
- **Suffix budget vs weak `"for"`**: Explicit suffix constraints (`"or less"`, `"or below"`, `"max"`, `"tops"`, `"tak"`) must override a preceding `"weak"` `"for"` prefix (`"searching for Rs 800 or less"`).
- **Hardening**: `Agent.observe()` and `Agent.finish()` guard against `Exception` (marking `degraded` and returning `None` for the rest of the request), sanitize/truncate inputs (`<= 128` chars, control chars stripped), stop early searching after `MAX_EARLY_WORDS = 200`, and expose `agent.stats`.
- **Category longest-match & `finish()` size re-validation**: Adding `"shirt dress"` / `"shirt dresses"` (`-> dresses`) resolves `"shirt dress"` vs `"dress shirt"` cleanly while `"a shirt and a dress"` triggers `conflict=True`; because trailing `"shirt"` is `pending=True` during streaming (as a prefix of `"shirt dress"`), `extract(..., final=True)` is invoked in `finish()` when `category.pending` is True so earlier cued/spoken sizes validate against `"shirts"`.
- **Window `W=(1, 2)` vs `W=(2, 3)`**: Across `tune` + synthetic `stress_1..4` (`2,211` requests), `STABLE_WORDS=1, STABLE_WORDS_PUNCT=2` outperforms `STABLE_WORDS=2, STABLE_WORDS_PUNCT=3` by **`+7.8` total SCORE points** (`208.3` vs `200.5`) at `+1` wrong commit (`6` vs `5`).
- **Final full `dev.jsonl` result (`outputs/dev_run.jsonl`)**: `1.000` accuracy (`300/300` vs baseline `0.527`), `0` wrong commits, `7.3%` earliness (`1.03` words vs `16.3%` oracle), `1.69` searches/request, `0.14 ms/word` (`0.43 ms` p95), **SCORE `43.0`** (baseline `20.0`).
