"""LangGraph step that calls read_file through a real MCP connection (a stdio subprocess)."""

import pytest

from src.agent.read_file_demo import read_through_mcp


@pytest.fixture
def root(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("import os\nprint('hi')\n")
    (tmp_path / "secret.txt").write_text("outside the root")
    return project


def test_graph_reads_file_through_mcp(root):
    state = read_through_mcp(root, "app.py")
    assert state["content"] == "1: import os\n2: print('hi')"
    assert state["error"] == ""


def test_refusal_goes_to_error_not_content(root):
    state = read_through_mcp(root, "../secret.txt")
    assert state["content"] == ""
    assert "outside the project root" in state["error"]
