"""Normalization, HTML cleaning, deduplication, and IdeaCard mapping for M6i."""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from idea_validator_schemas import IdeaCard

_BLOCK_TAG_RE = re.compile(r"</?(?:p|br|div|li|ul|ol|pre|code|h[1-6])\b[^>]*>", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_SHOW_HN_RE = re.compile(r"^Show\s+HN\s*:\s*", re.IGNORECASE)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "ref",
    "fbclid",
    "gclid",
}

_NICHE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "ai-agents": ("agent", "llm", "mcp", "claude", "chatgpt", "openai", "copilot", "rag", "ai "),
    "devtools": ("cli", "sdk", "api", "compiler", "linter", "debug", "ide", "git", "rust", "python", "c++", "build", "proxy", "terminal", "developer"),
    "saas": ("saas", "b2b", "subscription", "crm", "invoice", "dashboard", "workflow", "workspace"),
    "security": ("security", "waf", "tls", "crypto", "post-quantum", "auth", "oauth", "secret", "vulnerability", "audit"),
    "productivity": ("productivity", "notes", "markdown", "journal", "calendar", "task", "email", "focus"),
    "analytics": ("analytics", "benchmark", "metrics", "monitoring", "observability", "telemetry", "tracker"),
    "marketing": ("seo", "marketing", "ads", "influencer", "outreach", "sales", "growth"),
    "education": ("book", "learn", "course", "university", "student", "wikipedia", "tutor", "study"),
    "media": ("video", "audio", "music", "photo", "image", "podcast", "radio", "midi", "game"),
    "infrastructure": ("kubernetes", "docker", "linux", "proxy", "server", "cloud", "database", "sql", "postgres", "redis"),
}


def clean_text(raw: str | None) -> str:
    """Strip HTML tags, unescape HTML entities, and collapse whitespace."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = _BLOCK_TAG_RE.sub(" ", text)
    text = _HTML_TAG_RE.sub("", text)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def normalize_url(url: str) -> str:
    """Normalize URL for deduplication while keeping meaningful query params."""
    stripped = url.strip()
    parsed = urlparse(stripped)
    scheme = parsed.scheme.lower() or "https"
    netloc = parsed.netloc.lower()
    netloc = netloc.removeprefix("www.")
    path = parsed.path.rstrip("/") or ""
    kept_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    kept_params.sort()
    query = urlencode(kept_params)
    return urlunparse((scheme, netloc, path, "", query, ""))


def compute_content_hash(name: str, summary: str) -> str:
    """Compute a stable SHA-256 hash over normalized name and summary."""
    norm_name = _WS_RE.sub(" ", _NON_ALNUM_RE.sub(" ", name.lower())).strip()
    norm_summary = _WS_RE.sub(" ", _NON_ALNUM_RE.sub(" ", summary.lower())).strip()
    payload = f"{norm_name}|{norm_summary}".encode()
    return hashlib.sha256(payload).hexdigest()


def make_card_id(url_norm: str) -> str:
    """Generate deterministic Guide-style card ID (`card_<12hex>`)."""
    digest = hashlib.sha256(url_norm.encode("utf-8")).hexdigest()[:12]
    return f"card_{digest}"


def _infer_niches(raw_topics: list[str], combined_text: str, source: str) -> list[str]:
    tags: list[str] = []
    seen: set[str] = set()
    for topic in raw_topics:
        slug = re.sub(r"[^a-z0-9-]+", "-", topic.strip().lower()).strip("-")
        if not slug or slug == "show-hn" or slug == "show_hn":
            continue
        if slug not in seen:
            seen.add(slug)
            tags.append(slug)

    lowered = f" {combined_text.lower()} "
    for niche, keywords in _NICHE_KEYWORDS.items():
        if any(kw in lowered for kw in keywords) and niche not in seen:
            seen.add(niche)
            tags.append(niche)

    if source == "github" and "open-source" not in seen:
        seen.add("open-source")
        tags.append("open-source")

    if not tags:
        tags.append("general")
    return tags[:8]


def _extract_problem_and_customer(
    name: str, summary: str, text: str, niches: list[str], source: str
) -> tuple[str, str]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 15]
    problem = sentences[0] if sentences else summary
    if len(problem) > 400:
        problem = problem[:397].rstrip() + "..."

    if any(n in niches for n in ("devtools", "infrastructure", "security", "ai-agents")):
        customer = "Developers and engineering teams"
    elif any(n in niches for n in ("marketing", "saas")):
        customer = "Founders, product, and growth teams"
    elif "education" in niches:
        customer = "Students and educators"
    elif source == "github":
        customer = "Software engineers and open-source builders"
    else:
        customer = "Early-adopter tech users and small teams"
    return problem, customer


@dataclass(frozen=True)
class NormalizedRecord:
    """Normalized IdeaCard plus deduplication and source metadata."""

    card: IdeaCard
    url_norm: str
    content_hash: str
    source_id: str
    popularity_score: int


def raw_item_to_record(raw: dict[str, Any], *, fetched_at: str | None = None) -> NormalizedRecord | None:
    """Convert a raw scout JSONL item into a validated NormalizedRecord."""
    source = str(raw.get("source") or "").strip().lower()
    url = str(raw.get("url") or "").strip()
    if not source or not url.startswith(("http://", "https://")):
        return None

    source_id = str(raw.get("source_id") or "").strip()
    raw_name = str(raw.get("name") or raw.get("title") or "").strip()
    name = clean_text(_SHOW_HN_RE.sub("", raw_name))
    if not name:
        return None

    raw_summary = str(raw.get("summary") or "").strip()
    raw_text = str(raw.get("text") or "").strip()
    cleaned_body = clean_text(raw_text)
    cleaned_summary = clean_text(raw_summary)

    if not cleaned_summary:
        # Derive a crisp one-line summary from body or name
        candidate = clean_text(_SHOW_HN_RE.sub("", cleaned_body))
        cleaned_summary = candidate[:220].rstrip() if candidate else name
    if not cleaned_body:
        cleaned_body = f"{name}: {cleaned_summary}"
    elif name.lower() not in cleaned_body[:120].lower():
        cleaned_body = f"{name} — {cleaned_summary}. {cleaned_body}".strip()

    raw_topics: list[str] = []
    if isinstance(raw.get("topics"), list):
        raw_topics = [str(t) for t in raw["topics"] if t]
    elif raw.get("tag"):
        raw_topics = [str(raw["tag"])]

    niches = _infer_niches(raw_topics, f"{name} {cleaned_summary} {cleaned_body}", source)
    problem, customer = _extract_problem_and_customer(
        name, cleaned_summary, cleaned_body, niches, source
    )

    popularity = int(raw.get("stars") or raw.get("votes") or raw.get("points") or 0)
    if source == "github":
        stage = "open_source"
    elif popularity >= 50:
        stage = "traction"
    else:
        stage = "launched"

    published_at = str(raw.get("published_at") or "").strip()[:10]
    if not published_at:
        published_at = datetime.now(UTC).date().isoformat()
    resolved_fetched_at = fetched_at or datetime.now(UTC).date().isoformat()

    url_norm = normalize_url(url)
    content_hash = compute_content_hash(name, cleaned_summary)
    card_id = make_card_id(url_norm)

    card = IdeaCard(
        id=card_id,
        name=name[:200],
        summary=cleaned_summary[:500],
        problem=problem,
        customer=customer,
        niche_tags=niches,
        stage=stage,
        funding_usd=raw.get("funding_usd"),
        source=source,
        url=url,
        published_at=published_at,
        fetched_at=resolved_fetched_at,
        text=cleaned_body,
    )
    return NormalizedRecord(
        card=card,
        url_norm=url_norm,
        content_hash=content_hash,
        source_id=source_id or card_id,
        popularity_score=popularity,
    )


def deduplicate_records(records: list[NormalizedRecord]) -> tuple[list[NormalizedRecord], int]:
    """Deduplicate records in-batch by url_norm and content_hash. Returns (unique, dropped)."""
    unique: list[NormalizedRecord] = []
    seen_urls: set[str] = set()
    seen_hashes: set[str] = set()
    dropped = 0
    for rec in records:
        if rec.url_norm in seen_urls or rec.content_hash in seen_hashes:
            dropped += 1
            continue
        seen_urls.add(rec.url_norm)
        seen_hashes.add(rec.content_hash)
        unique.append(rec)
    return unique, dropped
