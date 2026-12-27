"""Unit tests for AGY enrichment CLI hook, candidate export, DB migration, and Pages safety."""

from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from radar import db
from radar.cli import main as cli_main
from radar.models import COMMENT_SENTIMENTS, PROFILES

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "sample_offline_run.json"


class TestPagesStaticSafety(unittest.TestCase):
    def test_nojekyll_exists_in_docs(self) -> None:
        nojekyll = REPO_ROOT / "docs" / ".nojekyll"
        self.assertTrue(nojekyll.is_file(), "docs/.nojekyll must exist to disable Jekyll on GitHub Pages")

    def test_pages_workflow_has_no_schedule_or_cron_trigger(self) -> None:
        workflow = (REPO_ROOT / ".github" / "workflows" / "radar-pages.yml").read_text(encoding="utf-8")
        low = workflow.lower()
        self.assertIn("workflow_dispatch:", low)
        self.assertNotIn("schedule:", low)
        self.assertNotIn("cron:", low)
        self.assertIn("contents: read", low)
        self.assertIn("pages: write", low)
        self.assertIn("id-token: write", low)


class TestAgyEnrichmentHook(unittest.TestCase):
    def test_collect_export_candidates_writes_compact_structured_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "radar.db"
            candidates_path = tmp_path / "out" / "candidates.json"

            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc = cli_main(
                    [
                        "collect",
                        "--db",
                        str(db_path),
                        "--offline-fixture",
                        str(FIXTURE_PATH),
                        "--export-candidates",
                        str(candidates_path),
                    ]
                )
            self.assertEqual(rc, 0)
            cli_payload = json.loads(out_buf.getvalue())
            self.assertEqual(cli_payload["candidates_json"], str(candidates_path))
            self.assertTrue(candidates_path.is_file())

            bundle = json.loads(candidates_path.read_text(encoding="utf-8"))
            self.assertEqual(bundle["run_id"], cli_payload["run_id"])
            self.assertEqual(bundle["run_date"], "2026-12-27")
            self.assertGreater(len(bundle["signals"]), 0)
            self.assertGreater(len(bundle["comments"]), 0)

            sig_keys = {
                "canonical_url",
                "title",
                "niche",
                "profile",
                "score",
                "date",
                "source",
                "metric",
                "fact",
                "takeaway",
            }
            for sig in bundle["signals"]:
                self.assertEqual(set(sig.keys()), sig_keys)
                self.assertIn(sig["profile"], PROFILES)
                self.assertGreaterEqual(sig["score"], 0.0)
                self.assertLessEqual(sig["score"], 10.0)

            comment_keys = {
                "item_id",
                "entity",
                "author",
                "date",
                "story_title",
                "url",
                "text",
                "sentiment",
            }
            for cmt in bundle["comments"]:
                self.assertEqual(set(cmt.keys()), comment_keys)
                self.assertIn(cmt["sentiment"], COMMENT_SENTIMENTS)

    def test_build_with_enrichment_validation_outputs_and_vite_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "radar.db"
            docs_dir = tmp_path / "docs"
            briefings_dir = tmp_path / "briefings"
            candidates_path = tmp_path / "candidates.json"
            enrichment_path = tmp_path / "enrichment.json"

            # Seed sentinel Vite bundle so build must NEVER clobber docs/index.html
            assets_dir = docs_dir / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            (assets_dir / "app-sentinel.js").write_text("console.log('vite');", encoding="utf-8")
            vite_sentinel = "<!doctype html><html><body><div id='root'>VITE_SENTINEL</div></body></html>"
            (docs_dir / "index.html").write_text(vite_sentinel, encoding="utf-8")

            # Step 1: collect + export candidates
            with redirect_stdout(io.StringIO()):
                rc_collect = cli_main(
                    [
                        "collect",
                        "--db",
                        str(db_path),
                        "--offline-fixture",
                        str(FIXTURE_PATH),
                        "--export-candidates",
                        str(candidates_path),
                    ]
                )
            self.assertEqual(rc_collect, 0)

            candidates = json.loads(candidates_path.read_text(encoding="utf-8"))
            sig_a = candidates["signals"][0]
            sig_b = candidates["signals"][1]
            sig_c = candidates["signals"][2]
            sig_untouched = candidates["signals"][3]
            cmt_a = candidates["comments"][0]
            cmt_b = candidates["comments"][1]

            # Step 2: construct enrichment JSON mixing valid overrides, clamping, double-punct, and invalid inputs
            enrichment_payload = {
                "meta": {
                    "enriched_by": "  Antigravity (AGY)  ",
                    "summary_vi": "  Tuần này Coding Agents tăng tốc mạnh trên HN….\n  Các lab tiếp tục phân hóa rõ giữa niềm tin và hiệu năng。. ",
                },
                "signals": {
                    sig_a["canonical_url"]: {
                        "fact": "  Bản phát hành xác minh đạt mốc tương tác cao trên HN….  ",
                        "takeaway": "  Nên kiểm thử song song với harness hiện tại để tránh khóa chặt một nhà cung cấp。. ",
                        "profile": "Policy & Trust",
                        "score": 9.3,
                    },
                    sig_b["canonical_url"]: {
                        "fact": "Điểm bị giới hạn trên an toàn",
                        "takeaway": "Kiểm tra profile không hợp lệ bị bỏ qua an toàn",
                        "profile": "Hot Take Invalid",
                        "score": 14.8,
                    },
                    sig_c["canonical_url"]: {
                        "fact": "Kiểm tra score boolean và negative clamp",
                        "score": True,
                    },
                    "https://unknown.example.com/not-in-run": {
                        "fact": "Should be skipped cleanly",
                        "score": 8.0,
                    },
                },
                "comments": {
                    cmt_a["item_id"]: {
                        "sentiment": "neutral",
                        "note_vi": "  Góc nhìn trung lập về rào cản pháp lý….  ",
                    },
                    cmt_b["item_id"]: {
                        "sentiment": "bullish_invalid",
                        "note_vi": "Chi phí thấp và dễ ghép DeepSeek",
                    },
                    "99999999": {
                        "sentiment": "positive",
                        "note_vi": "Unknown comment ID",
                    },
                },
            }
            enrichment_path.write_text(
                json.dumps(enrichment_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc_build = cli_main(
                    [
                        "build",
                        "--db",
                        str(db_path),
                        "--docs-dir",
                        str(docs_dir),
                        "--briefings-dir",
                        str(briefings_dir),
                        "--enrichment",
                        str(enrichment_path),
                    ]
                )
            self.assertEqual(rc_build, 0)
            build_res = json.loads(out_buf.getvalue())
            err_text = err_buf.getvalue()

            # Validation warnings emitted cleanly to stderr without crashing
            self.assertIn("Hot Take Invalid", err_text)
            self.assertIn("bullish_invalid", err_text)
            self.assertIn("Ignoring invalid score True", err_text)
            self.assertGreaterEqual(len(build_res["enrichment"]["warnings"]), 4)

            # Vite index.html MUST remain untouched
            self.assertEqual((docs_dir / "index.html").read_text(encoding="utf-8"), vite_sentinel)

            # Verify docs/data/latest.json and docs/data/issues/2026-12-27.json
            latest_json = json.loads((docs_dir / "data" / "latest.json").read_text(encoding="utf-8"))
            issue_json = json.loads(
                (docs_dir / "data" / "issues" / "2026-12-27.json").read_text(encoding="utf-8")
            )
            self.assertEqual(latest_json, issue_json)

            self.assertEqual(latest_json["enriched_by"], "Antigravity (AGY)")
            self.assertIn("Tuần này Coding Agents tăng tốc mạnh trên HN…", latest_json["summary_vi"])
            self.assertNotIn("\u2026.", latest_json["summary_vi"])
            self.assertNotIn("。.", latest_json["summary_vi"])

            by_url = {s["canonical_url"]: s for s in latest_json["signals"]}
            # sig_a: valid enrichment + double-punct stripped
            self.assertEqual(
                by_url[sig_a["canonical_url"]]["fact"],
                "Bản phát hành xác minh đạt mốc tương tác cao trên HN…",
            )
            self.assertEqual(
                by_url[sig_a["canonical_url"]]["takeaway"],
                "Nên kiểm thử song song với harness hiện tại để tránh khóa chặt một nhà cung cấp。",
            )
            self.assertEqual(by_url[sig_a["canonical_url"]]["profile"], "Policy & Trust")
            self.assertEqual(by_url[sig_a["canonical_url"]]["score"], 9.3)

            # sig_b: invalid profile ignored (kept original valid profile), score clamped to 10.0
            self.assertEqual(by_url[sig_b["canonical_url"]]["profile"], sig_b["profile"])
            self.assertEqual(by_url[sig_b["canonical_url"]]["score"], 10.0)
            self.assertEqual(
                by_url[sig_b["canonical_url"]]["fact"],
                "Điểm bị giới hạn trên an toàn.",
            )

            # sig_c: boolean score ignored (kept original score), valid fact applied
            self.assertEqual(by_url[sig_c["canonical_url"]]["score"], sig_c["score"])
            self.assertEqual(
                by_url[sig_c["canonical_url"]]["fact"],
                "Kiểm tra score boolean và negative clamp.",
            )

            # sig_untouched: deterministic fallback preserved
            self.assertEqual(by_url[sig_untouched["canonical_url"]]["fact"], sig_untouched["fact"])
            self.assertEqual(by_url[sig_untouched["canonical_url"]]["takeaway"], sig_untouched["takeaway"])

            # Verify zero "…." or "。." across ALL rendered signals
            for sig in latest_json["signals"]:
                self.assertNotIn("\u2026.", sig["fact"])
                self.assertNotIn("。.", sig["fact"])
                self.assertNotIn("\u2026.", sig["takeaway"])
                self.assertNotIn("。.", sig["takeaway"])

            # Verify comments enrichment in latest.json
            cmt_by_id = {c["id"]: c for c in latest_json["comments"]}
            self.assertEqual(cmt_by_id[cmt_a["item_id"]]["sentiment"], "neutral")
            self.assertEqual(cmt_by_id[cmt_a["item_id"]]["tone"], "info")
            self.assertEqual(
                cmt_by_id[cmt_a["item_id"]]["note_vi"],
                "Góc nhìn trung lập về rào cản pháp lý…",
            )
            self.assertIn("Góc nhìn trung lập về rào cản pháp lý…", cmt_by_id[cmt_a["item_id"]]["tag"])
            self.assertNotIn("\u2026.", cmt_by_id[cmt_a["item_id"]]["note_vi"])

            # cmt_b: invalid sentiment ignored (preserved original), valid note_vi applied
            self.assertEqual(cmt_by_id[cmt_b["item_id"]]["sentiment"], cmt_b["sentiment"])
            self.assertEqual(cmt_by_id[cmt_b["item_id"]]["note_vi"], "Chi phí thấp và dễ ghép DeepSeek")
            self.assertIn("Chi phí thấp và dễ ghép DeepSeek", cmt_by_id[cmt_b["item_id"]]["tag"])

            # Verify docs/inline/latest.html and docs/issues/2026-12-27.html
            inline_html = (docs_dir / "inline" / "latest.html").read_text(encoding="utf-8")
            issue_html = (docs_dir / "issues" / "2026-12-27.html").read_text(encoding="utf-8")
            self.assertEqual(inline_html, issue_html)
            self.assertIn("Antigravity (AGY)", inline_html)
            self.assertIn("Tuần này Coding Agents tăng tốc mạnh trên HN…", inline_html)
            self.assertIn("Bản phát hành xác minh đạt mốc tương tác cao trên HN…", inline_html)
            self.assertIn("Góc nhìn trung lập về rào cản pháp lý…", inline_html)
            self.assertNotIn("\u2026.", inline_html)
            self.assertNotIn("。.", inline_html)

            # Verify briefings/2026-12-27.md
            briefing_md = (briefings_dir / "2026-12-27.md").read_text(encoding="utf-8")
            self.assertIn("Antigravity (AGY)", briefing_md)
            self.assertIn("Tuần này Coding Agents tăng tốc mạnh trên HN…", briefing_md)
            self.assertIn("Bản phát hành xác minh đạt mốc tương tác cao trên HN…", briefing_md)
            self.assertIn("Góc nhìn trung lập về rào cản pháp lý…", briefing_md)
            self.assertIn("`neutral`", briefing_md)
            self.assertNotIn("\u2026.", briefing_md)
            self.assertNotIn("。.", briefing_md)

            # Re-running `radar build` WITHOUT --enrichment must still reflect persisted SQLite enrichment
            with redirect_stdout(io.StringIO()):
                rc_rebuild = cli_main(
                    [
                        "build",
                        "--db",
                        str(db_path),
                        "--docs-dir",
                        str(docs_dir),
                        "--briefings-dir",
                        str(briefings_dir),
                    ]
                )
            self.assertEqual(rc_rebuild, 0)
            rebuilt_json = json.loads((docs_dir / "data" / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(rebuilt_json["enriched_by"], "Antigravity (AGY)")
            self.assertEqual(rebuilt_json["summary_vi"], latest_json["summary_vi"])

    def test_run_command_supports_enrichment_and_score_lower_clamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "run.db"
            docs_dir = tmp_path / "docs"
            briefings_dir = tmp_path / "briefings"
            enrichment_path = tmp_path / "enrich.json"

            # Use a known canonical URL from sample_offline_run.json
            target_url = "https://opencode.ai/changelog/v2.6.0"
            enrichment_path.write_text(
                json.dumps(
                    {
                        "meta": {
                            "enriched_by": "AGY Test</script>",
                            "summary_vi": "Tổng quan an toàn cho radar run",
                        },
                        "signals": {
                            target_url: {
                                "fact": "OpenCode chuyển sang Rune native",
                                "takeaway": "Giảm overhead Electron rõ rệt",
                                "score": -3.5,
                            }
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = cli_main(
                    [
                        "run",
                        "--db",
                        str(db_path),
                        "--docs-dir",
                        str(docs_dir),
                        "--briefings-dir",
                        str(briefings_dir),
                        "--offline-fixture",
                        str(FIXTURE_PATH),
                        "--enrichment",
                        str(enrichment_path),
                    ]
                )
            self.assertEqual(rc, 0)
            latest = json.loads((docs_dir / "data" / "latest.json").read_text(encoding="utf-8"))
            by_url = {s["canonical_url"]: s for s in latest["signals"]}
            self.assertEqual(by_url[target_url]["score"], 0.0)
            self.assertEqual(by_url[target_url]["fact"], "OpenCode chuyển sang Rune native.")

            # Verify XSS safety in rendered HTML when enriched_by contains </script>
            inline_html = (docs_dir / "inline" / "latest.html").read_text(encoding="utf-8")
            self.assertEqual(inline_html.count("</script>"), 2)
            self.assertIn("AGY Test&lt;/script&gt;", inline_html)

    def test_backward_compatible_sqlite_migration_on_legacy_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy.db"
            # Create a pre-enrichment legacy schema without enriched_by/summary_vi/story_title/sentiment/note_vi
            raw_conn = sqlite3.connect(str(db_path))
            raw_conn.executescript(
                """
                CREATE TABLE runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_date TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    window_start TEXT NOT NULL,
                    window_end TEXT NOT NULL,
                    w4_elapsed_days REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ok',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    meta_json TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE comments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_id TEXT NOT NULL UNIQUE,
                    entity TEXT NOT NULL,
                    author TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    text TEXT NOT NULL,
                    url TEXT NOT NULL,
                    tone TEXT NOT NULL DEFAULT 'info',
                    tag TEXT NOT NULL DEFAULT '',
                    run_id INTEGER NOT NULL
                );
                INSERT INTO runs (run_date, created_at, window_start, window_end, w4_elapsed_days)
                VALUES ('2026-12-26', '2026-12-26T01:00:00Z', '2026-12-01', '2026-12-26', 4.0);
                INSERT INTO comments (item_id, entity, author, created_at, text, url, tone, tag, run_id)
                VALUES ('51066180', 'OpenCode', 'alice', '2026-12-26', '"fast"', 'https://news.ycombinator.com/item?id=51066180', 'pos', 'OpenCode', 1);
                """
            )
            raw_conn.commit()
            raw_conn.close()

            conn = db.connect(db_path)
            try:
                snapshot = db.load_run_snapshot(conn, 1)
                self.assertEqual(snapshot["run"]["enriched_by"], "")
                self.assertEqual(snapshot["run"]["summary_vi"], "")
                self.assertEqual(snapshot["comments"][0]["sentiment"], "positive")
                self.assertEqual(snapshot["comments"][0]["note_vi"], "")
                self.assertEqual(snapshot["comments"][0]["story_title"], "")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
