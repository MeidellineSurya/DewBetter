"""Evaluate OCR cleanup on held-out data (DECISION_LOG.md D-034).

Run from ml/:
  .venv/bin/python evaluate.py --system splitter --dataset synthetic
  .venv/bin/python evaluate.py --system base --dataset real --provisional
  .venv/bin/python evaluate.py --system finetuned --adapter outputs/adapter --dataset real

Systems:
  splitter   the API's current rule-based splitter (Phase 5): the baseline to beat
  splitter-tidied
             the splitter after list_end.tidy_for_splitter, as the public demo reads photos
             on its server without the model (D-074)
  base       Qwen2.5-0.5B-Instruct with the same prompt, not fine-tuned
  finetuned  the same model with the LoRA adapter from train_qlora.py
  served     the fine-tuned model as the API runs it: exported to GGUF, served by Ollama, called
             through the backend's cleanup step with its safeguards (--served-model picks the
             Ollama model, e.g. dewbetter-cleanup:q8_0). Also scores the model's raw replies.

Datasets:
  synthetic  data/generated/test.jsonl: held-out lists, noised like the training data
  real       data/real/labels/: real photos with hand-checked lists. --provisional also
             scores the unchecked ones against their drafts, and says so in the results.

Models run locally with transformers, on Apple's GPU (MPS) if available, otherwise the CPU.
Timings printed here are throughput for this script only; per-stage latency is measured in
Phase 7, in the API.
"""

import argparse
import json
import time
from datetime import date

from common import GENERATED_DIR, RESULTS_DIR, read_jsonl
from metrics import Scores, score
from real_photos import load_labels

from app.ingredients.cleanup_format import build_messages, parse_reply
from app.ingredients.list_end import tidy_for_splitter
from app.ingredients.splitter import split_ingredient_list

BASE_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
MAX_NEW_TOKENS = 768
BATCH_SIZE = 8


def load_examples(dataset: str, provisional: bool, limit: int | None) -> list[dict]:
    """Each example: id, the OCR text the system sees, and the correct ingredient list."""
    if dataset == "synthetic":
        rows = read_jsonl(GENERATED_DIR / "test.jsonl")
        examples = [{"id": r["id"], "ocr_text": r["input"], "gold": r["ingredients"]} for r in rows]
    else:
        examples = [
            {"id": r["id"], "ocr_text": r["ocr_text"], "gold": r["ingredients"]}
            for r in load_labels(include_unchecked=provisional)
        ]
    return examples[:limit] if limit else examples


def run_splitter(examples: list[dict]) -> list[dict]:
    return [{"predicted": split_ingredient_list(e["ocr_text"]), "reply": None} for e in examples]


def run_splitter_tidied(examples: list[dict]) -> list[dict]:
    return [
        {"predicted": split_ingredient_list(tidy_for_splitter(e["ocr_text"])), "reply": None}
        for e in examples
    ]


def run_model(examples: list[dict], adapter: str | None) -> list[dict]:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    dtype = torch.float16 if device == "mps" else torch.float32
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, padding_side="left")
    model = AutoModelForCausalLM.from_pretrained(BASE_MODEL, dtype=dtype).to(device)
    if adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, adapter).to(device)
    model.eval()

    outputs = []
    for start in range(0, len(examples), BATCH_SIZE):
        batch = examples[start : start + BATCH_SIZE]
        prompts = [
            tokenizer.apply_chat_template(
                build_messages(e["ocr_text"]), tokenize=False, add_generation_prompt=True
            )
            for e in batch
        ]
        inputs = tokenizer(prompts, return_tensors="pt", padding=True).to(device)
        with torch.no_grad():
            generated = model.generate(
                **inputs,
                max_new_tokens=MAX_NEW_TOKENS,
                do_sample=False,
                pad_token_id=tokenizer.pad_token_id,
            )
        new_tokens = generated[:, inputs["input_ids"].shape[1] :]
        for reply in tokenizer.batch_decode(new_tokens, skip_special_tokens=True):
            outputs.append({"predicted": parse_reply(reply), "reply": reply})
        print(f"  {min(start + BATCH_SIZE, len(examples))}/{len(examples)}", flush=True)
    return outputs


def run_served(examples: list[dict], model_name: str) -> list[dict]:
    from app.config import get_settings
    from app.ingredients.cleanup import clean_ocr_text

    settings = get_settings()
    settings.ocr_cleanup = "model"
    settings.cleanup_model = model_name
    outputs = []
    for index, example in enumerate(examples, start=1):
        cleanup = clean_ocr_text(example["ocr_text"])
        outputs.append(
            {
                "predicted": cleanup.ingredients,
                "reply": None,
                "raw_predicted": cleanup.model_ingredients,
                "method": cleanup.method.value,
                "fallback_reason": cleanup.fallback_reason,
            }
        )
        if index % 20 == 0:
            print(f"  {index}/{len(examples)}", flush=True)
    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--system",
        choices=["splitter", "splitter-tidied", "base", "finetuned", "served"],
        required=True,
    )
    parser.add_argument("--dataset", choices=["synthetic", "real"], required=True)
    parser.add_argument("--adapter", help="LoRA adapter folder, for --system finetuned")
    parser.add_argument("--served-model", default="dewbetter-cleanup:q8_0", help="for served")
    parser.add_argument("--provisional", action="store_true", help="real: include unchecked")
    parser.add_argument("--limit", type=int, help="only the first N examples")
    args = parser.parse_args()
    if args.system == "finetuned" and not args.adapter:
        parser.error("--system finetuned needs --adapter")

    examples = load_examples(args.dataset, args.provisional, args.limit)
    if not examples:
        raise SystemExit("No examples. For --dataset real, check some labels or use --provisional.")
    started = time.perf_counter()
    if args.system == "splitter":
        outputs = run_splitter(examples)
    elif args.system == "splitter-tidied":
        outputs = run_splitter_tidied(examples)
    elif args.system == "served":
        outputs = run_served(examples, args.served_model)
    else:
        outputs = run_model(examples, args.adapter if args.system == "finetuned" else None)
    seconds = time.perf_counter() - started

    scores = Scores()
    details = []
    for example, output in zip(examples, outputs, strict=True):
        score(scores, output["predicted"], example["gold"], example["ocr_text"])
        details.append({**example, **output})

    summary = scores.summary()
    if args.system == "served":
        raw = Scores()
        for example, output in zip(examples, outputs, strict=True):
            score(raw, output["raw_predicted"], example["gold"], example["ocr_text"])
        summary["raw_model"] = raw.summary()
        summary["fallbacks"] = sum(o["method"] == "splitter_fallback" for o in outputs)
    system_name = args.system
    if args.system == "served":
        system_name = f"served-{args.served_model.split(':')[-1]}"
    name = f"{args.dataset}{'-provisional' if args.provisional else ''}-{system_name}"
    report = {
        "system": args.system,
        "dataset": args.dataset,
        "provisional": args.provisional,
        "adapter": args.adapter,
        "served_model": args.served_model if args.system == "served" else None,
        "date": date.today().isoformat(),
        "seconds": round(seconds, 1),
        "summary": summary,
        "examples": details,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{name}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"\n{name}: {summary['examples']} examples in {seconds:.0f} s -> {path.name}")
    for key, value in summary.items():
        if isinstance(value, float):
            print(f"  {key:22} {value:.3f}")
        elif key == "raw_model":
            print(f"  raw model ingredient F1 {value['ingredient_f1']:.3f}")
        elif key == "fallbacks":
            print(f"  fallbacks to splitter  {value}")


if __name__ == "__main__":
    main()
