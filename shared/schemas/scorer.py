"""Shared Pydantic schemas for M10 Scoring Model service and M10t fine-tuning pipeline."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.schemas.cards import EvidenceItem, IdeaCard, StudentProfile
from shared.schemas.scoring import DimensionName


class ScoreRequest(BaseModel):
    """Input payload for M10 POST /score matching M9 HttpM10Client."""

    model_config = ConfigDict(extra="forbid")

    rubric: dict[str, Any]
    rubric_version: str | None = None
    idea: IdeaCard
    evidence: list[EvidenceItem] = Field(default_factory=list)
    features: dict[str, Any] = Field(default_factory=dict)
    profile: StudentProfile | None = None
    prompt_context: str | None = None

    @model_validator(mode="after")
    def validate_rubric_metadata(self) -> ScoreRequest:
        dim_raw = self.rubric.get("dimension")
        if dim_raw is None:
            raise ValueError("rubric must include 'dimension'")
        # Validate dimension against DimensionName enum.
        DimensionName(str(dim_raw))
        return self

    @property
    def dimension(self) -> DimensionName:
        return DimensionName(str(self.rubric["dimension"]))

    @property
    def resolved_rubric_version(self) -> str:
        if self.rubric_version:
            return self.rubric_version
        ver = self.rubric.get("version", 1)
        return f"{self.dimension.value}@v{ver}"


class ChatMessage(BaseModel):
    """Single message in OpenAI/TRL chat JSONL format (Guide Section 6.1)."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class FinetuneExample(BaseModel):
    """Single (idea, evidence, dimension) training/test record for M10t JSONL."""

    model_config = ConfigDict(extra="forbid")

    example_id: str = Field(min_length=1)
    idea_id: str = Field(min_length=1)
    dimension: DimensionName
    rubric_version: str = Field(min_length=1)
    target_level: int = Field(ge=0, le=5)
    split: Literal["train", "test"]
    hand_checked: bool = False
    messages: list[ChatMessage] = Field(min_length=3, max_length=3)

    @model_validator(mode="after")
    def validate_chat_roles(self) -> FinetuneExample:
        roles = [m.role for m in self.messages]
        if roles != ["system", "user", "assistant"]:
            raise ValueError(f"Expected roles ['system', 'user', 'assistant'], got {roles}")
        return self


class LoraTrainingSettings(BaseModel):
    """Recorded LoRA/QLoRA hyperparameters saved alongside training outputs (Guide 6.2)."""

    model_config = ConfigDict(extra="forbid")

    model_name: str = Field(min_length=1)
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
    output_dir: str = Field(min_length=1)
    train_examples: int = Field(ge=0)
    eval_examples: int = Field(ge=0)
    seed: int = 42


class ModelEvalMetrics(BaseModel):
    """Aggregated evaluation metrics for a single model (Guide Section 6.3)."""

    model_config = ConfigDict(extra="forbid")

    model_label: Literal["base", "finetuned", "hosted"]
    model_name: str = Field(min_length=1)
    total_examples: int = Field(ge=0)
    mae: float | None = Field(default=None, ge=0.0)
    within_1_point_rate: float = Field(ge=0.0, le=1.0)
    valid_json_rate: float = Field(ge=0.0, le=1.0)
    real_evidence_id_rate: float = Field(ge=0.0, le=1.0)
    avg_latency_ms: float = Field(ge=0.0)
    cost_per_score_usd: float = Field(ge=0.0)


class FailureCaseSummary(BaseModel):
    """Real example where fine-tuning did not help, or explicit placeholder if unrun."""

    model_config = ConfigDict(extra="forbid")

    populated_from_real_results: bool = False
    example_id: str | None = None
    idea_id: str | None = None
    dimension: DimensionName | None = None
    human_score: float | None = None
    finetuned_score: float | None = None
    hosted_score: float | None = None
    base_score: float | None = None
    explanation: str = Field(min_length=1)


class EvaluationReport(BaseModel):
    """Full comparison report across base, fine-tuned, and hosted models."""

    model_config = ConfigDict(extra="forbid")

    dataset_path: str = Field(min_length=1)
    hand_checked_count: int = Field(ge=0)
    generated_at: str = Field(min_length=1)
    is_mock_run: bool = False
    metrics: list[ModelEvalMetrics]
    failure_case: FailureCaseSummary
