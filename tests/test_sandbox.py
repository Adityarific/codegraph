"""The test sandbox (CLAUDE.md rule 3): Docker, no network, limits, one fixed command.

Unit tests check the docker command and the input checks. Integration tests (need
Docker and the sandbox image) run a tiny project and prove the limits hold.
"""

import subprocess
import textwrap

import pytest

from src.mcp_servers.sandbox.runner import (
    IMAGE,
    MAX_OUTPUT_LINES,
    TEST_COMMAND,
    WORK_ROOT,
    SandboxError,
    check_changes,
    docker_command,
    prepare_source,
    run_tests,
    summary_line,
)


def test_docker_command_has_every_limit(tmp_path):
    command = docker_command("codegraph-sandbox-x", tmp_path)
    text = " ".join(command)
    assert command[:3] == ["docker", "run", "--rm"]
    for flag in ["--network none", "--read-only", "--memory 512m", "--memory-swap 512m",
                 "--cpus 1", "--pids-limit 256", "--cap-drop ALL",
                 "--security-opt no-new-privileges", "--user 1000:1000",
                 "--name codegraph-sandbox-x"]:
        assert flag in text
    assert f"{tmp_path}:/src:ro" in text  # the source is mounted read-only
    assert command[-4:] == [IMAGE, "sh", "-c", TEST_COMMAND]  # one fixed command


def test_the_test_command_is_fixed_and_offline():
    assert "pip install" in TEST_COMMAND and "--no-index" in TEST_COMMAND
    assert "--no-deps" in TEST_COMMAND
    assert "python -m pytest" in TEST_COMMAND


@pytest.mark.parametrize("path", ["/etc/passwd", "../x.py", "a/../../x.py", ".git/config",
                                  "src/a b.py", "", "src/"])
def test_unsafe_paths_are_refused(path):
    with pytest.raises(SandboxError, match="path"):
        check_changes({path: "x = 1\n"})


def test_too_many_or_too_big_changes_are_refused():
    with pytest.raises(SandboxError, match="at most"):
        check_changes({f"f{i}.py": "" for i in range(11)})
    with pytest.raises(SandboxError, match="too big"):
        check_changes({"big.py": "x" * 300_000})
    with pytest.raises(SandboxError, match="at least one"):
        check_changes({})


def make_repo(root, files):
    root.mkdir()
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(textwrap.dedent(text))
    run = lambda *args: subprocess.run(["git", "-C", str(root), *args], check=True,  # noqa: E731
                                       capture_output=True)
    run("init", "-q")
    run("add", ".")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()


TINY = {
    "pyproject.toml": """
        [build-system]
        requires = ["setuptools>=77"]
        build-backend = "setuptools.build_meta"
        [project]
        name = "tiny"
        version = "0.1"
        [tool.setuptools.packages.find]
        where = ["src"]
    """,
    "src/tiny/__init__.py": "def add(a, b):\n    return a - b\n",
    "tests/test_tiny.py": "from tiny import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
}


def test_prepare_source_is_the_pinned_commit_plus_changes(tmp_path):
    commit = make_repo(tmp_path / "repo", TINY)
    (tmp_path / "repo" / "uncommitted.py").write_text("not in the commit")
    dest = prepare_source(tmp_path / "repo", commit, {"src/tiny/__init__.py": "X = 1\n"},
                          tmp_path / "work")
    assert (dest / "src/tiny/__init__.py").read_text() == "X = 1\n"
    assert (dest / "tests/test_tiny.py").exists()
    assert not (dest / "uncommitted.py").exists()
    assert not (dest / ".git").exists()


def test_summary_line_is_pytests_last_line():
    output = "....F\nFAILED tests/a.py::t\n===== 1 failed, 4 passed in 0.1s =====\n"
    assert summary_line(output) == "1 failed, 4 passed in 0.1s"
    assert summary_line("pip error\n") == "pip error"


# --- integration: real Docker ---------------------------------------------------------

def image_ready():
    try:
        return subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True,
                              timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def sandbox(tmp_path, changes, **kwargs):
    """Runs under data/sandbox (inside the home folder), because Colima shares only the
    home folder with Docker; a source under the system temp folder would look empty."""
    commit = make_repo(tmp_path / "repo", TINY)
    return run_tests(tmp_path / "repo", commit, changes, **kwargs)


@pytest.mark.integration
@pytest.mark.skipif(not image_ready(), reason=f"build {IMAGE} first")
def test_a_correct_fix_passes(tmp_path):
    result = sandbox(tmp_path, {"src/tiny/__init__.py": "def add(a, b):\n    return a + b\n"})
    assert result["passed"] is True
    assert result["exit_code"] == 0
    assert "1 passed" in result["summary"]


@pytest.mark.integration
@pytest.mark.skipif(not image_ready(), reason=f"build {IMAGE} first")
def test_a_wrong_fix_fails_with_the_pytest_output(tmp_path):
    result = sandbox(tmp_path, {"src/tiny/__init__.py": "def add(a, b):\n    return a * b\n"})
    assert result["passed"] is False
    assert "1 failed" in result["summary"]
    assert "assert 6 == 5" in result["output_tail"]
    assert len(result["output_tail"].splitlines()) <= MAX_OUTPUT_LINES


@pytest.mark.integration
@pytest.mark.skipif(not image_ready(), reason=f"build {IMAGE} first")
def test_there_is_no_network(tmp_path):
    test = ("import socket\n\ndef test_net():\n"
            "    socket.create_connection(('1.1.1.1', 53), timeout=3)\n")
    result = sandbox(tmp_path, {"tests/test_net.py": test})
    assert result["passed"] is False
    assert "Network is unreachable" in result["output_tail"] or "OSError" in result["output_tail"]


@pytest.mark.integration
@pytest.mark.skipif(not image_ready(), reason=f"build {IMAGE} first")
def test_a_test_that_runs_too_long_is_killed(tmp_path):
    test = "import time\n\ndef test_slow():\n    time.sleep(60)\n"
    result = sandbox(tmp_path, {"tests/test_slow.py": test}, timeout=15)
    assert result["timed_out"] is True
    assert result["passed"] is False
    gone = subprocess.run(["docker", "ps", "-aq", "--filter", "name=codegraph-sandbox-"],
                          capture_output=True, text=True).stdout.strip()
    assert gone == ""  # the container was removed


@pytest.mark.integration
@pytest.mark.skipif(not image_ready(), reason=f"build {IMAGE} first")
def test_memory_is_limited(tmp_path):
    test = "def test_big():\n    blob = bytearray(1024 * 1024 * 1024)\n    assert blob\n"
    result = sandbox(tmp_path, {"tests/test_big.py": test})
    assert result["passed"] is False


@pytest.mark.integration
@pytest.mark.skipif(not image_ready(), reason=f"build {IMAGE} first")
def test_the_source_and_the_system_cannot_be_changed(tmp_path):
    test = ("import pytest\n\ndef test_ro():\n"
            "    with pytest.raises(OSError):\n        open('/src/x', 'w')\n"
            "    with pytest.raises(OSError):\n        open('/usr/evil', 'w')\n")
    result = sandbox(tmp_path, {"tests/test_ro.py": test,
                                "src/tiny/__init__.py": "def add(a, b):\n    return a + b\n"})
    assert result["passed"] is True, result["output_tail"]


@pytest.mark.integration
@pytest.mark.skipif(not image_ready(), reason=f"build {IMAGE} first")
def test_runs_leave_no_source_copies_behind(tmp_path):
    before = set(WORK_ROOT.glob("codegraph-sandbox-*")) if WORK_ROOT.exists() else set()
    sandbox(tmp_path, {"src/tiny/__init__.py": "def add(a, b):\n    return a + b\n"})
    assert set(WORK_ROOT.glob("codegraph-sandbox-*")) == before
