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
  - `db.py`: SQLite (`data/radar.db`, gitignored) with idempotent upserts, safe backward-compatible migrations, persisted AGY enrichment overrides, and run-to-run `NEW` / `RISING` / `SEEN` tagging.
  - `render_json.py`: Exports `docs/data/latest.json`, immutable `docs/data/issues/YYYY-MM-DD.json`, and `docs/data/index.json` manifest (including all 4 rubric sub-scores, precomputed `eval_scores`, comment `sentiment`/`note_vi`, and enrichment provenance `enriched_by`/`summary_vi`).
  - `render_html.py` & `render_md.py`: Writes self-contained inline HTML snapshots to `docs/inline/latest.html` and `docs/issues/YYYY-MM-DD.html` (preserving Vite-built `docs/index.html` whenever `docs/assets/` exists), plus `briefings/YYYY-MM-DD.md`.
- **Daily Mac AGY + Orca (`08:30 JST`) → `main:/docs` Static Pipeline:**
  - Every morning at `08:30 JST`, Orca invokes Antigravity (AGY) on Mac to run a 2-step enrichment flow:
    1. `radar collect --export-candidates <path>` gathers fresh signals/metrics into SQLite and exports a compact JSON bundle of selected signals and verbatim HN comments.
    2. AGY synthesizes grounded Vietnamese `fact`/`takeaway`, comment `sentiment`/`note_vi`, and executive `summary_vi` into an enrichment JSON file.
    3. `radar build --enrichment <path>` validates and persists overrides into SQLite (strictly enforcing the 4 Horizon profiles, clamping `score` to `[0.0, 10.0]`, validating `positive|negative|neutral` comment sentiments, and guaranteeing zero `….` / `。.`) and updates `docs/data/*`, `docs/inline/latest.html`, `docs/issues/YYYY-MM-DD.html`, and `briefings/YYYY-MM-DD.md` without touching Vite's `docs/index.html` or `docs/assets/*`.
    4. Changes under `docs/` and `briefings/` are committed and pushed to `main`, where GitHub Pages serves `main:/docs` statically with `docs/.nojekyll` disabling Jekyll.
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

# Collect only (live or offline fixture) + optional candidate export for AGY enrichment
PYTHONPATH=src python3 -m radar collect \
  --db data/radar.db \
  --config config/radar.json \
  --export-candidates /tmp/radar-candidates.json

PYTHONPATH=src python3 -m radar collect \
  --db /tmp/test.db \
  --offline-fixture tests/fixtures/sample_offline_run.json \
  --export-candidates /tmp/candidates.json

# Render JSON, inline HTML, and Markdown from SQLite (with optional AGY enrichment JSON)
PYTHONPATH=src python3 -m radar build \
  --db data/radar.db \
  --docs-dir docs \
  --briefings-dir briefings \
  --enrichment /tmp/radar-enrichment.json

# Single-command run with enrichment JSON
PYTHONPATH=src python3 -m radar run \
  --db data/radar.db \
  --docs-dir docs \
  --briefings-dir briefings \
  --enrichment /tmp/radar-enrichment.json

# Search historical signals stored in SQLite
PYTHONPATH=src python3 -m radar history --db data/radar.db --query "OpenCode" --limit 10
```

### AGY Enrichment JSON Schema (`--enrichment`)

```json
{
  "meta": {
    "enriched_by": "Antigravity (AGY)",
    "summary_vi": "Tóm tắt điều hành 1-2 câu bằng tiếng Việt."
  },
  "signals": {
    "<canonical_url>": {
      "fact": "Câu dữ liệu đã xác minh bằng tiếng Việt.",
      "takeaway": "Góc nhìn/khuyến nghị bằng tiếng Việt.",
      "profile": "Policy & Trust | Engine / OSS | Research | Security Advisory",
      "score": 9.1
    }
  },
  "comments": {
    "<hn_item_id>": {
      "sentiment": "positive | negative | neutral",
      "note_vi": "Nhãn/lý do ngắn gọn bằng tiếng Việt"
    }
  }
}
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

### Production (`main:/docs` Static Serving — Recommended)

1. Push `main` (including `docs/.nojekyll`, the Vite-built `docs/index.html` + `docs/assets/`, and AGY-enriched `docs/data/*`).
2. In **Repository Settings → Pages**, set **Source** to **Deploy from a branch**, select branch **`main`** and folder **`/docs`**.
3. `docs/.nojekyll` disables Jekyll processing so GitHub Pages serves Vite's `docs/assets/*` and `docs/data/*` directly without mangling paths.
4. Daily updates at **`08:30 JST`** run on Mac via Orca + Antigravity (AGY) using `radar collect --export-candidates` followed by `radar build --enrichment`, then push updated `docs/data/*`, `docs/inline/latest.html`, `docs/issues/*`, and `briefings/*` to `main`.

### Manual Fallback Workflow

`.github/workflows/radar-pages.yml` is strictly **`workflow_dispatch`-only** (no automatic scheduled trigger) so GitHub Actions never overwrites AGY's daily enriched `docs/data/*`. You can trigger it manually from **Actions → Build & Deploy Radar Pages (Manual Fallback)** if you ever want an on-demand CI build and verification run.
