# Getting started: your first hour with the Builder Kit

This guide takes your team from an empty laptop to an agent that uses **your own** tool. Do it together in your first week. It takes about an hour, most of it downloads.

By the end you will:

1. have your team's own copy of the kit,
2. run the example agent on your laptop for free,
3. understand what each file does, and
4. replace the example tool with one from your project.

---

## Step 1: Make your team's copy (5 minutes)

One person (the team lead) does this:

1. Open the Builder Kit on GitHub and click **Use this template → Create a new repository**. Don't fork it.
2. Name it after your team, for example `paper-pals`.
3. Under **Settings → Collaborators**, add your teammates and your mentor.

Everyone else then clones it:

```bash
git clone https://github.com/<your-team>/<your-repo>.git
cd <your-repo>
```

## Step 2: Install Ollama and a model (15 to 30 minutes)

Ollama runs AI models on your own laptop, so development costs nothing. Follow [`04-local-first/ollama_setup.md`](04-local-first/ollama_setup.md), then pull the model:

```bash
ollama pull llama3.1:8b
```

It's about 5 GB, so start it early. On macOS and Windows the Ollama app keeps running in the background. On Linux, run `ollama serve` in a separate terminal.

> **Use the 8B model, not a smaller one.** We tried `llama3.2:1b`: it sent the tool's arguments in the wrong shape, got an error, and then **made up an answer**. Small models are bad at calling tools. If your laptop has only 8 GB of RAM, try `llama3.2:3b` and expect rougher results.

## Step 3: Run the example agent (10 minutes)

You need Python 3.10 or newer.

**macOS / Linux**

```bash
cd 01-mcp-starter
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python agent.py "Is room LH-101 free tomorrow at 10:00?"
```

**Windows (PowerShell)**

```powershell
cd 01-mcp-starter
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python agent.py "Is room LH-101 free tomorrow at 10:00?"
```

Every time you open a new terminal, activate the environment again (`source .venv/bin/activate` or `.venv\Scripts\activate`).

### Reading the output

The agent prints every step, not just the answer. You should see:

1. **Human Message**: your question.
2. **Ai Message** with a tool call: the model decides to call `check_room_availability` with `room_id`, `date` and `slot`.
3. **Tool Message**: what the tool returned. For LH-101 at 10:00 that's `"available": false`, because the example data has it booked.
4. **Ai Message**: the final answer, which should say the room is **not** free.

**Always read the tool messages, not only the last line.** If the final answer doesn't match what the tool returned, the model made it up. That's the most important habit in this cohort.

## Step 4: Understand the two files (15 minutes)

`agent.py` starts `server.py` by itself. You never run the server yourself.

| File | What it does | What you change |
|---|---|---|
| `server.py` | **The tools.** Functions the AI is allowed to call. | Replace the room tool with your project's tools. |
| `agent.py` | **The brain.** Gives your question and the tools to the model, then loops: think, call a tool, read the result, think again. | The instructions (`prompt=`) and, rarely, the model. |
| `.env` | Settings: which model to use and, later, your NEAR AI key. Never committed. | `LLM_BACKEND`, `OLLAMA_MODEL`, `NEARAI_*`. |

Three things worth knowing:

- **The comment under a tool is for the AI.** FastMCP turns the docstring and type hints into the description the model reads. A vague comment means wrong calls.
- **Treat the AI's arguments as untrusted.** The example checks the room, the date and the time, and returns a clear error the model can fix. Do the same in your tools.
- **The agent stops after 12 steps** (`RECURSION_LIMIT` in `agent.py`), so a confused model can't loop forever and burn credits.

## Step 5: Add your own tool (15 minutes)

Pick one small, read-only thing your project needs, such as fetching a paper, reading a timetable or looking up a product. Add it to `server.py` next to the example:

```python
@mcp.tool()
def get_canteen_menu(day: str) -> dict:
    """Get the campus canteen menu for one day.

    Args:
        day: Day of the week in English, e.g. "Monday".
    """
    menus = {"Monday": ["Poha", "Dal rice"], "Tuesday": ["Upma", "Rajma rice"]}
    menu = menus.get(day.capitalize())
    if menu is None:
        return {"ok": False, "error": f"No menu for '{day}'. Known days: {sorted(menus)}"}
    return {"ok": True, "day": day.capitalize(), "menu": menu}
```

Then update the instructions in `agent.py` so they describe your assistant, and ask a question only your tool can answer:

```bash
python agent.py "What's on the canteen menu on Monday?"
```

The line `Loaded tools: [...]` at the top should list your new tool. Start with fake data like this, get the agent working, then connect the real source. Keep the tool's name and arguments the same and the agent won't need to change.

To test a tool without the AI, run `mcp dev server.py`. It opens the MCP Inspector in your browser, where you can call each tool by hand.

## Step 6: Switch to NEAR AI for demos (later, when it works)

Do all your development and debugging on Ollama. Switch only when you're ready to demo or test with real users.

1. Install the extra package:

   ```bash
   pip install langchain-openai
   ```

2. Create an API key on [NEAR AI Cloud](https://cloud.near.ai).
3. In `.env`, comment out the Ollama lines and fill in:

   ```
   LLM_BACKEND=nearai
   NEARAI_BASE_URL=https://cloud-api.near.ai/v1
   NEARAI_API_KEY=your-key-here
   NEARAI_MODEL=z-ai/glm-5.3-flash
   ```

4. Run the same command. No code changes are needed.

Pick a model with the **TEE badge** at [cloud.near.ai/models](https://cloud.near.ai/models): these run in NEAR AI's secure hardware. Read the routing table in the [README](README.md) before using anything else, and never commit `.env`.

---

## When something goes wrong

| What you see | What to do |
|---|---|
| `Connection refused` or `localhost:11434` | Ollama isn't running. Open the Ollama app, or run `ollama serve`. |
| `model "llama3.1:8b" not found` | Run `ollama pull llama3.1:8b`, or set `OLLAMA_MODEL` in `.env` to a model you have (`ollama list`). |
| `ModuleNotFoundError` | Your environment isn't active. Activate `.venv` and run `pip install -r requirements.txt` again. |
| `KeyError: 'NEARAI_API_KEY'` | `LLM_BACKEND=nearai` is set but the key isn't in `.env`. |
| `ModuleNotFoundError: langchain_openai` | You switched to NEAR AI: run `pip install langchain-openai`. |
| `Error executing tool ... validation errors` | The model sent bad arguments. Use a bigger model, and make the tool's comment clearer. |
| `GraphRecursionError` | The agent hit the 12-step limit. Read the trace to see where it looped; usually a tool keeps returning an error the model can't fix. |
| The answer disagrees with the tool message | The model made it up. Use a bigger model, and tell it in the prompt to answer only from tool results. |
| Very slow answers | Normal for the first run while the model loads. If it stays slow, try a smaller model or ask at office hours. |

## What next

- Your track's folders are listed in the [README](README.md#cohort-tracks-where-to-focus).
- Write your milestone plan in the ArQ cohort repo for Gate 1.
- Stuck for more than an hour? Ask in the cohort group or at office hours.
