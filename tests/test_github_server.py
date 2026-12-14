"""The GitHub MCP server's read tools, with a fake GitHub client (no internet)."""

import asyncio

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from src.masking import MASK
from src.mcp_servers.github.client import GitHubError
from src.mcp_servers.github.server import MAX_LOG_LINES, build_server

REPOS = {"psf/requests": "76dfda3dbbe33933fa68700320ad889a3b97aa6a"}

RUNS = {"workflow_runs": [{
    "id": 11, "name": "Tests", "status": "completed", "conclusion": "failure",
    "head_branch": "main", "head_sha": "abc123", "event": "push",
    "created_at": "2026-12-01T10:00:00Z", "html_url": "https://github.com/x/runs/11",
    "extra": "ignored",
}]}
JOBS = {"jobs": [
    {"id": 21, "name": "test (3.12)", "conclusion": "failure", "steps": [
        {"name": "Checkout", "conclusion": "success", "number": 1},
        {"name": "Run pytest", "conclusion": "failure", "number": 2},
    ]},
    {"id": 22, "name": "lint", "conclusion": "success", "steps": []},
]}
LOG = "\n".join(
    [f"2026-12-01T10:00:{i % 60:02d}.0000000Z line {i}" for i in range(500)]
    + ["2026-12-01T10:01:00.0000000Z token=ghp_" + "a" * 36,
       "2026-12-01T10:01:01.0000000Z FAILED tests/test_x.py::test_y"]
)
COMMITS = [{
    "sha": "661970d171d9c3e12e4c789c4768db647d8c4da0", "html_url": "https://github.com/x/c/1",
    "commit": {"author": {"name": "Dev", "date": "2026-06-08T00:00:00Z"},
               "message": "Disable rules (#7497)\n\nLonger body."},
}]
PULLS = [{
    "number": 7, "title": "Fix cookies", "state": "open", "draft": False,
    "user": {"login": "dev"}, "created_at": "2026-12-02T00:00:00Z",
    "html_url": "https://github.com/x/pull/7",
}]


class FakeGitHub:
    def __init__(self, fail: GitHubError | None = None):
        self.calls = []
        self.fail = fail

    def get_json(self, path, params=None):
        self.calls.append((path, params or {}))
        if self.fail:
            raise self.fail
        if path.endswith("/actions/runs"):
            return RUNS
        if path.endswith("/jobs"):
            return JOBS
        if path.endswith("/commits"):
            return COMMITS
        if path.endswith("/pulls"):
            return PULLS
        raise GitHubError(404, "Not Found")

    def get_text(self, path):
        self.calls.append((path, {}))
        return LOG


def call(github, tool, **arguments):
    async def run():
        async with Client(build_server(github, REPOS)) as client:
            return (await client.call_tool(tool, arguments)).data

    return asyncio.run(run())


def test_offers_exactly_four_read_tools():
    async def run():
        async with Client(build_server(FakeGitHub(), REPOS)) as client:
            return sorted(t.name for t in await client.list_tools())

    assert asyncio.run(run()) == ["get_ci_log", "list_commits", "list_pull_requests",
                                  "list_workflow_runs"]


def test_list_workflow_runs_keeps_the_useful_fields():
    github = FakeGitHub()
    runs = call(github, "list_workflow_runs", repo="psf/requests", branch="main", limit=3)
    assert runs == [{
        "id": 11, "name": "Tests", "status": "completed", "conclusion": "failure",
        "branch": "main", "head_sha": "abc123", "event": "push",
        "created_at": "2026-12-01T10:00:00Z", "url": "https://github.com/x/runs/11",
    }]
    assert github.calls == [("/repos/psf/requests/actions/runs",
                             {"per_page": 3, "branch": "main"})]


def test_get_ci_log_shows_failed_jobs_steps_and_the_end_of_the_log():
    github = FakeGitHub()
    result = call(github, "get_ci_log", repo="psf/requests", run_id=11)
    assert result["run_id"] == 11
    [job] = result["failed_jobs"]
    assert job["name"] == "test (3.12)"
    assert job["failed_steps"] == ["Run pytest"]
    lines = job["log_tail"].splitlines()
    assert len(lines) == MAX_LOG_LINES
    assert lines[-1] == "FAILED tests/test_x.py::test_y"  # timestamps removed
    assert "ghp_" + "a" * 36 not in job["log_tail"]  # secrets masked
    assert MASK in job["log_tail"]
    assert ("/repos/psf/requests/actions/jobs/21/logs", {}) in github.calls


def test_get_ci_log_of_a_run_without_failures():
    github = FakeGitHub()
    github_jobs = {"jobs": [{"id": 22, "name": "lint", "conclusion": "success", "steps": []}]}
    github.get_json = lambda path, params=None: github_jobs
    result = call(github, "get_ci_log", repo="psf/requests", run_id=11)
    assert result["failed_jobs"] == []
    assert result["jobs"] == [{"name": "lint", "conclusion": "success"}]


def test_list_commits_reads_history_up_to_the_pinned_commit():
    github = FakeGitHub()
    commits = call(github, "list_commits", repo="psf/requests",
                   path="src/requests/sessions.py", limit=3)
    assert commits == [{
        "sha": "661970d171d9c3e12e4c789c4768db647d8c4da0", "author": "Dev",
        "date": "2026-06-08T00:00:00Z", "message": "Disable rules (#7497)",
        "url": "https://github.com/x/c/1",
    }]
    assert github.calls == [("/repos/psf/requests/commits", {
        "sha": REPOS["psf/requests"], "per_page": 3, "path": "src/requests/sessions.py"})]


def test_list_pull_requests():
    github = FakeGitHub()
    pulls = call(github, "list_pull_requests", repo="psf/requests", state="open")
    assert pulls == [{"number": 7, "title": "Fix cookies", "state": "open", "draft": False,
                      "author": "dev", "created_at": "2026-12-02T00:00:00Z",
                      "url": "https://github.com/x/pull/7"}]


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("list_workflow_runs", {}),
        ("get_ci_log", {"run_id": 11}),
        ("list_commits", {}),
        ("list_pull_requests", {}),
    ],
)
def test_every_tool_refuses_an_unknown_repository(tool, arguments):
    github = FakeGitHub()
    with pytest.raises(ToolError, match="unknown repository"):
        call(github, tool, repo="someone/else", **arguments)
    assert github.calls == []  # GitHub was never called


@pytest.mark.parametrize(
    "tool, arguments, message",
    [
        ("list_workflow_runs", {"limit": 0}, "limit"),
        ("list_commits", {"limit": 31}, "limit"),
        ("list_pull_requests", {"state": "merged"}, "state"),
        ("get_ci_log", {"run_id": -1}, "run_id"),
        ("list_commits", {"path": "../etc/passwd"}, "path"),
    ],
)
def test_bad_input_is_refused(tool, arguments, message):
    with pytest.raises(ToolError, match=message):
        call(FakeGitHub(), tool, repo="psf/requests", **arguments)


@pytest.mark.parametrize(
    "status, message",
    [(404, "not found"), (403, "rate limit or no access"), (500, "GitHub error 500")],
)
def test_github_errors_become_plain_refusals(status, message):
    with pytest.raises(ToolError, match=message):
        call(FakeGitHub(GitHubError(status, "x")), "list_pull_requests", repo="psf/requests")


@pytest.mark.integration
def test_real_github_commits_match_the_benchmark():
    """The three newest commits on sessions.py at the pinned commit (benchmark q07)."""
    from src.config import load_settings
    from src.mcp_servers.github.client import GitHubClient

    settings = load_settings()
    if not settings.github_token:
        pytest.skip("GITHUB_TOKEN is not set")
    commits = call(GitHubClient(settings.github_token), "list_commits", repo="psf/requests",
                   path="src/requests/sessions.py", limit=3)
    assert [c["sha"][:8] for c in commits] == ["661970d1", "cd90742e", "e511bc72"]


def test_log_tail_ends_at_the_last_error_not_at_the_cleanup():
    from src.mcp_servers.github.server import log_tail

    log = "\n".join(
        ["2026-12-01T10:00:00.0000000Z setup"] * 300
        + ["2026-12-01T10:00:01.0000000Z E   AssertionError: 1 != 2",
           "2026-12-01T10:00:02.0000000Z ##[error]Process completed with exit code 1."]
        + ["2026-12-01T10:00:03.0000000Z Post job cleanup."] * 200
    )
    lines = log_tail(log).splitlines()
    assert lines[-1].startswith("##[error]Process completed")
    assert "E   AssertionError: 1 != 2" in lines
    assert "Post job cleanup." not in lines
    assert len(lines) == MAX_LOG_LINES


def test_list_workflow_runs_can_ask_for_failed_runs_only():
    github = FakeGitHub()
    call(github, "list_workflow_runs", repo="psf/requests", status="failure")
    assert github.calls == [("/repos/psf/requests/actions/runs",
                             {"per_page": 10, "status": "failure"})]


def test_list_workflow_runs_refuses_an_unknown_status():
    with pytest.raises(ToolError, match="status"):
        call(FakeGitHub(), "list_workflow_runs", repo="psf/requests", status="broken")
