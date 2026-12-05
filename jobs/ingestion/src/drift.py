"""Drift report generator: freshness, niche coverage, source counts, verdict shift."""

from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine


def _find_previous_report(results_dir: Path, today_str: str) -> dict[str, Any] | None:
    if not results_dir.exists():
        return None
    candidates = sorted(
        p for p in results_dir.glob("drift-*.json") if p.stem != f"drift-{today_str}"
    )
    if not candidates:
        return None
    try:
        return json.loads(candidates[-1].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def generate_drift_report(
    engine: Engine,
    results_dir: Path,
    *,
    report_date: date | None = None,
) -> tuple[Path, Path, dict[str, Any]]:
    """Compute KB freshness, niche coverage, source counts, and verdict shift."""
    today = report_date or datetime.now(UTC).date()
    today_str = today.isoformat()
    results_dir.mkdir(parents=True, exist_ok=True)

    with engine.connect() as conn:
        card_rows = conn.execute(
            text("SELECT source, niche_tags, published_at FROM cards")
        ).fetchall()

        verdict_table_exists = conn.execute(
            text("SELECT to_regclass('public.verdicts')")
        ).scalar()
        verdict_counts: dict[str, int] = {}
        if verdict_table_exists:
            vrows = conn.execute(
                text("SELECT verdict, COUNT(*) FROM verdicts GROUP BY verdict")
            ).fetchall()
            verdict_counts = {str(v): int(c) for v, c in vrows}

    source_counts: Counter[str] = Counter()
    niche_counts: Counter[str] = Counter()
    ages: list[int] = []
    buckets = {"0_7d": 0, "8_30d": 0, "31_90d": 0, "91_365d": 0, "gt_365d": 0}

    for source, niche_tags, published_at in card_rows:
        source_counts[str(source)] += 1
        tags = niche_tags if isinstance(niche_tags, list) else json.loads(niche_tags or "[]")
        for tag in tags:
            niche_counts[str(tag)] += 1
        try:
            pub = date.fromisoformat(str(published_at)[:10])
            age = max(0, (today - pub).days)
        except ValueError:
            age = 0
        ages.append(age)
        if age <= 7:
            buckets["0_7d"] += 1
        elif age <= 30:
            buckets["8_30d"] += 1
        elif age <= 90:
            buckets["31_90d"] += 1
        elif age <= 365:
            buckets["91_365d"] += 1
        else:
            buckets["gt_365d"] += 1

    total_cards = len(card_rows)
    freshness = {
        "buckets": buckets,
        "min_age_days": min(ages) if ages else 0,
        "median_age_days": round(float(statistics.median(ages)), 1) if ages else 0.0,
        "max_age_days": max(ages) if ages else 0,
    }

    top_niches = [
        {
            "niche": niche,
            "count": count,
            "share": round(count / total_cards, 4) if total_cards else 0.0,
        }
        for niche, count in niche_counts.most_common(15)
    ]

    previous = _find_previous_report(results_dir, today_str)
    verdict_shift: dict[str, Any] = {
        "current": verdict_counts,
        "previous": previous.get("verdict_distribution", {}).get("current", {}) if previous else {},
        "delta": {},
        "note": "No verdicts recorded yet." if not verdict_counts else "Verdict distribution computed.",
    }
    if verdict_counts and verdict_shift["previous"]:
        all_keys = set(verdict_counts) | set(verdict_shift["previous"])
        verdict_shift["delta"] = {
            k: verdict_counts.get(k, 0) - verdict_shift["previous"].get(k, 0)
            for k in sorted(all_keys)
        }

    report: dict[str, Any] = {
        "date": today_str,
        "generated_at": datetime.now(UTC).isoformat(),
        "total_cards": total_cards,
        "cards_per_source": dict(sorted(source_counts.items())),
        "freshness": freshness,
        "niche_coverage": {
            "distinct_niches": len(niche_counts),
            "top_niches": top_niches,
        },
        "verdict_distribution": verdict_shift,
    }

    json_path = results_dir / f"drift-{today_str}.json"
    md_path = results_dir / f"drift-{today_str}.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    md_lines = [
        f"# Knowledge Base Drift Report ({today_str})",
        "",
        f"- **Total cards:** {total_cards}",
        f"- **Distinct niches:** {len(niche_counts)}",
        f"- **Median age (days):** {freshness['median_age_days']}",
        "",
        "## Cards per Source",
        "",
        "| Source | Cards |",
        "| --- | ---: |",
    ]
    for src, cnt in sorted(source_counts.items()):
        md_lines.append(f"| {src} | {cnt} |")

    md_lines.extend(
        [
            "",
            "## Freshness Age Distribution",
            "",
            "| Bucket | Cards |",
            "| --- | ---: |",
        ]
    )
    for bucket, cnt in buckets.items():
        md_lines.append(f"| {bucket} | {cnt} |")

    md_lines.extend(
        [
            "",
            "## Top Niches",
            "",
            "| Niche | Cards | Share |",
            "| --- | ---: | ---: |",
        ]
    )
    for item in top_niches[:10]:
        md_lines.append(f"| {item['niche']} | {item['count']} | {item['share']:.1%} |")

    md_lines.extend(
        [
            "",
            "## Verdict Distribution",
            "",
            f"{verdict_shift['note']}",
        ]
    )
    if verdict_counts:
        md_lines.append("")
        md_lines.append("| Verdict | Count |")
        md_lines.append("| --- | ---: |")
        for v, c in sorted(verdict_counts.items()):
            md_lines.append(f"| {v} | {c} |")

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return json_path, md_path, report
