# PromptOptimizer 0.2 — Qwen 3.5 9B

A local-first, Qwen 3.5 9B-powered prompt optimizer and portable browser extension. Improve a draft before sending it to ChatGPT, Gemini, Claude, Copilot, Perplexity, DeepSeek, or another text-based assistant. This is a functional **model-backed prototype**, not newly pretrained or fine-tuned weights.

## Architecture

```text
Chrome / Edge extension  ─┐
Your own app / HTTP client ├── authenticated local API ─── configurable chat model
                          │       validation + prompt       (Ollama or another
                          └── result with clarifications    OpenAI-compatible endpoint)
```

The browser extension does not directly integrate with or modify other AI providers. It imports deliberately selected text when the browser permits it, accepts pasted prompts everywhere, and returns an editable result that you copy into the destination. No automatic submission. Native/mobile apps can use copy/paste or integrate the HTTP API on the same authorized machine; a separate native integration would be necessary.

## Quick start (Windows, macOS, Linux)

1. Install [Python 3.10+](https://www.python.org/downloads/) and [Ollama](https://ollama.com/). Start Ollama if it is not running. Make sure you have enough local RAM/storage for the model. The backend itself has no pip dependencies.
2. Clone this repository (or download the ZIP from GitHub) and open a terminal **inside the project folder**.

   ```sh
   git clone https://github.com/gokulb16/prompt_optimizer.git
   cd prompt_optimizer
   ```
3. Update Ollama if needed, then download the default Qwen 3.5 9B model:

   ```sh
   ollama pull qwen3.5:9b
   ```

   This is a multi-gigabyte download (Ollama lists approximately 6.6–7.6 GB depending on the variant), and running the model requires additional memory. The application's system instructions specialize the pretrained model without modifying its weights. Review the model's terms before redistribution or commercial use.
4. Start the local API:

   ```sh
   python serve.py
   ```

   On some systems use `python3 serve.py` or `py serve.py`. Keep the terminal open. Copy the **local access token** printed there. It changes each time unless you supply your own strong `OPTIMIZER_TOKEN` environment variable.
5. Install the browser extension for development:
   - Chrome: open `chrome://extensions`; Edge: open `edge://extensions`.
   - Enable Developer mode, select **Load unpacked**, and select the **extension** directory inside this project.
   - Pin and open **PromptOptimizer**. Use **Open sidebar** before entering a prompt to keep the optimizer open alongside a website while local inference runs (on compatible Chromium browsers). The ordinary popup is still available.
   - In Settings, paste the access token, click **Save token**, then **Check connection**.
   - The native Ollama connection check verifies whether the configured tag is listed as installed. Inference has not been tested until you optimize a prompt. If the model is missing, download it; if Ollama is unreachable, start/update Ollama.
6. Paste or explicitly import a selection, choose the target AI and mode, and click **Optimize prompt**. Review the model name, elapsed time, clarifying questions and any possible constraint warnings. Edit the result if needed, click **Copy**, and paste into the AI assistant you prefer. **Clear** removes the current in-memory prompt and result. Do not close the popup during a long request; use the sidebar instead.

Optional: create a named Qwen 3.5 9B specialization using the Modelfile. This is configuration, not fine-tuning:

```sh
ollama create prompt-optimizer-qwen35 -f model/Modelfile
```

Then set `LLM_MODEL=prompt-optimizer-qwen35` before starting the API. The model instructions are also supplied by the engine. If the 9B model cannot run on your hardware, you can deliberately select a smaller model such as `qwen3.5:4b` after pulling it; it is not the default and has not been benchmarked here.

## Example (illustrative, not a measured inference result)

**Input:** Explain binary search.

**Suggested output:** Explain binary search in beginner-friendly terms. Include the sorted-input requirement, a step-by-step example, and its time complexity.

**Changes:** Specify the explanation structure and make the prerequisite clear.

## Configure the model

The API always listens on loopback (127.0.0.1). The extension expects port 8765. Configure the *model endpoint* with environment variables in the same terminal before starting the API.

| Variable | Default | Purpose |
| --- | --- | --- |
| LLM_PROVIDER | ollama | Native local Ollama adapter; use `openai` for the compatibility adapter. An existing LLM_ENDPOINT selects the compatibility adapter unless LLM_PROVIDER is set explicitly. |
| LLM_MODEL | qwen3.5:9b | Model name for native Ollama; set explicitly for other providers. |
| OLLAMA_URL | http://127.0.0.1:11434 | Native Ollama base URL, restricted to loopback. |
| OLLAMA_NUM_CTX | 8192 | Context size, 4096–32768; larger sizes may require more memory. |
| OLLAMA_THINK | false | Request non-thinking output for normal prompt editing; true or default are optional overrides. |
| LLM_TIMEOUT_SECONDS | 240 | Model connection/read timeout, 10–600 seconds. |
| LLM_ENDPOINT | http://127.0.0.1:11434/v1/chat/completions | For compatibility mode: full chat-completions URL. Use HTTPS for remote providers. |
| LLM_API_KEY | unset | Model-provider API key for compatibility mode, only if needed. Stored in server environment, not extension. |
| LLM_JSON_MODE | 1 | Compatibility mode only: set to 0 if the provider does not support response_format; strict parsing still applies. |
| OPTIMIZER_TOKEN | random per startup | Local API authentication token (at least 24 characters). Prefer a secure random token. |

PowerShell example for the optional named model:

```powershell
$env:LLM_MODEL = "prompt-optimizer-qwen35"
python serve.py
```

macOS/Linux equivalent:

```sh
LLM_MODEL=prompt-optimizer-qwen35 python3 serve.py
```

A remote provider requires its own enabled account, model, supported API and billing where applicable. The adapter sends the original prompt and supplied context to that configured remote provider. Do not provide secrets or sensitive personal information. Do not confuse the local API token with a provider API key. Use a provider that supports a chat completion API with system/user messages and text output. Other protocol families need separate adapters.

## Model behavior

- Intent preservation: retain exact entities, constraints, quantities, code, and language.
- Context and ambiguity: structure the request, give optional clarifying questions, and avoid fabricated context.
- Three rewrite modes: concise, balanced, detailed.
- Advisory platform profiles: universal, ChatGPT, Gemini, Claude, Copilot, Perplexity, DeepSeek.
- Native Ollama response schema plus strict server-side JSON validation, with editable optimized prompt, changes and clarifying questions.
- Non-thinking generation requested by default for a short editing task; the native response's separate reasoning field is not returned or logged.
- Lexical checks for possible missing numbers, quotations and backtick-quoted code/identifiers; warnings do not prove semantic drift or absence of drift.
- Model readiness, response time and one in-flight generation at a time to avoid concurrent local-model requests.
- The optimizer is instructed not to answer the user's prompt or amplify harmful requests.

No artificial quality scores are generated. A model may still hallucinate, change the user's intent, ignore the optimization instructions, or return invalid JSON. The engine validates format and rejects malformed responses; format validation does not prove that the content is correct or safe. Review every result before use.

## Universal API for other applications

Authenticate with the local access token. Send JSON to:

```
POST http://127.0.0.1:8765/optimize
Authorization: Bearer <LOCAL_TOKEN>
Content-Type: application/json
```

Request:

```json
{
  "prompt": "Explain binary search",
  "platform": "universal",
  "mode": "balanced",
  "context": "First-year computer science student"
}
```

Response shape on success (illustrative values, not measured timings):

```json
{
  "optimized_prompt": "Explain binary search for a first-year computer science student. Include the sorted-input requirement, a step-by-step example and time complexity.",
  "changes": ["Added audience and explanation structure"],
  "questions": [],
  "model": "qwen3.5:9b",
  "warnings": [],
  "elapsed_ms": 1234
}
```

`platform` and `mode` default to universal and balanced. `context` is optional. Limits: prompt 8000 characters, context 2000 characters. Errors are returned as JSON with an error message (400 validation, 401 unauthorized, 403 origin/host, 413 size, 415 media type, 429 model busy, 502 model/output issues).

A minimal Python example (replace the token securely, don't commit it):

```python
import json
import os
import urllib.request

token = os.environ["OPTIMIZER_TOKEN"]
request = urllib.request.Request(
    "http://127.0.0.1:8765/optimize",
    data=json.dumps({"prompt": "Explain binary search"}).encode(),
    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
)
with urllib.request.urlopen(request, timeout=615) as response:
    print(json.load(response)["optimized_prompt"])
```

`GET /health` with the same bearer token returns API status, configured model name, `model_ready` (true if the native Ollama tag is listed, false if unavailable, null for the compatibility provider), and a note. A listed tag is not proof of successful inference. Standard clients can call from the local machine. The prototype is not a public hosted service; ordinary web origins are rejected. Production SDKs, mobile apps, or server deployment require explicit authentication, HTTPS, privacy controls, limits, and security review.

## Tests

From the project root:

```sh
python -m unittest discover -s tests -v
```

Tests exercise request/response validation, native Ollama payload and readiness against a mock endpoint, compatibility provider, warnings, concurrent-generation protection, untrusted prompt boundaries, authentication, browser-origin/host restrictions, request limits, and dataset export. A separate popup event-flow smoke test using mocked browser and model APIs can be run with `node tests/test_popup.js` (requires Node.js). A real Chromium extension launch could not be verified because the build environment lacks a usable browser executable. Real model inference and training require external downloads and compute and were not run during this build.

## Fine-tuning a dedicated LLM (optional; not required for the plugin)

There are 28 original seed training records and 6 separate development/validation records in `training/`. They cover coding, learning, writing, constraints, research, ambiguity and safe handling. This small illustrative corpus is **not** enough to train a reliable model. To build a real specialized model, collect more representative, consented or original examples, deduplicate, review quality and hold back an independent final test set. Never train on private prompts without consent.

Prepare separate train/validation chat-format datasets for future Qwen 3.5 9B supervised fine-tuning:

```sh
python training/export_chat_data.py
```

The exporter validates the model-output format, rejects duplicated prompts across splits and writes system/user/assistant messages. It does not download or train model weights. **Qwen 3.5 9B LoRA training has not been implemented or run yet.** Its architecture and training dependencies require a model-specific implementation and GPU validation. The earlier `training/train_lora.py` and `training/requirements.txt` are retained explicitly as a legacy Qwen2.5-Instruct text-model example; they are not a Qwen 3.5 training pipeline. The small training/validation split is not an independent accuracy benchmark.

To run the validation prompts against your configured live model, first set `OPTIMIZER_TOKEN` in your shell to the server's token (do not commit the token):

```sh
python training/evaluate.py --output evaluation.jsonl
```

Review each candidate against the reference using the included fields: intent, constraints, no invented details, clarity, and safety/usefulness. Measure performance against a baseline model on a larger independent test set before making accuracy claims. The script reports responses received, median latency and possible constraint warnings, not quality scores.

## Security and limitations

- The local service is bound to 127.0.0.1, requires a bearer token, rejects arbitrary web origins and unexpected Host values, and does not log request content.
- The extension requests temporary active-tab access for importing selected text. It does not read entire pages, capture passwords, run on every website automatically, store prompt history, or submit prompts to other sites.
- The extension stores only the local access token in browser-local extension storage; protect your browser profile. Do not share the token.
- A local model is the default; any explicitly configured remote model changes where prompt data is sent. This project does not control the provider's storage or data processing.
- This is not production-hardened. There is no per-user account system, production rate-limiting, independent semantic safety classifier, store publication or guarantee of compatibility with every interface. Only one inference runs at a time in this local prototype. Browser popups may close when switching tabs; open the sidebar before typing or copy the result before leaving. Opening the sidebar starts a new in-memory workspace; no draft history is persisted.
- The selection import may fail on restricted pages, other tabs without an active-tab grant or editors such as cross-origin frames; paste manually instead. The sidebar requires a browser supporting the Chromium sidePanel API.

## Files

- `optimizer/engine.py` — optimization contract and validation.
- `optimizer/ollama.py` — native local Qwen 3.5 9B chat, structured output and model readiness.
- `optimizer/config.py` — local/compatibility provider selection.
- `optimizer/audit.py` — advisory lexical warnings.
- `optimizer/provider.py` — interchangeable chat-completions adapter.
- `serve.py` — authenticated loopback API.
- `extension/` — installable Chromium extension source.
- `model/Modelfile` — specialized local model configuration.
- `training/` — original seed data, optional training and evaluation tools.
- `tests/` — backend tests.

## Documentation references

- Ollama Qwen model: https://ollama.com/library/qwen3.5:9b
- Ollama chat: https://docs.ollama.com/api/chat
- Ollama model list: https://docs.ollama.com/api/tags
- Ollama structured output: https://docs.ollama.com/capabilities/structured-outputs
- Browser sidebar: https://developer.chrome.com/docs/extensions/reference/api/sidePanel
- Browser activeTab permissions: https://developer.chrome.com/docs/extensions/develop/concepts/activeTab
