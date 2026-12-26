"""Offline tests: no API keys, network or database needed.

Run from backend/ with:  python -m unittest discover tests
"""

import asyncio
import json
import os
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
from citations import Evidence, build_evidence, check_citations, clean_url
from verification import (
    ABSTAIN_MESSAGE, Claim, VerifierError, apply_policy, find_quote, guard_claims, key_terms, safe_fix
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
        quote = "BERT was released in 2018 by Google."
        self.assertEqual(safe_fix(quote, "BERT was released by Google."),
                         "BERT was released by Google.")
        self.assertEqual(safe_fix(quote, "BERT was released in 2019 by Google."), "")
        self.assertEqual(safe_fix(quote, "Google released BERT."), "")  # changed order
        self.assertEqual(safe_fix("It is not faster.", "It is faster."), "")  # lost negation
        self.assertEqual(safe_fix("It isn't faster.", "It is faster."), "")


class GuardTest(unittest.TestCase):
    """Numbers and names in a claim must be in the evidence that the claim cites."""

    def guard(self, text, evidence_text, **options):
        """Returns (label after the guard, missing terms, "eight" / "8" differences)."""
        checked = claim(text, **options)
        evidence = [Evidence("D1", evidence_text), Evidence("D2", "GPT-3 has 96 heads.")]
        downgrades, number_words = guard_claims([checked], evidence)
        missing = downgrades[0]["missing_terms"] if downgrades else []
        return checked.label, missing, number_words[0]["terms"] if number_words else []

    def test_missing_version_is_downgraded(self):
        # D2 does mention GPT-3, but the claim only cites D1.
        for label in ("supported", "partially_supported"):
            self.assertEqual(self.guard("GPT-3 is a decoder", "GPT is a decoder", label=label),
                             ("not_supported", ["GPT-3"], []))
        self.assertEqual(self.guard("It beats Llama 3", "Llama and 3 others")[1], ["Llama 3"])
        self.assertEqual(self.guard("It beats GPT-3", "It beats GPT-3.5")[1], ["GPT-3"])

    def test_number_in_another_notation_is_kept(self):
        for text, evidence in [
            ("The model has 8 heads", "We employ h = 8 parallel layers"),
            ("It scored 28.4% with 1,000 steps", "28.4 BLEU after 1000 steps"),
            ("It uses GPT-3 and BERT-base", "**GPT 3** and BERTBASE"),
            ("These are LLMs for EN-DE", "an LLM for en\u2013de"),
        ]:
            self.assertEqual(self.guard(text, evidence), ("supported", [], []))

    def test_part_of_a_number_is_not_enough(self):
        self.assertEqual(self.guard("It has 8 heads", "It scored 28.8 with 80 heads")[1], ["8"])

    def test_claim_without_terms_is_not_affected(self):
        self.assertEqual(self.guard("Popular models use attention", "Something else"),
                         ("supported", [], []))

    def test_number_words_are_only_logged(self):
        self.assertEqual(self.guard("It has eight heads", "h = 8"), ("supported", [], ["eight"]))
        self.assertEqual(self.guard("It has 8 heads", "eight heads"), ("supported", [], ["8"]))

    def test_not_found_claims_are_not_affected(self):
        self.assertEqual(self.guard("The paper has no GPT-5 score", "x", kind="not_found")[0],
                         "supported")

    def test_key_terms(self):
        self.assertEqual(
            key_terms("In 2017, GPT-3-based Llama 3 beat T5 on English-to-German by 28.4%."),
            ["2017", "GPT-3", "Llama 3", "T5", "28.4"],
        )
        self.assertEqual(key_terms("Google's BERT, a Transformer, and BERT-base got BLEU on EN-DE"),
                         ["BERT", "BERT-base", "BLEU", "EN-DE"])
        self.assertEqual(key_terms("Uses 8 heads. The 12 layers. Top 5 RoBERTa"), ["8", "12", "5"])

    def test_a_fix_that_keeps_the_missing_term_is_not_used(self):
        bad = claim("GPT-3 is a fast decoder", "partially_supported", fix="GPT-3 is a decoder")
        guard_claims([bad], [Evidence("D1", "GPT is a decoder")])
        self.assertEqual(bad.fix, "")


class GuardQuoteTest(unittest.TestCase):
    """Names with a number are also checked in the draft sentence, which the claim may shorten."""

    LLAMA = [Evidence("D1", "Llama 2 and Llama 4 are open models.")]

    def run_guard(self, draft, *claims, evidence=None):
        evidence = evidence or self.LLAMA
        downgrades, _ = guard_claims(list(claims), evidence, draft)
        self.fixes = [d["guard_fix"] for d in downgrades]
        result = apply_policy(draft, list(claims), [], evidence)
        return result.answer.removesuffix(f"\n\n{verification.REMOVED_NOTE}")

    def short(self, quote, text="Meta has a model family", **options):
        """A claim that leaves out the names in its quote."""
        return claim(quote, **options).model_copy(update={"claim": text})

    def test_parenthetical_is_removed(self):
        for draft, expected in [
            ("Llama family (such as Llama 3 and newer iterations)", "Llama family"),
            ("* **Open:** The **Llama** family (such as **Llama 3**), and others.",
             "* **Open:** The **Llama** family, and others."),
            ("The family (Llama 2) and (Llama 3) is open.", "The family (Llama 2) and is open."),
            ("The family is open (see **Llama 3**).", "The family is open."),
        ]:
            self.assertEqual(self.run_guard(draft, self.short(draft)), expected)
            self.assertEqual(self.fixes, ["removed_parenthetical"])

    def test_also_when_the_claim_has_the_name(self):
        draft = "Llama family (such as Llama 3)"
        self.assertEqual(self.run_guard(draft, claim(draft)), "Llama family")

    def test_sentence_is_removed_when_the_name_is_not_in_parentheses(self):
        draft = "Llama 2 is open. GPT-4 uses a decoder."
        answer = self.run_guard(draft, claim("Llama 2 is open"),
                                self.short("GPT-4 uses a decoder", "It uses a decoder"))
        self.assertEqual((answer, self.fixes), ("Llama 2 is open.", ["removed_sentence"]))

    def test_negation_is_never_removed(self):
        draft = "Llama 2 is open. The family is closed (but not Llama 3)."
        answer = self.run_guard(draft, claim("Llama 2 is open"),
                                self.short("The family is closed (but not Llama 3)"))
        self.assertEqual((answer, self.fixes), ("Llama 2 is open.", ["removed_sentence"]))

    def test_names_in_the_evidence_are_kept(self):
        draft = "Llama family (such as Llama 4)"
        self.assertEqual(self.run_guard(draft, self.short(draft)), draft)
        self.assertEqual(self.fixes, [])

    def test_two_claims_in_one_sentence_with_different_evidence(self):
        draft = "Llama 2 is open and GPT-4 is closed."
        evidence = [*self.LLAMA, Evidence("D2", "GPT-4 is closed.")]
        answer = self.run_guard(draft, self.short(draft, "Llama 2 is open"),
                                self.short(draft, "GPT-4 is closed", ids=("D2",)), evidence=evidence)
        self.assertEqual((answer, self.fixes), (draft, []))

    def test_normal_capitalized_words_are_not_checked(self):
        draft = "The original Transformer model was published in 2017"
        evidence = [Evidence("D1", "Attention is all you need, 2017.")]
        self.assertEqual(self.run_guard(draft, claim(draft), evidence=evidence), draft)
        self.assertEqual(self.fixes, [])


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
        draft = "The base model uses 8 fast heads [paper.pdf, p. 4]."
        result = policy(draft, [claim("The base model uses 8 fast heads", "partially_supported",
                                      fix="The base model uses 8 heads.")])
        self.assertTrue(result.answer.startswith(HEADS))

    def test_fix_with_a_bullet_and_a_citation_leaves_no_extra_characters(self):
        draft = "* **Base** has 8 fast heads [paper.pdf, p. 4]."
        result = policy(draft, [claim(draft, "partially_supported",
                                      fix="* **Base** has 8 heads [paper.pdf, p. 4].")])
        self.assertTrue(result.answer.startswith("* **Base** has 8 heads [paper.pdf, p. 4].\n"))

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

    async def verify_with_guard(self, mode):
        """The judge accepts "900 GPUs", which is not in the evidence. mode None: not set."""
        text = "It was trained on 900 GPUs"
        self.mock_judge(judgement(claim("The base model uses 8 heads"),
                                  claim(text, ids=("D2",), main=False)))
        with patch.dict(os.environ, {"GUARD_MODE": mode} if mode else {}):
            if not mode:
                os.environ.pop("GUARD_MODE", None)
            result = await verification.verify("q", f"{HEADS} {GPUS}", EVIDENCE, ["search_documents"])
        entry = self.log()[-1]
        self.assertEqual(entry["guard_downgrades"],  # logged in both modes
                         [{"claim": text, "missing_terms": ["900", "GPUs"],
                           "guard_fix": "removed_sentence"}])
        return result, entry

    async def test_guard_only_logs_by_default(self):
        for mode in (None, "log", " LOG "):
            result, entry = await self.verify_with_guard(mode)
            self.assertEqual((result.action, result.answer), ("verified", f"{HEADS} {GPUS}"))
            self.assertEqual([c["label"] for c in entry["claims"]], ["supported", "supported"])
            self.assertEqual(result.summary()["supported"], 2)
            self.assertEqual(entry["guard_mode"], "log")

    async def test_unknown_guard_mode_only_logs(self):
        with self.assertLogs(verification.logger, "WARNING"):
            result, _ = await self.verify_with_guard("enforced")
        self.assertEqual(result.action, "verified")

    async def test_enforced_guard_overrules_the_judge(self):
        result, entry = await self.verify_with_guard("enforce")
        self.assertEqual(result.answer, f"{HEADS}\n\n{verification.REMOVED_NOTE}")
        self.assertEqual(entry["claims"][1]["label"], "not_supported")
        self.assertEqual(entry["guard_mode"], "enforce")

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


if __name__ == "__main__":
    unittest.main()
