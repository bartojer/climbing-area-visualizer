# Print Map MVP

Status: implemented on branch `pdf-mvp`

## Purpose

The print-map MVP generates offline, printer-ready PDF maps for an OpenBeta
UUID subtree. The first supported target is Dierkes Lake
(`d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea`). The PDF combines the validated
OpenBeta catalog with a local PMTiles basemap extract, then renders subdued map
context behind circle charts for the smallest positive climbing areas.

The runtime does not call network services. The PDF is generated directly with
ReportLab and contains vector map, label, chart, legend, scale, and provenance
content.

## Generate Dierkes PDFs

Run from the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -B build_print_map.py `
  --preset field-letter `
  --output data\print_maps\dierkes-field-letter.pdf

.\.venv\Scripts\python.exe -B build_print_map.py `
  --preset poster-11x17 `
  --output data\print_maps\dierkes-poster-11x17.pdf
```

Useful options:

```powershell
.\.venv\Scripts\python.exe -B build_print_map.py --help
```

- `--root-uuid`: OpenBeta catalog node UUID. Defaults to Dierkes Lake.
- `--catalog`: runtime catalog JSON. Defaults to the validated Idaho catalog.
- `--basemap-provenance`: PMTiles provenance JSON. Defaults to the Dierkes
  basemap provenance.
- `--no-basemap`: render only the climbing overlay and print furniture.
- `--generated-at`: deterministic UTC ISO-8601 timestamp for tests or rebuilds.

Generated PDFs under `data/print_maps/` are local outputs and should not be
committed unless that policy changes.

## Source Data

Climbing data:

```text
data/idaho_catalog/f0824c1430e62b6f-c2/runtime/catalog.json
```

Basemap provenance:

```text
data/basemaps/dierkes/20260703/provenance.json
```

Basemap archive referenced by provenance:

```text
data/basemaps/dierkes/20260703/dierkes-z0-15.pmtiles
```

The basemap loader validates the archive byte size and SHA-256 against
`provenance.json` before decoding. The archive is PMTiles v3, contains MVT
tiles, and currently tops out at native zoom 15. Print rendering uses zoom 15,
so additional visual detail requires regenerating a higher-zoom basemap extract
or adding a separate print-specific data source.

## Pipeline

```text
OpenBeta catalog + PMTiles provenance
        -> select conserved terminal print features
        -> decode printable basemap layers
        -> project Web Mercator coordinates into the page preset
        -> place charts and labels
        -> render direct-to-PDF vectors with ReportLab
```

Important implementation files:

- `build_print_map.py`: command-line entry point and option parsing.
- `openbeta_map/print_features.py`: catalog loading, subtree validation, and
  smallest-positive-area selection.
- `openbeta_map/print_basemap.py`: pure-Python PMTiles v3 and MVT subset decoder
  for local print basemap geometry.
- `openbeta_map/print_layout.py`: page presets, Web Mercator projection, map
  frame, legend frame, chart placement, and label placement.
- `openbeta_map/print_scene.py`: immutable scene dataclasses shared by layout
  and rendering.
- `openbeta_map/print_pdf.py`: ReportLab renderer for basemap geometry, labels,
  charts, scale bar, legend, header, footer, and attribution.
- `test_print_map.py`: regression coverage for selection, conservation, layout,
  basemap decoding, scene projection, and parseable PDF generation.

## Feature Selection Contract

Selection is by UUID subtree, never by bounding-box clipping. The MVP selects
terminal positive catalog nodes below the requested root: nodes with eligible
included routes and no positive child areas. For Dierkes, these are the crag
areas that receive chart markers.

The selected terminal matrices must sum exactly to the root matrix. Candidate
counts must also conserve exactly. If conservation fails, generation raises a
clear error instead of writing a partial PDF.

Synthetic `direct_routes` nodes are deliberately rejected for now because the
user-facing rendering rule is still undefined. Future generalized print output
needs to decide whether direct routes render as their own chart, merge into a
nearby area, or use another explicit treatment.

## Basemap Contract

The print basemap is decoded locally from the tracked provenance and local
PMTiles archive. The decoder intentionally avoids depending on an untracked
`pmtiles.exe` or runtime network access.

Printable layers currently include:

- `earth`
- `landuse`
- `water`
- `roads`
- `boundaries`
- `buildings`
- `pois`

The renderer styles the basemap quietly so climbing charts stay dominant. It
draws water, parks, bare rock, cliffs, buildings, roads, paths, boundaries, and
a small deduplicated set of basemap labels. POI points are decoded for selected
labels, not icon rendering.

## Page Presets

`field-letter` is landscape letter size (`792 x 612` points) for normal field
printing.

`poster-11x17` is landscape tabloid size (`1224 x 792` points) for larger
overview printing.

Both presets keep margins intentionally small so nearly the whole PDF is map
area. The legend is a compact translucent overlay inside the upper-left of the
map frame. Header and footer space is only large enough for title, summary, and
provenance.

## Verification

Run the full project checks from the repository root:

```powershell
.\.venv\Scripts\python.exe -B -m unittest -v
npm.cmd run test:web
```

For visual PDF checks, render with the bundled Poppler executable:

```powershell
C:\Users\barto\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\poppler\Library\bin\pdftoppm.exe `
  -png data\print_maps\dierkes-field-letter.pdf tmp\pdfs\dierkes-field-letter
```

The local Poppler render may print font warnings about `Symbol` or
`ArialUnicode`; the known warnings still exit successfully and produce valid
PNGs.

## Current Limitations

- Dierkes is the only validated print target.
- The basemap is limited by the local PMTiles archive's native zoom 15 detail.
- Route names and route lists are intentionally out of scope.
- Synthetic direct-route print behavior is not defined.
- There is no web export UI yet; generation is command-line only.
- The renderer uses a deliberately small basemap-label heuristic, not full
  cartographic label placement.

## Future Work

- Add a stable user-facing rule for synthetic direct-route nodes.
- Support additional validated OpenBeta UUID subtrees.
- Add a web export flow that calls the same print-scene pipeline.
- Regenerate or source higher-detail PMTiles if more basemap detail is needed.
- Add optional PMTiles selection per area once multiple local basemap extracts
  exist.
