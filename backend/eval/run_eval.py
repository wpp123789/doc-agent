"""Ask the agent every question in a question file and record everything that happens.

Run from backend/ with:
    python eval/run_eval.py --only doc_01 none_01 web_02
    python eval/run_eval.py              # the questions that are not done yet
    python eval/run_eval.py --questions holdout_questions.jsonl

It uses the same app as the server (agent.py), with a new session for every question. Each attempt
is one line in raw.jsonl, in results/ or, for another question file, in results/<its name>/.
Stop it at any time: the next run continues where it stopped.
"""

import argparse
import asyncio
import contextlib
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL_DIR.parent))

from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import InMemoryRunner
from google.genai import types
from google.genai._api_client import BaseApiClient

import agent
import verification
import verified_agent
from citations import _tool_result, build_evidence
from score import add_questions_option, is_error, results_dir

MAX_ATTEMPTS = 3  # per question and run of this script, only used after an error
RATE_LIMIT_WAIT_SECONDS = 65  # Gemini's per-minute limits are free again after a minute


class DailyLimitReached(Exception):
    """Waiting a minute doesn't help: stop, and continue another day."""


# --- Recording ------------------------------------------------------------------


class Recorder:
    """Collects what the events don't show. Only wraps functions, never changes their behavior."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.gemini_calls: list[dict] = []  # one per HTTP request, so retries count too
        self.judge_claims: list[dict] = []  # before the policy changes the labels
        self.verification: dict = {}

    def install(self, log_file: Path) -> None:
        original_async = BaseApiClient._async_request_once
        original_sync = BaseApiClient._request_once
        original_judge = verification.judge_claims
        original_verify = verified_agent.verify

        async def async_request(client, http_request, *args, **kwargs):
            with self._gemini_call(http_request):
                return await original_async(client, http_request, *args, **kwargs)

        def sync_request(client, http_request, *args, **kwargs):
            with self._gemini_call(http_request):
                return original_sync(client, http_request, *args, **kwargs)

        async def judge(*args, **kwargs):
            claims = await original_judge(*args, **kwargs)
            self.judge_claims = [c.model_dump() for c in claims]
            return claims

        async def verify(question, draft, evidence, tools):
            started = time.monotonic()
            self.verification = {"draft": draft, "action": "failed"}
            try:
                result = await original_verify(question, draft, evidence, tools)
                self.verification |= {
                    "action": result.action,
                    "reason": result.reason,
                    "claims_after_policy": [c.model_dump() for c in result.claims],
                    "unchecked_sentences": result.unchecked,
                    "quotes_not_found": result.quotes_not_found,
                }
                return result
            finally:
                self.verification["seconds"] = round(time.monotonic() - started, 2)

        BaseApiClient._async_request_once = async_request
        BaseApiClient._request_once = sync_request
        verification.judge_claims = judge
        verified_agent.verify = verify
        # Keep the evaluation out of the log of the real app.
        verification.LOG_FILE = log_file

    @contextlib.contextmanager
    def _gemini_call(self, http_request):
        model = re.search(r"models/([^:/?]+)", http_request.url)
        call = {"model": model[1] if model else http_request.url, "status": "ok"}
        if "embed" not in http_request.url:
            # Only the judge sends a JSON schema.
            is_judge = "responseSchema" in json.dumps(http_request.data, default=str)
            call["purpose"] = "judge" if is_judge else "agent"
        else:
            call["purpose"] = "embedding"
        self.gemini_calls.append(call)
        started = time.monotonic()
        try:
            yield
        except BaseException as e:
            call["status"] = getattr(e, "code", None) or type(e).__name__
            call["error"] = str(e)[:1500]
            raise
        finally:
            call["seconds"] = round(time.monotonic() - started, 2)


# --- One question -----------------------------------------------------------------


async def ask(runner: InMemoryRunner, recorder: Recorder, question: dict) -> dict:
    """Ask one question in a new session."""
    recorder.reset()
    session = await runner.session_service.create_session(app_name=runner.app_name, user_id="eval")
    calls: dict[str, dict] = {}
    tool_results = []
    texts = []
    exception = ""

    started = time.monotonic()
    try:
        async for event in runner.run_async(
            user_id="eval",
            session_id=session.id,
            new_message=types.UserContent(question["question"]),
            run_config=RunConfig(streaming_mode=StreamingMode.NONE),  # as in agent.py
        ):
            for call in event.get_function_calls():
                calls[call.id] = {"tool": call.name, "args": dict(call.args or {}), "result": None}
            for response in event.get_function_responses():
                calls[response.id]["result"] = _tool_result(response.response)
                tool_results.append((response.name, response.response))
            if text := verified_agent._text(event):
                texts.append(text)
    except Exception as e:  # keep the record, so that the question can be run again
        exception = f"{type(e).__name__}: {e}"
    seconds = time.monotonic() - started

    checked = dict(recorder.verification)
    return {
        "id": question["id"],
        "question": question["question"],
        "draft": checked.pop("draft", ""),
        "final_answer": "\n".join(texts),
        "tool_calls": list(calls.values()),
        "evidence": [vars(e) for e in build_evidence(tool_results)],
        "judge_claims": recorder.judge_claims,
        "verification": checked,
        "gemini_calls": recorder.gemini_calls,
        "seconds": round(seconds, 2),
        "exception": exception,
    }


def rate_limited(record: dict) -> bool:
    return any(c["status"] == 429 for c in record["gemini_calls"])


def daily_limit(record: dict) -> bool:
    return any(c["status"] == 429 and "PerDay" in c["error"] for c in record["gemini_calls"])


# --- The whole run ------------------------------------------------------------------


def load_records(raw: Path) -> dict[str, dict]:
    """The last attempt of every question."""
    if not raw.exists():
        return {}
    lines = raw.read_text(encoding="utf-8").splitlines()
    return {r["id"]: r for r in map(json.loads, lines)}


def git_commit() -> str:
    def git(*args):
        return subprocess.run(["git", *args], cwd=EVAL_DIR, capture_output=True, text=True).stdout.strip()

    # Only changes to the app itself matter, not to the evaluation.
    dirty = git("status", "--porcelain", "--", "..", ":!.", ":!../tests")
    return git("rev-parse", "--short", "HEAD") + ("-dirty" if dirty else "")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", nargs="+", metavar="ID", help="run only these questions")
    parser.add_argument("--pause", type=float, default=15, help="seconds between questions")
    add_questions_option(parser)
    args = parser.parse_args()
    if not agent.VERIFY_ANSWERS:
        sys.exit("Set VERIFY_ANSWERS=true: the evaluation compares drafts with final answers.")

    lines = (EVAL_DIR / args.questions).read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines]
    if args.only:
        if unknown := set(args.only) - {q["id"] for q in questions}:
            sys.exit(f"Unknown ids: {', '.join(sorted(unknown))}")
        questions = [q for q in questions if q["id"] in args.only]

    results = results_dir(args.questions)
    results.mkdir(parents=True, exist_ok=True)
    raw = results / "raw.jsonl"
    records = load_records(raw)
    recorder = Recorder()
    recorder.install(results / "verification.jsonl")
    runner = InMemoryRunner(app=agent.adk_app)
    commit = git_commit()
    first = True
    try:
        for question in questions:
            previous = records.get(question["id"])
            if previous and not is_error(previous):
                continue  # done in an earlier run
            attempt = previous["attempt"] if previous else 0
            for _ in range(MAX_ATTEMPTS):
                if not first:
                    await asyncio.sleep(args.pause)
                first = False
                attempt += 1
                record = await ask(runner, recorder, question)
                record |= {
                    "attempt": attempt,
                    "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "commit": commit,
                    "question_hash": hashlib.sha256(json.dumps(question).encode()).hexdigest()[:12],
                }
                with raw.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
                failed = is_error(record)
                print(f"{question['id']}: {'ERROR' if failed else record['verification'].get('action')}"
                      f" ({record['seconds']}s, attempt {attempt},"
                      f" {len(record['gemini_calls'])} Gemini calls)", flush=True)
                if failed and daily_limit(record):
                    raise DailyLimitReached
                if rate_limited(record):
                    print(f"  429: waiting {RATE_LIMIT_WAIT_SECONDS}s", flush=True)
                    await asyncio.sleep(RATE_LIMIT_WAIT_SECONDS)
                if not failed:
                    break
    except DailyLimitReached:
        print("Daily Gemini limit reached. Run this again later to continue.")
    finally:
        await agent.web_search_toolset.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
