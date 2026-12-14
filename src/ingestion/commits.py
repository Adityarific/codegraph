"""Read a repository's git history up to its pinned commit, using the git command.

Each commit keeps its sha, author name (no email), date, first line of the message,
the files it changed, and the files it renamed (old path, new path). Merge commits are
skipped: git lists no files for them, and the real changes are in the ordinary commits.

Commit messages are text from the repository: they are stored as data, never
followed as instructions.
"""

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from src.ingestion.clone import COMMIT

SEP = "\x1f"  # between fields of one commit
END = "\x1e"  # before each commit
LOG_FORMAT = "%x1e%H%x1f%an%x1f%aI%x1f%s"  # sha, author, ISO date, subject


@dataclass
class CommitInfo:
    sha: str
    author: str
    date: str  # ISO 8601, e.g. 2026-01-02T10:00:00+05:30
    message: str  # first line only
    files: list[str] = field(default_factory=list)  # paths as they were in this commit
    renames: list[tuple[str, str]] = field(default_factory=list)  # (old path, new path)


def _read_file_line(line: str, commit: CommitInfo) -> None:
    """One `--name-status` line: 'M<TAB>a.py', 'D<TAB>a.py', 'R096<TAB>old.py<TAB>new.py'."""
    parts = line.split("\t")
    status = parts[0]
    if status.startswith("R"):
        commit.renames.append((parts[1], parts[2]))
    commit.files.append(parts[-1])  # for renames and copies, the new path


def parse_git_log(text: str) -> list[CommitInfo]:
    """Turn `git log --format=LOG_FORMAT --name-status` output into CommitInfo objects."""
    commits = []
    for chunk in text.split(END):
        if not chunk.strip():
            continue
        lines = chunk.split("\n")
        sha, author, date, message = lines[0].split(SEP, 3)
        commit = CommitInfo(sha, author, date, message)
        for line in lines[1:]:
            if line.strip():
                _read_file_line(line, commit)
        commits.append(commit)
    return commits


def read_commits(repo_dir: str | Path, pinned_commit: str) -> list[CommitInfo]:
    """All non-merge commits reachable from `pinned_commit`, newest first."""
    if not COMMIT.match(pinned_commit):
        raise ValueError(f"not a commit hash: {pinned_commit!r}")
    command = [
        "git", "-c", "core.quotePath=false", "log", "--no-merges", "--name-status", "-M",
        f"--format={LOG_FORMAT}", pinned_commit, "--",
    ]
    result = subprocess.run(command, cwd=repo_dir, check=True, capture_output=True, text=True)
    return parse_git_log(result.stdout)
