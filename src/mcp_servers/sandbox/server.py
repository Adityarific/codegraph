"""The sandbox MCP server: one tool, run_tests (CLAUDE.md rule 3).

Usage: python -m src.mcp_servers.sandbox.server   (stdio; needs Docker and the image,
                                                   docker build -t codegraph-sandbox:1
                                                   src/mcp_servers/sandbox)

run_tests takes only file changes. The repository, the pinned commit, the image, the
limits and the test command are all fixed here (runner.py), never chosen by the model.
Every run, refused or not, is written to the audit log, without file contents.
"""

from collections.abc import Callable
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from src.approval import content_hash
from src.audit import AuditLog
from src.mcp_servers.sandbox import runner
from src.mcp_servers.sandbox.runner import SandboxError


def build_sandbox_server(repo_dir: Path, commit: str, audit: AuditLog,
                         run: Callable | None = None) -> FastMCP:
    """`run(repo_dir, commit, changes)` defaults to the real Docker runner."""
    run = run or runner.run_tests
    server = FastMCP("sandbox")

    @server.tool
    def run_tests(changes: dict[str, str]) -> dict:
        """Run the repository's tests with these changes (path -> full new content) in an
        isolated container: no network, limited time, memory and CPU. Returns passed,
        pytest's summary and the end of its output."""
        details = {"files": {path: content_hash(text) for path, text in changes.items()}}
        try:
            runner.check_changes(changes)
            result = run(repo_dir, commit, changes)
        except SandboxError as error:
            audit.write("tool", tool="run_tests", outcome="refused", reason=str(error),
                        details=details)
            raise ToolError(str(error)) from None
        audit.write("tool", tool="run_tests", outcome="ok", details=details,
                    result={k: v for k, v in result.items() if k != "output_tail"})
        return result

    return server


def local_clone(target_repo: str, entries: list[dict]) -> tuple[Path, str]:
    """The pinned clone for TARGET_REPO, a fork: the entry with the same repository name."""
    from src.ingestion.clone import clone_path

    name = target_repo.split("/")[-1]
    for entry in entries:
        if entry["name"].split("/")[-1] == name:
            return clone_path(entry["name"]), entry["commit"]
    raise SystemExit(f"no pinned repository in eval/repos.toml matches {target_repo}")


def main() -> None:
    from src.config import load_settings
    from src.ingestion.clone import load_repo_list

    repo_dir, commit = local_clone(load_settings().target_repo, load_repo_list())
    build_sandbox_server(repo_dir, commit, AuditLog()).run(show_banner=False)


if __name__ == "__main__":
    main()
