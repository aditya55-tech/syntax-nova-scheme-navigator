"""
navigator / interview.py
========================

The eligibility interview: at most 8 short questions in Hindi, Marathi or
English, and the code that turns answers into a profile for the rules engine.

Answers are parsed by plain code, not the LLM: numbers (also Devanagari digits
like ३४) and numbered options ("1", "2"...). That keeps the demo working with
no model at all, and in the WhatsApp version the LLM only has to turn a voice
note into one of these simple answers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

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


def _tax(choice: int) -> dict[str, Any]:
    pays = choice == 1
    # If nobody in the family pays income tax, the applicant doesn't either.
    return {"family_income_tax_payer": pays, "income_tax_payer": None if pays else False}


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
        "family_income_tax_payer",
        {"en": "Does anyone in your family pay income tax?",
         "hi": "क्या परिवार में कोई इनकम टैक्स भरता है?",
         "mr": "कुटुंबात कोणी आयकर भरते का?"},
        YES_NO,
        _tax,
    ),
    Question(
        "family_govt_employee",
        {"en": "Does anyone in your family have a permanent government job?",
         "hi": "क्या परिवार में किसी की पक्की सरकारी नौकरी है?",
         "mr": "कुटुंबात कोणाला कायम सरकारी नोकरी आहे का?"},
        YES_NO,
        lambda c: {"family_govt_employee": c == 1},
    ),
]

assert len(QUESTIONS) <= MAX_QUESTIONS, "The plan promises 8 questions or fewer"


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
    lines.append(UI["disclaimer"][lang])
    return "\n".join(lines)
