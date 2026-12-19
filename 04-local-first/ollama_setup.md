# Local-First Setup: Ollama

Develop against local models first, at **$0**. Switch to NEAR AI Cloud only to
demo or ship.

## 1. Install Ollama

| OS | Command |
|---|---|
| **macOS** | `brew install ollama`, or download the app from <https://ollama.com/download> |
| **Linux** | `curl -fsSL https://ollama.com/install.sh \| sh` |
| **Windows** | Download the installer from <https://ollama.com/download> |

Start the server (the desktop app does this automatically):

```bash
ollama serve
```

It listens on `http://localhost:11434`.

## 2. Pull the two baseline models

```bash
ollama pull llama3.1:8b        # general-purpose, good tool calling (~4.9 GB)
ollama pull qwen2.5-coder:7b   # code-focused, good for code assistants (~4.7 GB)
```

Pull them on campus Wi-Fi, not mobile data.

## 3. Smoke test

```bash
ollama run llama3.1:8b "Say hi in five words."
ollama list
```

Test the API the agents use:

```bash
curl http://localhost:11434/api/chat -d '{
  "model": "llama3.1:8b",
  "messages": [{"role": "user", "content": "ping"}],
  "stream": false
}'
```

## 4. Hardware notes

- **8B models in 4-bit (the default) need about 6–8 GB of free RAM/VRAM.**
  16 GB laptops are comfortable. 8 GB laptops will work, slowly, with other
  apps closed.
- Apple Silicon Macs use the GPU automatically and run fast.
- If your machine struggles, try smaller models for iteration
  (`llama3.2:3b`, `qwen2.5-coder:3b`) and the 8B models for final checks.

## 5. Routing: which model when?

| Task | Local model | Production (NEAR AI TEE-hosted) |
|---|---|---|
| General agent / tool calling | `llama3.1:8b` | `z-ai/glm-5.3-flash` |
| Code generation / review | `qwen2.5-coder:7b` | `Qwen/Qwen3.6-35B-A3B-FP8` |
| Vision (multi-modal projects) | `llama3.2-vision`, `qwen2.5vl` | `Qwen/Qwen3-VL-30B-A3B-Instruct` (no tool calling), or `z-ai/glm-5.3-flash` (accepts images) |

NEAR AI's model list changes. Check `curl -s https://cloud-api.near.ai/v1/models`
and pick only TEE-hosted models (TEE badge at cloud.near.ai/models). Some
open-weight models there, such as DeepSeek and Kimi, are proxied to other
providers and are **not** TEE-hosted.

Switch the starter agent with one env var. No code changes:

```bash
LLM_BACKEND=ollama OLLAMA_MODEL=qwen2.5-coder:7b python agent.py "..."
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `connection refused :11434` | Ollama isn't running. Run `ollama serve` |
| `model not found` | Run `ollama pull <model>` |
| Agent never calls tools | Use `llama3.1:8b` or `qwen2.5-coder:7b`, since not every model supports tool calling. Keep `temperature=0` |
| Very slow responses | Close other apps, or drop to a 3B model while iterating |
