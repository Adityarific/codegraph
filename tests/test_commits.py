"""Reading git history. Uses a local temporary git repo, so no network."""

import subprocess

import pytest

from src.ingestion.commits import CommitInfo, parse_git_log, read_commits

SEP, END = "\x1f", "\x1e"


def git(cwd, *args):
    result = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def commit_all(repo, message):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    """Three commits: add app.py + README, change app.py and add util.py, change util.py."""
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "dev@example.com")
    git(tmp_path, "config", "user.name", "Dev One")
    (tmp_path / "app.py").write_text("print(1)\n")
    (tmp_path / "README.md").write_text("hi\n")
    first = commit_all(tmp_path, "Add app\n\nLonger body text.")
    (tmp_path / "app.py").write_text("print(2)\n")
    (tmp_path / "util.py").write_text("x = 1\n")
    second = commit_all(tmp_path, "Change app, add util")
    (tmp_path / "util.py").write_text("x = 2\n")
    third = commit_all(tmp_path, "Change util")
    return tmp_path, first, second, third


def test_parse_git_log_reads_commits_and_files():
    text = (
        f"{END}aaa{SEP}Dev One{SEP}2026-01-02T10:00:00+05:30{SEP}Second\n\nM\ta.py\nA\tb.py\n"
        f"{END}bbb{SEP}Dev Two{SEP}2026-01-01T09:00:00+05:30{SEP}First\n\nD\tc.py\n"
    )
    assert parse_git_log(text) == [
        CommitInfo("aaa", "Dev One", "2026-01-02T10:00:00+05:30", "Second", ["a.py", "b.py"]),
        CommitInfo("bbb", "Dev Two", "2026-01-01T09:00:00+05:30", "First", ["c.py"]),
    ]


def test_parse_git_log_reads_renames():
    text = f"{END}ccc{SEP}Dev{SEP}2026-01-03T00:00:00+00:00{SEP}Move\n\nR096\told/a.py\tsrc/a.py\n"
    commit = parse_git_log(text)[0]
    assert commit.files == ["src/a.py"]
    assert commit.renames == [("old/a.py", "src/a.py")]


def test_parse_git_log_handles_commit_without_files():
    text = f"{END}ccc{SEP}Dev{SEP}2026-01-01T00:00:00+00:00{SEP}Empty\n"
    assert parse_git_log(text)[0].files == []


def test_parse_git_log_of_empty_text():
    assert parse_git_log("") == []


def test_reads_history_newest_first(repo):
    root, first, second, third = repo
    commits = read_commits(root, third)
    assert [c.sha for c in commits] == [third, second, first]
    assert commits[1].files == ["app.py", "util.py"]
    assert commits[0].author == "Dev One"


def test_message_is_first_line_only(repo):
    root, first, _, third = repo
    oldest = read_commits(root, third)[-1]
    assert oldest.sha == first
    assert oldest.message == "Add app"


def test_stops_at_the_pinned_commit(repo):
    root, first, second, _ = repo
    assert [c.sha for c in read_commits(root, second)] == [second, first]


def test_refuses_bad_commit_value(repo):
    root, *_ = repo
    with pytest.raises(ValueError):
        read_commits(root, "--all")


def test_renames_are_reported(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "dev@example.com")
    git(tmp_path, "config", "user.name", "Dev")
    (tmp_path / "a.py").write_text("def a():\n    return 1\n" * 5)
    commit_all(tmp_path, "add")
    (tmp_path / "src").mkdir()
    git(tmp_path, "mv", "a.py", "src/a.py")
    head = commit_all(tmp_path, "move")
    newest = read_commits(tmp_path, head)[0]
    assert newest.renames == [("a.py", "src/a.py")]
