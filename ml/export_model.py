"""Turn the trained adapter into a model Ollama can serve (DECISION_LOG.md D-036).

Run from ml/:  .venv/bin/python export_model.py [--outtype q8_0|f16]
Needs outputs/adapter/ (from training), the llama.cpp converter in vendor/llama.cpp/ (see
README), and Ollama running.

1. Merge: load Qwen2.5-0.5B-Instruct in float16, apply the LoRA adapter, and fold it into the
   weights (PEFT's merge_and_unload). The result is an ordinary model with no adapter.
2. Convert: llama.cpp's convert_hf_to_gguf.py writes it as one GGUF file, the format Ollama
   loads: float16, or 8-bit (q8_0), which is about half the size.
3. Register: `ollama create dewbetter-cleanup:<outtype>` from a Modelfile that spells out
   Qwen's chat format, so the prompt Ollama builds is exactly the one the model was trained on
   (checked by tests/test_export.py).
"""

import argparse
import subprocess
import sys

from common import ML_DIR

BASE_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
ADAPTER_DIR = ML_DIR / "outputs" / "adapter"
MERGED_DIR = ML_DIR / "outputs" / "merged"
GGUF_DIR = ML_DIR / "outputs" / "gguf"
CONVERTER = ML_DIR / "vendor" / "llama.cpp" / "convert_hf_to_gguf.py"

# Qwen2.5's chat format (ChatML) in Ollama's Go template syntax. For a system and a user
# message it renders "<|im_start|>system\n…<|im_end|>\n<|im_start|>user\n…<|im_end|>\n
# <|im_start|>assistant\n", the same string transformers' apply_chat_template produced for
# every training example.
CHAT_TEMPLATE = (
    "{{- range .Messages }}<|im_start|>{{ .Role }}\n"
    "{{ .Content }}<|im_end|>\n"
    "{{ end }}<|im_start|>assistant\n"
)


def modelfile(gguf_name: str) -> str:
    return "\n".join(
        [
            f"FROM ./{gguf_name}",
            f'TEMPLATE """{CHAT_TEMPLATE}"""',
            'PARAMETER stop "<|im_end|>"',
            'PARAMETER stop "<|endoftext|>"',
            # Deterministic: the same OCR text always gives the same list.
            "PARAMETER temperature 0",
            # System prompt + up to 3,000 characters of OCR text + the answer fit in 4,096.
            "PARAMETER num_ctx 4096",
            'LICENSE """Fine-tuned from Qwen2.5-0.5B-Instruct (Apache 2.0, Alibaba Cloud). '
            'Training data from Open Beauty Facts (ODbL)."""',
            "",
        ]
    )


def merge() -> None:
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    base = AutoModelForCausalLM.from_pretrained(BASE_MODEL, dtype=torch.float16)
    merged = PeftModel.from_pretrained(base, str(ADAPTER_DIR)).merge_and_unload()
    merged.save_pretrained(MERGED_DIR)
    AutoTokenizer.from_pretrained(str(ADAPTER_DIR)).save_pretrained(MERGED_DIR)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--outtype", choices=["q8_0", "f16"], default="q8_0")
    args = parser.parse_args()
    if not ADAPTER_DIR.exists():
        raise SystemExit(f"No adapter at {ADAPTER_DIR}. Train first (README step 4).")
    if not CONVERTER.exists():
        raise SystemExit(f"No converter at {CONVERTER}. See README: llama.cpp converter.")

    if not (MERGED_DIR / "config.json").exists():
        print("Merging the adapter into the base model...")
        merge()
    GGUF_DIR.mkdir(parents=True, exist_ok=True)
    gguf_name = f"dewbetter-cleanup-{args.outtype}.gguf"
    print(f"Converting to {gguf_name}...")
    subprocess.run(
        [
            sys.executable,
            str(CONVERTER),
            str(MERGED_DIR),
            "--outfile",
            str(GGUF_DIR / gguf_name),
            "--outtype",
            args.outtype,
        ],
        check=True,
    )
    modelfile_path = GGUF_DIR / f"Modelfile.{args.outtype}"
    modelfile_path.write_text(modelfile(gguf_name))
    name = f"dewbetter-cleanup:{args.outtype}"
    subprocess.run(["ollama", "create", name, "-f", str(modelfile_path)], check=True, cwd=GGUF_DIR)
    size_mb = (GGUF_DIR / gguf_name).stat().st_size / 1e6
    print(f"Registered {name} with Ollama ({size_mb:.0f} MB)")


if __name__ == "__main__":
    main()
