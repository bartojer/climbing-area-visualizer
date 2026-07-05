# Repository Guidelines

## Project Structure & Module Organization

`openbeta_map/` contains the Python package for OpenBeta ingestion, classification, catalog generation, icons, and Dierkes render packs. Root-level `build_*.py`, `validate_idaho_build.py`, and `verify_basemap.py` are command-line entry points. The browser application lives in `web/` (`app.mjs`, `chart-renderer.mjs`, HTML, and CSS). Python tests are root-level `test_*.py` files; JavaScript tests are under `web/test/`. Generated snapshots, catalogs, GeoJSON, and chart registries live in `data/`. Treat capture/build IDs in data paths as immutable artifacts; generate a new directory instead of overwriting a validated build.

## Data Sources & Runtime Contracts

Use OpenBeta only unless scope is explicitly expanded. Use the live OpenBeta GraphQL API for hierarchy discovery and UUID traversal; use the OpenBeta Parquet export with DuckDB for bulk route filtering and offline analysis. Do not use the legacy `OpenBeta/climbing-data` route files as the primary source. Project priorities are coordinates, hierarchy, route types, then grades.

Select area packs by UUID subtree, never by clipping global aggregates to a bounding box. The current pilot root is Dierkes Lake (`d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea`). Its validated `r3` render pack conserves exactly 109 eligible routes at every zoom, uses seven bands from zoom 11 through 17, and renders 48 CSS-pixel charts from 96-pixel images at 2x density.

Exclude bouldering and mixed routes. When roped type flags overlap, assign the lowest type in this order: top rope, sport, trad. Prefer YDS grades; when YDS is absent or unparseable and French is present, use the canonical conversion in `openbeta_map/classification.py`. Difficulty buckets are 5.9 and lower, 5.10-5.12, and 5.13+.

The browser runtime must remain fully offline after installation: no CDN, runtime API, glyph, sprite, or network fallback. Circle charts are the only climbing symbols. Chart matrices are the runtime visual contract; do not add static PNG or SVG chart assets to the Dierkes render pack.

## Build, Test, and Development Commands

Run commands from the repository root in PowerShell:

```powershell
npm.cmd ci --ignore-scripts
npm.cmd start
.\.venv\Scripts\python.exe -B -m unittest -v
npm.cmd run test:web
.\.venv\Scripts\python.exe -B validate_idaho_build.py --snapshot-dir data\idaho_snapshot --flat-parquet openbeta-climbs.parquet --catalog-manifest data\idaho_catalog\f0824c1430e62b6f-c2\manifest.json
.\.venv\Scripts\python.exe -B verify_basemap.py data\basemaps\dierkes\20260703\provenance.json
```

`npm ci` installs the exact browser dependencies. `npm start` serves the offline map at `127.0.0.1:8765`. The next two commands run all Python and Node tests. The validator reconciles snapshot, source Parquet, and catalog output; the final command verifies the ignored local PMTiles archive against its committed provenance. See `IDAHO_BUILD.md` for full regeneration commands and `RUN_OFFLINE_MAP.md` for operating instructions.

## Coding Style & Naming Conventions

Use four spaces in Python, type hints, `snake_case` functions/modules, and `PascalCase` classes. Keep imports grouped as standard library, third-party, then local. JavaScript uses ES modules, two-space indentation, semicolons, `camelCase`, and double-quoted strings. No formatter or linter is configured; match adjacent code and keep diffs focused.

## Testing Guidelines

Python tests use `unittest`; JavaScript uses Node's built-in `node:test`. Name Python files `test_<feature>.py` and JS files `<feature>.test.mjs`. Add regression tests for classification, count conservation, hierarchy ownership, semantic zoom, server range requests, or chart geometry when changing those contracts. Run both suites before submitting.

## Commit & Pull Request Guidelines

History uses short, imperative, title-case subjects such as `Build runnable offline Dierkes map pilot`. Keep each commit scoped to one coherent change. Pull requests should explain behavior and data-contract impacts, list verification commands, link relevant issues or design documents, and include screenshots for visible map or responsive-layout changes. Do not commit `.venv/`, `node_modules/`, transient outputs, or local PMTiles archives.

Do not use the GitHub CLI (`gh`) for this repository. Use local Git for branches, commits, and pushes, and use the connected GitHub tools for pull-request operations.

## Security & Configuration

Keep the development server bound to loopback unless network exposure is explicitly designed and reviewed. Preserve exact dependency pins and use `npm.cmd audit --audit-level=moderate` and `pip-audit` when dependencies change.
