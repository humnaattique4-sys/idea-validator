# M10t Real Colab GPU Evaluation Results

- **Script:** `python -m jobs.finetune.eval_real`
- **Base model:** `Qwen/Qwen2.5-1.5B-Instruct`
- **Examples evaluated (`n`):** `62` hand-checked test examples (`hand_checked: true`)
- **Environment:** Google Colab T4 GPU (`hosted` column not run in `eval_real.py`)

| Model | n | Valid JSON | MAE | Within 1 pt | Real Evidence IDs | Avg Latency (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Base (`Qwen/Qwen2.5-1.5B-Instruct`) | 62 | 45.2% | 2.429 | 16.1% | 45.2% | 4261.0 |
| Fine-tuned (QLoRA merged) | 62 | 87.1% | 1.315 | 53.2% | 87.1% | 2127.0 |
| Hosted | - | not run | not run | not run | not run | not run |
