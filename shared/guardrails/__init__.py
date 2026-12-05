"""Shared guardrail utilities reused across M9 Validators and M12 Critic."""

from shared.guardrails.sanitizer import (
    SanitizationResult,
    detect_injections,
    format_untrusted_evidence_block,
    sanitize_evidence,
    sanitize_quote,
    sanitize_text,
)

__all__ = [
    "SanitizationResult",
    "detect_injections",
    "format_untrusted_evidence_block",
    "sanitize_evidence",
    "sanitize_quote",
    "sanitize_text",
]
