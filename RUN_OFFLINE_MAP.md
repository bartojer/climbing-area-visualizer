# Run the Dierkes Offline Map

## First-Time Setup

The Python environment and Dierkes data are already present. Install the pinned
browser packages from `package-lock.json` with lifecycle scripts disabled:

```powershell
npm.cmd ci --ignore-scripts
npm.cmd audit --audit-level=moderate
```

The current lockfile resolves 33 packages and passed with zero reported
vulnerabilities on 2026-07-03.

## Start

From the repository root:

```powershell
.\.venv\Scripts\python.exe -B serve_offline_map.py
```

The launcher validates the required local files, serves the repository only on
`127.0.0.1:8765`, opens the default browser to
`http://127.0.0.1:8765/web/`, and supports the byte-range responses required by
PMTiles. Press `Ctrl+C` in the terminal to stop it.

The equivalent npm command is:

```powershell
npm.cmd start
```

## iPhone and iPad

The native iOS field shell keeps this web renderer but packages it with a
verified, device-local PMTiles byte source. See `ios/README.md` for Windows
staging, XcodeGen project creation, signing, and physical-device airplane-mode
gates. The generated iOS runtime is derived from the same immutable Dierkes
manifest and is not committed.

No internet connection is required after first-time package installation. The
map, PMTiles archive, climbing GeoJSON, chart matrices, JavaScript, and CSS are
all read from this repository. The OpenStreetMap attribution link is the only
external URL in the interface; it is not requested unless opened.

## Windows Prototype Launchers

For a clean Windows computer, run `Install_Dierkes_Map.cmd`. It uses `winget`
to install Git, Python, and Node.js, clones the repository, installs the pinned
browser packages, and starts the map.

After installation, use `Start_Dierkes_Map.cmd` for normal startup. It does not
download updates or reinstall packages. Run `Update_Dierkes_Map.cmd` separately
when you want to pull repository updates and reinstall the pinned browser
packages.

## What to Expect

- Zoom 11 through 13 shows one Dierkes Lake chart with 109 routes.
- Zoom 14 shows 3 charts.
- Zoom 15 shows 3 charts.
- Zoom 16 shows 8 charts.
- Zoom 17 and higher shows the 10 terminal crags.
- Every zoom represents the same 109 routes exactly once.
- Charts display at 48 CSS pixels using crisp 96-pixel source images.
- OpenBeta names appear above charts for individual areas; aggregate cluster
  charts remain unlabeled.
- The inner ring is difficulty; the outer ring is top rope, sport, or trad.
- Bouldering and mixed routes are not represented.

The pilot has been checked at 1280x720 and a 390x844 phone viewport. The current
launcher is intentionally laptop-local. Serving to a separate phone or tablet
over a private local network is a later deployment step because it requires a
non-loopback bind and may create a Windows Firewall rule.

## Verification

```powershell
.\.venv\Scripts\python.exe -B -m unittest -v
npm.cmd run test:web
.\.venv\Scripts\python.exe -B verify_basemap.py `
  data\basemaps\dierkes\20260703\provenance.json
.\.venv\Scripts\python.exe -B validate_idaho_build.py `
  --snapshot-dir data\idaho_snapshot `
  --flat-parquet openbeta-climbs.parquet `
  --catalog-manifest data\idaho_catalog\f0824c1430e62b6f-c2\manifest.json
```

If startup reports missing browser packages, run `Update_Dierkes_Map.cmd`. The
prototype's audited Dierkes PMTiles archive is included in the repository.

## Dependency Provenance

The browser runtime uses two direct, exactly pinned dependencies:

- `maplibre-gl@5.19.0`, BSD-3-Clause, from the official MapLibre GL JS npm
  package and `github.com/maplibre/maplibre-gl-js`
- `pmtiles@4.4.1`, BSD-3-Clause, from the official Protomaps npm package and
  `github.com/protomaps/pmtiles`

Before installation, both package records were read from
`https://registry.npmjs.org/` and contained npm signatures and SHA-512 integrity
values. `npm ci --ignore-scripts` installs the exact lockfile without running
package lifecycle scripts.
