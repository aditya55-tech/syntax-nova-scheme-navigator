import json
from pathlib import Path

import pytest

from navigator import eligibility, interview

PERSONAS = sorted((Path(__file__).parent.parent / "navigator" / "personas").glob("*.json"))


def statuses(profile, lang="en"):
    return {r["scheme_id"]: r["status"] for r in eligibility.find_schemes(profile, lang=lang)}


def test_all_scheme_files_load_and_have_sources():
    schemes = eligibility.load_schemes()
    assert {"pm_kisan", "ladki_bahin", "pm_sym", "apy"} <= set(schemes)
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


@pytest.mark.parametrize("persona_path", PERSONAS, ids=lambda p: p.stem)
def test_personas_match_expected_answers(persona_path):
    persona = json.loads(persona_path.read_text(encoding="utf-8"))
    profile = {}
    for question, answer in zip(interview.QUESTIONS, persona["answers"]):
        fields = interview.apply_answer(question, answer, persona["lang"])
        assert fields is not None, f"could not parse {answer!r} for {question.key}"
        profile.update(fields)
    assert statuses(profile) == persona["expected"]
