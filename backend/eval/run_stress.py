"""Test the judge and the guard with injected errors. The rules are in STRESS.md.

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
from verification import Claim, guard_claims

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


def guard_downgrades(claims: list[dict], evidence: list[Evidence], sentence: str) -> list[dict]:
    """What the guard finds by itself, as if the judge had accepted every claim."""
    accepted = [Claim(**{**c, "label": "supported", "fix": ""}) for c in claims]
    return guard_claims(accepted, evidence, sentence)[0]


def score(pairs: list[dict], evidence: dict[str, list[Evidence]], records: dict) -> list[dict]:
    """One row per sentence. judge and guard are None if there is no result."""
    rows = []
    for pair in pairs:
        for version in VERSIONS:
            row = {**pair, "version": version, "sentence": pair[version],
                   "claims": [], "downgrades": [], "judge": None, "guard": None}
            record = records.get((pair["id"], version))
            if record and not record["error"]:
                row["claims"] = record["claims"]
                row["judge"] = judge_flags(record["claims"])
                row["downgrades"] = guard_downgrades(
                    record["claims"], evidence[pair["question_id"]], pair[version])
                row["guard"] = bool(row["downgrades"])
            rows.append(row)
    return rows


def report(rows: list[dict]) -> str:
    done = [r for r in rows if r["judge"] is not None]
    systems = {"judge": lambda r: r["judge"], "guard": lambda r: r["guard"],
               "judge + guard": lambda r: r["judge"] or r["guard"]}
    groups = {
        "caught": [r for r in done if r["version"] == "changed"],
        "false alarms": [r for r in done if r["version"] == "original"],
    }
    lines = [f"errors: {len(rows) - len(done)} of {len(rows)} sentences"]
    for name, flagged in systems.items():
        lines.append(f"{name:14}" + "".join(
            f"  {what} {sum(map(flagged, group))}/{len(group)}" for what, group in groups.items()))

    lines.append("\ncaught by type (judge, guard, judge + guard):")
    changed = groups["caught"]
    kinds = {t: [r for r in changed if r["error_type"] == t]
             for t in dict.fromkeys(r["error_type"] for r in changed)}
    kinds["wrong term in evidence"] = [r for r in changed if r["wrong_term_in_evidence"]]
    for kind, group in kinds.items():
        counts = "  ".join(f"{sum(map(f, group))}/{len(group)}" for f in systems.values())
        lines.append(f"  {kind:24} {counts}")

    only_guard = {what: sum(r["guard"] and not r["judge"] for r in group)
                  for what, group in groups.items()}
    lines.append(f"\nonly the guard: {only_guard}")
    delete = only_guard["caught"] <= only_guard["false alarms"]
    lines.append("rule: " + ("delete the guard" if delete else "keep the guard log-only"))

    lines.append("\nmissed by the judge, false alarms, and everything the guard flags:")
    for r in done:
        if r["judge"] != (r["version"] == "changed") or r["guard"]:
            labels = [(c["label"], c["evidence_ids"], c["claim"]) for c in r["claims"]]
            terms = [d["missing_terms"] for d in r["downgrades"]]
            lines.append(f"  {r['id']} {r['version']} ({r['error_type']}): {r['sentence']}\n"
                         f"     judge: {labels}\n     guard: {terms}")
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
    all_evidence = {r["question_id"]: [Evidence(**e) for e in r["evidence"]] for r in read(EVIDENCE)}
    if not all_evidence:
        sys.exit(f"{EVIDENCE} is missing. It is not in git, because it contains full web pages.")
    if not args.report:
        asyncio.run(run(all_pairs, all_evidence))
    print(report(score(all_pairs, all_evidence, load_records())))
