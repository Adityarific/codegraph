"""Pure helpers of the Streamlit screen: citations, code view, graph picture, fix steps."""

import pytest

from ui.parts import (
    FIX_STEPS,
    code_view,
    fix_progress,
    graph_dot,
    short_name,
    split_citation,
)


@pytest.mark.parametrize("citation, expected", [
    ("src/a.py:12", ("src/a.py", 12, 12)),
    ("src/a.py:12-14", ("src/a.py", 12, 14)),
])
def test_split_citation(citation, expected):
    assert split_citation(citation) == expected


def test_code_view_marks_the_cited_lines():
    text = code_view([[11, "a = 1"], [12, "b = 2"], [13, "c = 3"]], 12, 12)
    assert text.splitlines() == ["   11 | a = 1", "▶  12 | b = 2", "   13 | c = 3"]


def test_short_name_keeps_the_function_name_only():
    assert short_name("src/dotenv/main.py::DotEnv.dict") == "DotEnv.dict"


def test_graph_dot_draws_cited_linked_and_test_nodes_and_edges():
    graph = {"nodes": [{"id": "a.py::f", "role": "cited"}, {"id": "b.py::g", "role": "linked"},
                       {"id": "tests/t.py::test_f", "role": "test"}],
             "edges": [{"from": "b.py::g", "to": "a.py::f", "kind": "calls"},
                       {"from": "tests/t.py::test_f", "to": "a.py::f", "kind": "tests"}]}
    dot = graph_dot(graph)
    assert dot.startswith("digraph")
    assert '"a.py::f" [label="f"' in dot and "fillcolor" in dot
    assert '"b.py::g" -> "a.py::f" [label="calls"' in dot
    assert '"tests/t.py::test_f" -> "a.py::f" [label="tests"' in dot


def test_graph_dot_escapes_quotes():
    graph = {"nodes": [{"id": 'a.py::"f"', "role": "cited"}], "edges": []}
    assert '\\"f\\"' in graph_dot(graph)


@pytest.mark.parametrize("status, expected", [
    ("waiting_for_approval", ["done", "done", "current", "todo", "todo"]),
    ("pr_opened", ["done", "done", "done", "done", "done"]),
    ("rejected", ["done", "done", "failed", "todo", "todo"]),
    ("no_fix", ["done", "failed", "todo", "todo", "todo"]),
    ("tests_failed", ["done", "done", "done", "failed", "todo"]),
    ("write_failed", ["done", "done", "done", "done", "failed"]),
])
def test_fix_progress_marks_each_step(status, expected):
    assert [state for _, state in fix_progress(status)] == expected
    assert [step for step, _ in fix_progress(status)] == FIX_STEPS
