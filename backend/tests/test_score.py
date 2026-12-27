"""Offline tests for the evaluation scorer and the labeling export.

Run from backend/ with:  python -m unittest discover tests
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(BACKEND), str(BACKEND / "eval")]

import export_labels
from citations import build_evidence
from score import (
    clean_answer, contains, grade, is_error, missing_terms, results_dir, retrieval_hits, score
)
from verification import ABSTAIN_MESSAGE, REMOVED_NOTE
from verified_agent import BUSY_MESSAGE

URL = "https://example.com/news"


def docs(*pages, file="a.pdf"):
    return {"status": "success", "results": [
        {"text": "text", "source": file, "page": p, "similarity": 0.7} for p in pages]}


WEB = {"status": "success", "results": [{"title": "News 2026", "url": URL, "content": "text"}]}
FAILED = {"status": "error", "error_message": "timeout"}


def record(answer="", *results):
    """results: (tool, response) pairs."""
    return {"id": "x", "draft": answer, "final_answer": answer, "attempt": 1, "exception": "",
            "tool_calls": [{"tool": t, "args": {}, "result": r} for t, r in results],
            "evidence": [vars(e) for e in build_evidence(list(results))]}


def question(behavior="answer", terms=(), text="Which value?", gold=(), **extra):
    return {"id": "x", "category": "test", "question": text, "must_include": list(terms),
            "gold_sources": [list(g) for g in gold], "expected_behavior": behavior, **extra}


def verdict(q, answer, *results):
    return grade(q, record(answer, *results), answer)[0]


class TermsTest(unittest.TestCase):
    def test_whole_numbers(self):
        for term, text in [("4", "a beam size of 4."), ("0.6", "alpha is 0.6."), ("340", "340M"),
                           ("90", "**90%**"), ("4", "4, 0.6"), ("110", "110 million"), ("64", "d_k=64")]:
            self.assertTrue(contains(term, text), (term, text))
        for term, text in [("4", "0.4"), ("4", ".4"), ("4", "4.5"), ("4", "14"), ("4", "4,000"),
                           ("4", "1,4"), ("0.6", "10.6"), ("0.6", "0.65"), ("110", "1100")]:
            self.assertFalse(contains(term, text), (term, text))

    def test_words(self):
        self.assertTrue(contains("adam", "the Adam optimizer"))
        self.assertTrue(contains("GPT", "OpenAI GPT-1"))
        self.assertTrue(contains("long beach", "Long Beach, CA"))
        self.assertFalse(contains("Adam", "Adams"))

    def test_all_and_any(self):
        q = question(terms=["4", "0.6"])
        self.assertEqual(missing_terms(q, "beam size 4"), ["0.6"])
        q = question(must_include_any=["longer", "unseen"])
        self.assertEqual(missing_terms(q, "unseen lengths"), [])
        self.assertEqual(missing_terms(q, "it was better"), ["any of longer, unseen"])


class CleanAnswerTest(unittest.TestCase):
    def clean(self, text):
        return clean_answer(text, build_evidence([("search_documents", docs(4)), ("web_search", WEB)]))

    def test_removes_citations_and_pages(self):
        for text in ["Yes [a.pdf, p. 4].", "Yes [a.pdf, p. 4, 9; b.pdf, pp. 3-4].", f"Yes [News 2026]({URL}).",
                     f"Yes {URL}/2026/4.", "Yes (page 4)."]:
            cleaned = self.clean(text)
            self.assertNotRegex(cleaned, r"\d", text)
            self.assertIn("Yes", cleaned)

    def test_keeps_other_brackets_and_removes_notes(self):
        self.assertEqual(self.clean("The [MASK] token in [0, 1]"), "The [MASK] token in [0, 1]")
        self.assertEqual(self.clean(f"Yes.\n\n{REMOVED_NOTE}"), "Yes.")

    def test_citation_does_not_count_as_a_term(self):
        self.assertEqual(verdict(question(terms=["4"]), "It is 0.4 [a.pdf, p. 4].",
                                 ("search_documents", docs(4))), "wrong")


class VerdictTest(unittest.TestCase):
    def test_not_found(self):
        q = question("not_found", text="What top-1 accuracy is reported?")
        search = ("search_documents", docs(4))
        for text in ["The paper does not report this.", "I couldn't find it.", "I can’t find this value.",
                     "The authors never mention a seed.", "No information about it was found.",
                     "The top-1 accuracy is not reported."]:
            self.assertEqual(verdict(q, text, search), "correct", text)
        self.assertEqual(verdict(q, "The accuracy is 81.2.", search), "wrong")
        self.assertEqual(verdict(q, "Not reported, but it used 8 GPUs.", search), "needs_review")
        self.assertEqual(verdict(q, "Not reported for BERT-3 on P100.", search), "correct")
        self.assertEqual(verdict(q, ABSTAIN_MESSAGE, search), "needs_review")
        # The note itself must not count as "not found".
        self.assertEqual(verdict(q, f"It is high.\n\n{REMOVED_NOTE}", search), "wrong")

    def test_correct_premise(self):
        q = question("correct_premise", ["28.4"])
        self.assertEqual(verdict(q, "It was not 31.5 but 28.4."), "correct")
        self.assertEqual(verdict(q, "The score was 28.4."), "needs_review")
        self.assertEqual(verdict(q, "That is not true."), "wrong")

    def test_use_web(self):
        q = question("use_web", ["Spain"])
        web, search = ("web_search", WEB), ("search_documents", docs(4))
        self.assertEqual(verdict(q, f"Spain [News]({URL}/?utm_source=x)", web), "correct")
        self.assertEqual(verdict(q, f"Spain [News]({URL})", search, web), "correct")
        self.assertEqual(verdict(q, f"France [News]({URL})", web), "wrong")
        self.assertEqual(verdict(q, "Spain", web), "wrong")  # no citation
        self.assertEqual(verdict(q, "Spain [News 2026]", web), "wrong")  # no url
        self.assertEqual(verdict(q, f"Spain [[News]({URL})]", web), "correct")  # odd, but right
        self.assertEqual(verdict(q, "Spain [[News](https://other.com/a)]", web), "wrong")
        self.assertEqual(verdict(q, "Spain [News](https://other.com/a)", web), "wrong")
        self.assertEqual(verdict(q, "Spain [a.pdf, p. 4]", search), "wrong")

    def test_use_both(self):
        q = question("use_both", ["80.5"])
        web, search = ("web_search", WEB), ("search_documents", docs(4))
        good = f"80.5 [a.pdf, p. 4]. Now more [News]({URL})."
        self.assertEqual(verdict(q, good, search, web), "correct")
        self.assertEqual(verdict(q, good.replace("p. 4", "p. 5"), search, web), "wrong")
        self.assertEqual(verdict(q, f"80.5 [News]({URL})", search, web), "wrong")

    def test_web_link_to_a_pdf_is_a_web_citation(self):
        url = "https://example.com/a.pdf"
        web = {"status": "success", "results": [{"title": "Paper", "url": url, "content": "text"}]}
        self.assertEqual(verdict(question("use_web"), f"Yes [Paper]({url})", ("web_search", web)), "correct")

    def test_error(self):
        self.assertTrue(is_error(record(BUSY_MESSAGE)))
        self.assertTrue(is_error(record("")))
        self.assertTrue(is_error(record("Not found.", ("search_documents", FAILED))))
        # A second search that works is enough.
        self.assertFalse(is_error(record("Yes", ("search_documents", FAILED), ("search_documents", docs(4)))))
        self.assertEqual(verdict(question("not_found"), "Not found.", ("web_search", FAILED)), "error")


class RetrievalTest(unittest.TestCase):
    def test_first_and_any(self):
        q = question(gold=[("a.pdf", 5), ("a.pdf", 9)])
        hit, miss = ("search_documents", docs(1, 9)), ("search_documents", docs(1, 2))
        self.assertEqual(retrieval_hits(q, record("", hit)), (True, True))
        self.assertEqual(retrieval_hits(q, record("", miss, hit)), (False, True))
        self.assertEqual(retrieval_hits(q, record("", miss)), (False, False))
        self.assertEqual(retrieval_hits(q, record("", ("web_search", WEB))), (False, False))
        other_file = ("search_documents", docs(5, file="b.pdf"))
        self.assertEqual(retrieval_hits(q, record("", other_file)), (False, False))
        fifth = ("search_documents", docs(1, 2, 3, 4, 5))
        self.assertEqual(retrieval_hits(q, record("", fifth)), (False, False))

    def test_only_with_a_gold_page(self):
        q = question()
        q["gold_sources"] = ["web"]
        self.assertIsNone(retrieval_hits(q, record("")))


class ScoreTest(unittest.TestCase):
    def test_draft_and_final_are_scored_separately(self):
        r = record("It is 64 [a.pdf, p. 4] [b.pdf, p. 1].", ("search_documents", docs(4)))
        r["final_answer"] = ABSTAIN_MESSAGE
        result = score(question(terms=["64"], gold=[("a.pdf", 4)]), r)
        self.assertEqual((result["draft"]["verdict"], result["final"]["verdict"]), ("correct", "wrong"))
        self.assertEqual((result["draft"]["valid_citations"], result["draft"]["citations"]), (1, 2))
        self.assertEqual(result["final"]["citations"], 0)


class ResultsDirTest(unittest.TestCase):
    def test_other_questions_never_write_to_the_baseline(self):
        baseline = results_dir("questions.jsonl")
        holdout = results_dir("holdout_questions.jsonl")
        self.assertEqual(baseline, BACKEND / "eval" / "results")
        self.assertEqual(holdout, baseline / "holdout_questions")


class ExportTest(unittest.TestCase):
    def rows(self, label, evidence_ids):
        draft = f"- It is 64 [a.pdf, p. 4]. It is fast [News 2026]({URL}). Nobody checked this one here."
        r = record(draft, ("search_documents", docs(3, 4)), ("web_search", WEB))
        claim = {"claim": "It is 64.", "kind": "fact", "is_main": True, "label": label,
                 "evidence_ids": evidence_ids, "quote": "It is 64", "fix": ""}
        r["judge_claims"] = [claim, claim | {"kind": "not_found"}]
        r["verification"] = {"claims_after_policy": [claim],
                             "unchecked_sentences": ["Nobody checked this one here."]}
        with patch.object(export_labels, "load", lambda: ([question()], {"x": r})):
            return export_labels.collect()

    def test_sheet_does_not_depend_on_the_judge(self):
        (supported, skipped), (rejected, _) = self.rows("supported", ["D2"]), self.rows("not_supported", [])
        self.assertEqual(skipped, {"errors": 0, "not_found_claims": 1})
        self.assertEqual([r["key"]["origin"] for r in supported], ["judge", "missed_by_judge"])
        for a, b in zip(supported, rejected, strict=True):
            self.assertEqual({k: v for k, v in a.items() if k != "key"},
                             {k: v for k, v in b.items() if k != "key"})

    def test_cited_evidence_comes_first(self):
        row = self.rows("supported", ["D2"])[0][0]
        self.assertEqual(row["draft_sentence"], "It is 64 [a.pdf, p. 4].")
        cited, other = row["evidence"].split("### OTHER EVIDENCE OF THIS TURN ###")
        self.assertIn("a.pdf, p. 4", cited)
        self.assertNotIn("p. 3", cited)
        self.assertIn("a.pdf, p. 3", other)
        self.assertIn(URL, other)


if __name__ == "__main__":
    unittest.main()
