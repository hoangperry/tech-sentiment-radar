"""Zero-dependency Hugging Face Daily Papers API collector."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from radar.collectors.http import fetch_json
from radar.models import RawSignal

HF_DAILY_PAPERS_URL = "https://huggingface.co/api/daily_papers"


def parse_hf_papers_payload(payload: Any) -> list[RawSignal]:
    """Parse JSON list returned by Hugging Face Daily Papers API."""
    if not isinstance(payload, list):
        return []

    signals: list[RawSignal] = []
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        paper = entry.get("paper") if isinstance(entry.get("paper"), dict) else entry
        paper_id = str(paper.get("id") or entry.get("id") or "").strip()
        title = str(entry.get("title") or paper.get("title") or "").strip()
        if not paper_id or not title:
            continue
        upvotes = int(paper.get("upvotes") or entry.get("upvotes") or 0)
        num_comments = int(entry.get("numComments") or 0)
        summary = str(entry.get("summary") or paper.get("summary") or "").strip()
        published_raw = str(entry.get("publishedAt") or paper.get("publishedAt") or "")
        published_at = published_raw[:10] if len(published_raw) >= 10 else ""

        signals.append(
            RawSignal(
                title=title,
                url=f"https://huggingface.co/papers/{paper_id}",
                source="HF Daily Papers",
                published_at=published_at,
                metric_text=f"{upvotes:,} upvotes",
                metric_value=float(upvotes),
                summary=" ".join(summary.split())[:320],
                extra={
                    "paper_id": paper_id,
                    "upvotes": upvotes,
                    "num_comments": num_comments,
                    "origin": "hf_papers",
                },
            )
        )

    return signals


def collect_hf_papers(
    now_utc: datetime,
    *,
    lookback_days: int = 7,
    max_papers: int = 25,
    timeout: float = 15.0,
    fetcher: Callable[..., Any] = fetch_json,
) -> tuple[list[RawSignal], list[str]]:
    """Collect recent Hugging Face Daily Papers sorted by upvotes descending."""
    now = now_utc.astimezone(timezone.utc)
    urls = [HF_DAILY_PAPERS_URL]
    for offset in range(1, max(1, lookback_days) + 1):
        day_str = (now - timedelta(days=offset)).strftime("%Y-%m-%d")
        urls.append(f"{HF_DAILY_PAPERS_URL}?date={day_str}")

    by_id: dict[str, RawSignal] = {}
    warnings: list[str] = []

    for url in urls:
        try:
            payload = fetcher(url, timeout=timeout)
            for sig in parse_hf_papers_payload(payload):
                pid = str(sig.extra.get("paper_id") or sig.url)
                prev = by_id.get(pid)
                if prev is None or sig.metric_value > prev.metric_value:
                    by_id[pid] = sig
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"HF Daily Papers fetch failed ({url}): {type(exc).__name__}: {exc}")

    items = sorted(
        by_id.values(),
        key=lambda s: (s.metric_value, int(s.extra.get("num_comments", 0)), s.published_at),
        reverse=True,
    )
    if not items and not warnings:
        warnings.append("HF Daily Papers returned 0 papers.")
    return items[:max_papers], warnings
