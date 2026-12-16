"""The approval record: signed by the human's Approve click, checked by every write tool."""

import json

import pytest

from src.approval import (
    TTL_SECONDS,
    ApprovalError,
    UsedApprovals,
    check_branch,
    content_hash,
    issue_approval,
    read_approval,
)

SECRET = "s" * 40
NOW = 1_800_000_000.0
FILES = {"src/dotenv/main.py": "print('fixed')\n"}


def issue(**overrides):
    args = {"secret": SECRET, "repo": "me/python-dotenv", "branch": "codegraph/fix-1",
            "files": FILES, "title": "Fix variable expansion", "approved_by": "aditya",
            "now": NOW}
    args.update(overrides)
    return issue_approval(**args)


def test_a_valid_approval_reads_back():
    record = read_approval(SECRET, issue(), now=NOW + 60)
    assert record["repo"] == "me/python-dotenv"
    assert record["branch"] == "codegraph/fix-1"
    assert record["files"] == {"src/dotenv/main.py": content_hash(FILES["src/dotenv/main.py"])}
    assert record["title"] == "Fix variable expansion"
    assert record["approved_by"] == "aditya"
    assert record["expires_at"] == NOW + TTL_SECONDS
    assert len(record["id"]) == 32


def test_the_record_holds_hashes_not_file_contents():
    token = issue()
    assert "fixed" not in token
    assert "print" not in json.dumps(read_approval(SECRET, token, now=NOW))


@pytest.mark.parametrize("token", ["", "garbage", "a.b", "a.b.c"])
def test_malformed_approval_is_refused(token):
    with pytest.raises(ApprovalError, match="not a valid approval"):
        read_approval(SECRET, token, now=NOW)


def test_approval_signed_with_another_secret_is_refused():
    with pytest.raises(ApprovalError, match="signature"):
        read_approval(SECRET, issue(secret="x" * 40), now=NOW)


def test_edited_approval_is_refused():
    body, signature = issue().split(".")
    import base64
    payload = json.loads(base64.urlsafe_b64decode(body + "=="))
    payload["repo"] = "someone/else"
    forged = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    with pytest.raises(ApprovalError, match="signature"):
        read_approval(SECRET, f"{forged}.{signature}", now=NOW)


def test_expired_approval_is_refused():
    with pytest.raises(ApprovalError, match="expired"):
        read_approval(SECRET, issue(), now=NOW + TTL_SECONDS + 1)


@pytest.mark.parametrize("secret", ["", "short"])
def test_a_missing_or_weak_secret_refuses_everything(secret):
    with pytest.raises(ApprovalError, match="APPROVAL_SECRET"):
        issue(secret=secret)
    with pytest.raises(ApprovalError, match="APPROVAL_SECRET"):
        read_approval(secret, issue(), now=NOW)


@pytest.mark.parametrize("branch", ["main", "master", "codegraph/", "fix-1", "codegraph/../main",
                                    "codegraph/a b", "refs/heads/main", "codegraph/" + "a" * 61])
def test_only_new_codegraph_branches_are_allowed(branch):
    with pytest.raises(ApprovalError, match="branch"):
        check_branch(branch)
    with pytest.raises(ApprovalError, match="branch"):
        issue(branch=branch)


def test_an_approval_needs_files_title_and_a_person():
    with pytest.raises(ApprovalError, match="file"):
        issue(files={})
    with pytest.raises(ApprovalError, match="title"):
        issue(title=" ")
    with pytest.raises(ApprovalError, match="approved_by"):
        issue(approved_by="")


def test_each_step_of_an_approval_can_run_once(tmp_path):
    used = UsedApprovals(tmp_path / "used.json")
    used.claim("abc", "create_branch")
    used.claim("abc", "edit_file:src/a.py")
    with pytest.raises(ApprovalError, match="already used"):
        used.claim("abc", "create_branch")
    used.claim("def", "create_branch")  # another approval is separate


def test_used_steps_survive_a_restart(tmp_path):
    UsedApprovals(tmp_path / "used.json").claim("abc", "open_pull_request")
    with pytest.raises(ApprovalError, match="already used"):
        UsedApprovals(tmp_path / "used.json").claim("abc", "open_pull_request")
