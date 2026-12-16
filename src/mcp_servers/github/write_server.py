"""The GitHub write MCP server: three tools that each need a valid approval record.

Usage: python -m src.mcp_servers.github.write_server   (stdio; needs GITHUB_WRITE_TOKEN,
                                                         TARGET_REPO and APPROVAL_SECRET)

Tools, run in this order for one approved change:
- create_branch: a new codegraph/... branch from the default branch
- edit_file: commit the approved content of one file to that branch
- open_pull_request: a draft pull request from that branch

The gate (CLAUDE.md rules 1 and 2), checked here in the server and not in a prompt:
- the approval's signature must match APPROVAL_SECRET and it must not have expired
- the approval must be for TARGET_REPO, the only repository this server writes to
- the branch must be the approved codegraph/... branch: never main or any other branch
- the file path, the hash of the content and the title must match the approval
- each step of an approval runs once (UsedApprovals), so it cannot be replayed
- pull requests are always drafts
Every call, refused or not, is written to the audit log.
"""

import base64
import time
from collections.abc import Callable

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from src.approval import (
    ApprovalError,
    UsedApprovals,
    check_branch,
    content_hash,
    read_approval,
)
from src.audit import AuditLog
from src.mcp_servers.github.client import GitHubClient, GitHubError

USED_FILE = "data/approvals_used.json"


class Refused(Exception):
    """A write that does not match its approval."""


def build_write_server(github, target_repo: str, secret: str, used: UsedApprovals,
                       audit: AuditLog, clock: Callable[[], float] = time.time) -> FastMCP:
    """`github` has get_json and send_json; it holds a token for target_repo only."""
    server = FastMCP("github-write")

    def approved(approval: str, branch: str) -> dict:
        """The approval record, if it covers this repository and branch."""
        record = read_approval(secret, approval, now=clock())
        if record["repo"] != target_repo:
            raise Refused(f"the approval is for repository {record['repo']!r}, "
                          f"but this server only writes to {target_repo!r}")
        check_branch(branch)
        if branch != record["branch"]:
            raise Refused(f"branch {branch!r} is not the approved branch {record['branch']!r}")
        return record

    def branch_exists(branch: str) -> bool:
        try:
            github.get_json(f"/repos/{target_repo}/git/ref/heads/{branch}")
            return True
        except GitHubError as error:
            if error.status == 404:
                return False
            raise

    def need_branch(branch: str) -> None:
        if not branch_exists(branch):
            raise Refused(f"branch {branch!r} does not exist; run create_branch first")

    def run(tool: str, approval: str, details: dict, step: Callable[[dict], str],
            write: Callable[[dict], dict]) -> dict:
        """Check, claim the step once, write, and audit. Any refusal writes nothing."""
        record = None
        try:
            record = approved(approval, details["branch"])
            used.claim(record["id"], step(record))
            result = write(record)
        except (ApprovalError, Refused, GitHubError) as error:
            reason = str(error).removeprefix("refused: ")
            audit.write("tool", tool=tool, outcome="refused", reason=reason, details=details,
                        approval_id=record and record["id"],
                        approved_by=record and record["approved_by"])
            raise ToolError(f"refused: {reason}") from None
        audit.write("tool", tool=tool, outcome="ok", details=details, result=result,
                    approval_id=record["id"], approved_by=record["approved_by"])
        return result

    @server.tool
    def create_branch(approval: str, branch: str) -> dict:
        """Create the approved codegraph/... branch from the default branch."""
        def write(record: dict) -> dict:
            if branch_exists(branch):
                raise Refused(f"branch {branch!r} already exists; it is never reused")
            base = github.get_json(f"/repos/{target_repo}")["default_branch"]
            sha = github.get_json(f"/repos/{target_repo}/git/ref/heads/{base}")["object"]["sha"]
            github.send_json("POST", f"/repos/{target_repo}/git/refs",
                             {"ref": f"refs/heads/{branch}", "sha": sha})
            return {"branch": branch, "from": base, "sha": sha}

        return run("create_branch", approval, {"branch": branch},
                   lambda record: "create_branch", write)

    @server.tool
    def edit_file(approval: str, branch: str, path: str, content: str) -> dict:
        """Commit the approved new content of one file to the approved branch."""
        def step(record: dict) -> str:
            if path not in record["files"]:
                raise Refused(f"file {path!r} is not in the approval")
            if content_hash(content) != record["files"][path]:
                raise Refused(f"the content of {path!r} is not the approved content")
            need_branch(branch)
            return f"edit_file:{path}"

        def write(record: dict) -> dict:
            body = {"message": f"{record['title']}\n\nApproved by {record['approved_by']} "
                               f"(approval {record['id'][:8]})",
                    "content": base64.b64encode(content.encode()).decode(), "branch": branch}
            try:
                body["sha"] = github.get_json(f"/repos/{target_repo}/contents/{path}",
                                              {"ref": branch})["sha"]
            except GitHubError as error:
                if error.status != 404:  # 404: a new file, so no old sha
                    raise
            commit = github.send_json("PUT", f"/repos/{target_repo}/contents/{path}", body)
            return {"path": path, "commit": commit["commit"]["sha"]}

        return run("edit_file", approval,
                   {"branch": branch, "path": path, "content_sha256": content_hash(content)},
                   step, write)

    @server.tool
    def open_pull_request(approval: str, branch: str, title: str, body: str = "") -> dict:
        """Open a draft pull request from the approved branch into the default branch."""
        def step(record: dict) -> str:
            if title != record["title"]:
                raise Refused("the title is not the approved title")
            need_branch(branch)
            return "open_pull_request"

        def write(record: dict) -> dict:
            base = github.get_json(f"/repos/{target_repo}")["default_branch"]
            pr = github.send_json("POST", f"/repos/{target_repo}/pulls", {
                "title": title, "head": branch, "base": base, "draft": True,
                "body": f"{body}\n\n---\nDrafted by CodeGraph. Approved by "
                        f"{record['approved_by']} (approval {record['id'][:8]}).",
            })
            return {"number": pr["number"], "url": pr["html_url"], "draft": pr["draft"]}

        return run("open_pull_request", approval, {"branch": branch, "title": title},
                   step, write)

    return server


def main() -> None:
    from src.config import load_settings

    settings = load_settings()
    missing = [name for name, value in [("GITHUB_WRITE_TOKEN", settings.github_write_token),
                                        ("TARGET_REPO", settings.target_repo),
                                        ("APPROVAL_SECRET", settings.approval_secret)]
               if not value]
    if missing:
        raise SystemExit(f"Set these in .env: {', '.join(missing)}")
    build_write_server(GitHubClient(settings.github_write_token), settings.target_repo,
                       settings.approval_secret, UsedApprovals(USED_FILE),
                       AuditLog()).run(show_banner=False)


if __name__ == "__main__":
    main()
