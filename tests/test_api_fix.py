"""The fix endpoints, with the real fixer graph and fake model and tools."""


import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from src.agent.fixer import build_fixer
from src.api.app import create_app
from src.audit import AuditLog

PATH = "src/dotenv/main.py"
ORIGINAL = "def triple(x):\n    return x * 2\n"
ANSWER = ("FILE: src/dotenv/main.py\nFUNCTION: triple\nTITLE: Fix triple\n"
          "REASON: it doubled\n```python\ndef triple(x):\n    return x * 3\n```\n")


class Model:
    async def ainvoke(self, messages):
        return AIMessage(ANSWER)


@pytest.fixture
def setup(tmp_path):
    (tmp_path / "src/dotenv").mkdir(parents=True)
    (tmp_path / PATH).write_text(ORIGINAL)
    calls = []

    async def tools(name, args):
        calls.append(name)
        if name == "semantic_search":
            return [{"path": PATH, "name": "triple", "start_line": 1, "end_line": 2,
                     "via": "vector"}]
        if name == "run_tests":
            return {"passed": True, "summary": "9 passed", "output_tail": ""}
        if name == "open_pull_request":
            return {"number": 3, "url": "https://github.com/me/python-dotenv/pull/3",
                    "draft": True}
        return {}

    fixer = build_fixer(Model(), tools, repo_root=tmp_path, target_repo="me/python-dotenv",
                        secret="s" * 64, audit=AuditLog(tmp_path / "audit.jsonl"),
                        clock=lambda: 1_800_000_000.0)

    async def no_ask(question, repo):
        raise AssertionError("not used")

    app = create_app(no_ask, ["theskumar/python-dotenv"], fixer=fixer,
                     fix_repo="theskumar/python-dotenv", target_repo="me/python-dotenv")
    return TestClient(app), calls


def test_fix_info_names_both_repositories(setup):
    client, _ = setup
    assert client.get("/fix").json() == {"repo": "theskumar/python-dotenv",
                                         "target_repo": "me/python-dotenv"}


def test_fix_is_not_offered_without_a_fixer():
    async def no_ask(question, repo):
        return {}

    client = TestClient(create_app(no_ask, ["a/b"]))
    assert client.get("/fix").status_code == 404
    assert client.post("/fix", json={"task": "x"}).status_code == 404


def test_a_task_returns_an_approval_card_and_waits(setup):
    client, calls = setup
    reply = client.post("/fix", json={"task": "triple doubles"}).json()
    assert reply["status"] == "waiting_for_approval"
    assert reply["card"]["title"] == "Fix triple"
    assert "+    return x * 3" in reply["card"]["diff"]
    assert len(reply["thread_id"]) == 32
    assert calls == ["semantic_search"]


def test_approve_runs_tests_and_opens_the_draft_pr(setup):
    client, calls = setup
    thread = client.post("/fix", json={"task": "triple doubles"}).json()["thread_id"]
    reply = client.post(f"/fix/{thread}/reply",
                        json={"approved": True, "approved_by": "aditya"}).json()
    assert reply["status"] == "pr_opened"
    assert reply["pr"]["url"].endswith("/pull/3")
    assert reply["test_summary"] == "9 passed"
    assert calls[-3:] == ["create_branch", "edit_file", "open_pull_request"]


def test_reject_ends_the_run(setup):
    client, calls = setup
    thread = client.post("/fix", json={"task": "triple doubles"}).json()["thread_id"]
    reply = client.post(f"/fix/{thread}/reply",
                        json={"approved": False, "approved_by": "aditya"}).json()
    assert reply["status"] == "rejected"
    assert calls == ["semantic_search"]


@pytest.mark.parametrize("body", [{"approved": True}, {"approved": True, "approved_by": " "},
                                  {"approved": "yes", "approved_by": "a"}, {}])
def test_a_reply_without_approved_and_a_name_is_refused(setup, body):
    client, calls = setup
    thread = client.post("/fix", json={"task": "triple doubles"}).json()["thread_id"]
    assert client.post(f"/fix/{thread}/reply", json=body).status_code == 422
    assert calls == ["semantic_search"]


def test_unknown_or_finished_runs_cannot_be_replied_to(setup):
    client, _ = setup
    ok = {"approved": True, "approved_by": "aditya"}
    assert client.post(f"/fix/{'0' * 32}/reply", json=ok).status_code == 404
    thread = client.post("/fix", json={"task": "triple doubles"}).json()["thread_id"]
    client.post(f"/fix/{thread}/reply", json=ok)
    assert client.post(f"/fix/{thread}/reply", json=ok).status_code == 409


@pytest.mark.parametrize("task", ["", " ", "x" * 2001])
def test_empty_or_long_task_is_refused(setup, task):
    client, calls = setup
    assert client.post("/fix", json={"task": task}).status_code == 422
    assert calls == []
