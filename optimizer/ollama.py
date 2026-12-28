"""Native local Ollama adapter for Qwen 3.5; no provider SDK required."""
from dataclasses import dataclass
import json
import urllib.parse
import urllib.request
import urllib.error
from optimizer.engine import OUTPUT_SCHEMA, generation_budget
from optimizer.provider import NoRedirect, ProviderError

DEFAULT_MODEL = "qwen3.5:9b"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class OllamaProvider:
    model: str = DEFAULT_MODEL
    base_url: str = "http://127.0.0.1:11434"
    timeout: int = 240
    num_ctx: int = 8192
    think: bool | None = False
    keep_alive_minutes: int = 20

    def __post_init__(self):
        url = urllib.parse.urlsplit(self.base_url)
        if (url.scheme not in ("http", "https") or url.hostname not in LOOPBACK
                or url.username or url.password or url.query or url.fragment or url.path not in ("", "/")):
            raise ValueError("OLLAMA_URL must be a loopback base URL, e.g. http://127.0.0.1:11434.")
        # Force port validation now, not while serving a user request.
        _ = url.port
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("Configure a non-empty model name.")
        if self.model.endswith("-cloud") or self.model.endswith(":cloud"):
            raise ValueError("Cloud Ollama model tags are not supported by the local model adapter.")
        if not 4096 <= self.num_ctx <= 32768:
            raise ValueError("OLLAMA_NUM_CTX must be between 4096 and 32768.")
        if not 0 <= self.keep_alive_minutes <= 60:
            raise ValueError("OLLAMA_KEEP_ALIVE_MINUTES must be between 0 and 60.")
        if not 10 <= self.timeout <= 600:
            raise ValueError("Model timeout must be between 10 and 600 seconds.")

    def _request(self, path, payload=None, timeout=None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            self.base_url.rstrip("/") + path, data=data,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST" if data is not None else "GET",
        )
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=timeout or self.timeout) as response:
                raw = response.read(1_000_001)
                if len(raw) > 1_000_000:
                    raise ProviderError("Ollama response exceeded the size limit.")
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                raise ValueError("Expected a JSON object.")
            return obj
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ProviderError("Ollama model or endpoint not found. Start an updated Ollama and pull the configured model.") from None
            raise ProviderError(f"Ollama returned HTTP {exc.code}. Check the model and Ollama version.") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ProviderError("Ollama is unreachable or timed out. Start Ollama or try a shorter prompt.") from None
        except (ValueError, RecursionError):
            raise ProviderError("Ollama returned an incompatible response.") from None

    def readiness(self):
        """Check that the local model tag is present; does not generate or load weights."""
        try:
            obj = self._request("/api/tags", timeout=5)
            models = obj.get("models")
            if not isinstance(models, list):
                raise ProviderError("Ollama model list was invalid.")
            names = {m.get("name") or m.get("model") for m in models if isinstance(m, dict)
                     and isinstance(m.get("name") or m.get("model"), str)}
            expected = self.model if ":" in self.model.rsplit("/", 1)[-1] else self.model + ":latest"
            if self.model in names or expected in names:
                return {"model_ready": True, "note": "Model tag is installed. Inference has not yet been tested."}
            return {"model_ready": False, "note": "Model is missing. Run ollama pull " + self.model +
                    " (or create it from its Modelfile)."}
        except ProviderError:
            return {"model_ready": False, "note": "Ollama is unreachable or incompatible. Start/update Ollama."}

    @property
    def keep_alive(self):
        return f"{self.keep_alive_minutes}m" if self.keep_alive_minutes else 0

    def warmup(self):
        """Load weights without a user prompt, using the same context size as generation."""
        if not self.keep_alive_minutes:
            raise ProviderError("Warmup is disabled when OLLAMA_KEEP_ALIVE_MINUTES is 0.")
        obj = self._request("/api/chat", {"model": self.model, "messages": [], "stream": False,
                            "options": {"num_ctx": self.num_ctx}, "keep_alive": self.keep_alive})
        if obj.get("done") is not True:
            raise ProviderError("Ollama did not confirm that the model loaded.")

    def complete(self, messages):
        return self._generate(messages, 2500)[0]

    def complete_for_request(self, request):
        return self._generate(request.messages(), generation_budget(request, 2500), request.mode)

    def _generate(self, messages, num_predict, mode="balanced"):
        payload = {
            "model": self.model, "messages": messages, "stream": False,
            "format": OUTPUT_SCHEMA,
            "options": {"temperature": 0.2, "num_ctx": self.num_ctx, "num_predict": num_predict},
            "keep_alive": self.keep_alive,
        }
        if self.think is not None:
            payload["think"] = self.think
        obj = self._request("/api/chat", payload)
        if obj.get("done_reason") == "length":
            if mode == "fast":
                raise ProviderError("Fast mode reached its output limit. Try Balanced or shorten the input.")
            raise ProviderError("Model response was cut off. Use a shorter prompt or concise mode.")
        if obj.get("done") is not True:
            raise ProviderError("Ollama did not finish the response.")
        message = obj.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str) or not message["content"].strip():
            raise ProviderError("Ollama returned an empty or incompatible text response.")
        # The model's separate thinking output is deliberately neither logged nor returned.
        return message["content"], self._metrics(obj)

    @staticmethod
    def _metrics(obj):
        # Expose only numeric public Ollama telemetry, never model reasoning or content.
        result = {}
        for external, local in (("load_duration", "load_ms"), ("prompt_eval_duration", "prefill_ms"),
                                ("eval_duration", "generation_ms")):
            value = obj.get(external)
            if type(value) is int and 0 <= value <= 10**18:
                result[local] = round(value / 1_000_000)
        for external, local in (("prompt_eval_count", "input_tokens"), ("eval_count", "output_tokens")):
            value = obj.get(external)
            if type(value) is int and 0 <= value <= 10**9:
                result[local] = value
        count, duration = obj.get("eval_count"), obj.get("eval_duration")
        if type(count) is int and 0 < count <= 10**9 and type(duration) is int and 0 < duration <= 10**18:
            result["tokens_per_second"] = round(count * 1_000_000_000 / duration, 1)
        return result
