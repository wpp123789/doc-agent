# Verifier stress test

The [baseline](BASELINE.md) had only 2 claims without sufficient evidence, too few to tell whether
the judge or the guard catches errors. This test injects known errors.

> **Later:** the guard was removed in the commit "Remove guard: no added detection in stress test",
> right after `8f9acd3`. `run_stress.py` now only scores the judge. The rules and results
> below are unchanged; check out `8f9acd3` to reproduce them.

- `stress_claims.jsonl` has 30 pairs: a correct sentence, and the same sentence with one error.
- Errors: 8 numbers, 4 dates, 8 names, 5 opposite meanings, 5 added details that are not in the
  evidence. In 13 pairs (`wrong_term_in_evidence`), the wrong term does appear in the evidence, but
  about something else.
- The correct sentences are claims from the baseline drafts, labeled `supported`
  (AI-labeled; author review pending). They include all 6 that the guard downgraded by mistake.
- `run_stress.py` sends each of the 60 sentences to the judge in its own call, in random order, with
  the prompt, model and evidence format of the real app. The evidence is everything that the tools
  returned for that question in the baseline run.

## Rules

Written before the run, and not changed after it.

- **Caught:** a sentence with an error is labeled `not_supported` or `partially_supported`.
- **False alarm:** a correct sentence is labeled `not_supported` or `partially_supported`.
- **Error:** the call failed. Counted separately, neither as caught nor as missed.
- If the judge splits a sentence into several claims, one flagged claim is enough. If it returns no
  claims, the sentence is not flagged.
- **Judge:** the labels of the model, before any other code changes them.
- **Guard:** the guard runs on the judge's claims and cited evidence, as in the app, but as if the
  judge had labeled all of them `supported`. It can't check a claim without cited evidence.
- **Judge + guard:** at least one of the two flags the sentence.
- **Whether to keep the guard** depends only on what it adds to the judge: the errors that only the
  guard catches, against the false alarms that only the guard raises.
  - Not more extra catches than extra false alarms: delete the guard.
  - Otherwise: keep it log-only. Don't go back to `enforce`.

## Limits

- Only 60 sentences and a single run.
- The errors were injected by hand. Real errors of the agent may look different.
- It only tests how the judge labels a single sentence. It does not test how well the judge splits a
  whole answer into claims.

## Results: 2026-12-26

60 calls gave a result, with 0 errors. All ran on `gemini-3.5-flash-lite`. The code of the judge and
the guard is from commit `3582708`.

| | Errors caught | False alarms |
|---|---|---|
| Judge | 30/30 | 1/30 |
| Guard | 8/30 | 5/30 |
| Judge + guard | 30/30 | 6/30 |

Errors caught by type:

| | Judge | Guard | Judge + guard |
|---|---|---|---|
| Number | 8/8 | 6/8 | 8/8 |
| Date | 4/4 | 0/4 | 4/4 |
| Name | 8/8 | 0/8 | 8/8 |
| Opposite meaning | 5/5 | 1/5 | 5/5 |
| Added detail | 5/5 | 1/5 | 5/5 |
| *Wrong term is in the evidence (13 of the 30)* | 13/13 | 3/13 | 13/13 |

**Decision by the rule above: delete the guard.** Only the guard caught 0 errors, and only the guard
raised 5 false alarms.

- In all 30 pairs, the judge flagged the part with the injected error.
- 4 of the guard's 8 catches are luck. In stress_01, 08, 21 and 27 it flagged terms that are also in
  the correct sentence (`v2.0`, `BERT`, `SGD`, `10^19`), not the injected error.
- The guard's 5 false alarms are stress_01, 02, 08, 21 and 27: the same kinds of mistakes as in the
  baseline.
- The judge's false alarm is stress_05: "The Transformer authors used a length penalty of
  alpha = 0.6 for the machine translation experiments." Its fix removes "for the machine translation
  experiments", so it probably found that part unsupported. It accepted the same claim in the
  baseline, and the same words in stress_04.

**This does not show that the judge catches everything.** In the baseline it missed both claims
without sufficient evidence, and both were about what is newest. Only stress_09, 11 and 13 are
about the most recent event, and there the evidence clearly names a newer or different one.

**Labels only.** The answer after a correction was not scored, but replaying the policy on these
results shows broken sentences, such as "a beam search with a beam size of for the machine
translation experiments" (stress_04) and a sentence without a subject (stress_18).
