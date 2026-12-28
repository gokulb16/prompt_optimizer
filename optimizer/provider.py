"""OpenAI-compatible model adapter. Provider is chosen by server operator."""
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from optimizer.engine import generation_budget

class ProviderError(RuntimeError):
    pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

@dataclass(frozen=True)
class ChatProvider:
    endpoint: str
    model: str
    api_key: str = ""
    timeout: int = 120
    json_mode: bool = True

    def __post_init__(self):
        url = urllib.parse.urlsplit(self.endpoint)
        if not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Configure a full chat-completions endpoint without credentials or query parameters.")
        if url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost", "::1")):
            raise ValueError("Use HTTPS for remote models or HTTP on loopback only.")
        if not self.model.strip():
            raise ValueError("Configure a model name.")

    def complete(self, messages):
        return self._complete(messages, 1800)

    def complete_for_request(self, request):
        return self._complete(request.messages(), generation_budget(request, 1800)), {}

    def _complete(self, messages, max_tokens):
        payload = {"model": self.model, "messages": messages, "temperature": 0.2,
                   "stream": False, "max_tokens": max_tokens}
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        req = urllib.request.Request(self.endpoint, data=json.dumps(payload).encode("utf-8"),
                                     headers=headers, method="POST")
        # No redirects and no environment-configured proxy for loopback.
        handlers = [NoRedirect()]
        if urllib.parse.urlsplit(self.endpoint).hostname in ("127.0.0.1", "localhost", "::1"):
            handlers.append(urllib.request.ProxyHandler({}))
        try:
            with urllib.request.build_opener(*handlers).open(req, timeout=self.timeout) as response:
                raw = response.read(1_000_001)
                if len(raw) > 1_000_000:
                    raise ProviderError("Model response exceeded size limit.")
            obj = json.loads(raw)
            message = obj["choices"][0]
            if message.get("finish_reason") == "length":
                raise ProviderError("Model response was cut off. Try a shorter prompt or concise mode.")
            result = message["message"]["content"]
            if not isinstance(result, str):
                raise ProviderError("Model returned a non-text response.")
            return result
        except urllib.error.HTTPError as exc:
            raise ProviderError(f"Model server returned HTTP {exc.code}. Check endpoint, model, credentials and JSON-mode support.") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ProviderError("Model server is unreachable or timed out. Check that the configured model is running.") from None
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
            raise ProviderError("Model server returned an incompatible response.") from None
