import pytest

from navigator import interview


def q(key):
    return next(q for q in interview.QUESTIONS if q.key == key)


def test_at_most_eight_questions():
    assert len(interview.QUESTIONS) <= 8


@pytest.mark.parametrize("text,expected", [("34", 34), ("३४", 34), ("15,000", 15000), ("Rs 8000/-", 8000), ("नहीं पता", None)])
def test_parse_number(text, expected):
    assert interview.parse_number(text) == expected


def test_option_by_number_or_word():
    assert interview.apply_answer(q("gender"), "1", "hi") == {"gender": "female"}
    assert interview.apply_answer(q("family_govt_employee"), "नाही", "mr") == {"family_govt_employee": False}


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
