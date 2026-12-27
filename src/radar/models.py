"""Core dataclasses and domain constants for Tech & Sentiment Radar."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

PROFILES: tuple[str, ...] = (
    "Policy & Trust",
    "Engine / OSS",
    "Research",
    "Security Advisory",
)

NICHES: tuple[str, ...] = ("agents", "local", "labs", "security")

COMMENT_SENTIMENTS: tuple[str, ...] = ("positive", "negative", "neutral")

TONE_TO_SENTIMENT: dict[str, str] = {
    "pos": "positive",
    "neg": "negative",
    "info": "neutral",
    "warn": "neutral",
}

SENTIMENT_TO_TONE: dict[str, str] = {
    "positive": "pos",
    "negative": "neg",
    "neutral": "info",
}

SENTIMENT_LABELS_VI: dict[str, str] = {
    "positive": "Tích cực",
    "negative": "Phản biện",
    "neutral": "Ghi nhận",
}


@dataclass(slots=True)
class RawSignal:
    """Normalized signal candidate emitted by any upstream collector."""

    title: str
    url: str
    source: str
    published_at: str  # ISO-8601 date YYYY-MM-DD or timestamp
    metric_text: str
    metric_value: float
    summary: str = ""
    niche_hint: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ScoredSignal:
    """Horizon-scored signal ready for SQLite persistence and rendering."""

    title: str
    url: str
    canonical_url: str
    source: str
    niche: str
    niche_label: str
    profile: str
    score: float
    score_breakdown: dict[str, float]
    published_at: str
    date_label: str
    metric_text: str
    metric_value: float
    fact: str
    takeaway: str
    status_badge: str = "NEW"  # NEW | SEEN | RISING
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EntityVolumePoint:
    """Exact-match HN comment volume for one entity in one weekly window."""

    entity: str
    group_name: str  # labs | agents | local
    window_label: str  # W1 | W2 | W3 | W4
    window_start: str
    window_end: str
    elapsed_days: float
    comment_count: int


@dataclass(slots=True)
class LabSentimentPoint:
    """Monthly net sentiment score for an AI lab from hn-lab-sentiment."""

    lab: str
    month: str  # YYYY-MM
    net_score: int
    source_updated: str = ""


@dataclass(slots=True)
class ModelDecayPoint:
    """Model sentiment row from hn-lab-sentiment (post-launch decay or 45d window)."""

    model: str
    window_type: str  # post_launch_decay | launch_45d
    release_date: str
    launch_net: int | None
    latest_net: int
    delta_net: int | None
    ratings: int
    neg_pct: int | None = None
    pos_pct: int | None = None
    source_updated: str = ""


@dataclass(slots=True)
class CommentQuote:
    """Verbatim HN comment sample with direct permalink."""

    item_id: str
    entity: str
    author: str
    created_at: str  # YYYY-MM-DD
    text: str
    url: str
    tone: str  # pos | neg | info | warn
    tag: str
    story_title: str = ""
    sentiment: str = ""  # positive | negative | neutral
    note_vi: str = ""


@dataclass(slots=True)
class CollectionBundle:
    """Aggregated payload produced by all collectors for a single run."""

    run_date: str
    collected_at_utc: str
    window_start: str
    window_end: str
    w4_elapsed_days: float
    signals: list[RawSignal] = field(default_factory=list)
    entity_volumes: list[EntityVolumePoint] = field(default_factory=list)
    lab_sentiments: list[LabSentimentPoint] = field(default_factory=list)
    model_decays: list[ModelDecayPoint] = field(default_factory=list)
    comments: list[CommentQuote] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_status: dict[str, str] = field(default_factory=dict)
