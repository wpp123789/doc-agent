"""Rejects requests without the shared secret, and bodies that are too large."""

import hmac

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# /upload is called by the browser, which can't have the secret. It is off unless ENABLE_UPLOAD=true.
OPEN_PATHS = {"/health", "/upload"}
MAX_BODY_BYTES = 1024 * 1024  # a chat request with its history
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
FORM_OVERHEAD_BYTES = 64 * 1024  # the multipart form around an uploaded file


class BackendGuard:
    """ASGI middleware. It runs before the body is read, so a stranger can't fill the memory.

    Every path needs the secret unless it is in OPEN_PATHS. ag_ui_adk also adds paths of its own,
    such as /agents/state, which returns chat histories.
    """

    def __init__(self, app: ASGIApp, secret: str) -> None:
        self.app = app
        self.secret = secret  # empty only in development, see settings.py

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        if scope["path"] not in OPEN_PATHS and self.secret:
            expected = f"Bearer {self.secret}".encode()
            if not hmac.compare_digest(headers.get("authorization", "").encode(), expected):
                await JSONResponse({"detail": "Unauthorized"}, 401)(scope, receive, send)
                return

        limit, error = MAX_BODY_BYTES, "The request is too large."
        if scope["path"] == "/upload":
            limit = MAX_UPLOAD_BYTES + FORM_OVERHEAD_BYTES
            error = f"The file is larger than {MAX_UPLOAD_BYTES // 1024**2} MB."
        length = headers.get("content-length", "")
        if length.isdecimal() and int(length) > limit:
            response = JSONResponse({"detail": error}, 413)
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:  # a chunked body has no content-length
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, error)
            return message

        await self.app(scope, limited_receive, send)
