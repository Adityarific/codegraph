"""The FastAPI backend with a fake agent (no Ollama, no databases)."""

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from src.api.app import MAX_QUESTION, create_app, tool_steps

REPOS = ["psf/requests", "pallets/itsdangerous"]


def fake_state(question, repo):
    call = {"name": "get_callers", "args": {"repo": repo, "function_id": "a.py::f"},
            "id": "c1"}
    return {
        "repo": repo, "question": question, "route": "code", "steps": 1,
        "messages": [
            SystemMessage("system"), HumanMessage(question),
            AIMessage("", tool_calls=[call]),
            ToolMessage('[{"function_id": "b.py::g", "line": 7}]', tool_call_id="c1"),
            AIMessage("g calls f at b.py:7."),
        ],
        "answer": "g calls f at b.py:7.", "citations": ["b.py:7"], "bad_citations": [],
        "warning": "",
    }


@pytest.fixture
def asked():
    return []


@pytest.fixture
def client(asked):
    async def fake_ask(question, repo):
        asked.append((question, repo))
        return fake_state(question, repo)

    return TestClient(create_app(fake_ask, REPOS))


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_lists_repos(client):
    assert client.get("/repos").json() == REPOS


def test_ask_returns_answer_citations_and_tool_steps(client, asked):
    response = client.post("/ask", json={"repo": "psf/requests", "question": "Who calls f?"})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "g calls f at b.py:7."
    assert body["citations"] == ["b.py:7"]
    assert body["route"] == "code"
    assert body["tool_rounds"] == 1
    assert body["tool_steps"] == [{
        "tool": "get_callers",
        "args": {"repo": "psf/requests", "function_id": "a.py::f"},
        "result": '[{"function_id": "b.py::g", "line": 7}]',
        "error": False,
    }]
    assert asked == [("Who calls f?", "psf/requests")]


def test_unknown_repo_is_refused_before_the_agent_runs(client, asked):
    response = client.post("/ask", json={"repo": "evil/repo", "question": "Who calls f?"})
    assert response.status_code == 400
    assert "unknown repository" in response.json()["detail"]
    assert asked == []


@pytest.mark.parametrize("question", ["", "   ", "x" * (MAX_QUESTION + 1)])
def test_empty_or_long_question_is_refused(client, asked, question):
    response = client.post("/ask", json={"repo": "psf/requests", "question": question})
    assert response.status_code == 422
    assert asked == []


def test_agent_failure_gives_a_plain_error_without_details():
    async def broken_ask(question, repo):
        raise RuntimeError("bolt://neo4j:secret-password@host failed")

    client = TestClient(create_app(broken_ask, REPOS), raise_server_exceptions=False)
    response = client.post("/ask", json={"repo": "psf/requests", "question": "Who calls f?"})
    assert response.status_code == 500
    assert "secret-password" not in response.text
    assert response.json()["detail"] == "the agent failed; see the server log"


def test_tool_steps_cut_long_results():
    call = {"name": "semantic_search", "args": {"question": "q"}, "id": "c1"}
    messages = [AIMessage("", tool_calls=[call]),
                ToolMessage("x" * 5000, tool_call_id="c1", status="error")]
    [step] = tool_steps(messages)
    assert step["error"] is True
    assert len(step["result"]) < 2100
    assert step["result"].endswith("(cut)")
