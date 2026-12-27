"""Structured JSON data export for the Knowns UI React dashboard."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from radar.models import NICHES, TONE_TO_SENTIMENT
from radar.render_html import (
    _build_insight_note,
    _build_kpis,
    _build_lab_rows,
    _build_volume_map,
    _format_month_label,
    _format_month_short,
    _format_vi_date,
    _select_model_decay_rows,
)

_RUBRIC_CRITERIA: tuple[tuple[str, str, float], ...] = (
    ("novelty", "Độ mới", 0.30),
    ("technical_depth", "Độ sâu kỹ thuật", 0.25),
    ("community_velocity", "Tốc độ thảo luận", 0.25),
    ("niche_fit", "Độ khớp niche", 0.20),
)

_NICHE_LABELS: dict[str, str] = {
    "agents": "Coding Agents",
    "local": "Local LLM",
    "labs": "AI Labs",
    "security": "Infra & Security",
}

_GROUP_LABELS: dict[str, str] = {
    "labs": "AI Labs",
    "agents": "Coding Agents",
    "local": "Local Engines",
}

_SOURCE_LABELS: dict[str, str] = {
    "hn_volumes": "HN Volume (Algolia)",
    "hn_stories": "HN Top Stories",
    "hn_comments": "HN Verbatim Comments",
    "github_trending": "GitHub Trending",
    "hf_papers": "HF Daily Papers",
    "hn_sentiment": "hn-lab-sentiment",
    "fixture": "Offline Fixture",
}


def _compute_eval_bucket(
    bucket_id: str,
    label: str,
    signals: list[dict[str, Any]],
) -> dict[str, Any]:
    count = len(signals)
    if count == 0:
        return {
            "id": bucket_id,
            "label": label,
            "count": 0,
            "score": 0.0,
            "criteria": [
                {
                    "key": key,
                    "label": crit_label,
                    "weight": weight,
                    "score": 0.0,
                }
                for key, crit_label, weight in _RUBRIC_CRITERIA
            ],
        }

    criteria_out: list[dict[str, Any]] = []
    weighted_sum = 0.0
    for key, crit_label, weight in _RUBRIC_CRITERIA:
        vals = [float(s.get(key) or 0.0) for s in signals]
        avg_100 = round((sum(vals) / count) * 10.0, 1)
        weighted_sum += avg_100 * weight
        criteria_out.append(
            {
                "key": key,
                "label": crit_label,
                "weight": weight,
                "score": avg_100,
            }
        )

    return {
        "id": bucket_id,
        "label": label,
        "count": count,
        "score": round(min(100.0, max(0.0, weighted_sum)), 1),
        "criteria": criteria_out,
    }


def _build_source_health(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    run = snapshot["run"]
    raw_status = dict((run.get("meta") or {}).get("source_status") or {})
    warnings = [str(w) for w in run.get("warnings", [])]

    signals = snapshot.get("signals", [])
    vol_count = len(snapshot.get("entity_volumes", []))
    comment_count = len(snapshot.get("comments", []))
    lab_count = len(snapshot.get("lab_sentiments", []))
    decay_count = len(snapshot.get("model_decays", [])) + len(snapshot.get("launch_highlights", []))

    hn_story_count = sum(
        1 for s in signals if isinstance(s.get("raw"), dict) and s["raw"].get("origin") == "hn"
    )
    gh_count = sum(
        1 for s in signals if isinstance(s.get("raw"), dict) and s["raw"].get("origin") == "github_trending"
    )
    hf_count = sum(
        1 for s in signals if isinstance(s.get("raw"), dict) and s["raw"].get("origin") == "hf_papers"
    )

    counts_map: dict[str, int] = {
        "hn_volumes": vol_count,
        "hn_stories": hn_story_count,
        "hn_comments": comment_count,
        "github_trending": gh_count,
        "hf_papers": hf_count,
        "hn_sentiment": lab_count + decay_count,
        "fixture": len(signals),
    }

    warn_match_tokens: dict[str, tuple[str, ...]] = {
        "hn_volumes": ("hn volume",),
        "hn_stories": ("hn story",),
        "hn_comments": ("hn quote", "hn comment"),
        "github_trending": ("github",),
        "hf_papers": ("hf ", "hugging face", "paper"),
        "hn_sentiment": ("sentiment", "adriankrebs", "decay"),
    }

    keys = list(raw_status.keys()) if raw_status else [
        "hn_volumes",
        "hn_stories",
        "hn_comments",
        "github_trending",
        "hf_papers",
        "hn_sentiment",
    ]

    items: list[dict[str, Any]] = []
    for key in keys:
        matched_warn = next(
            (
                w
                for w in warnings
                if any(tok in w.lower() for tok in warn_match_tokens.get(key, (key,)))
            ),
            None,
        )
        cnt = counts_map.get(key, 0)
        status = str(raw_status.get(key) or ("ok" if cnt > 0 and not matched_warn else ("degraded" if cnt > 0 else "failed")))
        items.append(
            {
                "id": key,
                "label": _SOURCE_LABELS.get(key, key),
                "status": status,
                "count": cnt,
                "warning": matched_warn,
            }
        )
    return items


def build_json_payload(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Build the complete structured JSON payload for docs/data/latest.json."""
    run = snapshot["run"]
    raw_signals = snapshot.get("signals", [])
    vol_rows_raw = snapshot.get("entity_volumes", [])
    vol_map = _build_volume_map(vol_rows_raw)
    lab_months = list(snapshot.get("lab_months", []))
    lab_rows = _build_lab_rows(snapshot.get("lab_sentiments", []), lab_months, vol_map)
    decay_rows = _select_model_decay_rows(snapshot.get("model_decays", []), limit=12)

    launch_45d = [
        {
            "model": str(h["model"]),
            "release_date": str(h.get("release_date") or ""),
            "net": int(h["latest_net"]),
            "delta": int(h["delta_net"]) if h.get("delta_net") is not None else None,
            "ratings": int(h.get("ratings") or 0),
            "neg_pct": int(h["neg_pct"]) if h.get("neg_pct") is not None else None,
            "pos_pct": int(h["pos_pct"]) if h.get("pos_pct") is not None else None,
        }
        for h in snapshot.get("launch_highlights", [])[:6]
    ]

    # Window metadata (W1..W4 dates) from entity_volumes
    window_meta: dict[str, dict[str, Any]] = {}
    for row in vol_rows_raw:
        lbl = str(row["window_label"])
        if lbl not in window_meta:
            window_meta[lbl] = {
                "label": lbl,
                "start": str(row.get("window_start") or ""),
                "end": str(row.get("window_end") or ""),
                "elapsed_days": round(float(row.get("elapsed_days") or 7.0), 2),
            }
    ordered_windows = [
        window_meta.get(lbl, {"label": lbl, "start": "", "end": "", "elapsed_days": 7.0})
        for lbl in ("W1", "W2", "W3", "W4")
    ]

    entity_volumes: list[dict[str, Any]] = []
    for grp in ("labs", "agents", "local"):
        group_items = [v for v in vol_map.values() if v["group"] == grp]
        group_items.sort(key=lambda v: v["total"], reverse=True)
        for v in group_items:
            entity_volumes.append(
                {
                    "entity": v["entity"],
                    "group": grp,
                    "group_label": _GROUP_LABELS.get(grp, grp),
                    "w": list(v["w"]),
                    "total": int(v["total"]),
                    "pct": str(v["pct"]),
                    "pct_val": float(v["pct_val"]),
                    "tone": str(v["tone"]),
                }
            )

    comments = [
        {
            "id": str(c["item_id"]),
            "entity": str(c["entity"]),
            "author": str(c["author"]),
            "date": str(c["created_at"]),
            "story_title": str(c.get("story_title") or ""),
            "text": str(c["text"]),
            "url": str(c["url"]),
            "tone": str(c["tone"] or "info"),
            "tag": str(c["tag"] or c["entity"]),
            "sentiment": str(
                c.get("sentiment") or TONE_TO_SENTIMENT.get(str(c.get("tone") or "info"), "neutral")
            ),
            "note_vi": str(c.get("note_vi") or ""),
        }
        for c in snapshot.get("comments", [])[:8]
    ]

    signals_out: list[dict[str, Any]] = []
    for idx, s in enumerate(raw_signals, start=1):
        bd = s.get("score_breakdown") if isinstance(s.get("score_breakdown"), dict) else {}
        novelty = round(float(bd.get("novelty") or 0.0), 2)
        technical_depth = round(float(bd.get("technical_depth") or 0.0), 2)
        community_velocity = round(float(bd.get("community_velocity") or 0.0), 2)
        niche_fit = round(float(bd.get("niche_fit") or 0.0), 2)
        raw_meta = s.get("raw") if isinstance(s.get("raw"), dict) else {}
        signals_out.append(
            {
                "id": int(s.get("id") or idx),
                "rank": int(s.get("rank") or idx),
                "canonical_url": str(s.get("canonical_url") or ""),
                "title": str(s["title"]),
                "url": str(s["url"]),
                "hn_url": str(raw_meta.get("hn_url") or ""),
                "source": str(s["source"]),
                "origin": str(raw_meta.get("origin") or ""),
                "niche": str(s["niche"]),
                "niche_label": str(s["niche_label"]),
                "profile": str(s["profile"]),
                "score": round(float(s["score"]), 1),
                "novelty": novelty,
                "technical_depth": technical_depth,
                "community_velocity": community_velocity,
                "niche_fit": niche_fit,
                "status": str(s.get("status_badge") or "NEW"),
                "date": str(s["published_at"]),
                "date_label": str(s["date_label"]),
                "metric": str(s["metric_text"]),
                "metric_value": float(s.get("metric_value") or 0.0),
                "fact": str(s["fact"]),
                "takeaway": str(s["takeaway"]),
            }
        )

    niche_counts = {n: 0 for n in NICHES}
    for sig in signals_out:
        if sig["niche"] in niche_counts:
            niche_counts[sig["niche"]] += 1

    eval_scores = {
        "overall": _compute_eval_bucket("all", "Toàn bộ tín hiệu", signals_out),
        "by_niche": {
            niche: _compute_eval_bucket(
                niche,
                _NICHE_LABELS.get(niche, niche),
                [s for s in signals_out if s["niche"] == niche],
            )
            for niche in NICHES
        },
    }

    kpis = _build_kpis(lab_rows, lab_months, vol_map, raw_signals)
    insight_note = _build_insight_note(lab_rows, vol_map)

    source_updated = ""
    for row in snapshot.get("lab_sentiments", []):
        if row.get("source_updated"):
            source_updated = str(row["source_updated"])
            break

    return {
        "run_id": int(run["id"]),
        "issue_number": int(run.get("issue_number") or 1),
        "run_date": str(run["run_date"]),
        "run_date_vi": _format_vi_date(str(run["run_date"])),
        "generated_at": str(run["created_at"]),
        "enriched_by": str(run.get("enriched_by") or ""),
        "summary_vi": str(run.get("summary_vi") or ""),
        "window_start": str(run["window_start"]),
        "window_end": str(run["window_end"]),
        "window_label": f"{_format_vi_date(str(run['window_start']))}–{_format_vi_date(str(run['window_end']))}",
        "w4_elapsed_days": round(float(run["w4_elapsed_days"]), 2),
        "windows": ordered_windows,
        "warnings": list(run.get("warnings", [])),
        "source_health": _build_source_health(snapshot),
        "kpis": kpis,
        "lab_months": {
            "prev": lab_months[0] if len(lab_months) >= 2 else "",
            "curr": lab_months[-1] if lab_months else "",
            "prev_label": _format_month_short(lab_months[0]) if len(lab_months) >= 2 else "Kỳ trước",
            "curr_label": _format_month_short(lab_months[-1]) if lab_months else "Kỳ này",
            "curr_full": _format_month_label(lab_months[-1]) if lab_months else _format_vi_date(str(run["run_date"])),
            "updated": source_updated,
        },
        "lab_sentiment": lab_rows,
        "model_decay": decay_rows,
        "launch_45d": launch_45d,
        "insight_note": insight_note,
        "entity_volumes": entity_volumes,
        "comments": comments,
        "signals": signals_out,
        "niche_counts": niche_counts,
        "eval_scores": eval_scores,
    }


def write_json_outputs(
    snapshot: dict[str, Any],
    *,
    docs_dir: str | Path = "docs",
    run_date: str | None = None,
) -> tuple[Path, Path, Path]:
    """Write docs/data/latest.json, docs/data/issues/YYYY-MM-DD.json, and docs/data/index.json."""
    docs = Path(docs_dir)
    data_dir = docs / "data"
    issues_dir = data_dir / "issues"
    issues_dir.mkdir(parents=True, exist_ok=True)

    payload = build_json_payload(snapshot)
    date_str = run_date or str(payload["run_date"])
    payload["run_date"] = date_str
    payload["run_date_vi"] = _format_vi_date(date_str)

    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    latest_path = data_dir / "latest.json"
    issue_path = issues_dir / f"{date_str}.json"
    index_path = data_dir / "index.json"

    latest_path.write_text(serialized, encoding="utf-8")
    issue_path.write_text(serialized, encoding="utf-8")

    # Rebuild manifest from all JSON snapshots in docs/data/issues/, newest first
    manifest: list[dict[str, Any]] = []
    for fp in sorted(issues_dir.glob("*.json"), reverse=True):
        try:
            doc = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        sigs = doc.get("signals") if isinstance(doc.get("signals"), list) else []
        d_str = str(doc.get("run_date") or fp.stem)
        manifest.append(
            {
                "date": d_str,
                "run_id": int(doc.get("run_id") or 0),
                "signal_count": len(sigs),
                "new_count": sum(1 for s in sigs if str(s.get("status") or "").upper() == "NEW"),
                "path": f"./data/issues/{fp.name}",
            }
        )
    manifest.sort(key=lambda item: (item["date"], item["run_id"]), reverse=True)
    index_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return latest_path, issue_path, index_path
