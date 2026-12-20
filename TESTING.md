# Testing guide

All tests run offline. They don't need Ollama, an API key or the internet.

```bash
pip install -r navigator/requirements.txt
pytest
```

Every test gets its own temporary data folder, so tests never touch your real
approval queue or audit log.

## What is covered

| File | What it checks |
|---|---|
| `tests/test_eligibility.py` | Scheme files load and have sources; unknown facts give `maybe`; a failed rule gives `not_eligible` with the reason; age and income boundaries; ranking; language output; every persona in `navigator/personas/` gets its expected result |
| `tests/test_interview.py` | At most 8 questions; numbers in Latin or Devanagari digits; options by number or word; bad answers are rejected; every question exists in all 3 languages; the plan shows sources and the disclaimer |
| `tests/test_safety.py` | Aadhaar masking (also Devanagari digits), not touching longer numbers; nothing is sent without approval; rejected messages are never sent; approval needs a volunteer name and is audited; `/pause` blocks even approved messages |
| `tests/test_server.py` | Each MCP tool called directly; bad input returns a clear error; the server has no send tool |
| `tests/test_agent.py` | The real MCP server over stdio with a scripted fake model: the agent calls `check_eligibility` and only queues the reply; it stops after 3 failed tool calls and logs an alert; it stops at the 15-step limit; Aadhaar is masked before the model sees it |
| `tests/test_demo.py` | The terminal demo end to end: approved, rejected, and paused |

## Adding a test case for a scheme

Add a persona JSON file to `navigator/personas/` with the 8 answers and the
`expected` statuses (only schemes that are `eligible` or `maybe`). The persona
test picks it up automatically. The Month 2 target is 50 synthetic profiles at
95% or better.

## Manual check with a real model

The agent tests use a scripted model. Before a demo, also run the real agent
on Ollama (see `navigator/README.md`) and check that the final answer matches
the `check_eligibility` tool message.
