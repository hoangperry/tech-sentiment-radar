"""Self-contained static HTML dashboard renderer (Impeccable & Orca compliant)."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from radar.models import NICHES, TONE_TO_SENTIMENT

_MINUS = "\u2212"


def fmt_signed(n: int | float) -> str:
    """Format signed numbers with Unicode minus (−)."""
    if n > 0:
        return f"+{n}"
    if n < 0:
        return f"{_MINUS}{abs(n)}"
    return "0"


def fmt_compact_stars(n: int | float, *, signed: bool = True) -> str:
    """Format star counts compactly with exact rounding (+32,184 -> +32.2k, +17,677 -> +17.7k)."""
    val = float(n)
    prefix = "+" if (signed and val > 0) else (_MINUS if val < 0 else "")
    mag = abs(val)
    if mag >= 1000:
        return f"{prefix}{mag / 1000.0:.1f}k"
    return f"{prefix}{int(round(mag))}"


def safe_json_for_script(data: Any) -> str:
    """Safely serialize JSON for embedding inside HTML <script> tags."""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("</", "<\\/")
        .replace("<!--", "<\\!--")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _format_vi_date(iso_date: str) -> str:
    if len(iso_date) >= 10 and iso_date[4] == "-" and iso_date[7] == "-":
        return f"{iso_date[8:10]}/{iso_date[5:7]}/{iso_date[:4]}"
    return iso_date


def _format_month_label(ym: str) -> str:
    if len(ym) == 7 and ym[4] == "-":
        return f"T{int(ym[5:7])}/{ym[:4]}"
    return ym


def _format_month_short(ym: str) -> str:
    if len(ym) == 7 and ym[4] == "-":
        return f"T{int(ym[5:7])}"
    return ym


def _build_volume_map(entity_volumes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in entity_volumes:
        ent = str(row["entity"])
        entry = grouped.setdefault(
            ent,
            {"entity": ent, "group": str(row["group_name"]), "windows": {}},
        )
        entry["windows"][str(row["window_label"])] = int(row["comment_count"])

    for entry in grouped.values():
        w = [entry["windows"].get(lbl, 0) for lbl in ("W1", "W2", "W3", "W4")]
        first_half = w[0] + w[1]
        second_half = w[2] + w[3]
        total = sum(w)
        if first_half > 0:
            pct_val = ((second_half - first_half) / first_half) * 100.0
            sign = "+" if pct_val > 0 else (_MINUS if pct_val < 0 else "")
            pct_str = f"{sign}{abs(pct_val):.1f}%"
        elif second_half > 0:
            pct_val = 100.0
            pct_str = "+100.0%"
        else:
            pct_val = 0.0
            pct_str = "0.0%"
        entry["w"] = w
        entry["total"] = total
        entry["pct_val"] = round(pct_val, 1)
        entry["pct"] = pct_str
        if pct_val >= 25.0:
            entry["tone"] = "pos"
            entry["color"] = "var(--radar-pos)"
        elif pct_val <= -10.0:
            entry["tone"] = "neg"
            entry["color"] = "var(--radar-neg)"
        else:
            entry["tone"] = "info"
            entry["color"] = "var(--chart-1, var(--radar-chart-1))"
    return grouped


def _build_lab_rows(
    lab_sentiments: list[dict[str, Any]],
    lab_months: list[str],
    vol_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not lab_sentiments or not lab_months:
        return []
    prev_m = lab_months[0] if len(lab_months) >= 2 else lab_months[0]
    curr_m = lab_months[-1]

    by_lab: dict[str, dict[str, int]] = {}
    for row in lab_sentiments:
        by_lab.setdefault(str(row["lab"]), {})[str(row["month"])] = int(row["net_score"])

    vol_lookup = {
        "Google / Gemini": "Gemini",
    }
    rows: list[dict[str, Any]] = []
    for lab, m_scores in by_lab.items():
        if curr_m not in m_scores:
            continue
        curr_val = m_scores[curr_m]
        prev_val = m_scores.get(prev_m, curr_val)
        v_key = vol_lookup.get(lab, lab)
        v_info = vol_map.get(v_key)
        rows.append(
            {
                "name": lab,
                "prev": prev_val,
                "curr": curr_val,
                "delta": curr_val - prev_val,
                "vol": f"{v_info['total']:,}" if v_info else "—",
                "deltaVol": v_info["pct"] if v_info else "nhóm",
                "series": v_info["w"] if v_info else None,
            }
        )
    rows.sort(key=lambda r: (r["curr"], r["delta"]), reverse=True)
    return rows


def _select_model_decay_rows(decays: list[dict[str, Any]], limit: int = 8) -> list[dict[str, Any]]:
    if not decays:
        return []
    # Highlight notable positive/negative swings + highest-rated models without clutter
    ordered = sorted(
        decays,
        key=lambda d: (
            int(d.get("ratings") or 0) >= 120,
            abs(int(d.get("delta_net") or 0)) * 2 + min(500, int(d.get("ratings") or 0)) / 10.0,
        ),
        reverse=True,
    )[:limit]
    ordered.sort(key=lambda d: (int(d.get("latest_net") or 0), int(d.get("delta_net") or 0)), reverse=True)
    return [
        {
            "model": str(d["model"]),
            "launch": int(d["launch_net"]) if d.get("launch_net") is not None else 0,
            "latest": int(d["latest_net"]),
            "delta": int(d["delta_net"]) if d.get("delta_net") is not None else 0,
            "ratings": int(d.get("ratings") or 0),
            "note": str(d.get("release_date") or ""),
        }
        for d in ordered
    ]


def _build_kpis(
    lab_rows: list[dict[str, Any]],
    lab_months: list[str],
    vol_map: dict[str, dict[str, Any]],
    signals: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    kpis: list[dict[str, Any]] = []
    curr_m_lbl = _format_month_label(lab_months[-1]) if lab_months else "Kỳ này"
    prev_m_short = _format_month_short(lab_months[0]) if len(lab_months) >= 2 else "kỳ trước"

    # KPI 1: Most negative / steepest drop lab
    if lab_rows:
        worst = min(lab_rows, key=lambda r: (r["curr"], r["delta"]))
        delta = worst["delta"]
        arrow = "▼" if delta < 0 else ("▲" if delta > 0 else "●")
        kpis.append(
            {
                "id": "lab-low",
                "label": f"{worst['name']} Lab Net",
                "sub": f"hn-lab-sentiment · {curr_m_lbl}",
                "value": fmt_signed(worst["curr"]),
                "delta": f"{arrow} {fmt_signed(delta)} vs {prev_m_short}",
                "tone": "neg" if worst["curr"] < 0 else "info",
                "chartLabel": "Nhịp volume HN W1–W4 (không phải net)" if worst.get("series") else "Không có chuỗi volume HN",
                "foot": (
                    f"Volume: {'·'.join(f'{x:,}' for x in worst['series'])}* ({worst['deltaVol']})"
                    if worst.get("series")
                    else f"Điểm kỳ trước ({prev_m_short}): {fmt_signed(worst['prev'])}"
                ),
                "series": worst.get("series"),
                "color": "var(--radar-neg)",
            }
        )

        # KPI 2: Biggest positive breakout lab (distinct from worst)
        others = [r for r in lab_rows if r["name"] != worst["name"]] or lab_rows
        best = max(others, key=lambda r: (r["delta"], r["curr"]))
        b_delta = best["delta"]
        b_arrow = "▲" if b_delta >= 0 else "▼"
        kpis.append(
            {
                "id": "lab-breakout",
                "label": f"{best['name']} Momentum",
                "sub": f"hn-lab-sentiment · {curr_m_lbl}",
                "value": fmt_signed(best["curr"]),
                "delta": f"{b_arrow} {fmt_signed(b_delta)} vs {prev_m_short}",
                "tone": "pos" if (best["curr"] >= 0 or b_delta > 0) else "info",
                "chartLabel": "Nhịp volume HN W1–W4 (không phải net)" if best.get("series") else "Không có chuỗi volume HN",
                "foot": (
                    f"Volume: {'·'.join(f'{x:,}' for x in best['series'])}* ({best['deltaVol']})"
                    if best.get("series")
                    else f"Điểm kỳ trước ({prev_m_short}): {fmt_signed(best['prev'])}"
                ),
                "series": best.get("series"),
                "color": "var(--radar-pos)",
            }
        )
    else:
        # Graceful fallback when hn-lab-sentiment is unavailable
        kpis.append(
            {
                "id": "lab-empty",
                "label": "AI Lab Sentiment",
                "sub": "hn-lab-sentiment · Tạm trống",
                "value": "—",
                "delta": "● Nguồn tạm gián đoạn",
                "tone": "warn",
                "chartLabel": "Không có dữ liệu sentiment kỳ này",
                "foot": "Pipeline giữ an toàn — sẽ cập nhật khi nguồn sẵn sàng.",
                "series": None,
                "color": "var(--radar-warn)",
            }
        )

    # KPI 3: Fastest-growing Coding Agent or Local Engine by HN exact-match volume
    tool_vols = [
        v for v in vol_map.values() if v["group"] in ("agents", "local") and v["total"] > 0
    ]
    if tool_vols:
        top_tool = max(tool_vols, key=lambda v: (v["pct_val"], v["total"]))
        arrow = "▲" if top_tool["pct_val"] >= 0 else "▼"
        kpis.append(
            {
                "id": "tool-mindshare",
                "label": f"{top_tool['entity']} Mindshare",
                "sub": "HN exact-match · 4 tuần",
                "value": f"{top_tool['total']:,}",
                "delta": f"{arrow} {top_tool['pct']} nửa sau",
                "tone": "pos" if top_tool["pct_val"] >= 20 else ("neg" if top_tool["pct_val"] < 0 else "info"),
                "chartLabel": "Nhịp volume HN W1–W4",
                "foot": f"W1→W4*: {'·'.join(f'{x:,}' for x in top_tool['w'])}",
                "series": top_tool["w"],
                "color": "var(--chart-1, var(--radar-chart-1))",
            }
        )

    # KPI 4: Top GitHub Trending OSS momentum (strictly real bars, never fabricated weekly points)
    gh_signals = [
        s for s in signals
        if isinstance(s.get("raw"), dict) and s["raw"].get("origin") == "github_trending"
    ]
    gh_signals.sort(
        key=lambda s: float(s["raw"].get("stars_in_period") or s.get("metric_value") or 0),
        reverse=True,
    )
    if gh_signals:
        top_gh = gh_signals[0]
        top_stars = int(top_gh["raw"].get("stars_in_period") or top_gh.get("metric_value") or 0)
        top_repo = str(top_gh["raw"].get("repo") or top_gh["title"].split("—")[0].strip())
        short_name = top_repo.split("/")[-1][:12]
        total_s = int(top_gh["raw"].get("total_stars") or 0)
        forks = int(top_gh["raw"].get("forks") or 0)
        lang = str(top_gh["raw"].get("language") or "").strip()

        bars = [
            {
                "name": short_name,
                "val": max(1, top_stars),
                "max": max(1, top_stars),
                "label": fmt_compact_stars(top_stars, signed=False),
            }
        ]
        if len(gh_signals) >= 2:
            sec_gh = gh_signals[1]
            sec_stars = int(sec_gh["raw"].get("stars_in_period") or sec_gh.get("metric_value") or 0)
            sec_repo = str(sec_gh["raw"].get("repo") or sec_gh["title"].split("—")[0].strip())
            bars.append(
                {
                    "name": sec_repo.split("/")[-1][:12],
                    "val": max(1, sec_stars),
                    "max": max(1, top_stars),
                    "label": fmt_compact_stars(sec_stars, signed=False),
                }
            )

        foot_parts = []
        if total_s > 0:
            foot_parts.append(f"{total_s:,}★ tổng")
        if forks > 0:
            foot_parts.append(f"{forks:,} forks")
        if lang:
            foot_parts.append(lang)

        kpis.append(
            {
                "id": "top-oss",
                "label": "Top OSS Trending",
                "sub": f"{top_repo} · GH Trending",
                "value": fmt_compact_stars(top_stars, signed=True),
                "delta": "▲ stars / kỳ",
                "tone": "warn",
                "chartLabel": "So sánh stars tăng (GH Trending)",
                "foot": " · ".join(foot_parts) if foot_parts else top_gh["metric_text"],
                "bars": bars,
            }
        )
    elif signals:
        top_sig = max(signals, key=lambda s: float(s.get("score") or 0))
        kpis.append(
            {
                "id": "top-signal",
                "label": "Tín hiệu điểm cao nhất",
                "sub": str(top_sig.get("niche_label") or ""),
                "value": f"{float(top_sig.get('score') or 0):.1f}/10",
                "delta": f"● {top_sig.get('profile', '')}",
                "tone": "info",
                "chartLabel": "Phân bổ tín hiệu kỳ này",
                "foot": str(top_sig.get("title") or "")[:58],
                "series": None,
                "color": "var(--chart-1, var(--radar-chart-1))",
            }
        )

    return kpis[:4]


def _build_insight_note(
    lab_rows: list[dict[str, Any]],
    vol_map: dict[str, dict[str, Any]],
) -> str:
    anth_lab = next((r for r in lab_rows if r["name"].lower() == "anthropic"), None)
    anth_vol = vol_map.get("Anthropic")
    claude_vol = vol_map.get("Claude")
    if anth_lab and anth_vol and claude_vol:
        return (
            f"Mention \"Anthropic\" biến động {anth_vol['pct']} ({anth_vol['total']:,} comments 4 tuần) "
            f"với net sentiment {fmt_signed(anth_lab['prev'])} → {fmt_signed(anth_lab['curr'])}, "
            f"trong khi mention \"Claude\" biến động {claude_vol['pct']} ({claude_vol['total']:,} comments). "
            "Cần tách biệt phản ứng về chính sách/niềm tin hãng với đánh giá năng lực sản phẩm lõi."
        )
    if lab_rows:
        top_pos = max(lab_rows, key=lambda r: r["curr"])
        top_neg = min(lab_rows, key=lambda r: r["curr"])
        return (
            f"Biên độ cảm xúc hãng trên HN hiện trải từ {top_pos['name']} ({fmt_signed(top_pos['curr'])}) "
            f"đến {top_neg['name']} ({fmt_signed(top_neg['curr'])}). "
            "Đối chiếu song song bảng Post-Launch Decay để tránh nhầm hype ra mắt với độ bền sử dụng thực tế."
        )
    return (
        "Dữ liệu sentiment hãng hiện tạm trống trong lần chạy này; hệ thống giữ nguyên trạng thái an toàn "
        "và không nội suy điểm cảm xúc thay thế."
    )


def build_dashboard_payload(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Assemble the strictly grounded JSON payload consumed by the static HTML dashboard."""
    run = snapshot["run"]
    signals = snapshot.get("signals", [])
    vol_map = _build_volume_map(snapshot.get("entity_volumes", []))
    lab_months = list(snapshot.get("lab_months", []))
    lab_rows = _build_lab_rows(snapshot.get("lab_sentiments", []), lab_months, vol_map)
    decay_rows = _select_model_decay_rows(snapshot.get("model_decays", []), limit=8)
    launch_highlights = [
        {
            "model": str(h["model"]),
            "release": str(h.get("release_date") or ""),
            "net": int(h["latest_net"]),
            "delta": h.get("delta_net"),
            "ratings": int(h.get("ratings") or 0),
            "neg_pct": h.get("neg_pct"),
            "pos_pct": h.get("pos_pct"),
        }
        for h in snapshot.get("launch_highlights", [])[:5]
    ]

    volume_rows: list[dict[str, Any]] = []
    for grp, grp_lbl in (("agents", "Agent"), ("local", "Local")):
        group_items = [v for v in vol_map.values() if v["group"] == grp]
        group_items.sort(key=lambda v: v["total"], reverse=True)
        for v in group_items:
            volume_rows.append(
                {
                    "group": grp_lbl,
                    "name": v["entity"],
                    "w": v["w"],
                    "total": v["total"],
                    "pct": v["pct"],
                    "tone": v["tone"],
                    "color": v["color"],
                }
            )

    quotes = [
        {
            "id": str(c["item_id"]),
            "date": str(c["created_at"]),
            "author": str(c["author"]),
            "tag": str(c["tag"] or c["entity"]),
            "tone": str(c["tone"] or "info"),
            "sentiment": str(
                c.get("sentiment") or TONE_TO_SENTIMENT.get(str(c.get("tone") or "info"), "neutral")
            ),
            "noteVi": str(c.get("note_vi") or ""),
            "storyTitle": str(c.get("story_title") or ""),
            "text": str(c["text"]),
            "url": str(c["url"]),
        }
        for c in snapshot.get("comments", [])[:8]
    ]

    signal_cards = [
        {
            "niche": str(s["niche"]),
            "nicheLabel": str(s["niche_label"]),
            "profile": str(s["profile"]),
            "score": round(float(s["score"]), 1),
            "date": str(s["published_at"]),
            "dateLabel": str(s["date_label"]),
            "title": str(s["title"]),
            "url": str(s["url"]),
            "source": str(s["source"]),
            "metric": str(s["metric_text"]),
            "fact": str(s["fact"]),
            "takeaway": str(s["takeaway"]),
            "badge": str(s.get("status_badge") or "NEW"),
        }
        for s in signals
    ]

    niche_counts = {n: 0 for n in NICHES}
    for s in signal_cards:
        if s["niche"] in niche_counts:
            niche_counts[s["niche"]] += 1

    kpis = _build_kpis(lab_rows, lab_months, vol_map, signals)
    insight_note = _build_insight_note(lab_rows, vol_map)

    source_updated = ""
    for row in snapshot.get("lab_sentiments", []):
        if row.get("source_updated"):
            source_updated = str(row["source_updated"])
            break

    return {
        "meta": {
            "issueNumber": int(run.get("issue_number") or 1),
            "runDate": str(run["run_date"]),
            "runDateVi": _format_vi_date(str(run["run_date"])),
            "windowStart": str(run["window_start"]),
            "windowEnd": str(run["window_end"]),
            "windowLabel": f"{_format_vi_date(str(run['window_start']))}–{_format_vi_date(str(run['window_end']))}",
            "w4ElapsedDays": round(float(run["w4_elapsed_days"]), 2),
            "createdAt": str(run["created_at"]),
            "enrichedBy": str(run.get("enriched_by") or ""),
            "summaryVi": str(run.get("summary_vi") or ""),
            "sentimentUpdated": source_updated,
            "prevMonthLabel": _format_month_short(lab_months[0]) if len(lab_months) >= 2 else "Kỳ trước",
            "currMonthLabel": _format_month_short(lab_months[-1]) if lab_months else "Kỳ này",
            "currMonthFull": _format_month_label(lab_months[-1]) if lab_months else _format_vi_date(str(run["run_date"])),
            "warnings": list(run.get("warnings", [])),
        },
        "kpis": kpis,
        "labSentiment": lab_rows,
        "modelDecay": decay_rows,
        "launchHighlights": launch_highlights,
        "insightNote": insight_note,
        "volumeRows": volume_rows,
        "quotes": quotes,
        "signals": signal_cards,
        "nicheCounts": niche_counts,
    }


def render_html(snapshot: dict[str, Any]) -> str:
    """Render the self-contained static HTML dashboard."""
    payload = build_dashboard_payload(snapshot)
    meta = payload["meta"]
    issue_num = f"{meta['issueNumber']:02d}"
    title_text = html.escape(f"Personal Tech & Sentiment Radar · Số #{issue_num} ({meta['windowLabel']})")
    w4_days = f"{meta['w4ElapsedDays']:.2f}"
    sent_upd_text = (
        f" (cập nhật {_format_vi_date(meta['sentimentUpdated'])})"
        if meta["sentimentUpdated"]
        else ""
    )
    enriched_by_html = (
        f" · <strong>Biên tập:</strong> {html.escape(meta['enrichedBy'])}."
        if meta.get("enrichedBy")
        else ""
    )
    summary_vi_html = (
        f'\n      <p class="enrichment-summary"><strong>Tóm tắt điều hành:</strong> {html.escape(meta["summaryVi"])}</p>'
        if meta.get("summaryVi")
        else ""
    )
    total_signals = len(payload["signals"])
    nc = payload["nicheCounts"]

    embedded_json = safe_json_for_script(payload)

    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <title>{title_text}</title>
  <style>
    :root {{
      --radar-bg: #f6f7f9;
      --radar-fg: #111827;
      --radar-card: #ffffff;
      --radar-card-fg: #111827;
      --radar-muted: #eef0f4;
      --radar-muted-fg: #4b5563;
      --radar-border: #e2e6ec;
      --radar-accent: #edf1f7;
      --radar-accent-fg: #111827;
      --radar-primary: #111827;
      --radar-primary-fg: #ffffff;
      --radar-ring: #2563eb;
      --radar-pos: #047857;
      --radar-pos-bg: #ecfdf5;
      --radar-pos-border: #a7f3d0;
      --radar-neg: #b91c1c;
      --radar-neg-bg: #fef2f2;
      --radar-neg-border: #fecaca;
      --radar-warn: #92400e;
      --radar-warn-bg: #fffbeb;
      --radar-warn-border: #fde68a;
      --radar-info: #1d4ed8;
      --radar-info-bg: #eff6ff;
      --radar-info-border: #bfdbfe;
      --radar-track: #e8ecf2;
      --radar-chart-1: #2563eb;
      --radar-chart-2: #059669;
      --radar-chart-3: #d97706;
      --radar-chart-4: #dc2626;
      --radar-chart-5: #4f46e5;
      --radar-radius: 12px;
      --radar-radius-sm: 8px;
      --radar-sans: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      --radar-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }}

    @media (prefers-color-scheme: dark) {{
      :root {{
        --radar-bg: #0f1115;
        --radar-fg: #f3f4f6;
        --radar-card: #161920;
        --radar-card-fg: #f3f4f6;
        --radar-muted: #1f242e;
        --radar-muted-fg: #a1a9b8;
        --radar-border: #2a303c;
        --radar-accent: #222834;
        --radar-accent-fg: #f3f4f6;
        --radar-primary: #f3f4f6;
        --radar-primary-fg: #111827;
        --radar-ring: #60a5fa;
        --radar-pos: #34d399;
        --radar-pos-bg: #062b20;
        --radar-pos-border: #0f513c;
        --radar-neg: #f87171;
        --radar-neg-bg: #321215;
        --radar-neg-border: #692228;
        --radar-warn: #fbbf24;
        --radar-warn-bg: #2e2008;
        --radar-warn-border: #63440d;
        --radar-info: #60a5fa;
        --radar-info-bg: #10203a;
        --radar-info-border: #1e3f73;
        --radar-track: #262c38;
        --radar-chart-1: #60a5fa;
        --radar-chart-2: #34d399;
        --radar-chart-3: #fbbf24;
        --radar-chart-4: #f87171;
        --radar-chart-5: #818cf8;
      }}
    }}

    *, *::before, *::after {{
      box-sizing: border-box;
    }}

    html, body {{
      margin: 0;
      padding: 0;
      background: var(--background, var(--radar-bg));
      color: var(--foreground, var(--radar-fg));
      font-family: var(--font-sans, var(--radar-sans));
      font-size: 14px;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }}

    .radar-shell {{
      width: 100%;
      margin: 0;
      padding: 0;
      display: flex;
      flex-direction: column;
      gap: 20px;
    }}

    .num {{
      font-variant-numeric: tabular-nums;
    }}

    .mono {{
      font-family: var(--font-mono, var(--radar-mono));
    }}

    .sr-only {{
      position: absolute;
      width: 1px;
      height: 1px;
      padding: 0;
      margin: -1px;
      overflow: hidden;
      clip: rect(0, 0, 0, 0);
      white-space: nowrap;
      border: 0;
    }}

    a {{
      color: var(--radar-info);
      text-decoration: none;
    }}

    a:hover {{
      text-decoration: underline;
    }}

    :focus-visible {{
      outline: 2px solid var(--ring, var(--radar-ring));
      outline-offset: 2px;
    }}

    .skip-link {{
      position: absolute;
      left: -9999px;
      top: 0;
      background: var(--primary, var(--radar-primary));
      color: var(--primary-foreground, var(--radar-primary-fg));
      padding: 8px 12px;
      border-radius: 6px;
      z-index: 50;
      font-size: 13px;
      font-weight: 600;
    }}

    .skip-link:focus {{
      left: 8px;
      top: 8px;
    }}

    /* Masthead */
    .masthead {{
      display: flex;
      flex-direction: column;
      gap: 8px;
      padding-bottom: 14px;
      border-bottom: 1px solid var(--border, var(--radar-border));
    }}

    .masthead-top {{
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      justify-content: space-between;
      gap: 8px 16px;
    }}

    .brand-row {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
    }}

    .issue-pill {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      letter-spacing: 0.03em;
      text-transform: uppercase;
      background: var(--muted, var(--radar-muted));
      color: var(--foreground, var(--radar-fg));
      border: 1px solid var(--border, var(--radar-border));
    }}

    .live-dot {{
      width: 6px;
      height: 6px;
      border-radius: 999px;
      background: var(--radar-pos);
      display: inline-block;
    }}

    h1 {{
      margin: 0;
      font-size: clamp(20px, 2.8vw, 26px);
      font-weight: 700;
      letter-spacing: -0.02em;
      line-height: 1.2;
      color: var(--foreground, var(--radar-fg));
    }}

    .masthead-date {{
      font-family: var(--font-mono, var(--radar-mono));
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
    }}

    .provenance {{
      margin: 0;
      font-size: 12.5px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      line-height: 1.45;
    }}

    .provenance strong {{
      color: var(--foreground, var(--radar-fg));
      font-weight: 600;
    }}

    /* Section labels */
    .section-head {{
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      justify-content: space-between;
      gap: 6px 12px;
      margin-bottom: 10px;
    }}

    .section-kicker {{
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      color: var(--muted-foreground, var(--radar-muted-fg));
      margin: 0;
    }}

    .section-title {{
      margin: 2px 0 0;
      font-size: 16px;
      font-weight: 650;
      letter-spacing: -0.015em;
      color: var(--foreground, var(--radar-fg));
    }}

    .section-sub {{
      margin: 0;
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
    }}

    /* KPI Strip (BoardUI-inspired) */
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
    }}

    @media (max-width: 960px) {{
      .kpi-grid {{
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }}
    }}

    @media (max-width: 560px) {{
      .kpi-grid {{
        grid-template-columns: minmax(0, 1fr);
      }}
    }}

    .kpi-card {{
      background: var(--card, var(--radar-card));
      color: var(--card-foreground, var(--radar-card-fg));
      border: 1px solid var(--border, var(--radar-border));
      border-radius: var(--radius, var(--radar-radius));
      padding: 16px 16px 12px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      min-width: 0;
      transition: border-color 140ms ease;
    }}

    .kpi-card:hover {{
      border-color: var(--radar-muted-fg);
    }}

    .kpi-top {{
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 8px;
      min-height: 40px;
    }}

    .kpi-head-text {{
      min-width: 0;
    }}

    .kpi-label {{
      font-size: 12.5px;
      font-weight: 650;
      color: var(--foreground, var(--radar-fg));
      line-height: 1.3;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}

    .kpi-sub {{
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      margin-top: 2px;
      line-height: 1.25;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}

    .delta-pill {{
      display: inline-flex;
      align-items: center;
      gap: 3px;
      padding: 2px 7px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      white-space: nowrap;
      border: 1px solid transparent;
    }}

    .delta-pos {{
      color: var(--radar-pos);
      background: var(--radar-pos-bg);
      border-color: var(--radar-pos-border);
    }}

    .delta-neg {{
      color: var(--radar-neg);
      background: var(--radar-neg-bg);
      border-color: var(--radar-neg-border);
    }}

    .delta-warn {{
      color: var(--radar-warn);
      background: var(--radar-warn-bg);
      border-color: var(--radar-warn-border);
    }}

    .delta-info {{
      color: var(--radar-info);
      background: var(--radar-info-bg);
      border-color: var(--radar-info-border);
    }}

    .kpi-value {{
      font-size: 26px;
      font-weight: 700;
      letter-spacing: -0.025em;
      line-height: 1.1;
      color: var(--foreground, var(--radar-fg));
    }}

    .kpi-spark-label {{
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      margin-top: 2px;
    }}

    .kpi-foot {{
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      line-height: 1.35;
    }}

    .kpi-spark {{
      width: 100%;
      height: 40px;
      display: block;
    }}

    .kpi-bars {{
      height: 40px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 6px;
    }}

    .kpi-bar-row {{
      display: grid;
      grid-template-columns: 74px minmax(0, 1fr) 46px;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
    }}

    .kpi-bar-name {{
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}

    .kpi-bar-track {{
      height: 8px;
      border-radius: 999px;
      background: var(--radar-track);
      overflow: hidden;
    }}

    .kpi-bar-fill {{
      height: 100%;
      border-radius: 999px;
      background: var(--chart-3, var(--radar-chart-3));
    }}

    .kpi-empty-visual {{
      height: 40px;
      display: flex;
      align-items: center;
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      border-top: 1px dashed var(--border, var(--radar-border));
      border-bottom: 1px dashed var(--border, var(--radar-border));
    }}

    /* Main Panel / Observatory */
    .panel {{
      background: var(--card, var(--radar-card));
      color: var(--card-foreground, var(--radar-card-fg));
      border: 1px solid var(--border, var(--radar-border));
      border-radius: var(--radius, var(--radar-radius));
      padding: 16px;
      min-width: 0;
    }}

    /* Tabs (affectUI hairline filter chrome) */
    .tabs-bar {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px 16px;
      padding-bottom: 12px;
      margin-bottom: 16px;
      border-bottom: 1px solid var(--border, var(--radar-border));
    }}

    .tablist {{
      display: inline-flex;
      flex-wrap: wrap;
      max-width: 100%;
      gap: 4px;
      padding: 3px;
      border-radius: var(--radar-radius-sm);
      background: var(--muted, var(--radar-muted));
      border: 1px solid var(--border, var(--radar-border));
    }}

    .tab-btn {{
      appearance: none;
      border: 1px solid transparent;
      background: transparent;
      color: var(--muted-foreground, var(--radar-muted-fg));
      font: inherit;
      font-size: 12.5px;
      font-weight: 600;
      padding: 6px 12px;
      border-radius: 6px;
      cursor: pointer;
      transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
    }}

    .tab-btn:hover {{
      background: var(--accent, var(--radar-accent));
      color: var(--accent-foreground, var(--radar-accent-fg));
    }}

    .tab-btn[aria-selected="true"] {{
      background: var(--card, var(--radar-card));
      color: var(--foreground, var(--radar-fg));
      border-color: var(--radar-muted-fg);
      box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
    }}

    .legend-inline {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      margin-bottom: 8px;
    }}

    .legend-item {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
    }}

    .swatch {{
      width: 10px;
      height: 10px;
      border-radius: 2px;
      display: inline-block;
    }}

    .swatch-ring {{
      border-radius: 999px;
      width: 9px;
      height: 9px;
      background: var(--card, var(--radar-card));
      border: 2px solid var(--muted-foreground, var(--radar-muted-fg));
      display: inline-block;
    }}

    .obs-grid {{
      display: grid;
      grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
      gap: 16px;
      align-items: start;
    }}

    @media (max-width: 900px) {{
      .obs-grid {{
        grid-template-columns: minmax(0, 1fr);
      }}
    }}

    .subcard {{
      border: 1px solid var(--border, var(--radar-border));
      border-radius: var(--radar-radius-sm);
      padding: 14px;
      background: var(--background, var(--radar-bg));
      min-width: 0;
    }}

    .subcard-title {{
      margin: 0 0 2px;
      font-size: 13.5px;
      font-weight: 650;
      color: var(--foreground, var(--radar-fg));
    }}

    .subcard-note {{
      margin: 0 0 12px;
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
    }}

    .launch-note {{
      margin: 10px 0 0;
      padding-top: 8px;
      border-top: 1px dashed var(--border, var(--radar-border));
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      line-height: 1.45;
    }}

    .launch-note strong {{
      color: var(--foreground, var(--radar-fg));
    }}

    .empty-state {{
      padding: 14px 12px;
      border: 1px dashed var(--border, var(--radar-border));
      border-radius: var(--radar-radius-sm);
      background: var(--card, var(--radar-card));
      font-size: 12.5px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      line-height: 1.45;
    }}

    /* Responsive CSS diverging bar chart (keeps crisp >=12px text at 390px) */
    .div-chart {{
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}

    .div-axis {{
      display: grid;
      grid-template-columns: minmax(98px, 134px) minmax(0, 1fr) 82px;
      align-items: center;
      gap: 8px;
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      padding: 0 4px 4px;
    }}

    .div-axis-ticks {{
      position: relative;
      height: 16px;
      font-family: var(--font-mono, var(--radar-mono));
    }}

    .div-axis-tick {{
      position: absolute;
      top: 0;
      transform: translateX(-50%);
      line-height: 1;
    }}

    .div-row {{
      display: grid;
      grid-template-columns: minmax(98px, 134px) minmax(0, 1fr) 82px;
      align-items: center;
      gap: 8px;
      padding: 5px 4px;
      border-radius: 6px;
    }}

    .div-row:nth-child(even) {{
      background: var(--muted, var(--radar-muted));
    }}

    .div-name {{
      font-size: 12px;
      font-weight: 600;
      color: var(--foreground, var(--radar-fg));
      text-align: right;
      line-height: 1.25;
      overflow-wrap: anywhere;
    }}

    .div-track {{
      position: relative;
      height: 18px;
    }}

    .div-gridline {{
      position: absolute;
      top: 0;
      bottom: 0;
      width: 1px;
      background: var(--border, var(--radar-border));
    }}

    .div-zero {{
      background: var(--muted-foreground, var(--radar-muted-fg));
      width: 1.5px;
    }}

    .div-bar {{
      position: absolute;
      top: 2px;
      height: 14px;
      border-radius: 3px;
    }}

    .div-dot {{
      position: absolute;
      top: 50%;
      width: 9px;
      height: 9px;
      border-radius: 999px;
      transform: translate(-50%, -50%);
      background: var(--card, var(--radar-card));
      border: 2px solid var(--muted-foreground, var(--radar-muted-fg));
      z-index: 2;
    }}

    .div-val {{
      font-family: var(--font-mono, var(--radar-mono));
      font-size: 12px;
      color: var(--foreground, var(--radar-fg));
      text-align: right;
      white-space: nowrap;
    }}

    @media (max-width: 480px) {{
      .tablist {{
        display: flex;
        width: 100%;
      }}

      .tab-btn {{
        flex: 1 1 auto;
        text-align: center;
      }}

      .div-axis,
      .div-row {{
        grid-template-columns: minmax(0, 1fr) 74px;
        gap: 4px 8px;
      }}

      .div-axis-lead {{
        display: none;
      }}

      .div-axis-ticks {{
        grid-column: 1;
      }}

      .div-axis-spacer {{
        display: block;
      }}

      .div-name {{
        grid-column: 1 / -1;
        text-align: left;
      }}
    }}

    .table-wrap {{
      width: 100%;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
    }}

    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 12.5px;
    }}

    th {{
      text-align: left;
      font-size: 12px;
      font-weight: 600;
      letter-spacing: 0.02em;
      text-transform: uppercase;
      color: var(--muted-foreground, var(--radar-muted-fg));
      padding: 7px 8px;
      border-bottom: 1px solid var(--border, var(--radar-border));
      white-space: nowrap;
    }}

    td {{
      padding: 8px 8px;
      border-bottom: 1px solid var(--border, var(--radar-border));
      vertical-align: middle;
      color: var(--foreground, var(--radar-fg));
    }}

    tbody tr:last-child td {{
      border-bottom: 0;
    }}

    .align-right {{
      text-align: right;
    }}

    .entity-name {{
      font-weight: 600;
      color: var(--foreground, var(--radar-fg));
      white-space: nowrap;
    }}

    .entity-meta {{
      display: block;
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      font-weight: 400;
    }}

    .decay-badge {{
      display: inline-block;
      font-size: 12px;
      font-weight: 600;
      padding: 1px 6px;
      border-radius: 999px;
      white-space: nowrap;
      border: 1px solid transparent;
    }}

    .mini-spark {{
      width: 78px;
      height: 22px;
      display: block;
    }}

    /* Callout note */
    .insight-note {{
      margin-top: 12px;
      padding: 10px 12px;
      border-radius: var(--radar-radius-sm);
      border: 1px solid var(--border, var(--radar-border));
      background: var(--card, var(--radar-card));
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      line-height: 1.45;
    }}

    .insight-note strong {{
      color: var(--foreground, var(--radar-fg));
    }}

    /* Verbatim evidence quotes */
    .quotes-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      margin-top: 12px;
    }}

    @media (max-width: 700px) {{
      .quotes-grid {{
        grid-template-columns: minmax(0, 1fr);
      }}
    }}

    .quote-card {{
      border: 1px solid var(--border, var(--radar-border));
      border-radius: var(--radar-radius-sm);
      padding: 12px;
      background: var(--background, var(--radar-bg));
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}

    .quote-head {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      font-size: 12px;
    }}

    .quote-text {{
      margin: 0;
      font-size: 12.5px;
      color: var(--foreground, var(--radar-fg));
      line-height: 1.45;
      overflow-wrap: anywhere;
    }}

    .quote-meta {{
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
    }}

    /* Filter Toolbar & Signal Feed */
    .filter-bar {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px 16px;
      margin-bottom: 12px;
    }}

    .filter-group {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}

    .pill-btn {{
      appearance: none;
      border: 1px solid var(--border, var(--radar-border));
      background: var(--card, var(--radar-card));
      color: var(--muted-foreground, var(--radar-muted-fg));
      font: inherit;
      font-size: 12px;
      font-weight: 550;
      padding: 5px 11px;
      border-radius: 999px;
      cursor: pointer;
      transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
    }}

    .pill-btn:hover {{
      background: var(--accent, var(--radar-accent));
      color: var(--accent-foreground, var(--radar-accent-fg));
    }}

    .pill-btn[aria-pressed="true"] {{
      background: var(--primary, var(--radar-primary));
      color: var(--primary-foreground, var(--radar-primary-fg));
      border-color: var(--primary, var(--radar-primary));
    }}

    .sort-row {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}

    .sort-label {{
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
    }}

    .count-status {{
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      margin: 0 0 10px;
    }}

    .signals-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }}

    @media (max-width: 780px) {{
      .signals-grid {{
        grid-template-columns: minmax(0, 1fr);
      }}
    }}

    .signal-card {{
      background: var(--card, var(--radar-card));
      color: var(--card-foreground, var(--radar-card-fg));
      border: 1px solid var(--border, var(--radar-border));
      border-radius: var(--radius, var(--radar-radius));
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      min-width: 0;
    }}

    .signal-top {{
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 8px;
    }}

    .signal-tags {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 5px;
    }}

    .tag {{
      font-size: 12px;
      font-weight: 600;
      padding: 2px 8px;
      border-radius: 999px;
      border: 1px solid var(--border, var(--radar-border));
      background: var(--muted, var(--radar-muted));
      color: var(--foreground, var(--radar-fg));
      white-space: nowrap;
    }}

    .tag-profile {{
      font-weight: 500;
    }}

    .tag-new {{
      color: var(--radar-pos);
      background: var(--radar-pos-bg);
      border-color: var(--radar-pos-border);
    }}

    .tag-rising {{
      color: var(--radar-warn);
      background: var(--radar-warn-bg);
      border-color: var(--radar-warn-border);
    }}

    .score-pill {{
      font-family: var(--font-mono, var(--radar-mono));
      font-size: 12px;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 6px;
      white-space: nowrap;
      border: 1px solid var(--radar-info-border);
      background: var(--radar-info-bg);
      color: var(--radar-info);
    }}

    .signal-title {{
      margin: 0;
      font-size: 14px;
      font-weight: 650;
      line-height: 1.35;
      color: var(--foreground, var(--radar-fg));
      overflow-wrap: anywhere;
    }}

    .signal-title a {{
      color: inherit;
    }}

    .signal-title a:hover {{
      color: var(--radar-info);
    }}

    .signal-meta {{
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      display: flex;
      flex-wrap: wrap;
      gap: 4px 10px;
    }}

    .signal-fact,
    .signal-takeaway {{
      margin: 0;
      font-size: 12.5px;
      line-height: 1.48;
      color: var(--foreground, var(--radar-fg));
      overflow-wrap: anywhere;
    }}

    .signal-takeaway {{
      color: var(--muted-foreground, var(--radar-muted-fg));
      padding-top: 6px;
      border-top: 1px dashed var(--border, var(--radar-border));
    }}

    .signal-takeaway strong {{
      color: var(--foreground, var(--radar-fg));
    }}

    /* Methodology disclosure */
    details.methodology {{
      background: var(--card, var(--radar-card));
      border: 1px solid var(--border, var(--radar-border));
      border-radius: var(--radius, var(--radar-radius));
      padding: 14px 16px;
    }}

    details.methodology summary {{
      cursor: pointer;
      font-size: 13.5px;
      font-weight: 650;
      color: var(--foreground, var(--radar-fg));
      list-style-position: inside;
    }}

    .method-body {{
      margin-top: 12px;
      padding-top: 12px;
      border-top: 1px solid var(--border, var(--radar-border));
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px 18px;
      font-size: 12.2px;
      color: var(--muted-foreground, var(--radar-muted-fg));
    }}

    @media (max-width: 720px) {{
      .method-body {{
        grid-template-columns: minmax(0, 1fr);
      }}
    }}

    .method-body h3 {{
      margin: 0 0 4px;
      font-size: 12px;
      font-weight: 700;
      color: var(--foreground, var(--radar-fg));
    }}

    .method-body p,
    .method-body ul {{
      margin: 0;
      line-height: 1.5;
    }}

    .method-body ul {{
      padding-left: 16px;
    }}

    .enrichment-summary {{
      margin: 4px 0 0;
      padding: 10px 12px;
      border-radius: var(--radar-radius-sm);
      background: var(--muted, var(--radar-muted));
      border: 1px solid var(--border, var(--radar-border));
      font-size: 13px;
      color: var(--foreground, var(--radar-fg));
      line-height: 1.5;
    }}

    .footer-note {{
      font-size: 12px;
      color: var(--muted-foreground, var(--radar-muted-fg));
      padding-top: 8px;
      border-top: 1px solid var(--border, var(--radar-border));
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 6px 16px;
    }}

    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
      }}
    }}
  </style>
</head>
<body>
  <a class="skip-link" href="#signal-feed">Bỏ qua tới danh sách tín hiệu</a>

  <div class="radar-shell">
    <header class="masthead">
      <div class="masthead-top">
        <div class="brand-row">
          <span class="issue-pill"><span class="live-dot" aria-hidden="true"></span>Radar Số #{issue_num}</span>
          <h1>Personal Tech &amp; Sentiment Radar</h1>
        </div>
        <span class="masthead-date">Kỳ dữ liệu: {html.escape(meta['windowLabel'])}</span>
      </div>
      <p class="provenance">
        <strong>Nguồn xác minh ({html.escape(meta['runDateVi'])}):</strong> HN Algolia API exact-match (<span class="mono">typoTolerance=false</span>, 4 tuần W1–W4), GitHub Trending Monthly, Hugging Face Daily Papers. Đối chiếu sentiment lab/model từ <a href="https://www.adriankrebs.ch/hn-lab-sentiment/" target="_blank" rel="noopener noreferrer">hn-lab-sentiment</a>{html.escape(sent_upd_text)}. <strong>Lưu ý:</strong> W4* mới chạy <strong>{w4_days} ngày</strong>.{enriched_by_html}
      </p>{summary_vi_html}
    </header>

    <section aria-labelledby="kpi-heading">
      <div class="section-head">
        <div>
          <p class="section-kicker">Executive Signal Strip</p>
          <h2 id="kpi-heading" class="section-title">Biến động nổi bật kỳ {html.escape(meta['currMonthFull'])}</h2>
        </div>
        <p class="section-sub">Dữ liệu thực tế · Tách riêng hãng, model &amp; công cụ</p>
      </div>
      <div id="kpi-strip" class="kpi-grid"></div>
    </section>

    <section class="panel" aria-labelledby="obs-heading">
      <div class="tabs-bar">
        <div>
          <p class="section-kicker">Sentiment &amp; Volume Observatory</p>
          <h2 id="obs-heading" class="section-title">Theo dõi cảm xúc hãng vs độ bền sau ra mắt</h2>
        </div>
        <div class="tablist" role="tablist" aria-label="Góc nhìn dữ liệu">
          <button
            id="tab-labs"
            class="tab-btn"
            role="tab"
            type="button"
            aria-selected="true"
            aria-controls="panel-labs"
            tabindex="0">AI Labs &amp; Model Decay</button>
          <button
            id="tab-agents"
            class="tab-btn"
            role="tab"
            type="button"
            aria-selected="false"
            aria-controls="panel-agents"
            tabindex="-1">Coding Agents &amp; Local Engines</button>
        </div>
      </div>

      <div id="panel-labs" role="tabpanel" aria-labelledby="tab-labs">
        <div class="obs-grid">
          <div class="subcard">
            <h3 class="subcard-title">Net Sentiment hãng trên HN ({html.escape(meta['prevMonthLabel'])} → {html.escape(meta['currMonthLabel'])})</h3>
            <p class="subcard-note">Điểm ròng = % tích cực − % tiêu cực (<a href="https://www.adriankrebs.ch/hn-lab-sentiment/" target="_blank" rel="noopener noreferrer">hn-lab-sentiment</a>{html.escape(sent_upd_text)}).</p>
            <div class="legend-inline">
              <span class="legend-item"><span class="swatch-ring"></span>{html.escape(meta['prevMonthLabel'])}</span>
              <span class="legend-item"><span class="swatch" style="background:var(--radar-pos);"></span>{html.escape(meta['currMonthLabel'])} dương</span>
              <span class="legend-item"><span class="swatch" style="background:var(--radar-neg);"></span>{html.escape(meta['currMonthLabel'])} âm</span>
            </div>
            <div id="lab-chart-wrap" class="div-chart"></div>
          </div>

          <div class="subcard">
            <h3 class="subcard-title">Post-Launch Model Decay (sau ra mắt ≥ 1 tháng)</h3>
            <p class="subcard-note">Lát cắt 15 ngày sau launch vs kỳ gần nhất (bảng post-launch decay tách biệt hoàn toàn với cửa sổ 45 ngày đầu).</p>
            <div id="decay-wrap"></div>
            <div id="launch-highlights-wrap"></div>
          </div>
        </div>

        <div id="insight-note" class="insight-note"></div>
      </div>

      <div id="panel-agents" role="tabpanel" aria-labelledby="tab-agents" hidden>
        <div class="subcard">
          <h3 class="subcard-title">Lượng comment HN khớp chính xác theo tuần (W1–W4*)</h3>
          <p class="subcard-note">Query exact-phrase với <span class="mono">typoTolerance=false</span> &amp; <span class="mono">restrictSearchableAttributes=comment_text</span>. W4* mới tính {w4_days} ngày.</p>
          <div id="volume-wrap"></div>
        </div>

        <h3 class="subcard-title" style="margin:16px 0 4px;">Bằng chứng trích dẫn nguyên văn từ HN</h3>
        <p class="subcard-note" style="margin-bottom:0;">Mẫu bình luận gần nhất lấy trực tiếp qua Algolia exact-match kèm liên kết gốc.</p>
        <div id="quotes-grid" class="quotes-grid"></div>
      </div>
    </section>

    <section id="signal-feed" aria-labelledby="feed-heading">
      <div class="section-head">
        <div>
          <p class="section-kicker">Horizon-Style Ranked Briefing</p>
          <h2 id="feed-heading" class="section-title">{total_signals} tín hiệu cân bằng quota (tối đa 4 / niche)</h2>
        </div>
        <p class="section-sub">Mỗi tín hiệu tách rõ <strong>Dữ liệu gốc</strong> vs <strong>Góc nhìn / Khuyến nghị</strong></p>
      </div>

      <div class="filter-bar">
        <div id="niche-filters" class="filter-group" role="group" aria-label="Lọc theo niche">
          <button class="pill-btn" type="button" data-niche="all" aria-pressed="true">Tất cả ({total_signals})</button>
          <button class="pill-btn" type="button" data-niche="agents" aria-pressed="false">Coding Agents ({nc['agents']})</button>
          <button class="pill-btn" type="button" data-niche="local" aria-pressed="false">Local LLM ({nc['local']})</button>
          <button class="pill-btn" type="button" data-niche="labs" aria-pressed="false">AI Labs ({nc['labs']})</button>
          <button class="pill-btn" type="button" data-niche="security" aria-pressed="false">Infra &amp; Security ({nc['security']})</button>
        </div>

        <div class="sort-row" role="group" aria-label="Sắp xếp tín hiệu">
          <span class="sort-label">Sắp xếp:</span>
          <button class="pill-btn" type="button" data-sort="score" aria-pressed="true">Điểm Rubric</button>
          <button class="pill-btn" type="button" data-sort="date" aria-pressed="false">Mới nhất</button>
        </div>
      </div>

      <p id="count-status" class="count-status" aria-live="polite">Hiển thị {total_signals} / {total_signals} tín hiệu</p>
      <div id="signals-grid" class="signals-grid"></div>
    </section>

    <details class="methodology">
      <summary>Phương pháp, truy vấn &amp; thang điểm Horizon Rubric (0–10)</summary>
      <div class="method-body">
        <div>
          <h3>1. Phạm vi &amp; vệ sinh truy vấn</h3>
          <p>Thu thập tự động không phụ thuộc bên ngoài (Python stdlib + SQLite). Trên HN Algolia, toàn bộ volume thực thể dùng cụm ngoặc kép exact-match, <span class="mono">typoTolerance=false</span> và <span class="mono">restrictSearchableAttributes=comment_text</span> để loại nhiễu từ đồng âm.</p>
        </div>
        <div>
          <h3>2. Lưu ý tuần chưa khép (W4*)</h3>
          <p>W1, W2, W3 là các khối 7.00 ngày đầy đủ; riêng W4* mới trôi qua chính xác <strong>{w4_days} ngày</strong> tính đến mốc thu thập ({html.escape(meta['createdAt'])}). Số liệu giữ nguyên raw để tránh suy diễn phóng đại cuối kỳ.</p>
        </div>
        <div>
          <h3>3. Quota &amp; Processing Profiles</h3>
          <p>Áp dụng nguyên tắc Horizon: cân bằng chặt <strong>tối đa 4 tín hiệu / niche</strong> để tránh drama từ một mảng nuốt mất các niche khác. Mỗi thẻ gắn đúng 1 trong 4 profile: <em>Policy &amp; Trust</em>, <em>Engine / OSS</em>, <em>Research</em>, hoặc <em>Security Advisory</em>, kèm nhãn <em>NEW</em> / <em>RISING</em> đối chiếu với lịch sử SQLite.</p>
        </div>
        <div>
          <h3>4. Trọng số chấm Rubric (0–10)</h3>
          <ul>
            <li><strong>Độ mới &amp; bước ngoặt (30%):</strong> bản phát hành, sự cố, thay đổi kiến trúc/chính sách.</li>
            <li><strong>Độ sâu kỹ thuật (25%):</strong> số đo benchmark, code/paper, chi tiết vận hành thực tế.</li>
            <li><strong>Tốc độ thảo luận (25%):</strong> HN points/comments, GitHub stars/kỳ, HF upvotes.</li>
            <li><strong>Độ khớp 4 niche (20%):</strong> mức độ áp dụng trực tiếp cho workflow dev/AI/infra.</li>
          </ul>
        </div>
      </div>
    </details>

    <footer class="footer-note">
      <span>Personal Tech &amp; Sentiment Radar · Số #{issue_num} · Tự chứa 100%, không gọi mạng ngoài</span>
      <span>Kỳ {html.escape(meta['windowLabel'])} · Tách rõ Fact / Inference · SQLite Diff</span>
    </footer>
  </div>

  <script id="radar-data" type="application/json">{embedded_json}</script>
  <script>
    (() => {{
      const SVG_NS = "http://www.w3.org/2000/svg";
      const dataNode = document.getElementById("radar-data");
      const DATA = JSON.parse(dataNode ? dataNode.textContent : "{{}}");

      function fmtSigned(n) {{
        if (n > 0) return `+${{n}}`;
        if (n < 0) return `\u2212${{Math.abs(n)}}`;
        return "0";
      }}

      function safeHref(raw) {{
        if (typeof raw !== "string") return "#";
        const trimmed = raw.trim();
        if (trimmed.startsWith("https://") || trimmed.startsWith("http://")) {{
          return trimmed;
        }}
        return "#";
      }}

      function el(tag, attrs = {{}}, children = []) {{
        const node = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs)) {{
          if (v === null || v === undefined) continue;
          if (k === "class") node.className = String(v);
          else if (k === "text") node.textContent = String(v);
          else if (k === "style") node.setAttribute("style", String(v));
          else node.setAttribute(k, String(v));
        }}
        for (const child of children) {{
          if (child === null || child === undefined) continue;
          node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
        }}
        return node;
      }}

      function svgEl(tag, attrs = {{}}) {{
        const node = document.createElementNS(SVG_NS, tag);
        for (const [k, v] of Object.entries(attrs)) {{
          node.setAttribute(k, String(v));
        }}
        return node;
      }}

      function buildSparkline(values, color, width, height, gradId) {{
        const padX = 3;
        const padY = 4;
        const safeVals = values.length >= 2 ? values : [values[0] || 0, values[0] || 0];
        const min = Math.min(...safeVals);
        const max = Math.max(...safeVals);
        const range = max - min || 1;
        const pts = safeVals.map((v, i) => {{
          const x = padX + (i / (safeVals.length - 1)) * (width - padX * 2);
          const y = height - padY - ((v - min) / range) * (height - padY * 2);
          return [x, y];
        }});

        const lineD = pts.map(([x, y], i) => `${{i === 0 ? "M" : "L"}}${{x.toFixed(1)}},${{y.toFixed(1)}}`).join(" ");
        const areaD = `${{lineD}} L${{pts[pts.length - 1][0].toFixed(1)}},${{height}} L${{pts[0][0].toFixed(1)}},${{height}} Z`;

        const svg = svgEl("svg", {{
          viewBox: `0 0 ${{width}} ${{height}}`,
          preserveAspectRatio: "none",
          "aria-hidden": "true"
        }});

        if (gradId) {{
          const defs = svgEl("defs");
          const lg = svgEl("linearGradient", {{ id: gradId, x1: "0", y1: "0", x2: "0", y2: "1" }});
          lg.appendChild(svgEl("stop", {{ offset: "0%", "stop-color": color, "stop-opacity": "0.24" }}));
          lg.appendChild(svgEl("stop", {{ offset: "100%", "stop-color": color, "stop-opacity": "0.02" }}));
          defs.appendChild(lg);
          svg.appendChild(defs);
          svg.appendChild(svgEl("path", {{ d: areaD, fill: `url(#${{gradId}})` }}));
        }}

        svg.appendChild(svgEl("path", {{
          d: lineD,
          fill: "none",
          stroke: color,
          "stroke-width": gradId ? "2" : "1.8",
          "stroke-linecap": "round",
          "stroke-linejoin": "round"
        }}));

        const last = pts[pts.length - 1];
        svg.appendChild(svgEl("circle", {{
          cx: last[0].toFixed(1),
          cy: last[1].toFixed(1),
          r: gradId ? "2.8" : "2.1",
          fill: color
        }}));

        return svg;
      }}

      // 1. KPI Strip
      const kpiStrip = document.getElementById("kpi-strip");
      const kpis = Array.isArray(DATA.kpis) ? DATA.kpis : [];
      if (kpis.length === 0) {{
        kpiStrip.appendChild(el("div", {{ class: "empty-state", text: "Chưa có dữ liệu KPI cho kỳ này." }}));
      }} else {{
        kpis.forEach((k) => {{
          let visual;
          if (Array.isArray(k.bars) && k.bars.length > 0) {{
            visual = el(
              "div",
              {{
                class: "kpi-bars",
                role: "img",
                "aria-label": k.bars.map((b) => `${{b.name}} ${{b.label}}`).join(" so với ")
              }},
              k.bars.map((b, idx) =>
                el("div", {{ class: "kpi-bar-row" }}, [
                  el("span", {{ class: "kpi-bar-name", text: b.name }}),
                  el("div", {{ class: "kpi-bar-track" }}, [
                    el("div", {{
                      class: "kpi-bar-fill",
                      style: `width:${{Math.max(4, Math.round((b.val / (b.max || 1)) * 100))}}%;opacity:${{idx === 0 ? "1" : "0.55"}}`
                    }})
                  ]),
                  el("span", {{ class: "mono num", style: "text-align:right;", text: b.label }})
                ])
              )
            );
          }} else if (Array.isArray(k.series) && k.series.length >= 2) {{
            visual = buildSparkline(k.series, k.color || "var(--radar-info)", 220, 40, `spark-grad-${{k.id}}`);
            visual.classList.add("kpi-spark");
          }} else {{
            visual = el("div", {{ class: "kpi-empty-visual", text: "Chưa đủ chuỗi thời gian" }});
          }}

          kpiStrip.appendChild(
            el("article", {{ class: "kpi-card" }}, [
              el("div", {{ class: "kpi-top" }}, [
                el("div", {{ class: "kpi-head-text" }}, [
                  el("div", {{ class: "kpi-label", text: k.label }}),
                  el("div", {{ class: "kpi-sub", text: k.sub }})
                ]),
                el("span", {{ class: `delta-pill delta-${{k.tone || "info"}} num`, text: k.delta }})
              ]),
              el("div", {{ class: "kpi-value num", text: k.value }}),
              el("div", {{ class: "kpi-spark-label", text: k.chartLabel }}),
              visual,
              el("div", {{ class: "kpi-foot", text: k.foot }})
            ])
          );
        }});
      }}

      // 2. Responsive CSS Diverging Horizontal Bar Chart for Labs
      const labChartWrap = document.getElementById("lab-chart-wrap");
      const labs = Array.isArray(DATA.labSentiment) ? DATA.labSentiment : [];
      if (labs.length === 0) {{
        labChartWrap.appendChild(
          el("div", {{
            class: "empty-state",
            text: "Nguồn hn-lab-sentiment tạm trống hoặc thay đổi cấu trúc trong lần thu thập này."
          }})
        );
      }} else {{
        const allVals = labs.flatMap((d) => [d.prev, d.curr]);
        const minV = Math.min(-40, Math.floor(Math.min(...allVals) / 10) * 10);
        const maxV = Math.max(10, Math.ceil(Math.max(...allVals) / 10) * 10);
        const pctOf = (v) => ((v - minV) / (maxV - minV)) * 100;
        const zeroPct = pctOf(0);
        const midNeg = Math.round(minV / 2 / 10) * 10;
        const ticks = Array.from(new Set([minV, midNeg, 0, maxV])).sort((a, b) => a - b);

        const ticksRow = el("div", {{ class: "div-axis-ticks", "aria-hidden": "true" }});
        ticks.forEach((tick) => {{
          ticksRow.appendChild(
            el("span", {{
              class: "div-axis-tick",
              "data-tick": String(tick),
              style: `left:${{pctOf(tick).toFixed(2)}}%;`,
              text: fmtSigned(tick)
            }})
          );
        }});

        labChartWrap.appendChild(
          el("div", {{ class: "div-axis" }}, [
            el("span", {{ class: "div-axis-lead" }}),
            ticksRow,
            el("span", {{ class: "div-axis-spacer" }})
          ])
        );

        const prevLbl = (DATA.meta && DATA.meta.prevMonthLabel) || "Kỳ trước";
        const currLbl = (DATA.meta && DATA.meta.currMonthLabel) || "Kỳ này";

        labs.forEach((d) => {{
          const leftPct = d.curr >= 0 ? zeroPct : pctOf(d.curr);
          const widthPct = Math.max(1.2, Math.abs(pctOf(d.curr) - zeroPct));
          const track = el("div", {{
            class: "div-track",
            role: "img",
            "aria-label": `${{d.name}}: ${{prevLbl}} ${{fmtSigned(d.prev)}}, ${{currLbl}} ${{fmtSigned(d.curr)}}`
          }});

          ticks.forEach((tick) => {{
            track.appendChild(
              el("span", {{
                class: `div-gridline${{tick === 0 ? " div-zero" : ""}}`,
                style: `left:${{pctOf(tick).toFixed(2)}}%;`
              }})
            );
          }});

          track.appendChild(
            el("span", {{
              class: "div-bar",
              style: `left:${{leftPct.toFixed(2)}}%;width:${{widthPct.toFixed(2)}}%;background:${{d.curr >= 0 ? "var(--radar-pos)" : "var(--radar-neg)"}};opacity:0.9;`
            }})
          );

          track.appendChild(
            el("span", {{
              class: "div-dot",
              style: `left:${{pctOf(d.prev).toFixed(2)}}%;`,
              title: `${{prevLbl}}: ${{fmtSigned(d.prev)}}`
            }})
          );

          labChartWrap.appendChild(
            el("div", {{ class: "div-row" }}, [
              el("span", {{ class: "div-name", text: d.name }}),
              track,
              el("span", {{ class: "div-val num", text: `${{fmtSigned(d.prev)}} → ${{fmtSigned(d.curr)}}` }})
            ])
          );
        }});
      }}

      // 3. Post-Launch Model Decay Table & 45-day Highlights
      const decayWrap = document.getElementById("decay-wrap");
      const decays = Array.isArray(DATA.modelDecay) ? DATA.modelDecay : [];
      if (decays.length === 0) {{
        decayWrap.appendChild(
          el("div", {{
            class: "empty-state",
            text: "Chưa có dữ liệu bảng Post-Launch Model Decay từ hn-lab-sentiment."
          }})
        );
      }} else {{
        const tbody = el("tbody", {{ id: "decay-tbody" }});
        decays.forEach((m) => {{
          const cls = m.delta >= 5 ? "delta-pos" : (m.delta <= -15 ? "delta-neg" : "delta-info");
          tbody.appendChild(
            el("tr", {{}}, [
              el("td", {{}}, [
                el("span", {{ class: "entity-name", text: m.model }}),
                el("span", {{ class: "entity-meta", text: m.note }})
              ]),
              el("td", {{ class: "align-right mono num", text: `${{fmtSigned(m.launch)}} → ${{fmtSigned(m.latest)}}` }}),
              el("td", {{ class: "align-right" }}, [
                el("span", {{ class: `decay-badge ${{cls}} mono num`, text: fmtSigned(m.delta) }})
              ]),
              el("td", {{ class: "align-right mono num", text: Number(m.ratings).toLocaleString("en-US") }})
            ])
          );
        }});

        const table = el("table", {{}}, [
          el("caption", {{ class: "sr-only", text: "Bảng biến động sentiment model sau khi ra mắt từ 1 tháng trở lên" }}),
          el("thead", {{}}, [
            el("tr", {{}}, [
              el("th", {{ scope: "col", text: "Model" }}),
              el("th", {{ scope: "col", class: "align-right", text: "Launch → Mới" }}),
              el("th", {{ scope: "col", class: "align-right", text: "Δ" }}),
              el("th", {{ scope: "col", class: "align-right", text: "Ratings" }})
            ])
          ]),
          tbody
        ]);
        decayWrap.appendChild(el("div", {{ class: "table-wrap" }}, [table]));
      }}

      const launchWrap = document.getElementById("launch-highlights-wrap");
      const launches = Array.isArray(DATA.launchHighlights) ? DATA.launchHighlights : [];
      if (launches.length > 0) {{
        const itemsText = launches.slice(0, 4).map((h) => {{
          const dPart = (h.delta !== null && h.delta !== undefined) ? `, Δ ${{fmtSigned(h.delta)}}` : "";
          return `${{h.model}} (${{h.release}}, ${{h.ratings}} ratings): ${{fmtSigned(h.net)}}${{dPart}}`;
        }}).join(" · ");
        launchWrap.appendChild(
          el("p", {{ class: "launch-note" }}, [
            el("strong", {{ text: "Cửa sổ 45 ngày đầu sau launch (tách riêng, không trộn vào bảng decay): " }}),
            itemsText
          ])
        );
      }}

      const insightEl = document.getElementById("insight-note");
      insightEl.appendChild(el("strong", {{ text: "Nhận định tách biệt dữ liệu (Inference): " }}));
      insightEl.appendChild(document.createTextNode(DATA.insightNote || ""));

      // 4. Volume Trajectory Table
      const volumeWrap = document.getElementById("volume-wrap");
      const volRows = Array.isArray(DATA.volumeRows) ? DATA.volumeRows : [];
      if (volRows.length === 0) {{
        volumeWrap.appendChild(
          el("div", {{
            class: "empty-state",
            text: "Chưa có dữ liệu lưu lượng comment HN theo tuần cho kỳ này."
          }})
        );
      }} else {{
        const tbody = el("tbody", {{ id: "volume-tbody" }});
        volRows.forEach((r) => {{
          const spark = buildSparkline(r.w, r.color || "var(--radar-info)", 78, 22, null);
          spark.classList.add("mini-spark");
          tbody.appendChild(
            el("tr", {{}}, [
              el("td", {{}}, [
                el("span", {{ class: "entity-name", text: r.name }}),
                el("span", {{ class: "entity-meta", text: r.group }})
              ]),
              el("td", {{ class: "align-right mono num", text: Number(r.w[0]).toLocaleString("en-US") }}),
              el("td", {{ class: "align-right mono num", text: Number(r.w[1]).toLocaleString("en-US") }}),
              el("td", {{ class: "align-right mono num", text: Number(r.w[2]).toLocaleString("en-US") }}),
              el("td", {{ class: "align-right mono num", text: Number(r.w[3]).toLocaleString("en-US") }}),
              el("td", {{ class: "align-right mono num", style: "font-weight:700;", text: Number(r.total).toLocaleString("en-US") }}),
              el("td", {{ class: "align-right" }}, [
                el("span", {{ class: `decay-badge delta-${{r.tone || "info"}} mono num`, text: r.pct }})
              ]),
              el("td", {{}}, [spark])
            ])
          );
        }});

        const table = el("table", {{}}, [
          el("caption", {{ class: "sr-only", text: "Bảng lưu lượng comment HN theo tuần cho Coding Agents và Local Inference Engines" }}),
          el("thead", {{}}, [
            el("tr", {{}}, [
              el("th", {{ scope: "col", text: "Nhóm / Công cụ" }}),
              el("th", {{ scope: "col", class: "align-right", text: "W1" }}),
              el("th", {{ scope: "col", class: "align-right", text: "W2" }}),
              el("th", {{ scope: "col", class: "align-right", text: "W3" }}),
              el("th", {{ scope: "col", class: "align-right", text: "W4*" }}),
              el("th", {{ scope: "col", class: "align-right", text: "Tổng" }}),
              el("th", {{ scope: "col", class: "align-right", text: "Nửa sau vs đầu" }}),
              el("th", {{ scope: "col", text: "Nhịp 4 tuần" }})
            ])
          ]),
          tbody
        ]);
        volumeWrap.appendChild(el("div", {{ class: "table-wrap" }}, [table]));
      }}

      // 5. Verbatim HN Quotes
      const quotesGrid = document.getElementById("quotes-grid");
      const quotes = Array.isArray(DATA.quotes) ? DATA.quotes : [];
      if (quotes.length === 0) {{
        quotesGrid.appendChild(
          el("div", {{
            class: "empty-state",
            text: "Chưa thu thập được mẫu comment nguyên văn từ HN trong kỳ này."
          }})
        );
      }} else {{
        quotes.forEach((q) => {{
          quotesGrid.appendChild(
            el("article", {{ class: "quote-card", "data-sentiment": q.sentiment || "neutral" }}, [
              el("div", {{ class: "quote-head" }}, [
                el("span", {{ class: `delta-pill delta-${{q.tone || "info"}}`, text: q.tag }}),
                el("a", {{
                  class: "mono num",
                  href: safeHref(q.url || `https://news.ycombinator.com/item?id=${{q.id}}`),
                  target: "_blank",
                  rel: "noopener noreferrer",
                  text: `#${{q.id}} ↗`
                }})
              ]),
              el("p", {{ class: "quote-text", text: q.text }}),
              el("span", {{ class: "quote-meta", text: `${{q.author}} · ${{q.date}}` }})
            ])
          );
        }});
      }}

      // 6. ARIA Tabs + Keyboard Navigation + Dynamic H2
      const obsHeading = document.getElementById("obs-heading");
      const TAB_HEADINGS = {{
        "tab-labs": "Theo dõi cảm xúc hãng vs độ bền sau ra mắt",
        "tab-agents": "Lưu lượng thảo luận Coding Agents & Local Engines"
      }};
      const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
      const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));

      function activateTab(targetTab, focusTab = false) {{
        tabs.forEach((tab) => {{
          const selected = tab === targetTab;
          tab.setAttribute("aria-selected", String(selected));
          tab.setAttribute("tabindex", selected ? "0" : "-1");
        }});
        panels.forEach((panel) => {{
          panel.hidden = panel.id !== targetTab.getAttribute("aria-controls");
        }});
        if (TAB_HEADINGS[targetTab.id]) {{
          obsHeading.textContent = TAB_HEADINGS[targetTab.id];
        }}
        if (focusTab) targetTab.focus();
      }}

      tabs.forEach((tab, idx) => {{
        tab.addEventListener("click", () => activateTab(tab, false));
        tab.addEventListener("keydown", (e) => {{
          if (e.key === "ArrowRight") {{
            e.preventDefault();
            activateTab(tabs[(idx + 1) % tabs.length], true);
          }} else if (e.key === "ArrowLeft") {{
            e.preventDefault();
            activateTab(tabs[(idx - 1 + tabs.length) % tabs.length], true);
          }} else if (e.key === "Home") {{
            e.preventDefault();
            activateTab(tabs[0], true);
          }} else if (e.key === "End") {{
            e.preventDefault();
            activateTab(tabs[tabs.length - 1], true);
          }}
        }});
      }});

      // 7. Signal Feed Filtering & Sorting
      let currentNiche = "all";
      let currentSort = "score";
      const signals = Array.isArray(DATA.signals) ? DATA.signals : [];
      const signalsGrid = document.getElementById("signals-grid");
      const countStatus = document.getElementById("count-status");
      const filterBtns = Array.from(document.querySelectorAll("[data-niche]"));
      const sortBtns = Array.from(document.querySelectorAll("[data-sort]"));

      function renderSignals() {{
        const list = signals
          .filter((s) => currentNiche === "all" || s.niche === currentNiche)
          .slice()
          .sort((a, b) => {{
            if (currentSort === "date") {{
              return String(b.date).localeCompare(String(a.date)) || b.score - a.score;
            }}
            return b.score - a.score || String(b.date).localeCompare(String(a.date));
          }});

        signalsGrid.replaceChildren();
        if (list.length === 0) {{
          signalsGrid.appendChild(
            el("div", {{
              class: "empty-state",
              text: "Không có tín hiệu nào khớp bộ lọc hiện tại."
            }})
          );
        }} else {{
          list.forEach((s) => {{
            const tags = [
              el("span", {{ class: "tag", text: s.nicheLabel }}),
              el("span", {{ class: "tag tag-profile", text: s.profile }})
            ];
            if (s.badge === "NEW") {{
              tags.push(el("span", {{ class: "tag tag-new", text: "NEW" }}));
            }} else if (s.badge === "RISING") {{
              tags.push(el("span", {{ class: "tag tag-rising", text: "RISING" }}));
            }}

            signalsGrid.appendChild(
              el("article", {{ class: "signal-card", "data-item-niche": s.niche }}, [
                el("div", {{ class: "signal-top" }}, [
                  el("div", {{ class: "signal-tags" }}, tags),
                  el("span", {{ class: "score-pill num", text: `${{Number(s.score).toFixed(1)}}/10` }})
                ]),
                el("h3", {{ class: "signal-title" }}, [
                  el("a", {{
                    href: safeHref(s.url),
                    target: "_blank",
                    rel: "noopener noreferrer",
                    text: s.title
                  }})
                ]),
                el("div", {{ class: "signal-meta" }}, [
                  el("span", {{ class: "mono num", text: s.dateLabel }}),
                  el("span", {{ text: s.source }}),
                  el("span", {{ class: "num", style: "font-weight:600;", text: s.metric }})
                ]),
                el("p", {{ class: "signal-fact" }}, [
                  el("strong", {{ text: "Dữ liệu: " }}),
                  s.fact
                ]),
                el("p", {{ class: "signal-takeaway" }}, [
                  el("strong", {{ text: "Góc nhìn: " }}),
                  s.takeaway
                ])
              ])
            );
          }});
        }}

        countStatus.textContent = `Hiển thị ${{list.length}} / ${{signals.length}} tín hiệu`;
      }}

      filterBtns.forEach((btn) => {{
        btn.addEventListener("click", () => {{
          currentNiche = btn.getAttribute("data-niche") || "all";
          filterBtns.forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
          renderSignals();
        }});
      }});

      sortBtns.forEach((btn) => {{
        btn.addEventListener("click", () => {{
          currentSort = btn.getAttribute("data-sort") || "score";
          sortBtns.forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
          renderSignals();
        }});
      }});

      renderSignals();
    }})();
  </script>
</body>
</html>
"""


def write_html_outputs(
    snapshot: dict[str, Any],
    *,
    docs_dir: str | Path = "docs",
    run_date: str | None = None,
) -> tuple[Path, Path, Path]:
    """Write docs/inline/latest.html, docs/issues/YYYY-MM-DD.html, and fallback docs/index.html.

    Never overwrites a Vite-built docs/index.html when docs/assets/ already exists.
    """
    docs = Path(docs_dir)
    issues_dir = docs / "issues"
    inline_dir = docs / "inline"
    issues_dir.mkdir(parents=True, exist_ok=True)
    inline_dir.mkdir(parents=True, exist_ok=True)

    date_str = run_date or str(snapshot["run"]["run_date"])
    html_content = render_html(snapshot)

    inline_path = inline_dir / "latest.html"
    issue_path = issues_dir / f"{date_str}.html"
    index_path = docs / "index.html"

    inline_path.write_text(html_content, encoding="utf-8")
    issue_path.write_text(html_content, encoding="utf-8")

    assets_dir = docs / "assets"
    has_vite_bundle = assets_dir.is_dir() and any(assets_dir.iterdir())
    if not has_vite_bundle or not index_path.exists():
        index_path.write_text(html_content, encoding="utf-8")

    return index_path, issue_path, inline_path
