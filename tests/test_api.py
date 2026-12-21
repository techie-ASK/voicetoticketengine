import json
import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.db import MIGRATIONS
from backend.integrations import Outcome
from backend.main import create_app

HEADERS = {"X-VTT-Client": "1"}


def client(tmp_path: Path, **options) -> TestClient:
    config = Settings(_env_file=None, data_dir=tmp_path, **options)
    return TestClient(create_app(config), base_url="http://127.0.0.1", headers=HEADERS)


def test_health_openapi_and_browser_boundary(tmp_path):
    with client(tmp_path) as api:
        assert api.get("/health/live").json() == {"status": "ok"}
        assert api.get("/health/ready").json() == {"status": "ready"}
        assert "/api/audio" in api.get("/openapi.json").json()["paths"]
        assert api.get("/api/settings").headers["Cache-Control"] == "no-store"
        assert (
            api.get("/api/settings", headers={"Origin": "https://example.test"}).status_code == 403
        )
        assert api.get("/api/settings", headers={"Host": "example.test"}).status_code == 400
        assert api.post("/api/demo", headers={"X-VTT-Client": ""}).status_code == 403
        assert api.post("/api/text", json={"original": "abc"}).status_code == 422


def test_token_and_disabled_destinations(tmp_path):
    with client(tmp_path, api_token="example-local-test-token-0123456789") as api:
        assert api.get("/api/settings").status_code == 401
        options = api.get(
            "/api/settings",
            headers={
                "Authorization": "Bearer example-local-test-token-0123456789",
            },
        ).json()
        assert [destination["id"] for destination in options["destinations"]] == ["mock"]


def test_demo_edit_preview_deduplicate_and_delete(tmp_path):
    with client(tmp_path) as api:
        response = api.post("/api/demo")
        assert response.status_code == 201
        draft = response.json()
        path = f"/api/drafts/{draft['id']}"
        draft["ticket"].update({"impact": "High", "urgency": "Medium", "priority": "P4"})
        update = api.put(path, json={"version": 1, "ticket": draft["ticket"]}).json()
        assert update["ticket"]["priority"] == "P2"
        assert api.put(path, json={"version": 1, "ticket": draft["ticket"]}).status_code == 409
        assert api.get(path + "/export").json() == update["ticket"]
        confirmation = api.post(path + "/preview", json={"destination": "mock"}).json()
        assert confirmation["payload"] == update["ticket"]
        assert (
            api.post(
                path + "/submit", json={"confirmation": confirmation["confirmation"]}
            ).status_code
            == 202
        )
        assert (
            api.post(
                path + "/submit", json={"confirmation": confirmation["confirmation"]}
            ).status_code
            == 409
        )
        previous = api.get(path).json()["submissions"][0]
        assert previous["reference"].startswith("MOCK-")
        repeat = api.post(path + "/preview", json={"destination": "mock"}).json()
        same = api.post(path + "/submit", json={"confirmation": repeat["confirmation"]})
        assert same.status_code == 202
        assert same.json()["reused"] is True
        changed = api.get(path).json()
        changed["ticket"]["summary"] = "Reviewed again"
        assert (
            api.put(
                path, json={"version": changed["version"], "ticket": changed["ticket"]}
            ).status_code
            == 200
        )
        confirmation = api.post(path + "/preview", json={"destination": "mock"}).json()
        conflict = api.post(path + "/submit", json={"confirmation": confirmation["confirmation"]})
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "submission_payload_conflict"
        assert api.get(path).json()["submissions"] == [previous]
    with client(tmp_path) as reopened:
        assert reopened.get(path).json()["ticket"]["summary"] == "Reviewed again"
        assert reopened.delete(path).status_code == 204
        assert reopened.get(path).status_code == 404
        assert reopened.get("/api/drafts").json() == []


def test_stale_preview_and_missing_info(tmp_path):
    with client(tmp_path) as api:
        draft = api.post("/api/demo").json()
        path = f"/api/drafts/{draft['id']}"
        preview = api.post(path + "/preview", json={"destination": "mock"}).json()
        draft["ticket"]["application"] = None
        assert (
            api.put(path, json={"version": draft["version"], "ticket": draft["ticket"]}).status_code
            == 200
        )
        assert (
            api.post(path + "/submit", json={"confirmation": preview["confirmation"]}).status_code
            == 409
        )
        assert api.post(path + "/preview", json={"destination": "mock"}).status_code == 422


def test_audio_limits_job_and_cleanup(tmp_path):
    with client(tmp_path, max_upload_bytes=16384) as api:
        headers = {"Content-Type": "audio/wav"}
        assert api.post("/api/audio", headers=headers, content=b"x" * 16385).status_code == 413
        assert (
            api.post(
                "/api/audio", content=b"test", headers={"Content-Type": "text/plain"}
            ).status_code
            == 415
        )
        accepted = api.post("/api/audio", headers=headers, content=b"invalid file")
        assert accepted.status_code == 202
        key = accepted.json()["id"]
        assert api.post("/api/audio", headers=headers, content=b"second file").status_code == 429
        stop = time.monotonic() + 15
        job = {}
        while time.monotonic() < stop:
            job = api.get(f"/api/jobs/{key}").json()
            if job["status"] == "failed":
                break
            time.sleep(0.05)
        assert job["error"]["code"] == "invalid_audio"
        assert list((tmp_path / "audio").iterdir()) == []


def test_cancel_cleans_audio(tmp_path):
    with client(tmp_path) as api:
        accepted = api.post("/api/audio", content=b"data", headers={"Content-Type": "audio/wav"})
        key = accepted.json()["id"]
        result = api.delete(f"/api/jobs/{key}").json()
        assert result["status"] in {"cancelled", "failed"}
        assert list((tmp_path / "audio").iterdir()) == []


def test_ambiguous_submission_is_durable_and_never_resent(tmp_path, monkeypatch):
    attempts = []

    async def ambiguous(_delivery, inputs, _deadline):
        attempts.append(inputs[2])
        return Outcome("unknown")

    destinations = tmp_path / "integrations.json"
    destinations.write_text(
        json.dumps(
            [
                {
                    "id": "sandbox",
                    "kind": "rest",
                    "label": "Test destination",
                    "auth": "none",
                    "url": "https://tickets.example.org/api",
                }
            ]
        ),
        encoding="utf-8",
    )
    config = {
        "external_enabled": True,
        "allowed_hosts": "tickets.example.org",
        "integrations_file": destinations,
    }
    monkeypatch.setattr("backend.integrations.run_worker", ambiguous)
    with client(tmp_path, **config) as api:
        draft = api.post("/api/demo").json()
        path = f"/api/drafts/{draft['id']}"
        preview = api.post(path + "/preview", json={"destination": "sandbox"}).json()
        first = api.post(path + "/submit", json={"confirmation": preview["confirmation"]}).json()
        assert first["status"] == "pending"
    with client(tmp_path, **config) as api:
        assert api.get(path).json()["submissions"][0]["status"] == "unknown"
        preview = api.post(path + "/preview", json={"destination": "sandbox"}).json()
        second = api.post(path + "/submit", json={"confirmation": preview["confirmation"]}).json()
        assert second == {"id": first["id"], "status": "unknown", "reused": True}
        assert attempts == [preview["payload"]]


def test_expiry_keeps_only_unresolved_receipt_after_migrating(tmp_path):
    expired = time.time() - 8 * 86400
    now = time.time()
    unknown_id = "a" * 32
    sent_id = "b" * 32
    with sqlite3.connect(tmp_path / "tickets.sqlite3") as conn:
        conn.executescript(MIGRATIONS[0])
        conn.execute("PRAGMA user_version = 1")
        conn.execute(
            "INSERT INTO drafts VALUES (?,?,?,?,?,?)",
            (unknown_id, expired, 1, '{"original":"synthetic"}', "{}", "{}"),
        )
        conn.executemany(
            "INSERT INTO submissions VALUES (?,?,?,?,?,?,?)",
            [
                (unknown_id, unknown_id, "lab", "hash", "pending", None, now),
                (sent_id, unknown_id, "other", "hash", "sent", "OLD-1", now),
            ],
        )

    with client(tmp_path) as api:
        assert api.get(f"/api/drafts/{unknown_id}").status_code == 404
        assert api.get("/api/unresolved-receipts").json() == [
            {"id": unknown_id, "destination": "lab", "updated": now},
        ]
    with client(tmp_path) as api:
        assert len(api.get("/api/unresolved-receipts").json()) == 1
        assert api.delete(f"/api/unresolved-receipts/{unknown_id}").status_code == 204
        assert api.get("/api/unresolved-receipts").json() == []
