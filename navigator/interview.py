"""
navigator / interview.py
========================

The eligibility interview: at most 8 short questions in Hindi, Marathi or
English, and the code that turns answers into a profile for the rules engine.

The question bank has more than 8 questions (15 schemes need about 14 facts),
so the interview is **adaptive**: ``next_question`` asks whichever question
can still decide the most schemes for this person. A 68-year-old man is never
asked about pregnancy, because every scheme that needs that fact has already
been ruled out for him.

Answers are parsed by plain code, not the LLM: numbers (also Devanagari digits
like ३४) and numbered options ("1", "2"...). That keeps the demo working with
no model at all, and in the WhatsApp version the LLM only has to turn a voice
note into one of these simple answers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from navigator.eligibility import load_schemes, open_fields

MAX_QUESTIONS = 8

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

YES_NO = {
    "en": ["Yes", "No"],
    "hi": ["हाँ", "नहीं"],
    "mr": ["हो", "नाही"],
}

UI = {
    "intro": {
        "en": "Hello! I am an independent AI helper, not a government service. "
              "I will ask up to 8 short questions to find government schemes your family may get. "
              "Reply with a number. Your answers stay on this computer.",
        "hi": "नमस्ते! मैं एक स्वतंत्र AI सहायक हूँ, सरकारी सेवा नहीं। "
              "आपके परिवार को कौन सी सरकारी योजनाएँ मिल सकती हैं, यह जानने के लिए मैं ज़्यादा से ज़्यादा 8 छोटे सवाल पूछूँगा। "
              "जवाब में नंबर भेजें। आपके जवाब इसी कंप्यूटर पर रहते हैं।",
        "mr": "नमस्कार! मी एक स्वतंत्र AI मदतनीस आहे, सरकारी सेवा नाही. "
              "तुमच्या कुटुंबाला कोणत्या सरकारी योजना मिळू शकतात हे पाहण्यासाठी मी जास्तीत जास्त 8 छोटे प्रश्न विचारेन. "
              "उत्तरात क्रमांक पाठवा. तुमची उत्तरे याच संगणकावर राहतात.",
    },
    "retry": {
        "en": "Sorry, I didn't understand. Please reply again.",
        "hi": "माफ़ कीजिए, समझ नहीं आया। कृपया फिर से जवाब दें।",
        "mr": "माफ करा, समजले नाही. कृपया पुन्हा उत्तर द्या.",
    },
    "results_header": {
        "en": "Here is your family plan:",
        "hi": "यह रहा आपके परिवार का प्लान:",
        "mr": "हा तुमच्या कुटुंबाचा प्लॅन:",
    },
    "eligible": {"en": "✅ Likely eligible", "hi": "✅ पात्र होने की संभावना", "mr": "✅ पात्र असण्याची शक्यता"},
    "maybe": {"en": "🟡 Maybe, please confirm", "hi": "🟡 शायद, कृपया पुष्टि करें", "mr": "🟡 कदाचित, कृपया खात्री करा"},
    "why": {"en": "Why", "hi": "क्यों", "mr": "का"},
    "confirm": {"en": "Please confirm", "hi": "पुष्टि करें", "mr": "खात्री करा"},
    "documents": {"en": "Documents", "hi": "दस्तावेज़", "mr": "कागदपत्रे"},
    "checklist": {
        "en": "Documents to keep ready (one copy covers all schemes):",
        "hi": "ये दस्तावेज़ तैयार रखें (एक कॉपी सब योजनाओं के लिए काम आएगी):",
        "mr": "ही कागदपत्रे तयार ठेवा (एक प्रत सर्व योजनांसाठी चालेल):",
    },
    "source": {"en": "Source", "hi": "स्रोत", "mr": "स्रोत"},
    "none_found": {
        "en": "I could not find a matching scheme in my current list. A volunteer will look at your case.",
        "hi": "मेरी अभी की सूची में कोई योजना नहीं मिली। एक स्वयंसेवक आपका मामला देखेंगे।",
        "mr": "माझ्या सध्याच्या यादीत योग्य योजना सापडली नाही. एक स्वयंसेवक तुमचे प्रकरण पाहतील.",
    },
    "disclaimer": {
        "en": "This is guidance, not a guarantee. The final decision is made by the government office.",
        "hi": "यह सिर्फ़ मार्गदर्शन है, गारंटी नहीं। अंतिम फ़ैसला सरकारी दफ़्तर करता है।",
        "mr": "हे फक्त मार्गदर्शन आहे, हमी नाही. अंतिम निर्णय सरकारी कार्यालय घेते.",
    },
}


@dataclass
class Question:
    key: str
    text: dict[str, str]
    options: dict[str, list[str]] | None  # None = free number answer
    to_profile: Callable[[Any], dict[str, Any]]
    fields: tuple[str, ...] = ()  # profile fields this question can fill; defaults to (key,)
    # Common-sense filter, separate from scheme rules: skip the question when
    # this returns False (e.g. don't ask a 72-year-old if she is pregnant).
    ask_if: Callable[[dict[str, Any]], bool] | None = None
    # What we assume when ask_if skips the question, so the plan doesn't say
    # "please confirm you are pregnant" to a 72-year-old.
    if_skipped: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if not self.fields:
            self.fields = (self.key,)

    def render(self, lang: str, number: int) -> str:
        lines = [f"({number}/{MAX_QUESTIONS}) {self.text[lang]}"]
        if self.options:
            lines += [f"  {i}. {opt}" for i, opt in enumerate(self.options[lang], start=1)]
        return "\n".join(lines)


def parse_number(text: str) -> int | None:
    """Pull the first whole number out of a reply: '34', '३४', '15,000', 'Rs 8000'."""
    cleaned = text.translate(_DEVANAGARI_DIGITS).replace(",", "")
    match = re.search(r"\d+", cleaned)
    return int(match.group()) if match else None


def _occupation(choice: int) -> dict[str, Any]:
    # 1 farmer with own land, 2 labourer / unorganised, 3 salaried, 4 homemaker, 5 student
    return {
        "occupation": ["farmer", "unorganised", "salaried", "homemaker", "student"][choice - 1],
        "owns_farmland": choice == 1,
        "is_unorganised_worker": choice in (1, 2),
        # Salaried people may be in EPFO/ESIC/NPS; we don't know, so leave it open.
        "epfo_esic_nps_member": None if choice == 3 else False,
    }


def _age_at_most(profile: dict[str, Any], limit: int) -> bool:
    return profile.get("age") is None or profile["age"] <= limit


def _tax_or_govt_job(choice: int) -> dict[str, Any]:
    # 1 income tax, 2 government job, 3 both, 4 neither.
    # One question for two facts saves a question for another scheme.
    pays = choice in (1, 3)
    return {
        "family_income_tax_payer": pays,
        # If nobody in the family pays income tax, the applicant doesn't either.
        # If someone does, it may or may not be the applicant: leave it open.
        "income_tax_payer": None if pays else False,
        "family_govt_employee": choice in (2, 3),
    }


QUESTIONS: list[Question] = [
    Question(
        "age",
        {"en": "How old are you? (years)", "hi": "आपकी उम्र कितनी है? (साल)", "mr": "तुमचे वय किती आहे? (वर्षे)"},
        None,
        lambda n: {"age": n},
    ),
    Question(
        "gender",
        {"en": "Are you a man or a woman?", "hi": "आप पुरुष हैं या महिला?", "mr": "तुम्ही पुरुष आहात की स्त्री?"},
        {"en": ["Woman", "Man", "Other"], "hi": ["महिला", "पुरुष", "अन्य"], "mr": ["स्त्री", "पुरुष", "इतर"]},
        lambda c: {"gender": ["female", "male", "other"][c - 1]},
    ),
    Question(
        "state",
        {"en": "Do you live in Maharashtra?", "hi": "क्या आप महाराष्ट्र में रहते हैं?", "mr": "तुम्ही महाराष्ट्रात राहता का?"},
        YES_NO,
        lambda c: {"state": "maharashtra" if c == 1 else "other"},
    ),
    Question(
        "occupation",
        {"en": "What work do you do?", "hi": "आप क्या काम करते हैं?", "mr": "तुम्ही काय काम करता?"},
        {
            "en": ["Farming on own land", "Labour / daily wage / domestic work / vendor", "Salaried job", "Homemaker", "Student"],
            "hi": ["अपनी ज़मीन पर खेती", "मज़दूरी / दिहाड़ी / घरेलू काम / फेरी", "नौकरी (वेतन)", "गृहिणी", "विद्यार्थी"],
            "mr": ["स्वतःच्या जमिनीवर शेती", "मजुरी / रोजंदारी / घरकाम / फेरीवाले", "पगारी नोकरी", "गृहिणी", "विद्यार्थी"],
        },
        _occupation,
        fields=("occupation", "owns_farmland", "is_unorganised_worker", "epfo_esic_nps_member"),
    ),
    Question(
        "monthly_income",
        {"en": "How much do YOU earn in a month? (₹, 0 if nothing)",
         "hi": "आप खुद महीने में कितना कमाते हैं? (₹, कुछ नहीं तो 0)",
         "mr": "तुम्ही स्वतः महिन्याला किती कमावता? (₹, काही नसेल तर 0)"},
        None,
        lambda n: {"monthly_income": n},
    ),
    Question(
        "family_income_annual",
        {"en": "Whole family's income in a YEAR? (₹)",
         "hi": "पूरे परिवार की साल भर की कमाई? (₹)",
         "mr": "संपूर्ण कुटुंबाचे वर्षभराचे उत्पन्न? (₹)"},
        None,
        lambda n: {"family_income_annual": n},
    ),
    Question(
        "family_tax_or_govt_job",
        {"en": "Does anyone in your family pay income tax or have a permanent government job?",
         "hi": "क्या परिवार में कोई इनकम टैक्स भरता है या किसी की पक्की सरकारी नौकरी है?",
         "mr": "कुटुंबात कोणी आयकर भरते का, किंवा कोणाला कायम सरकारी नोकरी आहे का?"},
        {"en": ["Someone pays income tax", "Someone has a government job", "Both", "Neither"],
         "hi": ["कोई इनकम टैक्स भरता है", "किसी की सरकारी नौकरी है", "दोनों", "दोनों में से कोई नहीं"],
         "mr": ["कोणी आयकर भरते", "कोणाला सरकारी नोकरी आहे", "दोन्ही", "यापैकी काहीच नाही"]},
        _tax_or_govt_job,
        fields=("family_income_tax_payer", "income_tax_payer", "family_govt_employee"),
    ),
    Question(
        "has_bank_account",
        {"en": "Do you have a savings account in a bank or post office?",
         "hi": "क्या आपका बैंक या पोस्ट ऑफिस में बचत खाता है?",
         "mr": "तुमचे बँकेत किंवा पोस्टात बचत खाते आहे का?"},
        YES_NO,
        lambda c: {"has_bank_account": c == 1},
    ),
    Question(
        "ration_card",
        {"en": "What colour is your family's ration card?",
         "hi": "आपके परिवार का राशन कार्ड किस रंग का है?",
         "mr": "तुमच्या कुटुंबाचे रेशन कार्ड कोणत्या रंगाचे आहे?"},
        {"en": ["Yellow", "Orange", "White", "No ration card"],
         "hi": ["पीला", "केसरी", "सफ़ेद", "राशन कार्ड नहीं है"],
         "mr": ["पिवळे", "केशरी", "पांढरे", "रेशन कार्ड नाही"]},
        lambda c: {"ration_card": ["yellow", "orange", "white", "none"][c - 1]},
    ),
    Question(
        "family_owns_four_wheeler",
        {"en": "Does your family own a car or other four-wheeler? (a tractor doesn't count)",
         "hi": "क्या परिवार के पास कार या कोई चार पहिया गाड़ी है? (ट्रैक्टर नहीं गिनना)",
         "mr": "कुटुंबाकडे कार किंवा चारचाकी आहे का? (ट्रॅक्टर धरू नका)"},
        YES_NO,
        lambda c: {"family_owns_four_wheeler": c == 1},
    ),
    Question(
        "household_has_lpg",
        {"en": "Does your household have an LPG gas connection?",
         "hi": "क्या घर में LPG गैस कनेक्शन है?",
         "mr": "घरात LPG गॅस जोडणी आहे का?"},
        YES_NO,
        lambda c: {"household_has_lpg": c == 1},
    ),
    Question(
        "is_pregnant",
        {"en": "Are you pregnant right now?",
         "hi": "क्या आप अभी गर्भवती हैं?",
         "mr": "तुम्ही सध्या गर्भवती आहात का?"},
        YES_NO,
        lambda c: {"is_pregnant": c == 1},
        ask_if=lambda p: p.get("gender") != "male" and _age_at_most(p, 50),
        if_skipped={"is_pregnant": False},
    ),
    Question(
        "has_girl_born_after_apr_2023",
        {"en": "Do you have a daughter born on or after 1 April 2023?",
         "hi": "क्या आपकी कोई बेटी 1 अप्रैल 2023 या उसके बाद पैदा हुई है?",
         "mr": "तुमची एखादी मुलगी 1 एप्रिल 2023 किंवा त्यानंतर जन्मली आहे का?"},
        YES_NO,
        lambda c: {"has_girl_born_after_apr_2023": c == 1},
        ask_if=lambda p: _age_at_most(p, 55),
        if_skipped={"has_girl_born_after_apr_2023": False},
    ),
]

QUESTIONS_BY_KEY = {q.key: q for q in QUESTIONS}


def question_scores(profile: dict[str, Any], asked: set[str],
                    schemes: dict[str, dict] | None = None) -> dict[str, tuple[int, int]]:
    """Score every unasked question by what its answer can still decide.

    Each still-open scheme that needs the question's fields adds
    ``scheme_weight`` to its score, so a question that settles several schemes,
    or one big cash scheme, wins. A scheme that has already failed needs
    nothing, so its fields stop counting. Returns ``{key: (score, schemes)}``.
    """
    schemes = schemes if schemes is not None else load_schemes()
    scores: dict[str, float] = {}
    counts: dict[str, int] = {}
    for scheme in schemes.values():
        open_ = open_fields(profile, scheme)
        if not open_:
            continue
        for key, question in QUESTIONS_BY_KEY.items():
            if key in asked or (question.ask_if and not question.ask_if(profile)):
                continue
            if open_.intersection(question.fields):
                scores[key] = scores.get(key, 0) + scheme_weight(scheme)
                counts[key] = counts.get(key, 0) + 1
    return {key: (round(scores[key], 2), counts[key]) for key in scores}


def scheme_weight(scheme: dict) -> float:
    """1 for every scheme, plus 1 for each ₹10,000 of yearly cash benefit."""
    return 1 + scheme.get("annual_value_inr", 0) / 10000


def next_question(profile: dict[str, Any], asked: set[str],
                  schemes: dict[str, dict] | None = None) -> Question | None:
    """The most useful question to ask next, or None when we should stop.

    We stop after ``MAX_QUESTIONS`` or when no answer could change the plan.
    Ties go to the question that comes first in ``QUESTIONS``, so the order
    stays natural (age and gender before ration card).
    """
    if len(asked) >= MAX_QUESTIONS:
        return None
    scores = question_scores(profile, asked, schemes)
    if not scores:
        return None
    position = {q.key: i for i, q in enumerate(QUESTIONS)}
    best = max(scores, key=lambda k: (scores[k][0], -position[k]))
    return QUESTIONS_BY_KEY[best]


def apply_skips(profile: dict[str, Any]) -> dict[str, Any]:
    """Fill in common-sense answers for questions that ``ask_if`` rules out.

    Returns only the fields it added, so the caller can log them as assumed.
    """
    added: dict[str, Any] = {}
    for question in QUESTIONS:
        if question.ask_if and question.if_skipped and not question.ask_if(profile):
            for field, value in question.if_skipped.items():
                if profile.get(field) is None:
                    profile[field] = added[field] = value
    return added


def run_scripted(answers: dict[str, str], lang: str,
                 schemes: dict[str, dict] | None = None) -> tuple[dict[str, Any], list[str]]:
    """Run the adaptive interview with prepared answers (used by tests and personas).

    ``answers`` maps a question key to the reply the person would give.
    Returns the profile and the keys of the questions that were asked.
    """
    profile: dict[str, Any] = {}
    asked: list[str] = []
    while (question := next_question(profile, set(asked), schemes)) is not None:
        asked.append(question.key)
        fields = apply_answer(question, answers[question.key], lang)
        if fields is None:
            raise ValueError(f"could not parse {answers[question.key]!r} for {question.key}")
        profile.update(fields)
        apply_skips(profile)
    return profile, asked


def apply_answer(question: Question, reply: str, lang: str) -> dict[str, Any] | None:
    """Turn one reply into profile fields, or None if we couldn't understand it."""
    n = parse_number(reply)
    if question.options is None:
        if n is None or n < 0 or (question.key == "age" and n > 120):
            return None
        return question.to_profile(n)

    options = question.options[lang]
    if n is None:
        # Also accept the option word itself, e.g. "हाँ" or "महिला".
        lowered = reply.strip().lower()
        matches = [i for i, opt in enumerate(options, start=1) if opt.lower() == lowered]
        n = matches[0] if matches else None
    if n is None or not 1 <= n <= len(options):
        return None
    return question.to_profile(n)


def format_plan(results: list[dict], lang: str) -> str:
    """The WhatsApp-style family plan message."""
    if not results:
        return UI["none_found"][lang]
    lines = [UI["results_header"][lang], ""]
    for i, r in enumerate(results, start=1):
        lines.append(f"{i}. *{r['name']}*  {UI[r['status']][lang]}")
        lines.append(f"   💰 {r['benefit']}")
        if r["rules_matched"]:
            lines.append(f"   {UI['why'][lang]}: " + "; ".join(r["rules_matched"]))
        if r["to_confirm"]:
            lines.append(f"   {UI['confirm'][lang]}: " + "; ".join(r["to_confirm"]))
        lines.append(f"   📄 {UI['documents'][lang]}: " + ", ".join(r["documents"]))
        lines.append(f"   🔗 {UI['source'][lang]}: {r['source_url']}")
        lines.append("")
    checklist = list(dict.fromkeys(doc for r in results for doc in r["documents"]))
    if checklist:
        lines.append(UI["checklist"][lang])
        lines += [f"  ☐ {doc}" for doc in checklist]
    lines.append("")
    lines.append(UI["disclaimer"][lang])
    return "\n".join(lines)

