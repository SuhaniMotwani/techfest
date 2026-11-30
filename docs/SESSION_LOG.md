# Session Log — AgentX Challenge 1 (Anticipatory Commerce)

Started: 2026-11-29

## 2026-11-29 — Bootstrap
- Extracted starter zip (flattened) into `starter_kit/`, moved original zip to `_originals/ps1-anticipatory-commerce-no-rezolve.zip`, computed SHA-256 hashes into `docs/starter_kit_hashes.txt`, and marked `starter_kit/` files read-only (`attrib +R starter_kit\* /S`).
- Created project folder skeleton (`src/agent/`, `src/agent/data/`, `scripts/`, `tests/`, `demo/`, `outputs/{splits,results,plots,cache}/`, `docs/`, `submission/`), empty `src/agent/__init__.py`, placeholder modules, `submission/CHECKLIST.md`, `my_agent.py`, and minimal placeholder `Agent` in `src/agent/agent.py`.
- Created `.gitignore`, `.env.example`, `.env` (with empty secrets), and `requirements-demo.txt`.
- Verified `python starter_kit/evaluate.py`: accuracy `0.527`, SCORE `20.0`.
- Verified `python starter_kit/evaluate.py --agent my_agent.py --limit 20 --no-baseline`: loaded placeholder `Agent`, 20 requests, accuracy `0.000`, SCORE `0.0`.
- Open problems / next step: Step 0 (read-only orientation of `starter_kit/` files and `dev.jsonl` schema/splits).

## 2026-11-30 — Step 0 Findings & Policy Principles
- Completed read-only orientation of `starter_kit/` (`evaluate.py`, `search.py`, `README.md`, `catalogue.csv`, `dev.jsonl`).
- Saved reproducible analysis script in `scripts/dev_analysis.py` and verified all catalogue/dev counts (`300/300` single-row pins under gold filters, `127/300` needing `max_price` to disambiguate, tag counts and parsing pitfalls).
- Created `docs/findings.md` documenting the harness interface, `search.py` semantics, catalogue vocabularies, dev distributions, and parsing pitfalls.
- Updated `AGENTS.md` to reference `docs/findings.md`, refine search-cost budget (`2` points per wasted search, aim 1–3 searches, cache reuse in `finish()`), add the subset commit-safety principle, and require emitting `{"filters": ...}` on every change.
- Open problems / next step: Build deterministic tune/validation splits (`scripts/make_splits.py`) and config/vocab/extractor components (keeping commit policy for separate plan approval).

## 2026-11-30 — Splits & Baseline Evaluation Harness
- Implemented `scripts/run_baseline.py`, `scripts/make_splits.py`, and `scripts/eval_split.py` (stdlib only).
- Generated stratified 70/30 splits from `starter_kit/dev.jsonl` with seed 42 (`tune`: 211, `validation`: 89) covering all 6 tag combinations in both splits.
- Baseline scores:
  - `dev` (300): accuracy `0.527`, SCORE `20.0` (saved to `outputs/results/baseline.txt` and `outputs/results/baseline_log.jsonl`)
  - `tune` (211): accuracy `0.545`, SCORE `20.8`
  - `validation` (89): accuracy `0.483`, SCORE `18.1`
- Open problems / next step: Build `src/agent/` config, catalogue data/vocab, numwords, state, and extractor modules with unit tests.

## 2026-11-30 — Config & Start-up Data Loader
- Implemented `src/agent/config.py` (`Settings` frozen dataclass with masked `llm_api_key` in `__repr__`, repo-root `.env` parser, `os.environ` override, fallback to defaults on invalid values).
- Implemented `src/agent/data.py` (`load_rows()` start-up-only cached loader trying `search.load_catalogue()` with `starter_kit/catalogue.csv` fallback).
- Added unit tests `tests/test_config.py` (isolated from real `.env`) and `tests/test_data.py`.
- Verified `python -m unittest discover -s tests -v`: 7 tests passed.
- Verified `python starter_kit/evaluate.py --agent my_agent.py --limit 20 --no-baseline`: placeholder loads cleanly (`accuracy 0.000`, `SCORE 0.0`).
- Open problems / next step: Build `vocab.py`, `numwords.py`, `state.py`, and `extractor.py`.

## 2026-11-30 — Vocabulary & Aliases
- Created `src/agent/data/aliases.json` (general English retail category/colour aliases sorted by field, including ambiguous `"shoes"` -> `["running shoes", "sneakers"]`).
- Implemented `src/agent/vocab.py` (`normalize_token`, `Vocab.scan`, `Mention` with `pending` phrase-prefix detection, longest-match, non-colour phrase guards, and optional switchable edit-distance-1 `fuzzy` matching off by default).
- Added `scripts/vocab_coverage.py` (tune split only) and `tests/test_vocab.py` (invented examples).
- Tune split coverage improved from `category 204/211 (96.7%)` -> `211/211 (100.0%)`, `colour 207/211 (98.1%)` (4 remaining misses are Hindi code-mixed tokens `kaala`/`laal`/`bhura`), `brand 185/185 (100.0%)`.
- Verified `python -m unittest discover -s tests -v`: 15 tests passed; `starter_kit/evaluate.py --agent my_agent.py --limit 20 --no-baseline`: placeholder loads cleanly (`SCORE 0.0`).
- Open problems / next step: Await user review of `aliases.json` and coverage, then implement `numwords.py`.

## 2026-11-30 — Vocab Precision Review & Fixes
- Updated `src/agent/data/aliases.json`: removed `"lower"`, lowered `"denim"` to `"low"`, added `"denim jacket(s)"`, `"denim shirt(s)"`, `"tee shirt(s)"`, `"tee-shirt"`, `"sweat shirt"`, `"hoody"`, `"pant(s)"`/`"trouser(s)"` (`{"jeans", "track pants"}`, `low`), `"sports shoe(s)"` (`{"running shoes", "sneakers"}`, `low`), and colour aliases (`"royal blue"`, `"bottle green"`, `"baby pink"`, `"hot pink"`, `"mustard"`, `"chocolate"`, `"coffee"`, `"nude"`).
- Updated `src/agent/vocab.py`: `Mention.is_set`, `hard_filters()` / `soft_mentions()` helpers, two-pass alias loading (explicit keys before inflections), `_pluralize` `-ss` fix (`sundress -> sundresses`), kept `"tee"` distinct from `"t-shirt"` in `normalize_token` so `"tee shirt"` produces one mention.
- Added parser precision principle to `docs/findings.md` and `AGENTS.md` Section 7.
- Expanded `tests/test_vocab.py` (all 18 unit tests pass in `0.019s`); tune coverage remained `category 211/211 (100.0%)`, `colour 207/211 (98.1%)` (4 Hindi tokens), `brand 185/185 (100.0%)`; `evaluate.py --agent my_agent.py --limit 20 --no-baseline` ran cleanly (`SCORE 0.0`).
- Open problems / next step: Implement `src/agent/numwords.py` for numbers, sizes, and price budgets.

## 2026-11-30 — Numbers, Budgets & Sizes (`numwords.py`)
- Created `src/agent/data/numbers_hi.json` (data-driven Hindi units, fractions `dedh`/`dhai`, `saadhe` prefix, multipliers `sau`/`hazaar`/`lakh`, and suffix budget markers including `tak`).
- Implemented `src/agent/numwords.py` (`read_numbers`, `read_budgets`, `read_sizes`, `NumberRead`, `Budget`, `SizeRead`, importing `vocab.normalize_token`/`normalize_tokens` and `data.load_rows()`).
- Created `scripts/numbers_coverage.py` (tune split only) and `tests/test_numwords.py` (invented examples only).
- Tune split coverage improved from `size (non-null): 125/188 (66.5%)` -> `187/188 (99.5%)`, `size (null): 23/23 (100.0%)`, `max_price (!=None): 154/156 (98.7%)`, `max_price (null): 55/55 (100.0%)`; `can_grow=True` at the very last token of a request occurred in `6/211` requests (all ending on a bare numeric size token).
- Verified `python -m unittest discover -s tests -v`: 24 tests passed (`0.024s`); `starter_kit/evaluate.py --agent my_agent.py --limit 20 --no-baseline` ran cleanly (`SCORE 0.0`).
- Open problems / next step: Await user review, then implement `state.py`, `corrections.py`, and `extractor.py`.

## 2026-11-30 — State, Incremental Extractor & Precision Coverage (`state.py`, `extractor.py`)
- Updated `src/agent/numwords.py`: added `SizeRead.can_grow` (`True` only for `"double"`/`"extra"`/`"x"` and waist tens `"twenty"`/`"thirty"`, never digit sizes or complete words like `"nine"`), and marked `"<N> thousand <sub_1_99>"` without `"hundred"` as `can_grow=True` when at the end of tokens (eliminating all 12 non-correction mid-stream `max_price` disagreements such as `1005` for `"one thousand five"`).
- Implemented `src/agent/state.py` (`FieldMention`, `FieldState`, `FilterState`, `hard_filters()`, `report_filters()`).
- Implemented `src/agent/extractor.py` (`extract()`, `Extractor` with `reset()`/`push()` and prefix cache, negation cue detection excluding bare `"no"`, category-aware size re-validation, `"approx"`/`"weak"`/`"min"` budget handling, and conflict/pending/last_changed tracking).
- Added `scripts/trace.py`, `scripts/extractor_coverage.py` (tune split only), and `tests/test_extractor.py`.
- Tune coverage results (`211` requests):
  - Final `report_filters` accuracy: `category 100.0%`, `colour 98.1%`, `size 99.5%`, `brand 100.0%`, `max_price 99.1%` (`plain`: 100% on all 5 fields).
  - Hard-filter disagreements: `0` in non-correction requests (`223` in `correction`-tagged prefixes before resolution).
  - Risk prefixes (`len(search(hard_filters)) == 1 != target`): `89` total, all `89` in `correction`-tagged requests (`0` in `plain`/`late_constraint`).
  - Potential: `163/211 (77.3%)` hit unique target via `hard_filters`, `1.74` avg words before end (`13.4%` vs `15.3%` oracle share).
- Verified `python -m unittest discover -s tests -v`: 30 tests passed (`0.025s`); `starter_kit/evaluate.py --agent my_agent.py --limit 20 --no-baseline` ran cleanly (`SCORE 0.0`).
- Open problems / next step: Implement `src/agent/corrections.py` (Step 7) to resolve mid-request and trailing corrections and handle `"size eight actually six"`.

## 2026-11-30 — Corrections Detection & Resolution (`corrections.py`)
- Created `src/agent/data/correction_markers.json` (general English markers; bare `"no"` excluded unless followed by `"wait"`/`"sorry"`/`"actually"`).
- Implemented `src/agent/corrections.py` (`find_markers`, `active_marker_clusters`, `promote_bare_reads_after_markers`, `compute_marker_open`, `is_not_x_but_y`) and integrated into `src/agent/state.py` (`FieldState.corrected`/`corrected_at`, `FilterState.marker_open`/`last_marker_index`) and `src/agent/extractor.py`.
- Added `tests/test_corrections.py` (updated `tests/test_extractor.py`), `scripts/correction_gaps.py`, and stability-window analysis in `scripts/extractor_coverage.py` (tune split only).
- Tune split results (`211` requests):
  - Marker false positives in non-correction requests: `0`.
  - Final `report_filters` accuracy: `category 100.0%`, `colour 98.1%`, `size 100.0%`, `brand 100.0%`, `max_price 99.1%`.
  - Hard-filter disagreements at/after new value in correction requests: `0`; non-correction disagreements: `0`.
  - Risk prefixes: `89` total (`32` before marker, `57` at/after marker while marker phrase is open/in-progress).
  - Potential: `195/211 (92.4%)` hit unique target via `hard_filters`, `2.04` avg words before end (`15.1%` vs `15.3%` oracle).
  - Stability table (`W=0..3`): `W=0`: `44` wrong prefixes, `177/211` safe reqs (`14.4%`); `W=1`: `22` wrong, `127/211` (`9.7%`); `W=2`: `12` wrong, `99/211` (`5.5%`); `W=3`: `5` wrong, `78/211` (`2.2%`).
- Verified `python -m unittest discover -s tests -v`: 36 tests passed (`0.034s`); `starter_kit/evaluate.py --agent my_agent.py --limit 20 --no-baseline` ran cleanly (`SCORE 0.0`).
- Open problems / next step: Design and approve the commit/wait policy plan (`searcher.py`, `confidence.py`, `policy.py`).

## 2026-11-30 — Sticky Marker Fixes & Policy Simulation (`policy_sim.py`)
- Updated `src/agent/data/correction_markers.json`: added `"make that/it"`, `"change that/it to"`, `"change to"`, `"no change..."`, `"no no"`, plus Hindi/Hinglish markers (`"nahi"`, `"matlab"`, `"mera matlab"`, `"arre"`, `"ruko"`, `"galti"`, `"ya phir"`).
- Updated `src/agent/corrections.py` and `src/agent/extractor.py`: sticky `marker_open` (default 6 tokens) across multi-word markers and trailing proper prefixes (`make`, `change`, `no`, `I`, etc.), fixing all 5 previously unresolved tune correction requests (`0` unresolved, `0` false positives in non-corrections).
- Re-ran `scripts/extractor_coverage.py` (tune): section `(c)(ii)` dropped from `57` to **`0`**; old 44 `W=0` wrong-committable prefixes broke down as `12` mid-phrase leaks + `32` pure look-ahead before marker (`24` non-pending); `W=1` has `2` wrong prefixes, `W=2` and `W=3` have `0`.
- Implemented and ran `scripts/policy_sim.py` (tune only, using `evaluate.py` constants): accuracy `0.972`; `W=2, MIN_FIELDS=4` achieves `0` wrong commits, `2.9%` earliness, `1.75` searches/req, `SCORE 39.1` (vs `38.9` never-commit-early); `W=1, MIN_FIELDS=4` achieves `1` wrong commit, `7.5%` earliness, `SCORE 41.4`.
- Diagnostic cross-tab on first committable unique prefix: `WRONG` (`n=18`) has `11/18 (61.1%)` ending in `,.;?!` vs `RIGHT` (`n=180`) having `18/180 (10.0%)`.
- Added invented-example tests in `tests/test_corrections.py`: all 37 unit tests pass (`0.035s`); `starter_kit/evaluate.py --agent my_agent.py --limit 20 --no-baseline` ran cleanly (`SCORE 0.0`).
- Open problems / next step: Propose the commit policy plan (`searcher.py`, `confidence.py`, `policy.py`, `agent.py`) for approval before modifying agent commit logic.

## 2026-11-30 — Local Narrowing (`searcher.py`) & Extended Policy Simulation
- Implemented `narrow(rows, filters)` in `src/agent/searcher.py` mirroring `search.py` semantics, plus `tests/test_searcher.py` verifying equivalence against `search.py` over 200 random catalogue filter combinations.
- Extended `scripts/policy_sim.py` (tune split only) with fresh-search (`A`), punctuation-tightened (`B`), and cached-narrowing (`C`, `F0 in {1, 2}`, `k=2000`, re-searching only on field value change or removal) variants.
- Tune results (`211` requests, all `acc=0.972`):
  - `A: W=1, MF=4`: `1` wrong commit (`dev-0256`), `7.5%` earliness, `1.75` searches/req, `SCORE 41.4`.
  - `B: W=1/punct=2, MF=4`: **`0` wrong commits**, `6.6%` earliness, `1.75` searches/req, **`SCORE 41.4`**.
  - `C: F0=2, W=2`: **`0` wrong commits**, `3.4%` earliness, **`1.25` searches/req (`0.25` wasted)**, `SCORE 40.4`.
  - `C: F0=2, W=1/p2`: `1` wrong commit, `7.9%` earliness, **`1.25` searches/req**, **`SCORE 42.6`**; re-searched in `43/211` requests (`F0=1`: `50/211`).
- Verified `python -m unittest discover -s tests -v`: 39 tests passed (`0.178s`); `starter_kit/evaluate.py --agent my_agent.py --limit 20 --no-baseline` ran cleanly (`SCORE 0.0`).
- Open problems / next step: Write the 5–10 line commit policy plan (combining `C` cached narrowing + `B` punctuation window + `MIN_FIELDS` / relaxed probes) for approval per `AGENTS.md` rule 12.

## 2026-11-30 — Approved Commit Policy & Full Agent Integration
- Documented policy in `docs/decisions.md` (`MIN_FIELDS=4`, `STABLE_WORDS=1`, `STABLE_WORDS_PUNCT=2`, `EARLY_SEARCH_K=2`, commit once, soft-mention & `min_price` consistency check, `finish()` cache reuse & relaxation).
- Updated `src/agent/config.py`, `src/agent/state.py` (`FieldState.ends_punct`), `src/agent/extractor.py`, `src/agent/searcher.py` (`Searcher`, `resolve_final_answer`), `src/agent/policy.py` (`decide`, `Decision`), `src/agent/agent.py` (`Agent`), and `scripts/policy_sim.py` (using shared `resolve_final_answer`).
- Added `tests/test_policy.py`; all 45 unit tests pass (`0.199s`).
- Tune consistency check (`outputs/results/tune_run1.jsonl`, 211 requests): accuracy `0.972`, wrong commits `0`, earliness `6.6%` (`0.95` words), searches/req `1.68`, latency `0.15 ms/word`, SCORE `41.5` (baseline `20.8`).
- Validation check (`outputs/results/validation_run1.jsonl`, 89 requests): accuracy `0.966`, wrong commits `0 in 0 requests`, earliness `7.7%` (`1.09` words), searches/req `1.78`, latency `0.17 ms/word`, SCORE `41.7` (baseline `18.1`).
- Open problems / next step: Analyse remaining misses on `tune_run1.jsonl` (e.g. `code_mixed` Hindi vocabulary) without touching validation.

## 2026-11-30 — Hindi-English (Hinglish) Support
- Analysed `tune` `code_mixed` patterns (`docs/hindi_patterns.md`) and verified `0/300` Devanagari requests in `dev.jsonl`.
- Created `src/agent/data/aliases_hi.json`, expanded `src/agent/data/numbers_hi.json` (`1..99`, fractions, multipliers, Hindi prefix/suffix budget markers), added `"nahi nahi"` to `correction_markers.json`, and implemented `src/agent/hindi.py`.
- Updated `vocab.py` (loading `aliases_hi.json` + fuzzy stop-words), `numwords.py` (`<X> hazaar <Y> sau`, `"number"`/`"no."`/`"naap"` size cues, Hindi size words adjacent to cues only, ambiguous `"do"`/`"ek"`/`"teen"` guards), and `extractor.py` (pending `"saadhe"` / `"saadhe <unit>"` / `"dedh"` / `"dhai"`, and fixed `"M size"` trailing after-cue not marking `pending=True`).
- Added `tests/test_hindi.py`; all 53 unit tests pass (`0.198s`).
- Tune `extractor_coverage.py`: `report_filters` final accuracy rose to `100.0%` across all 5 fields (`code_mixed` colour `77.8% -> 100.0%`, max_price `88.9% -> 100.0%`); section `(c)(ii)` remained `0`.
- Tune evaluation (`outputs/results/tune_run2.jsonl` vs `tune_run1.jsonl`): accuracy `0.972 -> 0.995`, wrong commits `0 -> 0`, earliness `6.6% -> 6.9%`, searches/req `1.68 -> 1.66`, SCORE `41.5 -> 42.6` (`code_mixed`: accuracy `0.722 -> 1.000`, SCORE `29.6 -> 42.4`, `0` wrong `code_mixed` requests).
- Validation was NOT run in this task per instructions.
- Open problems / next step: Await approval to run validation and final `dev.jsonl` evaluation / demo.

## 2026-11-30 — Validation Run 2, Tune Leftover Fix, Hardening & Stress Testing
- Validation (`outputs/results/validation_run2.jsonl`, aggregate only): accuracy `0.978` (baseline `0.483`), wrong commits `0 in 0 requests`, earliness `8.1%` (`1.13` words), searches/req `1.78`, latency `0.15 ms/word` (p95 `0.43 ms`), SCORE `42.4` (baseline `18.1`); all 5 filter accuracies `1.00`.
- Fixed `tune_run2` miss (`dev-0214`, trailing `"dress"` held `pending=True` as prefix of `"dress shirt"`): added `finish_filters(state)` in `src/agent/state.py` (re-exported in `extractor.py`) and used it in `agent.py:finish()`, raising `tune` (`outputs/results/tune_run3.jsonl`) to `1.000` accuracy (`211/211`), `0` wrong commits, SCORE `42.8`.
- Hardened `src/agent/agent.py`: `try/except Exception` wrappers in `observe()` and `finish()`, `_sanitize_word` (non-str coercion, control-char stripping, `<= 128` char truncation), `_degraded` flag + ordered `_fallback_finish()`, `MAX_EARLY_WORDS = 200` guard, and `agent.stats`.
- Added 2,000-request fuzz + raising-`tools.search` suite (`tests/test_fuzz.py`) and synthetic stress generator (`scripts/gen_stress.py`, seeds 1–4, 500 reqs each).
- Fixed 3 general parsing gaps found on stress seeds 1–3 (`139` `/-` rupee notations, `47` `"X thousand Y hundred"` + `"three thousand 10 UK"`, `5` `"for Rs <N> or less"` weak-prefix shadowing): updated `vocab.py`, `numwords.py`, `tests/test_vocab.py`, and `tests/test_numwords.py`.
- Stress results (after fixes; all 4 seeds have `0` degraded events and `1.00` accuracy on all 5 filters):
  - `stress_1`: acc `1.000` (was `1.000`), wrong commits `3` (was `2`), SCORE `41.3` (was `41.4`).
  - `stress_2`: acc `1.000` (was `0.990`), wrong commits `2` (was `2`), SCORE `41.0` (was `40.4`).
  - `stress_3`: acc `0.998` (was `0.994`), wrong commits `2` (was `3`), SCORE `41.0` (was `40.7`).
  - `stress_4` (fresh): acc `0.996`, wrong commits `0 in 0 requests`, SCORE `40.8`.
  - Remaining 7 wrong commits (seeds 1–3) are all causal trailing corrections arriving after `>=4` fields + filler words; remaining 3 wrong finals (seeds 3–4) are synthetic conflicting `"Shirt"` + `"gown"`/`"frock"` generator pairs.
- Verified `tune` after fixes (`outputs/results/tune_run4.jsonl`): accuracy `1.000`, wrong commits `0`, earliness `6.9%`, searches/req `1.66`, SCORE `42.8`; all `56` unit tests pass.
- Open problems / next step: Final `dev.jsonl` evaluation / submission checklist & optional demo.

## 2026-11-30 — Stress Generator Fix, W Comparison, Final Dev Run & Docs
- **Small fixes**:
  - Added `"shirt dress"` / `"shirt dresses"` (`-> dresses`, `high`) in `src/agent/data/aliases.json` and `extract(..., final=True)` size re-validation when `finish()` ends on a `pending` category (`"shirt"`).
  - Fixed `scripts/gen_stress.py` so title fragments never slice category/alias tokens out of multi-word titles, allowing full product-line phrases only together with the SAME category; regenerated `stress_1..4.jsonl` (500 reqs each): all 4 seeds scored **`1.000` accuracy** (`stress_1`: `3` wrong commits, `SCORE 41.1`; `stress_2`: `3` wrong, `SCORE 40.9`; `stress_3`: `0` wrong, `SCORE 41.8`; `stress_4`: `0` wrong, `SCORE 41.7`).
  - Added unit tests for `"shirt dress"` / `"shirt dresses"` / `"dress shirt"` longest-match and `"a shirt and a dress"` conflict/wait (`tests/test_vocab.py`, `tests/test_extractor.py`, `tests/test_policy.py`).
  - Removed unused legacy fields `commit_threshold` and `min_stable_words` from `src/agent/config.py` and updated `tests/test_config.py`.
- **W comparison (`tune` + `stress_1..4`)**: Setting A (`STABLE_WORDS=1, STABLE_WORDS_PUNCT=2`) vs Setting B (`2, 3`): A beat B on all 5 datasets (`+7.8` total SCORE: `208.3` vs `200.5`; wrong commits `6` vs `5` = `+1`); defaults kept at `(1, 2)`.
- **Final `dev.jsonl` evaluation (`outputs/dev_run.jsonl`, `outputs/dev_run_output.txt`)**:
  - `dev` (`300`): accuracy `1.000` (baseline `0.527`), wrong commits `0`, earliness `7.3%` (`1.03` words vs `16.3%` oracle), searches/req `1.69` (wasted `0.69`), latency `0.14 ms/word` (`0.43 ms` p95), **SCORE `43.0`** (baseline `20.0`), all 5 filters `1.00`.
  - Aggregate split breakdown via `scripts/summarize_run.py` (`outputs/dev_results_summary.md`): `tune` (`211`): SCORE `42.8` (baseline `20.8`), acc `1.000`, wrong `0`; `validation` (`89`): SCORE `43.3` (baseline `18.1`), acc `1.000`, wrong `0`, earliness `8.1%`.
- **Documentation**: Updated `README.md`, `AGENTS.md` Section 8, `docs/findings.md`, wrote `docs/abstract_draft.md` (`460` words `<= 500`), and wrote 3-minute `docs/video_script.md`.
- Open problems / next step: Submission packaging check (`submission/CHECKLIST.md`) and optional Streamlit/voice demo (`demo/`).

## 2026-11-30 — Streamlit Text & Optional Voice Demo (`demo/`)
- Updated `scripts/summarize_run.py` to also write `outputs/summary_numbers.json` alongside `outputs/dev_results_summary.md` so the demo loads benchmark numbers dynamically without parsing markdown or hardcoding metrics.
- Created `demo/helpers.py`: non-UI streaming simulator (`DemoTools` counting searches via `evaluate.Tools` with zero extra catalogue lookups, `run_trace`, side-by-side `BaselineAgent`, `load_summary_numbers`) plus 8 invented example requests covering plain, `"forty five hundred"`, mid-request correction, trailing correction, late constraint, 2 Hinglish requests, and `"loafers"` distractor.
- Created `demo/app.py` (Streamlit text + optional voice tabs with live word-by-word highlighting, filter confidence & corrected/pending/conflict markers, counted searches/matches, `COMMITTED at word N of M` banner, baseline side-by-side, and benchmark table) and `demo/voice.py` (uses `st.audio_input`/file upload + optional local `faster-whisper`/`openai-whisper` word timestamps, graceful install message if absent, explicit model-size confirmation before downloading).
- Updated `requirements-demo.txt` (commented `faster-whisper` / `openai-whisper`), added `demo/README.md`, and added `tests/test_demo_import.py`.
- Open problems / next step: Run `streamlit run demo/app.py` interactively and verify `submission/CHECKLIST.md`.

## 2026-11-30 — Self-Contained Offline Web Demo (`demo/web_demo.py`, `demo/static/index.html`)
- Extended `demo/helpers.py` (`WebDemoRunner`, `validate_request_text`, `MAX_BODY_BYTES=4096`, `MAX_TEXT_CHARS=600`, `MAX_REQUEST_WORDS=100`, `DemoTools.reset_for_request()`) holding one persistent `Agent` and `BaselineAgent` guarded by a `threading.Lock`.
- Created `demo/web_demo.py` (stdlib `ThreadingHTTPServer` bound to `127.0.0.1` only, `GET /` whitelisting only `demo/static/index.html`, rejecting `..`/`\` traversal, `GET /api/examples`, `GET /api/summary`, `POST /api/run` with `Cache-Control: no-store`, no CORS headers, friendly JSON errors, single-line stderr logging with `text_len` only).
- Created offline single-file `demo/static/index.html` (inline CSS/JS, `18px+` light high-contrast theme, `textContent`-only DOM rendering, keyboard shortcuts `Space`/`ArrowRight`/`R`, optional Web Speech API mic button, live speech bubble, 5 filter cards with confidence/corrected-strikethrough/waiting states, counted shelf card & commit banner, two-lane race vs baseline, final comparison card, accessible `Esc`-closable safety & summary dialogs, Presentation mode).
- Created `tests/test_web_demo.py` (live server on port 0 testing endpoints, all 8 examples, determinism, XSS-safe plain data handling, 400/413 rejection on empty/>600 chars/101 words/5000-byte body, traversal rejection, and server survival).
- Verified `python -m unittest discover -s tests` passing (`64` tests total).
- Open problems / next step: Verify `submission/CHECKLIST.md` and record demo video.

## 2026-11-30 — Diagnostic Gates/Readiness, Tunable W Budget, Session API & Complete Interactive HTML Demo
- **Agent diagnostic & search-budget semantics (zero commit changes at default)**:
  - Updated `src/agent/policy.py` (`Gate`, `Decision.gates` fixed 10-gate tuple, `Decision.readiness = passed / 10`) and `src/agent/agent.py` (pre-warmed cached `get_vocab()`, emitting `{"filters": ..., "confidence": readiness}` on filter/readiness change). Fixed commit gate `budget_ok` (`searches_made <= cap and not budget_blocked`) so `W=0` can commit on its 1 allowed search when unique.
  - Updated `src/agent/config.py` (`MAX_WASTED_SEARCHES=W -> max_searches_per_request = W + 1`, `Settings.max_wasted_searches`, `MAX_SEARCHES_PER_REQUEST` backward-compatible) and `src/agent/searcher.py` (`allow_over_budget=True` in `resolve_final_answer()` so `finish()` is always allowed and accuracy never drops below baseline).
  - Verified `outputs/dev_run.jsonl` is byte-identical via `dev_run_verify.jsonl` (`SCORE 43.0`, `accuracy 1.000`, `0` wrong commits) and `tune` stays `SCORE 42.8`, `0` wrong commits.
  - Added `scripts/search_budget.py` sweeping `W in {0, 1, 2, 3, 5, 10}` on `tune`, `stress_1`, `stress_2` -> `outputs/search_budget.json` & `outputs/search_budget.md` (`tune`: `W=0 -> SCORE 41.3`, `W=1 -> 42.5`, `W>=2 -> 42.8`).
- **Backend & Frontend (`demo/helpers.py`, `demo/web_demo.py`, `demo/static/index.html`)**:
  - Extended `POST /api/run` (`max_wasted`, per-word `gates` & `confidence`, `final_check`, `wasted_searches`, `budget_exhausted_at_word`), added live session endpoints `POST /api/session`, `/api/session/<id>/word`, `/api/session/<id>/finish` (max 4 sessions, 120s idle, 100 words, per-session lock, 404 unknown/expired), `GET /api/budget`, and 9th example chip `"9. Search budget demo (W=0 vs W=3)"`.
  - Upgraded `demo/static/index.html` with live safety checklist & readiness meter, final-check card details, allowed-wasted-searches slider + budget dialog, offline Voice simulation toggle, and Web Speech API Speak mode with stable-prefix + restart-on-revision + 2s silence auto-finish.
- Updated `docs/decisions.md`, `README.md`, `tests/test_policy.py`, and `tests/test_web_demo.py`; all tests pass.
- Open problems / next step: Verify `submission/CHECKLIST.md` and record demo video.
