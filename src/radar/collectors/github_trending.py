"""Zero-dependency GitHub Trending HTML parser + optional REST API enrichment."""

from __future__ import annotations

import html
import os
import re
from typing import Any, Callable

from radar.collectors.http import fetch_json, fetch_text
from radar.models import RawSignal

GITHUB_TRENDING_URL = "https://github.com/trending"

_ARTICLE_RE = re.compile(r'<article[^>]*class="[^"]*Box-row[^"]*"[^>]*>(.*?)</article>', re.S | re.I)
_REPO_HREF_RE = re.compile(r'<h2[^>]*>.*?<a[^>]*href="/([^/"\s]+/[^/"\s]+)"', re.S | re.I)
_DESC_RE = re.compile(r'<p(?:\s+[^>]*)?>(.*?)</p>', re.S | re.I)
_LANG_RE = re.compile(r'itemprop="programmingLanguage"[^>]*>(.*?)<', re.S | re.I)
_STARS_TOTAL_RE = re.compile(r'href="/[^"]+/stargazers"[^>]*>.*?([\d,]+)\s*</a>', re.S | re.I)
_FORKS_RE = re.compile(r'href="/[^"]+/forks"[^>]*>.*?([\d,]+)\s*</a>', re.S | re.I)
_PERIOD_STARS_RE = re.compile(r'([\d,]+)\s+stars\s+(today|this week|this month)', re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

_PERIOD_VI = {
    "daily": "ngày",
    "weekly": "tuần",
    "monthly": "tháng",
    "today": "ngày",
    "this week": "tuần",
    "this month": "tháng",
}


def _clean(text: str) -> str:
    return _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", text))).strip()


def _truncate_words(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    cut = text[: max_len - 1].rsplit(" ", 1)[0].rstrip(".,;:- ")
    return f"{cut}…" if cut else text[:max_len]


def _parse_int(raw: str | None) -> int:
    if not raw:
        return 0
    digits = re.sub(r"[^\d]", "", raw)
    return int(digits) if digits else 0


def parse_github_trending_html(
    html_text: str,
    *,
    since: str = "monthly",
    run_date: str = "",
    max_repos: int = 25,
) -> list[RawSignal]:
    """Parse GitHub Trending HTML into normalized RawSignal items."""
    signals: list[RawSignal] = []
    for block in _ARTICLE_RE.findall(html_text):
        m_repo = _REPO_HREF_RE.search(block)
        if not m_repo:
            continue
        repo = m_repo.group(1).strip()
        url = f"https://github.com/{repo}"

        m_desc = _DESC_RE.search(block)
        description = _clean(m_desc.group(1)) if m_desc else ""

        m_lang = _LANG_RE.search(block)
        language = _clean(m_lang.group(1)) if m_lang else ""

        m_total = _STARS_TOTAL_RE.search(block)
        total_stars = _parse_int(m_total.group(1)) if m_total else 0

        m_forks = _FORKS_RE.search(block)
        forks = _parse_int(m_forks.group(1)) if m_forks else 0

        m_period = _PERIOD_STARS_RE.search(block)
        stars_period = _parse_int(m_period.group(1)) if m_period else 0
        period_raw = m_period.group(2).lower() if m_period else since
        period_vi = _PERIOD_VI.get(period_raw, _PERIOD_VI.get(since, "tháng"))

        metric_val = float(stars_period if stars_period > 0 else total_stars)
        if stars_period > 0:
            metric_text = f"+{stars_period:,} stars / {period_vi}"
        else:
            metric_text = f"{total_stars:,} stars"

        title = f"{repo} — {_truncate_words(description, 92)}" if description else repo
        source_label = f"GitHub Trending {since.capitalize()}"

        signals.append(
            RawSignal(
                title=title,
                url=url,
                source=source_label,
                published_at=run_date,
                metric_text=metric_text,
                metric_value=metric_val,
                summary=description,
                extra={
                    "repo": repo,
                    "language": language,
                    "total_stars": total_stars,
                    "forks": forks,
                    "stars_in_period": stars_period,
                    "since": since,
                    "origin": "github_trending",
                },
            )
        )
        if len(signals) >= max_repos:
            break

    return signals


def enrich_repo_metadata(
    signal: RawSignal,
    *,
    timeout: float = 10.0,
    fetcher: Callable[..., Any] = fetch_json,
) -> RawSignal:
    """Optionally enrich a GitHub repo via REST API with graceful fallback."""
    repo = str(signal.extra.get("repo") or "").strip()
    if not repo or "/" not in repo:
        return signal
    headers: dict[str, str] = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        data = fetcher(f"https://api.github.com/repos/{repo}", timeout=timeout, headers=headers)
        if isinstance(data, dict) and "stargazers_count" in data:
            signal.extra["total_stars"] = int(data.get("stargazers_count") or signal.extra.get("total_stars", 0))
            signal.extra["forks"] = int(data.get("forks_count") or signal.extra.get("forks", 0))
            if data.get("created_at"):
                signal.extra["created_at"] = str(data["created_at"])[:10]
    except Exception:  # noqa: BLE001
        pass
    return signal


def collect_github_trending(
    *,
    since: str = "monthly",
    run_date: str = "",
    max_repos: int = 25,
    enrich_via_api: bool = False,
    timeout: float = 15.0,
    text_fetcher: Callable[..., str] = fetch_text,
    json_fetcher: Callable[..., Any] = fetch_json,
) -> tuple[list[RawSignal], list[str]]:
    """Fetch and parse GitHub Trending for daily|weekly|monthly."""
    if since not in {"daily", "weekly", "monthly"}:
        since = "monthly"
    url = f"{GITHUB_TRENDING_URL}?since={since}"
    warnings: list[str] = []
    try:
        html_text = text_fetcher(url, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"GitHub Trending ({since}) fetch failed: {type(exc).__name__}: {exc}")
        return [], warnings

    signals = parse_github_trending_html(
        html_text,
        since=since,
        run_date=run_date,
        max_repos=max_repos,
    )
    if not signals:
        warnings.append(f"GitHub Trending ({since}) returned 0 parsed repositories.")
        return [], warnings

    if enrich_via_api:
        for sig in signals[:10]:
            enrich_repo_metadata(sig, timeout=min(timeout, 8.0), fetcher=json_fetcher)

    return signals, warnings
