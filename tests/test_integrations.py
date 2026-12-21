import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend.domain import Ticket
from backend.integrations import Destination, deliver, safe_url


def test_https_configuration_and_field_mapping():
    host = {"jira.example.org"}
    jira = Destination(
        id="sample",
        kind="jira",
        label="Jira",
        project="HELP",
        issue_type="1",
        auth="none",
        url="https://jira.example.org",
        field_map={"environment": "environment"},
    )
    assert jira.endpoint(host) == "https://jira.example.org/rest/api/3/issue"
    body = jira.payload(Ticket(summary="Test", description="First\nSecond", environment="Test"))
    assert body["fields"]["description"]["content"][1]["content"][0]["text"] == "Second"
    assert body["fields"]["environment"]["type"] == "doc"
    with pytest.raises(ValueError, match="allowlisted"):
        safe_url("http://jira.example.org", host)
    with pytest.raises(ValueError, match="allowlisted"):
        safe_url("https://other.example.org/api", host)
    with pytest.raises(ValueError, match="allowlisted"):
        safe_url("https://jira.example.org:8443/", host)


@pytest.mark.parametrize(
    ("status", "outcome"), [(201, "sent"), (401, "rejected"), (503, "unknown")]
)
def test_mock_http_server_authentication_mapping_and_errors(monkeypatch, status, outcome):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            requests.append((self.path, dict(self.headers), json.loads(self.rfile.read(length))))
            self.send_response(status)
            self.end_headers()
            self.wfile.write(b'{"result":{"number":"INC0001"}}')

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            monkeypatch.setenv("VTT_CREDENTIAL_MOCK", "synthetic-token")
            monkeypatch.setattr("backend.integrations.public_ip", lambda _host: "1.1.1.1")
            monkeypatch.setattr(
                "backend.integrations.PinnedHTTPS",
                lambda *_args: http.client.HTTPConnection(*server.server_address),
            )
            adapter = Destination(
                id="test",
                kind="servicenow",
                url="https://example.org",
                label="Test",
                credential_env="VTT_CREDENTIAL_MOCK",
            )
            body = adapter.payload(
                Ticket(summary="Synthetic report", description="The VPN failed.")
            )
            result = deliver(adapter, adapter.endpoint({"example.org"}), body, "request-1")
            assert result.status == outcome
            assert result.reference == ("INC0001" if status == 201 else None)
            assert requests[0][0] == "/api/now/table/incident"
            assert requests[0][1]["Authorization"] == "Bearer synthetic-token"
            assert requests[0][2] == body
        finally:
            server.shutdown()
            thread.join(timeout=5)
