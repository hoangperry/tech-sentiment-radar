"""Hacker News Algolia collector with exact-match query hygiene."""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import urlencode

from radar.collectors.http import fetch_json
from radar.models import (
    TONE_TO_SENTIMENT,
    CommentQuote,
    EntityVolumePoint,
    RawSignal,
)

ALGOLIA_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
ALGOLIA_SEARCH_BY_DATE_URL = "https://hn.algolia.com/api/v1/search_by_date"

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

_NEG_CUES = (
    "refus", "block", "censor", "guardrail", "ban", "recall", "worse",
    "broken", "regress", "slop", "delete", "moat", "annoying", "terrible",
    "switch away", "cancel", "over-refusal", "flagged",
)
_POS_CUES = (
    "great", "amazing", "faster", "love", "awesome", "lightning fast",
    "saved us", "capable", "impressive", "smooth", "migrated", "solid",
    "switched to", "works well", "best",
)


def compute_four_week_windows(
    now_utc: datetime,
) -> list[tuple[str, datetime, datetime, float]]:
    """Compute 4 rolling/monthly windows (W1..W4) with exact elapsed days for W4*."""
    now = now_utc.astimezone(timezone.utc)
    if now.day >= 22:
        w1_start = datetime(now.year, now.month, 1, 0, 0, 0, tzinfo=timezone.utc)
        w2_start = w1_start + timedelta(days=7)
        w3_start = w2_start + timedelta(days=7)
        w4_start = w3_start + timedelta(days=7)
        w4_end = now
    else:
        # Align W4 to the start of the current ISO week (Monday 00:00 UTC);
        # if fewer than 6 hours have elapsed in the current week, use 7-day rolling W4.
        monday = datetime(now.year, now.month, now.day, 0, 0, 0, tzinfo=timezone.utc) - timedelta(
            days=now.weekday()
        )
        if (now - monday).total_seconds() < 6 * 3600:
            w4_start = now - timedelta(days=7)
        else:
            w4_start = monday
        w3_start = w4_start - timedelta(days=7)
        w2_start = w3_start - timedelta(days=7)
        w1_start = w2_start - timedelta(days=7)
        w4_end = now

    bounds = [
        ("W1", w1_start, w2_start),
        ("W2", w2_start, w3_start),
        ("W3", w3_start, w4_start),
        ("W4", w4_start, w4_end),
    ]
    result: list[tuple[str, datetime, datetime, float]] = []
    for label, start, end in bounds:
        elapsed = max(0.01, round((end - start).total_seconds() / 86400.0, 2))
        result.append((label, start, end, elapsed))
    return result


def build_exact_match_params(
    entity: str,
    start_ts: int,
    end_ts: int,
    *,
    hits_per_page: int = 0,
) -> dict[str, str]:
    """Build Algolia query parameters enforcing exact-match comment hygiene."""
    cleaned = entity.strip().strip('"')
    return {
        "query": f'"{cleaned}"',
        "tags": "comment",
        "typoTolerance": "false",
        "restrictSearchableAttributes": "comment_text",
        "numericFilters": f"created_at_i>={int(start_ts)},created_at_i<{int(end_ts)}",
        "hitsPerPage": str(int(hits_per_page)),
    }


def build_exact_match_url(
    entity: str,
    start_ts: int,
    end_ts: int,
    *,
    hits_per_page: int = 0,
) -> str:
    params = build_exact_match_params(
        entity,
        start_ts,
        end_ts,
        hits_per_page=hits_per_page,
    )
    return f"{ALGOLIA_SEARCH_BY_DATE_URL}?{urlencode(params)}"


def collect_entity_volumes(
    tracked_entities: dict[str, list[str]],
    now_utc: datetime,
    *,
    timeout: float = 15.0,
    fetcher: Callable[..., Any] = fetch_json,
) -> tuple[list[EntityVolumePoint], list[tuple[str, datetime, datetime, float]], list[str]]:
    """Collect exact-match weekly HN comment counts for all tracked entities."""
    windows = compute_four_week_windows(now_utc)
    points: list[EntityVolumePoint] = []
    warnings: list[str] = []

    for group_name, entities in tracked_entities.items():
        for entity in entities:
            for label, start_dt, end_dt, elapsed in windows:
                url = build_exact_match_url(
                    entity,
                    int(start_dt.timestamp()),
                    int(end_dt.timestamp()),
                    hits_per_page=0,
                )
                try:
                    data = fetcher(url, timeout=timeout)
                    count = int(data.get("nbHits", 0))
                    points.append(
                        EntityVolumePoint(
                            entity=entity,
                            group_name=group_name,
                            window_label=label,
                            window_start=start_dt.strftime("%Y-%m-%d"),
                            window_end=end_dt.strftime("%Y-%m-%d"),
                            elapsed_days=elapsed,
                            comment_count=count,
                        )
                    )
                except Exception as exc:  # noqa: BLE001
                    warnings.append(
                        f"HN volume query failed for {entity} ({label}): {type(exc).__name__}: {exc}"
                    )

    return points, windows, warnings


def parse_hn_story_hit(hit: dict[str, Any]) -> RawSignal | None:
    """Convert one Algolia story hit into a RawSignal."""
    object_id = str(hit.get("objectID") or "").strip()
    title = html.unescape(str(hit.get("title") or "")).strip()
    if not object_id or not title:
        return None
    hn_url = f"https://news.ycombinator.com/item?id={object_id}"
    story_url = str(hit.get("url") or "").strip() or hn_url
    points = int(hit.get("points") or 0)
    num_comments = int(hit.get("num_comments") or 0)
    created_at = str(hit.get("created_at") or "")
    pub_date = created_at[:10] if len(created_at) >= 10 else ""

    source = "HN Story"
    low_title = title.lower()
    if low_title.startswith("ask hn"):
        source = "HN Ask"
    elif low_title.startswith("show hn"):
        source = "Show HN"

    return RawSignal(
        title=title,
        url=story_url,
        source=f"{source} · HN {object_id}",
        published_at=pub_date,
        metric_text=f"{points:,} pts · {num_comments:,} cmts",
        metric_value=float(points),
        summary=html.unescape(_TAG_RE.sub(" ", str(hit.get("story_text") or ""))).strip()[:280],
        extra={
            "hn_id": object_id,
            "hn_url": hn_url,
            "points": points,
            "num_comments": num_comments,
            "author": str(hit.get("author") or ""),
            "origin": "hn",
        },
    )


def collect_top_stories(
    now_utc: datetime,
    *,
    lookback_days: int = 28,
    min_points: int = 120,
    max_stories: int = 80,
    timeout: float = 15.0,
    fetcher: Callable[..., Any] = fetch_json,
) -> tuple[list[RawSignal], list[str]]:
    """Collect top HN stories across all 4 radar niches within the bounded window."""
    end_dt = now_utc.astimezone(timezone.utc)
    start_dt = end_dt - timedelta(days=lookback_days)
    start_ts = int(start_dt.timestamp())
    end_ts = int(end_dt.timestamp())

    queries: list[tuple[str, int, int]] = [
        ("", max(min_points, 250), 40),
        ("Claude Code", min_points, 12),
        ("OpenCode", max(80, min_points - 30), 12),
        ("Codex", min_points, 12),
        ("llama.cpp", max(80, min_points - 30), 12),
        ("DeepSeek", min_points, 12),
        ("Mistral", min_points, 12),
        ("Qwen", max(80, min_points - 30), 12),
        ("MLX", max(80, min_points - 30), 12),
        ("Anthropic", min_points, 12),
        ("Gemini", min_points, 12),
        ("security", min_points, 15),
        ("post-quantum", max(80, min_points - 30), 10),
        ("vulnerability", max(80, min_points - 30), 12),
    ]

    seen_ids: set[str] = set()
    signals: list[RawSignal] = []
    warnings: list[str] = []

    for q, pts_floor, per_page in queries:
        params = {
            "query": q,
            "tags": "story",
            "numericFilters": f"created_at_i>={start_ts},created_at_i<{end_ts},points>={pts_floor}",
            "hitsPerPage": str(per_page),
        }
        url = f"{ALGOLIA_SEARCH_URL}?{urlencode(params)}"
        try:
            data = fetcher(url, timeout=timeout)
            for hit in data.get("hits", []):
                oid = str(hit.get("objectID") or "")
                if not oid or oid in seen_ids:
                    continue
                sig = parse_hn_story_hit(hit)
                if sig is not None:
                    seen_ids.add(oid)
                    signals.append(sig)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"HN story query ({q or 'top'}) failed: {type(exc).__name__}: {exc}")

    signals.sort(key=lambda s: (s.metric_value, s.published_at), reverse=True)
    return signals[:max_stories], warnings


def _clean_comment_text(
    raw_html: str,
    max_len: int = 210,
    *,
    match_phrase: str | None = None,
) -> str:
    text = raw_html.replace("<p>", " ").replace("</p>", " ")
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    text = _WS_RE.sub(" ", text).strip()
    if len(text) <= max_len:
        return text

    phrase = (match_phrase or "").strip().strip('"')
    idx = text.lower().find(phrase.lower()) if phrase else -1

    if idx > 120:
        inner_budget = max(40, max_len - 2)
        center = idx + len(phrase) // 2
        start = max(0, center - inner_budget // 2)
        end = start + inner_budget
        if end >= len(text):
            end = len(text)
            start = max(0, end - (max_len - 1))

        # Snap start forward to a word boundary without skipping past the matched phrase
        if start > 0 and text[start - 1] != " ":
            next_sp = text.find(" ", start, idx)
            if next_sp != -1:
                start = next_sp + 1

        # Snap end backward to a word boundary without cutting the matched phrase
        if end < len(text) and text[end] != " ":
            prev_sp = text.rfind(" ", idx + len(phrase), end)
            if prev_sp != -1:
                end = prev_sp

        snippet = text[start:end].strip()
        prefix = "\u2026" if start > 0 else ""
        suffix = "\u2026" if end < len(text) else ""
        if prefix:
            snippet = snippet.lstrip(".,;:- \u2026")
        if suffix:
            snippet = snippet.rstrip(".,;:- \u2026")
        return f"{prefix}{snippet}{suffix}"

    cut = text[: max_len - 1].rsplit(" ", 1)[0].rstrip(".,;:- \u2026")
    if not cut:
        cut = text[: max_len - 1].rstrip(".,;:- \u2026")
    return f"{cut}\u2026"


def _infer_comment_tone(entity: str, text: str) -> tuple[str, str]:
    low = text.lower()
    neg_hits = sum(1 for c in _NEG_CUES if c in low)
    pos_hits = sum(1 for c in _POS_CUES if c in low)
    if neg_hits > pos_hits:
        return "neg", f"{entity} · Phản biện"
    if pos_hits > neg_hits:
        return "pos", f"{entity} · Tích cực"
    return "info", f"{entity} · Ghi nhận"


def collect_verbatim_comments(
    tracked_entities: dict[str, list[str]],
    now_utc: datetime,
    *,
    lookback_days: int = 4,
    max_quotes: int = 8,
    timeout: float = 15.0,
    fetcher: Callable[..., Any] = fetch_json,
) -> tuple[list[CommentQuote], list[str]]:
    """Sample recent verbatim HN comments via exact-match search with direct permalinks."""
    end_dt = now_utc.astimezone(timezone.utc)
    start_dt = end_dt - timedelta(days=max(1, lookback_days))
    start_ts = int(start_dt.timestamp())
    end_ts = int(end_dt.timestamp())

    # Round-robin across labs, agents, local so quotes represent all tracked ecosystems
    candidate_entities: list[str] = []
    groups = [
        tracked_entities.get("labs", []),
        tracked_entities.get("agents", []),
        tracked_entities.get("local", []),
    ]
    max_len = max((len(g) for g in groups), default=0)
    for idx in range(max_len):
        for g in groups:
            if idx < len(g) and g[idx] not in candidate_entities:
                candidate_entities.append(g[idx])

    quotes: list[CommentQuote] = []
    seen_ids: set[str] = set()
    warnings: list[str] = []

    for entity in candidate_entities:
        if len(quotes) >= max_quotes:
            break
        url = build_exact_match_url(entity, start_ts, end_ts, hits_per_page=10)
        try:
            data = fetcher(url, timeout=timeout)
            for hit in data.get("hits", []):
                item_id = str(hit.get("objectID") or "").strip()
                if not item_id or item_id in seen_ids:
                    continue
                cleaned = _clean_comment_text(
                    str(hit.get("comment_text") or ""),
                    match_phrase=entity,
                )
                if len(cleaned) < 55:
                    continue
                tone, tag = _infer_comment_tone(entity, cleaned)
                created = str(hit.get("created_at") or "")[:10]
                author = str(hit.get("author") or "hn_user")
                story_title = html.unescape(str(hit.get("story_title") or "")).strip()
                quotes.append(
                    CommentQuote(
                        item_id=item_id,
                        entity=entity,
                        author=author,
                        created_at=created,
                        text=f'"{cleaned}"',
                        url=f"https://news.ycombinator.com/item?id={item_id}",
                        tone=tone,
                        tag=tag,
                        story_title=story_title,
                        sentiment=TONE_TO_SENTIMENT.get(tone, "neutral"),
                    )
                )
                seen_ids.add(item_id)
                break
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"HN quote query failed for {entity}: {type(exc).__name__}: {exc}")

    return quotes[:max_quotes], warnings
