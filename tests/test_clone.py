"""Cloning at a pinned commit. Uses a local git repo as the source, so no network."""

import subprocess

import pytest

from src.ingestion.clone import clone_repo, current_commit, github_url, load_repo_list


def git(cwd, *args):
    result = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout.strip()


@pytest.fixture
def source(tmp_path):
    """A small git repo with two commits. Returns (path, first_sha, second_sha)."""
    repo = tmp_path / "source"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test")
    (repo / "app.py").write_text("print('v1')\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "first")
    first = git(repo, "rev-parse", "HEAD")
    (repo / "app.py").write_text("print('v2')\n")
    git(repo, "commit", "-q", "-am", "second")
    second = git(repo, "rev-parse", "HEAD")
    return repo, first, second


def test_github_url_for_valid_name():
    assert github_url("psf/requests") == "https://github.com/psf/requests.git"


@pytest.mark.parametrize(
    "bad", ["requests", "psf/requests/extra", "--upload-pack=x/y", "psf/../x", "a b/c", ""]
)
def test_github_url_refuses_bad_names(bad):
    with pytest.raises(ValueError):
        github_url(bad)


def test_clones_at_the_pinned_commit(source, tmp_path):
    repo, first, _ = source
    dest = tmp_path / "out" / "app"
    clone_repo(str(repo), first, dest)
    assert current_commit(dest) == first
    assert (dest / "app.py").read_text() == "print('v1')\n"


def test_second_run_keeps_existing_clone(source, tmp_path):
    repo, first, _ = source
    dest = tmp_path / "app"
    clone_repo(str(repo), first, dest)
    (dest / "marker.txt").write_text("still here")
    clone_repo(str(repo), first, dest)
    assert (dest / "marker.txt").exists()


def test_existing_clone_moves_to_new_pinned_commit(source, tmp_path):
    repo, first, second = source
    dest = tmp_path / "app"
    clone_repo(str(repo), first, dest)
    clone_repo(str(repo), second, dest)
    assert current_commit(dest) == second


def test_unknown_commit_raises(source, tmp_path):
    repo, _, _ = source
    with pytest.raises(subprocess.CalledProcessError):
        clone_repo(str(repo), "0" * 40, tmp_path / "app")


def test_loads_repo_list(tmp_path):
    path = tmp_path / "repos.toml"
    path.write_text('[[repo]]\nname = "psf/requests"\ncommit = "abc"\n')
    assert load_repo_list(path) == [{"name": "psf/requests", "commit": "abc"}]
