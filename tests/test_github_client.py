"""The small GitHub REST client, against local HTTP servers (no internet needed)."""

import http.server
import json
import threading

import pytest

from src.mcp_servers.github.client import GitHubClient, GitHubError

TOKEN = "ghp_" + "t" * 36


class Recorder(http.server.BaseHTTPRequestHandler):
    """Answers from `routes` and records every request's path and headers."""

    routes: dict = {}
    seen: list = []

    def do_GET(self):  # noqa: N802 (name required by BaseHTTPRequestHandler)
        type(self).seen.append((self.path, dict(self.headers)))
        status, headers, body = type(self).routes.get(self.path.split("?")[0], (404, {}, b"{}"))
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(routes):
    handler = type("Handler", (Recorder,), {"routes": routes, "seen": []})
    server = http.server.HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, handler, f"http://127.0.0.1:{server.server_port}"


@pytest.fixture
def servers():
    started = []

    def start(routes):
        server, handler, url = serve(routes)
        started.append(server)
        return handler, url

    yield start
    for server in started:
        server.shutdown()


def test_get_json_sends_token_and_query(servers):
    handler, url = servers({"/repos/a/b/pulls": (200, {}, b'[{"number": 1}]')})
    client = GitHubClient(TOKEN, base_url=url)
    assert client.get_json("/repos/a/b/pulls", {"state": "open", "per_page": 5}) == [{"number": 1}]
    path, headers = handler.seen[0]
    assert path == "/repos/a/b/pulls?state=open&per_page=5"
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert headers["Accept"] == "application/vnd.github+json"


def test_log_redirect_is_followed_without_the_token(servers):
    storage, storage_url = servers({"/log.txt": (200, {}, b"line 1\nline 2\n")})
    api, api_url = servers({"/repos/a/b/actions/jobs/7/logs":
                            (302, {"Location": f"{storage_url}/log.txt"}, b"")})
    client = GitHubClient(TOKEN, base_url=api_url)
    assert client.get_text("/repos/a/b/actions/jobs/7/logs") == "line 1\nline 2\n"
    assert api.seen[0][1]["Authorization"] == f"Bearer {TOKEN}"
    storage_headers = storage.seen[0][1]
    assert "Authorization" not in storage_headers
    assert TOKEN not in json.dumps(storage_headers)


def test_http_error_gives_status_without_the_token(servers):
    _, url = servers({"/repos/a/b/pulls": (403, {}, b'{"message": "API rate limit exceeded"}')})
    client = GitHubClient(TOKEN, base_url=url)
    with pytest.raises(GitHubError) as error:
        client.get_json("/repos/a/b/pulls")
    assert error.value.status == 403
    assert "rate limit" in str(error.value)
    assert TOKEN not in str(error.value)


def test_token_is_not_in_repr():
    assert TOKEN not in repr(GitHubClient(TOKEN))


class Writer(Recorder):
    def do_POST(self):  # noqa: N802
        length = int(self.headers["Content-Length"])
        type(self).seen.append((self.command, self.path, json.loads(self.rfile.read(length))))
        self.send_response(201)
        self.end_headers()
        self.wfile.write(b'{"ok": true}')

    do_PUT = do_POST  # noqa: N815


def test_send_json_posts_a_body_with_the_token(servers):
    handler = type("Handler", (Writer,), {"routes": {}, "seen": []})
    server = http.server.HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client = GitHubClient(TOKEN, base_url=f"http://127.0.0.1:{server.server_port}")
        assert client.send_json("PUT", "/repos/a/b/contents/x.py", {"branch": "b"}) == {"ok": True}
        assert handler.seen == [("PUT", "/repos/a/b/contents/x.py", {"branch": "b"})]
    finally:
        server.shutdown()
