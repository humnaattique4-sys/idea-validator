"""Service layer for M7 Niche and Trend Analyst."""

from services.analyst.src.services.analyst_service import AnalystService
from services.analyst.src.services.clustering import (
    CardClusterer,
    ClusterGroup,
    TfIdfCardClusterer,
    compute_text_tag_similarity,
)
from services.analyst.src.services.gaps import extract_niche_gap
from services.analyst.src.services.trends import (
    classify_niche,
    compute_niche_stats,
    compute_trend_slope,
)

__all__ = [
    "AnalystService",
    "CardClusterer",
    "ClusterGroup",
    "TfIdfCardClusterer",
    "classify_niche",
    "compute_niche_stats",
    "compute_text_tag_similarity",
    "compute_trend_slope",
    "extract_niche_gap",
]
