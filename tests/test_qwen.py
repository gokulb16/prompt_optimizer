"""Regression tests for Qwen 3.5 integration and lexical constraint checks."""
import json
import threading
import tempfile
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from optimizer.audit import constraint_warnings
from optimizer.config import make_provider
from optimizer.engine import OptimizeRequest, OUTPUT_SCHEMA, optimize, optimize_with_metrics
from optimizer.ollama import OllamaProvider, DEFAULT_MODEL
from optimizer.provider import ChatProvider, ProviderError
from training.export_chat_data import export, convert_rows
from serve import make_handler

VALID = {"optimized_prompt": "Explain sorting with 3 examples.", "changes": [], "questions": []}
TOKEN = "test-token-not-for-production-12345"


class ConfigTests(unittest.TestCase):
    def test_native_default(self):
        p = make_provider({})
        self.assertIsInstance(p, OllamaProvider)
        self.assertEqual(p.model, "qwen3.5:9b")
        self.assertFalse(p.think)
        self.assertEqual(p.timeout, 240)

    def test_legacy_endpoint(self):
        p = make_provider({"LLM_ENDPOINT": "https://example.test/chat/completions", "LLM_MODEL": "remote-model"})
        self.assertIsInstance(p, ChatProvider)
        self.assertEqual(p.model, "remote-model")

    def test_local_only(self):
        for url in ["https://remote.example", "http://127.0.0.1:11434/api", "http://user:pw@localhost:11434", "http://localhost:99999"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                OllamaProvider(base_url=url)

    def test_invalid_config(self):
        for env in [{"LLM_PROVIDER": "bad"}, {"OLLAMA_THINK":"auto"}, {"OLLAMA_NUM_CTX": "300"},
                    {"LLM_TIMEOUT_SECONDS": "601"}, {"LLM_MODEL":"qwen3.5:cloud"}]:
            with self.subTest(env=env), self.assertRaises(ValueError):
                make_provider(env)

    def test_model_config_matches(self):
        modelfile = Path(__file__).resolve().parents[1] / "model" / "Modelfile"
        self.assertEqual(modelfile.read_text().splitlines()[0], "FROM "+DEFAULT_MODEL)


class NativeAdapterTests(unittest.TestCase):
    def setUp(self):
        owner = self
        self.captured = {}
        self.models = [{"name":"qwen3.5:9b"}]
        self.response = {"done": True, "done_reason": "stop",
                         "message": {"content": json.dumps(VALID), "thinking": "not part of final output"}}

        class MockOllama(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def send_json(self, value, status=200):
                body = json.dumps(value).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def do_GET(self):
                owner.captured["get_path"] = self.path
                self.send_json({"models": owner.models})
            def do_POST(self):
                owner.captured["post_path"] = self.path
                owner.captured["request"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_json(owner.response)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), MockOllama)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.provider = OllamaProvider(base_url=f"http://127.0.0.1:{self.server.server_port}")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_native_payload(self):
        result = optimize(OptimizeRequest.from_json({"prompt":"Explain sorting with 3 examples."}), self.provider)
        self.assertEqual(result, VALID)
        self.assertEqual(self.captured["post_path"], "/api/chat")
        payload = self.captured["request"]
        self.assertEqual(payload["model"], "qwen3.5:9b")
        self.assertEqual(payload["format"], OUTPUT_SCHEMA)
        self.assertIs(payload["think"], False)
        self.assertIs(payload["stream"], False)
        self.assertEqual(payload["options"]["num_ctx"], 8192)
        self.assertEqual(payload["options"]["num_predict"], 2500)
        self.assertEqual(payload["keep_alive"], "20m")
        self.assertNotIn("thinking", result)

    def test_fast_payload_and_metrics(self):
        self.response.update({"load_duration":1000000000, "eval_count":25, "eval_duration":5000000000})
        req = OptimizeRequest.from_json({"prompt":"Explain sorting.", "mode":"fast"})
        result,metrics = optimize_with_metrics(req,self.provider)
        self.assertEqual(result, VALID)
        self.assertEqual(self.captured["request"]["options"]["num_predict"],384)
        self.assertEqual(metrics,{"load_ms":1000,"generation_ms":5000,"output_tokens":25,"tokens_per_second":5.0})
        self.assertEqual(self.captured["request"]["think"],False)

    def test_fast_truncation_is_rejected(self):
        self.response["done_reason"] = "length"
        with self.assertRaisesRegex(ProviderError,"Fast mode reached"):
            self.provider.complete_for_request(OptimizeRequest.from_json({"prompt":"Hello","mode":"fast"}))

    def test_warmup_no_prompt(self):
        self.provider.warmup()
        payload = self.captured["request"]
        self.assertEqual(payload["messages"], [])
        self.assertEqual(payload["model"], DEFAULT_MODEL)
        self.assertEqual(payload["options"]["num_ctx"], 8192)
        self.assertEqual(payload["keep_alive"], "20m")
        self.assertNotIn("format", payload)

    def test_warmup_respects_disabled_keepalive(self):
        provider = OllamaProvider(base_url=self.provider.base_url, keep_alive_minutes=0)
        with self.assertRaisesRegex(ProviderError,"disabled"):
            provider.warmup()
        self.assertNotIn("request", self.captured)

    def test_thinking_override(self):
        provider = OllamaProvider(base_url=self.provider.base_url, think=None)
        provider.complete([])
        self.assertNotIn("think", self.captured["request"])

    def test_tag_ready(self):
        self.assertTrue(self.provider.readiness()["model_ready"])
        self.assertEqual(self.captured["get_path"], "/api/tags")
        self.assertNotIn("post_path", self.captured)

    def test_tag_missing(self):
        self.models = [{"name": "qwen2.5:3b"}]
        self.assertFalse(self.provider.readiness()["model_ready"])
        self.assertIn("ollama pull qwen3.5:9b", self.provider.readiness()["note"])

    def test_tag_latest_alias(self):
        self.models = [{"model": "prompt-optimizer-qwen35:latest"}]
        provider = OllamaProvider(model="prompt-optimizer-qwen35", base_url=self.provider.base_url)
        self.assertTrue(provider.readiness()["model_ready"])

    def test_invalid_model_list(self):
        self.models = {"name": "qwen3.5:9b"}
        self.assertFalse(self.provider.readiness()["model_ready"])

    def test_length_stop(self):
        self.response["done_reason"] = "length"
        with self.assertRaisesRegex(ProviderError, "cut off"):
            self.provider.complete([])

    def test_incomplete_response(self):
        self.response["done"] = False
        with self.assertRaisesRegex(ProviderError, "did not finish"):
            self.provider.complete([])

    def test_empty_response(self):
        self.response["message"]["content"] = ""
        with self.assertRaisesRegex(ProviderError, "empty"):
            self.provider.complete([])


class AuditTests(unittest.TestCase):
    def audit(self, prompt, output, context=""):
        req = OptimizeRequest.from_json({"prompt": prompt, "context": context})
        return constraint_warnings(req, {"optimized_prompt": output})

    def test_preserved_literals(self):
        self.assertEqual(self.audit('Write 3 examples about `sort` including "hello".',
                         'Write 3 examples using the `sort` function; include "hello".'), [])

    def test_numeric_drift(self):
        self.assertEqual(len(self.audit("Write 5 lines", "Write 50 lines")),1)

    def test_quotes_and_identifiers(self):
        warnings = self.audit('Preserve `calculate_total` and "exact words".', "Explain the task.")
        self.assertEqual(len(warnings),2)
        self.assertNotIn("calculate_total", " ".join(warnings))

    def test_context_review(self):
        self.assertEqual(len(self.audit("Plan the trip", "Create a trip plan", "Budget 5000 INR")),1)
        self.assertEqual(self.audit("Plan the trip", "Limit budget to 5,000 INR", "Budget 5000 INR"),[])

    def test_decimal_comma_not_ignored(self):
        self.assertEqual(len(self.audit("Use 1,5 liters", "Use 15 liters")),1)

    def test_percent_whitespace(self):
        self.assertEqual(self.audit("Change 5%", "Change 5 %"), [])


class ExportTests(unittest.TestCase):
    def test_export(self):
        root = Path(__file__).resolve().parents[1] / "training"
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "export"
            counts = export(root / "train.jsonl", root / "holdout.jsonl", out)
            self.assertEqual(counts, (28, 6))
            row = json.loads((out / "train.chat.jsonl").read_text().splitlines()[0])
            self.assertEqual([m["role"] for m in row["messages"]], ["system", "user", "assistant"])
            self.assertIn("optimized_prompt", json.loads(row["messages"][-1]["content"]))

    def test_duplicate(self):
        data = {"request": {"prompt": "Explain sorting"}, "response": VALID}
        with self.assertRaises(ValueError):
            convert_rows([json.dumps(data), json.dumps(data)], set())
