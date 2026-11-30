# AGENTS.md: AgentX Challenge 1 (Anticipatory Commerce)

Read this file fully at the start of every session and follow it. Read docs/findings.md at the start of every session. If anything here disagrees with `starter_kit/evaluate.py`, evaluate.py wins; tell the human about the mismatch.

## 1. Project
We build a text-only shopping agent. A shopper's request arrives one word at a time ("I'm looking for black Pacevo running shoes size nine under four thousand please"). After every word the agent predicts filters (category, colour, size, brand, max_price), searches early, and decides COMMIT NOW or WAIT. The final answer is checked against the full request in `finish()`. Goal: commit to the correct product as early as possible and avoid wrong commits.

## 2. Starter kit facts (in `starter_kit/`, read-only)
- Python 3.9+, standard library only. Our code must run on Python 3.9 (no `match`, no `X | Y` runtime type unions).
- `catalogue.csv`: 1,074 rows (`product_id, title, brand, category, colour, size, price, description`), prices in rupees, each size of a product is its own row, all brands fictional.
- `search.py`: exact filters plus keyword ranking, no synonyms. `search(query="", filters=None, k=10)`.
- `dev.jsonl`: 300 requests with `id, text, words, filters {category, colour, size, brand, max_price}, target, earliest, tags`. Tags: `correction` (mid-request, or a trailing "...sorry, I meant size ten"), `late_constraint`, `code_mixed`. `earliest` is analysis only.
- The hidden test set has ~300 different requests over the same catalogue, with wording not in dev.
- Agent interface (a class named `Agent`):
  ```python
  class Agent:
      def __init__(self, tools): ...     # tools.search(query="", filters=None, k=10); tools.record_search(n=1)
      def start(self, request_id): ...   # reset ALL per-request state here; one Agent object serves every request
      def observe(self, word): ...       # None = wait; {"commit": "P0123"}; {"filters": {...}, "confidence": 0.8}; keys can combine
                                         # emit {"filters": ...} on every change
      def finish(self): ...              # return final product_id; None keeps the last commit
  ```
- Commit semantics: re-committing the same product is not a new commit; committing a different product is a new commit; every commit of a non-target product is a wrong commit.
- Runs: `python starter_kit/evaluate.py` (baseline), `python starter_kit/evaluate.py --agent my_agent.py`, with `--log FILE`, `--limit N`, `--data FILE` (score another .jsonl such as a validation split), `--no-baseline`.
- Search rule: every search counts. At run time the catalogue may be accessed ONLY through `tools.search` (or an external service plus `tools.record_search`). Reading `catalogue.csv` at start-up to build vocabularies is allowed. The agent must never read `dev.jsonl` or any test data at run time.

## 3. Scoring (per request, averaged, x100)
```
score = (0.4 + 0.6 x earliness if final answer right, else 0) - 1.0 x wrong_commits - 0.02 x wasted_searches (max 10)
earliness = words still to come at first target commit / words in request
            (0 if never committed, any wrong commit, or wrong final answer)
wasted_searches = searches - 1
```
Baseline: score 20.0, accuracy 0.527 on dev. Accuracy must not fall below the baseline. A wasted search costs 2 points, about half a word of earliness. Aim for 1 to 3 searches per request, search only when the parsed state could plausibly give a unique row, reuse the cached result in finish() when the final filters equal the last searched filters. Read the weights from `evaluate.py`, never hardcode them.

## 4. Priorities
1. Zero wrong commits. 2. Correct final answer (at least baseline accuracy). 3. Earliness. 4. Fewer wasted searches.
Must-haves: filter prediction with confidence driving commit/wait; early searches verified in `finish()`; mid-request corrections and late/trailing constraints. Stretch (only after must-haves): Hindi-English code-mixed, voice demo, tunable search limit.

## 5. HARD RULES
**Git and secrets**
1. NEVER run any git command (init, add, commit, push, pull, checkout, reset, stash, rebase, remote, config, anything). The human handles version control.
2. NEVER create, edit or delete `.git/`, `.gitignore`, `.env`, `.env.example` unless the human's current message explicitly asks for it (the one-time bootstrap prompt does). Otherwise propose changes in text.
3. NEVER push, upload, publish or share anything. No network requests except to the LLM provider named in `.env`, and only if `USE_LLM=true`.
4. NEVER open, print, log or echo `.env` or any secret. Read settings only through `src/agent/config.py`.

**Evaluation integrity**
5. NEVER modify anything in `starter_kit/`. Wrap, never edit.
6. NEVER hardcode answers, product IDs, request ids or dev texts. The agent must generalise to unseen wording.
7. NEVER look products up in the catalogue at run time except through `tools.search`.
8. NEVER tune on all of dev. Tune on the tune split and report validation numbers as the honest ones.
9. NEVER loosen wrong-commit protection to gain earliness without showing wrong-commit counts before and after.
10. Keep no state between requests; reset everything in `start()`.

**Working style**
11. Standard library only (Python 3.9). No new packages. Demo extras (Streamlit, speech-to-text) go only in `requirements-demo.txt` and `demo/`.
12. Before touching the commit policy, write the plan in 5 to 10 lines and wait for approval.
13. Keep code simple, typed, commented where non-obvious. Prefer rules and catalogue-derived vocabularies over LLM calls (latency per word is reported).
14. Do not delete files. List them and ask.
15. After each change run the tests and the official `evaluate.py`, and report what passed and the numbers.
16. At the end of each session append an entry to `docs/SESSION_LOG.md` (changes, scores, open problems, next step).
17. When unsure about scoring or the interface, read `starter_kit/evaluate.py`. Do not guess.

## 6. Layout
```
AGENTS.md
my_agent.py                # thin shim: adds src/ to sys.path, exposes Agent for evaluate.py --agent
starter_kit/               # READ-ONLY originals (catalogue.csv, search.py, dev.jsonl, evaluate.py, README)
_originals/                # original starter zip (git-ignored)
src/agent/                 # config.py, data.py, vocab.py, numwords.py, state.py, extractor.py,
                           # corrections.py, hindi.py, searcher.py, confidence.py, policy.py, llm.py, agent.py
src/agent/data/            # aliases.json, aliases_hi.json
scripts/                   # run_baseline.py, make_splits.py, tune.py, analyze_errors.py (tooling only)
tests/                     # unittest
demo/                      # app.py, voice.py
outputs/                   # splits/, results/, plots/, cache/ (git-ignored), dev_run.jsonl, dev_results_summary.md
docs/                      # decisions.md, SESSION_LOG.md, starter_kit_hashes.txt, abstract_draft.md, video_script.md
submission/CHECKLIST.md
```
Naming rules: never name a module `numbers.py`, `parser.py`, `search.py`, `evaluate.py`, `random.py` or anything else that shadows the standard library or the starter kit (use `numwords.py` and `extractor.py`).

Data flow per word: `word -> extractor (+ corrections) -> FilterState -> searcher (counted) -> confidence -> policy -> COMMIT or WAIT`; at the end `finish() -> final verification search with full-request filters -> product_id`.

## 7. Commit policy principle (to be designed and approved before coding)
The target satisfies every subset of the final filters, so a commit is safe when the parsed filters are a correct subset, exactly one row matches, and there is no misread filter, retracted value or unfinished token.
Precision beats recall in the parser: a missed mention only delays a commit, a misread mention can cause a wrong commit. Ambiguous or low-confidence values are never used as hard search filters; drop them from the search and use them only as a consistency check on the single returned row (if the row contradicts them, wait).
Commit now only if `P(correct) x gain > (1 - P(correct)) x loss`, where gain is about `0.6 x words_saved / N` and loss is about `1.0 + 0.6 x earliness we would otherwise have had`. Signals for P(correct), all obtained from counted searches or the parse: a single distinct product remains, relaxed probes show unspecified attributes cannot change the winner, filters stable for several words, no incomplete number ("under two..."), no recent correction, low risk of a trailing correction or late constraint, parser confidence. `finish()` always runs a final full-request search so accuracy never drops below baseline.

## 8. Status (human updates each session)
- Baseline (dev): 20.0, accuracy 0.527
- Current best (dev): SCORE 43.0, accuracy 1.000, wrong commits 0, earliness 7.3%, searches/req 1.69
- Current best (tune): SCORE 42.8, accuracy 1.000, wrong commits 0, earliness 6.9%, searches/req 1.66
- Current best (validation): SCORE 43.3, accuracy 1.000, earliness 8.1%, searches/req 1.78
- Wrong commits (validation): 0 in 0 requests
- Next task: submission review & optional demo (`demo/app.py`, `demo/voice.py`)