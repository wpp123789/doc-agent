"""The Gemini models, with retries and a fallback. Used by the agent and the verifier."""

from collections.abc import AsyncGenerator

import httpx
from google.adk.models import FallbackModel
from google.adk.models.google_llm import Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from google.genai.errors import ServerError

PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODEL = "gemini-3.1-flash-lite"

# These limit one model call. TURN_TIMEOUT_SECONDS in verified_agent.py limits the whole answer.
ATTEMPT_TIMEOUT_SECONDS = 20
PRIMARY_ATTEMPTS = 2
FALLBACK_ATTEMPTS = 1


class GeminiWithTimeout(Gemini):
    """Gemini that reports a timeout as HTTP 504.

    FallbackModel only moves on for errors with a status code, and a timeout has none.
    """

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        try:
            async for response in super().generate_content_async(llm_request, stream):
                yield response
        except (TimeoutError, httpx.TimeoutException, httpx.ConnectError) as e:
            message = f"{self.model} did not respond: {type(e).__name__}"
            raise ServerError(504, {"error": {"message": message, "status": "TIMEOUT"}}) from e


def _gemini(name: str, attempts: int) -> Gemini:
    return GeminiWithTimeout(
        model=name,
        # Built into google-genai: retries 429, 5xx and timeouts, with backoff and jitter.
        retry_options=types.HttpRetryOptions(
            attempts=attempts, initial_delay=1, max_delay=4, jitter=1
        ),
        client_kwargs={
            "http_options": types.HttpOptions(timeout=ATTEMPT_TIMEOUT_SECONDS * 1000)
        },
    )


reliable_model = FallbackModel(
    models=[
        _gemini(PRIMARY_MODEL, PRIMARY_ATTEMPTS),
        _gemini(FALLBACK_MODEL, FALLBACK_ATTEMPTS),
    ]
)
