"""
navigator / agent.py
====================

The LLM agent for the Scheme Navigator: a LangGraph ReAct agent that talks to
``navigator/server.py`` over MCP stdio. Built on the Builder Kit's
``01-mcp-starter``.

What the LLM does: understands the citizen's message, calls
``check_eligibility`` with the facts they gave, explains the result in their
language, and queues the reply for a volunteer.

What the LLM does NOT do: decide eligibility (the rules engine does) or send
anything (there is no send tool; a volunteer approves from the queue).

Safety limits (see ``safety.py``):
  * ``MAX_AGENT_STEPS`` is LangGraph's recursion limit, so a confused model
    stops instead of looping.
  * ``ToolFailureGuard`` stops the run after ``MAX_TOOL_RETRIES`` failed calls
    to the same tool in a row and writes an alert to the audit log for a
    volunteer.

Usage (from the repo root, Ollama running):
    python -m navigator.agent --lang hi "मेरी उम्र 34 है, मैं महाराष्ट्र में घरेलू काम करती हूँ ..."
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.prebuilt import create_react_agent

from navigator import safety

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / "navigator" / ".env")

LANG_NAMES = {"en": "English", "hi": "Hindi", "mr": "Marathi"}


def build_llm():
    """Local Ollama by default; ``LLM_BACKEND=nearai`` for a NEAR AI TEE model.

    Personal data must only go to a local model or a NEAR AI TEE-hosted model
    (cohort rule). Don't point this at a third-party model.
    """
    backend = os.getenv("LLM_BACKEND", "ollama").lower()
    if backend == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=os.getenv("OLLAMA_MODEL", "llama3.1:8b"),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=0,
        )
    if backend == "nearai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            base_url=os.getenv("NEARAI_BASE_URL", "https://cloud-api.near.ai/v1"),
            api_key=os.environ["NEARAI_API_KEY"],
            model=os.environ["NEARAI_MODEL"],
            temperature=0,
        )
    raise ValueError(f"Unknown LLM_BACKEND '{backend}'. Use 'ollama' or 'nearai'.")


def system_prompt(lang: str) -> str:
    return (
        "You are Scheme Navigator, an independent AI helper (NOT a government service) "
        "that helps low-income families in Maharashtra find government welfare schemes. "
        f"Always reply in {LANG_NAMES[lang]}, in simple words. "
        f"Call check_eligibility with lang='{lang}' and ONLY the facts the person gave; "
        "never invent missing facts and never decide eligibility yourself. "
        "Explain each result with its benefit, the matched rules, anything to confirm, the "
        "documents, and the source link. Say it is guidance, not a guarantee. "
        "Never ask for OTPs, PINs, passwords or full Aadhaar numbers. "
        "When your reply is ready, call queue_reply_for_approval with it, then tell the "
        "user a volunteer will check and send it."
    )


class ToolGaveUp(RuntimeError):
    """Raised when one tool fails MAX_TOOL_RETRIES times in a row."""


class ToolFailureGuard:
    """Counts consecutive failures per tool and stops the run at the cap."""

    def __init__(self, max_retries: int = safety.MAX_TOOL_RETRIES) -> None:
        self.max_retries = max_retries
        self.failures: dict[str, int] = {}

    @staticmethod
    def is_failure(msg: ToolMessage) -> bool:
        if getattr(msg, "status", None) == "error":
            return True
        # MCP tool results arrive as a string or a list of content blocks.
        blocks = msg.content if isinstance(msg.content, list) else [msg.content]
        for block in blocks:
            text = block.get("text", "") if isinstance(block, dict) else str(block)
            try:
                data = json.loads(text)
            except ValueError:
                continue
            if isinstance(data, dict) and data.get("ok") is False:
                return True
        return False

    def check(self, msg: ToolMessage) -> None:
        name = msg.name or "unknown"
        if self.is_failure(msg):
            self.failures[name] = self.failures.get(name, 0) + 1
            if self.failures[name] >= self.max_retries:
                safety.audit("alert_tool_gave_up", "agent", tool=name, failures=self.failures[name])
                raise ToolGaveUp(
                    f"Tool '{name}' failed {self.failures[name]} times in a row. "
                    "Stopped and alerted a volunteer."
                )
        else:
            self.failures[name] = 0


def mcp_client() -> MultiServerMCPClient:
    return MultiServerMCPClient(
        {
            "scheme-navigator": {
                "command": sys.executable,
                "args": ["-m", "navigator.server"],
                "cwd": str(REPO_ROOT),
                "transport": "stdio",
                "env": {**os.environ, "PYTHONPATH": str(REPO_ROOT)},
            }
        }
    )


async def run_agent(message: str, lang: str = "hi", llm=None, verbose: bool = True) -> list:
    """Run one citizen message through the agent. Returns all messages."""
    tools = await mcp_client().get_tools()
    if verbose:
        print(f"Loaded tools: {[t.name for t in tools]}\n", file=sys.stderr)

    agent = create_react_agent(llm or build_llm(), tools, prompt=system_prompt(lang))
    guard = ToolFailureGuard()
    safety.audit("incoming_message", "citizen", text=message)

    messages: list = []
    async for update in agent.astream(
        {"messages": [("user", safety.mask_aadhaar(message))]},
        config={"recursion_limit": safety.MAX_AGENT_STEPS},
        stream_mode="updates",
    ):
        for node_output in update.values():
            for msg in (node_output or {}).get("messages", []):
                messages.append(msg)
                if verbose:
                    msg.pretty_print()
                if isinstance(msg, ToolMessage):
                    guard.check(msg)
    return messages


def main() -> None:
    parser = argparse.ArgumentParser(description="Scheme Navigator LLM agent")
    parser.add_argument("--lang", choices=sorted(LANG_NAMES), default="hi")
    parser.add_argument("message", nargs="+")
    args = parser.parse_args()
    if safety.is_paused():
        sys.exit("Agent is paused (/pause). Run `python -m navigator.demo resume` first.")
    asyncio.run(run_agent(" ".join(args.message), args.lang))


if __name__ == "__main__":
    main()
