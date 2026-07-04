# Dierkes Renderer Design Reconsideration

Status: analysis supporting the accepted V1.5 decision in
`DIERKES_RENDERING_DECISION.md`; no implementation code exists

## 1. Why Reconsider the First Design

The first design is safe and implementable, but it optimizes for a conventional
MapLibre asset pipeline rather than the eventual USA-scale problem. Three costs
become more important as coverage grows:

1. A raster sprite must contain every chart matrix referenced by a pack.
2. Independent spatial clusters at each zoom can change membership abruptly.
3. Imperatively swapping one GeoJSON source on `zoomend` creates application
   state that MapLibre's layer model can express declaratively.

The Dierkes pilot is small enough that none of these costs is immediately
dangerous. That makes it the right time to test a more scalable contract before
the sprite and zoom-swap decisions harden into the application.

## 2. Newly Considered Ideas

### 2.1 Generate charts directly from matrix data

MapLibre supports generating a missing style image and registering raw pixel
data at runtime. Instead of rasterizing SVGs in the browser or packaging a
sprite atlas, the pack can include a compact chart registry:

```text
icon_id -> nine matrix counts + total
```

When MapLibre requests an unknown `icon_id`, the renderer synchronously creates
a 64-by-64 chart image from those counts and registers it at 2x pixel density.
The renderer draws ring geometry directly; it does not parse SVG or fetch an
image file.

This is different from the runtime SVG approach rejected in the first design:

- no SVG decoding
- no asynchronous image request
- no cross-origin image behavior
- no sprite texture-size ceiling
- no static visual files in the render pack
- only charts actually requested by the current view consume image-atlas space

The circle chart remains the only rendered symbol. The canonical SVG renderer
can remain a build-time audit oracle, but the application no longer depends on
SVG or PNG assets.

### 2.2 Let layers own zoom visibility

Dierkes has only six semantic zoom bands. All six small GeoJSON files can be
loaded when the pack opens, each with its own symbol layer and `minzoom` /
`maxzoom` range.

MapLibre then performs parent/child visibility changes as part of style
evaluation. The application does not listen for integer zoom changes, fetch a
new file, or call `setData` during interaction.

Benefits:

- fewer runtime states and race conditions
- no `zoomend` delay before charts change
- no source replacement flicker
- simpler offline failure behavior
- direct inspection of every zoom band in one style

For Dierkes and Idaho, the total GeoJSON payload is small enough to preload.
USA-scale transport can later replace the GeoJSON sources with a climbing
PMTiles source without changing chart generation.

### 2.3 Make clusters monotonic across zoom

The current clustering validates each zoom independently. It conserves routes,
but it does not promise that a cluster at zoom 14 breaks only into descendants
at zoom 15. Independent clustering can make a node visually move between peer
groups while zooming.

A monotonic cluster tree is built from the most detailed zoom upward:

1. Begin with the finest semantic nodes.
2. Group colliding siblings or active peers at the next lower zoom.
3. Treat each resulting cluster as an indivisible child at the next step.
4. Continue upward until reaching the semantic parent overview.

Every coarse cluster is therefore an exact union of finer features. Zooming in
only splits a chart; it never transfers one of its routes sideways into an
unrelated chart. Matrix conservation remains exact, and transitions become
easier to understand.

### 2.4 Treat PMTiles access as a byte-source capability

The first design names local HTTP as the pilot transport. The PMTiles library
also exposes a browser `FileSource` and a general byte-source interface.

The renderer should depend on an archive handle, not on an HTTP URL. Initial
adapters can be:

- `FetchSource` for the audited localhost range server
- `FileSource` for a user-selected device-local PMTiles file
- a future OPFS source for an installed browser pack
- a future native source for a wrapped mobile application

Only `FetchSource` is required for the first implementation, but putting the
adapter boundary in the design prevents local HTTP from becoming an accidental
permanent requirement.

### 2.5 Separate basemap and climbing tile archives at large scale

For Dierkes and Idaho, preloaded GeoJSON is reasonable. For USA coverage, the
climbing overlay should become its own vector PMTiles archive rather than being
merged into the OSM basemap.

Two archives preserve useful boundaries:

- `basemap.pmtiles`: OSM-derived geometry and ODbL provenance
- `climbing.pmtiles`: OpenBeta-derived semantic nodes, matrices, and CC0
  provenance

They can update independently and remain independently auditable. Combining
them into one archive would force a large basemap rebuild every time climbing
data changes and would blur licensing and provenance.

## 3. Alternatives Compared

| Approach | Strength | Main downside | Decision |
| --- | --- | --- | --- |
| Static chart sprite | Conventional and predictable | Atlas generation and eventual size ceiling | Replace |
| Runtime SVG decoding | Reuses existing SVGs | Asynchronous and browser-dependent | Reject |
| CSS/DOM charts | Easy center text and good accessibility | DOM marker performance and manual lifecycle | Keep as fallback experiment |
| Custom WebGL chart layer | Highest theoretical scale | Large rendering and device-compatibility burden | Reject for now |
| Generated MapLibre images | Integrated, local, and demand-driven | Requires a second chart renderer and cache discipline | Recommend |
| Imperative GeoJSON swapping | Loads only one band | More state, delayed transitions, and failure paths | Replace for Dierkes/Idaho |
| Preloaded zoom layers | Declarative and simple | More sources resident in memory | Recommend for Dierkes/Idaho |
| One combined PMTiles archive | Single file | Coupled updates and mixed provenance | Reject |
| Separate basemap/climbing PMTiles | Scalable and independently versioned | Additional build tooling | Long-term recommendation |

## 4. Recommended V2 Architecture

The reconsidered renderer keeps the validated parts of the first design and
changes three runtime choices.

### Retained

- audited Dierkes PMTiles basemap
- label-free, sprite-free basemap style
- Dierkes UUID-rooted hierarchy selection
- exact route matrices and type/grade rules
- 32 CSS-pixel circle charts
- pack manifest, checksums, attribution, and explicit errors
- no live services or network fallback

### Changed

- chart sprite becomes matrix registry plus generated MapLibre images
- independent per-zoom clusters become one monotonic cluster tree
- source swapping becomes preloaded zoom-banded sources and layers

### Deferred but enabled

- HTTP source becomes device-local file or OPFS source
- GeoJSON bands become a climbing PMTiles overlay for USA coverage

## 5. Revised Pack Contract

The Dierkes pack no longer contains chart PNG or SVG files:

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
        charts.json
        zoom/
          z11.geojson
          z12.geojson
          z13.geojson
          z14.geojson
          z15.geojson
          z16.geojson
```

`charts.json` contains only deterministic chart data:

- chart schema version
- `icon_id`
- nine ordered matrix counts
- total count
- optional compact-count text as a validation value, not trusted geometry

The renderer recomputes the total and compact label. A mismatch fails pack
validation.

`pack.json` additionally declares:

- chart-renderer schema version
- chart pixel size and pixel ratio
- chart color palette version
- list of zoom-band sources and their visibility ranges
- cluster-tree schema version

The pack's only visual content is the map produced from data. It has no static
image asset family.

## 6. Generated Chart Contract

The browser chart renderer must implement the same ordering as the Python
renderer:

1. Difficulty groups occupy contiguous inner-ring spans.
2. Each difficulty span is subdivided by top rope, sport, then trad on the
   outer ring.
3. Every outer subdivision shares the exact angular interval represented by
   the corresponding inner difficulty span.
4. The center count is the total of the nine cells.
5. Empty cells produce no path or angular gap.

The renderer receives already-classified counts. It never parses grades or
chooses route types.

### Determinism

- Angles derive only from integer counts and a fixed start angle.
- Palette values are versioned in the pack contract.
- Pixel dimensions and ring radii are fixed by renderer schema version.
- Basic ring pixels are generated synchronously.
- Center digits use either deterministic vector digit geometry or a tightly
  specified system-font fallback validated on every target platform.

Vector digit geometry is preferred because it avoids introducing a font asset
or platform-dependent metrics.

### Image lifecycle

For Dierkes, generated images may remain registered for the session. Before
USA-scale deployment, the renderer adds an image cache with:

- reuse by `icon_id`
- a configurable memory ceiling
- least-recently-used eviction only when the map is idle
- regeneration through the same missing-image event after eviction

## 7. Monotonic Semantic Zoom Contract

The pack builder produces a feature tree in addition to band GeoJSON.

Each feature records:

- stable feature or cluster ID
- member node IDs
- matrix and total
- coordinate and coordinate source
- visible zoom range
- optional parent feature ID
- child feature IDs in the next finer band

Validation requires:

- every child has exactly one parent in the preceding coarser band
- every parent matrix equals the sum of its children
- child member sets are disjoint
- child member-set union equals the parent member set
- all bands equal the Dierkes root matrix and total 109
- chart positions satisfy the 32-pixel spacing rule

The Dierkes semantic transition remains:

- zoom 11 through 13: one Dierkes overview
- zoom 14 through 16: monotonic splits into clusters and child crags

## 8. Declarative Layer Model

The renderer loads all six Dierkes zoom sources during startup. Each source has
one chart symbol layer with a non-overlapping zoom range.

The layers share:

- the same generated-image naming convention
- the same 32-pixel display size
- collision hiding disabled
- rotation disabled
- no labels or interaction handlers

MapLibre controls visibility continuously from style zoom ranges. Application
state tracks pack loading and errors, not semantic zoom selection.

This is intentionally different from using one source with an opacity
expression. Fully inactive layers do not participate in placement and do not
create invisible collision artifacts.

## 9. Storage Adapter Boundary

The renderer's pack loader resolves logical resources, while the PMTiles archive
reader handles byte access.

### Pilot

- App and small pack files: localhost HTTP
- PMTiles bytes: `FetchSource` with verified range support

### Browser-installed pack

- App shell: service-worker cache
- Small pack files: Cache Storage or OPFS
- PMTiles bytes: `FileSource` or an OPFS-backed custom source

### Native wrapper

- App shell: bundled web application
- Pack files: application storage
- PMTiles bytes: native random-access source exposed to the web layer

The map style and climbing layers do not know which adapter is active.

## 10. Long-Term USA Transport

The GeoJSON-band interface is a pilot implementation of a broader semantic
feature source.

At USA scale:

1. Build the monotonic semantic tree nationally or by state pack.
2. Encode active features into vector tiles with matrix values and `icon_id`.
3. Package those tiles as `climbing.pmtiles`.
4. Keep `basemap.pmtiles` independent.
5. Generate chart images on demand from the matrix registry or compact matrix
   properties.

The application continues to render a MapLibre symbol layer; only the climbing
source adapter changes from GeoJSON bands to vector PMTiles.

The exact MVT encoding is deferred. Nested objects are unsuitable as vector
tile properties, so the nine matrix cells will eventually use a fixed flat
field schema or a compact versioned encoding.

## 11. New Validation Requirements

### Chart equivalence

Create a fixture set covering:

- one route in each of the nine cells
- empty cells and empty difficulty bands
- single-type and single-difficulty charts
- all Dierkes unique matrices
- counts at `999`, `1.0k`, `1.2k`, and `16k` formatting boundaries

For each fixture, compare the browser-generated image with the canonical Python
geometry at the level of:

- total and angular boundaries
- palette values
- ring radii
- center count
- transparent background

Pixel-perfect equality is desirable for vector digits. If browser antialiasing
prevents it, use explicit geometric tolerances and golden screenshots on target
browsers.

### Zoom-tree correctness

- every transition is parent-to-children only
- no node moves sideways between clusters
- every band totals 109
- no member is duplicated or lost
- no parent and descendant are visible in the same band

### Runtime behavior

- all six bands are available before the map becomes interactive
- zoom transitions do not trigger file requests
- missing chart data produces an explicit pack error
- generated image count remains bounded during repeated pan/zoom tests
- no static chart image requests occur

### Storage portability

- the same Dierkes archive verifies through `FetchSource`
- a later `FileSource` experiment yields identical PMTiles header and tile bytes
- source selection does not alter rendered chart or basemap data

## 12. Tradeoffs and Risks

### Added complexity

The browser gains a compact chart renderer, and the pack builder gains a
monotonic cluster tree. Both require stronger tests than a conventional sprite.

### Duplicate renderer logic

Python and browser chart geometry can drift. A shared fixture format and
versioned renderer schema are mandatory. The browser still does not perform
route classification, so the duplicated logic is limited to drawing nine
already-final counts.

### MapLibre image-atlas growth

Generated images still enter MapLibre's internal atlas. Demand generation
removes the up-front atlas ceiling but does not eliminate session growth. LRU
management is required before national deployment.

### Preload cost

Loading every zoom band is excellent for Dierkes and currently modest for
Idaho. It is not the final USA transport, which is why climbing PMTiles remains
part of the long-term design.

### Browser-local storage uncertainty

`FileSource` proves that direct browser file access is possible, but persistent
OPFS retention and iOS behavior still need device tests. The adapter boundary
contains this uncertainty rather than pretending it is solved.

## 13. Recommendation

Adopt the V2 approach for the Dierkes implementation with one qualification:

- implement generated chart images, preloaded zoom layers, and the monotonic
  cluster tree now
- implement only the localhost `FetchSource` adapter now
- preserve `FileSource`, OPFS, and climbing PMTiles as explicit interfaces and
  acceptance experiments, not first-milestone requirements

This adds some build and test work, but it removes a permanent sprite pipeline,
makes zoom transitions semantically stable, simplifies renderer state, and
creates a credible path to USA coverage without making the Dierkes application
itself large.

## 14. Official Capabilities Used

The alternative relies on documented extension points rather than private
behavior:

- MapLibre generated/missing images:
  `https://maplibre.org/maplibre-gl-js/docs/examples/generate-and-add-a-missing-icon-to-the-map/`
- MapLibre layer zoom ranges:
  `https://maplibre.org/maplibre-gl-js/docs/API/classes/Map/#setlayerzoomrange`
- PMTiles JavaScript source and `FileSource`:
  `https://github.com/protomaps/PMTiles/blob/main/js/src/index.ts`
- PMTiles MapLibre protocol integration:
  `https://github.com/protomaps/PMTiles/tree/main/js`
