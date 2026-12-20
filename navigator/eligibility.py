"""
navigator / eligibility.py
==========================

The rules engine. This is the part that decides who qualifies for what.

Design rule from our plan: **the LLM never decides eligibility.** It only asks
questions and explains results. Every decision comes from this file, which is
plain, tested Python reading the JSON rules in ``schemes/``. Each result says
which rule matched or failed and links to the official source.

A profile is a flat dict, e.g.::

    {"age": 34, "gender": "female", "state": "maharashtra",
     "family_income_annual": 180000, "family_income_tax_payer": False, ...}

A field that is missing or ``None`` means "we don't know yet". A scheme whose
only open questions are unknown fields comes back as ``maybe`` with the list of
things to confirm, never as a guess.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMES_DIR = Path(__file__).parent / "schemes"
LANGS = ("en", "hi", "mr")

ELIGIBLE = "eligible"
MAYBE = "maybe"
NOT_ELIGIBLE = "not_eligible"

_OPS = {
    "eq": lambda v, target: v == target,
    "ne": lambda v, target: v != target,
    "gte": lambda v, target: v >= target,
    "lte": lambda v, target: v <= target,
    "between": lambda v, target: target[0] <= v <= target[1],
    "in": lambda v, target: v in target,
}


@dataclass
class SchemeResult:
    scheme_id: str
    status: str
    passed: list[dict] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)
    missing: list[dict] = field(default_factory=list)

    def to_dict(self, scheme: dict, lang: str = "en") -> dict:
        """A JSON-friendly result in one language, with source and documents."""
        def explain(rules: list[dict]) -> list[str]:
            return [r["explain"][lang] for r in rules]

        return {
            "scheme_id": self.scheme_id,
            "name": scheme["name"][lang],
            "status": self.status,
            "benefit": scheme["benefit"][lang],
            "rules_matched": explain(self.passed),
            "rules_failed": explain(self.failed),
            "to_confirm": explain(self.missing),
            "documents": scheme["documents"][lang] if self.status != NOT_ELIGIBLE else [],
            "source_url": scheme["source_url"],
            "last_verified": scheme["last_verified"],
        }


def load_schemes(directory: Path = SCHEMES_DIR) -> dict[str, dict]:
    """Load every ``*.json`` scheme file and check it is well formed."""
    schemes = {}
    for path in sorted(directory.glob("*.json")):
        scheme = json.loads(path.read_text(encoding="utf-8"))
        _validate_scheme(scheme, path.name)
        schemes[scheme["id"]] = scheme
    return schemes


def _validate_scheme(scheme: dict, filename: str) -> None:
    for key in ("id", "name", "benefit", "source_url", "last_verified", "rules", "documents"):
        if key not in scheme:
            raise ValueError(f"{filename}: missing '{key}'")
    for key in ("name", "benefit", "documents"):
        for lang in LANGS:
            if lang not in scheme[key]:
                raise ValueError(f"{filename}: '{key}' has no '{lang}' text")
    for rule in scheme["rules"]:
        if rule.get("op") not in _OPS:
            raise ValueError(f"{filename}: unknown op {rule.get('op')!r} in {rule}")
        for lang in LANGS:
            if lang not in rule.get("explain", {}):
                raise ValueError(f"{filename}: rule on '{rule.get('field')}' has no '{lang}' explanation")


def evaluate(profile: dict[str, Any], scheme: dict) -> SchemeResult:
    """Check one profile against one scheme. Deterministic, no LLM."""
    result = SchemeResult(scheme_id=scheme["id"], status=ELIGIBLE)
    for rule in scheme["rules"]:
        value = profile.get(rule["field"])
        if value is None:
            result.missing.append(rule)
        elif _OPS[rule["op"]](value, rule["value"]):
            result.passed.append(rule)
        else:
            result.failed.append(rule)

    if result.failed:
        result.status = NOT_ELIGIBLE
    elif result.missing:
        result.status = MAYBE
    return result


def find_schemes(profile: dict[str, Any], lang: str = "en",
                 schemes: dict[str, dict] | None = None,
                 include_not_eligible: bool = False) -> list[dict]:
    """Rank all schemes for a profile: eligible first, then maybe, by yearly value."""
    if lang not in LANGS:
        raise ValueError(f"Unknown language '{lang}'. Use one of {LANGS}.")
    schemes = schemes if schemes is not None else load_schemes()
    order = {ELIGIBLE: 0, MAYBE: 1, NOT_ELIGIBLE: 2}

    results = []
    for scheme in schemes.values():
        res = evaluate(profile, scheme)
        if res.status == NOT_ELIGIBLE and not include_not_eligible:
            continue
        results.append((order[res.status], -scheme.get("annual_value_inr", 0), res.to_dict(scheme, lang)))
    results.sort(key=lambda t: (t[0], t[1]))
    return [r for _, _, r in results]
