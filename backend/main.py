import asyncio
import contextlib
import hmac
import logging
import re
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StringConstraints
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import Settings
from .db import Store
from .domain import DEMO, DraftEdit, Language, Problem, SpokenText
from .integrations import Integrations
from .jobs import Jobs

LOOPBACK = ("127.0.0.1", "localhost", "[::1]")
ORIGIN = re.compile(r"http://(?:127\.0\.0\.1|localhost|\[::1\]):(?:5173|8000|8080)")
Identifier = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
RouteId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{32}$")]
LOGGER = logging.getLogger("voicetoticket")


class PreviewRequest(BaseModel, extra="forbid"):
    destination: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]


class Confirmation(BaseModel, extra="forbid"):
    confirmation: Identifier


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message}},
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


class LocalBoundary:
    def __init__(self, app: ASGIApp, settings: Settings):
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        headers = request.headers
        if not request.url.path.startswith("/api/"):
            await self.app(scope, receive, send)
            return
        if (origin := headers.get("origin")) is not None and not ORIGIN.fullmatch(origin):
            await error_response(403, "origin_denied", "This request origin is unavailable.")(
                scope, receive, send
            )
            return
        if headers.get("sec-fetch-site") == "cross-site":
            await error_response(403, "origin_denied", "Cross-site access is disabled.")(
                scope, receive, send
            )
            return
        local_token = self.settings.api_token
        if local_token and not hmac.compare_digest(
            headers.get("authorization", "").encode(),
            f"Bearer {local_token.get_secret_value()}".encode(),
        ):
            await error_response(
                401, "authentication_required", "Enter the local API access token."
            )(scope, receive, send)
            return
        if request.method not in {"GET", "HEAD", "OPTIONS"} and headers.get("x-vtt-client") != "1":
            await error_response(
                403, "client_header_required", "Supply the local API client header."
            )(scope, receive, send)
            return
        limit = self.settings.max_upload_bytes if request.url.path == "/api/audio" else 256 * 1024
        length = headers.get("content-length")
        if length is not None and (
            not length.isdecimal() or len(length) > 12 or int(length) > limit
        ):
            await error_response(413, "request_size", "This request exceeds the size limit.")(
                scope, receive, send
            )
            return
        total = 0

        async def bounded_receive() -> Any:
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > limit:
                raise HTTPException(413, "This request exceeds the size limit.")
            return message

        async def private_send(message: Any) -> None:
            if message["type"] == "http.response.start":
                message["headers"].extend(
                    [
                        (b"cache-control", b"no-store"),
                        (b"x-content-type-options", b"nosniff"),
                        (b"referrer-policy", b"no-referrer"),
                    ]
                )
            await send(message)

        await self.app(scope, bounded_receive, private_send)


@contextlib.contextmanager
def exclusive_instance(directory: Path):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / ".instance").open("a+b") as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    schema = settings.ticket_schema()
    store = Store(settings.data_dir, schema)
    jobs = Jobs(settings, store)
    integrations = Integrations(settings, store)

    async def sweep() -> None:
        while True:
            await asyncio.sleep(60)
            try:
                jobs.purge()
                await asyncio.to_thread(store.purge, settings.draft_retention_days)
            except (OSError, RuntimeError):
                LOGGER.warning("Local retention sweep could not finish")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        with exclusive_instance(settings.data_dir):
            store.initialize()
            jobs.audio_dir.mkdir(exist_ok=True, mode=0o700)
            jobs.purge()
            store.purge(settings.draft_retention_days)
            cleanup = asyncio.create_task(sweep())
            try:
                yield
            finally:
                cleanup.cancel()
                await asyncio.gather(cleanup, return_exceptions=True)
                await asyncio.gather(
                    *(jobs.cancel(job) for job in tuple(jobs.items.values())),
                    return_exceptions=True,
                )
                await asyncio.gather(*tuple(integrations.tasks), return_exceptions=True)

    app = FastAPI(
        title="VoiceToTicketEngine",
        version="0.1.0rc1",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    app.add_middleware(LocalBoundary, settings=settings)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(LOOPBACK))

    @app.exception_handler(Problem)
    async def handle_problem(_request: Request, error: Problem) -> JSONResponse:
        return error_response(error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_request: Request, error: RequestValidationError) -> JSONResponse:
        locations = [
            ".".join(str(part) for part in issue["loc"])
            for issue in error.errors()
            if issue.get("type") != "extra_forbidden"
        ]
        message = (
            "Check the request fields."
            if not locations
            else ("Check the format, length or value of " + ", ".join(locations[:5]) + ".")
        )
        return error_response(422, "validation_error", message)

    @app.exception_handler(HTTPException)
    async def handle_http(_request: Request, error: HTTPException) -> JSONResponse:
        return error_response(error.status_code, "http_error", str(error.detail))

    @app.exception_handler(Exception)
    async def handle_unexpected(_request: Request, _error: Exception) -> JSONResponse:
        LOGGER.error("A local API request failed")
        return error_response(500, "local_error", "The local API could not finish the request.")

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready() -> dict[str, str]:
        with store.connect() as connection:
            connection.execute("SELECT 1 FROM drafts LIMIT 1")
        return {"status": "ready"}

    @app.get("/api/settings")
    async def public_settings() -> dict[str, Any]:
        model_id = (
            settings.model
            if settings.model in {"tiny", "base", "small", "medium", "large-v2", "large-v3"}
            else "Custom local model"
        )
        return {
            "model": model_id,
            "device": settings.device,
            "compute_type": settings.compute_type,
            "max_upload_bytes": settings.max_upload_bytes,
            "max_audio_seconds": settings.max_audio_seconds,
            "draft_retention_days": settings.draft_retention_days,
            "audio_retention_hours": settings.audio_retention_hours,
            "optional_extraction": bool(settings.ollama_model),
            "external_enabled": settings.external_enabled,
            "destinations": integrations.public(),
            "schema": schema.model_dump(),
        }

    @app.post("/api/demo", status_code=201)
    async def demo() -> dict[str, Any]:
        from .domain import extract

        source = {**DEMO.model_dump(), "kind": "demo", "warnings": []}
        ticket, evidence = extract(DEMO.english, schema)
        return store.get(store.create(source, ticket, evidence))

    @app.post("/api/text", status_code=202)
    async def from_text(source: SpokenText) -> dict[str, Any]:
        if not (source.english and source.original):
            raise Problem(422, "empty_transcript", "Provide the source and English text.")
        job = jobs.reserve()
        job.status = "processing"
        job.task = asyncio.create_task(
            jobs.run(
                job,
                {**source.model_dump(), "kind": "text", "warnings": []},
                source.language,
            )
        )
        return job.public()

    @app.post("/api/audio", status_code=202)
    async def upload(request: Request, language: Language = "auto") -> dict[str, Any]:
        media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if not media.startswith("audio/") and media not in {
            "application/octet-stream",
            "video/webm",
            "video/mp4",
        }:
            raise Problem(415, "audio_media_type", "Choose a supported audio recording.")
        job = jobs.reserve()
        path = jobs.audio_dir / f"{job.id}.audio"
        size = 0
        try:
            async with asyncio.timeout(25):
                with path.open("xb") as output:
                    async for chunk in request.stream():
                        size += len(chunk)
                        output.write(chunk)
            if not size:
                raise Problem(422, "empty_audio", "Choose a recording with audio.")
        except BaseException as error:
            path.unlink(missing_ok=True)
            jobs.items.pop(job.id, None)
            if isinstance(error, TimeoutError):
                raise Problem(408, "upload_timeout", "The audio upload timed out.") from error
            raise
        job.status = "processing"
        job.task = asyncio.create_task(jobs.run(job, path, language))
        return job.public()

    @app.get("/api/jobs/{job_id}")
    async def job_status(job_id: RouteId) -> dict[str, Any]:
        return jobs.get(job_id).public()

    @app.delete("/api/jobs/{job_id}")
    async def cancel_job(job_id: RouteId) -> dict[str, Any]:
        job = jobs.get(job_id)
        await jobs.cancel(job)
        return job.public()

    @app.get("/api/drafts")
    def history(before: float | None = None) -> list[dict[str, Any]]:
        return store.history(before if before is not None else time.time() + 1)

    @app.get("/api/unresolved-receipts")
    def unresolved_receipts() -> list[dict[str, Any]]:
        return store.unresolved_receipts()

    @app.delete("/api/unresolved-receipts/{receipt_id}", status_code=204)
    def delete_receipt(receipt_id: RouteId) -> Response:
        store.delete_receipt(receipt_id)
        return Response(status_code=204)

    @app.get("/api/drafts/{draft_id}")
    def draft(draft_id: RouteId) -> dict[str, Any]:
        return store.get(draft_id)

    @app.put("/api/drafts/{draft_id}")
    def edit(draft_id: RouteId, request: DraftEdit) -> dict[str, Any]:
        return store.edit(draft_id, request.version, request.ticket)

    @app.delete("/api/drafts/{draft_id}", status_code=204)
    def delete(draft_id: RouteId) -> Response:
        store.delete(draft_id)
        return Response(status_code=204)

    @app.get("/api/drafts/{draft_id}/export")
    def export(draft_id: RouteId) -> JSONResponse:
        current = store.get(draft_id)
        return JSONResponse(
            current["ticket"],
            headers={
                "Content-Disposition": f'attachment; filename="ticket-{draft_id}.json"',
            },
        )

    @app.post("/api/drafts/{draft_id}/preview", status_code=201)
    def preview(draft_id: RouteId, request: PreviewRequest) -> dict[str, Any]:
        return integrations.preview(draft_id, request.destination)

    @app.post("/api/drafts/{draft_id}/submit", status_code=202)
    async def submit(draft_id: RouteId, request: Confirmation) -> dict[str, str | bool]:
        return await integrations.submit(draft_id, request.confirmation)

    return app


app = create_app()
