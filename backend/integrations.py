import asyncio
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import time
from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Literal
from urllib.parse import SplitResult, urlsplit, urlunsplit
from uuid import uuid4

from pydantic import BaseModel, Field, TypeAdapter, model_validator

from .config import FIELDS, Settings
from .db import Store, dump
from .domain import Problem, Ticket, clarifications, normalize
from .worker import run_worker


class Destination(BaseModel, extra="forbid"):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    kind: Literal["jira", "servicenow", "rest"]
    label: str = Field(min_length=1, max_length=80)
    url: str = Field(max_length=500)
    auth: Literal["bearer", "basic", "none"] = "bearer"
    credential_env: str | None = Field(None, pattern=r"^VTT_CREDENTIAL_[A-Z0-9_]+$")
    username: str | None = Field(None, max_length=254, pattern=r"^[^:\r\n]+$")
    project: str | None = Field(None, pattern=r"^[A-Z][A-Z0-9_]{0,29}$")
    issue_type: str | None = Field(None, pattern=r"^\d{1,20}$")
    table: str = Field("incident", pattern=r"^[a-z][a-z0-9_]{0,63}$")
    field_map: dict[str, str] = Field(default_factory=dict)
    reference_path: str = Field("id", pattern=r"^[a-zA-Z_]\w*(\.[a-zA-Z_]\w*){0,4}$")

    @model_validator(mode="after")
    def check_fields(self) -> "Destination":
        if self.id == "mock" or (self.auth != "none" and not self.credential_env):
            raise ValueError("Use a nonreserved integration ID and a backend credential variable")
        if self.auth == "basic" and not self.username:
            raise ValueError("Basic authentication needs a username")
        if self.kind == "jira" and not (self.project and self.issue_type):
            raise ValueError("Jira requires a project key and issue type ID")
        reserved = (
            {"project", "issuetype", "summary", "description"}
            if self.kind == "jira"
            else ({"short_description", "description"} if self.kind == "servicenow" else set())
        )
        targets = list(self.field_map.values())
        if (
            set(self.field_map) - set(FIELDS)
            or reserved.intersection(targets)
            or len(targets) != len(set(targets))
            or any(not re.fullmatch(r"[A-Za-z_]\w{0,63}", name) for name in targets)
        ):
            raise ValueError("Invalid or duplicate destination field mapping")
        return self

    def endpoint(self, allowlist: set[str]) -> str:
        parsed = safe_url(self.url, allowlist)
        if self.kind != "rest" and parsed.path not in ("", "/"):
            raise ValueError("Set an instance origin for Jira or ServiceNow")
        path = {
            "jira": "/rest/api/3/issue",
            "servicenow": f"/api/now/table/{self.table}",
            "rest": parsed.path or "/",
        }[self.kind]
        return urlunsplit(("https", parsed.netloc, path, "", ""))

    def payload(self, ticket: Ticket) -> dict[str, Any]:
        fields = ticket.model_dump(exclude_none=True)
        mapped = {target: fields[key] for key, target in self.field_map.items() if key in fields}
        if self.kind == "jira":
            description = adf(ticket.description or "")
            if "environment" in mapped:
                mapped["environment"] = adf(mapped["environment"])
            return {
                "fields": {
                    "project": {"key": self.project},
                    "issuetype": {"id": self.issue_type},
                    "summary": ticket.summary,
                    "description": description,
                    **mapped,
                }
            }
        if self.kind == "servicenow":
            return {
                "short_description": ticket.summary,
                "description": ticket.description,
                **mapped,
            }
        return mapped if self.field_map else fields


def adf(value: str) -> dict[str, Any]:
    return {
        "version": 1,
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": line}] if line else []}
            for line in value.split("\n")
        ],
    }


def safe_url(value: str, allowlist: set[str]) -> SplitResult:
    if (
        not value.isascii()
        or any(ord(char) <= 32 or ord(char) == 127 for char in value)
        or "\\" in value
    ):
        raise ValueError("Destination URLs must use normalized ASCII HTTPS")
    parsed = urlsplit(value)
    host = parsed.hostname
    if (
        parsed.scheme != "https"
        or not host
        or host not in allowlist
        or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?",
            host,
        )
        or parsed.netloc.lower() not in (host, f"{host}:443")
        or parsed.query
        or parsed.fragment
        or value.endswith(("?", "#"))
        or parsed.path.startswith("//")
    ):
        raise ValueError("Destination must be an explicitly allowlisted HTTPS hostname on port 443")
    return parsed


def public_ip(host: str) -> str:
    addresses = sorted(
        {
            str(row[4][0])
            for row in socket.getaddrinfo(
                host,
                443,
                family=socket.AF_INET,
                type=socket.SOCK_STREAM,
            )
        }
    )
    if not addresses or not all(
        (address := ipaddress.ip_address(value)).is_global
        and not address.is_multicast
        and not address.is_reserved
        for value in addresses
    ):
        raise ValueError("Destination DNS returned a nonpublic address")
    return addresses[0]


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, address: str):
        super().__init__(host, port=443, timeout=6)
        self.address = address

    def connect(self) -> None:
        raw = socket.create_connection((self.address, 443), timeout=self.timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


@dataclass(frozen=True)
class Outcome:
    status: str
    reference: str | None = None


def deliver(adapter: Destination, url: str, payload: dict[str, Any], identifier: str) -> Outcome:
    import base64

    endpoint = urlsplit(url)
    host = endpoint.hostname
    if host is None:
        return Outcome("rejected")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if adapter.kind == "rest":
        headers["Idempotency-Key"] = identifier
    if adapter.auth != "none":
        credential = os.environ.get(adapter.credential_env or "")
        if not credential or not credential.isascii() or any(ord(c) < 32 for c in credential):
            return Outcome("rejected")
        if adapter.auth == "basic":
            encoded = base64.b64encode(f"{adapter.username}:{credential}".encode()).decode("ascii")
            headers["Authorization"] = f"Basic {encoded}"
        else:
            headers["Authorization"] = f"Bearer {credential}"
    try:
        address = public_ip(host)
    except (ValueError, OSError):
        return Outcome("rejected")
    connection = PinnedHTTPS(host, address)
    try:
        connection.request("POST", endpoint.path, body=dump(payload).encode(), headers=headers)
        response = connection.getresponse()
        if response.status in {400, 401, 403, 404, 413, 415, 422, 429}:
            return Outcome("rejected")
        if response.status not in {200, 201}:
            return Outcome("unknown")
        raw = response.read(65537)
        if len(raw) > 65536:
            return Outcome("unknown")
        value = json.loads(raw)
        path = {"jira": "key", "servicenow": "result.number", "rest": adapter.reference_path}[
            adapter.kind
        ]
        for key in path.split("."):
            if not isinstance(value, dict):
                return Outcome("unknown")
            value = value.get(key)
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}", value):
            return Outcome("sent", value)
        if type(value) is int and 0 <= value < 10**18:
            return Outcome("sent", str(value))
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return Outcome("unknown")


class Integrations:
    def __init__(self, settings: Settings, store: Store):
        self.store = store
        self.destinations: dict[str, tuple[Destination, str]] = {}
        self.tasks: set[asyncio.Task[None]] = set()
        if settings.external_enabled and settings.integrations_file:
            configured = TypeAdapter(list[Destination]).validate_json(
                settings.integrations_file.read_bytes(),
            )
            for destination in configured:
                if destination.id in self.destinations:
                    raise ValueError("Integration IDs must be unique")
                self.destinations[destination.id] = (
                    destination,
                    destination.endpoint(settings.allowlist),
                )

    def public(self) -> list[dict[str, str]]:
        return [{"id": "mock", "label": "Local mock", "kind": "mock"}] + [
            {"id": d.id, "label": d.label, "kind": d.kind} for d, _ in self.destinations.values()
        ]

    def payload(self, destination: str, ticket: Ticket) -> tuple[str, dict[str, Any]]:
        if destination == "mock":
            return "local mock", ticket.model_dump()
        if destination not in self.destinations:
            raise Problem(404, "destination_unavailable", "This destination is unavailable.")
        adapter, url = self.destinations[destination]
        return url, adapter.payload(ticket)

    def preview(self, draft_id: str, destination: str) -> dict[str, Any]:
        with self.store.connect(write=True) as conn:
            row = self.store.row(conn, draft_id)
            ticket = normalize(Ticket.model_validate_json(row["ticket"]), self.store.schema)
            if clarifications(ticket, self.store.schema):
                raise Problem(
                    422, "missing_fields", "Complete the required fields before confirming."
                )
            url, payload = self.payload(destination, ticket)
            confirmation = uuid4().hex
            conn.execute(
                "DELETE FROM previews WHERE draft_id=? AND destination=?", (draft_id, destination)
            )
            conn.execute(
                "INSERT INTO previews VALUES (?,?,?,?,?,?)",
                (
                    confirmation,
                    draft_id,
                    row["version"],
                    destination,
                    sha256(dump([url, payload]).encode()).hexdigest(),
                    time.time(),
                ),
            )
        return {"confirmation": confirmation, "destination": url, "payload": payload}

    async def submit(self, draft_id: str, confirmation: str) -> dict[str, str | bool]:
        with self.store.connect(write=True) as conn:
            row = self.store.row(conn, draft_id)
            preview = conn.execute(
                "SELECT * FROM previews WHERE id=? AND draft_id=? AND updated>=?",
                (confirmation, draft_id, time.time() - 900),
            ).fetchone()
            if preview is None or row["version"] != preview["version"]:
                raise Problem(
                    409, "confirmation_expired", "Review a fresh payload before submitting."
                )
            destination = preview["destination"]
            ticket = normalize(Ticket.model_validate_json(row["ticket"]), self.store.schema)
            url, payload = self.payload(destination, ticket)
            fingerprint = sha256(dump([url, payload]).encode()).hexdigest()
            if fingerprint != preview["fingerprint"]:
                raise Problem(409, "confirmation_changed", "The destination or payload changed.")
            previous = conn.execute(
                "SELECT id,status,fingerprint FROM submissions WHERE draft_id=? AND destination=? "
                "AND status IN ('pending','sent','unknown') LIMIT 1",
                (draft_id, destination),
            ).fetchone()
            conn.execute("DELETE FROM previews WHERE id=?", (confirmation,))
            if previous:
                if previous["fingerprint"] != fingerprint:
                    raise Problem(
                        409,
                        "submission_payload_conflict",
                        "An earlier version was already submitted or may have been received. "
                        "Your changes have not been sent. Check the submission history.",
                    )
                return {"id": previous["id"], "status": previous["status"], "reused": True}
            if destination != "mock" and len(self.tasks) >= 4:
                raise Problem(429, "submission_busy", "The connector is busy. Try again shortly.")
            identifier = uuid4().hex
            status = "sent" if destination == "mock" else "pending"
            reference = f"MOCK-{identifier[:8].upper()}" if destination == "mock" else None
            conn.execute(
                "INSERT INTO submissions VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(draft_id,destination,fingerprint) DO UPDATE "
                "SET id=excluded.id,status=excluded.status,reference=excluded.reference,updated=excluded.updated",
                (identifier, draft_id, destination, fingerprint, status, reference, time.time()),
            )
        if destination != "mock":
            adapter, _ = self.destinations[destination]
            task = asyncio.create_task(self.deliver(identifier, adapter, url, payload))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        return {"id": identifier, "status": status}

    async def deliver(
        self, identifier: str, adapter: Destination, url: str, payload: dict[str, Any]
    ) -> None:
        result = Outcome("unknown")
        try:
            result = await run_worker(deliver, (adapter, url, payload, identifier), 18)
        except Problem:
            pass
        finally:
            with self.store.connect(write=True) as conn:
                conn.execute(
                    "UPDATE submissions SET status=?,reference=?,updated=? WHERE id=?",
                    (result.status, result.reference, time.time(), identifier),
                )
