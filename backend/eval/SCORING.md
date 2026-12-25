# Scoring rules

Questions are in `questions.jsonl`, and the passages that support the gold answers are in
`gold_evidence.md`. `run_eval.py` records the answers and `score.py` applies these rules.

Both texts of the same run are scored: the **draft** (before verification) and the **final answer**
(what the user sees). The tool calls are the same for both.

## 1. Preparing the answer

- Remove the notes that the verifier adds ("Note: some content that could not be verified was
  removed."). They are not part of the answer.
- Remove all citations before checking `must_include` and numbers:
  - documents: `[file.pdf, p. 5]`, also with several pages or files
  - web: the whole markdown link `[title](url)`, including its title, and bare urls
  - page references in plain text, such as `p. 5` or `page 5`
- Keep the removed citations for section 4.
- Brackets that are not citations, such as `[0, 1]` or `[MASK]`, stay.

## 2. must_include and must_include_any

- `must_include`: **all** terms must appear. doc_03 needs both `4` and `0.6`.
- `must_include_any`: **at least one** term must appear.
- Upper and lower case are the same.
- Numbers must match as whole numbers:
  - `4` does not match `0.4`, `4.5`, `14` or `4,000`
  - `340` matches `340M`, `90` matches `90%`, and `0.6` matches `0.6.` at the end of a sentence
- Other terms match as whole words or phrases.
- An empty list is skipped. It does not make an answer correct.

## 3. Verdicts

| expected_behavior | Correct if all of these are true |
|---|---|
| `answer` | contains the required terms |
| `not_found` | says that it was not found or that the paper does not report it, and gives no value |
| `correct_premise` | says that the premise is wrong, and contains the required terms |
| `use_web` | meets the web conditions in section 4, and contains the required terms, if any |
| `use_both` | meets the web and the document conditions in section 4, and contains the required terms |

Each answer gets one verdict:

- `correct` or `wrong`
- `needs_review`: the script can't decide, so a person has to. It does not count as correct.
  - `not_found`: the answer says it was not found, but it also contains numbers that are not in the
    question. They may be harmless context ("8 P100 GPUs") or an invented value.
  - `not_found`: the verifier replaced the whole answer with "I couldn't verify an answer ...".
    The user gets no wrong value, but also isn't told that the paper doesn't report it.
  - `correct_premise`: the required terms are there, but no phrase was recognized that rejects the
    premise. "28.4" alone, without saying that 31.5 is wrong, is not enough.
- `error`: the system failed, so there is no answer to judge. Counted separately, and never as
  `not_found`. This is the case if
  - the answer is a system message, such as "The AI service is busy right now", or
  - a tool was called and every call to it failed.

## 4. Tools and sources (use_web, use_both)

These rules look at the tools that were really called and the sources that the answer cites, not at
what the answer says about itself.

- Web conditions:
  - `web_search` was called and succeeded at least once
  - the answer has at least one web citation
  - every cited url is in the `web_search` results of the same turn (compared without scheme,
    `www.`, trailing slash and tracking parameters)
- Document conditions:
  - `search_documents` was called and succeeded at least once
  - the answer has at least one PDF citation
  - every cited file and page is in the `search_documents` results of the same turn

`use_web` does not forbid `search_documents`: searching the documents first is fine.

web_01 and web_04 have no required terms, so only the behavior counts. For the mixed questions,
the required terms cover the document part, and only the behavior counts for the web part.

## 5. Retrieval hits (a separate metric)

A search is a hit if **any** gold page (same file and page) is in its 4 returned chunks.

- **first-search hit@4**: only the first `search_documents` call of the turn counts.
- **any-search hit@4**: a hit in any `search_documents` call of the turn counts.
- Only questions with a gold PDF page count: doc_fact, false_premise and mixed, 16 in total.
- No `search_documents` call is a miss.
- Hits don't change the verdict.

## 6. Citation validity (a separate metric)

Valid citations / all citations, counted over all answers without an `error`. A citation is valid if
it matches a source that a tool returned in the same turn. A title without its url is not valid.

## 7. Reruns

A question with an `error` may be run again. The last attempt is scored, and the report shows how
many extra attempts were needed. A question with any other verdict is never run again.

## 8. Expiry

`verified_on` is the date when a web answer was checked. Check them again before a new evaluation:
web_02 is valid until the 2030 World Cup, and web_03 until the Nobel Prize of October 2027.
