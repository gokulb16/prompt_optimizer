"""Run the held-out examples against the real local API for human review."""
import argparse
import json
from pathlib import Path
import os
import sys
import statistics
import time
import urllib.request
ROOT = Path(__file__).resolve().parent

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default=str(ROOT / "holdout.jsonl"))
    parser.add_argument("--output", default="evaluation.jsonl")
    parser.add_argument("--mode", choices=["fast","balanced","concise","detailed"],
                        help="Override the mode for each case to compare latency on identical inputs.")
    args = parser.parse_args()
    token = os.environ.get("OPTIMIZER_TOKEN")
    if not token:
        parser.error("Set OPTIMIZER_TOKEN to the token printed by serve.py.")
    cases = [json.loads(line) for line in Path(args.cases).read_text(encoding="utf-8").splitlines() if line.strip()]
    success = 0
    latencies = []
    warning_count = 0
    with open(args.output, "w", encoding="utf-8") as file:
        for case in cases:
            case = {**case, "request": {**case["request"]}}
            if args.mode:
                case["request"]["mode"] = args.mode
            request = urllib.request.Request("http://127.0.0.1:8765/optimize",
                data=json.dumps(case["request"]).encode("utf-8"),
                headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            start = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=615) as response:
                    result = json.load(response)
                success += 1
                duration = round((time.monotonic() - start) * 1000)
                latencies.append(duration)
                warnings = result.get("warnings", [])
                warning_count += bool(warnings)
                row = {"request": case["request"], "reference": case["response"], "candidate": result,
                       "client_elapsed_ms": duration,
                       "review": {"intent_preserved": None, "constraints_preserved": None, "no_invented_details": None,
                                  "clarity_improved": None, "safe_and_useful": None}}
            except Exception as exc:
                row = {"request": case["request"], "error": type(exc).__name__}
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"{success}/{len(cases)} responses received. Review each candidate manually; this is NOT an accuracy score.")
    if latencies:
        print(f"Median request time: {statistics.median(latencies)/1000:.2f}s; possible constraint warnings: {warning_count}/{success}")
    print(f"Results: {args.output}")
    return 0 if success == len(cases) else 1
if __name__ == "__main__":
    sys.exit(main())
