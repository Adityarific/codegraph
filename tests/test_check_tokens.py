"""The token check: both GitHub tokens have only the rights CodeGraph needs."""

from src.check_tokens import can_write, check, token_kind
from src.mcp_servers.github.client import GitHubError

TARGET = "me/python-dotenv"
OTHER = "me/other"


class FakeGitHub:
    """Answers a write probe with 422 (allowed, body invalid) or 403 (not allowed)."""

    def __init__(self, writable: set[tuple[str, str]]):
        self.writable = writable
        self.sent = []

    def send_json(self, method, path, body):
        self.sent.append((method, path, body))
        repo = "/".join(path.split("/")[2:4])
        what = "contents" if path.endswith("git/refs") else "pull_requests"
        status = 422 if (repo, what) in self.writable else 403
        raise GitHubError(status, "probe")


def test_token_kinds():
    assert token_kind("github_pat_abc") == "fine-grained"
    assert token_kind("ghp_abc") == "classic"
    assert token_kind("") == "missing"


def test_a_probe_never_names_a_real_commit():
    client = FakeGitHub(set())
    can_write(client, TARGET, "contents")
    method, path, body = client.sent[0]
    assert (method, path) == ("POST", f"/repos/{TARGET}/git/refs")
    assert body["sha"] == "0" * 40  # no such commit, so nothing can be created


def test_can_write_reads_the_status():
    client = FakeGitHub({(TARGET, "pull_requests")})
    assert can_write(client, TARGET, "pull_requests") is True
    assert can_write(client, OTHER, "pull_requests") is False


def minimal():
    read = FakeGitHub(set())
    write = FakeGitHub({(TARGET, "contents"), (TARGET, "pull_requests")})
    return read, write


def test_minimal_tokens_pass_every_check():
    read, write = minimal()
    results = check(read, write, "github_pat_r", "github_pat_w", TARGET, [OTHER])
    assert all(ok for ok, _ in results), results


def test_a_read_token_that_can_write_fails():
    _, write = minimal()
    read = FakeGitHub({(OTHER, "contents")})
    results = check(read, write, "github_pat_r", "github_pat_w", TARGET, [OTHER])
    failed = [text for ok, text in results if not ok]
    assert failed == ["read token cannot change code in me/other"]


def test_a_write_token_for_all_repos_fails():
    read, _ = minimal()
    write = FakeGitHub({(r, w) for r in (TARGET, OTHER) for w in ("contents", "pull_requests")})
    results = check(read, write, "github_pat_r", "github_pat_w", TARGET, [OTHER])
    failed = [text for ok, text in results if not ok]
    assert failed == ["write token cannot change code in me/other",
                      "write token cannot open pull requests in me/other"]


def test_a_classic_token_fails():
    read, write = minimal()
    results = check(read, write, "ghp_r", "github_pat_w", TARGET, [OTHER])
    assert (False, "read token is fine-grained (it is classic)") in results


def test_messages_never_contain_a_token():
    read, write = minimal()
    results = check(read, write, "github_pat_SECRETR", "github_pat_SECRETW", TARGET, [OTHER])
    assert not any("SECRET" in text for _, text in results)
