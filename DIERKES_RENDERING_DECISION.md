# Dierkes Rendering Architecture Decision

Status: accepted

Date: 2026-07-03

Amended: 2026-07-03. After testing the initial 32 CSS-pixel charts on a real
desktop display, chart size increased by 50% to 48 CSS pixels. Runtime images
are now rendered at 96 pixels with a 2x pixel ratio, collision clearance
increased from 36 to 54 pixels, and the terminal-crag band moved to zoom 17.
This preserves readability, exact route conservation, and non-overlap.

Amended: 2026-07-04. OpenBeta area names are rendered above charts representing
individual areas. Aggregate cluster charts remain unlabeled. Labels are
generated from GeoJSON properties at runtime, so the offline application still
requires no glyph package or static label assets.

## Context

The V1 renderer design chose a chart-only raster sprite, independent per-zoom
clustering, imperative GeoJSON source replacement, and localhost PMTiles range
serving. The reconsideration identified scaling and interaction costs that are
small at Dierkes but material for Idaho and eventual USA coverage.

The decision must preserve the existing non-negotiable behavior:

- OpenBeta remains the only climbing-data source.
- Dierkes is selected by UUID and contains 109 included roped routes.
- Bouldering and mixed routes remain excluded.
- Every displayed zoom level represents the same exact route matrix.
- Circle charts are the only map symbols.
- The basemap is label-free and sprite-free for the pilot.
- The complete renderer works without an internet connection.

## Decision

Adopt a V1.5 architecture that combines V1's conservative pack and provenance
boundary with the strongest V2 improvements.

### 1. Hierarchy-aware pack selection

Build the Dierkes climbing pack from the `Dierkes Lake` UUID subtree. Do not
clip the Idaho runtime GeoJSON by feature coordinate. Pack-local aggregates may
contain only selected subtree members.

### 2. Monotonic semantic clustering

Replace independent per-zoom spatial clusters with a monotonic feature tree.
Every feature at a coarse zoom is an exact union of features in the next finer
zoom. Zooming in may split a chart into children but may never transfer a node
sideways between unrelated clusters.

### 3. Declarative zoom layers

Preload the seven Dierkes zoom bands and give each one a non-overlapping MapLibre
layer zoom range. Do not swap GeoJSON through `zoomend` application logic.

This choice applies to Dierkes and Idaho while their total zoom payload remains
small. USA coverage may replace the GeoJSON bands with a separate climbing
PMTiles archive.

### 4. Generated chart images

Make matrix data, not PNG or SVG files, the runtime chart contract. When
MapLibre requests an `icon_id`, synchronously generate a 96-pixel chart image
from its nine counts and register it at 2x density.

The existing Python SVG renderer remains the canonical visual oracle. Browser
chart fixtures must agree on angular boundaries, colors, radii, total, and
count formatting before the sprite fallback is removed as a contingency.

The production Dierkes pack will not contain static chart images after this
equivalence gate passes.

### 5. PMTiles byte-source boundary

The renderer depends on a PMTiles byte-source capability rather than a hardcoded
HTTP URL. Implement only the audited localhost `FetchSource` for the first
milestone, while keeping browser `FileSource`, OPFS, and native storage behind
the same boundary for later experiments.

### 6. Independent future archives

Keep OSM-derived basemap data and OpenBeta-derived climbing data independently
versioned and licensed. If climbing data moves from GeoJSON to PMTiles at USA
scale, use a separate `climbing.pmtiles`; do not merge it into the basemap.

## Retained V1 Decisions

- audited and pinned Dierkes basemap
- immutable pack manifest with hashes and provenance
- 48 CSS-pixel charts rendered at 96 physical pixels for 2x displays
- local-only assets with no CDN or network fallback
- visible OpenStreetMap attribution
- explicit pack and range-request errors
- no basemap labels, glyph packages, POI imagery, popups, search, or route details
- no React requirement
- Idaho download deferred until Dierkes airplane-mode rendering succeeds

## Consequences

### Benefits

- exact semantic membership and understandable parent-to-child transitions
- no permanent sprite-generation pipeline or national sprite-size ceiling
- less zoom-related application state and no source-swap race
- a clear path from localhost to device-local PMTiles files
- independent basemap and climbing update cadence and provenance

### Costs

- the pack builder must produce and validate a monotonic cluster tree
- browser and Python chart geometry must be kept equivalent
- generated MapLibre images eventually need bounded cache management
- all zoom layers are resident for Dierkes and Idaho
- storage adapters beyond localhost remain unproven until device testing

## Implementation Order

1. Build and validate the Dierkes UUID-subtree projection.
2. Build the monotonic zoom tree and prove 109-route conservation.
3. Emit band GeoJSON, chart matrix registry, and pack manifest.
4. Create fixture-driven browser/Python chart equivalence tests.
5. Add the local byte-range server and label-free basemap style.
6. Implement the minimal MapLibre renderer with generated chart images.
7. Pass offline reload, restart, responsive, and error-state tests.
8. Reconsider storage and Idaho sizing from observed behavior.

## Contingency

If direct chart generation is materially inconsistent or unreliable on a target
browser, retain all other V1.5 decisions and temporarily use a pack-local
chart-only sprite. That fallback does not justify reverting monotonic clustering,
UUID-subtree selection, declarative zoom layers, or the byte-source boundary.

## Reconsideration Triggers

Reopen this decision only if testing shows one of the following:

- browser-generated charts cannot match the canonical geometry closely enough
- MapLibre image-atlas growth cannot be bounded safely
- preloaded Idaho zoom layers cause measurable startup or memory problems
- monotonic clustering creates unacceptable marker displacement
- mobile browser storage cannot retain or reopen the pack reliably
- a separate climbing PMTiles build proves disproportionately complex

## Related Documents

- `DIERKES_RENDERING_DESIGN.md`: V1 baseline
- `DIERKES_RENDERING_RECONSIDERATION.md`: alternatives and tradeoffs
- `DIERKES_BASEMAP_AUDIT.md`: audited basemap and tooling provenance
- `OFFLINE_IDAHO_MAP_DESIGN.md`: broader offline map architecture
