"""The audit log: who approved what, which write tool ran, and what it returned.

One JSON object per line in data/audit.jsonl. The file is only ever appended to. Every
value is masked for secrets, and file contents are never written, only their hashes.
"""

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from src.masking import mask_all

AUDIT_FILE = Path("data/audit.jsonl")


class AuditLog:
    def __init__(self, path: Path = AUDIT_FILE, clock: Callable[[], float] = time.time):
        self.path = Path(path)
        self.clock = clock

    def write(self, event: str, **fields) -> None:
        when = datetime.fromtimestamp(self.clock(), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = {"time": when, "event": event, **mask_all(fields)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(line) + "\n")
