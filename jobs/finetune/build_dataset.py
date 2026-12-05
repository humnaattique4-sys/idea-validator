"""Build 300+ (idea, evidence, dimension) chat JSONL examples for M10t (Guide 6.1)."""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
from collections import Counter
from pathlib import Path
from typing import Any

from eval.labelled.schema import LabelledDataset
from jobs.finetune.config import (
    FinetuneConfig,
    HostedModelClient,
    MockHostedModelClient,
    load_finetune_config,
)
from rubrics.loader import RubricLoader, RubricSpec
from shared.schemas import (
    ALL_DIMENSIONS,
    ChatMessage,
    EvidenceItem,
    FinetuneExample,
    IdeaCard,
)

_DOMAINS = (
    ("healthcare", "clinic CSV billing export", "Outpatient clinics"),
    ("devtools", "CI schema drift detector", "Backend engineers"),
    ("education", "syllabus deadline calendar sync", "University students"),
    ("fintech", "roommate grocery receipt splitter", "Shared households"),
    ("accessibility", "MDX diagram alt-text linter", "OSS maintainers"),
    ("biotech", "96-well plate diff viewer", "Wet-lab researchers"),
    ("cloud", "Kubernetes NetworkPolicy auditor", "Platform teams"),
    ("legal", "open-source license compatibility check", "Startup founders"),
    ("data", "BigQuery pre-run cost estimator", "Data analysts"),
    ("robotics", "ROS bag anomaly frame tagger", "Robotics students"),
)

_LEVEL_SIGNALS: dict[int, tuple[str, str]] = {
    0: ("no verified complaints or market evidence found", "unknown"),
    1: ("single weak mention from an unverified forum post", "reddit"),
    2: ("two isolated user comments with unclear urgency", "hackernews"),
    3: ("three recurring workflow complaints across two sources", "github"),
    4: ("four strong recurring pain reports across three platforms", "producthunt"),
    5: ("six recurring urgent complaints with rising 6-month trend", "hackernews"),
}


def _norm_title(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def load_eval_exclusion_set(repo_root: Path, cfg: FinetuneConfig) -> tuple[set[str], set[str]]:
    """Collect all idea_ids and normalized titles from eval/labelled/ to prevent leakage."""
    excluded_ids: set[str] = set()
    excluded_titles: set[str] = set()
    for rel in (cfg.dataset.eval_labelled_path, cfg.dataset.eval_template_path):
        path = Path(rel) if Path(rel).is_absolute() else repo_root / rel
        if not path.exists():
            continue
        ds = LabelledDataset.model_validate_json(path.read_text(encoding="utf-8"))
        for row in ds.rows:
            excluded_ids.add(row.idea_id.strip().lower())
            excluded_titles.add(_norm_title(row.title))
    return excluded_ids, excluded_titles


def generate_fictional_card_fixture(
    count: int = 60,
) -> list[tuple[IdeaCard, list[EvidenceItem], int]]:
    """Deterministic fictional cards covering all score levels 0..5 when snapshot is absent."""
    records: list[tuple[IdeaCard, list[EvidenceItem], int]] = []
    platforms = ("hackernews", "github", "reddit", "producthunt")
    for idx in range(count):
        domain, topic, customer = _DOMAINS[idx % len(_DOMAINS)]
        level = idx % 6
        card_id = f"card_fx_{idx:03d}"
        idea_name = f"Fixture{domain.capitalize()}Tool{idx:03d}"
        signal_desc, primary_src = _LEVEL_SIGNALS[level]
        card = IdeaCard(
            id=card_id,
            name=idea_name,
            summary=f"Fictional {topic} workflow helper (#{idx}) for {customer.lower()}.",
            problem=f"{customer} report {signal_desc} around {topic}.",
            customer=customer,
            niche_tags=[domain, "workflow"],
            stage="launched" if level in (1, 2) else "unknown",
            funding_usd=500000 if level == 1 else None,
            source=primary_src if primary_src != "unknown" else "reddit",
            url=f"https://example.invalid/cards/{card_id}",
            published_at="2026-10-15",
            fetched_at="2026-11-20",
            text=f"{idea_name} addresses {topic}: {signal_desc}.",
        )
        evidence: list[EvidenceItem] = []
        if level > 0:
            ev_count = max(1, min(4, level))
            for c_idx in range(ev_count):
                src = platforms[(idx + c_idx) % len(platforms)]
                evidence.append(
                    EvidenceItem(
                        evidence_id=f"{card_id}#c{c_idx}",
                        card_id=card_id,
                        quote=f"[{src}] {customer} mention {signal_desc} for {topic}.",
                        source=src,
                        url=f"https://example.invalid/evidence/{card_id}/{c_idx}",
                        retrieved_at=f"2026-11-{10 + c_idx:02d}T10:00:00Z",
                    )
                )
        records.append((card, evidence, level))
    return records


def load_cards_from_snapshot(
    snapshot_path: Path,
) -> tuple[list[tuple[IdeaCard, list[EvidenceItem], int]], bool]:
    """Load Member 2's card snapshot if present; fall back to fictional fixtures with notice."""
    if not snapshot_path.exists():
        return generate_fictional_card_fixture(count=60), False

    raw = json.loads(snapshot_path.read_text(encoding="utf-8"))
    raw_cards = raw.get("cards", raw) if isinstance(raw, dict) else raw
    if not isinstance(raw_cards, list):
        raise ValueError(f"Snapshot must be a list or {{'cards': [...]}}: {snapshot_path}")

    parsed: list[tuple[IdeaCard, list[EvidenceItem], int]] = []
    for idx, entry in enumerate(raw_cards):
        if isinstance(entry, dict) and "card" in entry:
            card = IdeaCard.model_validate(entry["card"])
            ev = [EvidenceItem.model_validate(item) for item in entry.get("evidence", [])]
            level = int(entry.get("target_level", idx % 6))
        else:
            card = IdeaCard.model_validate(entry)
            ev = [
                EvidenceItem(
                    evidence_id=f"{card.id}#c0",
                    card_id=card.id,
                    quote=card.text[:200],
                    source=card.source,
                    url=card.url,
                    retrieved_at=card.fetched_at,
                )
            ]
            level = idx % 6
        parsed.append((card, ev, max(0, min(5, level))))
    return parsed, True


def split_ideas_80_20(
    idea_ids: list[str], *, train_ratio: float = 0.8, seed: int = 42
) -> tuple[set[str], set[str]]:
    """Deterministically split unique idea IDs into train/test with zero overlap."""
    ordered = list(dict.fromkeys(idea_ids))
    rng = random.Random(seed)
    rng.shuffle(ordered)
    split_idx = max(1, int(round(len(ordered) * train_ratio)))
    if split_idx >= len(ordered) and len(ordered) > 1:
        split_idx = len(ordered) - 1
    train_ids = set(ordered[:split_idx])
    test_ids = set(ordered[split_idx:])
    return train_ids, test_ids


def format_chat_prompt(
    rubric: RubricSpec,
    idea: IdeaCard,
    evidence: list[EvidenceItem],
) -> tuple[str, str]:
    """Build Guide Section 6.1 system and user chat messages with rubric version."""
    system_msg = (
        f"Score the idea on {rubric.dimension.value} using rubric {rubric.version_string}. "
        "Reply with JSON only."
    )
    ev_str = (
        " ".join(f"[{e.evidence_id}] {e.quote}" for e in evidence)
        if evidence
        else "[NO_EVIDENCE]"
    )
    user_msg = (
        f"IDEA: {idea.name} — {idea.summary} Problem: {idea.problem} "
        f"Customer: {idea.customer}. EVIDENCE: {ev_str}"
    )
    return system_msg, user_msg


async def build_finetune_dataset(
    *,
    cfg: FinetuneConfig,
    hosted_client: HostedModelClient,
    repo_root: Path | None = None,
    snapshot_path: Path | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate 300+ chat JSONL examples split 80/20 by idea with eval leakage guard."""
    root = repo_root or Path(__file__).resolve().parents[2]
    snap_path = snapshot_path or (
        Path(cfg.resolved_snapshot_path)
        if cfg.resolved_snapshot_path.is_absolute()
        else root / cfg.resolved_snapshot_path
    )
    out_dir = output_dir or (
        Path(cfg.dataset.output_dir)
        if Path(cfg.dataset.output_dir).is_absolute()
        else root / cfg.dataset.output_dir
    )

    raw_cards, used_snapshot = load_cards_from_snapshot(snap_path)
    if not used_snapshot:
        print(
            f"[build_dataset] Snapshot not found at '{snap_path}'. "
            "Using deterministic fixture of 60 fictional cards."
        )

    excluded_ids, excluded_titles = load_eval_exclusion_set(root, cfg)
    filtered_cards = [
        (card, ev, lvl)
        for card, ev, lvl in raw_cards
        if card.id.strip().lower() not in excluded_ids
        and _norm_title(card.name) not in excluded_titles
    ]

    loader = RubricLoader(rubrics_dir=root / "rubrics")
    rubrics = loader.load_all()

    train_ids, test_ids = split_ideas_80_20(
        [card.id for card, _, _ in filtered_cards],
        train_ratio=cfg.dataset.train_ratio,
        seed=cfg.dataset.seed,
    )

    train_examples: list[FinetuneExample] = []
    test_examples: list[FinetuneExample] = []
    dim_counts: Counter[str] = Counter()
    level_counts: Counter[int] = Counter()

    for card, evidence, base_level in filtered_cards:
        split = "train" if card.id in train_ids else "test"
        for dim_idx, dim in enumerate(ALL_DIMENSIONS):
            rubric = rubrics[dim]
            # Offset level per dimension so every dimension covers 0..5 across the dataset.
            target_level = (base_level + dim_idx) % 6
            dim_evidence = [] if target_level == 0 else evidence
            if target_level > 0 and not dim_evidence:
                dim_evidence = [
                    EvidenceItem(
                        evidence_id=f"{card.id}#c0",
                        card_id=card.id,
                        quote=card.text[:200],
                        source=card.source,
                        url=card.url,
                        retrieved_at=card.fetched_at,
                    )
                ]

            drafted = await hosted_client.draft_label(
                rubric, card, dim_evidence, target_level=target_level
            )
            valid_ev = {e.evidence_id for e in dim_evidence}
            cited = [eid for eid in drafted.get("evidence_ids", []) if eid in valid_ev]
            assistant_obj = {
                "score": float(drafted.get("score", target_level)),
                "confidence": float(drafted.get("confidence", 0.8)),
                "evidence_ids": cited,
                "reason": str(drafted.get("reason", f"Drafted under {rubric.version_string}")),
            }
            system_msg, user_msg = format_chat_prompt(rubric, card, dim_evidence)
            example = FinetuneExample(
                example_id=f"{card.id}__{dim.value}",
                idea_id=card.id,
                dimension=dim,
                rubric_version=rubric.version_string,
                target_level=target_level,
                split=split,
                hand_checked=False,
                messages=[
                    ChatMessage(role="system", content=system_msg),
                    ChatMessage(role="user", content=user_msg),
                    ChatMessage(
                        role="assistant",
                        content=json.dumps(assistant_obj, ensure_ascii=False),
                    ),
                ],
            )
            dim_counts[dim.value] += 1
            level_counts[target_level] += 1
            if split == "train":
                train_examples.append(example)
            else:
                test_examples.append(example)

    out_dir.mkdir(parents=True, exist_ok=True)
    train_path = out_dir / "train.jsonl"
    test_path = out_dir / "test.jsonl"
    train_path.write_text(
        "\n".join(ex.model_dump_json() for ex in train_examples) + "\n", encoding="utf-8"
    )
    test_path.write_text(
        "\n".join(ex.model_dump_json() for ex in test_examples) + "\n", encoding="utf-8"
    )

    manifest: dict[str, Any] = {
        "used_member2_snapshot": used_snapshot,
        "snapshot_path": str(snap_path),
        "total_examples": len(train_examples) + len(test_examples),
        "train_examples": len(train_examples),
        "test_examples": len(test_examples),
        "train_ideas": len(train_ids),
        "test_ideas": len(test_ids),
        "dimensions_covered": sorted(dim_counts.keys()),
        "score_levels_covered": sorted(level_counts.keys()),
        "dimension_counts": dict(dim_counts),
        "level_counts": {str(k): v for k, v in sorted(level_counts.items())},
        "eval_excluded_count": len(raw_cards) - len(filtered_cards),
    }
    (out_dir / "dataset_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build M10t chat JSONL training/test dataset.")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument(
        "--use-mock", action="store_true", help="Draft labels via MockHostedModelClient."
    )
    args = parser.parse_args(argv)

    cfg = load_finetune_config(args.config)
    from jobs.finetune.config import HttpHostedModelClient

    client: HostedModelClient = (
        MockHostedModelClient() if args.use_mock else HttpHostedModelClient()
    )
    manifest = asyncio.run(
        build_finetune_dataset(
            cfg=cfg,
            hosted_client=client,
            snapshot_path=args.snapshot,
            output_dir=args.output_dir,
        )
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
