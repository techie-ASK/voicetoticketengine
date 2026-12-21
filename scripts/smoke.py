import json
import urllib.request


def request(path: str, body: dict | None = None):
    headers = {"X-VTT-Client": "1"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    query = urllib.request.Request(
        f"http://127.0.0.1:8080{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
    )
    with urllib.request.urlopen(query, timeout=5) as response:
        return json.load(response)


assert request("/health/ready")["status"] == "ready"
draft = request("/api/demo", {})
base = f"/api/drafts/{draft['id']}"
preview = request(base + "/preview", {"destination": "mock"})
assert request(base + "/submit", {"confirmation": preview["confirmation"]})["status"] == "sent"
assert request(base)["submissions"][0]["reference"].startswith("MOCK-")
print("Compose proxy, SQLite, synthetic extraction and mock submission passed.")
