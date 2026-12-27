"""Concise Vietnamese daily Markdown briefing renderer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from radar.models import NICHES
from radar.render_html import build_dashboard_payload, fmt_signed

_NICHE_TITLES = {
    "agents": "1. Coding Agents & Dev Tools",
    "local": "2. Open/Local LLM & Inference",
    "labs": "3. AI Labs & Model Sentiment",
    "security": "4. Infra / DevOps / Security",
}


def render_markdown(snapshot: dict[str, Any]) -> str:
    """Render concise Vietnamese daily briefing separating verified facts from inference."""
    payload = build_dashboard_payload(snapshot)
    meta = payload["meta"]
    signals = payload["signals"]
    lab_rows = payload["labSentiment"]
    decay_rows = payload["modelDecay"]
    launches = payload["launchHighlights"]
    vol_rows = payload["volumeRows"]
    quotes = payload["quotes"]
    warnings = meta.get("warnings", [])

    lines: list[str] = []
    issue_num = f"{meta['issueNumber']:02d}"
    lines.append(f"# Personal Tech & Sentiment Radar — Số #{issue_num} ({meta['runDate']})")
    lines.append("")
    lines.append(f"- **Kỳ dữ liệu:** {meta['windowLabel']} (W4* mới chạy **{meta['w4ElapsedDays']:.2f} ngày**)")
    lines.append(f"- **Mốc thu thập (UTC):** `{meta['createdAt']}`")
    lines.append(
        "- **Nguồn xác minh:** HN Algolia exact-match (`typoTolerance=false`, `restrictSearchableAttributes=comment_text`), "
        "GitHub Trending Monthly, Hugging Face Daily Papers, "
        f"[hn-lab-sentiment](https://www.adriankrebs.ch/hn-lab-sentiment/)"
        + (f" (cập nhật `{meta['sentimentUpdated']}`)." if meta["sentimentUpdated"] else ".")
    )
    if meta.get("enrichedBy"):
        lines.append(f"- **Biên tập (Enriched by):** {meta['enrichedBy']}")
    if warnings:
        lines.append(f"- **Cảnh báo nguồn ({len(warnings)}):** " + "; ".join(warnings[:4]))
    lines.append("")

    if meta.get("summaryVi"):
        lines.append(f"> **Tóm tắt điều hành:** {meta['summaryVi']}")
        lines.append("")

    # NEW / RISING highlights
    new_or_rising = [s for s in signals if s["badge"] in ("NEW", "RISING")]
    lines.append("## Điểm mới từ lần chạy trước (`NEW` / `RISING`)")
    lines.append("")
    if new_or_rising:
        for s in new_or_rising[:8]:
            lines.append(
                f"- **[{s['badge']}]** [{s['title']}]({s['url']}) "
                f"({s['nicheLabel']} · *{s['profile']}* · `{s['score']:.1f}/10` · {s['metric']})"
            )
    else:
        lines.append("- Không có tín hiệu `NEW` hoặc `RISING` mới so với kỳ trước.")
    lines.append("")

    # AI Labs Sentiment & Decay
    lines.append("## AI Labs Net Sentiment & Post-Launch Model Decay")
    lines.append("")
    if lab_rows:
        lines.append(
            f"| Hãng | {meta['prevMonthLabel']} | {meta['currMonthLabel']} | Δ | Volume HN (4 tuần) | Nửa sau vs đầu |"
        )
        lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
        for r in lab_rows:
            lines.append(
                f"| {r['name']} | {fmt_signed(r['prev'])} | {fmt_signed(r['curr'])} | "
                f"{fmt_signed(r['delta'])} | {r['vol']} | {r['deltaVol']} |"
            )
        lines.append("")
    else:
        lines.append("_Nguồn `hn-lab-sentiment` tạm trống trong lần chạy này._")
        lines.append("")

    if decay_rows:
        lines.append("### Post-Launch Model Decay (sau ra mắt ≥ 1 tháng)")
        lines.append("")
        lines.append("| Model | Release | Launch → Mới | Δ | Ratings |")
        lines.append("| --- | --- | ---: | ---: | ---: |")
        for m in decay_rows:
            lines.append(
                f"| {m['model']} | {m['note']} | {fmt_signed(m['launch'])} → {fmt_signed(m['latest'])} | "
                f"{fmt_signed(m['delta'])} | {m['ratings']:,} |"
            )
        lines.append("")

    if launches:
        lines.append(
            "**Cửa sổ 45 ngày đầu sau launch (tách riêng khỏi bảng decay):** "
            + " · ".join(
                f"{h['model']} ({h['release']}, {h['ratings']} ratings): {fmt_signed(h['net'])}"
                for h in launches[:4]
            )
        )
        lines.append("")

    lines.append(f"> **Góc nhìn / Suy luận (Inference):** {payload['insightNote']}")
    lines.append("")

    # Coding Agents & Local Engines weekly volume
    lines.append("## Lưu lượng thảo luận Coding Agents & Local Engines (HN Exact-Match)")
    lines.append("")
    if vol_rows:
        lines.append("| Công cụ | Nhóm | W1 | W2 | W3 | W4* | Tổng | Nửa sau vs đầu |")
        lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for r in vol_rows:
            lines.append(
                f"| {r['name']} | {r['group']} | {r['w'][0]:,} | {r['w'][1]:,} | "
                f"{r['w'][2]:,} | {r['w'][3]:,} | **{r['total']:,}** | {r['pct']} |"
            )
        lines.append("")
    else:
        lines.append("_Chưa có dữ liệu volume theo tuần trong kỳ này._")
        lines.append("")

    # Horizon-ranked signals grouped by 4 niches
    lines.append(f"## Horizon-Style Ranked Briefing ({len(signals)} tín hiệu · tối đa 4 / niche)")
    lines.append("")
    for niche in NICHES:
        group = [s for s in signals if s["niche"] == niche]
        lines.append(f"### {_NICHE_TITLES[niche]} ({len(group)})")
        lines.append("")
        if not group:
            lines.append("_Không có tín hiệu trong niche này ở kỳ hiện tại._")
            lines.append("")
            continue
        for s in group:
            badge_str = f" `{s['badge']}`" if s["badge"] in ("NEW", "RISING") else ""
            lines.append(
                f"- **[{s['title']}]({s['url']})**{badge_str} — "
                f"`{s['score']:.1f}/10` · *{s['profile']}* · {s['dateLabel']} · {s['source']} · **{s['metric']}**"
            )
            lines.append(f"  - **Dữ liệu (Fact):** {s['fact']}")
            lines.append(f"  - **Góc nhìn (Inference):** {s['takeaway']}")
        lines.append("")

    # Verbatim HN Quotes
    if quotes:
        lines.append("## Trích dẫn nguyên văn từ Hacker News")
        lines.append("")
        for q in quotes[:6]:
            sentiment_part = f"`{q['sentiment']}` · " if q.get("sentiment") else ""
            lines.append(
                f"- **{q['tag']}** ({sentiment_part}{q['author']}, {q['date']}, [#{q['id']}]({q['url']})): {q['text']}"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def write_markdown_briefing(
    snapshot: dict[str, Any],
    *,
    briefings_dir: str | Path = "briefings",
    run_date: str | None = None,
) -> Path:
    """Write briefings/YYYY-MM-DD.md."""
    out_dir = Path(briefings_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    date_str = run_date or str(snapshot["run"]["run_date"])
    out_path = out_dir / f"{date_str}.md"
    out_path.write_text(render_markdown(snapshot), encoding="utf-8")
    return out_path
