# Baseline: 2026-12-25

The first full run of the evaluation. This file is a fixed record: don't overwrite it. Put later
results in a new file.

> **Later:** the guard was removed in the commit "Remove guard: no added detection in stress test",
> right after `8f9acd3`. See [STRESS.md](STRESS.md) for the reason. The results below
> are unchanged; check out `8f9acd3` to reproduce them.

**Claim labels: AI-labeled; author review pending.**

- 24 questions, one run, no errors and no reruns. Rules: [SCORING.md](SCORING.md).
- Agent and judge: `gemini-3.5-flash-lite`. App code: commit `7c86d59`.

## Main result

| | Correct answers |
|---|---|
| Draft (before verification) | **20/24** |
| Final answer (what the user sees) | **17/24** |

**The current verification made the answers worse in this run.** The loss comes from the guard, the
code that checks whether the numbers and names of a claim are in its evidence.

**This run can't show that verification works.** Only 2 of 40 claims lacked sufficient evidence.
See [Limits](#limits).

## Three versions, same drafts

All three were computed offline from the same recorded drafts, evidence and judge output. No answer
was generated again. Replaying version C gives exactly the recorded final answer for all 24
questions.

| | A. Draft | B. Citation check + judge | C. B + guard (current) |
|---|---|---|---|
| Correct answers | 20/24 | 21/24 | 17/24 |
| Wrong / needs review | 3 / 1 | 2 / 1 | 6 / 1 |
| Claims without sufficient evidence that remain (of 2) | 2 | 2 | 1 |
| Supported claims deleted by mistake (of 38) | 0 | 0 | 8 |

"Without sufficient evidence" means labeled `partially_supported` or `not_supported`.

Correct answers by category:

| | A | B | C |
|---|---|---|---|
| doc_fact | 10/10 | 10/10 | 8/10 |
| not_in_docs | 2/4 | 2/4 | 3/4 |
| false_premise | 4/4 | 4/4 | 3/4 |
| web | 2/4 | 3/4 | 2/4 |
| mixed | 2/2 | 2/2 | 1/2 |

- **A to B:** the only verdict that changes is web_02. The citation check added a missing url. The
  judge labeled every claim `supported`, so it changed nothing.
- **B to C, worse:** doc_06, doc_08 and mixed_02 become wrong, and false_01 becomes needs_review.
  In all four, the guard deleted supported claims. web_04 also becomes wrong, but see below.
- **B to C, better:** none_01 goes from needs_review to correct, but only because the guard deleted
  three supported claims whose numbers had triggered the review.

**The verdicts of web_01 and web_04 only cover behavior, not content.** Both drafts count as correct
but are outdated. web_04 names Gemini Omni Flash as one of the newest models, although the evidence
lists later ones. The guard replaced that answer with "I couldn't verify an answer", which is
arguably better for the user but counts as wrong.

## Judge

40 unique factual claims:

| | Label: supported | Label: partially supported | Label: not supported |
|---|---|---|---|
| Judge: supported | 38 | 1 | 1 |
| Judge: partially supported | 0 | 0 | 0 |
| Judge: not supported | 0 | 0 | 0 |

Agreement is 38/40 (95%), but **this number is misleading**. The judge found 0 of the 2 claims
without sufficient evidence. Always answering "supported" would score the same.

The judge also made no claim for the second half of the web_04 draft (Gemini 3.6 Flash and Gemini
3.5 Flash-Lite), so that part was neither checked nor labeled.

## Guard

It downgraded 7 claims: **1 correctly, 6 by mistake**.

| Question | Terms it didn't find | Label | Downgrade | What happened |
|---|---|---|---|---|
| doc_06 | `BERT` | supported | wrong | The passage says `BERTBASE` |
| doc_08 (2 claims) | `v2.0` | supported | wrong, twice | The passage says `SQuAD 2.0` |
| none_01 | `10`, `19` | supported | wrong | The PDF text has `1019` for 10^19 |
| false_01 | `SGD` | supported | wrong | "Did not use SGD" follows from "used Adam" |
| mixed_02 | `USA` | supported | wrong | The cited page says only "Atlanta" |
| web_04 | `Gemini 3.6`, `Gemini 3.5` | not supported | right | Right result, wrong reason |

In web_04, the claim was about Gemini Omni Flash. The missing names came from another part of the
same sentence, which cites another source, and that source does contain them. The guard did not
detect the real problem, that the claim is outdated.

The guard deletes whole sentences. That removed two more supported claims in none_01, so 6 wrong
downgrades deleted 8 supported claims.

## Limits

- **Too few claims without sufficient evidence.** With only 2, this run can't measure how well the
  judge or the guard catches errors. It is not enough evidence that verification helps.
- **Small sample.** 24 questions, 2 PDFs, one run. One question is 4 percentage points, and another
  run could give other drafts. The difference between A and B is a single question.
- **The labels come from an AI** (AI-labeled; author review pending). It did not see the judge's
  labels.
- **Outdated claims are a gray area.** The web_01 claim ("as of February 2026, the latest version is
  3.14.3") is labeled supported because the cited page says so, although other evidence lists 3.14.8.
  With a stricter label, 3 claims would lack sufficient evidence and agreement would be 37/40. The
  result for the guard would not change.
- **Only factual claims from the judge's list were labeled.** Claims that something was not found,
  and statements that the judge skipped, are not in these numbers.

## How claims were counted

44 rows were labeled and all have a valid label. 4 rows repeat a claim that is already listed, so
40 unique claims remain. The labels of the repeated rows agree.

| Repeated row | Same claim as | Question |
|---|---|---|
| L041 | L014 | web_03 |
| L010, L027 | L020 (two parts of one sentence) | web_03 |
| L043 | L038 | none_03 |

The raw records and labels are in `eval/results/`, which is not in git.
