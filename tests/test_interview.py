import json
from pathlib import Path

import pytest

from navigator import eligibility, interview

PERSONAS = sorted((Path(__file__).parent.parent / "navigator" / "personas").glob("*.json"))


def q(key):
    return interview.QUESTIONS_BY_KEY[key]


# A full set of answers (question key -> reply) for a 34-year-old domestic worker.
BASE = {"age": "34", "gender": "1", "state": "1", "occupation": "2", "monthly_income": "8000",
        "family_income_annual": "150000", "family_tax_or_govt_job": "4", "has_bank_account": "1",
        "ration_card": "2", "family_owns_four_wheeler": "2", "household_has_lpg": "1",
        "is_pregnant": "2", "has_girl_born_after_apr_2023": "2"}


def test_bank_has_a_question_for_every_rule_field():
    """Every field any scheme reads can be filled by some question."""
    asked = {f for question in interview.QUESTIONS for f in question.fields}
    for scheme in eligibility.load_schemes().values():
        for rule in scheme["rules"]:
            for field in eligibility.rule_fields(rule):
                assert field in asked, f"{scheme['id']} needs '{field}' but no question fills it"


def test_test_answers_cover_every_question():
    assert set(BASE) == set(interview.QUESTIONS_BY_KEY)


AGES = ["9", "17", "18", "25", "34", "41", "52", "66", "72", "90"]


@pytest.mark.parametrize("age", AGES)
@pytest.mark.parametrize("gender", ["1", "2"])
@pytest.mark.parametrize("occupation", ["1", "2", "3", "4", "5"])
def test_never_more_than_eight_questions(age, gender, occupation):
    _profile, asked = interview.run_scripted({**BASE, "age": age, "gender": gender, "occupation": occupation}, "hi")
    assert 1 <= len(asked) <= interview.MAX_QUESTIONS
    assert len(set(asked)) == len(asked), "a question was asked twice"


def test_first_question_is_age():
    """Age touches almost every scheme, so it should always win first."""
    assert interview.next_question({}, set()).key == "age"


def test_failed_schemes_stop_asking_for_their_facts():
    """A man is never asked about pregnancy: only PMMVY needs it, and he fails its gender rule."""
    for age in ("25", "34"):
        _p, asked = interview.run_scripted({**BASE, "age": age, "gender": "2"}, "hi")
        assert "is_pregnant" not in asked


def test_common_sense_filter_skips_and_assumes():
    """A 72-year-old is not asked about pregnancy or a baby daughter, and the plan doesn't ask her to confirm them."""
    profile, asked = interview.run_scripted({**BASE, "age": "72", "occupation": "4", "ration_card": "1"}, "hi")
    assert "is_pregnant" not in asked and "has_girl_born_after_apr_2023" not in asked
    assert profile["is_pregnant"] is False
    ids = {r["scheme_id"] for r in eligibility.find_schemes(profile)}
    assert {"shravanbal", "ayushman_vay_vandana"} <= ids
    assert "pmmvy" not in ids and "lek_ladki" not in ids


def test_scores_count_only_open_schemes():
    scores = interview.question_scores({"age": 72, "gender": "male"}, {"age", "gender"})
    assert "monthly_income" not in scores  # only PM-SYM needs it, and 72 fails PM-SYM's age rule
    assert "family_owns_four_wheeler" not in scores  # only Ladki Bahin, which a man fails


def test_combined_tax_and_govt_job_question():
    assert interview.apply_answer(q("family_tax_or_govt_job"), "4", "hi") == {
        "family_income_tax_payer": False, "income_tax_payer": False, "family_govt_employee": False}
    both = interview.apply_answer(q("family_tax_or_govt_job"), "3", "mr")
    assert both["family_income_tax_payer"] and both["family_govt_employee"] and both["income_tax_payer"] is None


@pytest.mark.parametrize("persona_path", PERSONAS, ids=lambda p: p.stem)
def test_personas_match_expected_answers(persona_path):
    persona = json.loads(persona_path.read_text(encoding="utf-8"))
    profile, asked = interview.run_scripted(persona["answers"], persona["lang"])
    assert len(asked) <= interview.MAX_QUESTIONS
    got = {r["scheme_id"]: r["status"] for r in eligibility.find_schemes(profile)}
    assert got == persona["expected"]


@pytest.mark.parametrize("text,expected", [("34", 34), ("३४", 34), ("15,000", 15000), ("Rs 8000/-", 8000), ("नहीं पता", None)])
def test_parse_number(text, expected):
    assert interview.parse_number(text) == expected


def test_option_by_number_or_word():
    assert interview.apply_answer(q("gender"), "1", "hi") == {"gender": "female"}
    assert interview.apply_answer(q("has_bank_account"), "नाही", "mr") == {"has_bank_account": False}
    assert interview.apply_answer(q("ration_card"), "पीला", "hi") == {"ration_card": "yellow"}


@pytest.mark.parametrize("reply", ["9", "abc", ""])
def test_bad_option_returns_none(reply):
    assert interview.apply_answer(q("gender"), reply, "hi") is None


def test_impossible_age_is_rejected():
    assert interview.apply_answer(q("age"), "200", "en") is None


def test_every_question_has_all_languages():
    for question in interview.QUESTIONS:
        for lang in ("en", "hi", "mr"):
            assert question.text[lang]
            if question.options:
                assert len(question.options[lang]) == len(question.options["en"])


def test_plan_shows_source_and_disclaimer():
    results = [{"name": "X", "status": "eligible", "benefit": "₹1", "rules_matched": ["a"], "to_confirm": [],
                "documents": ["Aadhaar"], "source_url": "https://example.gov.in"}]
    text = interview.format_plan(results, "hi")
    assert "https://example.gov.in" in text
    assert interview.UI["disclaimer"]["hi"] in text


def test_plan_ends_with_one_deduplicated_document_checklist():
    results = [
        {"name": "A", "status": "eligible", "benefit": "₹1", "rules_matched": ["a"], "to_confirm": [],
         "documents": ["Aadhaar", "Bank passbook"], "source_url": "https://a.gov.in"},
        {"name": "B", "status": "maybe", "benefit": "₹2", "rules_matched": [], "to_confirm": ["c"],
         "documents": ["Aadhaar", "Ration card"], "source_url": "https://b.gov.in"},
    ]
    text = interview.format_plan(results, "en")
    checklist = text.split(interview.UI["checklist"]["en"])[1]
    assert checklist.count("Aadhaar") == 1
    assert "Ration card" in checklist and "Bank passbook" in checklist


@pytest.mark.parametrize("persona_path", PERSONAS, ids=lambda p: p.stem)
def test_every_scheme_in_the_plan_shows_rule_and_source(persona_path):
    """Plan deliverable 3: every scheme shows its rule and source."""
    persona = json.loads(persona_path.read_text(encoding="utf-8"))
    profile, _ = interview.run_scripted(persona["answers"], persona["lang"])
    results = eligibility.find_schemes(profile, lang=persona["lang"])
    text = interview.format_plan(results, persona["lang"])
    for r in results:
        assert r["source_url"] in text
        assert r["rules_matched"] or r["to_confirm"]
        assert r["benefit"] in text
