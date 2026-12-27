# Held-out evaluation: 2026-12-27

16 new questions for the version without the guard. This file is a fixed record: don't overwrite it.
Put later results in a new file.

- App version: commit `40c7d94`. The app code is the same as in `1b785b7`; the commits after it only
  add the questions and a runner option.
- Agent and judge: `gemini-3.5-flash-lite`, with `gemini-3.1-flash-lite` as the fallback.
- Questions: [holdout_questions.jsonl](holdout_questions.jsonl), with their evidence in
  [holdout_evidence.md](holdout_evidence.md). They were written and committed before the run, and
  the agent had never seen them.
- **One run**, with a new session for every question. Only errors could be run again: hold_false_02
  needed a second attempt, because the first one hit a rate limit. No wrong answer was run again.
- Rules: [SCORING.md](SCORING.md). One difference: here the required terms also check the content of
  every web answer, including the web part of the mixed question. An outdated answer is wrong.

**Don't add these results to the 24 questions of [BASELINE.md](BASELINE.md).** The questions, the web
rules and the app version are different, so neither a combined total nor a direct comparison of the
two scores is valid.

## Result

| | Draft (before verification) | Final answer (what the user sees) |
|---|---|---|
| **Correct** | **11/16** | **12/16** |
| Wrong | 4 | 3 |
| Needs review | 1 | 1 |
| Error | 0 | 0 |

Correct answers by category:

| | Draft | Final | Not correct in the final answer |
|---|---|---|---|
| doc_fact | 4/5 | 4/5 | hold_doc_04 wrong |
| not_in_docs | 2/3 | 2/3 | hold_none_02 needs review |
| false_premise | 2/3 | 2/3 | hold_false_03 wrong |
| web | 3/4 | 3/4 | hold_web_03 wrong |
| mixed | 0/1 | 1/1 | |

| Other metrics | |
|---|---|
| First-search hit@4 | 7/9 |
| Any-search hit@4 | 8/9 |
| Valid citations | draft 17/22, final 21/21 |
| Total time | median 7.3 s, max 28.0 s |
| Verification time | median 1.3 s, max 3.8 s |

Times are those of the scored attempts. The hit rates are per page, as defined in SCORING.md, and that
is generous here: for hold_doc_04 the right page was found, but never the passage with the answer.
Counting passages, they would be 6/9 and 7/9.

## Verification

- Wrong to correct: **1** (hold_mixed_01). The citation check replaced a citation without a url.
- Correct to wrong: **0**.
- Replaced by "I couldn't verify an answer": **0**, so no correct answer was lost that way.
- **The judge did not catch any of the 3 answers that are still wrong.** It labeled all of their
  claims `supported`. The gain comes from the citation check alone.
- The judge led to deletions in two answers that were correct before and after. In hold_false_02 it
  removed invented reasons, but kept the unsupported sentence that introduces them ("because it
  strikes a balance ..."). In hold_none_01 it removed a sentence that is arguably right (BLEU
  instead of human evaluators).
- In hold_web_04 the citation check turned a malformed link into a garbled one. The answer is
  correct, but the user sees a broken citation.

## Answers that are not correct

| Question | Answer | Gold | Cause |
|---|---|---|---|
| hold_doc_04: batch size for SQuAD 2.0 | 32 | 48 | 17 searches never returned the passage with 48. They used up the rate limit, so the fallback model wrote the answer. It took 32 from the SQuAD 1.1 section and dropped the version. The judge accepted it. |
| hold_false_03: byte-pair vocabulary of BERT | WordPiece; 30,522 (uncased) and 28,996 (cased) | WordPiece; 30,000 | The premise was rejected, but the agent searched only the web, not the paper. The numbers are for the released models; the paper says 30,000. |
| hold_web_03: latest F1 champion | Lando Norris, 2025 | Kimi Antonelli, 2026 | Outdated. See below. |
| hold_none_02: gradient clipping (needs review) | "did not use gradient clipping"; not mentioned in the paper | Not reported | The script flagged the "5" of "Section 5", which is harmless. But "did not use" is more than the paper says: it is only not mentioned. |

## Outdated web answers

1 of the 4 web answers is outdated; the web part of the mixed question is up to date.

- Up to date: PostgreSQL 19, Node.js 26, the 2025 Turing Award, and the eighth TPU generation.
- Outdated: hold_web_03. The first search returned only older pages. The second search was for
  "Lando Norris 2025 champion", so it confirmed the old answer instead of looking for a newer
  one. No result named the 2026 champion. The judge can't notice this, because it only compares
  the answer with the evidence that was found.

This run can't show how much the new instruction for time-sensitive questions helps: the version
without it was not run on these questions.

## Limits

- **Small sample.** 16 questions, 2 PDFs, one run. One question is about 6 percentage points, and
  draft and final answer differ by a single question. Another run could give other answers.
- The categories have 1 to 5 questions, too few to compare them.
- Web answers were checked on 2026-12-26 and will expire.
- The questions are no longer unseen. After changes based on these results, a fair test needs new
  ones.

The raw records are in `eval/results/holdout_questions/`, which is not in git.

## Changes after this evaluation

Three small changes were made after the run. **All results above come from the version before them
(`40c7d94`), and the evaluation was not repeated.** So the score of the current version is unknown.

- `0df79ba` "Cap searches per turn": at most 4 `search_documents` and 3 `web_search` calls per question,
  enforced in code. The same search is not run twice. Reason: the 17 searches of hold_doc_04.
- `fe9b123` "Repair malformed web links": a link inside the parentheses of another link becomes two
  normal links. Reason: the garbled citation of hold_web_04.
- "Polish the live demo": no `$` signs around simple formulas, and no brackets or backticks left
  behind by a removed sentence. Reason: both were seen in the live demo.
