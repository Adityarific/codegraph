"""The benchmark questions file: its shape, and that every cited thing really exists."""

import pytest

from eval.benchmark import KINDS, QUESTIONS_FILE, BenchmarkError, load_questions
from src.ingestion.clone import clone_path, load_repo_list

GOOD = '''
[[question]]
id = "q01"
repo = "psf/requests"
kind = "locate"
question = "Where?"
answer = "Here."
must_cite = ["src/a.py::f"]
lines = ["src/a.py:3"]
'''


def write(tmp_path, text):
    path = tmp_path / "questions.toml"
    path.write_text(text)
    return path


def test_reads_a_question(tmp_path):
    [q] = load_questions(write(tmp_path, GOOD), repos=["psf/requests"])
    assert (q.id, q.repo, q.kind, q.question, q.answer) == (
        "q01", "psf/requests", "locate", "Where?", "Here.")
    assert q.must_cite == ["src/a.py::f"]
    assert q.lines == ["src/a.py:3"]
    assert q.commits == []
    assert q.hard is False


@pytest.mark.parametrize(
    "change, message",
    [
        (('kind = "locate"', 'kind = "guess"'), "kind"),
        (('repo = "psf/requests"', 'repo = "x/y"'), "repo"),
        (('answer = "Here."\n', ""), "answer"),
        (('must_cite = ["src/a.py::f"]', "must_cite = []"), "cite"),
        (('lines = ["src/a.py:3"]', 'lines = ["src/a.py"]'), "line"),
        (('must_cite = ["src/a.py::f"]', 'must_cite = ["src/a.py"]'), "function id"),
    ],
)
def test_bad_question_is_refused(tmp_path, change, message):
    with pytest.raises(BenchmarkError, match=message):
        load_questions(write(tmp_path, GOOD.replace(*change)), repos=["psf/requests"])


def test_duplicate_ids_are_refused(tmp_path):
    with pytest.raises(BenchmarkError, match="duplicate"):
        load_questions(write(tmp_path, GOOD + GOOD), repos=["psf/requests"])


def test_real_benchmark_file_is_valid():
    questions = load_questions(QUESTIONS_FILE)
    assert len(questions) >= 10
    assert {q.repo for q in questions} == {e["name"] for e in load_repo_list()}
    assert len({q.kind for q in questions}) >= 4  # a mix of question kinds
    assert all(q.kind in KINDS for q in questions)


@pytest.mark.integration
def test_everything_cited_exists_at_the_pinned_commit():
    from src.config import load_settings
    from src.mcp_servers.codegraph.queries import connect, function_exists

    questions = load_questions(QUESTIONS_FILE)
    with connect(load_settings()) as driver:
        for q in questions:
            for function_id in q.must_cite:
                assert function_exists(driver, q.repo, function_id), (q.id, function_id)
            for sha in q.commits:
                records, _, _ = driver.execute_query(
                    "MATCH (c:Commit {repo: $repo, sha: $sha}) RETURN count(c) AS n",
                    repo=q.repo, sha=sha,
                )
                assert records[0]["n"] == 1, (q.id, sha)
            for cited in q.lines:
                path, line = cited.rsplit(":", 1)
                file = clone_path(q.repo) / path
                assert file.is_file(), (q.id, cited)
                assert int(line) <= len(file.read_text().splitlines()), (q.id, cited)
