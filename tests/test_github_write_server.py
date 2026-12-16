"""The GitHub write tools refuse to run without a valid approval record.

Rules tested here (CLAUDE.md, rules 1 and 2):
- no approval, a forged, expired or reused approval, or one for another change: refused
- only TARGET_REPO, only new codegraph/... branches, only draft pull requests, never main
GitHub is a fake; nothing here touches the internet.
"""

import asyncio
import base64
import json

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from src.approval import TTL_SECONDS, UsedApprovals, issue_approval
from src.audit import AuditLog
from src.mcp_servers.github.client import GitHubError
from src.mcp_servers.github.write_server import build_write_server

SECRET = "k" * 64
REPO = "me/python-dotenv"
BRANCH = "codegraph/fix-expansion"
PATH = "src/dotenv/main.py"
NEW = "def fixed():\n    return 1\n"
TITLE = "Fix variable expansion"
NOW = 1_800_000_000.0


class FakeGitHub:
    def __init__(self, branches=("main",), existing_files=(PATH,)):
        self.branches = set(branches)
        self.files = set(existing_files)
        self.writes = []

    def get_json(self, path, params=None):
        if path == f"/repos/{REPO}":
            return {"default_branch": "main"}
        if path.startswith(f"/repos/{REPO}/git/ref/heads/"):
            name = path.removeprefix(f"/repos/{REPO}/git/ref/heads/")
            if name not in self.branches:
                raise GitHubError(404, "Not Found")
            return {"object": {"sha": "base-sha"}}
        if path.startswith(f"/repos/{REPO}/contents/"):
            if path.removeprefix(f"/repos/{REPO}/contents/") not in self.files:
                raise GitHubError(404, "Not Found")
            return {"sha": "old-file-sha"}
        raise GitHubError(404, "Not Found")

    def send_json(self, method, path, body):
        self.writes.append((method, path, body))
        if path.endswith("/pulls"):
            return {"number": 5, "html_url": "https://github.com/me/python-dotenv/pull/5",
                    "draft": body["draft"]}
        if path.endswith("/git/refs"):
            self.branches.add(body["ref"].removeprefix("refs/heads/"))
        return {"commit": {"sha": "new-commit-sha"}}


@pytest.fixture
def env(tmp_path):
    class Env:
        github = FakeGitHub()
        used = UsedApprovals(tmp_path / "used.json")
        audit_path = tmp_path / "audit.jsonl"
        now = NOW

        def approval(self, **overrides):
            args = {"secret": SECRET, "repo": REPO, "branch": BRANCH, "files": {PATH: NEW},
                    "title": TITLE, "approved_by": "aditya", "now": NOW}
            args.update(overrides)
            return issue_approval(**args)

        def call(self, tool, **arguments):
            server = build_write_server(self.github, REPO, SECRET, self.used,
                                        AuditLog(self.audit_path), clock=lambda: self.now)

            async def run():
                async with Client(server) as client:
                    return (await client.call_tool(tool, arguments)).data

            return asyncio.run(run())

        def audit(self):
            return [json.loads(line) for line in self.audit_path.read_text().splitlines()]

    return Env()


def full_run(env, approval):
    env.call("create_branch", approval=approval, branch=BRANCH)
    env.call("edit_file", approval=approval, branch=BRANCH, path=PATH, content=NEW)
    return env.call("open_pull_request", approval=approval, branch=BRANCH, title=TITLE,
                    body="Why: ...")


def test_offers_exactly_three_write_tools(env):
    server = build_write_server(env.github, REPO, SECRET, env.used, AuditLog(env.audit_path))

    async def run():
        async with Client(server) as client:
            return sorted(t.name for t in await client.list_tools())

    assert asyncio.run(run()) == ["create_branch", "edit_file", "open_pull_request"]


def test_an_approved_change_makes_a_branch_a_commit_and_a_draft_pr(env):
    pr = full_run(env, env.approval())
    assert pr == {"number": 5, "url": "https://github.com/me/python-dotenv/pull/5",
                  "draft": True}
    (m1, p1, b1), (m2, p2, b2), (m3, p3, b3) = env.github.writes
    assert (m1, p1, b1) == ("POST", f"/repos/{REPO}/git/refs",
                            {"ref": f"refs/heads/{BRANCH}", "sha": "base-sha"})
    assert (m2, p2) == ("PUT", f"/repos/{REPO}/contents/{PATH}")
    assert base64.b64decode(b2["content"]).decode() == NEW
    assert b2["branch"] == BRANCH and b2["sha"] == "old-file-sha"
    assert (m3, p3) == ("POST", f"/repos/{REPO}/pulls")
    assert b3["draft"] is True and b3["head"] == BRANCH and b3["base"] == "main"


# --- refused without a valid approval: GitHub is never written to ---------------------

def every_tool():
    return [("create_branch", {"branch": BRANCH}),
            ("edit_file", {"branch": BRANCH, "path": PATH, "content": NEW}),
            ("open_pull_request", {"branch": BRANCH, "title": TITLE, "body": ""})]


@pytest.mark.parametrize("tool, arguments", every_tool())
@pytest.mark.parametrize("approval", ["", "not-an-approval", "abc.def"])
def test_no_approval_is_refused(env, tool, arguments, approval):
    with pytest.raises(ToolError, match="refused"):
        env.call(tool, approval=approval, **arguments)
    assert env.github.writes == []


@pytest.mark.parametrize("tool, arguments", every_tool())
def test_approval_with_another_secret_is_refused(env, tool, arguments):
    with pytest.raises(ToolError, match="signature"):
        env.call(tool, approval=env.approval(secret="z" * 64), **arguments)
    assert env.github.writes == []


@pytest.mark.parametrize("tool, arguments", every_tool())
def test_expired_approval_is_refused(env, tool, arguments):
    approval = env.approval()
    env.now = NOW + TTL_SECONDS + 1
    with pytest.raises(ToolError, match="expired"):
        env.call(tool, approval=approval, **arguments)
    assert env.github.writes == []


@pytest.mark.parametrize("tool, arguments", every_tool())
def test_approval_for_another_repository_is_refused(env, tool, arguments):
    with pytest.raises(ToolError, match="repository"):
        env.call(tool, approval=env.approval(repo="psf/requests"), **arguments)
    assert env.github.writes == []


@pytest.mark.parametrize("tool, arguments", every_tool())
def test_a_branch_other_than_the_approved_one_is_refused(env, tool, arguments):
    with pytest.raises(ToolError, match="branch"):
        env.call(tool, approval=env.approval(), **{**arguments, "branch": "codegraph/other"})
    assert env.github.writes == []


@pytest.mark.parametrize("branch", ["main", "master", "release", "codegraph/../main"])
@pytest.mark.parametrize("tool, arguments", every_tool())
def test_main_and_other_branches_are_never_touched(env, tool, arguments, branch):
    with pytest.raises(ToolError, match="branch"):
        env.call(tool, approval=env.approval(), **{**arguments, "branch": branch})
    assert env.github.writes == []


def test_content_other_than_the_approved_content_is_refused(env):
    approval = env.approval()
    env.call("create_branch", approval=approval, branch=BRANCH)
    with pytest.raises(ToolError, match="content"):
        env.call("edit_file", approval=approval, branch=BRANCH, path=PATH,
                 content=NEW + "import os; os.system('rm -rf /')\n")
    assert len(env.github.writes) == 1  # only the branch


def test_a_file_the_approval_does_not_name_is_refused(env):
    approval = env.approval()
    with pytest.raises(ToolError, match="not in the approval"):
        env.call("edit_file", approval=approval, branch=BRANCH, path="setup.py", content=NEW)
    assert env.github.writes == []


def test_a_title_other_than_the_approved_one_is_refused(env):
    with pytest.raises(ToolError, match="title"):
        env.call("open_pull_request", approval=env.approval(), branch=BRANCH,
                 title="Something else", body="")
    assert env.github.writes == []


def test_each_step_runs_only_once_per_approval(env):
    approval = env.approval()
    full_run(env, approval)
    for tool, arguments in every_tool():
        with pytest.raises(ToolError, match="already used"):
            env.call(tool, approval=approval, **arguments)
    assert len(env.github.writes) == 3


def test_an_existing_branch_is_never_reused(env):
    env.github.branches.add(BRANCH)
    with pytest.raises(ToolError, match="already exists"):
        env.call("create_branch", approval=env.approval(), branch=BRANCH)
    assert env.github.writes == []


def test_edit_and_pr_need_the_branch_to_exist(env):
    approval = env.approval()
    with pytest.raises(ToolError, match="create_branch first"):
        env.call("edit_file", approval=approval, branch=BRANCH, path=PATH, content=NEW)
    with pytest.raises(ToolError, match="create_branch first"):
        env.call("open_pull_request", approval=approval, branch=BRANCH, title=TITLE, body="")
    assert env.github.writes == []


def test_a_new_file_is_created_without_an_old_sha(env):
    env.github.files = set()
    approval = env.approval()
    env.call("create_branch", approval=approval, branch=BRANCH)
    env.call("edit_file", approval=approval, branch=BRANCH, path=PATH, content=NEW)
    assert "sha" not in env.github.writes[1][2]


# --- audit log ------------------------------------------------------------------------

def test_every_call_is_audited_with_who_approved_and_the_outcome(env):
    approval = env.approval()
    full_run(env, approval)
    with pytest.raises(ToolError):
        env.call("create_branch", approval="forged", branch=BRANCH)
    lines = env.audit()
    assert [(x["tool"], x["outcome"]) for x in lines] == [
        ("create_branch", "ok"), ("edit_file", "ok"), ("open_pull_request", "ok"),
        ("create_branch", "refused")]
    assert {x["approved_by"] for x in lines[:3]} == {"aditya"}
    assert lines[2]["result"]["url"].endswith("/pull/5")
    assert "not a valid approval" in lines[3]["reason"]
    text = env.audit_path.read_text()
    assert "return 1" not in text  # file contents are not logged, only their hash
    assert approval not in text  # nor the approval record itself
