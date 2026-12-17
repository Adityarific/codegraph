"""Mask secrets before any text goes to a language model or a log (CLAUDE.md rule 4).

Three kinds of secret are replaced with MASK:
  - private key blocks (-----BEGIN ... PRIVATE KEY----- ... -----END ...)
  - well-known token formats (AWS access keys, GitHub tokens, sk-... API keys)
  - string values assigned to names like password, secret, token, api_key
  - passwords inside URLs (scheme://user:password@host)
  - the real secret values read from .env (src/config.py remembers them here)

mask_logging() adds the same masking to every log line.

Line breaks are kept, so line numbers in masked code still match the original file.
This catches common cases; it cannot promise to find every secret.
"""

import logging
import re

MASK = "[MASKED]"
MIN_SECRET_LENGTH = 8  # shorter values would mask ordinary words
KNOWN_SECRETS: set[str] = set()

PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL
)
TOKENS = re.compile(
    r"AKIA[0-9A-Z]{16}"  # AWS access key id
    r"|ghp_[A-Za-z0-9]{36}"  # GitHub classic token
    r"|github_pat_[A-Za-z0-9_]{20,}"  # GitHub fine-grained token
    r"|sk-[A-Za-z0-9_-]{20,}"  # API keys in the sk-... style
    r"|eyJ[A-Za-z0-9_-]{40,}\.[0-9a-f]{64}"  # CodeGraph approval records (src/approval.py)
)
URL_PASSWORD = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s:/@]+:)([^\s@/]+)(@)", re.IGNORECASE)
SECRET_ASSIGNMENT = re.compile(
    r"(?i)(\b[\w.]*(?:password|passwd|secret|token|api_?key)\w*"  # the name
    r"\s*(?::\s*\w+\s*)?[=:]\s*)"  # optional type, then = or :
    r"([\"'])([^\"'\n]{8,})\2"  # a quoted value of 8+ characters
)


def _mask_keeping_lines(match: re.Match) -> str:
    return MASK + "\n" * match.group(0).count("\n")


def remember_secret(value: str) -> None:
    """Mask this exact value from now on (a password or key read from .env)."""
    if len(value) >= MIN_SECRET_LENGTH:
        KNOWN_SECRETS.add(value)


def mask_secrets(text: str) -> str:
    for value in sorted(KNOWN_SECRETS, key=len, reverse=True):
        text = text.replace(value, MASK)
    text = PRIVATE_KEY.sub(_mask_keeping_lines, text)
    text = TOKENS.sub(MASK, text)
    text = URL_PASSWORD.sub(lambda m: f"{m.group(1)}{MASK}{m.group(3)}", text)
    return SECRET_ASSIGNMENT.sub(lambda m: f"{m.group(1)}{m.group(2)}{MASK}{m.group(2)}", text)


def mask_all(data):
    """A copy of `data` with every string masked, at any depth (dicts, lists, tuples,
    and pydantic objects such as LangChain messages)."""
    if isinstance(data, str):
        return mask_secrets(data)
    if isinstance(data, dict):
        return {key: mask_all(value) for key, value in data.items()}
    if isinstance(data, list | tuple):
        return type(data)(mask_all(item) for item in data)
    if hasattr(data, "model_dump"):
        return mask_all(data.model_dump())
    return data


class MaskingFilter(logging.Filter):
    """Masks the finished text of each log line."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_secrets(record.getMessage())
        record.args = None
        return True


def mask_logging() -> None:
    """Mask every line written by the handlers of the root logger (call after setting
    them up, for example after logging.basicConfig)."""
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, MaskingFilter) for f in handler.filters):
            handler.addFilter(MaskingFilter())
