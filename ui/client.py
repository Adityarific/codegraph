"""Calls to the CodeGraph backend, using only the standard library."""

import json
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 600  # seconds; a local model can take minutes on a hard question


class BackendError(Exception):
    pass


def _request(url: str, data: dict | None = None):
    body = json.dumps(data).encode() if data is not None else None
    request = urllib.request.Request(url, data=body, headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = json.loads(error.read() or b"{}").get("detail", error.reason)
        raise BackendError(str(detail)) from None
    except (urllib.error.URLError, TimeoutError):
        raise BackendError(f"cannot reach the backend at {url}") from None


def list_repos(api_url: str) -> list[str]:
    return _request(f"{api_url}/repos")


def ask(api_url: str, repo: str, question: str) -> dict:
    return _request(f"{api_url}/ask", {"repo": repo, "question": question})


def fix_info(api_url: str) -> dict:
    return _request(f"{api_url}/fix")


def start_fix(api_url: str, task: str) -> dict:
    return _request(f"{api_url}/fix", {"task": task})


def reply_fix(api_url: str, thread_id: str, approved: bool, approved_by: str) -> dict:
    return _request(f"{api_url}/fix/{thread_id}/reply",
                    {"approved": approved, "approved_by": approved_by})


def get_code(api_url: str, repo: str, path: str, start: int, end: int) -> dict:
    query = urllib.parse.urlencode({"repo": repo, "path": path, "start": start, "end": end})
    return _request(f"{api_url}/code?{query}")


def get_graph(api_url: str, repo: str, citations: list[str]) -> dict:
    query = urllib.parse.urlencode({"repo": repo, "cite": citations}, doseq=True)
    return _request(f"{api_url}/graph?{query}")


def status(api_url: str) -> dict:
    return _request(f"{api_url}/status")


def audit(api_url: str, limit: int = 100) -> list[dict]:
    return _request(f"{api_url}/audit?limit={limit}")


def results(api_url: str) -> dict:
    return _request(f"{api_url}/results")
