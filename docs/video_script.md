# 3-Minute Demo Video Script

**Target Duration:** 3:00 | **Focus:** Live word-by-word trace & verified benchmark results from `outputs/dev_results_summary.md` and `outputs/dev_run_output.txt`.

---

## [0:00 – 0:25] Hook & Problem Setup
- **Visual:** Terminal / split-screen showing a word-by-word stream arriving alongside the catalogue search interface (`starter_kit/evaluate.py`).
- **Voiceover:**
  > "When a shopper types or speaks a request one word at a time, waiting until the very last word misses the chance to respond early—but committing too soon risks locking in the wrong item if a user says 'actually, make that black'. Our anticipatory commerce agent runs purely on Python 3.9 standard library, with zero LLM calls, at `0.14` milliseconds per word—turning the baseline score from `20.0` to `43.0` with zero wrong commits on `dev`."

---

## [0:25 – 1:10] Architecture & Safety Principle
- **Visual:** Quick diagram of `word -> Extractor (+ Corrections) -> FilterState -> Searcher (counted) -> Policy (COMMIT / WAIT) -> finish()`.
- **Voiceover:**
  > "Our design rests on one rule: precision beats recall during streaming. Ambiguous phrases like 'shoes' or unfinished numbers like 'under two...' never enter `hard_filters`. We only issue an early `k=2` search once at least four high-confidence, non-conflicting filters exist, and we commit once—only when a single product matches, no correction marker or conflict is open, and filters stay stable for one word, or two words after punctuation."

---

## [1:10 – 1:45] Demo Case 1 — Plain Request Committing Early
- **Visual:** Run `scripts/trace.py` on an invented plain request:
  `"looking for black Pacevo running shoes size 9 under 4000 please"`
- **Voiceover:**
  > "Watch a straightforward request token by token. As 'black', 'Pacevo', 'running shoes', and 'size 9' arrive, `hard_filters` reaches four fields. Once 'under 4000' completes and one clean stability word ('please') passes without punctuation or retraction, the agent commits early—and `finish()` reuses the cached result with zero wasted re-search."

---

## [1:45 – 2:15] Demo Case 2 — Mid-Request Correction Waits Safely
- **Visual:** Run `scripts/trace.py` on an invented correction request with punctuation:
  `"show me black, Pacevo running shoes size 9, oops, grey please"`
- **Voiceover:**
  > "Now watch what happens when the shopper changes their mind. Notice the comma after '9,' triggers our `STABLE_WORDS_PUNCT=2` wait window, and as soon as 'oops,' arrives, `marker_open` stays sticky until 'grey' replaces 'black'. The agent never commits to the retracted black shoe—avoiding the full `1.0`-point wrong-commit penalty—and finishes on the right grey pair."

---

## [2:15 – 2:35] Demo Case 3 — Romanized Hinglish Code-Mixed Request
- **Visual:** Run `scripts/trace.py` on an invented Hinglish request:
  `"mujhe kaala Pacevo jacket M size dhai hazaar ke andar chahiye"`
- **Voiceover:**
  > "Hindi-English code-mixing works the same way through data tables in `aliases_hi.json` and `numbers_hi.json`: 'kaala' maps to black, 'dhai hazaar ke andar' becomes `max_price <= 2500`, while filler words like 'mujhe' and 'chahiye' are safely ignored."

---

## [2:35 – 3:00] Results, Cost & Closing
- **Visual:** Show summary table from `outputs/dev_results_summary.md` (`baseline` vs `ours` on `dev`, `tune`, `validation`, plus `stress_1..4`).
- **Voiceover:**
  > "On the 300-request `dev` set, baseline accuracy is `0.527` and SCORE is `20.0`. Our agent reaches `1.000` accuracy (`300/300`), `0` wrong commits, `7.3%` earliness, `1.69` searches per request, and **SCORE `43.0`**—holding up at `42.8` on `tune`, **`43.3` on held-out `validation`** (`1.000` accuracy, `0` wrong commits), and **`1.000` accuracy across 2,000 synthetic stress requests** (`0.30%` residual wrong-commit rate on late trailing corrections), at `0.14 ms/word` and zero API cost."
