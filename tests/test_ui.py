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
    monkeypatch.setattr(client, "get_code", lambda url, repo, path, start, end: {
        "lines": [[6, "def g():"], [7, "    f()"]], "url": "https://github.com/x/blob/abc/b.py#L7"})
    monkeypatch.setattr(client, "get_graph", lambda url, repo, cites: {
        "nodes": [{"id": "b.py::g", "role": "cited"}, {"id": "a.py::f", "role": "linked"}],
        "edges": [{"from": "b.py::g", "to": "a.py::f", "kind": "calls"}]})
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


# --- verifiable answers, examples, pages ---------------------------------------------

def test_answer_shows_the_cited_code_and_a_github_link(fake_backend):
    app = start()
    app.chat_input[0].set_value("Who calls f?").run()
    assert any("b.py:7" in e.label for e in app.expander)
    assert any("▶   7 |     f()" in c.value for c in app.code)
    assert any("github.com" in m.value for m in app.markdown)
    assert any(m.label == "Checked citations" and m.value == "1" for m in app.metric)


def test_answer_shows_the_code_graph(fake_backend):
    app = start()
    app.chat_input[0].set_value("Who calls f?").run()
    assert any("Code graph" in e.label for e in app.expander)


def test_example_question_is_asked_on_click(fake_backend):
    app = start()
    app.button(key="example-0").click().run()
    assert fake_backend == [("psf/requests", "Which functions call extract_cookies_to_jar?")]


def test_fix_shows_the_steps(fake_fixer):
    app = propose(open_fix(start()))
    text = " ".join(m.value for m in app.markdown)
    assert "✅" in text and "⏳" in text and "Your approval" in text


def test_fix_result_shows_the_sandbox_output(fake_fixer, monkeypatch):
    monkeypatch.setattr(client, "reply_fix", lambda *a: {**OPENED, "test_output": "9 passed"})
    app = propose(open_fix(start()))
    app.text_input(key="approver").input("aditya").run()
    app.button(key="approve").click().run()
    assert any("Sandbox test output" in e.label for e in app.expander)


def go(app, page):
    app.sidebar.radio[0].set_value(page).run()
    return app


def test_repositories_page_shows_services_and_counts(fake_backend, monkeypatch):
    monkeypatch.setattr(client, "status", lambda url: {
        "services": {"neo4j": True, "qdrant": True, "ollama": False, "model": "m"},
        "repos": [{"repo": "psf/requests", "commit": "76dfda3dbbe3", "functions": 691,
                   "tests": 347, "calls": 478, "summaries": 691, "vectors": 691}]})
    app = go(start(), "Repositories")
    values = {m.label: m.value for m in app.metric}
    assert values["Neo4j"].startswith("up") and values["Ollama"].startswith("down")
    assert len(app.dataframe) == 1


def test_safety_page_shows_the_audit_log(fake_backend, monkeypatch):
    monkeypatch.setattr(client, "audit", lambda url: [
        {"time": "t2", "event": "tool", "tool": "edit_file", "outcome": "refused",
         "reason": "no approval"},
        {"time": "t1", "event": "approved", "approved_by": "aditya"}])
    app = go(start(), "Safety")
    values = {m.label: m.value for m in app.metric}
    assert values["Approvals"] == "1" and values["Refused writes"] == "1"
    assert len(app.dataframe) == 1


def test_results_page_shows_the_table_and_chart(fake_backend, monkeypatch):
    setup = {"setup": "vector", "questions": 40, "fully_correct": 10, "must_cite_recall": 0.3,
             "retrieval_recall": 0.5, "valid_citations": 0.9, "on_target": 0.4,
             "seconds": 12.0, "tool_rounds": 0.0}
    monkeypatch.setattr(client, "results", lambda url: {
        "setups": [setup], "by_kind": {"callers": {"vector": 0.3}}, "files": ["b.json"]})
    app = go(start(), "Results")
    assert len(app.dataframe) == 2


def test_results_page_without_results(fake_backend, monkeypatch):
    monkeypatch.setattr(client, "results", lambda url: {"setups": [], "by_kind": {},
                                                        "files": []})
    app = go(start(), "Results")
    assert "No benchmark results yet" in app.info[0].value
