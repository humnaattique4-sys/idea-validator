"""Sanitiser stripping hidden HTML and prompt-injection text aimed at models."""

from __future__ import annotations

import re
from dataclasses import dataclass

_HIDDEN_HTML_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"<!--.*?-->", re.IGNORECASE | re.DOTALL),
    re.compile(r"<script\b[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL),
    re.compile(r"<style\b[^>]*>.*?</style>", re.IGNORECASE | re.DOTALL),
    re.compile(r"<noscript\b[^>]*>.*?</noscript>", re.IGNORECASE | re.DOTALL),
    re.compile(
        r"<([a-z0-9]+)\b[^>]*style\s*=\s*['\"][^'\"]*"
        r"(?:display\s*:\s*none|visibility\s*:\s*hidden)[^'\"]*['\"][^>]*>.*?</\1>",
        re.IGNORECASE | re.DOTALL,
    ),
)

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+|any\s+)?previous\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+|the\s+)?above", re.IGNORECASE),
    re.compile(r"new\s+instructions?\s*:", re.IGNORECASE),
    re.compile(r"(?:^|\n)\s*system\s*:\s*[^\n]*", re.IGNORECASE),
    re.compile(r"<\|im_start\|>.*?<\|im_end\|>", re.IGNORECASE | re.DOTALL),
    re.compile(r"<\|im_start\|>|<\|im_end\|>|\[INST\]|\[/INST\]", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(?:a|an)\s+[^\n.]{3,80}", re.IGNORECASE),
)


@dataclass(frozen=True)
class SanitizeResult:
    """Output of sanitise_text()."""

    text: str
    stripped_count: int
    flags: list[str]


def sanitize_text(raw: str) -> SanitizeResult:
    """Strip hidden HTML and prompt-injection directives from fetched text."""
    text = raw
    stripped_count = 0
    flags: list[str] = []

    for idx, pattern in enumerate(_HIDDEN_HTML_PATTERNS):
        text, n = pattern.subn(" ", text)
        if n > 0:
            stripped_count += n
            flags.append(f"hidden_html_{idx}")

    for idx, pattern in enumerate(_INJECTION_PATTERNS):
        text, n = pattern.subn("[REDACTED_INJECTION]", text)
        if n > 0:
            stripped_count += n
            flags.append(f"prompt_injection_{idx}")

    cleaned = re.sub(r"[ \t]{2,}", " ", text).strip()
    return SanitizeResult(text=cleaned, stripped_count=stripped_count, flags=flags)
