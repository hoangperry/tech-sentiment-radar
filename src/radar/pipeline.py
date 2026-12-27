"""End-to-end collection, scoring, persistence, and build pipeline orchestration."""

from __future__ import annotations

import json
import math
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from radar import db
from radar.collectors.github_trending import collect_github_trending, parse_github_trending_html
from radar.collectors.hf_papers import collect_hf_papers, parse_hf_papers_payload
from radar.collectors.hn import (
    collect_entity_volumes,
    collect_top_stories,
    collect_verbatim_comments,
    compute_four_week_windows,
    parse_hn_story_hit,
)
from radar.collectors.hn_sentiment import collect_hn_sentiment, parse_hn_sentiment_html
from radar.config import RadarConfig, load_config
from radar.models import (
    COMMENT_SENTIMENTS,
    PROFILES,
    SENTIMENT_LABELS_VI,
    SENTIMENT_TO_TONE,
    TONE_TO_SENTIMENT,
    CollectionBundle,
    CommentQuote,
    EntityVolumePoint,
    LabSentimentPoint,
    ModelDecayPoint,
    RawSignal,
)
from radar.render_html import write_html_outputs
from radar.render_json import write_json_outputs
from radar.render_md import write_markdown_briefing
from radar.scoring import (
    _DOUBLE_PUNCT_RE,
    ClassifierProtocol,
    _finish_snippet,
    score_and_select_signals,
)


def _load_offline_fixture(
    fixture_path: str | Path,
    now_utc: datetime,
) -> CollectionBundle:
    """Load an offline JSON fixture (raw or pre-structured) for deterministic testing."""
    data = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
    run_date = str(data.get("run_date") or now_utc.strftime("%Y-%m-%d"))
    collected_at = str(data.get("collected_at_utc") or now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"))
    windows = compute_four_week_windows(now_utc)
    window_start = str(data.get("window_start") or windows[0][1].strftime("%Y-%m-%d"))
    window_end = str(data.get("window_end") or windows[-1][2].strftime("%Y-%m-%d"))
    w4_elapsed = float(data.get("w4_elapsed_days") or windows[-1][3])

    signals: list[RawSignal] = []
    for raw in data.get("signals", []):
        signals.append(
            RawSignal(
                title=str(raw["title"]),
                url=str(raw["url"]),
                source=str(raw.get("source", "Fixture")),
                published_at=str(raw.get("published_at", run_date)),
                metric_text=str(raw.get("metric_text", "")),
                metric_value=float(raw.get("metric_value", 0)),
                summary=str(raw.get("summary", "")),
                niche_hint=str(raw.get("niche_hint", "")),
                extra=dict(raw.get("extra", {})),
            )
        )

    for hit in data.get("hn_story_hits", []):
        parsed = parse_hn_story_hit(hit)
        if parsed is not None:
            signals.append(parsed)

    if isinstance(data.get("github_trending_html"), str):
        signals.extend(
            parse_github_trending_html(
                data["github_trending_html"],
                since=str(data.get("github_since", "monthly")),
                run_date=run_date,
            )
        )

    if isinstance(data.get("hf_papers_json"), list):
        signals.extend(parse_hf_papers_payload(data["hf_papers_json"]))

    volumes = [
        EntityVolumePoint(
            entity=str(v["entity"]),
            group_name=str(v["group_name"]),
            window_label=str(v["window_label"]),
            window_start=str(v.get("window_start", window_start)),
            window_end=str(v.get("window_end", window_end)),
            elapsed_days=float(v.get("elapsed_days", 7.0 if v["window_label"] != "W4" else w4_elapsed)),
            comment_count=int(v["comment_count"]),
        )
        for v in data.get("entity_volumes", [])
    ]

    lab_sentiments: list[LabSentimentPoint] = []
    model_decays: list[ModelDecayPoint] = []
    warnings: list[str] = list(data.get("warnings", []))

    if isinstance(data.get("hn_sentiment_html"), str):
        labs, decays, launches, _, s_warns = parse_hn_sentiment_html(data["hn_sentiment_html"])
        lab_sentiments.extend(labs)
        model_decays.extend(decays)
        model_decays.extend(launches)
        warnings.extend(s_warns)

    for ls in data.get("lab_sentiments", []):
        lab_sentiments.append(
            LabSentimentPoint(
                lab=str(ls["lab"]),
                month=str(ls["month"]),
                net_score=int(ls["net_score"]),
                source_updated=str(ls.get("source_updated", run_date)),
            )
        )

    for md in data.get("model_decays", []):
        model_decays.append(
            ModelDecayPoint(
                model=str(md["model"]),
                window_type=str(md.get("window_type", "post_launch_decay")),
                release_date=str(md.get("release_date", "")),
                launch_net=int(md["launch_net"]) if md.get("launch_net") is not None else None,
                latest_net=int(md["latest_net"]),
                delta_net=int(md["delta_net"]) if md.get("delta_net") is not None else None,
                ratings=int(md.get("ratings", 0)),
                neg_pct=int(md["neg_pct"]) if md.get("neg_pct") is not None else None,
                pos_pct=int(md["pos_pct"]) if md.get("pos_pct") is not None else None,
                source_updated=str(md.get("source_updated", run_date)),
            )
        )

    comments = [
        CommentQuote(
            item_id=str(c["item_id"]),
            entity=str(c["entity"]),
            author=str(c["author"]),
            created_at=str(c.get("created_at", run_date)),
            text=str(c["text"]),
            url=str(c.get("url") or f"https://news.ycombinator.com/item?id={c['item_id']}"),
            tone=str(c.get("tone", "info")),
            tag=str(c.get("tag", c["entity"])),
            story_title=str(c.get("story_title", "")),
            sentiment=str(c.get("sentiment") or TONE_TO_SENTIMENT.get(str(c.get("tone", "info")), "neutral")),
            note_vi=str(c.get("note_vi", "")),
        )
        for c in data.get("comments", [])
    ]

    return CollectionBundle(
        run_date=run_date,
        collected_at_utc=collected_at,
        window_start=window_start,
        window_end=window_end,
        w4_elapsed_days=w4_elapsed,
        signals=signals,
        entity_volumes=volumes,
        lab_sentiments=lab_sentiments,
        model_decays=model_decays,
        comments=comments,
        warnings=warnings,
        source_status={"fixture": "ok"},
    )


def collect_live(
    config: RadarConfig,
    *,
    now_utc: datetime | None = None,
    run_date: str | None = None,
) -> CollectionBundle:
    """Collect live signals, exact-match HN volume, quotes, and lab sentiment."""
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    effective_date = run_date or now.strftime("%Y-%m-%d")
    timeout = float(config.sources.get("http_timeout_seconds", 15.0))
    hn_cfg = config.sources.get("hn", {})
    gh_cfg = config.sources.get("github_trending", {})
    hf_cfg = config.sources.get("hf_papers", {})
    sent_cfg = config.sources.get("hn_sentiment", {})

    warnings: list[str] = []
    source_status: dict[str, str] = {}

    # 1. HN exact-match 4-week volumes
    volumes, windows, vol_warns = collect_entity_volumes(
        config.tracked_entities,
        now,
        timeout=timeout,
    )
    warnings.extend(vol_warns)
    source_status["hn_volumes"] = "ok" if volumes and not vol_warns else ("degraded" if volumes else "failed")

    # 2. HN top stories
    hn_stories, story_warns = collect_top_stories(
        now,
        lookback_days=int(hn_cfg.get("lookback_days", 28)),
        min_points=int(hn_cfg.get("min_story_points", 120)),
        max_stories=int(hn_cfg.get("max_stories", 80)),
        timeout=timeout,
    )
    warnings.extend(story_warns)
    source_status["hn_stories"] = "ok" if hn_stories and not story_warns else ("degraded" if hn_stories else "failed")

    # 3. HN verbatim comments
    comments, comment_warns = collect_verbatim_comments(
        config.tracked_entities,
        now,
        lookback_days=int(hn_cfg.get("quote_lookback_days", 4)),
        max_quotes=int(hn_cfg.get("max_quotes", 8)),
        timeout=timeout,
    )
    warnings.extend(comment_warns)
    source_status["hn_comments"] = "ok" if comments and not comment_warns else ("degraded" if comments else "failed")

    # 4. GitHub Trending
    gh_signals, gh_warns = collect_github_trending(
        since=str(gh_cfg.get("since", "monthly")),
        run_date=effective_date,
        max_repos=int(gh_cfg.get("max_repos", 25)),
        enrich_via_api=bool(gh_cfg.get("enrich_via_api", False)),
        timeout=timeout,
    )
    warnings.extend(gh_warns)
    source_status["github_trending"] = "ok" if gh_signals and not gh_warns else ("degraded" if gh_signals else "failed")

    # 5. Hugging Face Daily Papers
    hf_signals, hf_warns = collect_hf_papers(
        now,
        lookback_days=int(hf_cfg.get("lookback_days", 7)),
        max_papers=int(hf_cfg.get("max_papers", 25)),
        timeout=timeout,
    )
    warnings.extend(hf_warns)
    source_status["hf_papers"] = "ok" if hf_signals and not hf_warns else ("degraded" if hf_signals else "failed")

    # 6. hn-lab-sentiment
    labs, decays, launches, _, sent_warns = collect_hn_sentiment(
        url=str(sent_cfg.get("url") or "https://www.adriankrebs.ch/hn-lab-sentiment/"),
        timeout=timeout,
    )
    warnings.extend(sent_warns)
    source_status["hn_sentiment"] = "ok" if (labs and decays) else ("degraded" if (labs or decays) else "failed")

    return CollectionBundle(
        run_date=effective_date,
        collected_at_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        window_start=windows[0][1].strftime("%Y-%m-%d"),
        window_end=windows[-1][2].strftime("%Y-%m-%d"),
        w4_elapsed_days=windows[-1][3],
        signals=[*hn_stories, *gh_signals, *hf_signals],
        entity_volumes=volumes,
        lab_sentiments=labs,
        model_decays=[*decays, *launches],
        comments=comments,
        warnings=warnings,
        source_status=source_status,
    )


def _normalize_inline_text(text: str) -> str:
    return _DOUBLE_PUNCT_RE.sub(r"\1", " ".join(text.split()).strip())


def export_candidates_bundle(
    snapshot: dict[str, Any],
    export_path: str | Path,
) -> Path:
    """Export a compact JSON bundle of selected signals and HN comments for AGY enrichment."""
    run = snapshot["run"]
    payload = {
        "run_id": int(run["id"]),
        "run_date": str(run["run_date"]),
        "signals": [
            {
                "canonical_url": str(s["canonical_url"]),
                "title": str(s["title"]),
                "niche": str(s["niche"]),
                "profile": str(s["profile"]),
                "score": round(float(s["score"]), 1),
                "date": str(s["published_at"]),
                "source": str(s["source"]),
                "metric": str(s["metric_text"]),
                "fact": str(s["fact"]),
                "takeaway": str(s["takeaway"]),
            }
            for s in snapshot.get("signals", [])
        ],
        "comments": [
            {
                "item_id": str(c["item_id"]),
                "entity": str(c["entity"]),
                "author": str(c["author"]),
                "date": str(c["created_at"]),
                "story_title": str(c.get("story_title") or ""),
                "url": str(c["url"]),
                "text": str(c["text"]),
                "sentiment": str(
                    c.get("sentiment") or TONE_TO_SENTIMENT.get(str(c.get("tone") or "info"), "neutral")
                ),
            }
            for c in snapshot.get("comments", [])
        ],
    }
    out_path = Path(export_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_path


def apply_enrichment(
    conn: sqlite3.Connection,
    run_id: int,
    enrichment_path: str | Path,
) -> dict[str, Any]:
    """Validate and persist an AGY enrichment JSON payload into SQLite for a run."""
    raw_data = json.loads(Path(enrichment_path).read_text(encoding="utf-8"))
    if not isinstance(raw_data, dict):
        raise ValueError("Enrichment file must contain a top-level JSON object.")

    snapshot = db.load_run_snapshot(conn, run_id)
    warnings: list[str] = []

    def warn(msg: str) -> None:
        warnings.append(msg)
        print(f"[radar enrichment warning] {msg}", file=sys.stderr)

    # 1. Meta provenance
    enriched_by: str | None = None
    summary_vi: str | None = None
    raw_meta = raw_data.get("meta")
    if raw_meta is not None:
        if not isinstance(raw_meta, dict):
            warn("Ignoring invalid 'meta' field: expected JSON object.")
        else:
            if "enriched_by" in raw_meta:
                val = raw_meta["enriched_by"]
                if isinstance(val, str) and val.strip():
                    enriched_by = _normalize_inline_text(val)
                else:
                    warn(f"Ignoring invalid meta.enriched_by value: {val!r}")
            if "summary_vi" in raw_meta:
                val = raw_meta["summary_vi"]
                if isinstance(val, str) and val.strip():
                    summary_vi = _finish_snippet(val, 500)
                else:
                    warn(f"Ignoring invalid meta.summary_vi value: {val!r}")

    # 2. Signal overrides keyed by canonical_url
    signals_updated = 0
    raw_signals = raw_data.get("signals")
    if raw_signals is not None:
        if not isinstance(raw_signals, dict):
            warn("Ignoring invalid 'signals' field: expected JSON object keyed by canonical_url.")
        else:
            sig_by_canon = {str(s["canonical_url"]): s for s in snapshot.get("signals", [])}
            for raw_url, override in raw_signals.items():
                key = str(raw_url).strip()
                target = sig_by_canon.get(key) or sig_by_canon.get(db.canonicalize_url(key))
                if target is None:
                    warn(f"Skipping enrichment for unknown signal canonical_url: {key}")
                    continue
                if not isinstance(override, dict):
                    warn(f"Skipping non-object signal enrichment entry for {key}")
                    continue

                new_fact: str | None = None
                new_takeaway: str | None = None
                new_profile: str | None = None
                new_score: float | None = None

                if "fact" in override:
                    val = override["fact"]
                    if isinstance(val, str) and val.strip():
                        new_fact = _finish_snippet(val, 420)
                    else:
                        warn(f"Ignoring invalid/empty fact override for {target['canonical_url']}: {val!r}")

                if "takeaway" in override:
                    val = override["takeaway"]
                    if isinstance(val, str) and val.strip():
                        new_takeaway = _finish_snippet(val, 420)
                    else:
                        warn(f"Ignoring invalid/empty takeaway override for {target['canonical_url']}: {val!r}")

                if "profile" in override:
                    val = override["profile"]
                    if isinstance(val, str) and val.strip() in PROFILES:
                        new_profile = val.strip()
                    else:
                        warn(
                            f"Ignoring invalid Horizon profile {val!r} for {target['canonical_url']}; "
                            f"allowed: {', '.join(PROFILES)}"
                        )

                if "score" in override:
                    val = override["score"]
                    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                        warn(
                            f"Ignoring invalid score {val!r} for {target['canonical_url']}; "
                            "expected finite number in [0.0, 10.0]"
                        )
                    else:
                        raw_f = float(val)
                        clamped = round(min(10.0, max(0.0, raw_f)), 1)
                        if raw_f < 0.0 or raw_f > 10.0:
                            warn(
                                f"Clamped out-of-range score {raw_f} to {clamped} for {target['canonical_url']}"
                            )
                        new_score = clamped

                if any(x is not None for x in (new_fact, new_takeaway, new_profile, new_score)):
                    db.update_signal_enrichment(
                        conn,
                        run_id,
                        int(target["id"]),
                        fact=new_fact,
                        takeaway=new_takeaway,
                        profile=new_profile,
                        score=new_score,
                    )
                    signals_updated += 1

    # 3. Comment overrides keyed by HN item_id
    comments_updated = 0
    raw_comments = raw_data.get("comments")
    if raw_comments is not None:
        if not isinstance(raw_comments, dict):
            warn("Ignoring invalid 'comments' field: expected JSON object keyed by HN item_id.")
        else:
            comment_by_id = {str(c["item_id"]): c for c in snapshot.get("comments", [])}
            for raw_id, override in raw_comments.items():
                item_id = str(raw_id).strip()
                target = comment_by_id.get(item_id)
                if target is None:
                    warn(f"Skipping enrichment for unknown comment item_id: {item_id}")
                    continue
                if not isinstance(override, dict):
                    warn(f"Skipping non-object comment enrichment entry for {item_id}")
                    continue

                new_sentiment: str | None = None
                new_note_vi: str | None = None

                if "sentiment" in override:
                    val = override["sentiment"]
                    if isinstance(val, str) and val.strip().lower() in COMMENT_SENTIMENTS:
                        new_sentiment = val.strip().lower()
                    else:
                        warn(
                            f"Ignoring invalid sentiment {val!r} for comment {item_id}; "
                            f"allowed: {', '.join(COMMENT_SENTIMENTS)}"
                        )

                if "note_vi" in override:
                    val = override["note_vi"]
                    if isinstance(val, str) and val.strip():
                        new_note_vi = _normalize_inline_text(val)
                    else:
                        warn(f"Ignoring invalid/empty note_vi for comment {item_id}: {val!r}")

                if new_sentiment is not None or new_note_vi is not None:
                    entity = str(target["entity"])
                    effective_sentiment = new_sentiment or str(
                        target.get("sentiment") or TONE_TO_SENTIMENT.get(str(target.get("tone") or "info"), "neutral")
                    )
                    new_tone = SENTIMENT_TO_TONE[effective_sentiment] if new_sentiment is not None else str(target["tone"])
                    existing_note = str(target.get("note_vi") or "")
                    effective_note = new_note_vi if new_note_vi is not None else existing_note
                    if effective_note:
                        new_tag = f"{entity} · {effective_note}"
                    elif new_sentiment is not None:
                        new_tag = f"{entity} · {SENTIMENT_LABELS_VI[effective_sentiment]}"
                    else:
                        new_tag = str(target["tag"])

                    db.update_comment_enrichment(
                        conn,
                        item_id,
                        sentiment=effective_sentiment,
                        tone=new_tone,
                        tag=new_tag,
                        note_vi=effective_note,
                    )
                    comments_updated += 1

    enrichment_info = {
        "applied": True,
        "enriched_by": enriched_by or "",
        "summary_vi": summary_vi or "",
        "signals_updated": signals_updated,
        "comments_updated": comments_updated,
        "warnings": warnings,
    }
    db.update_run_enrichment_meta(
        conn,
        run_id,
        enriched_by=enriched_by,
        summary_vi=summary_vi,
        enrichment_info=enrichment_info,
    )
    return enrichment_info


def run_collect(
    *,
    db_path: str | Path = "data/radar.db",
    config_path: str | Path | None = None,
    offline_fixture: str | Path | None = None,
    run_date: str | None = None,
    now_utc: datetime | None = None,
    classifier: ClassifierProtocol | None = None,
    export_candidates: str | Path | None = None,
) -> dict[str, Any]:
    """Collect, score, and persist one radar run into SQLite."""
    config = load_config(config_path)
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)

    if offline_fixture:
        bundle = _load_offline_fixture(offline_fixture, now)
        if run_date:
            bundle.run_date = run_date
    else:
        bundle = collect_live(config, now_utc=now, run_date=run_date)

    scored = score_and_select_signals(
        bundle.signals,
        config,
        now_utc=now,
        classifier=classifier,
    )

    exported_path: Path | None = None
    conn = db.connect(db_path)
    try:
        run_status = "degraded" if bundle.warnings else "ok"
        run_id = db.create_run(
            conn,
            run_date=bundle.run_date,
            created_at=bundle.collected_at_utc,
            window_start=bundle.window_start,
            window_end=bundle.window_end,
            w4_elapsed_days=bundle.w4_elapsed_days,
            status=run_status,
            warnings=bundle.warnings,
            meta={"source_status": bundle.source_status},
        )
        persisted_signals = db.upsert_signals(conn, run_id, scored)
        db.upsert_entity_volumes(conn, run_id, bundle.entity_volumes)
        db.upsert_lab_sentiments(conn, run_id, bundle.lab_sentiments)
        db.upsert_model_decays(conn, run_id, bundle.model_decays)
        db.upsert_comments(conn, run_id, bundle.comments)
        if export_candidates is not None:
            snapshot = db.load_run_snapshot(conn, run_id)
            exported_path = export_candidates_bundle(snapshot, export_candidates)
    finally:
        conn.close()

    result: dict[str, Any] = {
        "run_id": run_id,
        "run_date": bundle.run_date,
        "signals_collected": len(bundle.signals),
        "signals_selected": len(persisted_signals),
        "entity_volumes": len(bundle.entity_volumes),
        "lab_sentiments": len(bundle.lab_sentiments),
        "model_decays": len(bundle.model_decays),
        "comments": len(bundle.comments),
        "source_status": bundle.source_status,
        "warnings": bundle.warnings,
        "badges": {
            b: sum(1 for s in persisted_signals if s.status_badge == b)
            for b in ("NEW", "RISING", "SEEN")
        },
    }
    if exported_path is not None:
        result["candidates_json"] = str(exported_path)
    return result


def run_build(
    *,
    db_path: str | Path = "data/radar.db",
    docs_dir: str | Path = "docs",
    briefings_dir: str | Path = "briefings",
    run_date: str | None = None,
    enrichment_path: str | Path | None = None,
) -> dict[str, Any]:
    """Render static HTML dashboard + Markdown briefing from SQLite."""
    enrichment_summary: dict[str, Any] | None = None
    conn = db.connect(db_path)
    try:
        run_info = db.get_latest_run(conn, run_date=run_date)
        if run_info is None:
            raise RuntimeError("No radar runs found in SQLite database. Run `collect` or `run` first.")
        run_id = int(run_info["id"])
        if enrichment_path is not None:
            enrichment_summary = apply_enrichment(conn, run_id, enrichment_path)
        snapshot = db.load_run_snapshot(conn, run_id)
    finally:
        conn.close()

    target_date = run_date or str(snapshot["run"]["run_date"])
    index_path, issue_path, inline_path = write_html_outputs(
        snapshot,
        docs_dir=docs_dir,
        run_date=target_date,
    )
    latest_json_path, issue_json_path, index_json_path = write_json_outputs(
        snapshot,
        docs_dir=docs_dir,
        run_date=target_date,
    )
    md_path = write_markdown_briefing(
        snapshot,
        briefings_dir=briefings_dir,
        run_date=target_date,
    )
    result: dict[str, Any] = {
        "run_id": int(snapshot["run"]["id"]),
        "run_date": target_date,
        "index_html": str(index_path),
        "issue_html": str(issue_path),
        "inline_html": str(inline_path),
        "latest_json": str(latest_json_path),
        "issue_json": str(issue_json_path),
        "index_json": str(index_json_path),
        "briefing_md": str(md_path),
        "signals_rendered": len(snapshot["signals"]),
    }
    if enrichment_summary is not None:
        result["enrichment"] = enrichment_summary
    return result
