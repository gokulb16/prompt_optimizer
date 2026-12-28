"""Performance-profile contract tests. No real latency claims are made."""
import json
import unittest
from optimizer.engine import (FAST_SYSTEM, SYSTEM, OptimizeRequest, generation_budget,
                              optimize_with_metrics, parse_output, ValidationError)
from optimizer.config import make_provider
from optimizer.ollama import OllamaProvider

class SpeedProfileTests(unittest.TestCase):
    def test_fast_instructions_are_compact_and_preserve_data(self):
        request = OptimizeRequest.from_json({
            "prompt": 'Use 7 examples with `calculate_total` and "exact quote".',
            "context": "Write in Tamil.", "platform": "gemini", "mode": "fast"
        })
        messages = request.messages()
        self.assertEqual(messages[0]["content"], FAST_SYSTEM)
        self.assertLess(len(FAST_SYSTEM), len(SYSTEM))
        fields = json.loads(messages[1]["content"])
        self.assertEqual(fields["prompt_to_edit"], request.prompt)
        self.assertEqual(fields["additional_context"], request.context)
        self.assertEqual(fields["target_platform"], "gemini")
        self.assertIn("platform_guidance", fields)
        self.assertIn("every explicit", FAST_SYSTEM)
        self.assertIn("Do not amplify", FAST_SYSTEM)

    def test_fast_budget_adapts(self):
        short = OptimizeRequest.from_json({"prompt": "Explain binary search", "mode": "fast"})
        long = OptimizeRequest.from_json({"prompt": "தமிழ் " * 300, "mode": "fast"})
        self.assertEqual(generation_budget(short, 2500), 384)
        self.assertGreater(generation_budget(long, 2500), 384)
        self.assertLessEqual(generation_budget(long, 2500), 2500)
        self.assertLessEqual(generation_budget(long, 1800), 1800)
        self.assertEqual(generation_budget(OptimizeRequest.from_json({"prompt":"hi"}),2500),2500)

    def test_quality_mode_unchanged(self):
        for mode in ("balanced", "concise", "detailed"):
            request = OptimizeRequest.from_json({"prompt":"Write a report", "mode":mode})
            self.assertEqual(request.messages()[0]["content"], SYSTEM)
            self.assertEqual(generation_budget(request, 2500), 2500)

    def test_unicode_validation(self):
        with self.assertRaises(ValidationError):
            OptimizeRequest.from_json({"prompt":"\ud800", "mode":"fast"})
        with self.assertRaises(ValidationError):
            parse_output(json.dumps({"optimized_prompt":"\ud800","changes":[],"questions":[]}))

    def test_keep_alive_config(self):
        self.assertEqual(make_provider({}).keep_alive, "20m")
        self.assertEqual(make_provider({"OLLAMA_KEEP_ALIVE_MINUTES":"0"}).keep_alive, 0)
        self.assertEqual(make_provider({"OLLAMA_KEEP_ALIVE_MINUTES":"12"}).keep_alive, "12m")
        with self.assertRaises(ValueError):
            make_provider({"OLLAMA_KEEP_ALIVE_MINUTES":"61"})

    def test_metrics_are_whitelisted(self):
        metrics = OllamaProvider._metrics({"load_duration":2_000_000_000, "eval_count":20,
                         "eval_duration":4_000_000_000, "prompt_eval_count":101,
                         "prompt_eval_duration":500_000_000, "thinking":"private"})
        self.assertEqual(metrics, {"load_ms":2000,"generation_ms":4000,"prefill_ms":500,
                         "input_tokens":101,"output_tokens":20,"tokens_per_second":5.0})
        self.assertEqual(OllamaProvider._metrics({"eval_count":True,"eval_duration":"bad","load_duration":-1}),{})

    def test_legacy_stub_fallback(self):
        class Stub:
            def complete(self,messages):
                return '{"optimized_prompt":"Rewrite briefly.","changes":[],"questions":[]}'
        result,metrics = optimize_with_metrics(OptimizeRequest.from_json({"prompt":"Rewrite","mode":"fast"}),Stub())
        self.assertEqual(result["optimized_prompt"],"Rewrite briefly.")
        self.assertEqual(metrics,{})
