# Commit Policy Decisions

## Rationale (Plain Language)
Because a wrong early commit costs `1.0` point per request (plus loses the entire `0.6 × earliness` bonus), while a missed early commit still earns the `0.4` accuracy score in `finish()`, the policy is conservative:
- **Wait until the parse is specific enough**: only run early searches once at least `MIN_FIELDS=4` high-confidence, complete, non-conflicting hard filters are present, avoiding wasted searches on broad prefixes.
- **Guard against corrections and unfinished tokens**: never commit while a correction marker is open (`marker_open`), any phrase or number is unfinished (`any_pending`), a negation flag is active, or any field has an unresolved conflict.
- **Require short post-change stability**: wait `STABLE_WORDS=1` word after the most recent hard-filter change, or `STABLE_WORDS_PUNCT=2` words if that token ended with punctuation (`,`, `.`, `;`, `?`, `!`), which signals clause boundaries where corrections frequently follow.
- **Verify soft constraints locally**: even when hard filters narrow to one row, check that the single returned row does not contradict any low-confidence/candidate-set soft mentions or `min_price`.
- **Commit at most once, verify at end**: a single early commit locks in earliness if right; `finish()` always verifies against the final full-request hard filters (reusing the cached search result when unchanged) so late corrections still produce the right final answer.

## Exact Rules & Defaults
- **Settings**:
  - `MIN_FIELDS = 4`
  - `STABLE_WORDS = 1`
  - `STABLE_WORDS_PUNCT = 2`
  - `EARLY_SEARCH_K = 2`
  - `MAX_WASTED_SEARCHES = 9` (default; maps to `MAX_SEARCHES_PER_REQUEST = W + 1 = 10`. Setting `MAX_WASTED_SEARCHES=W` in the environment sets total early-search cap `= W + 1`; `MAX_SEARCHES_PER_REQUEST` remains supported as total cap).
- **Early Search (`observe`)**:
  - Do not search during `observe()` once an early commit has been made, or while `len(hard_filters(state)) < MIN_FIELDS`, or when `searches_made >= MAX_SEARCHES_PER_REQUEST` (`W + 1`).
  - Search with `hard_filters(state)` and `k = EARLY_SEARCH_K` (`2`) only when `hard_filters(state)` differs from the last searched filters.
- **Commit Gates & Readiness (`policy.decide`)**:
  `decide()` always evaluates 10 read-only safety gates in fixed order:
  1. `enough_hard_filters` (`>= MIN_FIELDS`)
  2. `exactly_one_row` (`len(hits) == 1`)
  3. `no_open_marker` (`marker_open == False`)
  4. `nothing_pending` (`any_pending == False`)
  5. `no_negation` (`negation == False`)
  6. `no_conflict` (`any_conflict == False`)
  7. `stable_long_enough` (`t - max_last_changed >= STABLE_WORDS`, or `STABLE_WORDS_PUNCT` on `, . ; ? !`)
  8. `soft_mentions_consistent` (single row matches all soft/candidate mentions and `min_price`)
  9. `search_budget_available` (`searches_made < W + 1`)
  10. `not_already_committed`
  - `readiness = passed_gates / total_gates` (in `[0.0, 1.0]`). **Readiness is a transparent safety-check score, NOT a calibrated probability**: the agent commits only when **all** 10 gates pass. `observe()` emits `{"filters": ..., "confidence": readiness}` (plus `"commit"` when committing) whenever filters or readiness change.
- **Final Verification (`finish`)**:
  - Resolve from the final `finish_filters(state)`.
  - If final filters equal `searcher.last_filters` and `len(searcher.last_hits) == 1`, reuse `searcher.last_hits[0]["product_id"]` with zero new searches.
  - Otherwise run `k=10` verification search with `allow_over_budget=True` (progressively relaxing `max_price`, `size`, `colour`, `brand`, `category` if empty). Because the final-answer search in `finish()` is **always** allowed so accuracy never drops below baseline even when `W = 0`, total counted searches can equal `W + 2` (or slightly more on relaxation) in rare cases where a constraint changes after early search already spent `W + 1`.
  - Independent of any earlier commit.
