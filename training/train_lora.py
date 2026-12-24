"""Legacy Qwen2.5 text-model LoRA starter; not compatible with Qwen 3.5 by default.
Seed dataset is illustrative only. Do not treat its results as production quality.
"""
import argparse
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from optimizer.engine import OptimizeRequest, parse_output

def load_data(path, tokenizer, max_length):
    samples = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        messages = OptimizeRequest.from_json(row["request"]).messages()
        response = parse_output(json.dumps(row["response"], ensure_ascii=False))
        prefix = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True)
        full = tokenizer.apply_chat_template(messages + [{"role": "assistant", "content": json.dumps(response, ensure_ascii=False)}], tokenize=True, add_generation_prompt=False)
        if full[:len(prefix)] != prefix:
            raise ValueError("Model chat template is incompatible with assistant-only masking.")
        if len(full) > max_length:
            raise ValueError("Training example exceeds max length; increase limit or review example.")
        labels = [-100] * len(prefix) + full[len(prefix):]
        if all(x == -100 for x in labels):
            raise ValueError("Empty assistant target.")
        samples.append({"input_ids": full, "attention_mask": [1] * len(full), "labels": labels})
    if not samples:
        raise ValueError("Dataset is empty.")
    return samples

def main():
    parser = argparse.ArgumentParser(description="Legacy Qwen2.5 text-model LoRA starter. Qwen 3.5 training is not implemented here.")
    parser.add_argument("--base-model", required=True, help="Explicit Qwen2.5-Instruct text model ID.")
    parser.add_argument("--train", default=str(ROOT / "training/train.jsonl"))
    parser.add_argument("--validation", default=str(ROOT / "training/holdout.jsonl"))
    parser.add_argument("--output", default=str(ROOT / "training/adapter"))
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--max-length", type=int, default=2048)
    args = parser.parse_args()
    if "qwen2.5" not in args.base_model.lower() or "instruct" not in args.base_model.lower():
        parser.error("This legacy training example expects a Qwen2.5-Instruct text model; use export_chat_data.py to prepare examples for a future Qwen 3.5 trainer.")
    import torch
    from transformers import AutoTokenizer, AutoModelForCausalLM, Trainer, TrainingArguments
    from peft import LoraConfig, get_peft_model
    if not torch.cuda.is_available():
        parser.error("This example requires a CUDA GPU with sufficient VRAM. Use the pretrained local model for inference instead.")
    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    train = load_data(args.train, tokenizer, args.max_length)
    validation = load_data(args.validation, tokenizer, args.max_length)

    def collate(rows):
        width = max(len(row["input_ids"]) for row in rows)
        padded = {}
        for key, value in [("input_ids", tokenizer.pad_token_id), ("attention_mask", 0), ("labels", -100)]:
            padded[key] = torch.tensor([row[key] + [value] * (width - len(row[key])) for row in rows])
        return padded

    bf16 = torch.cuda.is_bf16_supported()
    model = AutoModelForCausalLM.from_pretrained(args.base_model, torch_dtype=torch.bfloat16 if bf16 else torch.float32)
    model.config.use_cache = False
    model = get_peft_model(model, LoraConfig(
        task_type="CAUSAL_LM", r=16, lora_alpha=32, lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    ))
    model.enable_input_require_grads()
    model.print_trainable_parameters()
    trainer = Trainer(
        model=model, train_dataset=train, eval_dataset=validation, data_collator=collate,
        args=TrainingArguments(
            output_dir=args.output, num_train_epochs=args.epochs, learning_rate=2e-4,
            per_device_train_batch_size=1, per_device_eval_batch_size=1, gradient_accumulation_steps=4,
            gradient_checkpointing=True, bf16=bf16, eval_strategy="epoch",
            save_strategy="epoch", save_total_limit=1, logging_steps=5, report_to="none", seed=42,
        ),
    )
    trainer.train()
    trainer.save_model(args.output)
    tokenizer.save_pretrained(args.output)
    print("Adapter saved to", args.output)
if __name__ == "__main__":
    main()
