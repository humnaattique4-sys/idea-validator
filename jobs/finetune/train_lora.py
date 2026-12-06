"""LoRA / QLoRA fine-tuning script for 1B-3B open models (PEFT + TRL, Colab/Kaggle friendly)."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from jobs.finetune.config import FinetuneConfig, load_finetune_config
from jobs.finetune.review_labels import load_jsonl_examples
from shared.schemas import LoraTrainingSettings


def build_training_settings(
    cfg: FinetuneConfig,
    *,
    output_dir: Path,
    train_count: int,
    eval_count: int,
    model_name: str | None = None,
) -> LoraTrainingSettings:
    """Create validated LoraTrainingSettings from config/finetune.yaml."""
    tr = cfg.training
    return LoraTrainingSettings(
        model_name=model_name or tr.base_model_name,
        lora_r=tr.lora_r,
        lora_alpha=tr.lora_alpha,
        lora_dropout=tr.lora_dropout,
        learning_rate=tr.learning_rate,
        num_train_epochs=tr.num_train_epochs,
        per_device_train_batch_size=tr.per_device_train_batch_size,
        gradient_accumulation_steps=tr.gradient_accumulation_steps,
        max_seq_length=tr.max_seq_length,
        use_qlora_4bit=tr.use_qlora_4bit,
        target_modules=list(tr.target_modules),
        output_dir=str(output_dir),
        train_examples=train_count,
        eval_examples=eval_count,
        seed=cfg.dataset.seed,
    )


def run_training(
    *,
    cfg: FinetuneConfig,
    train_path: Path,
    test_path: Path,
    output_dir: Path,
    model_name: str | None = None,
    merge_adapter: bool = True,
    dry_run: bool = False,
) -> LoraTrainingSettings:
    """Save hyperparameters JSON and optionally execute QLoRA training + adapter merge."""
    train_examples = load_jsonl_examples(train_path)
    test_examples = load_jsonl_examples(test_path)
    settings = build_training_settings(
        cfg,
        output_dir=output_dir,
        train_count=len(train_examples),
        eval_count=len(test_examples),
        model_name=model_name,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    settings_path = output_dir / "training_settings.json"
    settings_path.write_text(settings.model_dump_json(indent=2) + "\n", encoding="utf-8")

    if dry_run:
        return settings

    # Heavy GPU/HF imports stay lazy so offline CPU/mock environments import this module cleanly.
    import torch  # type: ignore[import-not-found]
    from datasets import Dataset  # type: ignore[import-not-found]
    from peft import (  # type: ignore[import-not-found]
        LoraConfig,
        PeftModel,
        prepare_model_for_kbit_training,
    )
    from transformers import (  # type: ignore[import-not-found]
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        TrainingArguments,
    )
    from trl import SFTTrainer  # type: ignore[import-not-found]

    tokenizer = AutoTokenizer.from_pretrained(settings.model_name, trust_remote_code=False)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    def _to_text(ex_messages: list[dict[str, str]]) -> str:
        if hasattr(tokenizer, "apply_chat_template"):
            return str(
                tokenizer.apply_chat_template(
                    ex_messages, tokenize=False, add_generation_prompt=False
                )
            )
        return "\n".join(f"{m['role'].upper()}: {m['content']}" for m in ex_messages)

    train_ds = Dataset.from_list(
        [{"text": _to_text([m.model_dump() for m in ex.messages])} for ex in train_examples]
    )
    eval_ds = Dataset.from_list(
        [{"text": _to_text([m.model_dump() for m in ex.messages])} for ex in test_examples]
    )

    model_kwargs: dict[str, Any] = {"device_map": "auto"}
    if torch.cuda.is_available():
        model_kwargs["torch_dtype"] = torch.float16  # T4 has no bfloat16
    if settings.use_qlora_4bit and torch.cuda.is_available():
        model_kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.float16,
            bnb_4bit_use_double_quant=True,
        )

    base_model = AutoModelForCausalLM.from_pretrained(settings.model_name, **model_kwargs)
    if settings.use_qlora_4bit and torch.cuda.is_available():
        base_model = prepare_model_for_kbit_training(base_model)

    lora_cfg = LoraConfig(
        r=settings.lora_r,
        lora_alpha=settings.lora_alpha,
        lora_dropout=settings.lora_dropout,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=settings.target_modules,
    )
    train_args = TrainingArguments(
        output_dir=str(output_dir / "checkpoints"),
        num_train_epochs=settings.num_train_epochs,
        per_device_train_batch_size=settings.per_device_train_batch_size,
        gradient_accumulation_steps=settings.gradient_accumulation_steps,
        learning_rate=settings.learning_rate,
        logging_steps=10,
        eval_strategy="epoch",
        save_strategy="epoch",
        seed=settings.seed,
        fp16=torch.cuda.is_available(),
        report_to="none",
    )

    trainer = SFTTrainer(
        model=base_model,
        args=train_args,
        train_dataset=train_ds,
        eval_dataset=eval_ds,
        peft_config=lora_cfg,
        processing_class=tokenizer,
    )
    # fp16 training needs float32 trainable weights (avoids the bf16 grad-scaler error)
    for param in trainer.model.parameters():
        if param.requires_grad:
            param.data = param.data.float()
    trainer.train()

    adapter_dir = output_dir / "adapter"
    trainer.model.save_pretrained(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))

    if merge_adapter:
        merged_base = AutoModelForCausalLM.from_pretrained(
            settings.model_name,
            torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
            device_map="auto",
        )
        peft_loaded = PeftModel.from_pretrained(merged_base, str(adapter_dir))
        merged = peft_loaded.merge_and_unload()
        merged_dir = output_dir / "merged"
        merged.save_pretrained(str(merged_dir))
        tokenizer.save_pretrained(str(merged_dir))

    return settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fine-tune a 1B-3B scoring model with QLoRA/LoRA.")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--train-file", type=Path, default=Path("data/finetune/train.jsonl"))
    parser.add_argument("--test-file", type=Path, default=Path("data/finetune/test.jsonl"))
    parser.add_argument("--output-dir", type=Path, default=Path("models/scorer-lora"))
    parser.add_argument("--model-name", type=str, default=None)
    parser.add_argument("--merge-adapter", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    cfg = load_finetune_config(args.config)
    settings = run_training(
        cfg=cfg,
        train_path=args.train_file,
        test_path=args.test_file,
        output_dir=args.output_dir,
        model_name=args.model_name,
        merge_adapter=args.merge_adapter,
        dry_run=args.dry_run,
    )
    print(settings.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
