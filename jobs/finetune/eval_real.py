"""Real evaluation of the base vs fine-tuned scorer on hand-checked test rows.

GPU / Colab only. NOT run in CI. Unlike evaluate.py (mock runners only), this
loads real models and measures valid-JSON rate, MAE, within-1 rate, real
evidence-id rate and latency. The hosted-model column is not run here.

Usage (Colab T4, after training with train_lora.py --merge-adapter):
    python -m jobs.finetune.eval_real --test-file data/finetune/test.jsonl \
        --merged-path models/scorer-lora/merged --output eval_results.json
"""

from __future__ import annotations

import argparse
import gc
import importlib
import json
import re
import time
from pathlib import Path
from typing import Any

BASE_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"


def load_rows(test_file: Path) -> list[dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in test_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [r for r in rows if r.get("hand_checked")]


def run_model(
    model_path: str, rows: list[dict[str, Any]]
) -> list[tuple[dict[str, Any], str, float]]:
    torch = importlib.import_module("torch")
    transformers = importlib.import_module("transformers")

    tok = transformers.AutoTokenizer.from_pretrained(BASE_MODEL)
    model = transformers.AutoModelForCausalLM.from_pretrained(
        model_path, torch_dtype=torch.float16, device_map="auto"
    )
    model.eval()
    out: list[tuple[dict[str, Any], str, float]] = []
    for r in rows:
        prompt = tok.apply_chat_template(
            r["messages"][:2], tokenize=False, add_generation_prompt=True
        )
        inp = tok(prompt, return_tensors="pt").to(model.device)
        t0 = time.perf_counter()
        with torch.no_grad():
            gen = model.generate(**inp, max_new_tokens=160, do_sample=False)
        ms = (time.perf_counter() - t0) * 1000
        text = tok.decode(gen[0][inp["input_ids"].shape[1] :], skip_special_tokens=True)
        out.append((r, text, ms))
    del model
    gc.collect()
    torch.cuda.empty_cache()
    return out


def compute_metrics(out: list[tuple[dict[str, Any], str, float]]) -> dict[str, Any]:
    valid = 0
    errs: list[float] = []
    real_ok = 0
    lat: list[float] = []
    for r, text, ms in out:
        lat.append(ms)
        gold = float(json.loads(r["messages"][2]["content"])["score"])
        match = re.search(r"\{.*\}", text, re.S)
        try:
            assert match is not None
            data = json.loads(match.group(0))
            score = float(data["score"])
            ids = data.get("evidence_ids", [])
        except Exception:
            continue
        valid += 1
        errs.append(abs(score - gold))
        real = set(re.findall(r"\[(card_[^\]]+)\]", r["messages"][1]["content"]))
        if all(i in real for i in ids):
            real_ok += 1
    n = len(out)
    return {
        "n": n,
        "valid_json_pct": round(100 * valid / n, 1),
        "MAE": round(sum(errs) / len(errs), 3) if errs else None,
        "within_1_pct": round(100 * sum(e <= 1 for e in errs) / n, 1),
        "real_evidence_ids_pct": round(100 * real_ok / n, 1),
        "avg_latency_ms": round(sum(lat) / n, 0),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-file", type=Path, default=Path("data/finetune/test.jsonl"))
    parser.add_argument("--merged-path", default="models/scorer-lora/merged")
    parser.add_argument("--output", type=Path, default=Path("eval_results.json"))
    args = parser.parse_args()

    rows = load_rows(args.test_file)
    print("hand-checked rows:", len(rows))
    base = compute_metrics(run_model(BASE_MODEL, rows))
    print("BASE", base)
    finetuned = compute_metrics(run_model(args.merged_path, rows))
    print("FINETUNED", finetuned)
    args.output.write_text(
        json.dumps({"base": base, "finetuned": finetuned, "hosted": "not run"}, indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
