# Scheme Navigator: starter code

Team **Syntax Nova**, ArQ × NEAR AI Builder Cohort (Open Innovation track).

A voice-first, multilingual WhatsApp agent that helps low-income families in
Navi Mumbai and Raigad find the government schemes they qualify for. This
folder is the starting point: the rules engine, the 8-question interview in
Hindi and Marathi, the MCP tool server, the LLM agent and the safety layer.
WhatsApp, voice (Bhashini) and the volunteer dashboard come next.

## What works today

| Piece | File | Status |
|---|---|---|
| Scheme rules (4 schemes, with source links) | `schemes/*.json` | Working; team still has to verify each rule against the official PDF |
| Rules engine: eligible / maybe / not eligible | `eligibility.py` | Working, tested |
| Interview: 8 questions in Hindi, Marathi, English | `interview.py` | Working, tested |
| Approval queue, audit log, `/pause`, Aadhaar masking | `safety.py` | Working, tested |
| MCP tool server (FastMCP) | `server.py` | Working, tested |
| LangGraph agent (Ollama or NEAR AI TEE) | `agent.py` | Wiring tested with a scripted model; needs a real run on Ollama |
| Terminal demo, no LLM needed | `demo.py` | Working |

Schemes included: PM-KISAN, Mukhyamantri Majhi Ladki Bahin Yojana, PM Shram
Yogi Maan-dhan (PM-SYM) and Atal Pension Yojana. Month 2 target is 15.

## How it fits together

```
Citizen reply ──► interview.py (8 questions, parsed by code)
                     │ profile
                     ▼
               eligibility.py ◄── schemes/*.json (rules + source URL + last verified)
                     │ ranked results, with the rule that matched and the source
                     ▼
               safety.ApprovalQueue ──► volunteer approves ──► send (blocked by /pause)
                     ▲
agent.py (LLM) ──MCP──► server.py tools: list_schemes, check_eligibility,
                                         queue_reply_for_approval  (no send tool)
```

**The LLM never decides eligibility.** It understands the message, calls
`check_eligibility`, and explains the result. The rules engine decides. If a
fact is missing, the scheme comes back as `maybe` with the exact thing to
confirm, instead of a guess.

## Setup

You need Python 3.10 or newer. Run everything from the **repo root**.

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r navigator/requirements.txt
cp navigator/.env.example navigator/.env
```

**Windows (PowerShell)**

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r navigator\requirements.txt
copy navigator\.env.example navigator\.env
```

If Hindi or Marathi text looks garbled on Windows, run `$env:PYTHONUTF8=1`
first, and use Windows Terminal.

## Run the demo (no LLM, no internet)

Replay a synthetic persona in Marathi, with a volunteer approving at the end:

```bash
python -m navigator.demo chat --persona navigator/personas/sunita_mr.json
```

Answer the questions yourself, in Hindi:

```bash
python -m navigator.demo chat --lang hi
```

You will see the WhatsApp-style chat, the family plan with rules and sources,
and then a volunteer prompt. Nothing is "sent" until the volunteer types `y`.

Other commands:

```bash
python -m navigator.demo queue                          # replies waiting for approval
python -m navigator.demo approve <id> --volunteer Shubhra
python -m navigator.demo pause                          # off switch: nothing is sent
python -m navigator.demo resume
```

The queue, the audit log (`audit.jsonl`) and the pause switch live in
`navigator/data/`, which is gitignored.

## Run the LLM agent

Start Ollama and pull the model first (see `04-local-first/ollama_setup.md`):

```bash
ollama pull llama3.1:8b
python -m navigator.agent --lang hi "मेरी उम्र 34 है, मैं महाराष्ट्र में घरेलू काम करती हूँ, महीने के 8000 कमाती हूँ"
```

Read the tool messages in the output, not only the final answer. If the answer
disagrees with what `check_eligibility` returned, the model made it up.

For demos, switch to a NEAR AI **TEE-hosted** model in `navigator/.env`
(`LLM_BACKEND=nearai`, `pip install langchain-openai`). Personal data must
never go to a third-party model.

## Safety limits

| Rule | Where | Value |
|---|---|---|
| Max agent steps (LangGraph recursion limit) | `safety.MAX_AGENT_STEPS` | 15 |
| Max failed calls to one tool in a row | `safety.MAX_TOOL_RETRIES` | 3, then stop and log an alert |
| Human approval before sending | `safety.ApprovalQueue` | Always; needs a volunteer name |
| Off switch | `demo pause` / `safety.pause()` | Blocks every send |
| Aadhaar | `safety.mask_aadhaar()` | Masked to the last 4 digits before logging, queuing or the model |

## Adding a scheme

1. Copy one file in `schemes/` and give it a new `id`.
2. Write each rule as `field`, `op` (`eq`, `ne`, `gte`, `lte`, `between`, `in`),
   `value`, and an `explain` text in `en`, `hi` and `mr`.
3. Set `source_url` to the official guideline or myScheme page, and
   `last_verified` to the date you checked it. Set `verified_by_team` to `true`
   once a team member has read the official source.
4. Add a persona in `personas/` with the answer you expect, and run `pytest`.

Field names the rules can use are the ones `interview.py` and
`server.check_eligibility` produce.

## Known limits

- The rules are simplified starting points, written from public summaries.
  They are marked `verified_by_team: false` until checked against the official
  guidelines.
- Occupation decides `owns_farmland`, so a homemaker in a farming family won't
  see PM-KISAN yet. A follow-up question can fix this.
- Ladki Bahin always asks to confirm "no four-wheeler", and APY always asks to
  confirm a bank account, because the 8 questions don't cover them.
- There is no WhatsApp, voice or dashboard yet. `demo.py` prints to the
  terminal instead of sending.
