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
| `tests/test_eligibility.py` | All 15 scheme files load and have sources; unknown facts give `maybe`; a failed rule gives `not_eligible` with the reason; `any` groups follow three-valued logic; age and income boundaries; ranking; language output |
| `tests/test_golden.py` | **Month 2 eval:** 50 golden synthetic profiles in `tests/golden/profiles.json`; the score must be 95% or more, and each profile also has its own test so a failure names the person |
| `tests/test_interview.py` | Adaptive interview never asks more than 8 questions (100 combinations of age, gender and work); age comes first; facts for failed schemes are not asked; common-sense skips; every rule field has a question; every persona gets its expected result; numbers in Latin or Devanagari digits; options by number or word; the plan shows rule, source, documents and the disclaimer |
| `tests/test_safety.py` | Aadhaar masking (also Devanagari digits), not touching longer numbers; nothing is sent without approval; rejected messages are never sent; approval needs a volunteer name and is audited; `/pause` blocks even approved messages |
| `tests/test_server.py` | Each MCP tool called directly; bad input returns a clear error; the server has no send tool |
| `tests/test_agent.py` | The real MCP server over stdio with a scripted fake model: the agent calls `check_eligibility` and only queues the reply; it stops after 3 failed tool calls and logs an alert; it stops at the 15-step limit; Aadhaar is masked before the model sees it |
| `tests/test_demo.py` | The terminal demo end to end: approved, rejected, and paused |

## Adding a test case for a scheme

Two kinds of test data:

- **Golden profiles** (`tests/golden/profiles.json`): a ready profile and the
  expected status of every scheme. Work out `expected` yourself from the
  official guideline. Never copy it from the engine's output, or the test only
  proves the engine agrees with itself. Set `reviewed_by` to your name once you
  have checked a row.
- **Personas** (`navigator/personas/`): answers keyed by question (`"age": "34"`)
  plus `expected`. They test the interview and the engine together, so the
  expected result depends on which 8 questions get asked.

Run only the eval with `pytest tests/test_golden.py -q -s` to see the score.

## Manual check with a real model

The agent tests use a scripted model. Before a demo, also run the real agent
on Ollama (see `navigator/README.md`) and check that the final answer matches
the `check_eligibility` tool message.
