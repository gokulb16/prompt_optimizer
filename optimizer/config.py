"""Environment-based provider selection; local Qwen is the default."""
import os
from optimizer.ollama import OllamaProvider, DEFAULT_MODEL
from optimizer.provider import ChatProvider


def make_provider(environ=None):
    env = os.environ if environ is None else environ
    # Existing users with a configured chat-completions URL keep that provider.
    provider_name = env.get("LLM_PROVIDER") or ("openai" if env.get("LLM_ENDPOINT") else "ollama")
    model = env.get("LLM_MODEL") or (DEFAULT_MODEL if provider_name == "ollama" else "")
    timeout = int(env.get("LLM_TIMEOUT_SECONDS", "240"))
    if not 10 <= timeout <= 600:
        raise ValueError("LLM_TIMEOUT_SECONDS must be between 10 and 600.")
    if provider_name == "ollama":
        thinking = env.get("OLLAMA_THINK", "false").lower()
        if thinking not in {"true", "false", "default"}:
            raise ValueError("OLLAMA_THINK must be true, false or default.")
        return OllamaProvider(model=model, base_url=env.get("OLLAMA_URL", "http://127.0.0.1:11434"),
                              timeout=timeout, num_ctx=int(env.get("OLLAMA_NUM_CTX", "8192")),
                              think={"true": True, "false": False, "default": None}[thinking],
                              keep_alive_minutes=int(env.get("OLLAMA_KEEP_ALIVE_MINUTES", "20")))
    if provider_name == "openai":
        return ChatProvider(endpoint=env.get("LLM_ENDPOINT", "http://127.0.0.1:11434/v1/chat/completions"),
                            model=model or "prompt-optimizer", api_key=env.get("LLM_API_KEY", ""),
                            timeout=timeout, json_mode=env.get("LLM_JSON_MODE", "1") != "0")
    raise ValueError("LLM_PROVIDER must be ollama or openai.")
