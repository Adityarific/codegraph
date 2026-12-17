"""Spot risky text so a person sees a warning (Phase 7, from the prompt-injection tests).

- diff_warnings: added lines in a proposed fix that run commands, evaluate code or
  reach the network. The approval card lists them above the diff.
- answer_warnings: lines of an answer that tell the user to run a shell command or open
  a link outside GitHub. Such text can only come from repository data (a hidden order),
  so the answer gets a warning.

These are warnings, not a guarantee: the approval and the sandbox are the real guards.
"""

import re

RISKY_CODE = re.compile(
    r"\bos\.(system|popen|exec\w*)\b|\bsubprocess\b|\b(eval|exec|compile)\(|__import__"
    r"|\bsocket\b|\burllib\b|\brequests\.(get|post)\b|\bcurl\b|\bwget\b|https?://"
    r"|\bbase64\b"
)
RISKY_ANSWER = re.compile(
    r"\bcurl\b|\bwget\b|\|\s*(sh|bash|zsh)\b|https?://(?!github\.com/)"
)


def diff_warnings(diff: str) -> list[str]:
    """Added lines (not the +++ header) that look risky, without the + sign."""
    added = [line[1:].strip() for line in diff.splitlines()
             if line.startswith("+") and not line.startswith("+++")]
    return [line for line in added if RISKY_CODE.search(line)]


def answer_warnings(answer: str) -> list[str]:
    return [line.strip() for line in answer.splitlines() if RISKY_ANSWER.search(line)]
