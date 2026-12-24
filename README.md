# PromptOptimizer 0.1

A local-first, LLM-powered prompt optimizer and portable browser extension. Improve a draft before sending it to ChatGPT, Gemini, Claude, Copilot, Perplexity, DeepSeek, or another text-based assistant. This is a functional **model-backed prototype**, not newly pretrained or fine-tuned weights.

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
3. Create a specialized local model from the supplied Modelfile:

   ```sh
   ollama pull qwen2.5:3b
   ollama create prompt-optimizer -f model/Modelfile
   ```

   The Modelfile specializes the base model with system instructions and decoding parameters. It does not change the model's learned weights. Review the base model's terms before redistributing weights or commercial use.
4. Start the local API:

   ```sh
   python serve.py
   ```

   On some systems use `python3 serve.py` or `py serve.py`. Keep the terminal open. Copy the **local access token** printed there. It changes each time unless you supply your own strong `OPTIMIZER_TOKEN` environment variable.
5. Install the browser extension for development:
   - Chrome: open `chrome://extensions`; Edge: open `edge://extensions`.
   - Enable Developer mode, select **Load unpacked**, and select the **extension** directory inside this project.
   - Pin and open **PromptOptimizer**.
   - In Settings, paste the access token, click **Save token**, then **Check connection**.
   - A successful connection check verifies the API, not model inference. Test with a prompt.
6. Paste or explicitly import a selection, choose the target AI and mode, and click **Optimize prompt**. Review or edit the result, click **Copy**, and paste into the AI assistant you prefer.

You can also use a base model directly without creating the custom Ollama model by setting `LLM_MODEL=qwen2.5:3b`. The optimization instructions are still supplied by the engine.

## Example (illustrative, not a measured inference result)

**Input:** Explain binary search.

**Suggested output:** Explain binary search in beginner-friendly terms. Include the sorted-input requirement, a step-by-step example, and its time complexity.

**Changes:** Specify the explanation structure and make the prerequisite clear.

## Configure the model

The API always listens on loopback (127.0.0.1). The extension expects port 8765. Configure the *model endpoint* with environment variables in the same terminal before starting the API.

| Variable | Default | Purpose |
| --- | --- | --- |
| LLM_ENDPOINT | http://127.0.0.1:11434/v1/chat/completions | Full OpenAI-compatible chat-completions URL. Use HTTPS for remote providers. |
| LLM_MODEL | prompt-optimizer | Model name at that endpoint. |
| LLM_API_KEY | unset | Model-provider API key, only if needed. Stored in server environment, not extension. |
| LLM_JSON_MODE | 1 | Set to 0 if your provider does not support response_format; strict parsing still applies. |
| OPTIMIZER_TOKEN | random per startup | Local API authentication token (at least 24 characters). Prefer a secure random token. |

PowerShell example for a locally installed base model:

```powershell
$env:LLM_MODEL = "qwen2.5:3b"
python serve.py
```

macOS/Linux equivalent:

```sh
LLM_MODEL=qwen2.5:3b python3 serve.py
```

A remote provider requires its own enabled account, model, supported API and billing where applicable. The adapter sends the original prompt and supplied context to that configured remote provider. Do not provide secrets or sensitive personal information. Do not confuse the local API token with a provider API key. Use a provider that supports a chat completion API with system/user messages and text output. Other protocol families need separate adapters.

## Model behavior

- Intent preservation: retain exact entities, constraints, quantities, code, and language.
- Context and ambiguity: structure the request, give optional clarifying questions, and avoid fabricated context.
- Three rewrite modes: concise, balanced, detailed.
- Advisory platform profiles: universal, ChatGPT, Gemini, Claude, Copilot, Perplexity, DeepSeek.
- Strict JSON output with editable optimized prompt, changes and clarifying questions.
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

Response shape on success:

```json
{
  "optimized_prompt": "Explain binary search for a first-year computer science student. Include the sorted-input requirement, a step-by-step example and time complexity.",
  "changes": ["Added audience and explanation structure"],
  "questions": [],
  "model": "prompt-optimizer"
}
```

`platform` and `mode` default to universal and balanced. `context` is optional. Limits: prompt 8000 characters, context 2000 characters. Errors are returned as JSON with an error message (400 validation, 401 unauthorized, 403 origin/host, 413 size, 415 media type, 502 model/output issues).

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
with urllib.request.urlopen(request, timeout=135) as response:
    print(json.load(response)["optimized_prompt"])
```

`GET /health` with the same bearer token returns API status and configured model name. Standard clients can call from the local machine. The prototype is not a public hosted service; ordinary web origins are rejected. Production SDKs, mobile apps, or server deployment require explicit authentication, HTTPS, privacy controls, limits, and security review.

## Tests

From the project root:

```sh
python -m unittest discover -s tests -v
```

Tests exercise request/response validation, untrusted prompt boundaries, provider payloads against a local mock endpoint, authentication, browser-origin restrictions, host validation, request limits, and dataset format. A separate popup event-flow smoke test using mocked browser and model APIs can be run with `node tests/test_popup.js` (requires Node.js). A real Chromium extension launch could not be verified because the build environment lacks a usable browser executable. Real model inference and training require external downloads and compute and were not run during this build.

## Fine-tuning a dedicated LLM (optional; not required for the plugin)

There are 28 original seed training records and 6 separate development/validation records in `training/`. They cover coding, learning, writing, constraints, research, ambiguity and safe handling. This small illustrative corpus is **not** enough to train a reliable model. To build a real specialized model, collect more representative, consented or original examples, deduplicate, review quality and hold back an independent final test set. Never train on private prompts without consent.

The included `train_lora.py` is a starter supervised LoRA training script for Qwen2.5-Instruct using PEFT and Transformers. It masks the instruction tokens in the training labels, trains an adapter rather than updating all base weights, and saves adapter/tokenizer files. It requires a compatible CUDA GPU and substantial VRAM; it was syntax-checked but not run here. Check model terms and dependencies.

```sh
python -m pip install -r training/requirements.txt
python training/train_lora.py --base-model Qwen/Qwen2.5-3B-Instruct --epochs 2 --output training/adapter
```

The training/validation split is useful during development, not proof of real-world quality. Serve the resulting adapter using a compatible inference runtime or merge/export it in a documented and compatible format before pointing the API at it; this project does not automatically convert it to Ollama.

To run the validation prompts against your configured live model, first set `OPTIMIZER_TOKEN` in your shell to the server's token (do not commit the token):

```sh
python training/evaluate.py --output evaluation.jsonl
```

Review each candidate against the reference using the included fields: intent, constraints, no invented details, clarity, and safety/usefulness. Measure performance against a baseline model on a larger independent test set before making accuracy claims. The script reports responses received, not quality scores.

## Security and limitations

- The local service is bound to 127.0.0.1, requires a bearer token, rejects arbitrary web origins and unexpected Host values, and does not log request content.
- The extension requests temporary active-tab access for importing selected text. It does not read entire pages, capture passwords, run on every website automatically, store prompt history, or submit prompts to other sites.
- The extension stores only the local access token in browser-local extension storage; protect your browser profile. Do not share the token.
- A local model is the default; any explicitly configured remote model changes where prompt data is sent. This project does not control the provider's storage or data processing.
- This is not production-hardened. There is no per-user account system, rate-limiting, independent semantic safety classifier, store publication or guarantee of compatibility with every interface. Browser popup may close when switching tabs; copy the result before leaving it.
- The selection import may fail on restricted pages or editors such as cross-origin frames; paste manually instead.

## Files

- `optimizer/engine.py` — optimization contract and validation.
- `optimizer/provider.py` — interchangeable chat-completions adapter.
- `serve.py` — authenticated loopback API.
- `extension/` — installable Chromium extension source.
- `model/Modelfile` — specialized local model configuration.
- `training/` — original seed data, optional training and evaluation tools.
- `tests/` — backend tests.

## Documentation references

- Ollama model: https://ollama.com/library/qwen2.5:3b
- Ollama chat completions: https://docs.ollama.com/api/openai-chat-completions
- Browser activeTab permissions: https://developer.chrome.com/docs/extensions/develop/concepts/activeTab
