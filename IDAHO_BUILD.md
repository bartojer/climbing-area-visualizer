# Idaho Offline Data Build

The implemented build converts live OpenBeta Idaho data into frozen local
Parquets, an auditable hierarchy, compact chart icons, and collision-free
semantic-zoom GeoJSON.

## Build

```powershell
.\.venv\Scripts\python.exe -B build_idaho_snapshot.py `
  --output-dir data\idaho_snapshot `
  --batch-size 5

.\.venv\Scripts\python.exe -B build_idaho_catalog.py `
  --snapshot-dir data\idaho_snapshot `
  --output-root data\idaho_catalog

.\.venv\Scripts\python.exe -B validate_idaho_build.py `
  --snapshot-dir data\idaho_snapshot `
  --flat-parquet openbeta-climbs.parquet `
  --catalog-manifest data\idaho_catalog\f0824c1430e62b6f-c2\manifest.json
```

The snapshot builder resumes automatically from `state.json`. Each successful
area response is cached independently before traversal continues.

## Current Capture

- Capture ID: `f0824c1430e62b6f`
- Capture window: 2026-07-03 19:18:41 through 19:21:00 UTC
- Areas: 759
- Candidate routes: 3,920
- Included top-rope/sport/trad routes: 3,050
- Excluded: 863 bouldering, 6 mixed, 1 unsupported type
- Display nodes: 489
- Unique source/cluster icon matrices: 471
- Runtime features: 1 at zoom 4 through 298 at zoom 16
- Projected 32-pixel collisions after clustering: 0 at every zoom

The capture is not transactionally atomic because OpenBeta does not expose a
snapshot transaction. Its response window is recorded, all downstream work is
offline, and this capture matched the current flat Idaho Parquet exactly.

## Outputs

```text
data/idaho_snapshot/
  raw/areas/*.json
  normalized/areas.jsonl
  normalized/climbs.jsonl
  areas.parquet
  climbs.parquet
  manifest.json
  crosscheck.json

data/idaho_catalog/f0824c1430e62b6f-c2/
  manifest.json
  hierarchy/
    index.json
    a-*/node.json
  runtime/
    catalog.json
    icons/*.svg
    zoom/z04.geojson ... z16.geojson
```

Folder segments are short UUID-derived identifiers to remain portable on
Windows. Human-readable names and relative paths are available in
`hierarchy/index.json`.

The catalog's only visual assets are the deduplicated circle charts in
`runtime/icons`. Hierarchy folders contain audit data only; they do not duplicate
the SVGs.

## Verification

```powershell
.\.venv\Scripts\python.exe -B -m unittest -v
```

The catalog build additionally fails if tree ownership is inconsistent, route
accounting does not reconcile, a positive node is unmappable, semantic zoom
duplicates or loses an included matrix, or spatial clustering leaves icons
within the configured collision distance. The cross-check fails if any runtime
icon is missing or orphaned, if the manifest count differs, or if a visual asset
appears anywhere outside `runtime/icons/*.svg`.

## Next Boundary

The validated Dierkes PMTiles pilot and its source audit are documented in
`DIERKES_BASEMAP_AUDIT.md`. The implementation-ready rendering architecture is
documented in `DIERKES_RENDERING_DESIGN.md`; the recommended scalable
alternative is analyzed in `DIERKES_RENDERING_RECONSIDERATION.md`, and the
accepted V1.5 architecture is recorded in `DIERKES_RENDERING_DECISION.md`.
The first implementation slice and its measured output are documented in
`DIERKES_RENDER_DATA.md`. The runnable laptop pilot is documented in
`RUN_OFFLINE_MAP.md`. It now consumes the audited archive and stable render-data
contract with:

1. a localized label-free and sprite-free basemap style
2. on-demand generated circle charts in a minimal offline MapLibre application
3. a range-capable loopback server and responsive laptop/phone browser layout

The next data milestone is an Idaho Protomaps extract after the Dierkes pilot is
used outside the development environment.

Basemap labels and glyph packaging remain a separate later decision.
