"""
navigator / safety.py
=====================

The cohort's safety rules, in one place:

* **Data minimising:** Aadhaar numbers are masked to the last 4 digits before
  anything is logged or stored.
* **Human approval:** nothing is sent to a citizen until a volunteer approves
  it. Outbound messages wait in an approval queue.
* **Off switch:** ``/pause`` creates a pause file; while it exists, nothing is
  sent, even if approved.
* **Audit log:** every queue, approve, reject and send action is written to a
  JSON Lines file, with who did it.
* **Loop caps:** the agent stops after ``MAX_AGENT_STEPS`` steps, and a tool
  is given up after ``MAX_TOOL_RETRIES`` failures in a row.

Everything is stored in plain files under ``NAVIGATOR_DATA_DIR`` (default
``navigator/data/``, which is gitignored). This will move to SQLite later.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

MAX_AGENT_STEPS = 15
MAX_TOOL_RETRIES = 3

# 12 digits, optionally split 4-4-4 by spaces or dashes. Lookarounds stop us
# from matching inside longer numbers such as bank account numbers.
_AADHAAR_RE = re.compile(r"(?<!\d)(\d{4})[ -]?(\d{4})[ -]?(\d{4})(?!\d)")
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def mask_aadhaar(text: str) -> str:
    """Replace any Aadhaar-like 12-digit number with XXXX XXXX 1234."""
    text = text.translate(_DEVANAGARI_DIGITS)
    return _AADHAAR_RE.sub(lambda m: f"XXXX XXXX {m.group(3)}", text)


def data_dir() -> Path:
    path = Path(os.getenv("NAVIGATOR_DATA_DIR", Path(__file__).parent / "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def audit(action: str, actor: str, **details) -> None:
    """Append one event to the audit log. Text fields are masked first."""
    clean = {k: mask_aadhaar(v) if isinstance(v, str) else v for k, v in details.items()}
    event = {"time": _now(), "action": action, "actor": actor, **clean}
    with open(data_dir() / "audit.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def read_audit() -> list[dict]:
    path = data_dir() / "audit.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


# --- Off switch -------------------------------------------------------------

def _pause_file() -> Path:
    return data_dir() / "PAUSED"


def pause(actor: str) -> None:
    _pause_file().write_text(_now(), encoding="utf-8")
    audit("pause", actor)


def resume(actor: str) -> None:
    _pause_file().unlink(missing_ok=True)
    audit("resume", actor)


def is_paused() -> bool:
    return _pause_file().exists()


# --- Human approval queue ---------------------------------------------------

class NotApproved(Exception):
    pass


class Paused(Exception):
    pass


class ApprovalQueue:
    """Outbound messages wait here until a volunteer approves them."""

    def __init__(self) -> None:
        self.path = data_dir() / "queue.json"

    def _load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, items: dict[str, dict]) -> None:
        self.path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    def submit(self, to: str, text: str, actor: str = "agent") -> str:
        """Queue a message. Returns its id. Nothing is sent yet."""
        items = self._load()
        item_id = uuid.uuid4().hex[:8]
        items[item_id] = {"to": to, "text": mask_aadhaar(text), "status": "pending", "created": _now()}
        self._save(items)
        audit("queue", actor, item_id=item_id, to=to)
        return item_id

    def get(self, item_id: str) -> dict:
        return self._load()[item_id]

    def pending(self) -> dict[str, dict]:
        return {k: v for k, v in self._load().items() if v["status"] == "pending"}

    def decide(self, item_id: str, approved: bool, volunteer: str) -> None:
        if not volunteer.strip():
            raise ValueError("A volunteer name is required to approve or reject.")
        items = self._load()
        items[item_id]["status"] = "approved" if approved else "rejected"
        items[item_id]["decided_by"] = volunteer
        self._save(items)
        audit("approve" if approved else "reject", volunteer, item_id=item_id)

    def send(self, item_id: str, transport) -> None:
        """Send an approved message with ``transport(to, text)``.

        Refuses if the item isn't approved or the off switch is on.
        """
        if is_paused():
            audit("send_blocked_paused", "system", item_id=item_id)
            raise Paused("Sending is paused (/pause). Run resume to continue.")
        items = self._load()
        item = items[item_id]
        if item["status"] != "approved":
            raise NotApproved(f"Message {item_id} is '{item['status']}', not approved.")
        transport(item["to"], item["text"])
        item["status"] = "sent"
        self._save(items)
        audit("send", "system", item_id=item_id, to=item["to"])
