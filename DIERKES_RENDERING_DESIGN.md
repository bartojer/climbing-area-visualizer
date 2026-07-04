# Dierkes Offline Renderer Design

Status: V1 baseline; superseded where noted by the accepted V1.5 decision in
`DIERKES_RENDERING_DECISION.md`; no renderer code exists yet

## 1. Objective

Build the smallest faithful offline map that proves the final architecture:

- render the audited Dierkes PMTiles basemap locally
- display only the established climbing circle charts as visual assets
- preserve OpenBeta hierarchy, route filtering, matrices, and coordinates
- replace aggregate charts with more specific charts as the map zooms
- pan, wheel-zoom, and pinch-zoom without any internet dependency
- provide a clean path from laptop testing to a later tablet or phone app

This is a rendering pilot, not a second data model. The renderer consumes a
validated pack and does not classify routes, traverse OpenBeta, aggregate
matrices, choose coordinates, or invent hierarchy at runtime.

## 2. Fixed Pilot Facts

| Item | Value |
| --- | --- |
| OpenBeta root | `Dierkes Lake` |
| OpenBeta UUID | `d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea` |
| Included roped routes | 109 |
| Direct child crags | 10 |
| Basemap bounds | `-114.415,42.580,-114.365,42.610` |
| Basemap center | `-114.390,42.595` |
| Basemap zooms | 0 through 15 |
| Basemap archive | 615,479-byte PMTiles v3 archive |
| Basemap provenance | `DIERKES_BASEMAP_AUDIT.md` |
| Catalog build | `f0824c1430e62b6f-c2` |
| Chart display size | 32 CSS pixels |

The PMTiles archive includes both Dierkes climbing geographies spatially, but
the climbing pack is rooted only at the roped `Dierkes Lake` subtree.
`Dierkes Lake Bouldering` remains excluded.

## 3. Non-Goals

The first renderer will not include:

- route lists, route names, descriptions, grades, or popups
- search, filtering controls, favorites, or trip planning
- bouldering or mixed climbing
- basemap POI icons, shields, decorative imagery, or hillshade
- basemap text labels or downloaded glyph ranges
- live OpenBeta, Protomaps, OSM, CDN, analytics, or telemetry requests
- a service worker, installable PWA, or native wrapper
- the full Idaho basemap

Visible area information remains encoded only by the circle chart and its center
count. Required OpenStreetMap attribution is the sole persistent map text.

## 4. Architectural Decisions

### 4.1 Use a pack-local climbing projection

The Idaho zoom GeoJSON cannot simply be clipped by bounding box. A global
cluster may have a coordinate inside Dierkes while its matrix includes nodes
outside the pilot. Geographic clipping would preserve the marker but corrupt
its meaning.

The Dierkes pack builder must instead:

1. select the Dierkes root by UUID
2. select only its descendants from the frozen catalog
3. preserve each selected node's existing matrix and coordinate
4. assign pilot zoom bands
5. recompute collision clusters using only selected nodes
6. validate that every zoom band sums to exactly 109 included routes

The browser receives finished pack-local GeoJSON and never filters aggregate
membership.

### 4.2 Use a chart-only raster sprite

Runtime SVG rasterization is attractive for a prototype but introduces many
small requests, browser-specific SVG behavior, asynchronous icon registration,
and avoidable failure modes on mobile.

The pack will contain a standard MapLibre sprite atlas generated from only the
circle-chart SVGs referenced by its zoom layers:

- one 1x transparent PNG atlas
- one 2x transparent PNG atlas
- matching MapLibre sprite JSON indexes
- no non-chart entries

At 2x density, each 64-pixel source chart renders at 32 CSS pixels. The SVGs
remain canonical build inputs but are not copied into the render pack.

### 4.3 Start with a label-free basemap

The initial style uses vector geometry only. It draws terrain context, water,
land use, roads, boundaries, and buildings. It does not define a basemap sprite
or glyph URL and does not render POIs or text.

This honors the chart-only asset rule and isolates the PMTiles, style, and chart
integration before introducing font licensing, glyph packaging, or label
collision behavior. Labels require a later explicit design decision.

### 4.4 Serve through local HTTP with byte ranges

The first renderer runs through a localhost server. It does not use `file://`.
The server must support PMTiles byte-range requests and bind to loopback by
default.

A valid PMTiles response contract includes:

- `HEAD` support
- `Accept-Ranges: bytes`
- `206 Partial Content` for a `Range` request
- a correct `Content-Range`
- a stable content length

The development server is an adapter, not the final storage decision. A later
mobile wrapper or browser-owned file store can replace it without changing the
pack or map semantics.

### 4.5 Keep semantic zoom explicit

The renderer swaps one precomputed GeoJSON source at integer zoom boundaries.
It does not ask MapLibre clustering to reinterpret the data. It also does not
let MapLibre silently drop charts for collision avoidance.

The first Dierkes bands are:

- zoom 11 through 13: Dierkes root chart, count 109
- zoom 14 through 16: child crags and deterministic pack-local clusters

The exact feature count at zooms 14 and 15 is a build result. Zoom 16 should
resolve to the ten Dierkes child crags unless two coordinates still require a
cluster. Every band must conserve the same 109-route matrix.

The basemap's maximum native zoom is 15. At chart zoom 16, MapLibre overzooms
the zoom-15 vector tiles; no additional basemap data is implied.

## 5. System Boundary

The system has four independently testable parts:

1. **Canonical data build**
   The existing OpenBeta snapshot and Idaho catalog remain the source of truth.
2. **Dierkes pack assembler**
   Selects the hierarchy subtree, reclusters it, builds the chart sprite, and
   writes a checksummed pack.
3. **Local asset server**
   Serves the immutable pack and compiled application with byte-range support.
4. **MapLibre renderer**
   Loads the pack manifest, PMTiles style, chart sprite, and zoom GeoJSON.

Failure in one part must not be hidden by another. The pack is validated before
the renderer starts, and the renderer reports missing or incompatible assets
rather than falling back to the network.

## 6. Pack Contract

The proposed versioned pack layout is:

```text
packs/
  dierkes/
    <pack-id>/
      pack.json
      provenance.json
      basemap/
        dierkes-z0-15.pmtiles
        style.json
      climbing/
        chart-sprite.png
        chart-sprite@2x.png
        chart-sprite.json
        chart-sprite@2x.json
        zoom/
          z11.geojson
          z12.geojson
          z13.geojson
          z14.geojson
          z15.geojson
          z16.geojson
```

`pack.json` is the renderer's only entry point. It records:

- pack schema version and immutable pack ID
- geographic bounds, center, minimum zoom, and maximum zoom
- OpenBeta capture ID, catalog build ID, and selected root UUID
- PMTiles relative path, SHA-256, size, and source build date
- style relative path
- sprite base path and pixel ratios
- zoom-to-GeoJSON path mapping
- expected route count and root matrix
- required attribution text and links
- file sizes and SHA-256 hashes for every pack member

All paths are relative to `pack.json`. No absolute filesystem paths or remote
URLs are permitted in a finished pack.

## 7. Dierkes Pack Assembly Rules

The assembler will use the existing runtime catalog rather than querying live
services.

### Selection

- Root identity is UUID-based.
- The allowed node set is the Dierkes root and its descendants.
- Nodes with zero included routes do not become map features.
- No node from `Dierkes Lake Bouldering` or a neighboring hierarchy is allowed.

### Aggregation

- Existing node matrices are reused, not recalculated from display labels.
- Root matrix total must equal 109.
- Child matrices must sum exactly to the root matrix.
- Each zoom layer must sum exactly to the root matrix.
- Every feature's `included_count` must equal its matrix total.

### Coordinates

- Existing resolved catalog coordinates are reused.
- The pack builder does not substitute basemap or OSM coordinates.
- A positive-count node without a coordinate fails the build.

### Clustering

- The existing deterministic 32-pixel collision rule is applied per zoom.
- Cluster matrices are exact sums of their member nodes.
- Cluster IDs and icon IDs are deterministic for identical inputs.
- No two output charts may violate the configured projected spacing at an
  integer zoom.

### Sprite

- Collect the distinct icon IDs referenced by all six zoom files.
- Require a canonical SVG for every collected ID.
- Rasterize only those charts into the 1x and 2x atlases.
- Fail on missing, orphaned, duplicate, or non-chart sprite entries.

## 8. Renderer Responsibilities

The browser application remains intentionally thin.

### Startup

1. Load `pack.json`.
2. Validate its supported schema version and required fields.
3. Construct the local PMTiles and style URLs from relative paths.
4. Register the PMTiles protocol before creating the map.
5. Initialize MapLibre at the pack center and initial zoom 13.
6. Constrain navigation to the pack bounds and zoom range 11 through 16.
7. Load the chart sprite as the style's sole sprite source.
8. Load the appropriate zoom GeoJSON into one climbing source.
9. Add the chart symbol layer above every basemap layer.

### Zoom changes

- Convert the settled map zoom to an integer band from 11 through 16.
- Do nothing if the band has not changed.
- Load the corresponding local GeoJSON if it is not already cached in memory.
- Replace the climbing source data atomically.
- Preserve the current map center, bearing, pitch, and interaction state.

The first implementation switches on `zoomend`. Continuous mid-gesture swaps
are deferred until there is evidence they improve the experience.

### Chart layer

- `icon_id` selects the sprite entry.
- Charts render at 32 CSS pixels with a 2x source on high-density screens.
- Charts are always above basemap geometry.
- Charts do not rotate with the map.
- MapLibre icon collision hiding is disabled because collision handling is a
  validated data-build responsibility.
- There are no text labels, popups, hover cards, or click actions.

## 9. Basemap Visual Direction

The basemap should recede behind the charts rather than compete with them.

| Layer | Treatment |
| --- | --- |
| Background/earth | warm, low-contrast neutral |
| Land cover/use | restrained sage and sand tones |
| Water | muted but clearly distinct blue |
| Minor roads/trails | thin warm gray |
| Major roads | slightly stronger neutral casing and line |
| Boundaries | subtle dashed line where useful |
| Buildings | quiet neutral fill at high zoom |
| POIs | not rendered |
| Text labels | not rendered |

The chart colors remain unchanged. No basemap fill or line should reuse a chart
color at comparable saturation.

## 10. Interaction and Layout

- Full-viewport map on desktop and mobile dimensions.
- Mouse drag, wheel zoom, keyboard zoom, touch pan, and pinch zoom enabled.
- Rotation may remain enabled for testing but the default bearing is north-up.
- Pitch defaults to zero; 3D terrain and building extrusion are out of scope.
- Charts remain fixed-size while map geography scales beneath them.
- No sidebar, legend, toolbar, route drawer, or area title is included.
- OpenStreetMap attribution remains visible and legible at all viewport sizes.
- A small non-map error panel may appear only when the pack cannot load.

## 11. Offline and Network Policy

A successful production build contains no remote URL. During the offline test:

- all application JavaScript and CSS are local
- PMTiles, style, sprite, manifest, and GeoJSON are local
- browser developer tools show zero external requests
- disabling Wi-Fi/cellular does not change behavior
- reload and browser restart continue to work while the local server runs

The production shell should use a restrictive Content Security Policy that
allows resources and connections only from itself, plus local `data:` or
`blob:` URLs if the implementation proves they are necessary.

The PMTiles archive is never placed in a service-worker precache. Service-worker
work is deferred until the browser/mobile storage strategy is chosen.

## 12. Integrity and Failure Behavior

### Before launch

The pack validator checks all recorded hashes, paths, matrix invariants, icon
references, GeoJSON schemas, bounds, and PMTiles metadata.

### At runtime

The renderer displays a clear local error instead of a blank map when:

- `pack.json` is missing or unsupported
- the PMTiles archive cannot satisfy a range request
- the style or sprite cannot load
- a zoom GeoJSON file is missing or malformed
- a feature references an absent sprite entry

There is no network fallback. A damaged pack stays visibly damaged until it is
reinstalled or rebuilt.

## 13. Dependency and Supply-Chain Policy

Before implementation:

- resolve current official packages for MapLibre GL JS and `pmtiles`
- inspect package ownership, release history, licenses, and published integrity
- pin exact versions in a lockfile
- run the package-manager audit after installation
- bundle dependencies locally rather than using CDNs
- record package versions and licenses in the pack/application provenance

No new Python package is required by this design unless sprite rasterization
cannot be implemented safely with an already-audited workspace dependency. Any
new Python dependency must follow the existing pre-install audit rule.

## 14. Validation Gates

### Data correctness

- selected root is exactly the Dierkes UUID
- root total is 109
- every zoom band's matrix equals the root matrix
- every route is represented once per zoom band
- all features lie within the intended pilot context or are explicitly rejected
- all icon IDs resolve to chart-only sprite entries

### Basemap correctness

- PMTiles SHA-256 and size match provenance
- the local server returns `206` and a valid `Content-Range`
- roads and water render at the Dierkes center
- zoom-15 source tiles overzoom cleanly at map zoom 16
- attribution is always visible

### Visual correctness

- Dierkes count 109 is legible at the initial zoom
- chart segments remain crisp at 1x and 2x display density
- no chart is hidden by renderer collision logic
- parent-to-child replacement is understandable and does not double-count
- basemap contrast does not overpower chart colors
- desktop, narrow tablet, and phone-sized viewports do not crop the map or
  attribution

### Offline correctness

- zero external requests after a clean local start
- reload works with the device in airplane mode
- pan and zoom throughout the pack bounds work offline
- browser restart works offline while the local asset server is available
- missing/corrupt files produce explicit errors

## 15. Implementation Sequence

### Phase 1: Pack assembler

Create the hierarchy-aware Dierkes projection, per-zoom clustering, chart-only
sprite, style, manifest, and checksums. Validate the 109-route invariant before
starting browser work.

### Phase 2: Range-capable local server

Serve the application and pack from loopback. Prove byte-range behavior with a
command-line request before opening MapLibre.

### Phase 3: Basemap-only renderer

Register PMTiles and render the label-free style at the Dierkes center. Confirm
roads, water, bounds, and attribution before adding charts.

### Phase 4: Chart overlay and semantic zoom

Load the chart sprite and z13 root feature first, then add zoom-band switching
from z11 through z16. Verify matrix conservation against what is visible.

### Phase 5: Offline and responsive QA

Run network, restart, viewport, density, and error-state tests. Recalibrate
style contrast or zoom thresholds only if observed behavior warrants it.

### Phase 6: Idaho decision

Estimate the Idaho archive and pack sizes only after the Dierkes pilot passes.
The same application must accept the Idaho pack by changing `pack.json`, not by
adding Idaho-specific rendering code.

## 16. Reconsideration

Several initially simpler options were rejected:

- **Clip Idaho GeoJSON by point location:** rejected because cluster membership
  can cross the clip boundary and corrupt counts.
- **Rasterize SVGs in the browser:** rejected because it adds asynchronous and
  cross-browser failure modes that a deterministic sprite build avoids.
- **Use a standard Protomaps sprite/style unchanged:** rejected because it adds
  non-chart imagery and violates the chart-only asset direction.
- **Add labels immediately:** deferred because glyph packaging and label
  collision are unrelated to proving the core map path.
- **Use `file://`:** rejected because PMTiles requires dependable byte ranges
  and browser security behavior varies.
- **Download Idaho now:** deferred because the remaining risks are rendering,
  storage, and offline restart behavior, all testable with the 615 kB pilot.
- **Introduce React:** rejected for the pilot because the renderer has little UI
  state and benefits from a smaller offline bundle.

The main cost of the chosen design is a pack-specific projection and sprite
build. That cost is justified: it keeps aggregate semantics exact, makes every
asset auditable, avoids runtime ambiguity, and becomes the same packaging step
needed for Idaho and later states.

## 17. Reference Documentation

Implementation should be checked against the current official documentation at
the time dependencies are pinned:

- MapLibre GL JS: `https://maplibre.org/maplibre-gl-js/docs/`
- PMTiles JavaScript and MapLibre integration:
  `https://github.com/protomaps/PMTiles/tree/main/js`
- PMTiles concepts and CLI: `https://docs.protomaps.com/pmtiles/`
- Protomaps basemap layers: `https://docs.protomaps.com/basemaps/layers`
- OpenStreetMap attribution: `https://www.openstreetmap.org/copyright`

This design deliberately names capabilities rather than package versions.
Exact versions are selected only after the dependency audit in Section 13.

## 18. Definition of Done

The Dierkes renderer milestone is complete when a clean local build can be
started on a laptop, switched to airplane mode, reloaded, and used to pan and
zoom from the 109-route Dierkes overview into its crag charts with no network
requests, no missing charts, no hidden charts, no extra visual assets, and
visible OpenStreetMap attribution.
