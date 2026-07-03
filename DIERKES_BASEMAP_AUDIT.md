# Dierkes Offline Basemap Pilot

Status: downloaded, provenance-pinned, structurally verified, and reproducible

## Pilot Scope

The pilot uses the frozen OpenBeta `Dierkes Lake` area
`d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea`. Its roped-climbing child coordinates
span approximately `-114.39631,42.59245,-114.38274,42.59755`. The basemap box
adds room for roads and navigation:

```text
-114.415,42.580,-114.365,42.610
```

The separate OpenBeta `Dierkes Lake Bouldering` hierarchy is geographically
inside the pilot map, but bouldering remains excluded from climbing charts.

## Source Audit

- Source: official Protomaps Version 4 daily-build channel
- Pinned archive: `https://build.protomaps.com/20260703.pmtiles`
- Build metadata: `https://build-metadata.protomaps.dev/builds.json`
- Basemap version: `4.14.9`
- Published source BLAKE3:
  `75de1dc6e58986bf0eeda059de7ef47fee4c33afcb817ca44c31927c187e73ef`
- Embedded OSM replication time: `2026-07-03T04:00:00Z`
- Data license: ODbL Produced Work; visible OpenStreetMap attribution required

The source endpoint returned HTTPS `200`, the metadata-recorded byte count,
`Accept-Ranges: bytes`, a stable ETag, and the expected upload timestamp. The
full 136.6 GB archive was not downloaded merely to recompute its BLAKE3; the
published digest pins the source while the extracted archive has its own local
SHA-256 and structural verification.

## Tool Audit

- Tool: official `protomaps/go-pmtiles` release `v1.30.3`
- Release commit: `b50d7b1acd72c02bf428e78f0f5c9dab020b6174`
- Windows ZIP SHA-256:
  `f0a93fba0c17276e15d8e514a95260b102ba46a1a337e2545b986478770222f6`
- Extracted executable SHA-256:
  `f1c48f8aff4e257fe162a8550a86ab8c752003fc8413021a5bafcacd2f287e4d`
- License: BSD-3-Clause

GitHub's release digest matched the downloaded ZIP. The ZIP contained only
`LICENSE`, `README.md`, and `pmtiles.exe`, with no unsafe paths. The Go binary is
not Authenticode-signed, so the signed GitHub release and its SHA-256 are the
chain-of-custody anchor. Microsoft Defender was active with same-day signatures,
and a custom scan reported no matching threat detection before first execution.

## Extraction

The official CLI dry run estimated 59 tiles and a 614 kB archive. The pinned
command was:

```powershell
.\tools\pmtiles\v1.30.3\bin\pmtiles.exe extract `
  "https://build.protomaps.com/20260703.pmtiles" `
  "data\basemaps\dierkes\20260703\dierkes-z0-15.pmtiles" `
  --bbox=-114.415,42.580,-114.365,42.610 `
  --maxzoom=15
```

The output is 615,479 bytes with SHA-256:

```text
c9cc4804f0be3424f9c88c018e829d8bfdefbbc16d382f5113560bb84b06905f
```

A second extraction from the same pinned source produced the identical hash.

## Verification

`pmtiles verify` passes. The archive is PMTiles spec v3, clustered, gzip MVT,
zoom 0 through 15, with the exact requested bounds and 59 addressed tiles. A
z15 tile containing the OpenBeta Dierkes center decompresses successfully and
contains `boundaries`, `earth`, `landuse`, `pois`, `roads`, and `water` layers.

The complete machine-readable record is in `provenance.json`. Recheck it without
network access using:

```powershell
.\.venv\Scripts\python.exe -B verify_basemap.py `
  data\basemaps\dierkes\20260703\provenance.json
```

## Reconsideration

The pilot removes the need to download Idaho immediately. The next useful test
is to render this small archive through the local, sprite-free MapLibre style,
overlay the existing circle charts, and restart in airplane mode. Only after
that storage and rendering path works should the larger Idaho extract be sized
and downloaded.
