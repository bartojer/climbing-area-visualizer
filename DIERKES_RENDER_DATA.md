# Dierkes Render Data

Status: implemented and validated

Date: 2026-07-03

## Purpose

The Dierkes render-data build is the first implementation slice of the accepted
V1.5 architecture. It projects the Dierkes Lake UUID subtree from the frozen
Idaho catalog into a small, deterministic offline package. It does not query
OpenBeta or any other network source.

## Build

```powershell
.\.venv\Scripts\python.exe -B build_dierkes_render_data.py
```

The default source is:

```text
data/idaho_catalog/f0824c1430e62b6f-c2/runtime/catalog.json
```

The versioned output is:

```text
data/dierkes_render/f0824c1430e62b6f-c2-dierkes-r3/
  manifest.json
  climbing/
    charts.json
    feature-tree.json
    zoom/z11.geojson ... z17.geojson
```

The build stages files in a temporary sibling directory. If the build ID does
not exist, the validated files are copied into a final directory created under
the output root so Windows grants the correct inherited ACL. If it already
exists, the build succeeds only when every file is byte-identical. A conflicting
or extra file fails the build and is not overwritten.

## Observed Result

- selected root: Dierkes Lake, UUID
  `d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea`
- selected terminal crags: 10
- included roped routes at every zoom: 109
- exclusions inside the selected root: 0
- feature counts at zooms 11 through 17: 1, 1, 1, 3, 3, 8, 10
- unique chart matrices: 14
- total package size: 33,593 bytes
- closest chart spacing at zooms 14 through 17: 75.666, 151.331, 77.726,
  and 75.593 pixels
- configured collision threshold: 54 pixels

The measurements support preloading all six GeoJSON bands for this pilot. A
sprite or separate climbing PMTiles archive would add machinery without solving
a current Dierkes constraint.

## Contracts

`charts.json` is the visual-data contract. Each `icon_id` maps to nine counts in
difficulty-major, climbing-type-minor order, plus the total and compact center
label. It contains no rendered images.

`feature-tree.json` records stable feature IDs, exact terminal membership,
parent and child relationships, zoom lifetimes, coordinates, bounds, matrices,
and totals. A coarse feature is always the exact union of its finer children.

Each zoom GeoJSON contains only the point features visible in that band. Its
properties include the OpenBeta-derived `name` and `kind` and reference
`icon_id`. The browser renderer creates the corresponding 96-pixel image at 2x
density for a 48 CSS-pixel chart and generates labels for individual area
features at runtime.

`manifest.json` pins the source catalog build, root UUID, root matrix, zoom-file
paths, SHA-256 hashes, route-conservation checks, monotonic-membership result,
feature counts, and measured chart spacing.

## Validation

```powershell
.\.venv\Scripts\python.exe -B -m unittest -v
.\.venv\Scripts\python.exe -B validate_idaho_build.py
.\.venv\Scripts\python.exe -B verify_basemap.py `
  data\basemaps\dierkes\20260703\provenance.json
```

The render tests cover subtree isolation, exact matrix and candidate
conservation, monotonic clustering, collision clearance, deterministic rebuilds,
immutable-output conflict detection, and the absence of PNG or SVG assets.

## Asset Boundary

The package contains only data. It does not retain screenshots, basemap labels,
sprites, SVG charts, or PNG charts. Circle charts remain the only intended map
marker and will be generated from `charts.json` at runtime. Individual-area
labels are generated from GeoJSON properties without packaged glyphs or static
label assets.
