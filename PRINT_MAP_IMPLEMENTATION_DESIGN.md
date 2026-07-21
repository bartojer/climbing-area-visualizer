# Print Map Implementation Design

Status: implemented MVP

The implemented handoff and operating contract now lives in
`PRINT_MAP_MVP.md`. Keep this file as design background and update
`PRINT_MAP_MVP.md` when behavior, commands, source data, or limitations change.

## Objective

Generate an email-friendly, printer-ready vector PDF for a selected OpenBeta UUID
subtree. The MVP targets Dierkes Lake
(`d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea`) and shows the smallest positive areas
with circle charts and area names. The output must remain useful without an
internet connection, route names, or an interactive device.

## Chosen Approach

Use a shared print-scene pipeline with PDF as the primary output and optional SVG
as a debug artifact.

```text
catalog data + optional local basemap extract
        -> print feature selection
        -> semantic print model
        -> projection and layout pass
        -> positioned print scene
        -> PDF renderer
        -> optional SVG debug renderer
```

The central implementation unit is a print scene: plain Python data structures
that describe vector objects such as polygons, lines, text, circle charts,
legends, scale bars, and provenance footers. Feature selection produces a
semantic model in geographic coordinates; layout converts it into a positioned
scene in page coordinates. Renderers consume that positioned scene without
owning feature selection or layout decisions.

This keeps PDF generation deterministic while preserving an inspectable path for
debugging layout problems.

## MVP Scope

- Input is an OpenBeta root UUID, defaulting to Dierkes Lake.
- Select by UUID subtree, not by clipping global aggregates to a bounding box.
- Show only the smallest positive areas in the selected subtree.
- Draw vector circle charts from matrix data.
- Draw area labels.
- Do not draw route names.
- Assume color printing.
- Provide at least two page presets:
  - `field-letter`
  - `poster-11x17`
- Use deterministic page sizes, orientations, margins, chart sizes, and label
  sizes for each preset.
- Generate a PDF from the command line.
- Include provenance and attribution in the PDF footer.

## Out of Scope

- Web UI export.
- Route lists, route names, descriptions, or guidebook replacement content.
- Black-and-white optimized output.
- Arbitrary hand-selected rectangular extents.
- Basemap text labels, sprites, glyph packages, or POI icons.
- Live network access during generation.
- PDF conversion from SVG as a required production path.

## Proposed Files

```text
build_print_map.py
openbeta_map/
  print_scene.py
  print_features.py
  print_layout.py
  print_pdf.py
  print_svg.py        # optional debug-only renderer
test_print_map.py
```

`build_print_map.py`
: CLI entry point.

`print_features.py`
: Loads catalog data, validates the requested subtree, and selects print
features.

`print_scene.py`
: Defines immutable scene primitives such as `Scene`, `LineString`, `Polygon`,
`TextLabel`, `CircleChart`, `Legend`, `ScaleBar`, and `ProvenanceFooter`.

`print_layout.py`
: Projects longitude/latitude into page coordinates, computes margins, chart
sizes, label positions, callouts, legend placement, and page preset behavior.

`print_pdf.py`
: Renders the scene to vector PDF with ReportLab.

`print_svg.py`
: Optional debug renderer for visual inspection during development. SVG output
is not the official print artifact.

## CLI Shape

```powershell
.\.venv\Scripts\python.exe -B build_print_map.py `
  --root-uuid d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea `
  --preset field-letter `
  --output data\print_maps\dierkes-field-letter.pdf
```

Optional development output:

```powershell
.\.venv\Scripts\python.exe -B build_print_map.py `
  --root-uuid d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea `
  --preset poster-11x17 `
  --output data\print_maps\dierkes-poster-11x17.pdf `
  --debug-svg data\print_maps\dierkes-poster-11x17.svg
```

For deterministic tests and rebuilds, the CLI should also support an optional
`--generated-at` UTC timestamp override. Normal use can default to the current
UTC time.

## Data Sources

Climbing data comes from the existing validated OpenBeta catalog. For the
Dierkes MVP, the source catalog is:

```text
data/idaho_catalog/f0824c1430e62b6f-c2/runtime/catalog.json
```

The existing Dierkes render pack can be used as a validation/reference source,
but print selection must not depend on its clustered zoom bands. The print map
needs the smallest positive areas, not aggregate features from any zoom level.

Basemap context can initially be minimal. A stronger MVP can decode selected
geometry from the existing local Dierkes PMTiles archive:

```text
data/basemaps/dierkes/20260703/dierkes-z0-15.pmtiles
```

Useful layers for print are `earth`, `landuse`, `water`, `roads`,
`boundaries`, `buildings`, and selected `pois`. The implemented MVP decodes
these layers from the local PMTiles archive with a pure-Python PMTiles v3/MVT
subset decoder. It draws a small deduplicated set of labels for water, roads,
paths, parks, water POIs, and picnic sites.

## Dependency Strategy

Keep dependencies explicit and pinned when implementation begins.

- Add a pinned PDF library dependency before landing PDF generation. ReportLab
  is the preferred first choice because it writes PDF directly and avoids an
  SVG-to-PDF conversion dependency in the production path.
- Do not require CairoSVG or another SVG converter for normal use. SVG output is
  a debug artifact only.
- Treat PMTiles/MVT decoding as a separate dependency decision. If detailed
  basemap geometry is added, either introduce a pinned pure-Python decoder stack
  or add a deterministic pre-extraction step that writes a simple local
  GeoJSON-like print basemap. Do not hide basemap decoding behind ad hoc
  subprocess parsing.

## Feature Selection Rule

For MVP Dierkes, select terminal positive areas: descendant catalog nodes with
eligible included routes and no positive child areas. Parent areas provide title
and provenance context but do not receive chart markers.

The selected print features must conserve the requested root matrix and
candidate count. If terminal selection does not conserve counts for a future
subtree, the generator should fail clearly and point to the non-terminal direct
route TODO instead of producing a partial print map.

The catalog already represents direct routes under an area with child areas as a
synthetic `direct_routes` child node. That keeps route accounting possible for a
general subtree. The print exporter may include such a synthetic terminal node
to conserve counts, but the MVP should not silently label it as a normal area.

TODO: define user-facing print behavior for synthetic `direct_routes` nodes.
The stable rule needs to decide whether they render as their own chart, merge
into a nearby parent/child chart with explicit accounting, or use another visual
treatment so direct routes are not lost, duplicated, or hidden behind child-area
charts.

## Projection

Use Web Mercator for the print coordinate transform so climbing points and any
future PMTiles-derived basemap geometry share the same projection. The layout
step should:

- compute geographic bounds from selected print features, with optional root or
  basemap provenance bounds as context
- project bounds and feature coordinates to Web Mercator meters
- fit the projected bounds into the preset's reserved map frame while preserving
  aspect ratio
- keep all chart centers inside the map frame after padding
- compute scale bars from projected distances at the map center latitude

## Page Presets

`field-letter`
: Landscape letter-sized map optimized for normal printing. Use larger physical
chart and label sizes.

`poster-11x17`
: Landscape 17-by-11-inch page optimized for overview printing. Use smaller
relative chart sizes and allow more breathing room.

The generator should produce size-specific PDFs instead of relying on printer
scaling. PDF vectors stay sharp either way, but labels and charts need
intentional physical sizing.

## Basemap Strategy

The first shippable MVP should include at least minimal geographic context:
map frame, root area extent, scale bar, selected area charts, area labels,
legend, and provenance. A temporary no-basemap layout spike is acceptable during
development, but it is not the target deliverable.

Detailed basemap geometry is implemented. The default CLI path reads the local
Dierkes PMTiles provenance, validates the archive size and SHA-256, decodes
zoom-15 MVT geometry, projects it through the same Web Mercator transform as
the climbing features, and renders it behind charts. `--no-basemap` keeps the
climbing-only fallback available.

The print renderer should keep basemap styling subdued so chart colors remain
dominant:

- light land fill
- light blue water
- warm gray roads/trails
- thin boundary/context lines
- selected low-density basemap labels
- no POI icons

## Layout Rules

- Chart centers stay anchored to their projected area coordinates.
- Labels may move away from chart centers and use leader lines when needed.
- Charts must not overlap in the final positioned scene for the supported MVP
  presets. If a selected subtree cannot satisfy that rule, the generator should
  fail with a clear message rather than silently producing an unreadable map.
- Labels should be collision-reduced deterministically. If all labels cannot fit,
  prefer preserving chart readability and emit a warning in the CLI output.
- The map frame, legend, scale bar, and provenance footer must reserve fixed
  layout regions so dynamic labels cannot cover them.

## Provenance Footer

Every PDF should include:

- generated timestamp
- selected root UUID and area name
- source catalog build ID
- basemap provenance/date when basemap geometry is used
- OpenBeta attribution for climbing data
- OpenStreetMap/Protomaps attribution when basemap geometry is used
- route inclusion rules: roped routes only, excluding bouldering and mixed,
  type precedence, and grade buckets

## Testing Plan

Add focused unit tests for:

- Dierkes print feature selection returns the expected smallest positive areas.
- Selected feature matrices sum to the Dierkes root matrix.
- Selected candidate counts are conserved.
- Page preset dimensions are stable.
- Projection places all selected features inside the map frame.
- Chart collision checks pass for Dierkes `field-letter` and `poster-11x17`.
- Scene generation includes legend, scale bar, and provenance footer.
- PDF generation creates a non-empty, parseable single-page PDF. When testing
  rendered drawing internals, use a deterministic renderer setting such as
  disabled page compression or inspect the PDF through a parser instead of
  relying on raw string searches in compressed streams.
- The implementation fails clearly when the requested catalog, root UUID, or
  required output directory contract is invalid.

Optional debug checks:

- SVG output contains the same number of chart groups as selected print areas.
- Rendered PDF/SVG visual smoke test for Dierkes after implementation.

## Implementation Order

1. Implement feature selection from the catalog and validate Dierkes count
   conservation.
2. Define print scene primitives.
3. Implement page presets and coordinate projection.
4. Add deterministic chart and label layout checks.
5. Draw vector circle charts, area labels, legend, scale bar, and provenance.
6. Add ReportLab PDF rendering with a pinned dependency.
7. Add optional SVG debug rendering if useful during layout iteration.
8. Add local basemap geometry once the core print artifact works and the
   decoder/pre-extraction dependency is explicitly chosen.
