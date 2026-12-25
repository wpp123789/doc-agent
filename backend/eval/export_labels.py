"""Export the claims in the drafts for labeling by a person.

Run from backend/ with:  python eval/export_labels.py
Writes results/to_label.csv, and results/label_key.json with the judge's labels. Don't open the
key before you finish labeling.

The rows are shuffled, and nothing in the sheet shows what the judge or the guard decided. That is
also why every row has all the evidence of its turn, not just what the judge picked: an empty cell
would show that the judge found no support. Sources that the sentence cites come first.
"""

import csv
import json
import random
import re
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL_DIR.parent))

from citations import CITATION, Evidence, _url_key, check_citations
from score import get_evidence, is_error, load
from verification import _sentence_end, find_quote

RESULTS = EVAL_DIR / "results"
SHEET = RESULTS / "to_label.csv"
KEY = RESULTS / "label_key.json"
COLUMNS = ["label_id", "question", "claim", "draft_sentence", "evidence", "human_label"]
SEED = 5  # always the same order
CELL_LIMIT = 32_000  # Excel cuts cells after 32,767 characters


def draft_sentence(quote: str, draft: str) -> str:
    """The sentence as it is in the draft, with its citations."""
    span = find_quote(quote, draft)
    text = draft[span[0] : _sentence_end(draft, span[1])] if span else quote
    return without_bullet(text)


def without_bullet(text: str) -> str:
    """Also keeps spreadsheets from reading "- text" as a formula."""
    return re.sub(r"^\s*(?:[-*+•]\s+)+", "", text).strip()


def cites(sentence: str, source: Evidence, evidence: list[Evidence]) -> bool:
    """True if a citation in the sentence points to this source."""
    for c in check_citations(sentence, evidence):
        text = c.replacement or c.text
        if source.file and source.file.casefold() in text.casefold():
            pages = text.casefold().split(source.file.casefold(), 1)[1].split(";")[0]
            if str(source.page) in re.findall(r"\d+", pages):
                return True
        if source.url and _url_key(source.url) in {_url_key(m["url"] or m["bare"]) for m in
                                                   CITATION.finditer(text) if m["url"] or m["bare"]}:
            return True
    return False


def evidence_text(sentence: str, evidence: list[Evidence]) -> str:
    def show(e: Evidence) -> str:
        source = f"{e.file}, p. {e.page}" if e.file else f"{e.title} {e.url}".strip() or "clock"
        return f"[{source}]\n{e.text}"

    cited = [e for e in evidence if cites(sentence, e, evidence)]
    other = [e for e in evidence if e not in cited]
    parts = []
    if cited:
        parts.append("### CITED IN THE SENTENCE ###\n" + "\n\n".join(map(show, cited)))
    if other:
        parts.append("### OTHER EVIDENCE OF THIS TURN ###\n" + "\n\n".join(map(show, other)))
    return "\n\n".join(parts) or "(no evidence)"


def collect() -> tuple[list[dict], dict]:
    """The rows with their key, and how many claims were left out."""
    questions, records = load()
    rows, skipped = [], {"errors": 0, "not_found_claims": 0}
    for question in questions:
        record = records[question["id"]]
        if is_error(record):
            skipped["errors"] += 1
            continue
        evidence, checked = get_evidence(record), record["verification"]
        after = checked.get("claims_after_guard", [])
        downgraded = {d["claim"] for d in checked.get("guard_downgrades", [])}

        def add(claim: str, quote: str, key: dict) -> None:
            sentence = draft_sentence(quote, record["draft"])
            rows.append({
                "question": question["question"], "claim": without_bullet(claim),
                "draft_sentence": sentence, "evidence": evidence_text(sentence, evidence),
                "human_label": "", "key": {"question_id": question["id"], **key},
            })

        for i, claim in enumerate(record["judge_claims"]):
            if claim["kind"] != "fact":  # "the paper doesn't mention it" is not a factual claim
                skipped["not_found_claims"] += 1
                continue
            add(claim["claim"], claim["quote"], {
                "origin": "judge", "judge_label": claim["label"], "judge_evidence": claim["evidence_ids"],
                "final_label": after[i]["label"] if i < len(after) else None,
                "guard_downgraded": claim["claim"] in downgraded, "is_main": claim["is_main"],
            })
        for text in checked.get("unchecked_sentences", []):
            add(re.sub(r"\s{2,}", " ", text), text, {
                "origin": "missed_by_judge", "judge_label": None,
                # Then the judge may have checked it after all, but its quote didn't match the draft.
                "turn_has_unmatched_quotes": bool(checked.get("quotes_not_found")),
            })
    return rows, skipped


def main() -> None:
    if SHEET.exists():
        with SHEET.open(encoding="utf-8-sig", newline="") as f:
            if any(row["human_label"].strip() for row in csv.DictReader(f)):
                sys.exit(f"{SHEET} already has labels: move it away first.")

    rows, skipped = collect()
    random.Random(SEED).shuffle(rows)
    key = {}
    for number, row in enumerate(rows, 1):
        row["label_id"] = f"L{number:03}"
        key[row["label_id"]] = {"claim": row["claim"], **row.pop("key")}
        if len(row["evidence"]) > CELL_LIMIT:
            print(f"{row['label_id']}: evidence cut to {CELL_LIMIT} characters")
            row["evidence"] = row["evidence"][:CELL_LIMIT] + "\n[CUT]"

    with SHEET.open("w", encoding="utf-8-sig", newline="") as f:  # -sig: Excel needs it for UTF-8
        writer = csv.DictWriter(f, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    KEY.write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    missed = sum(k["origin"] == "missed_by_judge" for k in key.values())
    print(f"{len(rows)} rows, {missed} of them missed by the judge. Left out: {skipped}")


if __name__ == "__main__":
    main()
