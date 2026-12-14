"""Parse every Python file in a repository folder.

Usage: python -m src.ingestion.parse_repo data/repos/psf__requests

Each file becomes a FileInfo with its functions (and their calls), classes, imports
and test functions. Files that cannot be parsed are listed in `skipped` instead of
stopping the run. Matching call names to real functions happens later, when loading
the graph.
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path

from src.ingestion.parse_python import ClassInfo, FunctionInfo, ImportInfo, parse_module

SKIP_FOLDERS = {"venv", "env", "build", "dist", "node_modules", "site-packages", "__pycache__"}


@dataclass
class FileInfo:
    path: str  # relative to the repository root, with forward slashes
    functions: list[FunctionInfo]
    classes: list[ClassInfo]
    imports: list[ImportInfo]
    test_names: list[str]  # functions that are tests (see docs/schema.md)


@dataclass
class SkippedFile:
    path: str
    reason: str


@dataclass
class RepoInfo:
    files: list[FileInfo] = field(default_factory=list)
    skipped: list[SkippedFile] = field(default_factory=list)


def is_test_file(path: str) -> bool:
    """test_*.py or *_test.py, the files pytest collects by default."""
    name = Path(path).name
    return name.startswith("test_") or name.endswith("_test.py")


def is_test_code(path: str) -> bool:
    """A test file, conftest.py, or any file inside a `tests` or `test` folder.

    Helpers there (fake servers, fixtures) serve the tests, not the library, so the
    retrievers leave them out of normal results.
    """
    parts = Path(path).parts
    return (
        is_test_file(path)
        or parts[-1] == "conftest.py"
        or any(part in ("tests", "test") for part in parts[:-1])
    )


def is_test_function(qualified_name: str) -> bool:
    return qualified_name.split(".")[-1].startswith("test_")


def _should_skip(relative: Path) -> bool:
    folders = relative.parts[:-1]
    return any(part.startswith(".") or part in SKIP_FOLDERS for part in folders)


def python_files(root: Path) -> list[Path]:
    """All .py files under root, as sorted relative paths, without skipped folders."""
    found = (path.relative_to(root) for path in root.rglob("*.py") if path.is_file())
    return sorted(path for path in found if not _should_skip(path))


def parse_one(root: Path, relative: Path) -> FileInfo:
    path = relative.as_posix()
    module = parse_module((root / relative).read_text(encoding="utf-8"))
    tests = []
    if is_test_file(path):
        tests = [f.name for f in module.functions if is_test_function(f.name)]
    return FileInfo(path, module.functions, module.classes, module.imports, tests)


def parse_repo(root: str | Path) -> RepoInfo:
    root = Path(root)
    result = RepoInfo()
    for relative in python_files(root):
        try:
            result.files.append(parse_one(root, relative))
        except (SyntaxError, UnicodeDecodeError) as error:
            reason = f"{type(error).__name__}: {error}"
            result.skipped.append(SkippedFile(relative.as_posix(), reason))
    return result


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        raise SystemExit("usage: python -m src.ingestion.parse_repo REPO_FOLDER")
    result = parse_repo(args[0])
    files = result.files
    print(f"files: {len(files)}  skipped: {len(result.skipped)}")
    print(f"functions: {sum(len(f.functions) for f in files)}")
    print(f"classes: {sum(len(f.classes) for f in files)}")
    print(f"calls: {sum(len(fn.calls) for f in files for fn in f.functions)}")
    print(f"imports: {sum(len(f.imports) for f in files)}")
    print(f"tests: {sum(len(f.test_names) for f in files)}")
    for skipped in result.skipped:
        print(f"skipped {skipped.path}: {skipped.reason}")


if __name__ == "__main__":
    main()
