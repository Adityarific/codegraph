"""Clone the chosen repositories at their pinned commits, using the git command.

Usage: python -m src.ingestion.clone      (reads eval/repos.toml, clones into data/repos/)

Names and commits are checked before they reach git, and `--` separates options from
the URL, so a strange name cannot be read by git as an option.
"""

import re
import subprocess
import tomllib
from pathlib import Path

REPO_LIST = Path("eval/repos.toml")
CLONE_DIR = Path("data/repos")

NAME_PART = re.compile(r"^[A-Za-z0-9_.-]+$")
COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


def github_url(name: str) -> str:
    """'owner/name' -> 'https://github.com/owner/name.git', or ValueError."""
    parts = name.split("/")
    valid = len(parts) == 2 and all(
        NAME_PART.match(part) and not part.startswith(("-", ".")) for part in parts
    )
    if not valid:
        raise ValueError(f"not a GitHub repository name (owner/name): {name!r}")
    return f"https://github.com/{name}.git"


def _git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def current_commit(dest: Path) -> str:
    return _git("rev-parse", "HEAD", cwd=dest)


def clone_repo(source: str, commit: str, dest: Path) -> None:
    """Make `dest` a clone of `source` checked out at `commit`. Safe to run again."""
    if not COMMIT.match(commit):
        raise ValueError(f"not a commit hash: {commit!r}")
    dest = Path(dest)
    if not (dest / ".git").exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "-q", "--", source, str(dest))
    if current_commit(dest) != commit:
        _git("fetch", "-q", "origin", cwd=dest)
        _git("checkout", "-q", "--detach", commit, cwd=dest)


def load_repo_list(path: Path = REPO_LIST) -> list[dict]:
    with open(path, "rb") as file:
        return tomllib.load(file)["repo"]


def clone_path(name: str) -> Path:
    """'psf/requests' -> data/repos/psf__requests"""
    return CLONE_DIR / name.replace("/", "__")


def main() -> None:
    for repo in load_repo_list():
        dest = clone_path(repo["name"])
        clone_repo(github_url(repo["name"]), repo["commit"], dest)
        print(f"{repo['name']}: {dest} at {current_commit(dest)[:12]}")


if __name__ == "__main__":
    main()
