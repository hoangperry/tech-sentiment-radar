"""Unit tests for HTML/Markdown rendering safety, constraints, empty states, and CLI."""

from __future__ import annotations

import io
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
            self.assertTrue(Path(b_res["briefing_md"]).exists())


if __name__ == "__main__":
    unittest.main()
