"""Approval records: the proof that a human approved one exact change.

When the human clicks Approve, the backend calls `issue_approval`. The record names the
repository, a new `codegraph/...` branch, the SHA-256 hash of every file's new content
and the pull request title, and is signed with HMAC-SHA256 using APPROVAL_SECRET from
.env. The model never sees the secret, so it cannot make or change a record.

Every write tool calls `read_approval` and then checks that its own arguments match the
record. `UsedApprovals` lets each step of a record (create the branch, edit one file,
open the pull request) run only once.
"""

import base64
import hashlib
import hmac
import json
import re
import uuid
from pathlib import Path

TTL_SECONDS = 15 * 60
MIN_SECRET_LENGTH = 32
SIGNATURE = re.compile(r"^[0-9a-f]{64}$")
BRANCH = re.compile(r"^codegraph/[a-z0-9][a-z0-9._-]{0,59}$")


class ApprovalError(Exception):
    """The write is refused: no valid approval covers it."""


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_branch(branch: str) -> None:
    """Only new branches named codegraph/<name>; never main or any other branch."""
    if not BRANCH.match(branch) or ".." in branch:
        raise ApprovalError(f"refused: branch must look like codegraph/fix-name, not {branch!r}")


def _check_secret(secret: str) -> None:
    if len(secret) < MIN_SECRET_LENGTH:
        raise ApprovalError("refused: APPROVAL_SECRET is missing or shorter than 32 characters")


def _sign(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


def _encode(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(body: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def issue_approval(secret: str, repo: str, branch: str, files: dict[str, str], title: str,
                   approved_by: str, now: float) -> str:
    """Make a signed approval for one change. `files` maps path to the new content."""
    _check_secret(secret)
    check_branch(branch)
    if not files:
        raise ApprovalError("refused: an approval must cover at least one file")
    if not title.strip():
        raise ApprovalError("refused: an approval needs a pull request title")
    if not approved_by.strip():
        raise ApprovalError("refused: approved_by must name the person who approved")
    payload = {
        "id": uuid.uuid4().hex, "repo": repo, "branch": branch, "title": title,
        "files": {path: content_hash(text) for path, text in files.items()},
        "approved_by": approved_by, "issued_at": now, "expires_at": now + TTL_SECONDS,
    }
    body = _encode(payload)
    return f"{body}.{_sign(secret, body)}"


def read_approval(secret: str, token: str, now: float) -> dict:
    """The approval record, if the signature is right and it has not expired."""
    _check_secret(secret)
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not SIGNATURE.match(parts[1]):
        raise ApprovalError("refused: not a valid approval record")
    body, signature = parts
    if not hmac.compare_digest(_sign(secret, body), signature):
        raise ApprovalError("refused: the approval signature does not match")
    try:
        record = _decode(body)
    except ValueError:
        raise ApprovalError("refused: not a valid approval record") from None
    if now > record["expires_at"]:
        raise ApprovalError("refused: the approval has expired; ask for a new approval")
    return record


class UsedApprovals:
    """A JSON file of the steps already run, so no approved step can run twice."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _load(self) -> dict[str, list[str]]:
        return json.loads(self.path.read_text()) if self.path.exists() else {}

    def claim(self, approval_id: str, step: str) -> None:
        used = self._load()
        if step in used.get(approval_id, []):
            raise ApprovalError(f"refused: this approval was already used for {step}")
        used.setdefault(approval_id, []).append(step)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(used, indent=1))
