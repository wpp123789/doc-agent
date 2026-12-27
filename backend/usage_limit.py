"""Limits for the public demo: question length, questions per day and questions at the same time."""

import hashlib
import hmac
import ipaddress
import logging
import os
import uuid
from collections.abc import AsyncGenerator
from contextlib import aclosing

import httpx
from ag_ui.core import (
    BaseEvent,
    RunAgentInput,
    RunFinishedEvent,
    RunStartedEvent,
    StateSnapshotEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    UserMessage,
)
from ag_ui_adk import ADKAgent
from fastapi import Request

from settings import Settings

logger = logging.getLogger(__name__)

VISITOR_HEADER = "x-visitor-ip"
COUNTER_TIMEOUT_SECONDS = 10

TEXT_ONLY = "Please ask a question in plain text."
BUSY = "The demo is answering other questions right now. Please try again in a minute."
COUNTER_FAILED = (
    "The demo can't check its usage limit right now, so it can't answer questions. "
    "Please try again later."
)


def hash_visitor(ip: str, salt: str) -> str:
    """A salted hash of the IP address, so the address itself is never stored."""
    address = ipaddress.ip_address(ip.strip())
    if address.version == 6:
        if address.ipv4_mapped:
            address = address.ipv4_mapped
        else:  # one home or phone has a whole /64 network, and can change its address at any time
            address = ipaddress.ip_network((address, 64), strict=False).network_address
    return hmac.new(salt.encode(), str(address).encode(), hashlib.sha256).hexdigest()


async def count_question(visitor: str, settings: Settings) -> str:
    """Count one question in Supabase: "ok", "visitor_limit" or "total_limit".

    The database checks and counts in one step, see sql/002_question_limits.sql. This uses a new
    connection each time: an old one may be closed by the time the next visitor comes.
    """
    key = os.environ["SUPABASE_SECRET_KEY"]
    async with httpx.AsyncClient(timeout=COUNTER_TIMEOUT_SECONDS) as client:
        response = await client.post(
            f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/rpc/count_question",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            json={
                "p_visitor": visitor,
                "p_limit_total": settings.daily_limit_total,
                "p_limit_per_visitor": settings.daily_limit_per_visitor,
            },
        )
    response.raise_for_status()
    result = response.json()
    if result not in ("ok", "visitor_limit", "total_limit"):
        raise ValueError("Unexpected answer from count_question")
    return result


async def visitor_from_request(request: Request, input: RunAgentInput) -> dict:
    """Pass the visitor's IP address to LimitedAgent.run, over any value from the browser.

    Only our Next.js server knows the shared secret, so only it can set this header.
    """
    return {VISITOR_HEADER: request.headers.get(VISITOR_HEADER)}


def _refusal(input: RunAgentInput, message: str) -> list[BaseEvent]:
    """A normal chat answer, because the chat doesn't show HTTP errors to the visitor."""
    ids = {"thread_id": input.thread_id, "run_id": input.run_id}
    message_id = str(uuid.uuid4())
    return [
        RunStartedEvent(**ids),
        # Without this, the message would get the verification badge of the previous answer.
        StateSnapshotEvent(snapshot={"status": "", "verification": None}),
        TextMessageStartEvent(message_id=message_id, role="assistant"),
        TextMessageContentEvent(message_id=message_id, delta=message),
        TextMessageEndEvent(message_id=message_id),
        RunFinishedEvent(**ids),
    ]


class LimitedAgent(ADKAgent):
    """An ADKAgent that checks the limits before it runs. Set `settings` after from_app()."""

    settings: Settings
    _running = 0  # in memory is enough: the app is one process

    async def run(
        self, input: RunAgentInput, *, trusted_guidance: bool = False
    ) -> AsyncGenerator[BaseEvent, None]:
        visitor_ip = (input.state or {}).get(VISITOR_HEADER)
        refusal = self._check_question(input)
        if not refusal and self._running >= self.settings.max_concurrent:
            refusal = BUSY
        if not refusal:
            self._running += 1  # no await since the check, so nobody can get in between
            try:
                refusal = await self._check_daily_limits(visitor_ip)
                if not refusal:
                    async with aclosing(super().run(self._only_question(input))) as events:
                        async for event in events:
                            yield event
                    return
            finally:
                self._running -= 1
        for event in _refusal(input, refusal):
            yield event

    def _check_question(self, input: RunAgentInput) -> str | None:
        question = input.messages[-1] if input.messages else None
        if not isinstance(question, UserMessage) or not isinstance(question.content, str):
            return TEXT_ONLY
        if not question.content.strip():
            return TEXT_ONLY
        length, limit = len(question.content), self.settings.max_question_chars
        if length > limit:
            return f"Your question has {length} characters. The limit is {limit}. Please shorten it."
        return None

    async def _check_daily_limits(self, visitor_ip: str | None) -> str | None:
        settings = self.settings
        if not settings.production:
            return None
        try:
            visitor = hash_visitor(visitor_ip or "", settings.visitor_salt)
            result = await count_question(visitor, settings)
        except Exception as e:  # whatever goes wrong: no count, no answer
            # Only the type: the message could contain the IP address.
            status = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else ""
            logger.error("Could not count a question: %s %s", type(e).__name__, status)
            return COUNTER_FAILED
        if result == "visitor_limit":
            return (
                f"You have reached the limit of {settings.daily_limit_per_visitor} questions per "
                "day. It resets at midnight UTC."
            )
        if result == "total_limit":
            return (
                f"This demo has reached its limit of {settings.daily_limit_total} questions for "
                "today. It resets at midnight UTC."
            )
        return None

    @staticmethod
    def _only_question(input: RunAgentInput) -> RunAgentInput:
        """The last question without the rest, which the browser could fill with anything.

        ag_ui_adk would run every message it hasn't seen, and pass the tools to the model. The
        earlier messages of this chat are in the ADK session already.
        """
        return input.model_copy(
            update={
                "messages": input.messages[-1:],
                "state": {},
                "tools": [],
                "context": [],
                "forwarded_props": None,
                "resume": None,
            }
        )
