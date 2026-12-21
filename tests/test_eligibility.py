import json
from pathlib import Path

import pytest

from navigator import eligibility, interview



def statuses(profile, lang="en"):
    return {r["scheme_id"]: r["status"] for r in eligibility.find_schemes(profile, lang=lang)}


def test_all_scheme_files_load_and_have_sources():
    schemes = eligibility.load_schemes()
    assert len(schemes) == 15, "the Month 2 plan promises 15 schemes"
    for s in schemes.values():
        assert s["source_url"].startswith("https://")
        assert s["last_verified"]


def test_unknown_field_gives_maybe_not_a_guess():
    scheme = eligibility.load_schemes()["apy"]
    res = eligibility.evaluate({"age": 30, "income_tax_payer": False}, scheme)
    assert res.status == eligibility.MAYBE
    assert [r["field"] for r in res.missing] == ["has_bank_account"]


def test_one_failed_rule_means_not_eligible_and_says_why():
    scheme = eligibility.load_schemes()["ladki_bahin"]
    profile = {"gender": "female", "state": "maharashtra", "age": 70, "family_income_annual": 100000,
               "family_income_tax_payer": False, "family_govt_employee": False, "family_owns_four_wheeler": False}
    res = eligibility.evaluate(profile, scheme)
    assert res.status == eligibility.NOT_ELIGIBLE
    assert [r["field"] for r in res.failed] == ["age"]


@pytest.mark.parametrize("age,expected", [(17, "not_eligible"), (18, "eligible"), (40, "eligible"), (41, "not_eligible")])
def test_pm_sym_age_boundaries(age, expected):
    profile = {"age": age, "is_unorganised_worker": True, "monthly_income": 15000,
               "income_tax_payer": False, "epfo_esic_nps_member": False}
    res = eligibility.evaluate(profile, eligibility.load_schemes()["pm_sym"])
    assert res.status == expected


def test_income_limit_is_inclusive():
    base = {"gender": "female", "state": "maharashtra", "age": 30, "family_income_tax_payer": False,
            "family_govt_employee": False, "family_owns_four_wheeler": False}
    assert statuses({**base, "family_income_annual": 250000})["ladki_bahin"] == "eligible"
    assert "ladki_bahin" not in statuses({**base, "family_income_annual": 250001})


def test_ranking_puts_eligible_before_maybe():
    results = eligibility.find_schemes({"age": 30, "is_unorganised_worker": True, "monthly_income": 5000,
                                        "income_tax_payer": False, "epfo_esic_nps_member": False})
    order = [r["status"] for r in results]
    assert order == sorted(order, key=["eligible", "maybe"].index)


@pytest.mark.parametrize("lang", ["en", "hi", "mr"])
def test_results_are_in_the_requested_language(lang):
    results = eligibility.find_schemes({"age": 30}, lang=lang)
    scheme = eligibility.load_schemes()[results[0]["scheme_id"]]
    assert results[0]["name"] == scheme["name"][lang]


def test_unknown_language_is_rejected():
    with pytest.raises(ValueError):
        eligibility.find_schemes({}, lang="ta")


def _scheme(rules):
    return {"id": "x", "name": {}, "benefit": {}, "rules": rules, "documents": {}}


ANY_RULE = {"any": [{"field": "family_income_annual", "op": "lte", "value": 21000},
                    {"field": "ration_card", "op": "eq", "value": "yellow"}],
            "explain": {"en": "x", "hi": "x", "mr": "x"}}


@pytest.mark.parametrize("profile,expected", [
    ({"family_income_annual": 500000, "ration_card": "yellow"}, "eligible"),  # second check passes
    ({"family_income_annual": 20000}, "eligible"),                            # first passes, second unknown
    ({"family_income_annual": 500000}, "maybe"),                              # first fails, second unknown
    ({"family_income_annual": 500000, "ration_card": "white"}, "not_eligible"),  # both fail
    ({}, "maybe"),
])
def test_any_rule_three_valued_logic(profile, expected):
    assert eligibility.evaluate(profile, _scheme([ANY_RULE])).status == expected


def test_open_fields_lists_only_what_can_still_matter():
    schemes = eligibility.load_schemes()
    assert eligibility.open_fields({"age": 30, "gender": "male"}, schemes["pmmvy"]) == set()  # failed
    assert eligibility.open_fields({"age": 70}, schemes["ayushman_vay_vandana"]) == set()  # decided
    assert eligibility.open_fields({"state": "maharashtra", "age": 70}, schemes["shravanbal"]) == {
        "family_income_annual", "ration_card"}


def test_bad_any_group_is_rejected(tmp_path):
    bad = {"id": "bad", "name": {l: "x" for l in eligibility.LANGS}, "benefit": {l: "x" for l in eligibility.LANGS},
           "source_url": "https://x.gov.in", "last_verified": "2026-12-21",
           "documents": {l: [] for l in eligibility.LANGS},
           "rules": [{"any": [{"field": "age", "op": "between_ish", "value": 1}],
                      "explain": {l: "x" for l in eligibility.LANGS}}]}
    (tmp_path / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        eligibility.load_schemes(tmp_path)


def test_every_scheme_has_a_value_and_review_flag():
    for s in eligibility.load_schemes().values():
        assert isinstance(s.get("annual_value_inr"), int), s["id"]
        assert "verified_by_team" in s, s["id"]
