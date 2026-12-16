"""A small read-only GitHub REST client, using only the standard library.

The token goes only to the GitHub API. Job logs are served by a redirect to a storage
server; that redirect is followed by hand and without the token, because urllib would
otherwise copy the Authorization header to the other server. Error messages never
include the token.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

API_URL = "https://api.github.com"
TIMEOUT = 30  # seconds
MAX_TEXT_BYTES = 5_000_000  # a job log is cut here before it is read further


class GitHubError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"GitHub error {status}: {message}")
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # urllib then raises HTTPError with the 3xx status


class GitHubClient:
    def __init__(self, token: str, base_url: str = API_URL) -> None:
        self._token = token
        self.base_url = base_url.rstrip("/")
        self._opener = urllib.request.build_opener(_NoRedirect)

    def __repr__(self) -> str:
        return f"GitHubClient(base_url={self.base_url!r})"

    def _open(self, path: str, params: dict | None = None, method: str = "GET",
              body: dict | None = None):
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(f"{self.base_url}{path}{query}", data=data,
                                         method=method, headers={
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "codegraph",
        })
        return self._opener.open(request, timeout=TIMEOUT)

    @staticmethod
    def _error(error: urllib.error.HTTPError) -> GitHubError:
        try:
            message = json.loads(error.read() or b"{}").get("message", error.reason)
        except ValueError:
            message = error.reason
        return GitHubError(error.code, str(message))

    def get_json(self, path: str, params: dict | None = None):
        try:
            with self._open(path, params) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise self._error(error) from None

    def send_json(self, method: str, path: str, body: dict):
        """A POST, PUT or PATCH with a JSON body (only the write server calls this)."""
        try:
            with self._open(path, method=method, body=body) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            raise self._error(error) from None

    def get_text(self, path: str) -> str:
        """Plain text such as a job log, following one redirect without the token."""
        try:
            with self._open(path) as response:
                return response.read(MAX_TEXT_BYTES).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as error:
            if error.code not in (301, 302, 303, 307, 308):
                raise self._error(error) from None
            location = error.headers["Location"]
        request = urllib.request.Request(location, headers={"User-Agent": "codegraph"})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                return response.read(MAX_TEXT_BYTES).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as error:
            raise GitHubError(error.code, "could not download the log") from None
