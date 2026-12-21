"""
navigator / server.py
=====================

FastMCP tool server for the Scheme Navigator. ``agent.py`` launches it over
stdio, the same way the Builder Kit's ``01-mcp-starter`` does.

Tools:
  * ``list_schemes``           read-only: which schemes we know about
  * ``check_eligibility``      read-only: runs the deterministic rules engine
  * ``queue_reply_for_approval`` writes to the approval queue; it never sends

There is deliberately **no "send message" tool**. The agent can only queue a
reply; a volunteer approves it outside the agent (see ``demo.py``).

Never print() to stdout here: stdout carries the MCP protocol.
"""

from __future__ import annotations

import logging
import sys
from typing import Literal, Optional

from mcp.server.fastmcp import FastMCP

try:  # works both as `python -m navigator.server` and as a plain script
    from navigator import eligibility, safety
except ImportError:  # pragma: no cover
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))
    from navigator import eligibility, safety

logging.basicConfig(stream=sys.stderr, level=logging.INFO)
log = logging.getLogger("scheme-navigator")

mcp = FastMCP("scheme-navigator")

Lang = Literal["en", "hi", "mr"]


@mcp.tool()
def list_schemes(lang: Lang = "en") -> dict:
    """List the government schemes this assistant can check, with their benefit.

    Args:
        lang: Language for names and benefits: "en", "hi" (Hindi) or "mr" (Marathi).
    """
    schemes = eligibility.load_schemes()
    return {
        "ok": True,
        "schemes": [
            {"id": s["id"], "name": s["name"][lang], "benefit": s["benefit"][lang], "source_url": s["source_url"]}
            for s in schemes.values()
        ],
    }


@mcp.tool()
def check_eligibility(
    lang: Lang = "en",
    age: Optional[int] = None,
    gender: Optional[Literal["female", "male", "other"]] = None,
    state: Optional[str] = None,
    monthly_income: Optional[int] = None,
    family_income_annual: Optional[int] = None,
    owns_farmland: Optional[bool] = None,
    is_unorganised_worker: Optional[bool] = None,
    income_tax_payer: Optional[bool] = None,
    family_income_tax_payer: Optional[bool] = None,
    family_govt_employee: Optional[bool] = None,
    epfo_esic_nps_member: Optional[bool] = None,
    has_bank_account: Optional[bool] = None,
    family_owns_four_wheeler: Optional[bool] = None,
    ration_card: Optional[Literal["yellow", "orange", "white", "none"]] = None,
    household_has_lpg: Optional[bool] = None,
    is_pregnant: Optional[bool] = None,
    has_girl_born_after_apr_2023: Optional[bool] = None,
) -> dict:
    """Find the government schemes a person may qualify for.

    Only pass facts the person actually told you. Leave a field out if you
    don't know it: the result will list it under "to_confirm" instead of
    guessing. The result is decided by fixed rules, not by you, so repeat it
    faithfully and always include the source_url.

    Args:
        lang: Language for the result text: "en", "hi" (Hindi) or "mr" (Marathi).
        age: Age in years.
        gender: "female", "male" or "other".
        state: Indian state of residence in lowercase English, e.g. "maharashtra".
        monthly_income: The person's own income per month in rupees.
        family_income_annual: Whole family's income per year in rupees.
        owns_farmland: True if the family owns cultivable land in its name.
        is_unorganised_worker: True for labourers, domestic workers, vendors, small farmers.
        income_tax_payer: True if the person pays income tax.
        family_income_tax_payer: True if anyone in the family pays income tax.
        family_govt_employee: True if anyone in the family has a permanent government job.
        epfo_esic_nps_member: True if the person is in EPFO, ESIC or NPS.
        has_bank_account: True if the person has a savings bank or post office account.
        family_owns_four_wheeler: True if the family owns a car (a tractor doesn't count).
        ration_card: Colour of the family's ration card: "yellow", "orange", "white", or "none".
        household_has_lpg: True if the household already has an LPG gas connection.
        is_pregnant: True if the person is pregnant now.
        has_girl_born_after_apr_2023: True if the person has a daughter born on or after 1 April 2023.
    """
    profile = {k: v for k, v in locals().items() if k != "lang" and v is not None}
    if age is not None and not 0 <= age <= 120:
        return {"ok": False, "error": f"Age {age} looks wrong. Ask the person again."}
    for key in ("monthly_income", "family_income_annual"):
        if key in profile and profile[key] < 0:
            return {"ok": False, "error": f"{key} can't be negative."}
    if state is not None:
        profile["state"] = state.strip().lower()
    # Not having to pay tax yourself follows from nobody in the family paying it.
    if profile.get("family_income_tax_payer") is False:
        profile.setdefault("income_tax_payer", False)

    results = eligibility.find_schemes(profile, lang=lang)
    log.info("check_eligibility fields=%s -> %s", sorted(profile), [(r["scheme_id"], r["status"]) for r in results])
    return {"ok": True, "results": results}


@mcp.tool()
def queue_reply_for_approval(to: str, text: str) -> dict:
    """Put a reply to the citizen in the volunteer approval queue.

    This does NOT send anything. A volunteer reads and approves it first.

    Args:
        to: The citizen's chat id (in the demo, any short name).
        text: The full reply text, in the citizen's language.
    """
    if not text.strip():
        return {"ok": False, "error": "Reply text is empty."}
    item_id = safety.ApprovalQueue().submit(to=to, text=text, actor="agent")
    return {"ok": True, "queued_id": item_id, "status": "waiting_for_volunteer_approval"}


if __name__ == "__main__":
    mcp.run()
