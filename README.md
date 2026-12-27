# Personal Tech & Sentiment Radar

Zero-dependency Python 3.11+ & SQLite radar pipeline tracking four focused niches:

- **Coding Agents & Dev Tools** (`agents`)
- **Open/Local LLM & Inference** (`local`)
- **AI Labs & Model Sentiment** (`labs`)
- **Infra / DevOps / Security** (`security`)

Combines Horizon-style Processing Profiles, strict per-niche quota balancing (`4 / niche`, 16 total signals), Hacker News exact-match weekly comment-volume tracking (`typoTolerance=false`), lab sentiment vs post-launch model decay tracking, SQLite run-diffing (`NEW` / `RISING` / `SEEN`), and a self-contained static HTML dashboard + daily Vietnamese Markdown briefing.

## Architecture

- **Zero external dependencies**: Python 3.11+ standard library only (`sqlite3`, `urllib.request`, `html.parser`, `json`, `argparse`, `unittest`).
- **Collectors** (`src/radar/collectors/`):
  - `hn.py`: HN Algolia exact-match 4-week comment volume (`W1`–`W4*` with exact elapsed days for partial `W4*`), bounded top stories, and verbatim comment quotes with `news.ycombinator.com/item?id=...` links.
  - `github_trending.py`: Stdlib HTML parser for `github.com/trending?since=daily|weekly|monthly` with optional GitHub REST API enrichment and graceful rate-limit fallback.
  - `hf_papers.py`: Hugging Face Daily Papers API collector across recent days sorted by upvotes.
  - `hn_sentiment.py`: Stdlib table parser for `adriankrebs.ch/hn-lab-sentiment/` keeping monthly lab sentiment, ≥1-month post-launch model decay, and 45-day launch-window highlights strictly separated.
- **Horizon Rubric & Quota Balancer** (`src/radar/scoring.py`):
  - Weights (`config/radar.json`): `novelty 0.30`, `technical_depth 0.25`, `community_velocity 0.25`, `niche_fit 0.20` (clamped `0.0–10.0`).
  - Strictly 4 Processing Profiles: `Policy & Trust`, `Engine / OSS`, `Research`, `Security Advisory`.
  - URL + title Jaccard deduplication and strict `4 / niche` quota balancing.
  - Pluggable `ClassifierProtocol` hook for optional LLM batch classification (disabled by default; deterministic classifier works out of the box with zero API keys).
- **Persistence** (`src/radar/db.py`):
  - SQLite (`data/radar.db`, gitignored) with idempotent upserts across `runs`, `signals`, `run_signals`, `entity_volume`, `lab_sentiment`, `model_decay`, and `comments`.
  - Run-to-run diff tags every signal as `NEW`, `RISING`, or `SEEN`.
- **Renderers** (`src/radar/render_html.py`, `src/radar/render_md.py`):
  - `docs/index.html` and `docs/issues/YYYY-MM-DD.html`: 100% self-contained (zero CDN links/fonts/images), Orca inline-visual & standalone light/dark compatible, accessible ARIA tabs/filters/sort, responsive CSS diverging bars, and safe DOM construction.
  - `briefings/YYYY-MM-DD.md`: Concise Vietnamese daily Markdown briefing separating verified facts (`Dữ liệu`) from inference (`Góc nhìn`).

## CLI Usage

Run directly from the repository root with zero installs:

```bash
# Full live collect + score + build
PYTHONPATH=src python3 -m radar run --db data/radar.db --docs-dir docs --briefings-dir briefings

# Collect only (live or offline fixture)
PYTHONPATH=src python3 -m radar collect --db data/radar.db --config config/radar.json
PYTHONPATH=src python3 -m radar collect --db /tmp/test.db --offline-fixture tests/fixtures/sample_offline_run.json

# Build static HTML & Markdown from existing SQLite database
PYTHONPATH=src python3 -m radar build --db data/radar.db --docs-dir docs --briefings-dir briefings

# Search historical signals stored in SQLite
PYTHONPATH=src python3 -m radar history --db data/radar.db --query "OpenCode" --limit 10
```

## Testing

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Offline fixture runs allow full end-to-end verification without any network calls:

```bash
PYTHONPATH=src python3 -m radar run \
  --db /tmp/radar-offline.db \
  --docs-dir /tmp/radar-docs \
  --briefings-dir /tmp/radar-briefings \
  --offline-fixture tests/fixtures/sample_offline_run.json
```

## GitHub Pages Enablement

1. Push the repository to GitHub (including generated `docs/index.html` and `.github/workflows/radar-pages.yml`).
2. In **Repository Settings → Pages**, set **Source** to **GitHub Actions**.
3. Run the **Build & Deploy Radar Pages** workflow via **Actions → Run workflow** (or uncomment the daily `schedule` cron in `.github/workflows/radar-pages.yml`).
