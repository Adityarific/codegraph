import pytest

from src.ingestion.parse_repo import is_test_code, is_test_file, parse_repo


def write(root, path, text):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


@pytest.fixture
def repo(tmp_path):
    write(tmp_path, "src/pkg/__init__.py", "")
    write(
        tmp_path,
        "src/pkg/store.py",
        "import os\n\nclass Store:\n    def save(self):\n        os.sync()\n\n"
        "def test_like_name():\n    pass\n",
    )
    write(
        tmp_path,
        "tests/test_store.py",
        "from pkg.store import Store\n\ndef helper():\n    return Store()\n\n"
        "def test_save():\n    helper().save()\n\n"
        "class TestStore:\n    def test_again(self):\n        pass\n",
    )
    write(tmp_path, ".venv/lib/skip_me.py", "def hidden(): pass\n")
    write(tmp_path, "venv/skip_me.py", "def hidden(): pass\n")
    write(tmp_path, "build/lib/skip_me.py", "def hidden(): pass\n")
    return tmp_path


def by_path(result):
    return {file.path: file for file in result.files}


def test_finds_python_files_with_relative_sorted_paths(repo):
    result = parse_repo(repo)
    assert [file.path for file in result.files] == [
        "src/pkg/__init__.py",
        "src/pkg/store.py",
        "tests/test_store.py",
    ]


def test_carries_functions_classes_and_imports(repo):
    store = by_path(parse_repo(repo))["src/pkg/store.py"]
    assert [function.name for function in store.functions] == ["Store.save", "test_like_name"]
    assert [cls.name for cls in store.classes] == ["Store"]
    assert [(i.module, i.line) for i in store.imports] == [("os", 1)]


def test_marks_test_functions_only_in_test_files(repo):
    files = by_path(parse_repo(repo))
    assert files["tests/test_store.py"].test_names == ["test_save", "TestStore.test_again"]
    assert files["src/pkg/store.py"].test_names == []


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/test_store.py", True),
        ("pkg/store_test.py", True),
        ("test_x.py", True),
        ("pkg/testing.py", False),
        ("pkg/contest.py", False),
        ("tests/conftest.py", False),
    ],
)
def test_is_test_file(path, expected):
    assert is_test_file(path) is expected


def test_broken_files_are_skipped_not_fatal(repo):
    write(repo, "src/pkg/broken.py", "def broken(:\n")
    (repo / "src/pkg/binary.py").write_bytes(b"\xff\xfe\x00")
    result = parse_repo(repo)
    assert {skip.path for skip in result.skipped} == {"src/pkg/binary.py", "src/pkg/broken.py"}
    assert "src/pkg/store.py" in by_path(result)


@pytest.mark.parametrize(
    "path, expected",
    [
        ("tests/test_a.py", True),
        ("tests/utils.py", True),  # helper inside a tests folder
        ("tests/testserver/server.py", True),
        ("src/pkg/test/helpers.py", True),
        ("conftest.py", True),
        ("pkg/a_test.py", True),
        ("src/pkg/testing.py", False),  # a module named testing is library code
        ("src/pkg/contest.py", False),
        ("src/pkg/models.py", False),
    ],
)
def test_is_test_code(path, expected):
    assert is_test_code(path) is expected
