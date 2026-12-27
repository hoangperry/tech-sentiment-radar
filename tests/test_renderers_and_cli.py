"""Unit tests for HTML/Markdown rendering safety, constraints, empty states, and CLI."""

from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from radar import db
from radar.cli import main as cli_main
from radar.pipeline import run_build, run_collect
from radar.render_html import fmt_compact_stars, render_html, safe_json_for_script
from radar.render_md import render_markdown

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "sample_offline_run.json"


class TestRenderersAndCLI(unittest.TestCase):
    def test_compact_star_rounding_accuracy(self) -> None:
        self.assertEqual(fmt_compact_stars(32184), "+32.2k")
        self.assertEqual(fmt_compact_stars(17677), "+17.7k")
        self.assertEqual(fmt_compact_stars(850, signed=False), "850")

    def test_script_escape_safety(self) -> None:
        payload = {"title": "Evil </script><script>alert(1)</script><!--x"}
        escaped = safe_json_for_script(payload)
        self.assertNotIn("</script>", escaped)
        self.assertIn("<\\/script>", escaped)
        self.assertNotIn("<!--", escaped)

    def test_offline_cli_run_and_html_markdown_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "radar.db"
            docs_dir = tmp_path / "docs"
            briefings_dir = tmp_path / "briefings"

            buf = io.StringIO()
            with redirect_stdout(buf):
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
                    ]
                )
            self.assertEqual(rc, 0)

            index_html = (docs_dir / "index.html").read_text(encoding="utf-8")
            issue_html = (docs_dir / "issues" / "2026-12-27.html").read_text(encoding="utf-8")
            briefing_md = (briefings_dir / "2026-12-27.md").read_text(encoding="utf-8")
            self.assertEqual(index_html, issue_html)

            # HTML self-contained & Orca/Impeccable constraints
            self.assertNotIn("100vh", index_html)
            self.assertNotIn("innerHTML", index_html)
            self.assertIsNone(re.search(r'<link[^>]+href=["\']https?://', index_html, re.I))
            self.assertIsNone(re.search(r'<script[^>]+src=["\']https?://', index_html, re.I))
            self.assertIsNone(re.search(r'<img[^>]+src=["\']https?://', index_html, re.I))
            self.assertIsNone(re.search(r'url\(["\']?https?://', index_html, re.I))
            # Never redefine Orca tokens on :root
            for orca_tok in ("--background:", "--foreground:", "--card:", "--border:", "--primary:"):
                self.assertNotIn(orca_tok, index_html)
            # Methodology & partial W4* explicitly documented
            self.assertIn("typoTolerance=false", index_html)
            self.assertIn("5.04 ngày", index_html)
            # Rounded GitHub stars accuracy (+32.2k, +17.7k)
            self.assertIn("+32.2k", index_html)
            self.assertIn("17.7k", index_html)

            # Markdown invariants
            self.assertIn("# Personal Tech & Sentiment Radar", briefing_md)
            self.assertIn("`NEW`", briefing_md)
            self.assertIn("**Dữ liệu (Fact):**", briefing_md)
            self.assertIn("**Góc nhìn (Inference):**", briefing_md)
            self.assertIn("https://opencode.ai/changelog/v2.6.0", briefing_md)
            self.assertIn("Cửa sổ 45 ngày đầu sau launch", briefing_md)

            # History CLI subcommand
            hist_buf = io.StringIO()
            with redirect_stdout(hist_buf):
                h_rc = cli_main(["history", "--db", str(db_path), "--query", "OpenCode"])
            self.assertEqual(h_rc, 0)
            self.assertIn("OpenCode", hist_buf.getvalue())

    def test_empty_state_rendering_and_xss_script_breakout_resistance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "empty.db"
            conn = db.connect(db_path)
            try:
                run_id = db.create_run(
                    conn,
                    run_date="2026-12-27",
                    created_at="2026-12-27T01:00:00Z",
                    window_start="2026-12-01",
                    window_end="2026-12-27",
                    w4_elapsed_days=5.04,
                    status="degraded",
                    warnings=["hn-lab-sentiment unavailable", "github trending empty"],
                )
                snapshot = db.load_run_snapshot(conn, run_id)
                # Inject hostile string inside warning to verify script escape in real render
                snapshot["run"]["warnings"].append("</script><script>alert('xss')</script>")
            finally:
                conn.close()

            rendered_html = render_html(snapshot)
            # Only the legitimate closing script tags exist (data + app = 2)
            self.assertEqual(rendered_html.count("</script>"), 2)
            self.assertIn("<\\/script>", rendered_html)
            self.assertIn("Nguồn hn-lab-sentiment tạm trống", rendered_html)
            self.assertIn("Chưa có dữ liệu lưu lượng comment HN", rendered_html)

            rendered_md = render_markdown(snapshot)
            self.assertIn("tạm trống", rendered_md)

    def test_collect_and_build_separate_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "split.db"
            c_res = run_collect(db_path=db_path, offline_fixture=FIXTURE_PATH)
            self.assertGreater(c_res["signals_selected"], 0)
            b_res = run_build(
                db_path=db_path,
                docs_dir=tmp_path / "docs",
                briefings_dir=tmp_path / "briefings",
            )
            self.assertTrue(Path(b_res["index_html"]).exists())
            self.assertTrue(Path(b_res["inline_html"]).exists())
            self.assertTrue(Path(b_res["latest_json"]).exists())
            self.assertTrue(Path(b_res["issue_json"]).exists())
            self.assertTrue(Path(b_res["index_json"]).exists())
            self.assertTrue(Path(b_res["briefing_md"]).exists())

    def test_json_export_schema_eval_scores_and_launch_separation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "json_export.db"
            docs_dir = tmp_path / "docs"
            briefings_dir = tmp_path / "briefings"

            run_collect(db_path=db_path, offline_fixture=FIXTURE_PATH, run_date="2026-12-26")
            run_build(db_path=db_path, docs_dir=docs_dir, briefings_dir=briefings_dir, run_date="2026-12-26")
            run_collect(db_path=db_path, offline_fixture=FIXTURE_PATH, run_date="2026-12-27")
            b_res = run_build(db_path=db_path, docs_dir=docs_dir, briefings_dir=briefings_dir, run_date="2026-12-27")

            latest = json.loads(Path(b_res["latest_json"]).read_text(encoding="utf-8"))
            issue = json.loads((docs_dir / "data" / "issues" / "2026-12-27.json").read_text(encoding="utf-8"))
            manifest = json.loads(Path(b_res["index_json"]).read_text(encoding="utf-8"))
            self.assertEqual(latest, issue)

            for key in (
                "run_id",
                "run_date",
                "generated_at",
                "w4_elapsed_days",
                "source_health",
                "kpis",
                "lab_sentiment",
                "model_decay",
                "launch_45d",
                "entity_volumes",
                "comments",
                "signals",
                "eval_scores",
            ):
                self.assertIn(key, latest)

            # Manifest sorted newest first with both dates
            self.assertEqual([m["date"] for m in manifest], ["2026-12-27", "2026-12-26"])
            self.assertEqual(manifest[0]["path"], "./data/issues/2026-12-27.json")
            self.assertGreater(manifest[0]["signal_count"], 0)

            # Rubric sub-scores on every signal
            self.assertGreater(len(latest["signals"]), 0)
            for sig in latest["signals"]:
                for sub_key in ("novelty", "technical_depth", "community_velocity", "niche_fit", "score", "status", "niche", "profile", "fact", "takeaway", "url", "date", "metric", "source"):
                    self.assertIn(sub_key, sig)
                self.assertNotIn("\u2026.", sig["fact"])

            # Eval scores overall + per-niche in 0..100
            ev = latest["eval_scores"]
            self.assertGreater(ev["overall"]["score"], 0.0)
            self.assertLessEqual(ev["overall"]["score"], 100.0)
            self.assertEqual(len(ev["overall"]["criteria"]), 4)
            for niche in ("agents", "local", "labs", "security"):
                self.assertIn(niche, ev["by_niche"])
                self.assertEqual(len(ev["by_niche"][niche]["criteria"]), 4)

            # Strict separation: launch_45d never mixed into model_decay
            decay_models = {r["model"] for r in latest["model_decay"]}
            launch_models = {r["model"] for r in latest["launch_45d"]}
            self.assertTrue(decay_models)
            self.assertTrue(launch_models)
            self.assertTrue(decay_models.isdisjoint(launch_models))

    def test_vite_assets_non_clobber_and_inline_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "non_clobber.db"
            docs_dir = tmp_path / "docs"
            briefings_dir = tmp_path / "briefings"

            # Simulate an already-built Vite dashboard in docs/
            assets_dir = docs_dir / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            (assets_dir / "index-abc123.js").write_text("console.log('vite');", encoding="utf-8")
            vite_html = "<!doctype html><html><body><div id='root'>VITE_BUILD</div></body></html>"
            (docs_dir / "index.html").write_text(vite_html, encoding="utf-8")

            run_collect(db_path=db_path, offline_fixture=FIXTURE_PATH, run_date="2026-12-27")
            b_res = run_build(db_path=db_path, docs_dir=docs_dir, briefings_dir=briefings_dir, run_date="2026-12-27")

            # Vite docs/index.html MUST NOT be clobbered
            self.assertEqual((docs_dir / "index.html").read_text(encoding="utf-8"), vite_html)
            # Standalone inline snapshot + dated issue HTML + JSON ARE written
            inline_html = Path(b_res["inline_html"]).read_text(encoding="utf-8")
            issue_html = Path(b_res["issue_html"]).read_text(encoding="utf-8")
            self.assertEqual(inline_html, issue_html)
            self.assertIn("Personal Tech &amp; Sentiment Radar", inline_html)
            self.assertTrue((docs_dir / "data" / "latest.json").exists())


if __name__ == "__main__":
    unittest.main()
