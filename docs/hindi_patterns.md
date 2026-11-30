# Hinglish (`code_mixed`) Pattern Classes

Analysis of the `18` `code_mixed` requests in `outputs/splits/tune.jsonl` and Devanagari check across `starter_kit/dev.jsonl`.

## Script Check
- **Devanagari characters in `dev.jsonl`**: `0 / 300` requests. All code-mixed requests use **Romanized Hindi (Hinglish)** mixed with English retail terms. Devanagari support is skipped.

## Pattern Classes Observed (Tune Split)
1. **Colours**: Romanized Hindi colour words (`kaala`, `laal`, `bhura`) plus general Hinglish spelling/inflection variants (`kala/kaalaa/kaale/kaali`, `safed/safaid`, `neela/nila/neele/neeli`, `hara/hare/hari`, `peela/pila`, `gulabi`, `bhoora`, `sunehri`, `chandi`, etc.).
2. **Categories**: Mostly English product nouns (`shirt`, `jacket`, `hoodie`, `t shirt`, `dress`, `track pants`, `backpack`, `rucksack`, `wrist watch`, `jogging shoes`, `casual sneakers`), alongside general Hindi nouns (`joote`/`joota`, `topi`, `ghadi`, `kameez`, `thaila`, `chappal`).
3. **Numbers**: Hindi number phrases (`pandrah sau` = 1500, `saadhe teen hazaar` = 3500, `dhai hazaar` = 2500, `paanch hazaar` = 5000, `das` = 10 in size expressions). Ambiguous tokens (`ek`, `do`, `teen`) appear as fillers/English words (`ek Carrafel`, `ek aur baat`) and must only count as numbers when adjacent to a multiplier (`sau`, `hazaar`) or size cue.
4. **Budget Markers**: Post-number Hindi suffix phrases (`2000 tak`, `pandrah sau se kam`) and English prefixes (`budget`, `below`, `under`).
5. **Size Cues**: Post-value cue `"number"` (`das number`) alongside `"size"`, `"no."`, `"naap"`, and English cues.
6. **Fillers & Connectors**: `mujhe`, `mere liye`, `bhaiya`, `kya aapke paas`, `dikhao`, `dikhao na`, `milega`, `hai kya`, `chahiye`, `chahiye please`, `ek`, `wala`, `ka`, `aur haan`, `ek aur baat`.
7. **Corrections & Late Constraints**: Hindi correction markers (`nahi`, `matlab`, `mera matlab`, `ruko`, `galti`, `arre`, `ya phir`, `nahi nahi`) resolve prior fields; `aur` / `bhi` mark late constraints rather than corrections.
