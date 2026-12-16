"""The audit log: one JSON line per approval and per write-tool call, masked."""

import json

from src.audit import AuditLog
from src.masking import MASK


def read_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_each_event_is_one_json_line_with_a_time(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl", clock=lambda: 1_800_000_000.0)
    log.write("approved", approval_id="abc", approved_by="aditya")
    log.write("tool", tool="create_branch", outcome="ok")
    first, second = read_lines(tmp_path / "audit.jsonl")
    assert first == {"time": "2027-01-15T08:00:00Z", "event": "approved",
                     "approval_id": "abc", "approved_by": "aditya"}
    assert second["tool"] == "create_branch"


def test_secrets_in_any_field_are_masked(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    log.write("tool", outcome="refused", detail={"token": "ghp_" + "a" * 36})
    [line] = read_lines(tmp_path / "audit.jsonl")
    assert "ghp_" not in json.dumps(line)
    assert MASK in line["detail"]["token"]


def test_the_log_is_only_appended_to(tmp_path):
    path = tmp_path / "audit.jsonl"
    AuditLog(path).write("a")
    AuditLog(path).write("b")
    assert [line["event"] for line in read_lines(path)] == ["a", "b"]
