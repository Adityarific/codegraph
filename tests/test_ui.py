"""The Streamlit chat screen, driven by Streamlit's AppTest with a fake backend."""

import pytest
from streamlit.testing.v1 import AppTest

from ui import client

ANSWER = {
    "repo": "psf/requests", "question": "Who calls f?", "route": "code",
    "answer": "g calls f at b.py:7.", "citations": ["b.py:7"], "bad_citations": [],
    "warning": "", "tool_rounds": 1,
    "tool_steps": [{"tool": "get_callers", "args": {"function_id": "a.py::f"},
                    "result": '[{"line": 7}]', "error": False}],
}


@pytest.fixture
def fake_backend(monkeypatch):
    asked = []
    monkeypatch.setattr(client, "list_repos", lambda url: ["psf/requests", "pallets/itsdangerous"])

    def fake_ask(url, repo, question):
        asked.append((repo, question))
        return {**ANSWER, "repo": repo, "question": question}

    monkeypatch.setattr(client, "ask", fake_ask)
    return asked


def start():
    return AppTest.from_file("../ui/app.py", default_timeout=10).run()


def test_shows_repositories_to_choose_from(fake_backend):
    app = start()
    assert app.selectbox[0].options == ["psf/requests", "pallets/itsdangerous"]


def test_question_shows_answer_citations_and_tool_steps(fake_backend):
    app = start()
    app.selectbox[0].select("pallets/itsdangerous").run()
    app.chat_input[0].set_value("Who calls f?").run()
    assert fake_backend == [("pallets/itsdangerous", "Who calls f?")]
    text = " ".join(m.value for m in app.markdown)
    assert "g calls f at b.py:7." in text
    assert "b.py:7" in " ".join(c.value for c in app.caption)
    assert any("get_callers" in e.label for e in app.expander)


def test_backend_error_is_shown(fake_backend, monkeypatch):
    def broken(url, repo, question):
        raise client.BackendError("the agent failed; see the server log")

    monkeypatch.setattr(client, "ask", broken)
    app = start()
    app.chat_input[0].set_value("Who calls f?").run()
    assert "the agent failed" in app.error[0].value


def test_backend_down_is_shown(monkeypatch):
    def down(url):
        raise client.BackendError("cannot reach the backend")

    monkeypatch.setattr(client, "list_repos", down)
    app = start()
    assert "cannot reach the backend" in app.error[0].value
