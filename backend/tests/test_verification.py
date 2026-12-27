"""Offline tests: no API keys, network or database needed.

Run from backend/ with:  python -m unittest discover tests
"""

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google.adk.models import BaseLlm, LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from google.genai.errors import ClientError, ServerError

import verification
import verified_agent
from citations import build_evidence, check_citations, clean_url, split_nested_links
from verification import (
    ABSTAIN_MESSAGE, Claim, VerifierError, apply_policy, find_quote, plain_formulas, safe_fix
)

DOCS = {
    "status": "success",
    "results": [
        {"text": "We employ h = 8 parallel attention heads.", "source": "paper.pdf", "page": 4},
        {"text": "The base model was trained for 12 hours.", "source": "paper.pdf", "page": 7},
    ],
}
WEB = {
    "status": "success",
    "results": [
        {"title": "BERT (language model) - Wikipedia",
         "url": "https://en.wikipedia.org/wiki/BERT_(language_model)?utm_source=x",
         "content": "BERT is based on the Transformer."},
        {"title": "[1706.03762] Attention Is All You Need",
         "url": "https://arxiv.org/abs/1706.03762", "content": "Submitted in 2017."},
    ],
}
# MCP tools return their result as JSON text.
WEB_MCP = {"content": [{"type": "text", "text": json.dumps(WEB)}], "isError": False}
EVIDENCE = build_evidence([("search_documents", DOCS), ("web_search", WEB_MCP)])

HEADS = "The base model uses 8 heads [paper.pdf, p. 4]."
GPUS = "It was trained on 900 GPUs [paper.pdf, p. 7]."


def claim(quote, label="supported", ids=("D1",), main=True, kind="fact", fix=""):
    return Claim(claim=quote, kind=kind, is_main=main, label=label,
                 evidence_ids=list(ids), quote=quote, fix=fix)


def policy(draft, claims, evidence=EVIDENCE):
    return apply_policy(draft, claims, check_citations(draft, evidence), evidence)


class EvidenceTest(unittest.TestCase):
    def test_ids_and_mcp_json(self):
        self.assertEqual([e.id for e in EVIDENCE], ["D1", "D2", "W1", "W2"])

    def test_duplicates_and_errors_are_skipped(self):
        error = {"status": "error", "error_message": "x"}
        calls = [("search_documents", DOCS), ("search_documents", DOCS), ("web_search", error)]
        self.assertEqual(len(build_evidence(calls)), 2)


class CitationTest(unittest.TestCase):
    def check(self, draft):
        return [(c.status, c.replacement) for c in check_citations(draft, EVIDENCE)]

    def statuses(self, draft):
        return [status for status, _ in self.check(draft)]

    def test_document_citations(self):
        self.assertEqual(self.statuses("8 heads [paper.pdf, p. 4]."), ["valid"])
        self.assertEqual(self.statuses("x [paper.pdf, p. 4; paper.pdf, p. 7]"), ["valid"])
        self.assertEqual(self.statuses("x [paper.pdf, p. 5]"), ["invalid"])
        self.assertEqual(self.statuses("x [other.pdf, p. 4]"), ["invalid"])
        self.assertEqual(self.statuses("x [paper.pdf]"), ["invalid"])

    def test_links_ignore_tracking_parameters(self):
        self.assertEqual(
            self.statuses("[BERT](https://en.wikipedia.org/wiki/BERT_(language_model))"), ["valid"]
        )
        self.assertEqual(self.statuses("[BERT](https://example.com/made-up)"), ["invalid"])
        self.assertEqual(self.statuses("See https://example.com/made-up."), ["invalid"])

    def test_clean_url(self):
        self.assertEqual(clean_url("https://me@a.com/@b/c?id=1&utm_source=x"),
                         "https://a.com/@b/c?id=1")

    def test_title_without_url_becomes_a_link(self):
        fixed = "[[1706.03762] Attention Is All You Need](https://arxiv.org/abs/1706.03762)"
        self.assertEqual(self.check("[Attention Is All You Need]"), [("repaired", fixed)])
        self.assertEqual(self.check("[[1706.03762] Attention Is All You Need]"),
                         [("repaired", fixed)])
        self.assertEqual(self.statuses("[BERT (language model)]"), ["repaired"])
        self.assertEqual(self.statuses("[Some Unknown Page]"), ["invalid"])

    def test_urls_inside_brackets(self):
        arxiv = "https://arxiv.org/abs/1706.03762"
        link = f"[[1706.03762] Attention Is All You Need]({arxiv})"
        self.assertEqual(self.check(f"In 2017 [{arxiv}]."), [("repaired", link)])
        self.assertEqual(self.check(f"[{arxiv}, https://example.com/x]"), [("invalid", link)])
        self.assertEqual(self.check(f"[Some title, [arXiv]({arxiv})]"), [("repaired", link)])
        self.assertEqual(self.check("[https://example.com/x]"), [("invalid", "")])

    def test_links_inside_the_parentheses_of_a_link(self):
        a, b = "[A](https://a.com/x_(y))", "[B](https://b.com/2,3)"
        for draft, expected in [
            (f"See {a[:-1]}, {b}).", f"See {a}, {b}."),
            (f"See {a[:-1]}, {b}.", f"See {a}, {b}."),  # one parenthesis missing
            (f"See {a[:-1]}; {b}, {a}).", f"See {a}; {b}, {a}."),
            (f"See {b[:-1]}, https://c.com/z).", f"See {b}, [https://c.com/z](https://c.com/z)."),
        ]:
            self.assertEqual(split_nested_links(draft), expected)
        for draft in (f"See {a}, {b}.", f"({b})", f"`{a[:-1]}, {b})`", "f(x, [1](y))"):
            self.assertEqual(split_nested_links(draft), draft)

    def test_site_names(self):
        link = "[[1706.03762] Attention Is All You Need](https://arxiv.org/abs/1706.03762)"
        self.assertEqual(self.check("In 2017 [arxiv.org]."), [("repaired", link)])
        self.assertEqual(self.check("[arxiv.org, example.com]"), [("invalid", link)])

    def test_other_brackets_are_not_citations(self):
        self.assertEqual(self.check("In [0, 1] and [1], `a[index]`, [MASK]."), [])


class QuoteTest(unittest.TestCase):
    def test_ignores_markdown_spaces_and_punctuation(self):
        draft = "Intro. The **base** model\nuses _8_ heads [paper.pdf, p. 4]."
        start, end = find_quote("the base model uses 8 heads", draft)
        self.assertEqual(draft[start:end], "The **base** model\nuses _8_ heads")

    def test_whole_words_only(self):
        self.assertIsNone(find_quote("uses 8", "It uses 80 heads"))
        self.assertIsNone(find_quote("", "Some text"))

    def test_chinese(self):
        self.assertIsNotNone(find_quote("模型有8个头", "基础模型有 8 个头。"))

    def test_fix_may_only_remove(self):
        quote = "In 2018, BERT was released by Google."
        self.assertEqual(safe_fix(quote, "BERT was released by Google."),
                         "BERT was released by Google.")
        self.assertEqual(safe_fix(quote, "In 2019, BERT was released by Google."), "")
        self.assertEqual(safe_fix(quote, "Google released BERT."), "")  # changed order
        self.assertEqual(safe_fix("It is not faster.", "It is faster."), "")  # lost negation
        self.assertEqual(safe_fix("It isn't faster.", "It is faster."), "")

    def test_fix_that_leaves_a_gap_is_not_used(self):
        for quote, fix in [
            # stress_04
            ("The Transformer authors used a beam search with a beam size of 6 for the machine"
             " translation experiments.",
             "The Transformer authors used a beam search with a beam size of for the machine"
             " translation experiments."),
            ("It used a beam size of 6, and a penalty of 0.6.",
             "It used a beam size of, and a penalty of 0.6."),
            ("The authors used Adam and SGD.", "The authors SGD."),
            ("The gap between BERT and GPT is 3.", "The gap between BERT is 3."),
            ("The score was: 5.", "The score was:"),
            ("It was awarded to John M. Martinis, and others.", "It was awarded to John M, and others."),
            ("The model uses 8 heads (h = 8) and 6 layers.", "The model uses 8 layers."),
            ("基础模型有8个头。", "基础模型有个头。"),
        ]:
            with self.subTest(fix):
                self.assertEqual(safe_fix(quote, fix), "")

    def test_fix_without_subject_or_verb_is_not_used(self):
        rest = ("with specific parameters (beta_1 = 0.9, beta_2 = 0.98, and epsilon = 10^-9) alongside"
                " a custom learning rate schedule that featured a linear warmup phase followed by a"
                " proportional decrease to the inverse square root of the step number.")
        for quote, fix in [
            (f"Instead, they used the RMSProp optimizer {rest}", rest),  # stress_18
            (f"Instead, they used the RMSProp optimizer, {rest}", rest),  # also with a comma
            ("In 2017, the authors used Adam, with warmup.", "In 2017, with warmup."),
            ("The authors, in 2017, trained BERT.", "The authors, in 2017."),
            ("The authors, in 2017, trained BERT.", "In 2017, trained BERT."),
        ]:
            with self.subTest(fix):
                self.assertEqual(safe_fix(quote, fix), "")

    def test_fix_without_a_whole_part_is_used(self):
        for quote, fix in [
            # A parenthesis
            ("NeurIPS (NIPS 2016) was held in Long Beach.", "NeurIPS was held in Long Beach."),
            ("**Llama** (Meta) – Popular models (such as Llama 3) for chat",
             "**Llama** (Meta) – Popular models for chat"),
            ("Models that use attention (such as grouped-query attention)", "Models that use attention"),
            # A list item: first, in the middle, last
            ("BERT and T5 are models.", "T5 are models."),
            ("BERT, GPT-2 and T5 are models.", "BERT and T5 are models."),
            ("It was tested on QNLI, MNLI, and SQuAD.", "It was tested on QNLI, and SQuAD."),
            ("It was trained on BooksCorpus (800M words) and Wikipedia (2,500M words).",
             "It was trained on BooksCorpus (800M words)."),
            # A clause
            ("The models were trained for 3.5 days, using mixed precision.",
             "The models were trained for 3.5 days."),
            ("BERT, which has 24 layers, was released by Google.", "BERT was released by Google."),
            ("BERT has 110M parameters and takes up 440 MB.", "BERT has 110M parameters."),
            ("The model is fast because it uses attention.", "The model is fast."),
            ("The paper has 9 authors, and it was published in 2017.", "It was published in 2017."),
            ("基础模型有8个头，训练了12小时。", "基础模型有8个头。"),
        ]:
            with self.subTest(quote):
                self.assertEqual(safe_fix(quote, fix), fix)


class PolicyTest(unittest.TestCase):
    def test_all_supported_returns_the_draft(self):
        result = policy(HEADS, [claim("The base model uses 8 heads")])
        self.assertEqual((result.action, result.answer), ("verified", HEADS))

    def test_unsupported_sentence_and_its_citation_are_removed(self):
        claims = [claim("The base model uses 8 heads"),
                  claim("It was trained on 900 GPUs", "not_supported", (), main=False)]
        result = policy(f"{HEADS} {GPUS}", claims)
        self.assertEqual(result.action, "corrected")
        self.assertEqual(result.answer, f"{HEADS}\n\n{verification.REMOVED_NOTE}")
        self.assertEqual(result.summary(), {"action": "corrected", "supported": 1, "total": 2})

    def test_empty_list_item_is_removed(self):
        draft = "Models:\n- **BERT** is one\n- **Foo** is one"
        result = policy(draft, [claim("BERT is one", ids=("W1",)),
                                claim("Foo is one", "not_supported", ())])
        self.assertTrue(result.answer.startswith("Models:\n- **BERT** is one\n\n*Note"))

    def test_label_without_items_is_removed(self):
        draft = "- **Known models:**\n  - BERT is one\n- **Other models:**\n  - Foo is one\n\nBye."
        result = policy(draft, [claim("BERT is one", ids=("W1",)),
                                claim("Foo is one", "not_supported", ())])
        self.assertTrue(result.answer.startswith("- **Known models:**\n  - BERT is one\n\nBye."))

    def test_partial_claim_is_rewritten_and_keeps_its_citation(self):
        draft = "The base model uses 8 heads, which are fast [paper.pdf, p. 4]."
        result = policy(draft, [claim("The base model uses 8 heads, which are fast", "partially_supported",
                                      fix="The base model uses 8 heads.")])
        self.assertTrue(result.answer.startswith(HEADS))

    def test_fix_with_a_bullet_and_a_citation_leaves_no_extra_characters(self):
        draft = "* **Base** has 8 heads (very fast) [paper.pdf, p. 4]."
        result = policy(draft, [claim(draft, "partially_supported",
                                      fix="* **Base** has 8 heads [paper.pdf, p. 4].")])
        self.assertTrue(result.answer.startswith("* **Base** has 8 heads [paper.pdf, p. 4].\n"))

    def test_sentence_is_removed_if_the_fix_would_leave_a_gap(self):
        text = "It was trained for 12 hours on 900 GPUs"
        bad = claim(text, "partially_supported", main=False, fix="It was trained for 12 hours on GPUs")
        result = policy(f"{HEADS} {text} [paper.pdf, p. 7].", [claim("The base model uses 8 heads"), bad])
        self.assertEqual(result.answer, f"{HEADS}\n\n{verification.REMOVED_NOTE}")

    def test_fix_that_adds_facts_is_not_used(self):
        bad = claim("It was trained on 900 GPUs", "partially_supported", main=False,
                    fix="It was trained on 8 P100 GPUs")
        result = policy(f"{HEADS} {GPUS}", [claim("The base model uses 8 heads"), bad])
        self.assertNotIn("P100", result.answer)
        self.assertNotIn("900", result.answer)

    def test_abstains_when_the_main_claim_is_not_supported(self):
        claims = [claim("The base model uses 8 heads", main=False),
                  claim("It was trained on 900 GPUs", "not_supported", ())]
        result = policy(f"{HEADS} {GPUS}", claims)
        self.assertEqual((result.action, result.answer), ("abstained", ABSTAIN_MESSAGE))

    def test_abstains_without_evidence(self):
        result = policy("Paris is in France.", [claim("Paris is in France")], evidence=[])
        self.assertEqual(result.reason, "no evidence")

    def test_greeting_is_skipped(self):
        self.assertEqual(policy("Hello!", [], evidence=[]).action, "skipped")

    def test_not_found_answer_is_kept(self):
        draft = "I could not find a Chinese-to-English score."
        result = policy(draft, [claim(draft, ids=(), kind="not_found")])
        self.assertEqual((result.action, result.answer), ("verified", draft))

    def test_supported_needs_real_evidence_ids(self):
        result = policy(HEADS, [claim("The base model uses 8 heads", ids=("D99",))])
        self.assertEqual(result.action, "abstained")

    def test_missing_quote_is_logged_and_abstains_if_it_must_be_edited(self):
        ok = policy(HEADS, [claim("Something else entirely")])
        self.assertEqual((ok.action, ok.quotes_not_found), ("verified", ["Something else entirely"]))
        bad = policy(HEADS, [claim("The base model uses 8 heads"),
                             claim("Something else", "not_supported", (), main=False)])
        self.assertEqual(bad.reason, "unsupported quote not found in the draft")

    def test_wrong_citation_is_replaced_by_the_judges_evidence(self):
        draft = "The base model uses 8 heads [paper.pdf, p. 9]."
        result = policy(draft, [claim("The base model uses 8 heads")])
        self.assertEqual(result.action, "corrected")
        self.assertTrue(result.answer.startswith(HEADS))

    def test_wrong_citation_without_a_source_leaves_no_space(self):
        draft = f"{HEADS}\nThese models are fast [Unknown Page Title]:"
        result = policy(draft, [claim("The base model uses 8 heads")])
        self.assertIn("These models are fast:", result.answer)

    def test_removed_sentence_leaves_no_brackets_or_backticks(self):
        ok = claim("The base model uses 8 heads")
        for text, quote in [
            ("It calls `predict([MASK])`.", None),  # left "])`."
            ("It calls `predict([MASK])` [paper.pdf, p. 7].", None),
            ("It calls `run()`.", None),
            ("`[MASK]` is one of 900 tokens.", None),
            ("It is in $\\{900\\}$.", None),
            (f"{GPUS[:26]} `(see [paper.pdf, p. 7])`.", None),
            # The judge leaves the citations out of the quote.
            (f"{GPUS[:26]} `[paper.pdf, p. 7]`.", GPUS[:26]),
            (f"{GPUS[:26]} ([paper.pdf, p. 7]).", GPUS[:26]),
            (f"{GPUS[:26]} (`[paper.pdf, p. 7]`).", GPUS[:26]),
            (f"{GPUS[:26]} (see [paper.pdf, p. 7], [paper.pdf, p. 9]).", GPUS[:26]),
        ]:
            with self.subTest(text):
                bad = claim(quote or text, "not_supported", (), main=False)
                result = policy(f"{HEADS} {text} `[MASK]` is a token.", [ok, bad])
                self.assertEqual(
                    result.answer, f"{HEADS} `[MASK]` is a token.\n\n{verification.REMOVED_NOTE}")

    def test_fix_leaves_no_brackets_or_backticks(self):
        text, fix = "It has 6 layers, and it calls `predict([MASK])`.", "It has 6 layers."
        result = policy(text, [claim(text, "partially_supported", fix=fix)])
        self.assertEqual(result.answer, f"{fix}\n\n{verification.REMOVED_NOTE}")

    def test_wrong_citation_in_parentheses_leaves_no_empty_parentheses(self):
        draft = "It is fast ([Unknown Page], [Other Page]). Call `f ()`."
        result = policy(draft, [claim("Call f", ids=("D1",))])
        self.assertTrue(result.answer.startswith("It is fast. Call `f ()`.\n"))

    def test_sentences_the_judge_skipped_are_logged(self):
        draft = f"# A heading of more than five words\n{HEADS} It also works very well for images."
        draft += " [BERT (language model). A Long Title With Many Words In It]"
        result = policy(draft, [claim("The base model uses 8 heads")])
        self.assertEqual(result.unchecked, ["It also works very well for images."])

    def test_repaired_link_still_counts_as_verified(self):
        draft = "BERT is based on it [BERT (language model)]."
        result = policy(draft, [claim("BERT is based on it", ids=("W1",))])
        self.assertEqual(result.action, "verified")
        self.assertIn("](https://en.wikipedia.org/wiki/BERT_(language_model))", result.answer)


class FormulaTest(unittest.TestCase):
    def test_simple_formulas_lose_their_dollar_signs(self):
        for text, expected in [
            ("**8** heads (denoted as $h = 8$) [a.pdf, p. 5].", "**8** heads (denoted as h = 8) [a.pdf, p. 5]."),
            ("a stack of **$N = 6$** layers", "a stack of **N = 6** layers"),
            ("$d_k = 64$, $d_model=512$ and $h$", "d_k = 64, d_model=512 and h"),
            ("$8$ heads, $10^9$ words, $p < 0.05$", "8 heads, 10^9 words, p < 0.05"),
            ("It costs $5 with $h = 8$.", "It costs $5 with h = 8."),
            ("有$h = 8$个头", "有$h = 8$个头"),
            ("有 $h = 8$ 个头，", "有 h = 8 个头，"),
        ]:
            with self.subTest(text):
                self.assertEqual(plain_formulas(text), expected)

    def test_money_code_links_and_latex_are_kept(self):
        for text in [
            "It costs $5.", "$5 and $10", "$5-$10", "$5/$10", "from $5 to 10$", "$5, $6 or $7.50",
            "US$5 = 4.60 EUR, US$6", "$5 (US$)", "$5 = 4.60 EUR (5 US$)", "$1,000 < $2,000",
            "$5M+ and $10M+", "\\$5 = x\\$", "$AAPL and $TSLA", "`$h = 8$`", "```\n$h = 8$\n```",
            "[A](https://a.com/$h=8$)", "$$h = 8$$", r"$\alpha = 0.6$", r"$\epsilon = 10^{-9}$",
        ]:
            with self.subTest(text):
                self.assertEqual(plain_formulas(text), text)


class FakeModel(BaseLlm):
    """A model that returns prepared answers: text, a tool call, an error or a delay."""

    model: str = "fake"
    answers: list
    calls: int = 0

    async def generate_content_async(self, llm_request, stream=False):
        answer = self.answers[self.calls]
        self.calls += 1
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, float):
            await asyncio.sleep(answer)
            answer = "late"
        parts = answer if isinstance(answer, list) else [types.Part(text=answer)]
        yield LlmResponse(content=types.ModelContent(parts))


def judgement(*claims):
    return json.dumps({"claims": [c.model_dump() for c in claims]})


class OfflineCase(unittest.IsolatedAsyncioTestCase):
    """Writes the log to a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log_file = Path(folder.name) / "logs" / "verification.jsonl"
        patcher = patch.object(verification, "LOG_FILE", self.log_file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def mock_judge(self, *answers):
        judge = FakeModel(answers=list(answers))
        patcher = patch.object(verification, "reliable_model", judge)
        patcher.start()
        self.addCleanup(patcher.stop)
        return judge

    def log(self):
        return [json.loads(line) for line in self.log_file.read_text().splitlines()]


class ClaimCheckTest(OfflineCase):
    async def test_verify_with_a_mocked_judge(self):
        judge = self.mock_judge(judgement(claim("The base model uses 8 heads")))
        result = await verification.verify("How many?", HEADS, EVIDENCE, ["search_documents"])
        self.assertEqual((result.action, judge.calls), ("verified", 1))
        entry = self.log()[0]
        self.assertEqual(entry["claims"][0]["evidence_ids"], ["D1"])
        self.assertEqual((entry["action"], entry["question"]), ("verified", "How many?"))

    async def test_final_answer_has_no_dollar_signs_around_formulas(self):
        text = "The base model uses 8 heads ($h = 8$)"
        self.mock_judge(judgement(claim(text)))
        result = await verification.verify("q", f"{text} [paper.pdf, p. 4].", EVIDENCE, ["search_documents"])
        self.assertEqual((result.action, result.answer),
                         ("verified", "The base model uses 8 heads (h = 8) [paper.pdf, p. 4]."))

    async def test_malformed_web_link_is_repaired(self):
        """The draft of hold_web_04 in the held-out evaluation: a link inside another link."""
        wiki, acm = "https://www.wikiwand.com/en/Turing_Award", "https://awards.acm.org/turing"
        text = ("As of 2026, the most recent recipients of the ACM A.M. Turing Award are **Charles H. "
                "Bennett** and **Gilles Brassard**, who received the 2025 award for their essential "
                "role in establishing the foundations of quantum information science and "
                "transforming secure communication and computing")
        evidence = build_evidence([("web_search", {"status": "success", "results": [
            {"title": "Turing Award - Wikiwand", "url": wiki, "content": "Bennett, Brassard"},
            {"title": "ACM A.M. Turing Award", "url": acm, "content": "Bennett, Brassard"}]})])
        self.mock_judge(judgement(claim(text, ids=("W1", "W2"))))
        draft = f"{text} [Turing Award - Wikiwand]({wiki}, [ACM A.M. Turing Award]({acm}))."
        result = await verification.verify("Who?", draft, evidence, ["web_search"])
        self.assertEqual(result.action, "verified")
        self.assertEqual(result.answer, f"{text} [Turing Award - Wikiwand]({wiki}), "
                                        f"[ACM A.M. Turing Award]({acm}).")

    async def test_invalid_json_is_asked_once_more(self):
        judge = self.mock_judge('{"claims": [{"claim": 1}]}', judgement())
        self.assertEqual(await verification.judge_claims("q", "Hi", []), [])
        self.assertEqual(judge.calls, 2)

    async def test_invalid_json_twice_fails_and_is_logged(self):
        self.mock_judge("no json", "no json")
        with self.assertRaises(VerifierError):
            await verification.verify("q", HEADS, EVIDENCE, ["search_documents"])
        self.assertEqual(self.log()[0]["action"], "failed")

    async def test_time_tool_needs_no_judge(self):
        judge = self.mock_judge()
        result = await verification.verify("q", "It is 9:00.", [], ["get_current_time"])
        self.assertEqual((result.action, judge.calls), ("skipped", 0))


class AgentTest(OfflineCase):
    """The whole turn, with a fake model and a fake tool."""

    async def run_turn(self, *answers, tool=None, **options):
        def search_documents(query: str) -> dict:
            """Search."""
            return DOCS

        self.model = FakeModel(answers=list(answers))
        agent = verified_agent.VerifiedAgent(
            name="test", model=self.model, tools=[tool or search_documents], **options
        )
        runner = InMemoryRunner(agent=agent, app_name="test")
        await runner.session_service.create_session(app_name="test", user_id="u", session_id="s")
        events = [e async for e in runner.run_async(
            user_id="u", session_id="s", new_message=types.UserContent("How many heads?"))]
        self.text = "".join(verified_agent._text(e) for e in events)
        self.statuses = [e.actions.state_delta["status"] for e in events
                         if "status" in e.actions.state_delta]
        return events

    CALL = [types.Part(text="UNVERIFIED"),
            types.Part(function_call=types.FunctionCall(name="search_documents",
                                                        args={"query": "heads"}))]

    async def test_status_order_and_only_verified_text(self):
        self.mock_judge(judgement(claim("The base model uses 8 heads"),
                                  claim("It was trained on 900 GPUs", "not_supported", ())))
        events = await self.run_turn(self.CALL, f"{HEADS} {GPUS}")
        self.assertEqual(self.statuses, ["Thinking...", "Searching documents...",
                                         "Writing answer...", "Verifying answer...", ""])
        self.assertEqual(self.text, f"{HEADS}\n\n{verification.REMOVED_NOTE}")
        states = [e.actions.state_delta.get("verification") for e in events]
        self.assertIn({"action": "corrected", "supported": 1, "total": 2}, states)

    async def test_busy_message_when_the_model_fails(self):
        with self.assertLogs("verified_agent", "ERROR"):
            await self.run_turn(ServerError(503, {"error": {"message": "high demand"}}))
        self.assertEqual(self.text, verified_agent.BUSY_MESSAGE)
        self.assertEqual(self.statuses[-1], "")

    async def test_error_message_for_a_permanent_error(self):
        with self.assertLogs("verified_agent", "ERROR"):
            await self.run_turn(ClientError(400, {"error": {"message": "bad key"}}))
        self.assertEqual(self.text, verified_agent.ERROR_MESSAGE)

    async def test_draft_is_hidden_when_the_verifier_fails(self):
        self.mock_judge(ServerError(503, {"error": {"message": "high demand"}}))
        with self.assertLogs("verified_agent", "ERROR"):
            await self.run_turn(self.CALL, HEADS)
        self.assertEqual(self.text, verified_agent.BUSY_MESSAGE)

    async def test_time_limit_covers_a_slow_model(self):
        with patch.object(verified_agent, "TURN_TIMEOUT_SECONDS", 0.2):
            with self.assertLogs("verified_agent", "ERROR"):
                await self.run_turn(5.0)
        self.assertEqual(self.text, verified_agent.BUSY_MESSAGE)

    async def test_time_limit_covers_a_slow_tool_and_closes_its_call(self):
        async def search_documents(query: str) -> dict:
            """Search."""
            await asyncio.sleep(5)

        with patch.object(verified_agent, "TURN_TIMEOUT_SECONDS", 0.3):
            with self.assertLogs("verified_agent", "ERROR"):
                events = await self.run_turn(self.CALL, tool=search_documents)
        self.assertEqual(self.text, verified_agent.BUSY_MESSAGE)
        calls = {c.id for e in events for c in e.get_function_calls()}
        results = {r.id for e in events for r in e.get_function_responses()}
        self.assertEqual(calls, results)

    async def test_verification_can_be_turned_off(self):
        await self.run_turn(self.CALL, GPUS, verify_answers=False)
        self.assertIn(GPUS, self.text)
        self.assertFalse(self.log_file.exists())

    @staticmethod
    def search(*queries, tool="search_documents"):
        return [types.Part(function_call=types.FunctionCall(name=tool, args={"query": q}))
                for q in queries]

    def counting_tool(self, name="search_documents"):
        """A slow search that records its queries, and returns them."""
        self.queries = []

        async def tool(query: str) -> dict:
            """Search."""
            self.queries.append(query)
            await asyncio.sleep(0.01)
            return {"status": "success", "results": [], "query": query}

        tool.__name__ = name
        return tool

    @staticmethod
    def responses(events):
        return [r.response for e in events for r in e.get_function_responses()]

    async def test_searches_are_limited(self):
        for name, limit in (("search_documents", 4), ("web_search", 3)):
            with self.subTest(name):
                tool = self.counting_tool(name)
                calls = [self.search(f"q{i}", tool=name) for i in range(limit + 2)]
                events = await self.run_turn(*calls, "Not found.", tool=tool, verify_answers=False)
                self.assertEqual(self.queries, [f"q{i}" for i in range(limit)])
                statuses = [r["status"] for r in self.responses(events)]
                self.assertEqual(statuses, ["success"] * limit + ["limit_reached"] * 2)
                self.assertIn("say that you could not find it", self.responses(events)[-1]["message"])
                self.assertEqual(self.text, "Not found.")

    async def test_parallel_searches_are_limited_too(self):
        queries = [f"q{i}" for i in range(6)]
        events = await self.run_turn(self.search(*queries), "Hi", tool=self.counting_tool(),
                                     verify_answers=False)
        self.assertEqual(self.queries, queries[:4])
        self.assertEqual(len(self.responses(events)), 6)

    async def test_same_search_runs_once_and_does_not_count(self):
        # In parallel, in later steps, and after the limit is reached.
        events = await self.run_turn(
            self.search("a", "a"), self.search("a"), self.search("b", "c", "d"), self.search("e"),
            self.search("a"), "Hi", tool=self.counting_tool(), verify_answers=False)
        self.assertEqual(self.queries, ["a", "b", "c", "d"])
        self.assertEqual([r.get("query") for r in self.responses(events)],
                         ["a", "a", "a", "b", "c", "d", None, "a"])

    async def test_count_starts_again_in_every_turn(self):
        tool = self.counting_tool()
        self.model = FakeModel(answers=[self.search(*"abcde"), "Hi", self.search("a", "f"), "Hi"])
        agent = verified_agent.VerifiedAgent(
            name="test", model=self.model, tools=[tool], verify_answers=False)
        runner = InMemoryRunner(agent=agent, app_name="test")
        await runner.session_service.create_session(app_name="test", user_id="u", session_id="s")
        for _ in range(2):
            async for _ in runner.run_async(
                    user_id="u", session_id="s", new_message=types.UserContent("Hi")):
                pass
        self.assertEqual(self.queries, [*"abcd", "a", "f"])
        self.assertEqual(agent._limiter._turns, {})  # nothing is kept after a turn


if __name__ == "__main__":
    unittest.main()
