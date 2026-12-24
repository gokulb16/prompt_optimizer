"""Prepare architecture-neutral, assistant-target chat JSONL for future Qwen training."""
import argparse
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from optimizer.engine import OptimizeRequest, parse_output


def convert_rows(lines, seen):
    records = []
    for line in lines:
        if not line.strip():
            continue
        obj = json.loads(line)
        request = OptimizeRequest.from_json(obj["request"])
        # Flag shared raw prompts between splits even if modes/platforms differ.
        key = " ".join(request.prompt.casefold().split())
        if key in seen:
            raise ValueError("Duplicate raw prompt in the training/validation data.")
        seen.add(key)
        result = parse_output(json.dumps(obj["response"], ensure_ascii=False))
        records.append({"messages": request.messages() + [
            {"role": "assistant", "content": json.dumps(result, ensure_ascii=False)}]})
    if not records:
        raise ValueError("Empty data split.")
    return records


def export(train_path, validation_path, output_dir):
    seen = set()
    train = convert_rows(Path(train_path).read_text(encoding="utf-8").splitlines(), seen)
    validation = convert_rows(Path(validation_path).read_text(encoding="utf-8").splitlines(), seen)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    for filename, rows in (("train.chat.jsonl", train), ("validation.chat.jsonl", validation)):
        with (out / filename).open("x", encoding="utf-8") as file:
            for row in rows:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(train), len(validation)


def main():
    parser = argparse.ArgumentParser(description="Export seed chat examples for future Qwen 3.5 fine-tuning, not model weights.")
    parser.add_argument("--train", default=str(ROOT / "training/train.jsonl"))
    parser.add_argument("--validation", default=str(ROOT / "training/holdout.jsonl"))
    parser.add_argument("--output", default=str(ROOT / "training/chat_data"))
    args = parser.parse_args()
    train, validation = export(args.train, args.validation, args.output)
    print(f"Exported {train} train and {validation} validation messages to {args.output}. No weights trained.")


if __name__ == "__main__":
    main()
