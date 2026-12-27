"""Zero-dependency HTML parser for https://www.adriankrebs.ch/hn-lab-sentiment/."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Callable

from radar.collectors.http import fetch_text
from radar.models import LabSentimentPoint, ModelDecayPoint

DEFAULT_HN_SENTIMENT_URL = "https://www.adriankrebs.ch/hn-lab-sentiment/"

_LAB_NAME_MAP = {
    "google": "Google / Gemini",
    "meta": "Meta (AI)",
    "kimi, glm, minimax": "Kimi / GLM / MiniMax",
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "deepseek": "DeepSeek",
    "qwen": "Qwen",
    "xai": "xAI",
    "mistral": "Mistral",
}

_UPDATED_RE = re.compile(r'data-updated="(\d{4}-\d{2}-\d{2})"')
_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class _HTMLTableParser(HTMLParser):
    """Lightweight stdlib parser extracting all HTML tables as rows of cleaned text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._in_table = 0
        self._cur_table: list[list[str]] = []
        self._cur_row: list[str] | None = None
        self._cur_cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "table":
            if self._in_table == 0:
                self._cur_table = []
            self._in_table += 1
        elif self._in_table == 1:
            if t == "tr":
                self._cur_row = []
            elif t in ("td", "th") and self._cur_row is not None:
                self._cur_cell = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "table" and self._in_table > 0:
            self._in_table -= 1
            if self._in_table == 0:
                self.tables.append(self._cur_table)
                self._cur_table = []
        elif self._in_table == 1:
            if t in ("td", "th") and self._cur_cell is not None and self._cur_row is not None:
                text = " ".join("".join(self._cur_cell).split()).strip()
                self._cur_row.append(html.unescape(text))
                self._cur_cell = None
            elif t == "tr" and self._cur_row is not None:
                if self._cur_row:
                    self._cur_table.append(self._cur_row)
                self._cur_row = None

    def handle_data(self, data: str) -> None:
        if self._cur_cell is not None:
            self._cur_cell.append(data)


def _parse_signed_int(val: str) -> int | None:
    cleaned = (
        val.strip()
        .replace("\u2212", "-")
        .replace("–", "-")
        .replace("—", "")
        .replace("+", "")
        .replace(",", "")
        .replace("%", "")
        .strip()
    )
    if not cleaned:
        return None
    try:
        return int(cleaned)
    except ValueError:
        return None


def _normalize_lab(raw: str) -> str:
    key = raw.strip().lower()
    return _LAB_NAME_MAP.get(key, raw.strip())


def parse_hn_sentiment_html(
    html_text: str,
) -> tuple[list[LabSentimentPoint], list[ModelDecayPoint], list[ModelDecayPoint], str, list[str]]:
    """Parse lab monthly net sentiment, post-launch decay (table 2), and 45d launch highlights.

    Post-launch model decay (`Net at launch` -> `Latest net`, 15-day slices after release)
    is strictly separated from 45-day launch-window highlights (`Negative (%)`, `Positive (%)`, `Net (pp)`).
    """
    warnings: list[str] = []
    m_upd = _UPDATED_RE.search(html_text)
    source_updated = m_upd.group(1) if m_upd else ""

    parser = _HTMLTableParser()
    parser.feed(html_text)

    lab_points: list[LabSentimentPoint] = []
    decay_points: list[ModelDecayPoint] = []
    launch_points: list[ModelDecayPoint] = []

    for table in parser.tables:
        if len(table) < 2:
            continue
        headers = [h.strip() for h in table[0]]
        lower_headers = [h.lower() for h in headers]

        # 1. Monthly lab net sentiment table
        if lower_headers and lower_headers[0].startswith("month") and any(
            h in lower_headers for h in ("openai", "anthropic", "deepseek")
        ):
            valid_rows: list[tuple[str, list[str]]] = []
            for row in table[1:]:
                if len(row) < 3 or not _MONTH_RE.match(row[0].strip()):
                    continue
                numeric_count = sum(1 for cell in row[1:] if _parse_signed_int(cell) is not None)
                if numeric_count >= 2:
                    valid_rows.append((row[0].strip(), row))
            valid_rows.sort(key=lambda item: item[0])
            for month, row in valid_rows[-2:]:
                for col_idx in range(1, min(len(headers), len(row))):
                    score = _parse_signed_int(row[col_idx])
                    if score is None:
                        continue
                    lab_points.append(
                        LabSentimentPoint(
                            lab=_normalize_lab(headers[col_idx]),
                            month=month,
                            net_score=score,
                            source_updated=source_updated,
                        )
                    )
            continue

        # 2. Strictly Post-Launch Model Decay table (15-day slices after release, >= 1 month)
        if (
            "model" in lower_headers
            and "net at launch" in lower_headers
            and "latest net" in lower_headers
        ):
            idx_model = lower_headers.index("model")
            idx_rel = lower_headers.index("release") if "release" in lower_headers else -1
            idx_launch = lower_headers.index("net at launch")
            idx_latest = lower_headers.index("latest net")
            idx_change = lower_headers.index("change") if "change" in lower_headers else -1
            idx_ratings = lower_headers.index("ratings") if "ratings" in lower_headers else -1

            for row in table[1:]:
                if len(row) <= max(idx_model, idx_launch, idx_latest):
                    continue
                model = row[idx_model].strip()
                launch_net = _parse_signed_int(row[idx_launch])
                latest_net = _parse_signed_int(row[idx_latest])
                if not model or launch_net is None or latest_net is None:
                    continue
                delta_net = (
                    _parse_signed_int(row[idx_change])
                    if idx_change >= 0 and idx_change < len(row)
                    else (latest_net - launch_net)
                )
                ratings = (
                    _parse_signed_int(row[idx_ratings]) or 0
                    if idx_ratings >= 0 and idx_ratings < len(row)
                    else 0
                )
                rel_date = (
                    row[idx_rel].strip()
                    if idx_rel >= 0 and idx_rel < len(row) and _DATE_RE.match(row[idx_rel].strip())
                    else ""
                )
                decay_points.append(
                    ModelDecayPoint(
                        model=model,
                        window_type="post_launch_decay",
                        release_date=rel_date,
                        launch_net=launch_net,
                        latest_net=latest_net,
                        delta_net=delta_net if delta_net is not None else (latest_net - launch_net),
                        ratings=ratings,
                        source_updated=source_updated,
                    )
                )
            continue

        # 3. Strictly Recent 45-day launch-window highlights table (kept separate from decay!)
        if (
            "model" in lower_headers
            and "negative (%)" in lower_headers
            and "positive (%)" in lower_headers
            and "net (pp)" in lower_headers
        ):
            idx_model = lower_headers.index("model")
            idx_rel = lower_headers.index("release") if "release" in lower_headers else -1
            idx_ratings = lower_headers.index("ratings") if "ratings" in lower_headers else -1
            idx_neg = lower_headers.index("negative (%)")
            idx_pos = lower_headers.index("positive (%)")
            idx_net = lower_headers.index("net (pp)")
            idx_chg = lower_headers.index("change (pp)") if "change (pp)" in lower_headers else -1

            for row in table[1:]:
                if len(row) <= max(idx_model, idx_net):
                    continue
                model = row[idx_model].strip()
                net_val = _parse_signed_int(row[idx_net])
                if not model or net_val is None:
                    continue
                rel_date = (
                    row[idx_rel].strip()
                    if idx_rel >= 0 and idx_rel < len(row)
                    else ""
                )
                ratings = (
                    _parse_signed_int(row[idx_ratings]) or 0
                    if idx_ratings >= 0 and idx_ratings < len(row)
                    else 0
                )
                neg_pct = _parse_signed_int(row[idx_neg]) if idx_neg < len(row) else None
                pos_pct = _parse_signed_int(row[idx_pos]) if idx_pos < len(row) else None
                chg_val = _parse_signed_int(row[idx_chg]) if idx_chg >= 0 and idx_chg < len(row) else None
                launch_points.append(
                    ModelDecayPoint(
                        model=model,
                        window_type="launch_45d",
                        release_date=rel_date,
                        launch_net=None,
                        latest_net=net_val,
                        delta_net=chg_val,
                        ratings=ratings,
                        neg_pct=neg_pct,
                        pos_pct=pos_pct,
                        source_updated=source_updated,
                    )
                )

    if not lab_points:
        warnings.append("hn-lab-sentiment: monthly lab sentiment table not found or empty.")
    if not decay_points:
        warnings.append("hn-lab-sentiment: post-launch model decay table not found or empty.")

    return lab_points, decay_points, launch_points, source_updated, warnings


def collect_hn_sentiment(
    url: str = DEFAULT_HN_SENTIMENT_URL,
    *,
    timeout: float = 15.0,
    text_fetcher: Callable[..., str] = fetch_text,
) -> tuple[list[LabSentimentPoint], list[ModelDecayPoint], list[ModelDecayPoint], str, list[str]]:
    """Fetch and parse hn-lab-sentiment with graceful fallback on errors."""
    try:
        html_text = text_fetcher(url, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return [], [], [], "", [f"hn-lab-sentiment fetch failed: {type(exc).__name__}: {exc}"]

    return parse_hn_sentiment_html(html_text)
