# Personal Tech & Sentiment Radar

Zero-dependency Python 3.11+ & SQLite radar pipeline paired with a React 19 + Vite + Tailwind CSS v4 + **Knowns UI** interactive dashboard tracking four focused niches:

- **Coding Agents & Dev Tools** (`agents`)
- **Open/Local LLM & Inference** (`local`)
- **AI Labs & Model Sentiment** (`labs`)
- **Infra / DevOps / Security** (`security`)

Combines Horizon-style Processing Profiles, strict per-niche quota balancing (`4 / niche`, 16 total signals), Hacker News exact-match weekly comment-volume tracking (`typoTolerance=false`), lab sentiment vs post-launch model decay tracking, SQLite run-diffing (`NEW` / `RISING` / `SEEN`), structured JSON snapshots (`docs/data/*.json`), a Knowns UI React dashboard (`docs/index.html` + `docs/assets/`), a self-contained Orca inline HTML snapshot (`docs/inline/latest.html`), and a daily Vietnamese Markdown briefing (`briefings/YYYY-MM-DD.md`).

## Architecture

- **Python Pipeline (zero pip dependencies)** (`src/radar/`):
  - `collectors/hn.py`: HN Algolia exact-match 4-week comment volume (`W1`–`W4*` with exact elapsed days for partial `W4*`), bounded top stories, and verbatim comment quotes centered around the matched entity phrase with `news.ycombinator.com/item?id=...` permalinks.
  - `collectors/github_trending.py`: Stdlib HTML parser for `github.com/trending?since=daily|weekly|monthly` with optional GitHub REST API enrichment and graceful rate-limit fallback.
  - `collectors/hf_papers.py`: Hugging Face Daily Papers API collector across recent days sorted by upvotes.
  - `collectors/hn_sentiment.py`: Stdlib table parser for `adriankrebs.ch/hn-lab-sentiment/` keeping monthly lab sentiment, ≥1-month post-launch model decay, and 45-day launch-window highlights strictly separated.
  - `scoring.py`: Horizon rubric (`novelty 0.30`, `technical_depth 0.25`, `community_velocity 0.25`, `niche_fit 0.20`), strict 4 Processing Profiles (`Policy & Trust`, `Engine / OSS`, `Research`, `Security Advisory`), URL + Jaccard title deduplication, and strict `4 / niche` quota balancing.
  - `db.py`: SQLite (`data/radar.db`, gitignored) with idempotent upserts and run-to-run `NEW` / `RISING` / `SEEN` tagging.
  - `render_json.py`: Exports `docs/data/latest.json`, immutable `docs/data/issues/YYYY-MM-DD.json`, and `docs/data/index.json` manifest (including all 4 rubric sub-scores and precomputed `eval_scores` for `EvalScore`).
  - `render_html.py` & `render_md.py`: Writes self-contained inline HTML snapshots to `docs/inline/latest.html` and `docs/issues/YYYY-MM-DD.html` (preserving Vite-built `docs/index.html` whenever `docs/assets/` exists), plus `briefings/YYYY-MM-DD.md`.
- **Knowns UI React 19 Dashboard** (`web/`):
  - Vendored MIT-licensed Knowns UI components pinned to commit `d30e80d16272ee65d7539b04f2cff0da6f00592e` (see [web/THIRD_PARTY_NOTICES.md](web/THIRD_PARTY_NOTICES.md)).
  - **Style Language (`data-kn-style`):** Defaults to **`Ink`** (`<html data-kn-style="ink" class="dark">` — dark graphite 4-layer OKLCH surface hierarchy, `14px/9px` radius, `120/180/280ms` motion) with live toggle to **`Swiss`** (`<html data-kn-style="swiss">` — crisp light monochrome hairline, zero shadows, `2px/2px` radius, `70/110/180ms` motion).
  - Local system font stack only (zero external font CDN requests), WCAG AA `>= 4.5:1` contrast, `>= 12px` computed font-size floor, `tabular-nums`, and `prefers-reduced-motion: reduce` support.
  - Features `AppShell` + collapsible `Sidebar` + mobile `Sheet` drawer, `KpiStrip` with `Sparkline` & real comparative bars, `AreaTrendCard` + `EvalScore` analytics pair, `Tabs` Observatory, Horizon `SignalFeed` with niche/profile filters + `/` instant search, `Sheet` Signal Inspector with 4 rubric `Progress` bars, and `ReadingComfort` text scale control.

## Python Pipeline CLI

Run directly from the repository root with zero Python installs:

```bash
# Full live collect + score + JSON/HTML/Markdown build
PYTHONPATH=src python3 -m radar run --db data/radar.db --docs-dir docs --briefings-dir briefings

# Collect only (live or offline fixture)
PYTHONPATH=src python3 -m radar collect --db data/radar.db --config config/radar.json
PYTHONPATH=src python3 -m radar collect --db /tmp/test.db --offline-fixture tests/fixtures/sample_offline_run.json

# Render JSON, inline HTML, and Markdown from existing SQLite database
PYTHONPATH=src python3 -m radar build --db data/radar.db --docs-dir docs --briefings-dir briefings

# Search historical signals stored in SQLite
PYTHONPATH=src python3 -m radar history --db data/radar.db --query "OpenCode" --limit 10
```

## Web Dashboard Development & Build (`web/`)

```bash
cd web
npm install

# Local Vite dev server (serves docs/data/*.json via relative path)
npm run dev

# Typecheck and production build into ../docs (cleans only ../docs/assets)
npm run typecheck
npm run build
```

`web/vite.config.ts` compiles with `base: './'`, `outDir: '../docs'`, and `emptyOutDir: false` so `docs/data/`, `docs/issues/`, and `docs/inline/` stay intact across rebuilds.

## Testing

```bash
# Python unit tests
PYTHONPATH=src python3 -m unittest discover -s tests -v

# TypeScript check + production bundle
cd web && ./node_modules/.bin/tsc --noEmit && npm run build
```

## GitHub Pages Deployment

1. Push the repository to GitHub (including `.github/workflows/radar-pages.yml`, `src/`, `web/`, and generated `docs/`).
2. In **Repository Settings → Pages**, set **Source** to **GitHub Actions**.
3. Run the **Build & Deploy Radar Pages** workflow via **Actions → Run workflow** (runs Python tests, live `radar run`, `npm ci && npx tsc --noEmit && npm run build`, and deploys `docs/` to GitHub Pages).
