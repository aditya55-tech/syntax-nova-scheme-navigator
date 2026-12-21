"""Month 2 eval: the rules engine on 50 golden synthetic profiles.

Plan deliverable 2: "pytest on 50 synthetic profiles: at least 95% match the
expected answers". A profile matches only if every scheme's status is right
(eligible, maybe, or left out as not eligible).
"""
import json
from pathlib import Path

import pytest

from navigator import eligibility

GOLDEN = json.loads((Path(__file__).parent / "golden" / "profiles.json").read_text(encoding="utf-8"))
PROFILES = GOLDEN["profiles"]
TARGET = 0.95


def statuses(profile):
    return {r["scheme_id"]: r["status"] for r in eligibility.find_schemes(profile)}


def test_golden_set_has_50_profiles_with_unique_ids():
    assert len(PROFILES) == 50
    assert len({p["id"] for p in PROFILES}) == 50


def test_golden_expected_answers_name_real_schemes():
    known = set(eligibility.load_schemes())
    for p in PROFILES:
        assert set(p["expected"]) <= known, p["id"]
        assert set(p["expected"].values()) <= {"eligible", "maybe"}, p["id"]


def test_engine_matches_at_least_95_percent_of_golden_profiles():
    mismatches = []
    for p in PROFILES:
        got = statuses(p["profile"])
        if got != p["expected"]:
            mismatches.append(f"{p['id']} {p['description']}: expected {p['expected']}, got {got}")
    score = 1 - len(mismatches) / len(PROFILES)
    print(f"\nGolden score: {score:.0%} ({len(PROFILES) - len(mismatches)}/{len(PROFILES)})")
    assert score >= TARGET, "\n".join(mismatches)


@pytest.mark.parametrize("p", PROFILES, ids=[p["id"] for p in PROFILES])
def test_each_golden_profile(p):
    """One test per profile, so a failure names the exact person. Not every
    one has to pass for the 95% target, but each failure is worth a look."""
    assert statuses(p["profile"]) == p["expected"], p["description"]
