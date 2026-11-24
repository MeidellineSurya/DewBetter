"""QLoRA fine-tuning of Qwen2.5-0.5B-Instruct for OCR cleanup (DECISION_LOG.md D-033).

On a free Colab or Kaggle GPU (see notebooks/train_on_colab.ipynb):
    python train_qlora.py --data-dir data --output-dir outputs
On a Mac, a few CPU steps to check the script runs end to end (no 4-bit, no GPU):
    .venv/bin/python train_qlora.py --smoke-test

What QLoRA means here, step by step:
- The base model's weights are loaded in 4-bit NF4 ("Q"), so they take about a quarter of
  their 16-bit memory, and they stay frozen.
- Small low-rank adapter matrices ("LoRA") are added to every linear layer. Only those are
  trained: about 1% of the parameters.
- The loss covers only the answer (the JSON), not the prompt, because the data is in
  prompt/completion form. The model learns to produce the list, not to repeat label text.

Self-contained: it reads train.jsonl and val.jsonl written by prepare_data.py, and imports
nothing from this repository, so the Colab bundle needs only this file and the data.
"""

import argparse
import json
import math
import platform
import time
from pathlib import Path

import torch
from datasets import load_dataset
from peft import LoraConfig
from transformers import AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

BASE_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data-dir", type=Path, default=Path("data/generated"))
    parser.add_argument("--output-dir", type=Path, default=Path("outputs"))
    parser.add_argument("--base-model", default=BASE_MODEL)
    parser.add_argument("--epochs", type=float, default=2.0)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--grad-accum", type=int, default=2, help="effective batch = 8 x 2")
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--lora-alpha", type=int, default=32)
    parser.add_argument("--lora-dropout", type=float, default=0.05)
    parser.add_argument("--max-length", type=int, default=1024, help="tokens; longer is cut")
    parser.add_argument("--no-4bit", action="store_true", help="plain LoRA, no quantization")
    parser.add_argument("--smoke-test", action="store_true", help="3 CPU steps on 16 examples")
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def use_plain_float32_loss_head() -> None:
    """On GPUs older than Ampere (T4, P100), make TRL's loss kernel multiply in plain float32.

    trl 1.18 computes the loss with a kernel that, on CUDA with torch 2.8 or later, multiplies
    half-precision tiles into a float32 result in one step (torch.addmm with out_dtype).
    PyTorch supports that for bfloat16 only on compute capability 8.0+, and it crashed on a
    Kaggle T4. Turning this flag off sends the kernel down its other branch, which converts both
    inputs to float32 first: the same result, slightly slower, and supported on every GPU.
    The flag is private to the pinned trl version (requirements-colab.txt), so re-check it when
    upgrading trl.
    """
    from trl.kernels import chunked_logprob

    chunked_logprob._MM_OUT_DTYPE = False


def keep_adapter_in_float32(model: torch.nn.Module) -> None:
    """Put the trainable LoRA weights back in float32, for float16 training on older GPUs.

    For 4-bit models, trl 1.18 converts the adapter weights to bfloat16, as the QLoRA paper
    recommends for GPUs that support it. On a T4, training runs in float16 with a gradient scaler,
    and the scaler can't handle bfloat16 gradients ("_amp_foreach_non_finite_check_and_unscale_cuda
    not implemented for 'BFloat16'"). Float32 adapter weights are the standard setup for float16
    training. Only the ~9M trainable parameters change; the frozen 4-bit base stays as it is.
    """
    for parameter in model.parameters():
        if parameter.requires_grad:
            parameter.data = parameter.data.float()


def main() -> None:
    args = parse_args()
    if args.smoke_test:
        args.no_4bit = True  # bitsandbytes 4-bit needs an NVIDIA GPU

    on_gpu = torch.cuda.is_available()
    use_4bit = not args.no_4bit
    if use_4bit and not on_gpu:
        raise SystemExit("4-bit QLoRA needs an NVIDIA GPU. Use --no-4bit or --smoke-test.")
    # bfloat16 needs compute capability 8.0 (Ampere) or newer. The free T4 is 7.5, so it trains
    # in float16. The capability is checked directly: torch.cuda.is_bf16_supported() also says
    # yes on a T4, because it counts emulation, and training then crashes at the first step.
    use_bf16 = on_gpu and torch.cuda.get_device_capability(0)[0] >= 8
    compute_dtype = torch.bfloat16 if use_bf16 else torch.float16 if on_gpu else torch.float32
    if on_gpu and not use_bf16:
        use_plain_float32_loss_head()

    data = load_dataset(
        "json",
        data_files={
            "train": str(args.data_dir / "train.jsonl"),
            "validation": str(args.data_dir / "val.jsonl"),
        },
    )
    # Only the two columns the trainer needs; the rest (ids, render notes) stay in the files.
    data = data.select_columns(["prompt", "completion"])
    if args.smoke_test:
        data["train"] = data["train"].select(range(16))
        data["validation"] = data["validation"].select(range(4))

    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    quantization = (
        BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=compute_dtype,
            bnb_4bit_use_double_quant=True,
        )
        if use_4bit
        else None
    )
    lora = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=args.lora_dropout,
        target_modules="all-linear",
        bias="none",
        task_type="CAUSAL_LM",
    )

    steps_per_epoch = math.ceil(len(data["train"]) / (args.batch_size * args.grad_accum))
    total_steps = 3 if args.smoke_test else math.ceil(steps_per_epoch * args.epochs)
    eval_every = max(1, total_steps // 8)
    config = SFTConfig(
        output_dir=str(args.output_dir / "checkpoints"),
        num_train_epochs=args.epochs,
        max_steps=total_steps,
        per_device_train_batch_size=1 if args.smoke_test else args.batch_size,
        per_device_eval_batch_size=1 if args.smoke_test else args.batch_size,
        gradient_accumulation_steps=1 if args.smoke_test else args.grad_accum,
        learning_rate=args.learning_rate,
        lr_scheduler_type="cosine",
        warmup_steps=max(1, total_steps // 30),
        max_length=args.max_length,
        completion_only_loss=True,  # the default for prompt/completion data; stated plainly
        bf16=use_bf16,
        fp16=on_gpu and not use_bf16,
        use_cpu=not on_gpu,
        activation_checkpointing=on_gpu,  # recompute activations to save GPU memory
        model_init_kwargs={"dtype": compute_dtype},
        eval_strategy="steps",
        eval_steps=eval_every,
        save_strategy="steps",
        save_steps=eval_every,
        save_total_limit=2,
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        logging_steps=max(1, eval_every // 4),
        report_to="none",
        seed=args.seed,
    )
    trainer = SFTTrainer(
        model=args.base_model,
        args=config,
        train_dataset=data["train"],
        eval_dataset=data["validation"],
        processing_class=tokenizer,
        peft_config=lora,
        quantization_config=quantization,
    )
    if use_4bit and not use_bf16:
        keep_adapter_in_float32(trainer.model)
    trainable, total = trainer.model.get_nb_trainable_parameters()
    print(f"Training {trainable:,} of {total:,} parameters ({trainable / total:.2%})")

    started = time.perf_counter()
    trainer.train()
    minutes = (time.perf_counter() - started) / 60

    adapter_dir = args.output_dir / "adapter"
    trainer.save_model(str(adapter_dir))  # just the LoRA weights, a few MB
    tokenizer.save_pretrained(str(adapter_dir))
    final = trainer.evaluate()
    summary = {
        "base_model": args.base_model,
        "quantization": "4-bit NF4, double quantization" if use_4bit else "none",
        "compute_dtype": str(compute_dtype),
        "device": torch.cuda.get_device_name(0) if on_gpu else platform.processor() or "cpu",
        "train_examples": len(data["train"]),
        "val_examples": len(data["validation"]),
        "steps": trainer.state.global_step,
        "trainable_parameters": trainable,
        "minutes": round(minutes, 1),
        "final_eval_loss": final.get("eval_loss"),
        "best_checkpoint": trainer.state.best_model_checkpoint,
        "arguments": {k: str(v) for k, v in vars(args).items()},
        "log_history": trainer.state.log_history,
    }
    (args.output_dir / "training_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Done in {minutes:.1f} min. Adapter saved to {adapter_dir}")


if __name__ == "__main__":
    main()
