"""Read-only views for the UI: code lines, graph links, status, audit log, results."""

import json

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.info import (
    audit_tail,
    graph_from_rows,
    permalink,
    read_lines,
    results_summary,
)

REPOS = ["psf/requests"]


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("".join(f"line {n}\n" for n in range(1, 21)))
    return tmp_path


def test_read_lines_gives_the_cited_lines_with_some_context(repo):
    lines = read_lines(repo, "pkg/a.py", 5, 6, context=2)
    assert [n for n, _ in lines] == [3, 4, 5, 6, 7, 8]
    assert lines[2] == (5, "line 5")


def test_read_lines_stays_inside_the_file(repo):
    assert [n for n, _ in read_lines(repo, "pkg/a.py", 1, 1, context=3)] == [1, 2, 3, 4]
    assert [n for n, _ in read_lines(repo, "pkg/a.py", 20, 20, context=3)] == [17, 18, 19, 20]


@pytest.mark.parametrize("path", ["../secret.py", "/etc/passwd", "pkg/a.txt", ".env"])
def test_read_lines_refuses_paths_outside_python_files_of_the_repo(repo, path):
    with pytest.raises(ValueError):
        read_lines(repo, path, 1, 1)


def test_read_lines_refuses_a_missing_file(repo):
    with pytest.raises(ValueError):
        read_lines(repo, "pkg/none.py", 1, 1)


def test_permalink_points_at_the_pinned_commit():
    assert permalink("psf/requests", "abc123", "src/x.py", 5, 7) == (
        "https://github.com/psf/requests/blob/abc123/src/x.py#L5-L7")
    assert permalink("psf/requests", "abc123", "src/x.py", 5, 5).endswith("#L5")


def test_audit_tail_returns_the_newest_entries_first(tmp_path):
    log = tmp_path / "audit.jsonl"
    log.write_text("".join(json.dumps({"event": f"e{n}"}) + "\n" for n in range(5)))
    assert [e["event"] for e in audit_tail(log, 2)] == ["e4", "e3"]
    assert audit_tail(tmp_path / "missing.jsonl", 5) == []


def test_graph_from_rows_makes_nodes_and_edges():
    rows = [{"cited": "a.py::f", "other": "b.py::g", "kind": "calls", "incoming": True},
            {"cited": "a.py::f", "other": "a.py::h", "kind": "calls", "incoming": False},
            {"cited": "a.py::f", "other": "tests/t.py::test_f", "kind": "tests",
             "incoming": True}]
    graph = graph_from_rows(rows)
    assert {"id": "a.py::f", "role": "cited"} in graph["nodes"]
    assert {"id": "tests/t.py::test_f", "role": "test"} in graph["nodes"]
    assert {"from": "b.py::g", "to": "a.py::f", "kind": "calls"} in graph["edges"]
    assert {"from": "a.py::f", "to": "a.py::h", "kind": "calls"} in graph["edges"]
    assert {"from": "tests/t.py::test_f", "to": "a.py::f", "kind": "tests"} in graph["edges"]


def result(setup, qid, found, missing):
    return {"setup": setup, "id": qid, "kind": "callers", "seconds": 2.0, "tool_rounds": 0,
            "citations": ["a.py:1"], "bad_citations": [], "on_target_citations": 1,
            "must_cite_found": found, "must_cite_missing": missing, "retrieved": found}


def test_results_summary_uses_the_newest_files(tmp_path):
    (tmp_path / "baselines-2026-12-15-vector.json").write_text(
        json.dumps([result("vector", "q1", [], ["f"])]))
    (tmp_path / "baselines-2026-12-16-keyword-vector-graph.json").write_text(
        json.dumps([result("vector", "q1", ["f"], [])]))
    agent = [{k: v for k, v in result("agent", "q1", ["f"], []).items() if k != "setup"}]
    (tmp_path / "agent-2026-12-16.json").write_text(json.dumps(agent))
    summary = results_summary(tmp_path)
    assert [s["setup"] for s in summary["setups"]] == ["vector", "agent"]
    assert summary["setups"][0]["must_cite_recall"] == 1.0
    assert summary["by_kind"]["callers"]["agent"] == 1.0


def test_results_summary_is_empty_without_results(tmp_path):
    assert results_summary(tmp_path) == {"setups": [], "by_kind": {}, "files": []}


class FakeInfo:
    def __init__(self, root):
        self.root = root

    def code(self, repo, path, start, end):
        return {"repo": repo, "path": path, "lines": read_lines(self.root, path, start, end)}

    def graph(self, repo, citations):
        return {"nodes": [], "edges": [], "citations": citations}

    def status(self):
        return {"services": {"neo4j": True}, "repos": []}

    def audit(self, limit):
        return [{"event": "approved"}][:limit]

    def results(self):
        return {"setups": [], "by_kind": {}, "files": []}


async def no_ask(question, repo):
    raise AssertionError("not used")


@pytest.fixture
def api(repo):
    return TestClient(create_app(no_ask, REPOS, info=FakeInfo(repo)))


def test_code_endpoint_returns_lines(api):
    reply = api.get("/code", params={"repo": "psf/requests", "path": "pkg/a.py",
                                     "start": 2, "end": 2}).json()
    assert [2, "line 2"] in reply["lines"]


def test_code_endpoint_refuses_unknown_repo_and_bad_path(api):
    assert api.get("/code", params={"repo": "x/y", "path": "pkg/a.py", "start": 1,
                                    "end": 1}).status_code == 400
    assert api.get("/code", params={"repo": "psf/requests", "path": "../x.py", "start": 1,
                                    "end": 1}).status_code == 400


def test_graph_status_audit_and_results_endpoints(api):
    graph = api.get("/graph", params={"repo": "psf/requests", "cite": ["a.py:3"]}).json()
    assert graph["citations"] == ["a.py:3"]
    assert api.get("/status").json()["services"] == {"neo4j": True}
    assert api.get("/audit", params={"limit": 1}).json() == [{"event": "approved"}]
    assert api.get("/results").json()["setups"] == []


def test_info_endpoints_are_off_without_info():
    api = TestClient(create_app(no_ask, REPOS))
    assert api.get("/status").status_code == 404
