# 001: Adaptive interview instead of a fixed question list

- **Date:** 2026-12-21
- **Author:** Draft by Claude for the team; rewrite it in your own words before the delivery

## What we chose

The interview has a bank of 13 questions and asks at most 8. After each answer
it runs the rules engine, drops schemes that already failed, and asks the
question that can still decide the most schemes, weighted by yearly cash value
(`interview.next_question`). Two facts that are both exclusions (income tax and
a permanent government job) share one question.

## What we rejected

- **A fixed list of 8 questions.** It worked for 4 schemes, but 15 schemes need
  about 14 facts.
- **Asking all 13 questions.** It breaks the 8-question promise in our plan, and
  long chats lose people on WhatsApp.
- **Letting the LLM choose the next question.** It would be harder to test and
  could skip a fact a rule needs.

## Why

The plan promises "a profile in 8 questions or fewer". Choosing questions by
what they decide keeps that promise and spends each question where it can
change the family's plan. It is deterministic, so a test proves no persona is
asked more than 8.

## Trade-off

Some facts stay unasked for some people, so a few schemes come back as `maybe`
with "please confirm" for the volunteer. The weighting (1 per scheme plus 1 per
₹10,000 a year) is a judgement call that we may tune after the pilot.
