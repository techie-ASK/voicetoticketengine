import asyncio
import contextlib
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from .config import Schema, Settings
from .db import Store
from .domain import Language, Problem
from .extraction import extract_ticket
from .worker import run_worker


def process_input(
    initial: dict[str, Any] | Path,
    language: Language,
    settings: Settings,
    schema: Schema,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    if isinstance(initial, Path):
        from .speech import recognize

        source = recognize(initial, language, settings)
    else:
        source = initial
    ticket, evidence, warning = extract_ticket(
        source["english"], schema, settings, original=source["original"]
    )
    if warning:
        source["warnings"].append(warning)
    return source, ticket.model_dump(), evidence


@dataclass
class Job:
    id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "receiving"
    draft_id: str | None = None
    error: dict[str, str] | None = None
    updated: float = field(default_factory=time.monotonic)
    task: asyncio.Task[None] | None = None

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "draft_id": self.draft_id,
            "error": self.error,
        }


class Jobs:
    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store
        self.items: dict[str, Job] = {}
        self.audio_dir = store.directory / "audio"

    def purge(self) -> None:
        self.items = {
            key: job
            for key, job in self.items.items()
            if job.status in {"receiving", "processing", "cancelling"}
            or time.monotonic() - job.updated < 900
        }
        cutoff = time.time() - self.settings.audio_retention_hours * 3600
        for path in self.audio_dir.glob("*.audio"):
            if path.stem in self.items and self.items[path.stem].status in {
                "receiving",
                "processing",
                "cancelling",
            }:
                continue
            with contextlib.suppress(FileNotFoundError):
                if path.stat().st_mtime < cutoff:
                    path.unlink()

    def reserve(self) -> Job:
        if (
            sum(j.status in {"receiving", "processing", "cancelling"} for j in self.items.values())
            >= self.settings.workers
        ):
            raise Problem(
                429, "workers_busy", "All local speech workers are busy. Try again shortly."
            )
        job = Job()
        self.items[job.id] = job
        return job

    def get(self, job_id: str) -> Job:
        if job_id not in self.items:
            raise Problem(404, "job_not_found", "This processing request is no longer available.")
        return self.items[job_id]

    async def run(self, job: Job, source: dict[str, Any] | Path, language: Language) -> None:
        from .domain import Ticket

        job.status = "processing"
        try:
            inputs = (source, language, self.settings, self.store.schema)
            if isinstance(source, dict) and not self.settings.ollama_model:
                transcript, values, evidence = process_input(*inputs)
            else:
                transcript, values, evidence = await run_worker(
                    process_input,
                    inputs,
                    self.settings.process_seconds,
                )
            job.draft_id = self.store.create(transcript, Ticket.model_validate(values), evidence)
            job.status = "completed"
        except asyncio.CancelledError:
            job.status = "cancelled"
        except Problem as error:
            job.status = "failed"
            job.error = {"code": error.code, "message": error.message}
        except Exception:
            job.status = "failed"
            job.error = {
                "code": "processing_failed",
                "message": "This recording could not be processed.",
            }
        finally:
            if isinstance(source, Path) and not self.settings.audio_retention_hours:
                source.unlink(missing_ok=True)
            job.updated = time.monotonic()

    async def cancel(self, job: Job) -> None:
        if job.status == "processing" and job.task is not None:
            job.status = "cancelling"
            job.task.cancel()
            await asyncio.gather(job.task, return_exceptions=True)
            if job.status == "cancelling":
                job.status = "cancelled"
                if not self.settings.audio_retention_hours:
                    (self.audio_dir / f"{job.id}.audio").unlink(missing_ok=True)
