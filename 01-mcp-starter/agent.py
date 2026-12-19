"""
01-mcp-starter / agent.py
=========================

A LangGraph ReAct agent that:
  1. launches server.py as a subprocess,
  2. connects to it over MCP stdio,
  3. loads its tools, and
  4. lets a local Ollama model decide when to call them.

ReAct = "Reason + Act". The model loops: think -> call a tool -> read the
result -> think again, until it can answer.

Usage:
    python agent.py "Is LH-101 free on 2026-10-10 at 10:00?"

COST: $0. It defaults to a local Ollama model. Run `ollama serve` and
`ollama pull llama3.1:8b` first (see ../04-local-first/ollama_setup.md).
"""

import asyncio
import os
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.prebuilt import create_react_agent

SERVER_PATH = Path(__file__).parent / "server.py"

# Read settings (LLM_BACKEND, NEARAI_API_KEY, ...) from .env next to this file.
# Real environment variables still win over .env values.
load_dotenv(Path(__file__).parent / ".env")

# Hard cap on reasoning/tool-call steps. A confused agent can loop forever.
# On Ollama that only wastes time; on NEAR AI Cloud it wastes your $5.
RECURSION_LIMIT = 12


def build_llm():
    """Return the chat model. Local Ollama by default.

    Switch backends with an env var, not by editing code:
        LLM_BACKEND=ollama  (default)  -> free, local
        LLM_BACKEND=nearai             -> NEAR AI Cloud (pick a TEE-hosted model)
    """
    backend = os.getenv("LLM_BACKEND", "ollama").lower()

    if backend == "ollama":
        from langchain_ollama import ChatOllama

        # llama3.1:8b is a solid general-purpose model with reliable tool calling.
        # Code assistants (Research & Code Assistants track): try model="qwen2.5-coder:7b".
        # temperature=0 makes tool calls more deterministic and easier to debug.
        return ChatOllama(
            model=os.getenv("OLLAMA_MODEL", "llama3.1:8b"),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=0,
        )

    if backend == "nearai":
        # -------------------------------------------------------------------
        # SWAPPING TO NEAR AI CLOUD (TEE-HOSTED MODEL)
        # -------------------------------------------------------------------
        # NEAR AI Cloud has an OpenAI-compatible API, so we use ChatOpenAI
        # pointed at NEAR's endpoint. Nothing else in this file changes. That's
        # the payoff of keeping the LLM behind one function.
        #
        #   pip install langchain-openai
        #   export NEARAI_API_KEY=...        # put it in .env, never in code
        #   export NEARAI_MODEL=z-ai/glm-5.3-flash   # or set all three in .env
        #   LLM_BACKEND=nearai python agent.py "..."
        #
        # ROUTING REALITY, so you don't burn credits or overclaim privacy:
        #   * TEE-hosted models run on NEAR AI's own GPUs inside Intel TDX
        #     confidential VMs, with attestation you can verify (see
        #     ../03-attestation). Look for the TEE badge at
        #     https://cloud.near.ai/models (in /v1/models they currently show
        #     owned_by == "nearai"). Good picks with tool calling:
        #     z-ai/glm-5.3-flash (cheapest), Qwen/Qwen3.6-35B-A3B-FP8.
        #   * Everything else is proxied through NEAR's gateway to another
        #     provider: closed models (GPT, Claude, Gemini) AND some open
        #     ones (owned_by == "attested 3p"). Only the gateway is verified,
        #     not where the model runs. Don't call these "private".
        #   * Not every proxied model is pricier, but several cost 10-100x
        #     more per token. Ask your mentor before using one.
        #
        # Model lists change. Check the live list before you pick one:
        #   curl -s https://cloud-api.near.ai/v1/models
        # -------------------------------------------------------------------
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            base_url=os.getenv("NEARAI_BASE_URL", "https://cloud-api.near.ai/v1"),
            api_key=os.environ["NEARAI_API_KEY"],
            model=os.environ["NEARAI_MODEL"],
            temperature=0,
        )

    raise ValueError(f"Unknown LLM_BACKEND '{backend}'. Use 'ollama' or 'nearai'.")


async def main(question: str) -> None:
    # Describe how to launch each MCP server. You can register several servers
    # here (search, calendar, files, ...) and the agent sees all their tools.
    client = MultiServerMCPClient(
        {
            "campus-rooms": {
                "command": sys.executable,  # the same Python/venv running this script
                "args": [str(SERVER_PATH)],
                "transport": "stdio",
            }
        }
    )

    # Spawns server.py and converts its MCP tools into LangChain tools.
    tools = await client.get_tools()
    print(f"Loaded tools: {[t.name for t in tools]}\n", file=sys.stderr)

    agent = create_react_agent(
        build_llm(),
        tools,
        prompt=(
            f"Today is {date.today().isoformat()}. "
            "You are a helpful campus assistant. Use tools to look up facts; "
            "never guess room availability. Turn relative dates like 'tomorrow' "
            "into YYYY-MM-DD before calling a tool. If a tool returns an error, "
            "fix the arguments and try again, or explain the problem to the user."
        ),
    )

    result = await agent.ainvoke(
        {"messages": [("user", question)]},
        config={"recursion_limit": RECURSION_LIMIT},
    )

    # Print the full trace so you can SEE the ReAct loop: very useful for learning.
    for msg in result["messages"]:
        msg.pretty_print()


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "Is room LH-101 free on 2026-10-10 at 10:00? What about LAB-3?"
    asyncio.run(main(q))
