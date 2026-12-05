"""Offline mock-only unit tests for M10t fine-tuning pipeline (jobs/finetune)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from eval.labelled.schema import LabelledDataset
from jobs.finetune.build_dataset import build_finetune_dataset
from jobs.finetune.config import MockHostedModelClient, load_finetune_config
from jobs.finetune.evaluate import evaluate_models, make_mock_runner
from jobs.finetune.review_labels import load_jsonl_examples, review_test_examples
from jobs.finetune.train_lora import run_training
from shared.schemas import ALL_DIMENSIONS, FinetuneExample, LoraTrainingSettings


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def test_build_dataset_300_plus_80_20_split_all_dims_levels_and_leakage_guard(
    tmp_path: Path,
) -> None:
    cfg = load_finetune_config(_repo_root() / "config" / "finetune.yaml")
    out_dir = tmp_path / "finetune_out"
    client = MockHostedModelClient()

    manifest = asyncio.run(
        build_finetune_dataset(
            cfg=cfg,
            hosted_client=client,
            repo_root=_repo_root(),
            snapshot_path=tmp_path / "missing_snapshot.json",
            output_dir=out_dir,
        )
    )
    assert manifest["used_member2_snapshot"] is False
    assert manifest["total_examples"] >= 300
    assert len(manifest["dimensions_covered"]) == len(ALL_DIMENSIONS)
    assert manifest["score_levels_covered"] == [0, 1, 2, 3, 4, 5]

    train_ex = load_jsonl_examples(out_dir / "train.jsonl")
    test_ex = load_jsonl_examples(out_dir / "test.jsonl")
    assert len(train_ex) + len(test_ex) == manifest["total_examples"]

    train_ideas = {ex.idea_id for ex in train_ex}
    test_ideas = {ex.idea_id for ex in test_ex}
    assert train_ideas.isdisjoint(test_ideas)
    assert len(train_ideas) > len(test_ideas)
    assert all(not ex.hand_checked for ex in train_ex + test_ex)
    assert all(f"{ex.dimension.value}@v1" in ex.messages[0].content for ex in train_ex[:6])

    # Verify leakage guard excludes any card matching eval/labelled/.
    eval_ds = LabelledDataset.model_validate_json(
        (_repo_root() / "eval" / "labelled" / "labelled_set.json").read_text(encoding="utf-8")
    )
    leaked_row = eval_ds.rows[0]
    snap_path = tmp_path / "snap_with_leak.json"
    snap_path.write_text(
        json.dumps(
            [
                {
                    "id": leaked_row.idea_id,
                    "name": leaked_row.title,
                    "summary": "Leaked eval idea",
                    "problem": "Test",
                    "customer": "Students",
                    "source": "reddit",
                    "url": "https://example.invalid/leak",
                    "published_at": "2026-10-01",
                    "fetched_at": "2026-11-01",
                    "text": "Leaked text",
                },
                {
                    "id": "card_clean_1",
                    "name": "CleanNonEvalIdea",
                    "summary": "Clean idea",
                    "problem": "CSV errors",
                    "customer": "Clinics",
                    "source": "github",
                    "url": "https://example.invalid/clean",
                    "published_at": "2026-10-01",
                    "fetched_at": "2026-11-01",
                    "text": "Clean text",
                },
            ]
        ),
        encoding="utf-8",
    )
    out_leak = tmp_path / "out_leak"
    leak_manifest = asyncio.run(
        build_finetune_dataset(
            cfg=cfg,
            hosted_client=MockHostedModelClient(),
            repo_root=_repo_root(),
            snapshot_path=snap_path,
            output_dir=out_leak,
        )
    )
    assert leak_manifest["eval_excluded_count"] == 1
    assert leak_manifest["total_examples"] == 6
    all_loaded = load_jsonl_examples(out_leak / "train.jsonl")
    assert all(ex.idea_id != leaked_row.idea_id for ex in all_loaded)


def test_review_labels_requires_input_train_dry_run_and_evaluate(tmp_path: Path) -> None:
    cfg = load_finetune_config(_repo_root() / "config" / "finetune.yaml")
    out_dir = tmp_path / "ft_data"
    asyncio.run(
        build_finetune_dataset(
            cfg=cfg,
            hosted_client=MockHostedModelClient(),
            repo_root=_repo_root(),
            snapshot_path=tmp_path / "missing.json",
            output_dir=out_dir,
        )
    )

    test_path = out_dir / "test.jsonl"
    # Accept 1, fix 1 to score 4.0, skip 1, then quit -> only first 2 become hand_checked=True.
    scripted_inputs = iter(["a", "f", "4", "Verified manually", "s", "q"])
    summary = review_test_examples(
        test_path,
        limit=60,
        input_fn=lambda _prompt: next(scripted_inputs),
        output_fn=lambda _msg: None,
    )
    assert summary["accepted"] == 1
    assert summary["fixed"] == 1
    assert summary["skipped"] == 1
    assert summary["total_hand_checked"] == 2

    reviewed = load_jsonl_examples(test_path)
    assert reviewed[0].hand_checked is True
    assert reviewed[1].hand_checked is True
    assert json.loads(reviewed[1].messages[2].content)["score"] == 4.0
    assert reviewed[2].hand_checked is False
    assert all(not ex.hand_checked for ex in reviewed[3:])

    # Train dry-run saves settings JSON without requiring GPU/torch/weights.
    model_dir = tmp_path / "model_out"
    settings = run_training(
        cfg=cfg,
        train_path=out_dir / "train.jsonl",
        test_path=test_path,
        output_dir=model_dir,
        dry_run=True,
    )
    saved_settings = LoraTrainingSettings.model_validate_json(
        (model_dir / "training_settings.json").read_text(encoding="utf-8")
    )
    assert saved_settings.lora_r == settings.lora_r == 16
    assert saved_settings.learning_rate == 0.0002

    # Mock evaluation writes Markdown table & JSON with explicit placeholder for failure case.
    res_dir = tmp_path / "eval_results"
    report = evaluate_models(
        cfg=cfg,
        test_path=test_path,
        results_dir=res_dir,
        runners={
            "base": make_mock_runner("base"),
            "finetuned": make_mock_runner("finetuned"),
            "hosted": make_mock_runner("hosted"),
        },
        model_names={
            "base": "base-mock",
            "finetuned": "ft-mock",
            "hosted": "hosted-mock",
        },
        is_mock_run=True,
    )
    assert report.hand_checked_count == 2
    assert report.failure_case.populated_from_real_results is False
    md_text = (res_dir / "evaluation.md").read_text(encoding="utf-8")
    assert "## Where Fine-Tuning Did Not Help" in md_text
    assert "PLACEHOLDER:" in md_text
    assert (res_dir / "evaluation.json").exists()

    # Non-mock failure case selection picks real example where finetuned regressed.
    def _bad_ft(ex: FinetuneExample) -> tuple[str, float]:
        del ex
        return "not json", 20.0

    real_report = evaluate_models(
        cfg=cfg,
        test_path=test_path,
        results_dir=tmp_path / "eval_real_mock",
        runners={
            "base": make_mock_runner("base"),
            "finetuned": _bad_ft,
            "hosted": make_mock_runner("hosted"),
        },
        model_names={"base": "b", "finetuned": "ft", "hosted": "h"},
        is_mock_run=False,
    )
    assert real_report.failure_case.populated_from_real_results is True
    assert real_report.failure_case.example_id == reviewed[0].example_id
