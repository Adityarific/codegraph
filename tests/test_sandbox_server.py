"""The sandbox MCP server: one tool, run_tests, that takes only file changes."""

import asyncio
import json

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from src.audit import AuditLog
from src.mcp_servers.sandbox.server import build_sandbox_server, local_clone

COMMIT = "4fbc6ff07215367ece731006855e732d1405992c"


def call(tmp_path, runner, **arguments):
    server = build_sandbox_server(tmp_path, COMMIT, AuditLog(tmp_path / "audit.jsonl"), runner)

    async def run():
        async with Client(server) as client:
            return (await client.call_tool("run_tests", arguments)).data

    return asyncio.run(run())


def test_only_one_tool_and_it_takes_only_changes(tmp_path):
    server = build_sandbox_server(tmp_path, COMMIT, AuditLog(tmp_path / "a.jsonl"), None)

    async def run():
        async with Client(server) as client:
            return await client.list_tools()

    [tool] = asyncio.run(run())
    assert tool.name == "run_tests"
    assert list(tool.inputSchema["properties"]) == ["changes"]


def test_runs_the_pinned_commit_and_audits_the_result(tmp_path):
    seen = []

    def runner(repo_dir, commit, changes):
        seen.append((repo_dir, commit, changes))
        return {"passed": True, "summary": "3 passed", "output_tail": "...", "exit_code": 0}

    result = call(tmp_path, runner, changes={"src/a.py": "x = 1\n"})
    assert result["passed"] is True
    assert seen == [(tmp_path, COMMIT, {"src/a.py": "x = 1\n"})]
    [line] = [json.loads(x) for x in (tmp_path / "audit.jsonl").read_text().splitlines()]
    assert line["tool"] == "run_tests" and line["outcome"] == "ok"
    assert line["result"]["summary"] == "3 passed"
    assert "x = 1" not in json.dumps(line)  # contents are not logged, only hashes
    assert list(line["details"]["files"]) == ["src/a.py"]


def test_a_refused_run_is_audited(tmp_path):
    with pytest.raises(ToolError, match="path"):
        call(tmp_path, lambda *a: {}, changes={"../evil.py": ""})
    [line] = [json.loads(x) for x in (tmp_path / "audit.jsonl").read_text().splitlines()]
    assert line["outcome"] == "refused"


def test_local_clone_of_the_fork_is_the_pinned_upstream_clone():
    entries = [{"name": "psf/requests", "commit": "a" * 40},
               {"name": "theskumar/python-dotenv", "commit": COMMIT}]
    repo_dir, commit = local_clone("Adityarific/python-dotenv", entries)
    assert repo_dir.name == "theskumar__python-dotenv"
    assert commit == COMMIT
    with pytest.raises(SystemExit, match="no pinned"):
        local_clone("me/unknown", entries)
