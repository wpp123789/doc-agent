"""Score the recorded answers with the rules in SCORING.md. Offline: no model or search calls.

Run from backend/ with:
    python eval/score.py                                      # results/raw.jsonl
    python eval/score.py --questions holdout_questions.jsonl  # results/holdout_questions/raw.jsonl
Writes scores.json next to raw.jsonl, and prints a summary.
"""

import argparse
import json
import re
import statistics
import sys
import unicodedata
from collections import Counter
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL_DIR.parent))

from citations import CITATION, Citation, Evidence, _url_key, check_citations
from verification import ABSTAIN_MESSAGE, CITATION_NOTE, REMOVED_NOTE
from verified_agent import BUSY_MESSAGE, ERROR_MESSAGE

QUESTIONS = "questions.jsonl"
TOP_K = 4

# _normalize() has already turned "didn't" and "cannot" into "did not" and "can not".
NOT_FOUND = re.compile(
    r"\b(?:not|never|neither|nor|no)\b[^.!?\n]{0,120}?\b(?:find|found|locate|determine|"
    r"report(?:ed)?|mention(?:ed)?|specif(?:y|ied)|stated?|provided?|included?|contain(?:ed)?|"
    r"disclosed?|given?|available|list(?:ed)?|detail(?:ed)?|discuss(?:ed)?|evaluated?|information)\b"
    r"|\bunable to (?:find|locate|determine)\b",
    re.IGNORECASE,
)
REJECTS_PREMISE = re.compile(
    r"\b(?:not|never|rather than|instead of|contrary to|incorrect|inaccurate|wrong|false|"
    r"mistaken|misconception|actually|contradicts?)\b",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\u2019", "'")
    text = re.sub(r"\bcan(?:not|'t)\b", "can not", text, flags=re.IGNORECASE)
    return re.sub(r"n't\b", " not", text)


# --- Text -------------------------------------------------------------------------


def get_evidence(record: dict) -> list[Evidence]:
    return [Evidence(**e) for e in record["evidence"]]


def clean_answer(text: str, evidence: list[Evidence]) -> str:
    """The answer without the verifier's notes, citations and page references."""
    text = text.replace(REMOVED_NOTE, "").replace(CITATION_NOTE, "")
    for c in sorted(check_citations(text, evidence), key=lambda c: c.start, reverse=True):
        text = text[: c.start] + " " + text[c.end :]
    text = re.sub(r"\b(?:pp?\.|pages?)\s*\d+(?:\s*(?:,|-|–|and|&)\s*\d+)*", " ", text, flags=re.I)
    return _normalize(text).strip()


def contains(term: str, text: str) -> bool:
    """True if the term is in the text as a whole number, word or phrase."""
    if re.fullmatch(r"\d[\d,.]*", term):
        # Not next to a digit, or to a "." or "," that belongs to the same number.
        pattern = rf"(?<!\d)(?<!\d,)(?<!\.){re.escape(term)}(?!\d)(?![.,]\d)"
    else:
        pattern = rf"(?<!\w){re.escape(term)}(?!\w)"
    return re.search(pattern, text, re.IGNORECASE) is not None


def missing_terms(question: dict, text: str) -> list[str]:
    missing = [t for t in question["must_include"] if not contains(t, text)]
    options = question.get("must_include_any", [])
    if options and not any(contains(t, text) for t in options):
        missing.append("any of " + ", ".join(options))
    return missing


def extra_numbers(question: str, text: str) -> list[str]:
    """Numbers in the answer that are not in the question. Not the "3" in "GPT-3" or "P100"."""
    pattern = r"(?<![\w.,-])\d[\d,]*(?:\.\d+)?"
    known = set(re.findall(r"\d+(?:\.\d+)?", question))
    text = re.sub(r"(?m)^\s*\d+[.)]\s", " ", text)  # list numbers
    return [n for n in re.findall(pattern, text) if n.rstrip(",") not in known]


# --- Sources ------------------------------------------------------------------------


def is_web(citation: Citation) -> bool:
    """A url may end in .pdf too, so look for the file name only if there is no url."""
    return "://" in citation.text or not re.search(r"\.pdf\b", citation.text, re.IGNORECASE)


def cited_urls(citation: Citation) -> list[str]:
    return [m["url"] or m["bare"].rstrip(".,;:") for m in CITATION.finditer(citation.text)
            if m["url"] or m["bare"]] or re.findall(r"https?://[^\s<>()\[\]]+", citation.text)


def is_valid(citation: Citation, evidence: list[Evidence]) -> bool:
    """True if it matches a source of this turn. Unlike check_citations(), accept odd formats.

    "[[title](url)]" has the right source, but check_citations() wants to rewrite it.
    """
    known = {_url_key(e.url) for e in evidence if e.url}
    urls = cited_urls(citation)
    return citation.status == "valid" or bool(urls) and all(_url_key(u) in known for u in urls)


def called_ok(record: dict, tool: str) -> bool:
    return any(c["tool"] == tool and (c["result"] or {}).get("status") == "success"
               for c in record["tool_calls"])


def source_problems(record: dict, citations: list[Citation], need_documents: bool) -> list[str]:
    """Which conditions of section 4 are not met."""
    problems = []
    evidence = get_evidence(record)
    kinds = [("web_search", "web", [c for c in citations if is_web(c) and cited_urls(c)])]
    if need_documents:
        kinds.append(("search_documents", "PDF", [c for c in citations if not is_web(c)]))
    for tool, name, found in kinds:
        if not called_ok(record, tool):
            problems.append(f"{tool} not called or failed")
        if not found:
            problems.append(f"no {name} citation")
        elif not all(is_valid(c, evidence) for c in found):
            problems.append(f"a {name} citation is not from this turn")
    return problems


# --- Verdicts -----------------------------------------------------------------------


def is_error(record: dict) -> bool:
    """The system failed, so there is no answer to judge."""
    answer = record["final_answer"].strip()
    if record.get("exception") or not answer or BUSY_MESSAGE in answer or ERROR_MESSAGE in answer:
        return True
    tools = {c["tool"] for c in record["tool_calls"]}
    return any(not called_ok(record, tool) for tool in tools)


def grade(question: dict, record: dict, answer: str) -> tuple[str, str]:
    """The verdict on one text (the draft or the final answer), and the reason."""
    if is_error(record):
        return "error", record.get("exception") or "system message or failed tool"
    evidence = get_evidence(record)
    text = clean_answer(answer, evidence)
    abstained = answer.strip() == ABSTAIN_MESSAGE
    behavior = question["expected_behavior"]

    if behavior == "not_found":
        if abstained:
            return "needs_review", "the verifier replaced the answer"
        numbers = extra_numbers(question["question"], text)
        if not NOT_FOUND.search(text):
            return "wrong", "doesn't say that it was not found"
        if numbers:
            return "needs_review", f"also contains numbers: {', '.join(numbers)}"
        return "correct", ""

    problems = []
    if behavior in ("use_web", "use_both"):
        citations = check_citations(answer, evidence)
        problems += source_problems(record, citations, behavior == "use_both")
    if missing := missing_terms(question, text):
        problems.append(f"missing: {', '.join(missing)}")
    if abstained:
        problems.append("the verifier replaced the answer")
    if problems:
        return "wrong", "; ".join(problems)
    if behavior == "correct_premise" and not REJECTS_PREMISE.search(text):
        return "needs_review", "no phrase found that rejects the premise"
    return "correct", ""


def retrieval_hits(question: dict, record: dict) -> tuple[bool, bool] | None:
    """(hit in the first search, hit in any search), or None without a gold PDF page."""
    gold = {tuple(s) for s in question["gold_sources"] if isinstance(s, list)}
    if not gold:
        return None
    hits = [
        any((r["source"], r["page"]) in gold for r in (c["result"] or {}).get("results", [])[:TOP_K])
        for c in record["tool_calls"] if c["tool"] == "search_documents"
    ]
    return (bool(hits) and hits[0], any(hits))


def score(question: dict, record: dict) -> dict:
    """Everything about one question."""
    evidence = get_evidence(record)
    result = {"id": question["id"], "category": question["category"],
              "retrieval": retrieval_hits(question, record), "reruns": record["attempt"] - 1}
    for name, key in (("draft", "draft"), ("final", "final_answer")):
        verdict, reason = grade(question, record, record[key])
        citations = [] if verdict == "error" else check_citations(record[key], evidence)
        result[name] = {
            "verdict": verdict, "reason": reason, "citations": len(citations),
            "valid_citations": sum(is_valid(c, evidence) for c in citations),
        }
    return result


# --- Report ---------------------------------------------------------------------------


def report(scores: list[dict], records: dict[str, dict]) -> str:
    lines = []
    for name in ("draft", "final"):
        lines.append(f"\n{name}:")
        for category in [*dict.fromkeys(s["category"] for s in scores), "all"]:
            group = [s[name]["verdict"] for s in scores if category in (s["category"], "all")]
            count = Counter(group)
            lines.append(f"  {category:14} {count['correct']}/{len(group)}   wrong {count['wrong']},"
                         f" needs_review {count['needs_review']}, error {count['error']}")
        valid = sum(s[name]["valid_citations"] for s in scores)
        lines.append(f"  valid citations {valid}/{sum(s[name]['citations'] for s in scores)}")

    hits = [s["retrieval"] for s in scores if s["retrieval"] is not None]
    lines.append(f"\nfirst-search hit@{TOP_K}: {sum(h[0] for h in hits)}/{len(hits)}"
                 f"\nany-search hit@{TOP_K}:   {sum(h[1] for h in hits)}/{len(hits)}")

    done = [records[s["id"]] for s in scores if s["final"]["verdict"] != "error"]
    times = {"total": [r["seconds"] for r in done],
             "verification": [r["verification"]["seconds"] for r in done if r["verification"]]}
    for name, values in times.items():
        if values:
            lines.append(f"{name} seconds: median {statistics.median(values):.1f}, max {max(values):.1f}")
    calls = Counter((c["purpose"], c["model"], str(c["status"])) for r in records.values()
                    for c in r["gemini_calls"])
    lines += ["\nGemini calls (last attempts):"] + [f"  {' '.join(k)}: {n}" for k, n in sorted(calls.items())]
    lines.append(f"web searches: {sum(c['tool'] == 'web_search' for r in records.values() for c in r['tool_calls'])}")
    lines.append(f"extra attempts: {sum(s['reruns'] for s in scores)}")

    lines.append("\nnot correct, or changed by the verification:")
    for s in scores:
        if s["draft"]["verdict"] != "correct" or s["final"]["verdict"] != "correct":
            lines.append(f"  {s['id']}: draft {s['draft']['verdict']} ({s['draft']['reason']}),"
                         f" final {s['final']['verdict']} ({s['final']['reason']})")
    return "\n".join(lines)


def results_dir(questions_file: str) -> Path:
    """Every other question file gets its own folder, so its records never mix with the baseline."""
    results = EVAL_DIR / "results"
    return results if questions_file == QUESTIONS else results / Path(questions_file).stem


def add_questions_option(parser: argparse.ArgumentParser) -> None:
    files = sorted(p.name for p in EVAL_DIR.glob("*questions.jsonl"))
    parser.add_argument("--questions", default=QUESTIONS, choices=files, help="question file in eval/")


def load(questions_file: str = QUESTIONS) -> tuple[list[dict], dict[str, dict]]:
    """The questions that have a record, and the last attempt of each."""
    def read(path):
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    records = {r["id"]: r for r in read(results_dir(questions_file) / "raw.jsonl")}
    return [q for q in read(EVAL_DIR / questions_file) if q["id"] in records], records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    add_questions_option(parser)
    questions_file = parser.parse_args().questions
    questions, records = load(questions_file)
    scores = [score(q, records[q["id"]]) for q in questions]
    path = results_dir(questions_file) / "scores.json"
    path.write_text(json.dumps(scores, ensure_ascii=False, indent=1), encoding="utf-8")
    print(report(scores, records))
