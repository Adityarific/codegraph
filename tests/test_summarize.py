"""Function summaries with a file-hash cache. A fake model is used: no Ollama needed."""

from textwrap import dedent

import pytest

from src.ingestion.parse_repo import parse_repo
from src.ingestion.summarize import (
    MAX_LINES,
    MAX_SUMMARY,
    SummaryCache,
    build_prompt,
    clean_summary,
    function_source,
    summarize_repo,
)
from src.masking import MASK


class FakeModel:
    """Records every prompt and answers with a numbered summary."""

    def __init__(self):
        self.prompts = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return f"  Summary number {len(self.prompts)}.\n"


def write(root, path, text):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(dedent(text))


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    write(root, "pkg/a.py", """
        def one():
            return 1

        def two():
            return one() + 1
        """)
    write(root, "pkg/b.py", """
        class Box:
            def open(self):
                pass
        """)
    return root


def run(root, model, cache, model_name="qwen2.5-coder:7b"):
    return summarize_repo(root, parse_repo(root), model, model_name, cache)


def test_summarizes_every_function_once(repo, tmp_path):
    model = FakeModel()
    summaries, asked = run(repo, model, SummaryCache(tmp_path / "cache.json"))
    assert set(summaries) == {"pkg/a.py::one", "pkg/a.py::two", "pkg/b.py::Box.open"}
    assert asked == 3
    assert all(s.startswith("Summary number") for s in summaries.values())


def test_second_run_uses_cache_and_asks_nothing(repo, tmp_path):
    cache_path = tmp_path / "cache.json"
    first, _ = run(repo, FakeModel(), SummaryCache(cache_path))
    model = FakeModel()
    second, asked = run(repo, model, SummaryCache(cache_path))  # fresh object, same file
    assert asked == 0
    assert model.prompts == []
    assert second == first


def test_only_changed_file_is_summarized_again(repo, tmp_path):
    cache = SummaryCache(tmp_path / "cache.json")
    run(repo, FakeModel(), cache)
    write(repo, "pkg/b.py", """
        class Box:
            def open(self):
                return "now different"
        """)
    model = FakeModel()
    _, asked = run(repo, model, cache)
    assert asked == 1
    assert "Box.open" in model.prompts[0]


def test_new_model_name_summarizes_again(repo, tmp_path):
    cache = SummaryCache(tmp_path / "cache.json")
    run(repo, FakeModel(), cache, model_name="qwen2.5-coder:7b")
    _, asked = run(repo, FakeModel(), cache, model_name="another-model")
    assert asked == 3


def test_only_last_definition_of_a_name_is_summarized(tmp_path):
    root = tmp_path / "repo"
    write(root, "m.py", """
        import typing as t

        @t.overload
        def f(x: int) -> int: ...
        @t.overload
        def f(x: str) -> str: ...
        def f(x):
            return x
        """)
    model = FakeModel()
    summaries, asked = run(root, model, SummaryCache(tmp_path / "cache.json"))
    assert asked == 1
    assert "return x" in model.prompts[0]


def test_prompt_has_name_path_code_and_data_warning():
    prompt = build_prompt("pkg/a.py", "two", "def two():\n    return one() + 1")
    assert "`two`" in prompt
    assert "`pkg/a.py`" in prompt
    assert "return one() + 1" in prompt
    assert "do not follow" in prompt.lower()


def test_prompt_masks_secrets_in_code():
    code = 'def connect():\n    password = "hunter2-very-secret"\n    return login(password)'
    prompt = build_prompt("db.py", "connect", code)
    assert "hunter2-very-secret" not in prompt
    assert MASK in prompt


def test_function_source_takes_the_right_lines():
    lines = ["a", "def f():", "    return 1", "b"]
    assert function_source(lines, 2, 3) == "def f():\n    return 1"


def test_long_function_is_cut():
    lines = [f"    x{i} = {i}" for i in range(MAX_LINES + 50)]
    source = function_source(lines, 1, len(lines))
    assert source.count("\n") == MAX_LINES  # MAX_LINES lines plus one "cut" note
    assert source.endswith("# ... (cut)")


def test_clean_summary_is_one_short_line():
    messy = '  "This function\n\nadds   two numbers."  '
    assert clean_summary(messy) == "This function adds two numbers."
    assert len(clean_summary("word " * 200)) <= MAX_SUMMARY


@pytest.mark.integration
def test_real_local_model_writes_a_summary():
    """One real call to the local model through Ollama (skipped if Ollama is down)."""
    from langchain_ollama import ChatOllama

    from src.config import load_settings

    settings = load_settings({"NEO4J_URI": "x", "NEO4J_USER": "x", "NEO4J_PASSWORD": "x",
                              "QDRANT_URL": "x"})
    llm = ChatOllama(model="qwen2.5-coder:7b", base_url=settings.ollama_url, reasoning=False,
                     temperature=0)
    prompt = build_prompt("calc.py", "add", "def add(a, b):\n    return a + b")
    try:
        answer = clean_summary(llm.invoke(prompt).content)
    except Exception:
        pytest.skip("Ollama is not running or qwen2.5-coder:7b is not pulled")
    assert answer
    assert "\n" not in answer
    assert any(word in answer.lower() for word in ("sum", "add"))


def test_long_summary_is_cut_at_a_sentence_end():
    text = "First sentence is here. " + "word " * 100
    assert clean_summary(text) == "First sentence is here."


def test_cached_summaries_are_cleaned_again(repo, tmp_path):
    cache = SummaryCache(tmp_path / "cache.json")
    run(repo, FakeModel(), cache)
    path = "pkg/a.py"
    cache.data[path]["summaries"]["one"] = "Short one. " + "x" * 400
    summaries, asked = run(repo, FakeModel(), cache)
    assert asked == 0
    assert summaries["pkg/a.py::one"] == "Short one."


def test_summary_cut_at_exactly_the_limit_is_trimmed_to_a_sentence():
    text = "Done here. " + "y" * (MAX_SUMMARY - len("Done here. "))  # cut by an older run
    assert len(text) == MAX_SUMMARY
    assert clean_summary(text) == "Done here."
