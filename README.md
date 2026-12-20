# Syntax Nova: Government Scheme Navigator

A voice-first, multilingual WhatsApp agent that finds the government schemes a
family qualifies for, with the exact rule and official source for each, and a
human volunteer approving every message. Built on the ArQ × NEAR AI Builder Kit
(below).

- **Our code:** [`navigator/`](navigator/): setup, demo and design
- **Tests:** [`TESTING.md`](TESTING.md)
- **Quick demo (no LLM needed):** `python -m navigator.demo chat --persona navigator/personas/sunita_mr.json`

---

# ArQ × NEAR AI — Builder Kit

Starter code for the **6-month AI Agent Builder Cohort** (18 student teams).

Everything here is **local-first**: by default it runs on your laptop against
[Ollama](04-local-first/ollama_setup.md) and costs **$0**. You only point it at
NEAR AI Cloud once your agent works and you're ready to demo or ship.

> **Why local-first?** Each member is planned to get **US $5/month** of NEAR AI
> Cloud credits (up to $20 for a team of four; still to be confirmed).
> That's plenty for demos and final testing. It is *not* enough for debugging
> loops, prompt tweaking, or a runaway agent calling a tool 400 times. Make
> those mistakes on Ollama, where they're free.

---

## Quick start

New to this? Follow **[GETTING_STARTED.md](GETTING_STARTED.md)**: a one-hour, step-by-step guide for Windows and macOS, from your team's copy to your own first tool.

```bash
# 1. Install Ollama and pull the two baseline models (see 04-local-first/)
ollama pull llama3.1:8b
ollama pull qwen2.5-coder:7b

# 2. Run the MCP starter agent
cd 01-mcp-starter
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python agent.py "Is room LH-101 free tomorrow at 10:00?"
```

---

## What's in the repo

| Folder | What it is | Why it matters |
|---|---|---|
| [`01-mcp-starter/`](01-mcp-starter/) | A FastMCP tool server plus a LangGraph ReAct agent that talks to it over stdio | The basic building block: an LLM that can call your tools through a standard protocol |
| [`02-ironclaw-sandbox/`](02-ironclaw-sandbox/) | An IronClaw runtime config template and a sandboxed WASM tool package | Tools run in a locked box with CPU, memory, and network limits, so a bad tool can't hurt the host |
| [`03-attestation/`](03-attestation/) | A conceptual Intel TDX quote verifier | How you *prove* a model really runs inside a NEAR AI TEE |
| [`04-local-first/`](04-local-first/) | Ollama setup guide | Your $0 dev environment |

---

## Cohort tracks: where to focus

| Track | Focus folders | Notes |
|---|---|---|
| **Safe & Controlled AI** | `02-ironclaw-sandbox/` | Tight sandbox policies, human approval for risky actions, loop caps |
| **Private & Verifiable AI** | `02-ironclaw-sandbox/`, `03-attestation/` | TEE-hosted models only, and a verifiable "runs in a TEE" badge for users |
| **Research & Code Assistants** | `01-mcp-starter/` | MCP tools for search, papers and data sources. For code, use `qwen2.5-coder:7b` locally with tools for repos, tests and linters |
| **Campus & Industrial Operations** | `01-mcp-starter/`, IronClaw connectors (`02-ironclaw-sandbox/`) | Real-world connectors (calendars, sheets, ticketing) behind network allowlists. Anything that writes needs human approval |
| **Open Innovation** | `01-mcp-starter/`, local Ollama routing (`04-local-first/`) | Anything else: compare open-weight models, route by task, or go multi-modal with vision models |

---

## NEAR AI routing: read this before you spend credits

| Tier | What it is | Privacy | When to use |
|---|---|---|---|
| **Local Ollama** | Open-weight models on your laptop | Never leaves your machine. **$0** | All development, debugging, and evals |
| **NEAR AI TEE-hosted** | Models on NEAR AI's own GPUs inside Intel TDX confidential VMs (TEE badge at [cloud.near.ai/models](https://cloud.near.ai/models)) | Private and verifiable with attestation | Demos, production, anything with user data |
| **NEAR AI third-party** | Everything else, proxied through NEAR's gateway to another provider: closed models (GPT, Claude, Gemini) *and* some open ones (DeepSeek, Kimi) | Only NEAR's gateway is verified, not where the model runs. **Not private.** | Only when you truly need that model. Ask your mentor first |

Rule of thumb: **Ollama → TEE-hosted → (rarely) third-party.**

Good TEE-hosted picks with tool calling: `z-ai/glm-5.3-flash` (cheapest) and
`Qwen/Qwen3.6-35B-A3B-FP8`. Model lists change, so check the live list with
`curl -s https://cloud-api.near.ai/v1/models` before picking. Prices vary a
lot: some third-party models cost 10-100x more per token, so check before you
switch.

---

## Security ground rules (all tracks)

1. **Never commit secrets.** API keys go in `.env` (already in `.gitignore`).
2. **Tools run sandboxed.** If a tool touches the network or the filesystem, it
   gets an IronClaw policy with fuel, memory, and allowlist limits.
3. **Least privilege.** Allowlist only the domains a tool actually needs.
   Never expose env vars to tools.
4. **Cap your loops.** Every agent has a max-iterations / recursion limit.

---

## Using this repo

Click **"Use this template"** on GitHub to create your team's own copy. Don't
fork it, and don't push to this repo directly.
