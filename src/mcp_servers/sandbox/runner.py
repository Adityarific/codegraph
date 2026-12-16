"""Run a repository's tests in a Docker container (CLAUDE.md rule 3).

The source is the pinned commit (git archive) with the proposed changes written on top.
It is mounted read-only. The container has no network, a read-only file system, 512 MB
of memory, one CPU, at most 256 processes, no Linux capabilities, a non-root user and a
time limit, and it runs one fixed command: copy the source to /tmp, install it with no
dependencies and no index (offline) into a venv in /tmp, then run pytest. Nothing
about the command comes from the model.
"""

import re
import shutil
import subprocess
import tarfile
import time
import uuid
from io import BytesIO
from pathlib import Path

from src.ingestion.clone import COMMIT
from src.masking import mask_secrets

IMAGE = "codegraph-sandbox:1"
TIMEOUT = 180  # seconds for the whole run
MAX_FILES = 10
MAX_FILE_BYTES = 200_000
MAX_OUTPUT_LINES = 80
WORK_ROOT = Path("data/sandbox")  # under the home folder, so Colima can mount it
SAFE_PATH = re.compile(r"^[\w.-]+(/[\w.-]+)*$")
TEST_COMMAND = (
    "cp -r /src /tmp/work && cd /tmp/work"
    " && python -m venv --system-site-packages /tmp/venv"
    " && pip install --quiet --no-deps --no-index --no-build-isolation ."
    " && python -m pytest -q -p no:cacheprovider"
)  # pip and python are /tmp/venv's (PATH below): a venv, unlike --user, works when a
#    test changes HOME


class SandboxError(Exception):
    """The run is refused before it starts."""


def check_changes(changes: dict[str, str]) -> None:
    if not changes:
        raise SandboxError("refused: give at least one changed file")
    if len(changes) > MAX_FILES:
        raise SandboxError(f"refused: at most {MAX_FILES} changed files")
    for path, text in changes.items():
        parts = path.split("/")
        if not SAFE_PATH.match(path) or ".." in parts or parts[0] == ".git":
            raise SandboxError(f"refused: path {path!r} must be relative, like src/pkg/a.py")
        if len(text.encode()) > MAX_FILE_BYTES:
            raise SandboxError(f"refused: {path} is too big")


def prepare_source(repo_dir: Path, commit: str, changes: dict[str, str], dest: Path) -> Path:
    """The files of `commit` (not the working copy) plus the changes, in `dest`."""
    check_changes(changes)
    if not COMMIT.match(commit):
        raise SandboxError("refused: not a commit hash")
    archive = subprocess.run(["git", "-C", str(repo_dir), "archive", "--format=tar", commit],
                             check=True, capture_output=True, timeout=60).stdout
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=BytesIO(archive)) as tar:
        tar.extractall(dest, filter="data")
    for path, text in changes.items():
        (dest / path).parent.mkdir(parents=True, exist_ok=True)
        (dest / path).write_text(text, encoding="utf-8")
    return dest


def docker_command(name: str, source: Path) -> list[str]:
    return [
        "docker", "run", "--rm", "--name", name,
        "--network", "none",
        "--read-only", "--tmpfs", "/tmp:rw,exec,size=256m",
        "--memory", "512m", "--memory-swap", "512m", "--cpus", "1", "--pids-limit", "256",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", "1000:1000", "--env", "HOME=/tmp/home",
        "--env", "PATH=/tmp/venv/bin:/usr/local/bin:/usr/bin:/bin",
        "--env", "PYTHONDONTWRITEBYTECODE=1",
        "--volume", f"{source.resolve()}:/src:ro",
        IMAGE, "sh", "-c", TEST_COMMAND,
    ]


def summary_line(output: str) -> str:
    """pytest's last line, e.g. '1 failed, 4 passed in 0.1s', without the ===."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1].strip("= ") if lines else "(no output)"


def run_tests(repo_dir: Path, commit: str, changes: dict[str, str],
              work_root: Path = WORK_ROOT, timeout: int = TIMEOUT) -> dict:
    """Run the fixed test command on the pinned commit plus `changes`."""
    name = f"codegraph-sandbox-{uuid.uuid4().hex[:12]}"
    source = prepare_source(repo_dir, commit, changes, Path(work_root) / name)
    started = time.monotonic()
    timed_out = False
    try:
        done = subprocess.run(docker_command(name, source), capture_output=True, text=True,
                              timeout=timeout)
        output, exit_code = done.stdout + done.stderr, done.returncode
    except subprocess.TimeoutExpired as error:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, timeout=60)
        timed_out, exit_code = True, -1
        output = (error.stdout or b"").decode(errors="replace") if isinstance(
            error.stdout, bytes) else (error.stdout or "")
        output += f"\nKilled: the tests ran longer than {timeout} seconds."
    finally:
        shutil.rmtree(source, ignore_errors=True)
    output = mask_secrets(output)
    return {
        "passed": exit_code == 0 and not timed_out,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "summary": summary_line(output),
        "output_tail": "\n".join(output.splitlines()[-MAX_OUTPUT_LINES:]),
        "seconds": round(time.monotonic() - started, 1),
    }
