"""Fixture IdeaCard dataset and mock M6/M13 clients for offline testing."""

from __future__ import annotations

from typing import Any

from shared.schemas import IdeaCard, TraceRecord


def default_fixture_cards() -> list[IdeaCard]:
    """Return a deterministic fixture dataset spanning rising, saturated, and single niches."""
    return [
        # Rising niche: CSV export / invoice reconciliation (pain signals, 0 launches)
        IdeaCard(
            id="card_csv_1",
            name="ExportPainHN",
            summary="Manual CSV exports fail on large clinic invoices",
            problem="Manual CSV export breaks formatting and takes 20 minutes",
            customer="Clinic ops teams",
            niche_tags=["csv-export", "healthcare-ops"],
            stage="unknown",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=2001",
            published_at="2026-08-05",
            fetched_at="2026-11-10",
            text="Manual CSV export fails on large clinic billing invoices every week.",
        ),
        IdeaCard(
            id="card_csv_2",
            name="ExportScriptGH",
            summary="Fragile bash scripts for clinic CSV invoice exports",
            problem="Missing schema validation causes manual CSV export errors",
            customer="Clinic admins",
            niche_tags=["csv-export", "healthcare-ops"],
            stage="unknown",
            source="github",
            url="https://github.com/example/csv/issues/1",
            published_at="2026-09-12",
            fetched_at="2026-11-10",
            text="Clinic admins struggle with broken manual CSV export scripts and billing bugs.",
        ),
        IdeaCard(
            id="card_csv_3",
            name="ClinicCsvThread",
            summary="Need reliable automated CSV export for clinic invoices",
            problem="Slow manual CSV export workaround wastes staff hours",
            customer="Clinic finance",
            niche_tags=["csv-export", "healthcare-ops"],
            stage="unknown",
            source="reddit",
            url="https://reddit.com/r/ops/comments/csv1",
            published_at="2026-10-04",
            fetched_at="2026-11-10",
            text="Looking for automated CSV export tool; manual CSV export is slow and painful.",
        ),
        IdeaCard(
            id="card_csv_4",
            name="ClinicExportAsk",
            summary="Recurring complaint on manual CSV invoice reconciliation",
            problem="Broken CSV exports and missing audit logs",
            customer="Small clinics",
            niche_tags=["csv-export", "healthcare-ops"],
            stage="unknown",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=2004",
            published_at="2026-10-18",
            fetched_at="2026-11-10",
            text="Clinic CSV invoice export keeps breaking; manual workaround is painful.",
        ),
        # Saturated niche: generic AI flashcard apps (5 launched/funded apps, flat across months)
        IdeaCard(
            id="card_fc_1",
            name="FlashDeckOne",
            summary="AI flashcard study app for students",
            problem="Memorizing lecture notes",
            customer="College students",
            niche_tags=["flashcards", "edtech"],
            stage="launched",
            funding_usd=500000,
            source="producthunt",
            url="https://www.producthunt.com/posts/flashdeck1",
            published_at="2026-08-10",
            fetched_at="2026-11-10",
            text="AI flashcard study deck generator for college exam prep.",
        ),
        IdeaCard(
            id="card_fc_2",
            name="FlashDeckTwo",
            summary="Spaced repetition AI flashcard generator",
            problem="Exam cramming flashcards",
            customer="Students",
            niche_tags=["flashcards", "edtech"],
            stage="seed",
            funding_usd=1200000,
            source="producthunt",
            url="https://www.producthunt.com/posts/flashdeck2",
            published_at="2026-08-22",
            fetched_at="2026-11-10",
            text="Spaced repetition AI flashcard study tool for students.",
        ),
        IdeaCard(
            id="card_fc_3",
            name="FlashDeckThree",
            summary="Smart AI flashcards from PDF slides",
            problem="Converting lecture PDFs into flashcards",
            customer="Students",
            niche_tags=["flashcards", "edtech"],
            stage="launched",
            source="producthunt",
            url="https://www.producthunt.com/posts/flashdeck3",
            published_at="2026-09-09",
            fetched_at="2026-11-10",
            text="Upload PDF lecture slides and study AI flashcard decks.",
        ),
        IdeaCard(
            id="card_fc_4",
            name="FlashDeckFour",
            summary="Collaborative AI flashcard deck builder",
            problem="Sharing study flashcards",
            customer="University students",
            niche_tags=["flashcards", "edtech"],
            stage="series_a",
            funding_usd=3000000,
            source="hackernews",
            url="https://news.ycombinator.com/item?id=3004",
            published_at="2026-10-03",
            fetched_at="2026-11-10",
            text="Collaborative AI flashcard study app with exam quiz modes.",
        ),
        IdeaCard(
            id="card_fc_5",
            name="FlashDeckFive",
            summary="Mobile AI flashcard companion",
            problem="Daily flashcard quiz practice",
            customer="Learners",
            niche_tags=["flashcards", "edtech"],
            stage="launched",
            source="producthunt",
            url="https://www.producthunt.com/posts/flashdeck5",
            published_at="2026-10-15",
            fetched_at="2026-11-10",
            text="Mobile AI flashcard study decks for daily quiz practice.",
        ),
        # Single-card niche
        IdeaCard(
            id="card_reef_1",
            name="CoralProbeCalibrator",
            summary="Ionic drift calibration utility for coral tank sensors",
            problem="Sensor probe readings drift without multi-point calibration",
            customer="Reef aquarium hobbyists",
            niche_tags=["aquarium-iot"],
            stage="unknown",
            source="reddit",
            url="https://reddit.com/r/reeftank/comments/cal1",
            published_at="2026-10-20",
            fetched_at="2026-11-10",
            text="Coral tank ionic sensor probes drift and need manual spreadsheet calibration.",
        ),
    ]


class MockM6Client:
    """Fixture-backed mock M6 client supporting empty and failure simulation."""

    def __init__(
        self,
        cards: list[IdeaCard] | None = None,
        fail_with: Exception | None = None,
    ) -> None:
        self._cards = list(cards) if cards is not None else default_fixture_cards()
        self._fail_with = fail_with
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    async def fetch_cards(
        self,
        query: str = "*",
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[IdeaCard]:
        del timeout_s
        self.calls.append((query, filters))
        if self._fail_with is not None:
            raise self._fail_with
        return list(self._cards)


class MockM13Client:
    """In-memory mock M13 trace collector."""

    def __init__(self) -> None:
        self.records: list[TraceRecord] = []

    async def trace(
        self,
        record: TraceRecord,
        *,
        timeout_s: float | None = None,
    ) -> None:
        del timeout_s
        self.records.append(TraceRecord.model_validate(record.model_dump()))
