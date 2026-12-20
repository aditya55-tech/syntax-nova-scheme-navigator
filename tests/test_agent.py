"""Agent wiring tests: real MCP server over stdio, scripted fake LLM (no Ollama needed)."""

import asyncio
import itertools

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.errors import GraphRecursionError

from navigator import agent, safety


class ScriptedLLM(BaseChatModel):
    """Returns the given AIMessages in order (the last one repeats)."""

    script: list

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        seen = sum(isinstance(m, AIMessage) for m in messages)
        msg = self.script[min(seen, len(self.script) - 1)]
        return ChatResult(generations=[ChatGeneration(message=msg)])


def call(name, args, n):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{n}"}])


def test_agent_checks_eligibility_and_only_queues_the_reply():
    llm = ScriptedLLM(script=[
        call("check_eligibility", {"lang": "hi", "age": 52, "owns_farmland": True,
                                   "family_income_tax_payer": False, "family_govt_employee": False}, 1),
        call("queue_reply_for_approval", {"to": "Ramesh", "text": "आप पीएम किसान के पात्र हो सकते हैं"}, 2),
        AIMessage(content="एक स्वयंसेवक जाँच कर के भेजेंगे।"),
    ])
    messages = asyncio.run(agent.run_agent("मेरी उम्र 52 है", lang="hi", llm=llm, verbose=False))
    tool_text = " ".join(str(m.content) for m in messages if m.type == "tool")
    assert "pm_kisan" in tool_text and "eligible" in tool_text
    pending = safety.ApprovalQueue().pending()
    assert len(pending) == 1 and next(iter(pending.values()))["to"] == "Ramesh"


def test_agent_gives_up_after_three_failed_tool_calls():
    llm = ScriptedLLM(script=[call("check_eligibility", {"age": 500}, n) for n in range(10)])
    with pytest.raises(agent.ToolGaveUp):
        asyncio.run(agent.run_agent("age 500", lang="en", llm=llm, verbose=False))
    assert any(e["action"] == "alert_tool_gave_up" for e in safety.read_audit())


def test_agent_stops_at_step_limit():
    # Alternating good calls never trip the retry guard, so the step cap must stop it.
    counter = itertools.count()
    llm = ScriptedLLM(script=[call("list_schemes", {}, next(counter)) for _ in range(50)])
    with pytest.raises(GraphRecursionError):
        asyncio.run(agent.run_agent("loop", lang="en", llm=llm, verbose=False))


def test_incoming_aadhaar_is_masked_before_the_model_sees_it():
    llm = ScriptedLLM(script=[AIMessage(content="ok")])
    asyncio.run(agent.run_agent("aadhaar 1234 5678 9012", lang="en", llm=llm, verbose=False))
    assert "5678" not in str(safety.read_audit())
