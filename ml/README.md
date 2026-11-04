# ml/ — offline fine-tuning (Phase 6)

Nothing here yet.

Phase 6 adds the OCR-cleanup model pipeline:

- Synthetic data: clean ingredient lists turned into realistic noisy-OCR text, paired with clean JSON targets.
- QLoRA fine-tuning of Qwen2.5-0.5B-Instruct with `peft`, `bitsandbytes` and `trl` on a free Colab or Kaggle GPU.
- Evaluation on a small held-out set of real label photos with hand-corrected ingredient lists.

This folder has its own dependencies and is never imported by `backend/`. The trained model artifact is the only thing that crosses over. See `DECISION_LOG.md` D-001.
