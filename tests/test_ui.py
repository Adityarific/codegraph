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


# --- the Fix screen -------------------------------------------------------------------

CARD = {"repo": "me/python-dotenv", "branch": "codegraph/fix-triple-a1b2c3",
        "title": "Fix triple", "reason": "it doubled", "tests": "python -m pytest -q",
        "diff": "--- a/x.py\n+++ b/x.py\n-    return x * 2\n+    return x * 3\n",
        "attempt": 1, "max_attempts": 3}
WAITING = {"thread_id": "t" * 32, "status": "waiting_for_approval", "card": CARD, "pr": None,
           "test_summary": "", "attempt": 1, "error": ""}
OPENED = {**WAITING, "status": "pr_opened", "card": None, "test_summary": "9 passed",
          "pr": {"number": 3, "url": "https://github.com/me/python-dotenv/pull/3",
                 "draft": True}}


@pytest.fixture
def fake_fixer(fake_backend, monkeypatch):
    calls = []
    monkeypatch.setattr(client, "fix_info", lambda url: {"repo": "theskumar/python-dotenv",
                                                         "target_repo": "me/python-dotenv"})

    def start_fix(url, task):
        calls.append(("start", task))
        return WAITING

    def reply_fix(url, thread_id, approved, approved_by):
        calls.append(("reply", thread_id, approved, approved_by))
        return OPENED if approved else {**WAITING, "status": "rejected", "card": None}

    monkeypatch.setattr(client, "start_fix", start_fix)
    monkeypatch.setattr(client, "reply_fix", reply_fix)
    return calls


def open_fix(app):
    app.sidebar.radio[0].set_value("Fix").run()
    return app


def propose(app):
    app.text_area[0].input("triple(3) returns 6").run()
    app.button(key="propose").click().run()
    return app


def test_fix_shows_the_approval_card(fake_fixer):
    app = propose(open_fix(start()))
    assert fake_fixer == [("start", "triple(3) returns 6")]
    assert "Fix triple" in " ".join(s.value for s in app.subheader)
    assert any("return x * 3" in c.value for c in app.code)
    text = " ".join(m.value for m in app.markdown)
    assert "codegraph/fix-triple-a1b2c3" in text and "it doubled" in text


def test_approve_needs_a_name(fake_fixer):
    app = propose(open_fix(start()))
    app.button(key="approve").click().run()
    assert "name" in app.error[0].value.lower()
    assert len(fake_fixer) == 1  # nothing sent


def test_approve_shows_the_draft_pull_request(fake_fixer):
    app = propose(open_fix(start()))
    app.text_input(key="approver").input("aditya").run()
    app.button(key="approve").click().run()
    assert fake_fixer[-1] == ("reply", "t" * 32, True, "aditya")
    assert "pull/3" in app.success[0].value and "9 passed" in app.success[0].value


def test_reject_says_nothing_was_changed(fake_fixer):
    app = propose(open_fix(start()))
    app.text_input(key="approver").input("aditya").run()
    app.button(key="reject").click().run()
    assert fake_fixer[-1][2] is False
    assert "nothing was changed" in app.info[0].value.lower()


def test_fix_screen_says_when_the_fixer_is_not_set_up(fake_backend, monkeypatch):
    def missing(url):
        raise client.BackendError("the fixer is not set up")

    monkeypatch.setattr(client, "fix_info", missing)
    app = open_fix(start())
    assert "not set up" in app.warning[0].value
