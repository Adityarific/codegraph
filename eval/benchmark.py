"""Load and check the benchmark questions in eval/questions/benchmark.toml.

Each question has a hand-checked answer and the things a correct answer must cite:
function ids (`must_cite`), key lines (`lines`, as "path:line") and, for history
questions, commit hashes (`commits`). `hard = true` marks questions the graph or the
search is known to struggle with; the note says why. Phase 6 scores every setup on
these questions.
"""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from src.ingestion.clone import load_repo_list

QUESTIONS_FILE = Path("eval/questions/benchmark.toml")
KINDS = ("locate", "callers", "impact", "explain", "tests", "history")
LINE = re.compile(r"^[\w./-]+\.py:\d+$")
REQUIRED = ("id", "repo", "kind", "question", "answer")


class BenchmarkError(ValueError):
    pass


@dataclass(frozen=True)
class Question:
    id: str
    repo: str
    kind: str
    question: str
    answer: str
    must_cite: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    commits: list[str] = field(default_factory=list)
    hard: bool = False
    note: str = ""


def _check(raw: dict, repos: list[str]) -> Question:
    name = raw.get("id", "?")
    for key in REQUIRED:
        if not str(raw.get(key, "")).strip():
            raise BenchmarkError(f"{name}: missing {key}")
    question = Question(**raw)
    if question.kind not in KINDS:
        raise BenchmarkError(f"{name}: kind must be one of {KINDS}")
    if question.repo not in repos:
        raise BenchmarkError(f"{name}: unknown repo {question.repo}")
    if not question.must_cite and not question.commits:
        raise BenchmarkError(f"{name}: must cite at least one function or commit")
    for function_id in question.must_cite:
        if "::" not in function_id:
            raise BenchmarkError(f"{name}: not a function id: {function_id}")
    for line in question.lines:
        if not LINE.match(line):
            raise BenchmarkError(f"{name}: line must look like path.py:12, got {line}")
    return question


def load_questions(path: Path = QUESTIONS_FILE, repos: list[str] | None = None) -> list[Question]:
    if repos is None:
        repos = [entry["name"] for entry in load_repo_list()]
    with open(path, "rb") as file:
        raw_questions = tomllib.load(file).get("question", [])
    questions = [_check(raw, repos) for raw in raw_questions]
    ids = [q.id for q in questions]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise BenchmarkError(f"duplicate ids: {duplicates}")
    return questions
