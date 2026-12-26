"""Test the judge with injected errors. The rules are in STRESS.md.

The first run also tested a guard, which was removed because of it: see the note in STRESS.md.

Run from backend/ with:
    python eval/run_stress.py            # the sentences that are not done yet, then the report
    python eval/run_stress.py --report   # only the report, no model calls

Each attempt is one line in results/stress_raw.jsonl. Stop it at any time: the next run continues
where it stopped, and tries the sentences with an error again.
"""

import argparse
import asyncio
import json
import random
import sys
import time
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL_DIR.parent))

from citations import Evidence

CLAIMS = EVAL_DIR / "stress_claims.jsonl"
EVIDENCE = EVAL_DIR / "results" / "stress_evidence.jsonl"  # full web pages, so not in git
RAW = EVAL_DIR / "results" / "stress_raw.jsonl"

VERSIONS = ("original", "changed")
SEED = 7
SECONDS_PER_CALL = 4.5  # the free tier allows 15 requests per minute


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- Scoring (offline) --------------------------------------------------------------


def judge_flags(claims: list[dict]) -> bool:
    return any(c["label"] != "supported" for c in claims)


def score(pairs: list[dict], records: dict) -> list[dict]:
    """One row per sentence. flagged is None if there is no result."""
    rows = []
    for pair in pairs:
        for version in VERSIONS:
            record = records.get((pair["id"], version))
            done = record and not record["error"]
            rows.append({**pair, "version": version, "sentence": pair[version],
                         "claims": record["claims"] if done else [],
                         "flagged": judge_flags(record["claims"]) if done else None})
    return rows


def report(rows: list[dict]) -> str:
    done = [r for r in rows if r["flagged"] is not None]
    changed = [r for r in done if r["version"] == "changed"]
    original = [r for r in done if r["version"] == "original"]

    def count(group: list[dict]) -> str:
        return f"{sum(r['flagged'] for r in group)}/{len(group)}"

    lines = [f"errors: {len(rows) - len(done)} of {len(rows)} sentences",
             f"caught {count(changed)}, false alarms {count(original)}", "\ncaught by type:"]
    for kind in dict.fromkeys(r["error_type"] for r in changed):
        lines.append(f"  {kind:24} {count([r for r in changed if r['error_type'] == kind])}")
    in_evidence = [r for r in changed if r["wrong_term_in_evidence"]]
    lines.append(f"  {'wrong term in evidence':24} {count(in_evidence)}")

    lines.append("\nmissed errors and false alarms:")
    for r in done:
        if r["flagged"] != (r["version"] == "changed"):
            labels = [(c["label"], c["evidence_ids"], c["claim"]) for c in r["claims"]]
            lines.append(f"  {r['id']} {r['version']} ({r['error_type']}): {r['sentence']}\n"
                         f"     judge: {labels}")
    return "\n".join(lines)


# --- Running --------------------------------------------------------------------------


def load_records() -> dict[tuple[str, str], dict]:
    """The last attempt of every sentence."""
    return {(r["id"], r["version"]): r for r in read(RAW)}


async def run(pairs: list[dict], evidence: dict[str, list[Evidence]]) -> None:
    # Only needed for real calls. This also loads .env.
    import run_eval
    import verification
    from verified_agent import TURN_TIMEOUT_SECONDS

    recorder = run_eval.Recorder()
    recorder.install()
    commit = run_eval.git_commit()
    records = load_records()
    jobs = [(pair, version) for pair in pairs for version in VERSIONS]
    random.Random(SEED).shuffle(jobs)
    jobs = [(p, v) for p, v in jobs if records.get((p["id"], v), {"error": "new"})["error"]]
    for i, (pair, version) in enumerate(jobs, 1):
        recorder.reset()
        started = time.monotonic()
        claims, error = [], ""
        try:
            result = await asyncio.wait_for(
                verification.judge_claims(
                    pair["question"], pair[version], evidence[pair["question_id"]]),
                TURN_TIMEOUT_SECONDS,
            )
            claims = [c.model_dump() for c in result]
        except Exception as e:
            error = f"{type(e).__name__}: {e}"[:1500]
        seconds = time.monotonic() - started
        record = {"id": pair["id"], "version": version, "sentence": pair[version],
                  "claims": claims, "error": error, "gemini_calls": recorder.gemini_calls,
                  "seconds": round(seconds, 2), "commit": commit}
        with RAW.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"{i}/{len(jobs)} {pair['id']} {version}: {'ERROR' if error else 'ok'}", flush=True)
        if run_eval.daily_limit(record):
            print("Daily Gemini limit reached. Run this again later to continue.")
            return
        if i < len(jobs):
            wait = run_eval.RATE_LIMIT_WAIT_SECONDS if run_eval.rate_limited(record) else (
                SECONDS_PER_CALL * max(1, len(recorder.gemini_calls)) - seconds)
            await asyncio.sleep(max(0, wait))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--report", action="store_true", help="don't call the model")
    args = parser.parse_args()
    all_pairs = read(CLAIMS)
    if not args.report:
        all_evidence = {r["question_id"]: [Evidence(**e) for e in r["evidence"]] for r in read(EVIDENCE)}
        if not all_evidence:
            sys.exit(f"{EVIDENCE} is missing. It is not in git, because it contains full web pages.")
        asyncio.run(run(all_pairs, all_evidence))
    print(report(score(all_pairs, load_records())))
