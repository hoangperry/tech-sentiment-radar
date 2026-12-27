"""Unit tests for all four stdlib collectors and exact-match Algolia query hygiene."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

from radar.collectors.github_trending import (
    collect_github_trending,
    enrich_repo_metadata,
    parse_github_trending_html,
)
from radar.collectors.hf_papers import collect_hf_papers, parse_hf_papers_payload
from radar.collectors.hn import (
    _clean_comment_text,
    build_exact_match_url,
    collect_entity_volumes,
    collect_top_stories,
    collect_verbatim_comments,
    compute_four_week_windows,
)
from radar.collectors.hn_sentiment import collect_hn_sentiment, parse_hn_sentiment_html


class TestHNCollector(unittest.TestCase):
    def test_exact_match_query_hygiene(self) -> None:
        url = build_exact_match_url("Claude Code", 1700000000, 1700604800, hits_per_page=0)
        parsed = urlsplit(url)
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["query"], ['"Claude Code"'])
        self.assertEqual(qs["typoTolerance"], ["false"])
        self.assertEqual(qs["restrictSearchableAttributes"], ["comment_text"])
        self.assertEqual(qs["tags"], ["comment"])
        self.assertIn("created_at_i>=1700000000,created_at_i<1700604800", qs["numericFilters"][0])

    def test_four_week_windows_exact_elapsed_days(self) -> None:
        now = datetime(2026, 12, 27, 0, 57, 36, tzinfo=timezone.utc)
        windows = compute_four_week_windows(now)
        self.assertEqual([w[0] for w in windows], ["W1", "W2", "W3", "W4"])
        self.assertEqual(windows[0][3], 7.0)
        self.assertEqual(windows[1][3], 7.0)
        self.assertEqual(windows[2][3], 7.0)
        self.assertAlmostEqual(windows[3][3], 5.04, places=2)

    def test_collect_entity_volumes_graceful_partial_error(self) -> None:
        calls: list[str] = []

        def fake_fetch(url: str, timeout: float = 15.0):
            calls.append(url)
            if "Ollama" in url:
                raise TimeoutError("simulated timeout")
            return {"nbHits": 42}

        now = datetime(2026, 12, 27, 1, 0, 0, tzinfo=timezone.utc)
        pts, _, warns = collect_entity_volumes(
            {"local": ["llama.cpp", "Ollama"]},
            now,
            fetcher=fake_fetch,
        )
        self.assertEqual(len(pts), 4)
        self.assertTrue(all(p.entity == "llama.cpp" and p.comment_count == 42 for p in pts))
        self.assertEqual(len(warns), 4)
        self.assertTrue(all("typoTolerance=false" in u for u in calls))

    def test_collect_stories_and_verbatim_comments(self) -> None:
        def fake_story_fetch(url: str, timeout: float = 15.0):
            return {
                "hits": [
                    {
                        "objectID": "51000001",
                        "title": "Show HN: Fast Rust local LLM engine",
                        "url": "https://example.com/rust-llm",
                        "points": 320,
                        "num_comments": 95,
                        "created_at": "2026-12-25T10:00:00Z",
                        "author": "alice",
                    }
                ]
            }

        now = datetime(2026, 12, 27, 1, 0, 0, tzinfo=timezone.utc)
        stories, warns = collect_top_stories(now, fetcher=fake_story_fetch)
        self.assertEqual(len(stories), 1)  # deduplicated across queries
        self.assertEqual(warns, [])
        self.assertIn("320 pts", stories[0].metric_text)

        def fake_comment_fetch(url: str, timeout: float = 15.0):
            return {
                "hits": [
                    {
                        "objectID": "51068888",
                        "author": "bob",
                        "created_at": "2026-12-26T12:00:00Z",
                        "comment_text": "<p>OpenCode works great and saved us hours migrating our local CI workflow.</p>",
                    }
                ]
            }

        quotes, q_warns = collect_verbatim_comments(
            {"agents": ["OpenCode"]},
            now,
            max_quotes=4,
            fetcher=fake_comment_fetch,
        )
        self.assertEqual(q_warns, [])
        self.assertEqual(len(quotes), 1)
        self.assertEqual(quotes[0].url, "https://news.ycombinator.com/item?id=51068888")
        self.assertEqual(quotes[0].tone, "pos")

    def test_clean_comment_text_centers_around_late_match_phrase(self) -> None:
        prefix = "I spent the last month evaluating several different editor workflows across macOS and Linux with various proprietary plugins and cloud sandboxes before deciding what actually held up in production. "
        middle = "Switching to OpenCode on Rune cut our cold-start latency dramatically and kept local git diffs fast."
        suffix = " After three weeks of daily usage across multiple monorepos we have not looked back at all."
        raw = f"<p>{prefix}{middle}{suffix}</p>"
        cleaned = _clean_comment_text(raw, max_len=190, match_phrase="OpenCode")
        self.assertIn("OpenCode", cleaned)
        self.assertTrue(cleaned.startswith("\u2026"))
        self.assertTrue(cleaned.endswith("\u2026"))
        self.assertLessEqual(len(cleaned), 192)
        self.assertNotIn("\u2026.", cleaned)


class TestGitHubTrendingCollector(unittest.TestCase):
    SAMPLE_HTML = """
    <article class="Box-row">
      <div class="float-right"><svg><path d="M8 .25"></path></svg><span>Sponsor</span><span>Star</span></div>
      <h2 class="h3 lh-condensed"><a href="/BaaRai/ARTEX">BaaRai / ARTEX</a></h2>
      <p class="col-9">AI autonomous penetration testing system.</p>
      <span itemprop="programmingLanguage">Go</span>
      <a href="/BaaRai/ARTEX/stargazers">53,894</a>
      <a href="/BaaRai/ARTEX/forks">19,344</a>
      <span class="float-sm-right">32,184 stars this month</span>
    </article>
    """

    def test_parse_github_trending(self) -> None:
        items = parse_github_trending_html(self.SAMPLE_HTML, since="monthly", run_date="2026-12-27")
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item.url, "https://github.com/BaaRai/ARTEX")
        self.assertEqual(item.summary, "AI autonomous penetration testing system.")
        self.assertNotIn("Sponsor", item.title)
        self.assertEqual(item.extra["language"], "Go")
        self.assertEqual(item.extra["total_stars"], 53894)
        self.assertEqual(item.extra["forks"], 19344)
        self.assertEqual(item.extra["stars_in_period"], 32184)
        self.assertEqual(item.metric_text, "+32,184 stars / tháng")

    def test_enrich_repo_graceful_fallback_and_success(self) -> None:
        item = parse_github_trending_html(self.SAMPLE_HTML, since="monthly")[0]

        def fail_fetch(url: str, timeout: float = 10.0, headers=None):
            raise RuntimeError("403 rate limit")

        enrich_repo_metadata(item, fetcher=fail_fetch)
        self.assertEqual(item.extra["total_stars"], 53894)

        def ok_fetch(url: str, timeout: float = 10.0, headers=None):
            return {"stargazers_count": 54000, "forks_count": 19500, "created_at": "2026-10-01T00:00:00Z"}

        enrich_repo_metadata(item, fetcher=ok_fetch)
        self.assertEqual(item.extra["total_stars"], 54000)
        self.assertEqual(item.extra["created_at"], "2026-10-01")

    def test_collect_github_trending_network_failure(self) -> None:
        def fail_text(url: str, timeout: float = 15.0):
            raise OSError("network down")

        items, warns = collect_github_trending(text_fetcher=fail_text)
        self.assertEqual(items, [])
        self.assertEqual(len(warns), 1)


class TestHFPapersCollector(unittest.TestCase):
    def test_parse_and_sort_by_upvotes(self) -> None:
        payload = [
            {"paper": {"id": "2612.00001", "title": "Paper Low", "upvotes": 12}, "publishedAt": "2026-12-26T00:00:00Z"},
            {"paper": {"id": "2612.00002", "title": "Paper High", "upvotes": 181}, "publishedAt": "2026-12-25T00:00:00Z"},
        ]
        parsed = parse_hf_papers_payload(payload)
        self.assertEqual(len(parsed), 2)

        now = datetime(2026, 12, 27, 0, 0, 0, tzinfo=timezone.utc)
        items, warns = collect_hf_papers(now, lookback_days=1, fetcher=lambda url, timeout=15.0: payload)
        self.assertEqual(warns, [])
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].extra["paper_id"], "2612.00002")
        self.assertEqual(items[0].url, "https://huggingface.co/papers/2612.00002")


class TestHNSentimentCollector(unittest.TestCase):
    SAMPLE_HTML = """
    <div data-updated="2026-12-26"></div>
    <table>
      <tr><th>Month (net)</th><th>OpenAI</th><th>Anthropic</th><th>Google</th><th>Mistral</th></tr>
      <tr><td>2026-10</td><td>-31</td><td>-20</td><td>-16</td><td>-6</td></tr>
      <tr><td>2026-11</td><td>-29</td><td>-23</td><td>-17</td><td>-6</td></tr>
      <tr><td>2026-12</td><td>-33</td><td>-34</td><td>-14</td><td>1</td></tr>
    </table>
    <table>
      <tr><th>Model</th><th>Release</th><th>Ratings</th><th>Negative (%)</th><th>Positive (%)</th><th>Net (pp)</th><th>Change (pp)</th></tr>
      <tr><td>Claude Opus 5.6</td><td>2026-12-21</td><td>227</td><td>49</td><td>40</td><td>-10</td><td>-65</td></tr>
    </table>
    <table>
      <tr><th>Model</th><th>Release</th><th>Net at launch</th><th>Latest net</th><th>Change</th><th>Ratings</th></tr>
      <tr><td>Claude Opus 5.5</td><td>2026-09-22</td><td>49</td><td>-16</td><td>-65</td><td>2024</td></tr>
    </table>
    """

    def test_parses_tables_and_separates_decay_from_launch_window(self) -> None:
        labs, decays, launches, updated, warns = parse_hn_sentiment_html(self.SAMPLE_HTML)
        self.assertEqual(updated, "2026-12-26")
        self.assertEqual(warns, [])
        months = sorted({x.month for x in labs})
        self.assertEqual(months, ["2026-11", "2026-12"])
        self.assertTrue(any(x.lab == "Google / Gemini" and x.month == "2026-12" and x.net_score == -14 for x in labs))

        # Strictly separated!
        self.assertEqual(len(decays), 1)
        self.assertEqual(decays[0].model, "Claude Opus 5.5")
        self.assertEqual(decays[0].window_type, "post_launch_decay")
        self.assertEqual(decays[0].delta_net, -65)

        self.assertEqual(len(launches), 1)
        self.assertEqual(launches[0].model, "Claude Opus 5.6")
        self.assertEqual(launches[0].window_type, "launch_45d")
        self.assertEqual(launches[0].latest_net, -10)

    def test_graceful_fallback_when_layout_breaks(self) -> None:
        labs, decays, launches, updated, warns = parse_hn_sentiment_html("<html><body><p>Changed layout</p></body></html>")
        self.assertEqual(labs, [])
        self.assertEqual(decays, [])
        self.assertEqual(launches, [])
        self.assertEqual(updated, "")
        self.assertGreaterEqual(len(warns), 2)

    def test_collect_network_failure_fallback(self) -> None:
        labs, decays, launches, _, warns = collect_hn_sentiment(
            text_fetcher=lambda url, timeout=15.0: (_ for _ in ()).throw(OSError("offline"))
        )
        self.assertEqual(labs, [])
        self.assertEqual(decays, [])
        self.assertEqual(launches, [])
        self.assertEqual(len(warns), 1)


if __name__ == "__main__":
    unittest.main()
