"""ConfigMap-backed configuration and HostedModelClient interface for M10t pipeline."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, Field

from rubrics.loader import RubricSpec
from shared.hosted_openai import chat_json, openai_mode_enabled
from shared.schemas import EvidenceItem, IdeaCard


class DatasetPipelineConfig(BaseModel):
    """Dataset construction, split, and leakage paths."""

    model_config = ConfigDict(extra="forbid")

    snapshot_path: str = Field(min_length=1)
    eval_labelled_path: str = Field(min_length=1)
    eval_template_path: str = Field(min_length=1)
    output_dir: str = Field(min_length=1)
    min_examples: int = Field(ge=1)
    train_ratio: float = Field(gt=0.0, lt=1.0)
    target_hand_checked: int = Field(ge=1)
    seed: int = 42


class TrainingPipelineConfig(BaseModel):
    """LoRA/QLoRA hyperparameters (Guide Section 6.2)."""

    model_config = ConfigDict(extra="forbid")

    base_model_name: str = Field(min_length=1)
    lora_r: int = Field(ge=1)
    lora_alpha: int = Field(ge=1)
    lora_dropout: float = Field(ge=0.0, le=1.0)
    learning_rate: float = Field(gt=0.0)
    num_train_epochs: int = Field(ge=1)
    per_device_train_batch_size: int = Field(ge=1)
    gradient_accumulation_steps: int = Field(ge=1)
    max_seq_length: int = Field(ge=128)
    use_qlora_4bit: bool = True
    target_modules: list[str] = Field(min_length=1)


class EvaluationPipelineConfig(BaseModel):
    """Evaluation output directory and per-score cost assumptions."""

    model_config = ConfigDict(extra="forbid")

    results_dir: str = Field(min_length=1)
    hosted_cost_per_score_usd: float = Field(ge=0.0)
    finetuned_cost_per_score_usd: float = Field(ge=0.0)
    base_cost_per_score_usd: float = Field(ge=0.0)


class FinetuneConfig(BaseModel):
    """Validated M10t pipeline configuration from config/finetune.yaml."""

    model_config = ConfigDict(extra="forbid")

    dataset: DatasetPipelineConfig
    training: TrainingPipelineConfig
    evaluation: EvaluationPipelineConfig

    @property
    def resolved_snapshot_path(self) -> Path:
        return Path(os.getenv("FINETUNE_SNAPSHOT_PATH") or self.dataset.snapshot_path)


def load_finetune_config(config_path: Path | None = None) -> FinetuneConfig:
    """Load and validate config/finetune.yaml."""
    path = config_path or Path(
        os.getenv("FINETUNE_CONFIG_PATH")
        or (Path(__file__).resolve().parents[2] / "config" / "finetune.yaml")
    )
    if not path.exists():
        raise FileNotFoundError(f"Finetune config file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Finetune config must be a YAML mapping: {path}")
    return FinetuneConfig.model_validate(raw)


@runtime_checkable
class HostedModelClient(Protocol):
    """Interface for drafting M10t training labels and evaluating the hosted baseline."""

    async def draft_label(
        self,
        rubric: RubricSpec,
        idea: IdeaCard,
        evidence: list[EvidenceItem],
        *,
        target_level: int | None = None,
        timeout_s: float = 15.0,
    ) -> dict[str, Any]:
        """Return drafted JSON dict with score, confidence, evidence_ids, and reason."""
        ...


class HttpHostedModelClient:
    """Async HTTP client calling an external hosted model endpoint (keys via env only)."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self._base_url = (base_url or os.getenv("HOSTED_MODEL_URL") or "").rstrip("/")
        self._api_key = api_key if api_key is not None else os.getenv("HOSTED_MODEL_API_KEY")

    async def draft_label(
        self,
        rubric: RubricSpec,
        idea: IdeaCard,
        evidence: list[EvidenceItem],
        *,
        target_level: int | None = None,
        timeout_s: float = 15.0,
    ) -> dict[str, Any]:
        del target_level
        if not self._base_url:
            raise RuntimeError("HOSTED_MODEL_URL is not configured")
        if openai_mode_enabled():
            anchors = "\n".join(f"{k}: {v}" for k, v in sorted(rubric.anchors.items()))
            lines = [f"[{e.evidence_id}] {e.quote}" for e in evidence] or ["(none)"]
            messages = [
                {
                    "role": "system",
                    "content": (
                        f"Score the idea on {rubric.dimension.value} using rubric "
                        f"{rubric.version_string}. Reply with JSON only using the keys "
                        "score, confidence, evidence_ids, reason. Cite only listed "
                        f"evidence ids.\nANCHORS:\n{anchors}"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"IDEA: {idea.name}. {idea.summary}\nPROBLEM: {idea.problem}\n"
                        "EVIDENCE:\n" + "\n".join(lines)
                    ),
                },
            ]
            result = await chat_json(self._base_url, self._api_key, messages, timeout_s=timeout_s)
            if isinstance(result, dict):
                return result
            raise ValueError("hosted model reply is not a JSON object")
        headers: dict[str, str] = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload = {
            "rubric": rubric.model_dump(mode="json"),
            "rubric_version": rubric.version_string,
            "idea": idea.model_dump(mode="json"),
            "evidence": [e.model_dump(mode="json") for e in evidence],
        }
        async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout_s) as client:
            resp = await client.post("/score", json=payload, headers=headers)
            resp.raise_for_status()
            raw = resp.json()
            if isinstance(raw, str):
                parsed = json.loads(raw)
                assert isinstance(parsed, dict)
                return parsed
            assert isinstance(raw, dict)
            return raw


class MockHostedModelClient:
    """Deterministic offline mock for HostedModelClient (never makes network calls)."""

    def __init__(self, model_name: str = "hosted-mock@v1") -> None:
        self.model_name = model_name
        self.calls: int = 0

    async def draft_label(
        self,
        rubric: RubricSpec,
        idea: IdeaCard,
        evidence: list[EvidenceItem],
        *,
        target_level: int | None = None,
        timeout_s: float = 15.0,
    ) -> dict[str, Any]:
        del timeout_s
        self.calls += 1
        level = target_level if target_level is not None else 3
        level = max(0, min(5, level))
        ev_ids = [] if level == 0 or not evidence else [e.evidence_id for e in evidence[:2]]
        anchor_text = rubric.anchors.get(level, f"Level {level} criteria")
        cite_str = ", ".join(ev_ids) if ev_ids else "none"
        return {
            "score": float(level),
            "confidence": 0.85 if ev_ids else 0.65,
            "evidence_ids": ev_ids,
            "reason": (
                f"{idea.name} aligns with {rubric.dimension.value} level {level} "
                f"({anchor_text[:70]}) citing [{cite_str}]."
            ),
        }
