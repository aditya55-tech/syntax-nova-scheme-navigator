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

A rule is either a simple check on one field::

    {"field": "age", "op": "between", "value": [18, 40], "explain": {...}}

or an "any of" group, which passes when at least one of its checks passes::

    {"any": [{"field": "ration_card", "op": "in", "value": ["yellow"]},
             {"field": "family_income_annual", "op": "lte", "value": 21000}],
     "explain": {...}}

An "any" group fails only when every check in it fails, and is unknown when
none passed and at least one is unknown.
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
            "annual_value_inr": scheme.get("annual_value_inr", 0),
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
        checks = rule["any"] if "any" in rule else [rule]
        if not checks:
            raise ValueError(f"{filename}: empty 'any' group in {rule}")
        for check in checks:
            if "field" not in check or check.get("op") not in _OPS:
                raise ValueError(f"{filename}: bad check {check}")
        for lang in LANGS:
            if lang not in rule.get("explain", {}):
                raise ValueError(f"{filename}: rule {rule_fields(rule)} has no '{lang}' explanation")


def rule_fields(rule: dict) -> list[str]:
    """The profile fields a rule reads."""
    return [c["field"] for c in rule["any"]] if "any" in rule else [rule["field"]]


def check_rule(profile: dict[str, Any], rule: dict) -> bool | None:
    """True if the rule passes, False if it fails, None if we can't tell yet."""
    if "any" in rule:
        outcomes = [check_rule(profile, check) for check in rule["any"]]
        if True in outcomes:
            return True
        return None if None in outcomes else False
    value = profile.get(rule["field"])
    if value is None:
        return None
    return bool(_OPS[rule["op"]](value, rule["value"]))


def evaluate(profile: dict[str, Any], scheme: dict) -> SchemeResult:
    """Check one profile against one scheme. Deterministic, no LLM."""
    result = SchemeResult(scheme_id=scheme["id"], status=ELIGIBLE)
    for rule in scheme["rules"]:
        outcome = check_rule(profile, rule)
        if outcome is None:
            result.missing.append(rule)
        elif outcome:
            result.passed.append(rule)
        else:
            result.failed.append(rule)

    if result.failed:
        result.status = NOT_ELIGIBLE
    elif result.missing:
        result.status = MAYBE
    return result


def open_fields(profile: dict[str, Any], scheme: dict) -> set[str]:
    """Fields we still need to decide this scheme. Empty once it has failed.

    The adaptive interview uses this to pick the most useful next question.
    """
    result = evaluate(profile, scheme)
    if result.status == NOT_ELIGIBLE:
        return set()
    return {f for rule in result.missing for f in rule_fields(rule) if profile.get(f) is None}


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
