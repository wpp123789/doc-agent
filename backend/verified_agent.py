"""An ADK agent that verifies its answer, shows its status and limits the time and searches."""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions
from google.adk.models import FallbackModel
from google.adk.utils.context_utils import Aclosing
from google.genai import types
from google.genai.errors import APIError
from pydantic import PrivateAttr

from citations import build_evidence
from search_limit import SearchLimiter
from verification import VerifierError, verify

logger = logging.getLogger(__name__)

# For the whole question: all model calls, tools and the verification together.
TURN_TIMEOUT_SECONDS = 55

BUSY_MESSAGE = "The AI service is busy right now. Please try again in a moment."
ERROR_MESSAGE = "Sorry, something went wrong. Please check the backend log."

TOOL_STATUS = {
    "search_documents": "Searching documents...",
    "web_search": "Searching the web...",
    "get_current_time": "Checking the time...",
}


def _text(event: Event) -> str:
    """The visible text of an event, without the model's thoughts."""
    parts = (event.content and event.content.parts) or []
    return "".join(p.text for p in parts if p.text and not p.thought)


class VerifiedAgent(LlmAgent):
    """An LlmAgent whose draft answer is checked before anyone sees it.

    It wraps the normal ADK loop. This can't be done in an after_model_callback,
    because a callback can't send the "Verifying answer..." status first.
    """

    verify_answers: bool = True
    _limiter: SearchLimiter = PrivateAttr(default_factory=SearchLimiter)

    def model_post_init(self, context) -> None:
        super().model_post_init(context)
        self.before_tool_callback = self._limiter.before_tool
        self.after_tool_callback = self._limiter.after_tool

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        deadline = time.monotonic() + TURN_TIMEOUT_SECONDS
        question = _text(Event(author="user", content=ctx.user_content))
        tool_results = []  # (tool name, response) pairs of this turn: the evidence
        pending = {}  # tool calls without a result yet: {call id: tool name}
        answered = streaming = False
        message = ERROR_MESSAGE
        self._limiter.start_turn(ctx.invocation_id)

        # The status and the verification result reach the UI as AG-UI shared state.
        yield self._event(ctx, status="Thinking...", verification=None)
        try:
            async with Aclosing(super()._run_async_impl(ctx)) as events:
                while True:
                    try:
                        # Wait for the next event, but never longer than the deadline.
                        event = await asyncio.wait_for(
                            anext(events), deadline - time.monotonic()
                        )
                    except StopAsyncIteration:
                        break

                    if event.partial:  # a piece of streamed text
                        if not self.verify_answers:
                            streaming = streaming or bool(_text(event))
                            yield event
                        continue

                    for call in event.get_function_calls():
                        pending[call.id] = call.name
                    for response in event.get_function_responses():
                        pending.pop(response.id, None)
                        tool_results.append((response.name, response.response))

                    if event.get_function_calls():
                        labels = {TOOL_STATUS.get(name, "Working...") for name in pending.values()}
                        event.actions.state_delta["status"] = " ".join(sorted(labels))
                        if self.verify_answers:  # hide text like "Let me look that up"
                            event.content.parts = [
                                p for p in event.content.parts if p.thought or not p.text
                            ]
                    elif event.get_function_responses():
                        event.actions.state_delta["status"] = "Writing answer..."
                    elif draft := _text(event):
                        if self.verify_answers:
                            yield self._event(ctx, status="Verifying answer...")
                            tools = [name for name, _ in tool_results]
                            result = await asyncio.wait_for(
                                verify(question, draft, build_evidence(tool_results), tools),
                                deadline - time.monotonic(),
                            )
                            event.content = types.ModelContent(result.answer)
                            event.actions.state_delta["verification"] = result.summary()
                        event.actions.state_delta["status"] = ""
                        answered = True
                    yield event
        except (APIError, TimeoutError, VerifierError) as e:
            logger.exception("No answer: the model or the verifier failed")
            # Other API errors, like a wrong key, won't go away by trying again.
            if not isinstance(e, APIError) or e.code in FallbackModel.DEFAULT_STATUS_CODES:
                message = BUSY_MESSAGE
        except Exception:
            logger.exception("No answer: unexpected error")
        finally:
            self._limiter.end_turn(ctx.invocation_id)

        if not answered:
            # Close open tool calls: Gemini rejects a history with a call but no result.
            if pending:
                yield self._event(
                    ctx,
                    parts=[
                        types.Part(
                            function_response=types.FunctionResponse(
                                id=call_id, name=name, response={"status": "error",
                                                                 "error_message": "Cancelled."}
                            )
                        )
                        for call_id, name in pending.items()
                    ],
                )
            if streaming:  # add the message to the text that is already on screen
                message = f"\n\n{message}"
                partial = self._event(ctx, parts=[types.Part(text=message)])
                partial.partial = True
                yield partial
            yield self._event(ctx, parts=[types.Part(text=message)], status="")

    def _event(
        self, ctx: InvocationContext, parts: list[types.Part] | None = None, **state
    ) -> Event:
        """An event of our own: message parts and/or changes to the shared state."""
        return Event(
            invocation_id=ctx.invocation_id,
            author=self.name,
            branch=ctx.branch,
            content=types.ModelContent(parts) if parts else None,
            actions=EventActions(state_delta=state),
        )
