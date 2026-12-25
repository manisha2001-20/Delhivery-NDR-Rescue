"""What no request may bring, checked before any handler or database query runs.

- A body over the limit is refused with 413. FastAPI reads a whole body into memory before it validates one field, so
  without this an anonymous client could make the server hold as much as it cares to send.
- A NUL byte in the address is refused with 400: PostgreSQL cannot store or compare one, and the query would end in a 500.
"""
from __future__ import annotations

from starlette.responses import JSONResponse

MAX_BODY = 1024 * 1024  # 20 evaluation messages of 4,000 characters stay below it, even fully \\u-escaped
MAX_WEBHOOK_BODY = 4 * 1024 * 1024  # Meta sends webhooks of up to 3 MB
WEBHOOKS = ("/api/whatsapp/", "/api/voice/", "/api/webhooks/")


class RequestGuard:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if "\0" in scope["path"] or b"%00" in scope.get("query_string", b""):
            return await JSONResponse({"detail": "Invalid character in the address"}, 400)(scope, receive, send)
        limit = MAX_WEBHOOK_BODY if scope["path"].startswith(WEBHOOKS) else MAX_BODY
        too_large = JSONResponse({"detail": "Request body too large"}, 413)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            return await too_large(scope, receive, send)
        chunks, size, more = [], 0, scope["method"] not in ("GET", "HEAD", "OPTIONS")
        while more:  # counted as it arrives: a chunked body declares no length
            part = await receive()
            if part["type"] != "http.request":
                return None  # the client left
            chunks.append(part.get("body", b""))
            size += len(chunks[-1])
            if size > limit:
                return await too_large(scope, receive, send)
            more = part.get("more_body", False)
        body = {"type": "http.request", "body": b"".join(chunks), "more_body": False}

        async def replay():
            nonlocal body
            if body is not None:
                out, body = body, None
                return out
            return await receive()
        return await self.app(scope, replay, send)
