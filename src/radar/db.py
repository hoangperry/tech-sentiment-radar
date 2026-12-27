"""SQLite persistence, idempotent upserts, run diffing, and history search."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from radar.models import (
    TONE_TO_SENTIMENT,
    CommentQuote,
    EntityVolumePoint,
    LabSentimentPoint,
    ModelDecayPoint,
    ScoredSignal,
)

TRACKING_QUERY_KEYS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "ref",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}


def canonicalize_url(url: str) -> str:
    """Normalize a URL for stable deduplication and idempotent upserts."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parts.path.rstrip("/") or "/"
    filtered_q = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_KEYS
    ]
    filtered_q.sort()
    query = urlencode(filtered_q)
    return urlunsplit((scheme, netloc, path, query, ""))


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    w4_elapsed_days REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    meta_json TEXT NOT NULL DEFAULT '{}',
    enriched_by TEXT NOT NULL DEFAULT '',
    summary_vi TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    source TEXT NOT NULL,
    niche TEXT NOT NULL,
    niche_label TEXT NOT NULL,
    profile TEXT NOT NULL,
    score REAL NOT NULL,
    score_breakdown_json TEXT NOT NULL DEFAULT '{}',
    published_at TEXT NOT NULL,
    date_label TEXT NOT NULL,
    metric_text TEXT NOT NULL,
    metric_value REAL NOT NULL DEFAULT 0,
    prev_metric_value REAL,
    fact TEXT NOT NULL,
    takeaway TEXT NOT NULL,
    first_seen_run_id INTEGER NOT NULL,
    last_seen_run_id INTEGER NOT NULL,
    seen_count INTEGER NOT NULL DEFAULT 1,
    status_badge TEXT NOT NULL DEFAULT 'NEW',
    raw_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (first_seen_run_id) REFERENCES runs(id),
    FOREIGN KEY (last_seen_run_id) REFERENCES runs(id)
);

CREATE TABLE IF NOT EXISTS run_signals (
    run_id INTEGER NOT NULL,
    signal_id INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    score REAL NOT NULL,
    metric_value REAL NOT NULL DEFAULT 0,
    status_badge TEXT NOT NULL DEFAULT 'NEW',
    PRIMARY KEY (run_id, signal_id),
    FOREIGN KEY (run_id) REFERENCES runs(id),
    FOREIGN KEY (signal_id) REFERENCES signals(id)
);

CREATE TABLE IF NOT EXISTS entity_volume (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity TEXT NOT NULL,
    group_name TEXT NOT NULL,
    window_label TEXT NOT NULL,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    elapsed_days REAL NOT NULL,
    comment_count INTEGER NOT NULL,
    run_id INTEGER NOT NULL,
    UNIQUE(entity, window_label),
    FOREIGN KEY (run_id) REFERENCES runs(id)
);

CREATE TABLE IF NOT EXISTS lab_sentiment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lab TEXT NOT NULL,
    month TEXT NOT NULL,
    net_score INTEGER NOT NULL,
    source_updated TEXT NOT NULL DEFAULT '',
    run_id INTEGER NOT NULL,
    UNIQUE(lab, month),
    FOREIGN KEY (run_id) REFERENCES runs(id)
);

CREATE TABLE IF NOT EXISTS model_decay (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model TEXT NOT NULL,
    window_type TEXT NOT NULL,
    release_date TEXT NOT NULL,
    launch_net INTEGER,
    latest_net INTEGER NOT NULL,
    delta_net INTEGER,
    ratings INTEGER NOT NULL DEFAULT 0,
    neg_pct INTEGER,
    pos_pct INTEGER,
    source_updated TEXT NOT NULL DEFAULT '',
    run_id INTEGER NOT NULL,
    UNIQUE(model, window_type),
    FOREIGN KEY (run_id) REFERENCES runs(id)
);

CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL UNIQUE,
    entity TEXT NOT NULL,
    author TEXT NOT NULL,
    created_at TEXT NOT NULL,
    text TEXT NOT NULL,
    url TEXT NOT NULL,
    tone TEXT NOT NULL DEFAULT 'info',
    tag TEXT NOT NULL DEFAULT '',
    story_title TEXT NOT NULL DEFAULT '',
    sentiment TEXT NOT NULL DEFAULT '',
    note_vi TEXT NOT NULL DEFAULT '',
    run_id INTEGER NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id)
);

CREATE INDEX IF NOT EXISTS idx_signals_niche ON signals(niche);
CREATE INDEX IF NOT EXISTS idx_signals_published ON signals(published_at);
CREATE INDEX IF NOT EXISTS idx_run_signals_run ON run_signals(run_id, rank);
CREATE INDEX IF NOT EXISTS idx_entity_volume_group ON entity_volume(group_name, entity);
CREATE INDEX IF NOT EXISTS idx_lab_sentiment_month ON lab_sentiment(month);
"""


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Apply safe, idempotent backward-compatible column migrations for existing DBs."""
    migrations: dict[str, list[tuple[str, str]]] = {
        "runs": [
            ("enriched_by", "TEXT NOT NULL DEFAULT ''"),
            ("summary_vi", "TEXT NOT NULL DEFAULT ''"),
        ],
        "comments": [
            ("story_title", "TEXT NOT NULL DEFAULT ''"),
            ("sentiment", "TEXT NOT NULL DEFAULT ''"),
            ("note_vi", "TEXT NOT NULL DEFAULT ''"),
        ],
    }
    changed = False
    for table, columns in migrations.items():
        existing_cols = {
            str(row["name"])
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for col_name, col_def in columns:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")
                changed = True
    if changed:
        conn.commit()


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    _migrate_schema(conn)
    return conn


def create_run(
    conn: sqlite3.Connection,
    *,
    run_date: str,
    created_at: str,
    window_start: str,
    window_end: str,
    w4_elapsed_days: float,
    status: str = "ok",
    warnings: list[str] | None = None,
    meta: dict[str, Any] | None = None,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO runs (
            run_date, created_at, window_start, window_end,
            w4_elapsed_days, status, warnings_json, meta_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_date,
            created_at,
            window_start,
            window_end,
            round(float(w4_elapsed_days), 4),
            status,
            json.dumps(warnings or [], ensure_ascii=False),
            json.dumps(meta or {}, ensure_ascii=False),
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def upsert_signals(
    conn: sqlite3.Connection,
    run_id: int,
    signals: list[ScoredSignal],
) -> list[ScoredSignal]:
    """Idempotently upsert signals by canonical URL and tag NEW / SEEN / RISING."""
    updated: list[ScoredSignal] = []

    for rank, sig in enumerate(signals, start=1):
        canon = sig.canonical_url or canonicalize_url(sig.url)
        sig.canonical_url = canon

        existing = conn.execute(
            """
            SELECT id, metric_value, score, first_seen_run_id, last_seen_run_id, seen_count
            FROM signals
            WHERE canonical_url = ?
            """,
            (canon,),
        ).fetchone()

        if existing is None:
            badge = "NEW"
            cur = conn.execute(
                """
                INSERT INTO signals (
                    canonical_url, title, url, source, niche, niche_label,
                    profile, score, score_breakdown_json, published_at, date_label,
                    metric_text, metric_value, prev_metric_value, fact, takeaway,
                    first_seen_run_id, last_seen_run_id, seen_count, status_badge, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    canon,
                    sig.title,
                    sig.url,
                    sig.source,
                    sig.niche,
                    sig.niche_label,
                    sig.profile,
                    sig.score,
                    json.dumps(sig.score_breakdown, ensure_ascii=False),
                    sig.published_at,
                    sig.date_label,
                    sig.metric_text,
                    sig.metric_value,
                    None,
                    sig.fact,
                    sig.takeaway,
                    run_id,
                    run_id,
                    badge,
                    json.dumps(sig.raw, ensure_ascii=False),
                ),
            )
            signal_id = int(cur.lastrowid)
        else:
            signal_id = int(existing["id"])
            prev_metric = float(existing["metric_value"] or 0.0)
            prev_score = float(existing["score"] or 0.0)
            same_run = int(existing["last_seen_run_id"]) == run_id

            if same_run:
                badge = "NEW" if int(existing["seen_count"]) <= 1 else "SEEN"
                new_seen_count = int(existing["seen_count"])
            else:
                new_seen_count = int(existing["seen_count"]) + 1
                metric_delta = sig.metric_value - prev_metric
                rel_gain = (metric_delta / prev_metric) if prev_metric > 0 else (1.0 if metric_delta > 0 else 0.0)
                if (metric_delta >= 100) or (metric_delta > 0 and rel_gain >= 0.20) or ((sig.score - prev_score) >= 0.4):
                    badge = "RISING"
                else:
                    badge = "SEEN"

            conn.execute(
                """
                UPDATE signals
                SET title = ?,
                    url = ?,
                    source = ?,
                    niche = ?,
                    niche_label = ?,
                    profile = ?,
                    score = ?,
                    score_breakdown_json = ?,
                    published_at = ?,
                    date_label = ?,
                    metric_text = ?,
                    prev_metric_value = ?,
                    metric_value = ?,
                    fact = ?,
                    takeaway = ?,
                    last_seen_run_id = ?,
                    seen_count = ?,
                    status_badge = ?,
                    raw_json = ?
                WHERE id = ?
                """,
                (
                    sig.title,
                    sig.url,
                    sig.source,
                    sig.niche,
                    sig.niche_label,
                    sig.profile,
                    sig.score,
                    json.dumps(sig.score_breakdown, ensure_ascii=False),
                    sig.published_at,
                    sig.date_label,
                    sig.metric_text,
                    prev_metric,
                    sig.metric_value,
                    sig.fact,
                    sig.takeaway,
                    run_id,
                    new_seen_count,
                    badge,
                    json.dumps(sig.raw, ensure_ascii=False),
                    signal_id,
                ),
            )

        conn.execute(
            """
            INSERT INTO run_signals (run_id, signal_id, rank, score, metric_value, status_badge)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id, signal_id) DO UPDATE SET
                rank = excluded.rank,
                score = excluded.score,
                metric_value = excluded.metric_value,
                status_badge = excluded.status_badge
            """,
            (run_id, signal_id, rank, sig.score, sig.metric_value, badge),
        )
        sig.status_badge = badge
        updated.append(sig)

    conn.commit()
    return updated


def upsert_entity_volumes(
    conn: sqlite3.Connection,
    run_id: int,
    volumes: list[EntityVolumePoint],
) -> None:
    for v in volumes:
        conn.execute(
            """
            INSERT INTO entity_volume (
                entity, group_name, window_label, window_start, window_end,
                elapsed_days, comment_count, run_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(entity, window_label) DO UPDATE SET
                group_name = excluded.group_name,
                window_start = excluded.window_start,
                window_end = excluded.window_end,
                elapsed_days = excluded.elapsed_days,
                comment_count = excluded.comment_count,
                run_id = excluded.run_id
            """,
            (
                v.entity,
                v.group_name,
                v.window_label,
                v.window_start,
                v.window_end,
                round(float(v.elapsed_days), 4),
                int(v.comment_count),
                run_id,
            ),
        )
    conn.commit()


def upsert_lab_sentiments(
    conn: sqlite3.Connection,
    run_id: int,
    sentiments: list[LabSentimentPoint],
) -> None:
    for s in sentiments:
        conn.execute(
            """
            INSERT INTO lab_sentiment (lab, month, net_score, source_updated, run_id)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(lab, month) DO UPDATE SET
                net_score = excluded.net_score,
                source_updated = excluded.source_updated,
                run_id = excluded.run_id
            """,
            (s.lab, s.month, int(s.net_score), s.source_updated, run_id),
        )
    conn.commit()


def upsert_model_decays(
    conn: sqlite3.Connection,
    run_id: int,
    decays: list[ModelDecayPoint],
) -> None:
    for d in decays:
        conn.execute(
            """
            INSERT INTO model_decay (
                model, window_type, release_date, launch_net, latest_net,
                delta_net, ratings, neg_pct, pos_pct, source_updated, run_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(model, window_type) DO UPDATE SET
                release_date = excluded.release_date,
                launch_net = excluded.launch_net,
                latest_net = excluded.latest_net,
                delta_net = excluded.delta_net,
                ratings = excluded.ratings,
                neg_pct = excluded.neg_pct,
                pos_pct = excluded.pos_pct,
                source_updated = excluded.source_updated,
                run_id = excluded.run_id
            """,
            (
                d.model,
                d.window_type,
                d.release_date,
                d.launch_net,
                int(d.latest_net),
                d.delta_net,
                int(d.ratings),
                d.neg_pct,
                d.pos_pct,
                d.source_updated,
                run_id,
            ),
        )
    conn.commit()


def upsert_comments(
    conn: sqlite3.Connection,
    run_id: int,
    comments: list[CommentQuote],
) -> None:
    for c in comments:
        sentiment = c.sentiment or TONE_TO_SENTIMENT.get(c.tone, "neutral")
        conn.execute(
            """
            INSERT INTO comments (
                item_id, entity, author, created_at, text, url, tone, tag,
                story_title, sentiment, note_vi, run_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(item_id) DO UPDATE SET
                entity = excluded.entity,
                author = excluded.author,
                created_at = excluded.created_at,
                text = excluded.text,
                url = excluded.url,
                tone = excluded.tone,
                tag = excluded.tag,
                story_title = excluded.story_title,
                sentiment = excluded.sentiment,
                note_vi = CASE
                    WHEN excluded.note_vi != '' THEN excluded.note_vi
                    ELSE comments.note_vi
                END,
                run_id = excluded.run_id
            """,
            (
                str(c.item_id),
                c.entity,
                c.author,
                c.created_at,
                c.text,
                c.url,
                c.tone,
                c.tag,
                c.story_title,
                sentiment,
                c.note_vi,
                run_id,
            ),
        )
    conn.commit()


def update_run_enrichment_meta(
    conn: sqlite3.Connection,
    run_id: int,
    *,
    enriched_by: str | None = None,
    summary_vi: str | None = None,
    enrichment_info: dict[str, Any] | None = None,
) -> None:
    """Persist run-level enrichment provenance and summary in runs table."""
    row = conn.execute(
        "SELECT enriched_by, summary_vi, meta_json FROM runs WHERE id = ?",
        (run_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Run ID {run_id} not found")

    meta = json.loads(row["meta_json"] or "{}")
    new_enriched_by = enriched_by if enriched_by is not None else str(row["enriched_by"] or "")
    new_summary_vi = summary_vi if summary_vi is not None else str(row["summary_vi"] or "")

    if new_enriched_by:
        meta["enriched_by"] = new_enriched_by
    if new_summary_vi:
        meta["summary_vi"] = new_summary_vi
    if enrichment_info is not None:
        meta["enrichment"] = enrichment_info

    conn.execute(
        """
        UPDATE runs
        SET enriched_by = ?, summary_vi = ?, meta_json = ?
        WHERE id = ?
        """,
        (new_enriched_by, new_summary_vi, json.dumps(meta, ensure_ascii=False), run_id),
    )
    conn.commit()


def update_signal_enrichment(
    conn: sqlite3.Connection,
    run_id: int,
    signal_id: int,
    *,
    fact: str | None = None,
    takeaway: str | None = None,
    profile: str | None = None,
    score: float | None = None,
) -> None:
    """Persist validated AGY enrichment overrides for a single signal in SQLite."""
    sets: list[str] = []
    params: list[Any] = []
    if fact is not None:
        sets.append("fact = ?")
        params.append(fact)
    if takeaway is not None:
        sets.append("takeaway = ?")
        params.append(takeaway)
    if profile is not None:
        sets.append("profile = ?")
        params.append(profile)
    if score is not None:
        sets.append("score = ?")
        params.append(round(float(score), 1))

    if sets:
        params.append(signal_id)
        conn.execute(f"UPDATE signals SET {', '.join(sets)} WHERE id = ?", params)

    if score is not None:
        conn.execute(
            "UPDATE run_signals SET score = ? WHERE run_id = ? AND signal_id = ?",
            (round(float(score), 1), run_id, signal_id),
        )
    conn.commit()


def update_comment_enrichment(
    conn: sqlite3.Connection,
    item_id: str,
    *,
    sentiment: str | None = None,
    tone: str | None = None,
    tag: str | None = None,
    note_vi: str | None = None,
) -> None:
    """Persist validated AGY sentiment and Vietnamese note overrides for an HN comment."""
    sets: list[str] = []
    params: list[Any] = []
    if sentiment is not None:
        sets.append("sentiment = ?")
        params.append(sentiment)
    if tone is not None:
        sets.append("tone = ?")
        params.append(tone)
    if tag is not None:
        sets.append("tag = ?")
        params.append(tag)
    if note_vi is not None:
        sets.append("note_vi = ?")
        params.append(note_vi)

    if sets:
        params.append(str(item_id))
        conn.execute(f"UPDATE comments SET {', '.join(sets)} WHERE item_id = ?", params)
        conn.commit()


def get_latest_run(conn: sqlite3.Connection, run_date: str | None = None) -> dict[str, Any] | None:
    if run_date:
        row = conn.execute(
            "SELECT * FROM runs WHERE run_date = ? ORDER BY id DESC LIMIT 1",
            (run_date,),
        ).fetchone()
    else:
        row = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        return None
    d = dict(row)
    d["warnings"] = json.loads(d.pop("warnings_json", "[]"))
    d["meta"] = json.loads(d.pop("meta_json", "{}"))
    return d


def load_run_snapshot(conn: sqlite3.Connection, run_id: int) -> dict[str, Any]:
    """Load full structured dataset needed by HTML and Markdown renderers for a run."""
    run_row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if run_row is None:
        raise ValueError(f"Run ID {run_id} not found")
    run_info = dict(run_row)
    run_info["warnings"] = json.loads(run_info.pop("warnings_json", "[]"))
    run_info["meta"] = json.loads(run_info.pop("meta_json", "{}"))

    run_count = int(conn.execute("SELECT COUNT(*) FROM runs WHERE id <= ?", (run_id,)).fetchone()[0])
    run_info["issue_number"] = run_count

    sig_rows = conn.execute(
        """
        SELECT s.*, rs.rank, rs.status_badge AS run_badge
        FROM run_signals rs
        JOIN signals s ON s.id = rs.signal_id
        WHERE rs.run_id = ?
        ORDER BY rs.rank ASC
        """,
        (run_id,),
    ).fetchall()
    signals = []
    for r in sig_rows:
        item = dict(r)
        item["status_badge"] = item.pop("run_badge")
        item["score_breakdown"] = json.loads(item.pop("score_breakdown_json", "{}"))
        item["raw"] = json.loads(item.pop("raw_json", "{}"))
        signals.append(item)

    vol_rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM entity_volume WHERE run_id = ? ORDER BY group_name, entity, window_label",
            (run_id,),
        ).fetchall()
    ]
    if not vol_rows:
        vol_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM entity_volume ORDER BY group_name, entity, window_label"
            ).fetchall()
        ]

    # Latest 2 distinct months of lab sentiment
    months = [
        r["month"]
        for r in conn.execute(
            "SELECT DISTINCT month FROM lab_sentiment ORDER BY month DESC LIMIT 2"
        ).fetchall()
    ]
    months.sort()
    lab_rows: list[dict[str, Any]] = []
    if months:
        placeholders = ",".join("?" for _ in months)
        lab_rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM lab_sentiment WHERE month IN ({placeholders}) ORDER BY month ASC, lab ASC",
                months,
            ).fetchall()
        ]

    decay_rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM model_decay WHERE window_type = 'post_launch_decay' ORDER BY ratings DESC"
        ).fetchall()
    ]
    launch_rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM model_decay WHERE window_type = 'launch_45d' ORDER BY release_date DESC, ratings DESC"
        ).fetchall()
    ]

    comment_rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM comments WHERE run_id = ? ORDER BY created_at DESC, item_id DESC",
            (run_id,),
        ).fetchall()
    ]
    if not comment_rows:
        comment_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM comments ORDER BY created_at DESC, item_id DESC LIMIT 8"
            ).fetchall()
        ]
    for c in comment_rows:
        c["story_title"] = str(c.get("story_title") or "")
        c["note_vi"] = str(c.get("note_vi") or "")
        if not c.get("sentiment"):
            c["sentiment"] = TONE_TO_SENTIMENT.get(str(c.get("tone") or "info"), "neutral")

    run_info["enriched_by"] = str(run_info.get("enriched_by") or run_info["meta"].get("enriched_by") or "")
    run_info["summary_vi"] = str(run_info.get("summary_vi") or run_info["meta"].get("summary_vi") or "")

    return {
        "run": run_info,
        "signals": signals,
        "entity_volumes": vol_rows,
        "lab_months": months,
        "lab_sentiments": lab_rows,
        "model_decays": decay_rows,
        "launch_highlights": launch_rows,
        "comments": comment_rows,
    }


def history_search(
    conn: sqlite3.Connection,
    *,
    query: str = "",
    niche: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Search stored historical signals across runs with NEW/SEEN/RISING metadata."""
    clauses: list[str] = []
    params: list[Any] = []

    q = (query or "").strip()
    if q:
        like = f"%{q}%"
        clauses.append(
            "(s.title LIKE ? OR s.fact LIKE ? OR s.takeaway LIKE ? OR s.source LIKE ? OR s.profile LIKE ?)"
        )
        params.extend([like, like, like, like, like])

    if niche:
        clauses.append("s.niche = ?")
        params.append(niche)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT
            s.id, s.title, s.url, s.canonical_url, s.source, s.niche, s.niche_label,
            s.profile, s.score, s.published_at, s.date_label, s.metric_text,
            s.metric_value, s.prev_metric_value, s.seen_count, s.status_badge,
            r1.run_date AS first_seen_date,
            r2.run_date AS last_seen_date
        FROM signals s
        JOIN runs r1 ON r1.id = s.first_seen_run_id
        JOIN runs r2 ON r2.id = s.last_seen_run_id
        {where_sql}
        ORDER BY r2.id DESC, s.score DESC
        LIMIT ?
    """
    params.append(max(1, int(limit)))
    return [dict(r) for r in conn.execute(sql, params).fetchall()]
