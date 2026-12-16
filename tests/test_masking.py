"""Secrets are masked before any text goes to a model or a log (CLAUDE.md rule 4)."""

import pytest

from src.masking import MASK, mask_secrets


@pytest.mark.parametrize(
    "secret_line",
    [
        'password = "hunter2-very-secret"',
        "PASSWORD='hunter2-very-secret'",
        'api_key = "abc123def456ghi789"',
        'self.secret_key = "s3cr3t-value-here"',
        'token: str = "tok_live_123456789"',
        'AUTH_TOKEN="0123456789abcdef"',
        'client_secret="zzzzzzzzzzzzzzzz"',
    ],
)
def test_masks_secret_assignments(secret_line):
    masked = mask_secrets(secret_line)
    assert MASK in masked
    value = secret_line.split("=", 1)[1].strip().strip("'\"")
    assert value not in masked


@pytest.mark.parametrize(
    "token",
    [
        "AKIAIOSFODNN7EXAMPLE",  # AWS access key id
        "ghp_" + "a" * 36,  # GitHub classic token
        "github_pat_" + "A1b2" * 20,  # GitHub fine-grained token
        "sk-" + "x" * 40,  # API key style
    ],
)
def test_masks_known_token_formats(token):
    masked = mask_secrets(f"headers = {{'Authorization': '{token}'}}")
    assert token not in masked
    assert MASK in masked


def test_masks_private_key_block():
    text = (
        "KEY = '''-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nabc\n"
        "-----END RSA PRIVATE KEY-----'''"
    )
    masked = mask_secrets(text)
    assert "MIIEow" not in masked
    assert MASK in masked


@pytest.mark.parametrize(
    "safe",
    [
        "def get_password(self):\n    return self._password",
        "password = os.environ['PASSWORD']",
        "token = None",
        'key = "a"',
        "secret_key = request.form['secret_key']",
    ],
)
def test_leaves_ordinary_code_alone(safe):
    assert mask_secrets(safe) == safe


def test_keeps_line_count_so_line_numbers_stay_right():
    text = "a = 1\n-----BEGIN PRIVATE KEY-----\nx\ny\n-----END PRIVATE KEY-----\nb = 2"
    assert mask_secrets(text).count("\n") == text.count("\n")


def test_masks_password_in_a_url():
    masked = mask_secrets("connect to bolt://neo4j:secret-password@localhost:7687 failed")
    assert "secret-password" not in masked
    assert "bolt://neo4j:" in masked and "@localhost:7687" in masked


def test_approval_records_are_masked():
    from src.approval import issue_approval

    token = issue_approval("k" * 64, "me/r", "codegraph/fix-a", {"a.py": "x"}, "T", "aditya",
                           now=1_800_000_000.0)
    masked = mask_secrets(f"create_branch(approval={token!r}, branch='codegraph/fix-a')")
    assert token not in masked
    assert MASK in masked and "codegraph/fix-a" in masked
