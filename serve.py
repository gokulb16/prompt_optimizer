"""Local authenticated HTTP API. No external dependencies."""
import argparse
import hmac
import json
import os
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from optimizer.engine import OptimizeRequest, ValidationError, optimize_with_metrics
from optimizer.provider import ProviderError
from optimizer.config import make_provider
from optimizer.audit import constraint_warnings

MAX_BODY = 65000
ADDR = "127.0.0.1"
PORT = 8765
EXTENSION_ORIGIN = re.compile(r"chrome-extension://[a-p]{32}$")

def make_handler(provider, token):
    inference_slot = threading.BoundedSemaphore(1)
    class Handler(BaseHTTPRequestHandler):
        server_version = "PromptOptimizer/0.3"
        sys_version = ""

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, fmt, *args):
            pass  # Never log prompts, auth headers, URLs, or model responses.

        def allowed_origin(self):
            origin = self.headers.get("Origin")
            return origin is None or bool(EXTENSION_ORIGIN.fullmatch(origin))

        def allowed_host(self):
            allowed = {f"{ADDR}:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            return self.headers.get("Host") in allowed

        def reply(self, status, obj=None):
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8") if obj is not None else b""
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            origin = self.headers.get("Origin")
            if origin and self.allowed_origin():
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            if status == 204:
                self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.end_headers()
            if raw:
                self.wfile.write(raw)
            self.close_connection = True

        def gate(self, auth=True):
            if not self.allowed_host() or not self.allowed_origin():
                self.reply(403, {"error": "Origin or host is not allowed."})
                return False
            if auth and not hmac.compare_digest(
                self.headers.get("Authorization", "").encode("utf-8"),
                ("Bearer " + token).encode("utf-8")
            ):
                self.reply(401, {"error": "Enter the local access token printed by the server."})
                return False
            return True

        def do_OPTIONS(self):
            if self.gate(auth=False):
                self.reply(204)

        def do_GET(self):
            if not self.gate():
                return
            if self.path == "/health":
                probe = getattr(provider, "readiness", None)
                readiness = probe() if callable(probe) else {
                    "model_ready": None, "note": "API is running; model inference is not checked."
                }
                self.reply(200, {"status": "ok", "model": provider.model, **readiness})
            else:
                self.reply(404, {"error": "Route not found."})

        def do_POST(self):
            if not self.gate():
                return
            if self.path != "/optimize":
                return self.reply(404, {"error": "Route not found."})
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "Send application/json."})
            if self.headers.get("Transfer-Encoding"):
                return self.reply(400, {"error": "Chunked bodies are not supported."})
            try:
                size = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self.reply(400, {"error": "Missing or invalid Content-Length."})
            if not 0 < size <= MAX_BODY:
                return self.reply(413, {"error": "Request is empty or too large."})
            try:
                data = json.loads(self.rfile.read(size).decode("utf-8"))
                request = OptimizeRequest.from_json(data)
            except (UnicodeError, json.JSONDecodeError, RecursionError):
                return self.reply(400, {"error": "Malformed JSON."})
            except socket.timeout:
                return self.reply(408, {"error": "Request timed out."})
            except ValidationError as exc:
                return self.reply(400, {"error": str(exc)})
            if not inference_slot.acquire(blocking=False):
                return self.reply(429, {"error": "The model is busy optimizing another prompt. Wait for it to finish."})
            start = time.monotonic()
            try:
                result, metrics = optimize_with_metrics(request, provider)
                warnings = constraint_warnings(request, result)
            except (ProviderError, ValidationError) as exc:
                return self.reply(502, {"error": str(exc)})
            finally:
                inference_slot.release()
            self.reply(200, {**result, "model": provider.model, "warnings": warnings,
                             "elapsed_ms": round((time.monotonic() - start) * 1000),
                             "metrics": metrics})
    return Handler

def main():
    parser = argparse.ArgumentParser(description="Start the local PromptOptimizer API.")
    parser.add_argument("--port", type=int, default=PORT, help="API port (extension uses 8765).")
    parser.add_argument("--warmup", action="store_true", help="Optionally preload the local Ollama model before serving.")
    args = parser.parse_args()
    token = os.getenv("OPTIMIZER_TOKEN") or secrets.token_urlsafe(32)
    if len(token) < 24:
        parser.error("OPTIMIZER_TOKEN must be at least 24 characters.")
    try:
        provider = make_provider()
    except ValueError as exc:
        parser.error(str(exc))
    with ThreadingHTTPServer((ADDR, args.port), make_handler(provider, token)) as server:
        if args.warmup:
            warmup = getattr(provider, "warmup", None)
            if not callable(warmup):
                print("Warmup is only supported for local Ollama; continuing.", flush=True)
            else:
                print(f"Preloading {provider.model} into memory. This may take a while...", flush=True)
                try:
                    warmup()
                    print("Model loaded. Starting the API.", flush=True)
                except ProviderError as exc:
                    print(f"Warmup failed: {exc} Continuing without preloading.", flush=True)
                except KeyboardInterrupt:
                    return
        print(f"PromptOptimizer listening at http://{ADDR}:{server.server_port}", flush=True)
        print(f"Model: {provider.model}", flush=True)
        print(f"Access token (paste into extension settings): {token}", flush=True)
        print("Keep this terminal open. Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
