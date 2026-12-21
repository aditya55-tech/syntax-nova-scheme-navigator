"""
navigator / demo.py
===================

A WhatsApp-style demo that runs in the terminal with **no LLM and no
internet**. It shows the whole flow from our plan:

  1. the citizen answers up to 8 questions in Hindi or Marathi,
  2. the rules engine builds a ranked family plan with rules and sources,
  3. the reply goes into the approval queue,
  4. a volunteer approves or rejects it, and only then is it "sent".

Commands (run from the repo root):

    python -m navigator.demo chat --lang hi                      # you type the answers
    python -m navigator.demo chat --persona navigator/personas/sunita_mr.json
    python -m navigator.demo queue                                # pending replies
    python -m navigator.demo approve <id> --volunteer "Shubhra"
    python -m navigator.demo pause                                # off switch
    python -m navigator.demo resume
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from navigator import eligibility, interview, safety

BOT = "🤖 Navigator"
CITIZEN = "👤"


def console_transport(to: str, text: str) -> None:
    """Stand-in for the WhatsApp Cloud API in this demo."""
    print(f"\n📱 SENT to {to} on WhatsApp (demo):\n{'-' * 50}\n{text}\n{'-' * 50}")


def run_interview(lang: str, answers: dict[str, str] | None, name: str) -> dict:
    """Run the adaptive interview. With ``answers`` (question key -> reply) it
    replays them; otherwise it reads replies from stdin."""
    print(f"\n{BOT}: {interview.UI['intro'][lang]}\n")
    profile: dict = {}
    asked: set[str] = set()

    while (question := interview.next_question(profile, asked)) is not None:
        asked.add(question.key)
        number = len(asked)
        for _attempt in range(safety.MAX_TOOL_RETRIES):
            print(f"{BOT}: {question.render(lang, number)}")
            if answers is not None:
                reply = answers[question.key]
                print(f"{CITIZEN} {name}: {reply}")
            else:
                reply = input(f"{CITIZEN} {name}: ")
            safety.audit("answer", "citizen", question=question.key, text=safety.mask_aadhaar(reply))
            fields = interview.apply_answer(question, reply, lang)
            if fields is not None:
                profile.update(fields)
                break
            print(f"{BOT}: {interview.UI['retry'][lang]}")
        else:
            # Same cap as for tools: don't loop on a question forever.
            safety.audit("alert_interview_stuck", "system", question=question.key)
            print(f"{BOT}: (skipping this question; a volunteer will follow up)")
        assumed = interview.apply_skips(profile)
        if assumed:
            safety.audit("assumed", "system", fields=assumed)
        print()

    safety.audit("profile_complete", "system", questions_asked=len(asked), fields=sorted(profile))
    print(f"[log] profile complete after {len(asked)} questions (limit {interview.MAX_QUESTIONS})", file=sys.stderr)
    return profile


def cmd_chat(args: argparse.Namespace) -> int:
    if safety.is_paused():
        print("Navigator is paused (/pause). Run `python -m navigator.demo resume` first.")
        return 1

    answers, name, lang = None, args.name, args.lang
    if args.persona:
        persona = json.loads(Path(args.persona).read_text(encoding="utf-8"))
        answers, name = persona["answers"], persona["name"]
        lang = args.lang or persona["lang"]
    lang = lang or "hi"

    profile = run_interview(lang, answers, name)
    print(f"[log] profile: {json.dumps(profile, ensure_ascii=False)}", file=sys.stderr)

    results = eligibility.find_schemes(profile, lang=lang)
    plan = interview.format_plan(results, lang)

    queue = safety.ApprovalQueue()
    item_id = queue.submit(to=name, text=plan)
    print(f"🕒 Reply {item_id} is waiting for volunteer approval. Nothing has been sent yet.\n")
    print(f"--- Volunteer view: draft reply {item_id} ---\n{plan}\n{'-' * 50}")

    volunteer = args.volunteer or input("Volunteer name: ").strip()
    decision = args.decision or input("Approve and send? [y/N]: ").strip().lower()
    approved = decision in ("y", "yes")
    queue.decide(item_id, approved, volunteer)
    if not approved:
        print(f"❌ Rejected by {volunteer}. Nothing was sent.")
        return 0
    try:
        queue.send(item_id, console_transport)
    except safety.Paused as e:
        print(f"⏸️  {e}")
        return 1
    return 0


def cmd_queue(_args: argparse.Namespace) -> int:
    pending = safety.ApprovalQueue().pending()
    if not pending:
        print("No replies waiting for approval.")
    for item_id, item in pending.items():
        print(f"[{item_id}] to {item['to']} at {item['created']}\n{item['text']}\n")
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    queue = safety.ApprovalQueue()
    queue.decide(args.id, True, args.volunteer)
    try:
        queue.send(args.id, console_transport)
    except safety.Paused as e:
        print(f"⏸️  {e}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scheme Navigator terminal demo (no LLM needed)")
    sub = parser.add_subparsers(dest="command", required=True)

    chat = sub.add_parser("chat", help="Run the eligibility interview")
    chat.add_argument("--lang", choices=eligibility.LANGS)
    chat.add_argument("--persona", help="JSON file with scripted answers")
    chat.add_argument("--name", default="Citizen")
    chat.add_argument("--volunteer", help="Volunteer name (skips the prompt)")
    chat.add_argument("--decision", choices=["y", "n"], help="Volunteer decision (skips the prompt)")
    chat.set_defaults(func=cmd_chat)

    sub.add_parser("queue", help="Show replies waiting for approval").set_defaults(func=cmd_queue)

    approve = sub.add_parser("approve", help="Approve and send a queued reply")
    approve.add_argument("id")
    approve.add_argument("--volunteer", required=True)
    approve.set_defaults(func=cmd_approve)

    sub.add_parser("pause", help="Off switch: stop all sending").set_defaults(
        func=lambda a: (safety.pause("volunteer"), print("⏸️  Paused. Nothing will be sent."))[0] or 0)
    sub.add_parser("resume", help="Turn sending back on").set_defaults(
        func=lambda a: (safety.resume("volunteer"), print("▶️  Resumed."))[0] or 0)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
