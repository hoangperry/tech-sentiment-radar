"""CLI entrypoint for Personal Tech & Sentiment Radar (`python3 -m radar`)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from radar import db
from radar.pipeline import run_build, run_collect


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="radar",
        description="Personal Tech & Sentiment Radar — zero-dependency CLI pipeline.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # collect
    p_collect = sub.add_parser("collect", help="Collect sources, score signals, and store into SQLite.")
    p_collect.add_argument("--db", default="data/radar.db", help="Path to SQLite database.")
    p_collect.add_argument("--config", default=None, help="Path to radar.json config.")
    p_collect.add_argument("--offline-fixture", default=None, help="JSON fixture path for offline runs.")
    p_collect.add_argument("--date", default=None, help="Override run date (YYYY-MM-DD).")
    p_collect.add_argument(
        "--export-candidates",
        default=None,
        help="Optional path to export collected signals & HN comments JSON for AGY enrichment.",
    )

    # build
    p_build = sub.add_parser("build", help="Render static HTML dashboard and Markdown briefing from SQLite.")
    p_build.add_argument("--db", default="data/radar.db", help="Path to SQLite database.")
    p_build.add_argument("--docs-dir", default="docs", help="Output directory for static HTML.")
    p_build.add_argument("--briefings-dir", default="briefings", help="Output directory for Markdown briefings.")
    p_build.add_argument("--date", default=None, help="Build for a specific run date (YYYY-MM-DD).")
    p_build.add_argument(
        "--enrichment",
        default=None,
        help="Optional path to AGY enrichment JSON file to apply before rendering.",
    )

    # run (collect + build)
    p_run = sub.add_parser("run", help="Run full collect + score + build pipeline.")
    p_run.add_argument("--db", default="data/radar.db", help="Path to SQLite database.")
    p_run.add_argument("--config", default=None, help="Path to radar.json config.")
    p_run.add_argument("--docs-dir", default="docs", help="Output directory for static HTML.")
    p_run.add_argument("--briefings-dir", default="briefings", help="Output directory for Markdown briefings.")
    p_run.add_argument("--offline-fixture", default=None, help="JSON fixture path for offline runs.")
    p_run.add_argument("--date", default=None, help="Override run date (YYYY-MM-DD).")
    p_run.add_argument(
        "--export-candidates",
        default=None,
        help="Optional path to export collected signals & HN comments JSON for AGY enrichment.",
    )
    p_run.add_argument(
        "--enrichment",
        default=None,
        help="Optional path to AGY enrichment JSON file to apply before rendering.",
    )

    # history
    p_hist = sub.add_parser("history", help="Search stored signals across historical SQLite runs.")
    p_hist.add_argument("--db", default="data/radar.db", help="Path to SQLite database.")
    p_hist.add_argument("--query", default="", help="Keyword filter across title, facts, source, profile.")
    p_hist.add_argument("--niche", default=None, help="Optional niche filter (agents|local|labs|security).")
    p_hist.add_argument("--limit", type=int, default=20, help="Maximum rows to display.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "collect":
        res = run_collect(
            db_path=args.db,
            config_path=args.config,
            offline_fixture=args.offline_fixture,
            run_date=args.date,
            export_candidates=args.export_candidates,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "build":
        res = run_build(
            db_path=args.db,
            docs_dir=args.docs_dir,
            briefings_dir=args.briefings_dir,
            run_date=args.date,
            enrichment_path=args.enrichment,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "run":
        collect_res = run_collect(
            db_path=args.db,
            config_path=args.config,
            offline_fixture=args.offline_fixture,
            run_date=args.date,
            export_candidates=args.export_candidates,
        )
        build_res = run_build(
            db_path=args.db,
            docs_dir=args.docs_dir,
            briefings_dir=args.briefings_dir,
            run_date=collect_res["run_date"],
            enrichment_path=args.enrichment,
        )
        print(json.dumps({"collect": collect_res, "build": build_res}, ensure_ascii=False, indent=2))
        return 0

    if args.command == "history":
        conn = db.connect(args.db)
        try:
            rows = db.history_search(conn, query=args.query, niche=args.niche, limit=args.limit)
        finally:
            conn.close()
        if not rows:
            print("No matching signals in history.")
            return 0
        for row in rows:
            print(
                f"[{row['status_badge']:6s}] {row['score']:4.1f}/10 | {row['niche_label']:16s} | "
                f"{row['profile']:17s} | seen {row['seen_count']}x "
                f"({row['first_seen_date']}..{row['last_seen_date']}) | {row['title']} -> {row['url']}"
            )
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
