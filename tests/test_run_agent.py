"""Scoring an agent answer against a benchmark question (no services needed)."""

from eval.benchmark import Question
from eval.run_agent import score

FUNCTIONS = {  # function id -> (path, start, end)
    "pkg/a.py::f": ("pkg/a.py", 10, 20),
    "pkg/a.py::g": ("pkg/a.py", 30, 40),
}


def question(**fields):
    base = {"id": "q", "repo": "x/y", "kind": "locate", "question": "?", "answer": "!"}
    return Question(**{**base, **fields})


def test_function_counts_as_cited_when_a_citation_falls_inside_it():
    q = question(must_cite=["pkg/a.py::f", "pkg/a.py::g"])
    found, missing = score(q, "", ["pkg/a.py:12", "pkg/b.py:35"], FUNCTIONS)
    assert found == ["pkg/a.py::f"]
    assert missing == ["pkg/a.py::g"]


def test_citation_range_overlapping_the_function_counts():
    q = question(must_cite=["pkg/a.py::g"])
    found, _ = score(q, "", ["pkg/a.py:25-31"], FUNCTIONS)
    assert found == ["pkg/a.py::g"]


def test_commits_count_when_the_answer_names_them():
    q = question(kind="history", commits=["661970d171d9c3e12e4c789c4768db647d8c4da0",
                                          "cd90742ed94d901759e26766197d0ce7c7bd9c8e"])
    found, missing = score(q, "Changed in 661970d1 and others.", [], FUNCTIONS)
    assert found == ["661970d171d9c3e12e4c789c4768db647d8c4da0"]
    assert missing == ["cd90742ed94d901759e26766197d0ce7c7bd9c8e"]
