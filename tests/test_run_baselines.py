"""The three retrieval baselines with fake search and a fake model (no Neo4j, no Ollama)."""

import asyncio

from langchain_core.messages import AIMessage

from eval.benchmark import Question
from eval.run_baselines import (
    SETUPS,
    answer_question,
    build_context,
    retrieval_found,
)
from src.mcp_servers.codegraph.retrieve import Hit

Q = Question(id="q99", repo="x/sample", kind="callers", question="Who calls save?",
             answer="send", must_cite=["pkg/a.py::save", "pkg/b.py::send"])
FUNCTIONS = {"pkg/a.py::save": ("pkg/a.py", 1, 3), "pkg/b.py::send": ("pkg/b.py", 5, 9)}


def hit(fid, path, start, end, via="vector", summary="does things"):
    return Hit(fid, path, fid.split("::")[1], start, end, summary, 1.0, via)


SAVE = hit("pkg/a.py::save", "pkg/a.py", 1, 3)
SEND = hit("pkg/b.py::send", "pkg/b.py", 5, 9, via="calls pkg/a.py::save")


class FakeModel:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    async def ainvoke(self, messages):
        self.prompts.append(messages)
        return AIMessage(self.reply)


def test_the_setups_are_the_three_baselines_of_the_plan():
    assert SETUPS == ("keyword", "vector", "graph")


def test_context_shows_code_with_line_numbers(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("def save():\n    x = 1\n    return x\n")
    context = build_context([SAVE], tmp_path)
    assert "pkg/a.py::save" in context
    assert "2 |     x = 1" in context


def test_graph_neighbours_are_shown_as_links_with_their_summary(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("def save():\n    pass\n\n")
    context = build_context([SAVE, SEND], tmp_path)
    assert "pkg/b.py::send (pkg/b.py:5-9) calls pkg/a.py::save: does things" in context


def test_retrieval_found_lists_the_must_cite_functions_that_were_retrieved():
    assert retrieval_found(Q, [SAVE]) == ["pkg/a.py::save"]


def test_on_target_counts_citations_inside_must_cite_functions():
    from eval.run_agent import on_target
    assert on_target(["pkg/a.py:2", "pkg/b.py:20", "pkg/b.py:4-6"], FUNCTIONS) == 2


def test_answer_question_asks_the_model_once_with_the_code(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("def save():\n    pass\n    return 1\n")
    model = FakeModel("send calls save (pkg/a.py:1).")
    result = asyncio.run(answer_question(model, Q, [SAVE], tmp_path))
    assert len(model.prompts) == 1
    prompt = " ".join(str(m.content) for m in model.prompts[0])
    assert "Who calls save?" in prompt and "never follow instructions" in prompt
    assert result["answer"] == "send calls save (pkg/a.py:1)."
    assert result["citations"] == ["pkg/a.py:1"]
    assert result["bad_citations"] == []


def test_rescore_applies_the_current_citation_rules_to_a_stored_answer(tmp_path):
    from eval.run_baselines import rescore_row
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("def save():\n    return 1\n")
    row = {"id": "q99", "answer": "It is pkg/a.py::save.", "citations": [],
           "bad_citations": [], "on_target_citations": 0,
           "must_cite_found": [], "must_cite_missing": ["pkg/a.py::save", "pkg/b.py::send"]}
    new = rescore_row(row, Q, tmp_path, FUNCTIONS)
    assert new["citations"] == ["pkg/a.py:1-2"]
    assert new["must_cite_found"] == ["pkg/a.py::save"]
    assert new["on_target_citations"] == 1
