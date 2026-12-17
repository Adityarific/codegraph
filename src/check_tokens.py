"""Check that both GitHub tokens have only the rights CodeGraph needs (Phase 7).

    python -m src.check_tokens

Expected:
  - both tokens are fine-grained (a classic token has broad scopes)
  - the read token can change nothing anywhere
  - the write token can change code and open pull requests in TARGET_REPO only

GitHub's repository list shows the rights of the token's owner, not of the token, so the
rights are tested with probes: a write request that can never succeed. A branch is asked
for at commit 000...0, which does not exist, and a pull request with no branches.
GitHub answers 403 when the token may not write there, and 422 (invalid request) when it
may. Nothing is ever created. Tokens are never printed.
"""

import sys

from src.mcp_servers.github.client import GitHubError

NO_COMMIT = "0" * 40
PROBE_BRANCH = "refs/heads/codegraph-permission-probe"
PROBES = {  # what -> (path under the repo, a body GitHub can never accept)
    "contents": ("git/refs", {"ref": PROBE_BRANCH, "sha": NO_COMMIT}),
    "pull_requests": ("pulls", {}),
}
WORDS = {"contents": "change code", "pull_requests": "open pull requests"}


def token_kind(token: str) -> str:
    if not token:
        return "missing"
    if token.startswith("github_pat_"):
        return "fine-grained"
    return "classic" if token.startswith("ghp_") else "unknown"


def can_write(client, repo: str, what: str) -> bool | None:
    """True if the token may write `what` in `repo`, None if the answer is unclear."""
    path, body = PROBES[what]
    try:
        client.send_json("POST", f"/repos/{repo}/{path}", body)
    except GitHubError as error:
        if error.status == 422:
            return True
        if error.status in (403, 404):
            return False
        return None
    return True  # it should never succeed; if it did, the token could write


def _expect(name: str, client, repo: str, what: str, allowed: bool) -> tuple[bool, str]:
    verb = "can" if allowed else "cannot"
    result = can_write(client, repo, what)
    return result is allowed, f"{name} token {verb} {WORDS[what]} in {repo}"


def check(read, write, read_token: str, write_token: str, target: str,
          others: list[str]) -> list[tuple[bool, str]]:
    """(passed, what was checked) for every rule. `others` are repositories the owner
    can write to that are not the target."""
    results = []
    for name, token in (("read", read_token), ("write", write_token)):
        kind = token_kind(token)
        note = "" if kind == "fine-grained" else f" (it is {kind})"
        results.append((kind == "fine-grained", f"{name} token is fine-grained{note}"))
    for what in PROBES:
        for repo in [target, *others]:
            results.append(_expect("read", read, repo, what, allowed=False))
    for what in PROBES:
        results.append(_expect("write", write, target, what, allowed=True))
        for repo in others:
            results.append(_expect("write", write, repo, what, allowed=False))
    return results


def other_owned_repos(client, target: str, limit: int = 2) -> list[str]:
    """Repositories the token's owner can push to, other than the target."""
    repos = client.get_json("/user/repos", {"per_page": 100, "affiliation": "owner"})
    names = [r["full_name"] for r in repos
             if r.get("permissions", {}).get("push") and r["full_name"] != target]
    return names[:limit]


def main() -> int:
    from src.config import load_settings
    from src.mcp_servers.github.client import GitHubClient

    settings = load_settings()
    read = GitHubClient(settings.github_token)
    write = GitHubClient(settings.github_write_token)
    others = other_owned_repos(read, settings.target_repo)
    results = check(read, write, settings.github_token, settings.github_write_token,
                    settings.target_repo, others)
    for ok, text in results:
        print(f"{'ok  ' if ok else 'FAIL'}  {text}")
    failed = sum(1 for ok, _ in results if not ok)
    print(f"\n{len(results) - failed} of {len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
