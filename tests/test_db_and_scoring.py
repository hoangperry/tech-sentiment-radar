"""Unit tests for SQLite idempotency, run diffing, history search, and Horizon scoring."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from radar import db
from radar.config import load_config
from radar.models import (
    PROFILES,
    CommentQuote,
    EntityVolumePoint,
    LabSentimentPoint,
    ModelDecayPoint,
    RawSignal,
)
from radar.scoring import (
    SignalClassification,
    _finish_snippet,
    _truncate_clean,
    score_and_select_signals,
    validate_profile,
)


class TestScoringAndQuota(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config()
        self.now = datetime(2026, 12, 27, 1, 0, 0, tzinfo=timezone.utc)

    def test_strict_four_profile_enum_enforcement(self) -> None:
        for p in PROFILES:
            self.assertEqual(validate_profile(p), p)
        with self.assertRaises(ValueError):
            validate_profile("Hot Take")

        class BadClassifier:
            def classify_batch(self, items, config):
                return [SignalClassification(niche="agents", profile="Invalid Profile", niche_fit_score=8.0) for _ in items]

        raw = [
            RawSignal(
                title="OpenCode v2.6.0",
                url="https://opencode.ai/v2.6",
                source="HN",
                published_at="2026-12-25",
                metric_text="500 pts",
                metric_value=500,
            )
        ]
        with self.assertRaises(ValueError):
            score_and_select_signals(raw, self.config, now_utc=self.now, classifier=BadClassifier())

    def test_rubric_bounds_deduplication_and_strict_per_niche_quota(self) -> None:
        items: list[RawSignal] = []
        agent_topics = [
            "OpenCode Rune native runtime",
            "Claude Code migration survey",
            "Codex MIDI guardrail issue",
            "Cursor multi-agent workspace",
            "Aider git commit workflow",
            "Context-mode SQLite FTS5 sandbox",
            "Windsurf MCP server bridge",
            "SWE-bench harness regression",
        ]
        for i, topic in enumerate(agent_topics):
            items.append(
                RawSignal(
                    title=f"{topic} benchmark",
                    url=f"https://example.com/agent-{i}?utm_source=hn",
                    source="HN Story",
                    published_at="2026-12-26",
                    metric_text=f"{1000 + i * 50} pts",
                    metric_value=float(1000 + i * 50),
                    niche_hint="agents",
                )
            )
        # Exact canonical URL duplicate (tracking param stripped)
        items.append(
            RawSignal(
                title="SWE-bench harness regression mirror",
                url="https://www.example.com/agent-7/",
                source="HN Story",
                published_at="2026-12-26",
                metric_text="200 pts",
                metric_value=200.0,
                niche_hint="agents",
            )
        )
        # Near-duplicate title
        items.append(
            RawSignal(
                title="Windsurf MCP server bridge benchmark",
                url="https://other.example.com/agent-6-dup",
                source="HN Story",
                published_at="2026-12-26",
                metric_text="150 pts",
                metric_value=150.0,
                niche_hint="agents",
            )
        )
        # Populate remaining 3 niches with 5 distinct items each
        niche_topics = {
            "local": [
                "llama.cpp Metal flash attention",
                "Ollama structured GGUF runner",
                "vLLM speculative decoding MoE",
                "MLX Apple Silicon 95B quant",
                "DeepSeek open weights Strix Halo",
            ],
            "labs": [
                "Anthropic Opus guardrail report",
                "OpenAI GPT reasoning eval",
                "Gemini Helium multimodal release",
                "Mistral European frontier paper",
                "HN lab sentiment decay tracker",
            ],
            "security": [
                "NSA post-quantum cryptography advisory",
                "HashiCorp HCSEC CI incident",
                "ARTEX autonomous Go pentest",
                "OpenSSH composite ML-DSA keys",
                "CyberPlayground CVE repo benchmark",
            ],
        }
        for niche, topics in niche_topics.items():
            for i, topic in enumerate(topics):
                items.append(
                    RawSignal(
                        title=topic,
                        url=f"https://example.com/{niche}-{i}",
                        source="HN Story",
                        published_at="2026-12-25",
                        metric_text=f"{500 + i * 40} pts",
                        metric_value=float(500 + i * 40),
                        niche_hint=niche,
                    )
                )

        selected = score_and_select_signals(items, self.config, now_utc=self.now)
        self.assertEqual(len(selected), 16)
        by_niche = {}
        for s in selected:
            self.assertGreaterEqual(s.score, 0.0)
            self.assertLessEqual(s.score, 10.0)
            self.assertIn(s.profile, PROFILES)
            by_niche[s.niche] = by_niche.get(s.niche, 0) + 1
        self.assertEqual(by_niche, {"agents": 4, "local": 4, "labs": 4, "security": 4})
        self.assertEqual(len({s.canonical_url for s in selected}), 16)

    def test_security_oss_tools_classify_as_engine_oss_and_advisories_stay_advisory(self) -> None:
        raw = [
            RawSignal(
                title="BaaRai/ARTEX — AI autonomous penetration testing system",
                url="https://github.com/BaaRai/ARTEX",
                source="GitHub Trending (monthly)",
                published_at="2026-12-27",
                metric_text="+32,184 stars / tháng",
                metric_value=32184.0,
                summary="ARTEX autonomous pentest security framework in Go.",
                extra={"origin": "github_trending", "repo": "BaaRai/ARTEX", "language": "Go"},
            ),
            RawSignal(
                title="elementalsouls/Claude-BugHunter — automated security scanner",
                url="https://github.com/elementalsouls/Claude-BugHunter",
                source="GitHub Trending (monthly)",
                published_at="2026-12-27",
                metric_text="+17,677 stars / tháng",
                metric_value=17677.0,
                summary="Automated vulnerability scanner and security pentest assistant.",
                extra={"origin": "github_trending", "repo": "elementalsouls/Claude-BugHunter", "language": "Python"},
            ),
            RawSignal(
                title="HashiCorp HCSEC-2026-64 security advisory regarding CI systems",
                url="https://discuss.hashicorp.com/t/hcsec-2026-64/78844",
                source="HN Story",
                published_at="2026-12-08",
                metric_text="802 pts · 352 cmts",
                metric_value=802.0,
                extra={"origin": "hn"},
            ),
            RawSignal(
                title="NSA advises immediate transition to post-quantum cryptography",
                url="https://www.nsa.gov/pqc",
                source="HN Story",
                published_at="2026-12-02",
                metric_text="2,785 pts · 1,302 cmts",
                metric_value=2785.0,
                extra={"origin": "hn"},
            ),
        ]
        selected = score_and_select_signals(raw, self.config, now_utc=self.now)
        by_url = {s.url: s for s in selected}
        self.assertEqual(by_url["https://github.com/BaaRai/ARTEX"].niche, "security")
        self.assertEqual(by_url["https://github.com/BaaRai/ARTEX"].profile, "Engine / OSS")
        self.assertEqual(by_url["https://github.com/elementalsouls/Claude-BugHunter"].niche, "security")
        self.assertEqual(by_url["https://github.com/elementalsouls/Claude-BugHunter"].profile, "Engine / OSS")
        self.assertEqual(by_url["https://discuss.hashicorp.com/t/hcsec-2026-64/78844"].profile, "Security Advisory")
        self.assertEqual(by_url["https://www.nsa.gov/pqc"].profile, "Security Advisory")

    def test_truncate_clean_and_facts_never_emit_ellipsis_period(self) -> None:
        long_desc = "First sentence ends cleanly here. " + ("detailed technical architecture context " * 8) + "end."
        truncated = _truncate_clean(long_desc, 60)
        self.assertTrue(truncated.endswith("\u2026"))
        self.assertFalse(truncated.endswith(".\u2026"))
        self.assertFalse(truncated.endswith("\u2026\u2026"))

        # Trailing ellipsis already present at boundary
        already_ellipsis = ("word " * 12) + "\u2026 trailing extra words to force cut"
        t2 = _truncate_clean(already_ellipsis, 64)
        self.assertFalse(t2.endswith("\u2026\u2026"))
        self.assertNotIn("\u2026.", t2)

        raw = [
            RawSignal(
                title="Long repo description test",
                url="https://github.com/acme/long-desc",
                source="GitHub Trending (monthly)",
                published_at="2026-12-27",
                metric_text="+4,000 stars / tháng",
                metric_value=4000.0,
                summary="This repository implements a fast local inference runtime with Metal shaders, GGUF quantization, speculative decoding, FlashAttention, and structured output support across Apple Silicon devices.",
                extra={"origin": "github_trending", "repo": "acme/long-desc", "language": "Rust"},
            )
        ]
        selected = score_and_select_signals(raw, self.config, now_utc=self.now)
        self.assertNotIn("\u2026.", selected[0].fact)
        self.assertTrue(selected[0].fact.endswith("\u2026"))

    def test_finish_snippet_cjk_terminal_punctuation_and_ellipsis(self) -> None:
        cjk_desc = "dsh-go — DeepSeek Harness Claude Code Codex Antigravity等Agent装进口袋：手机本机运行，也能遥控你的电脑。"
        finished = _finish_snippet(cjk_desc, 180)
        self.assertTrue(finished.endswith("。"))
        self.assertNotIn("。.", finished)
        self.assertNotIn("\u2026.", finished)

        self.assertEqual(_finish_snippet("本地大模型高速推理引擎！", 120), "本地大模型高速推理引擎！")
        self.assertEqual(_finish_snippet("如何部署离线编程助手？", 120), "如何部署离线编程助手？")

        # Long CJK text truncated should end with ellipsis, never "。." or "…."
        long_cjk = "这是一段用于测试中文标点截断行为的技术描述。" * 8
        trunc_cjk = _finish_snippet(long_cjk, 40)
        self.assertTrue(trunc_cjk.endswith("\u2026"))
        self.assertNotIn("。.", trunc_cjk)
        self.assertNotIn("\u2026.", trunc_cjk)

        raw = [
            RawSignal(
                title="ccch1mneyyy/dsh-Go — dsh-go",
                url="https://github.com/ccch1mneyyy/dsh-Go",
                source="GitHub Trending Monthly",
                published_at="2026-12-27",
                metric_text="+48,794 stars / tháng",
                metric_value=48794.0,
                summary=cjk_desc,
                extra={"origin": "github_trending", "repo": "ccch1mneyyy/dsh-Go", "language": "Dart"},
            )
        ]
        selected = score_and_select_signals(raw, self.config, now_utc=self.now)
        self.assertNotIn("。.", selected[0].fact)
        self.assertNotIn("\u2026.", selected[0].fact)
        self.assertTrue(selected[0].fact.endswith("。"))


class TestSQLitePersistenceAndDiff(unittest.TestCase):
    def test_idempotent_upserts_and_new_seen_rising_diff(self) -> None:
        config = load_config()
        now = datetime(2026, 12, 27, 1, 0, 0, tzinfo=timezone.utc)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "radar.db"
            conn = db.connect(db_path)
            try:
                run1 = db.create_run(
                    conn,
                    run_date="2026-12-26",
                    created_at="2026-12-26T01:00:00Z",
                    window_start="2026-12-01",
                    window_end="2026-12-26",
                    w4_elapsed_days=4.04,
                )
                r1_raw = [
                    RawSignal(
                        title="OpenCode v2.6.0 Rune runtime",
                        url="https://opencode.ai/changelog/v2.6.0?utm_source=hn",
                        source="HN Story",
                        published_at="2026-12-17",
                        metric_text="500 pts · 200 cmts",
                        metric_value=500.0,
                        niche_hint="agents",
                    ),
                    RawSignal(
                        title="NSA PQC cryptography advisory",
                        url="https://www.nsa.gov/pqc/",
                        source="HN Story",
                        published_at="2026-12-02",
                        metric_text="2,785 pts · 1,302 cmts",
                        metric_value=2785.0,
                        niche_hint="security",
                    ),
                ]
                r1_scored = score_and_select_signals(r1_raw, config, now_utc=now)
                persisted1 = db.upsert_signals(conn, run1, r1_scored)
                self.assertTrue(all(s.status_badge == "NEW" for s in persisted1))

                # Upsert auxiliary tables twice to verify idempotency
                vols = [
                    EntityVolumePoint("OpenCode", "agents", "W4", "2026-12-22", "2026-12-26", 4.04, 180)
                ]
                labs = [LabSentimentPoint("Anthropic", "2026-12", -34, "2026-12-26")]
                decays = [
                    ModelDecayPoint("Claude Opus 5.5", "post_launch_decay", "2026-09-22", 49, -16, -65, 2024)
                ]
                comments = [
                    CommentQuote("51066180", "OpenCode", "u1", "2026-12-26", '"great"', "https://news.ycombinator.com/item?id=51066180", "pos", "OpenCode")
                ]
                db.upsert_entity_volumes(conn, run1, vols)
                db.upsert_entity_volumes(conn, run1, vols)
                db.upsert_lab_sentiments(conn, run1, labs)
                db.upsert_lab_sentiments(conn, run1, labs)
                db.upsert_model_decays(conn, run1, decays)
                db.upsert_model_decays(conn, run1, decays)
                db.upsert_comments(conn, run1, comments)
                db.upsert_comments(conn, run1, comments)

                self.assertEqual(conn.execute("SELECT COUNT(*) FROM entity_volume").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM lab_sentiment").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM model_decay").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0], 1)

                # Run 2: OpenCode rises sharply (RISING), NSA stays flat (SEEN), DeepSeek is brand new (NEW)
                run2 = db.create_run(
                    conn,
                    run_date="2026-12-27",
                    created_at="2026-12-27T01:00:00Z",
                    window_start="2026-12-01",
                    window_end="2026-12-27",
                    w4_elapsed_days=5.04,
                )
                r2_raw = [
                    RawSignal(
                        title="OpenCode v2.6.0 Rune runtime",
                        url="https://opencode.ai/changelog/v2.6.0",
                        source="HN Story",
                        published_at="2026-12-17",
                        metric_text="1,041 pts · 634 cmts",
                        metric_value=1041.0,
                        niche_hint="agents",
                    ),
                    RawSignal(
                        title="NSA PQC cryptography advisory",
                        url="https://nsa.gov/pqc",
                        source="HN Story",
                        published_at="2026-12-02",
                        metric_text="2,790 pts · 1,305 cmts",
                        metric_value=2790.0,
                        niche_hint="security",
                    ),
                    RawSignal(
                        title="DeepSeek v4.1 Flash local inference release",
                        url="https://api-docs.deepseek.com/updates",
                        source="HN Story",
                        published_at="2026-12-27",
                        metric_text="1,500 pts · 450 cmts",
                        metric_value=1500.0,
                        niche_hint="local",
                    ),
                ]
                r2_scored = score_and_select_signals(r2_raw, config, now_utc=now)
                persisted2 = db.upsert_signals(conn, run2, r2_scored)
                badges = {s.title: s.status_badge for s in persisted2}
                self.assertEqual(badges["OpenCode v2.6.0 Rune runtime"], "RISING")
                self.assertEqual(badges["NSA PQC cryptography advisory"], "SEEN")
                self.assertEqual(badges["DeepSeek v4.1 Flash local inference release"], "NEW")
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0], 3)

                # History search
                found = db.history_search(conn, query="OpenCode", limit=5)
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0]["seen_count"], 2)
                self.assertEqual(found[0]["status_badge"], "RISING")
                self.assertEqual(found[0]["first_seen_date"], "2026-12-26")
                self.assertEqual(found[0]["last_seen_date"], "2026-12-27")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
