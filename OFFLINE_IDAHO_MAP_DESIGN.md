# Offline Idaho Climbing Map Design

Status: implemented through normalized capture, catalog projection, compact SVG
assets, and collision-free runtime GeoJSON; basemap packaging and map UI remain
separate future phases

## 1. Objective

Build an Idaho-first, fully offline map that runs on a laptop, tablet, or phone.
The map uses semantic zoom: broad OpenBeta areas appear while zoomed out, then
are replaced by increasingly specific areas until crag-level chart icons are
shown. Routes are data records, never map nodes or hierarchy folders.

Each chart icon uses the established rules:

- inner ring: `5.9 and lower`, `5.10-5.12`, `5.13+`
- outer ring: top rope, sport, trad within each difficulty span
- overlapping type precedence: top rope, then sport, then trad
- bouldering and mixed routes excluded
- French-only grades converted with the OpenBeta Sandbag scale
- center count shown at 32 CSS pixels or larger and abbreviated when needed

The climbing data remains OpenBeta-only. The offline basemap is an independent
OSM-derived reference layer.

## 2. Constraints

- No network connection may be assumed in the field.
- The first complete pack covers Idaho only.
- OpenBeta hierarchy identity is UUID-based; names are display labels only.
- OpenBeta hierarchy depth is variable.
- An area may contain routes directly and also contain child areas.
- Parent coordinates fall back to the midpoint of their descendant geographic
  extent, not a route-weighted centroid.
- Generated data and icons should be deterministic and reusable.
- The runtime must not crawl the generated folder tree to discover map data.

## 3. Initial Design

The initial design used the current OpenBeta Parquet as the primary route table,
resolved area paths through live GraphQL, generated one SVG per node, and placed
all application assets in a PWA service-worker cache.

```mermaid
flowchart LR
    G["Live OpenBeta GraphQL"] --> H["Area hierarchy"]
    P["OpenBeta flat Parquet"] --> A["Aggregate route counts"]
    H --> A
    A --> I["One SVG per area"]
    I --> W["Offline PWA cache"]
    B["Idaho PMTiles"] --> W
```

This is sufficient for a small demonstration, but it is not a sound final data
pipeline.

## 4. Reconsideration Findings

### 4.1 The flat Parquet is not a canonical hierarchy source

The current export stores only five fixed location columns and omits the mixed
route flag. It cannot reliably represent variable-depth OpenBeta paths, direct
route ownership, or synthetic `Direct Routes` leaves. Combining a weekly
Parquet snapshot with a live GraphQL tree can also produce temporal mismatches.

Revised decision: create a resumable Idaho snapshot directly from OpenBeta
GraphQL, then write project-owned normalized Parquet files. The current flat
Parquet remains useful for validation, but not as the canonical map build input.

### 4.2 Thousands of independent SVG files are poor runtime assets

Separate files are useful for inspection but inefficient for a map renderer.
MapLibre works best when features select named images from a sprite.

Revised decision: retain one deduplicated SVG source for each circle-chart
matrix under `runtime/icons`; do not copy icons into hierarchy folders. The pack
phase rasterizes those sources into a 2x PNG sprite and JSON index. Map features
reference an `icon_id`.

### 4.3 A large basemap should not be blindly precached

Browser storage limits and eviction behavior vary, especially on iOS. A large
PMTiles archive in a normal service-worker precache is not a dependable field
storage strategy.

Revised decision: distribute a versioned Idaho asset pack. Access to the
basemap goes through a storage adapter. The first web implementation can use a
locally served PMTiles file or browser-owned persistent storage; a future native
wrapper can use a packaged local file without changing the map or catalog code.

### 4.4 Folder hierarchy and runtime indexing solve different problems

A human-readable mirrored hierarchy is valuable for auditing, but walking it at
runtime is slower and complicates semantic zoom.

Revised decision: generate both forms from the same catalog:

- mirrored folders for inspection and provenance
- flat GeoJSON/manifest indexes for the map runtime

## 5. Revised Architecture

```mermaid
flowchart LR
    O["OpenBeta GraphQL"] --> S["Resumable Idaho snapshot"]
    S --> AP["areas.parquet"]
    S --> CP["climbs.parquet"]
    AP --> C["Canonical catalog builder"]
    CP --> C
    C --> AG["Bottom-up 3 x 3 aggregates"]
    AG --> H["Auditable hierarchy folders"]
    AG --> Z["Semantic zoom GeoJSON"]
    AG --> SP["Chart sprite + index"]

    PB["Protomaps Idaho PMTiles"] --> PK["Versioned Idaho asset pack"]
    H --> PK
    Z --> PK
    SP --> PK
    PK --> SA["Storage adapter"]
    SA --> M["MapLibre offline application"]
```

The build side is Python and DuckDB. The runtime side is a small TypeScript web
application using MapLibre GL JS and pmtiles.js, with no CDN dependencies.

## 6. Canonical Snapshot

The capture command begins at the verified Idaho UUID and walks `children` in
small batches. Every response is cached immediately, so the crawl can resume
after an API timeout or 502. OpenBeta does not expose a transactional snapshot,
so the manifest records the first and last response times and explicitly marks
the capture as non-atomic. Downstream assets use only that frozen capture and do
not mix it with later live responses.

### `areas.parquet`

| Field | Purpose |
| --- | --- |
| `area_uuid` | Stable OpenBeta identity |
| `parent_uuid` | Direct tree parent |
| `area_name` | Display label |
| `path_tokens` | Full variable-depth hierarchy |
| `latitude`, `longitude` | Direct OpenBeta coordinates, if present |
| `child_uuids` | Snapshot child identities |
| `snapshot_id` | Build provenance |

### `climbs.parquet`

| Field | Purpose |
| --- | --- |
| `climb_uuid` | Stable route identity |
| `area_uuid` | Area that directly owns the route |
| `climb_name` | Audit label |
| `grade_yds`, `grade_french` | Difficulty classification |
| route type flags | Includes top rope, sport, trad, bouldering, and mixed |
| `latitude`, `longitude` | Route coordinate when available |
| `snapshot_id` | Same frozen capture as the area table |

The raw GraphQL cache is retained alongside these files. It is evidence of what
was transformed and allows the Parquets to be rebuilt without another crawl.

## 7. Display-Node Projection

The OpenBeta tree is projected into map display nodes without changing source
UUIDs.

1. An area with routes and no children is a crag leaf.
2. An area with children but no direct routes is an aggregate parent.
3. An area with children and direct routes receives a deterministic synthetic
   child named `Direct Routes`.
4. The synthetic ID is UUIDv5 derived from the parent area UUID, so repeated
   builds produce the same identity.
5. Routes never become hierarchy nodes.

The real parent aggregates its synthetic direct-routes child and all real child
areas. This preserves every route without forcing a route-bearing parent to
become terminal.

## 8. Aggregation

Routes are classified once at leaf level. Each leaf stores a nine-cell matrix:

```text
                    Top rope   Sport   Trad
5.9 and lower
5.10-5.12
5.13+
```

Parent matrices are exact sums of child matrices. The builder verifies these
invariants for every node:

- matrix total equals included route count
- parent matrix equals direct/synthetic plus child matrices
- every included climb UUID is assigned exactly once
- excluded route counts have explicit reasons
- inner difficulty totals equal their outer type subdivisions

Semantic zoom conserves the included nine-cell matrix at every zoom. Branches
containing only excluded routes do not receive empty map markers; they remain in
the audit hierarchy, and their omission from each runtime zoom band is recorded
in the catalog validation report.

## 9. Coordinates

Coordinate precedence is deterministic:

1. Use the node's valid OpenBeta coordinate.
2. For a synthetic direct-routes leaf, use the bounding-box midpoint of its
   valid direct route coordinates.
3. Otherwise, use the bounding-box midpoint of descendant display-leaf
   coordinates.
4. If no valid coordinate exists anywhere below the node, mark it unmappable
   and preserve it in audit data without adding it to GeoJSON.

The midpoint is `(minimum + maximum) / 2` independently for latitude and
longitude. Idaho does not require antimeridian handling, but the catalog schema
does not prevent adding it later.

## 10. Semantic Zoom

Semantic zoom is precomputed, not inferred by the app from folder depth.
Variable OpenBeta depth makes fixed `region/area/crag` assumptions unreliable.

Each display node receives a `min_zoom` and `max_zoom`. The first Idaho heuristic
uses tree depth, descendant geographic extent, and child spacing:

1. Idaho is the root overview marker.
2. A parent's children become eligible at least one zoom step after the parent.
3. Children are delayed until their geographic spread is large enough for
   32-pixel icons to be meaningfully distinct.
4. Single-child chains may be collapsed for display while remaining intact in
   the audit hierarchy.
5. MapLibre collision detection handles remaining close icons.

After hierarchy replacement, deterministic spatial clustering merges any
remaining features whose 32-pixel icons would collide. Cluster matrices are
exact sums of their member nodes and use the same geographic midpoint rule.
Clusters dissolve as zoom provides enough room; coordinate-coincident nodes
remain safely aggregated instead of being silently hidden by the renderer.

The build emits one small GeoJSON file per zoom band. At an integer zoom change,
the map swaps to the precomputed active/clustered feature set. This makes parent
replacement and collision handling explicit and testable without network access.

The exact Idaho thresholds are intentionally treated as visual calibration,
not permanent domain rules. They should be tuned after the first interactive
map is inspected.

## 11. Chart Icons

- Render source: vector geometry derived from the nine-cell matrix.
- Runtime size: 32 CSS pixels initially.
- Raster source: 64 x 64 PNG at 2x pixel density.
- Center text: exact count through `999`; compact form such as `1.2k` above it.
- Empty nodes do not receive map icons.
- Hierarchy folders contain JSON audit data, not duplicate visual assets.
- Runtime icons are packed into a sprite atlas with a JSON index.

The runtime GeoJSON stores `icon_id`; MapLibre uses it through a symbol layer.
The raster atlas contains only circle charts. The basemap style uses fills,
lines, circles, and text labels without a separate POI/icon sprite, so no other
visual asset family is introduced.

## 12. Idaho Asset Pack

```text
packs/
  idaho/
    <snapshot-id>/
      pack.json
      provenance.json
      basemap/
        idaho.pmtiles
        style.json
        fonts/
      climbing/
        catalog.json
        chart-sprite.png
        chart-sprite@2x.png
        chart-sprite.json
        chart-sprite@2x.json
        zoom/
          z04.geojson
          z05.geojson
          ...
          z16.geojson
      hierarchy/
        a-1db1e8baa40e/
          a-f4466c3f1d59/
            node.json
            ...
```

Hierarchy directory segments use a type prefix plus the first 12 UUID hex
characters. Human-readable names live in each `node.json` and in
`hierarchy/index.json`. The initial slug-based folder design was rejected after
the real Idaho tree exceeded Windows path limits at normal hierarchy depth.

`pack.json` records input hashes, build-tool versions, OpenBeta snapshot time,
basemap date, geographic bounds, zoom range, file checksums, and licenses.

The basemap is a permitted Protomaps PMTiles extract rather than scraped tiles
from `tile.openstreetmap.org`. Its local style deliberately omits non-chart
sprite imagery. Required OpenStreetMap/Protomaps attribution is always visible
in the map.

## 13. Runtime Application

The first application is deliberately small:

- TypeScript with MapLibre GL JS and pmtiles.js
- no React requirement
- all JavaScript, CSS, fonts, chart sprites, style, GeoJSON, and climbing data local
- map pan, pinch zoom, wheel zoom, and semantic marker replacement
- no route details or popups in the first milestone
- visible data and basemap attribution
- an offline status indicator and pack-version display

Basemap access is isolated behind a `TileArchiveProvider`. The map does not know
whether bytes come from localhost, browser persistent storage, or a later native
file URL.

## 14. Offline Storage Strategy

The application shell and small metadata files may be service-worker cached.
The PMTiles archive is installed as a separate asset pack and must support range
reads. We will test two web storage paths before committing:

1. a local HTTP server with range support for laptop development
2. persistent browser storage/import for installable tablet and phone use

If mobile browsers cannot retain the Idaho pack reliably through restarts and
storage pressure, the same TypeScript application will be wrapped with a native
container and the existing `TileArchiveProvider` will read a bundled file. This
is an acceptance test, not a late surprise.

## 15. Build Commands: Intended Shape

The command names are provisional, but the stages are deliberately separate:

```powershell
python build_idaho_snapshot.py --resume
python build_idaho_catalog.py
python build_idaho_icons.py
pmtiles extract <approved-build-url> idaho.pmtiles --bbox=<idaho-bounds> --maxzoom=15
python assemble_idaho_pack.py
python validate_idaho_pack.py
```

Separating the stages allows OpenBeta data, chart styling, basemap detail, and
application code to be updated independently.

## 16. Validation Gates

### Data

- every climb belongs to one direct OpenBeta area in the snapshot
- synthetic leaves are deterministic
- all parent sums reconcile
- mixed and bouldering exclusions are tested
- French conversion boundary cases are tested
- missing/unparseable grades remain auditable

### Visual

- icons remain legible at 32 CSS pixels on 1x and 2x displays
- center counts fit through compact notation
- no parent and child are displayed simultaneously unless explicitly intended
- collision behavior is acceptable at dense crags

### Offline field behavior

- install the pack, enable airplane mode, restart the device, and open the map
- pan and zoom throughout Idaho without network requests
- cold-start after device reboot
- verify the pack remains available after ordinary browser/app restarts
- display a clear error if the pack is missing or corrupted

## 17. Implementation Sequence

### Phase 1: Extract reusable chart logic

Move grade conversion, route classification, matrix aggregation, and compact
icon geometry out of `climbing_options_chart.py` into importable modules. Keep
the existing report chart working.

### Phase 2: Idaho snapshot builder

Implement cached, resumable GraphQL traversal and write normalized area/climb
Parquets. Add snapshot integrity reports.

### Phase 3: Catalog and hierarchy projection

Create synthetic leaves, calculate fallback coordinates, aggregate matrices,
and emit the canonical catalog plus audit hierarchy.

### Phase 4: Tiny SVG sources and semantic zoom

Render compact 64-pixel SVG source icons, calculate initial zoom bands, and
emit runtime GeoJSON. Keep sprite packaging out of the catalog contract.

### Phase 5: Runtime sprite and basemap pack

Rasterize and pack the deduplicated SVG sources into a chart-only atlas, extract
an Idaho Protomaps archive, localize the sprite-free style and label glyphs, and
assemble a checksummed pack.

### Phase 6: Offline map shell

Build the minimal MapLibre application and pass laptop, Android, and iOS
airplane-mode tests. Recalibrate semantic zoom from actual use.

## 18. Reconsideration After Real Idaho Implementation

The first complete Idaho capture contained 759 areas and 3,920 climbs. Building
against the real tree changed several parts of the design:

- Slug-based mirrored folders exceeded Windows path limits at hierarchy depth
  six. Catalog schema v2 uses short UUID-derived path segments and a readable
  hierarchy index.
- Idaho currently has no area that both owns routes and has children. Synthetic
  `Direct Routes` leaves remain deterministic and tested, but add no nodes to
  this capture.
- Semantic hierarchy alone produced substantial 32-pixel collisions, including
  coordinate-coincident nodes. Per-zoom spatial clusters now reduce projected
  collisions to zero while conserving the included matrix at every zoom.
- Excluded-only branches intentionally have no empty map marker. They remain in
  the audit hierarchy, and the validation report records their omission from
  each runtime zoom band.
- All 504 positive-count catalog nodes had valid OpenBeta coordinates in this
  capture. Midpoint and ancestor fallbacks remain tested safeguards.
- The normalized capture and weekly flat Parquet matched exactly: 3,920 UUIDs,
  zero duplicates, zero missing records, and zero shared-field mismatches.
- The 471 deduplicated circle-chart SVGs cover every node and zoom-cluster icon
  reference, with zero missing or orphaned files. No other visual assets are
  retained in the catalog.

The data-side redesign now has no known considerable downside for the Idaho
scope. Its remaining limitations are deliberately isolated future work: raster
sprite assembly, PMTiles packaging, persistent mobile storage, and the MapLibre
application itself.

## 19. Final Recommendation

The hard dependency was not MapLibre; it was creating a coherent, resumable
OpenBeta snapshot that preserves route ownership and variable hierarchy. That
catalog now exists, so the map, sprite pack, folder mirror, and future native
application can all consume stable local data rather than becoming bespoke API
clients.

Phases 1 through 4 now provide that checkpoint: a frozen, resumable Idaho
capture; an auditable projected hierarchy; compact SVG source icons; and
collision-free semantic-zoom GeoJSON. Proceed next with Phase 5 sprite/PMTiles
packaging and then the minimal MapLibre shell, without changing the catalog
contract.
