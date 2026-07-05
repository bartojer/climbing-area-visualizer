# Dierkes iOS Field Shell

The iOS application is a thin Swift shell around the repository's existing web
renderer. Swift owns signed-file verification and bounded PMTiles range reads;
MapLibre GL JS, chart geometry, CSS, and semantic zoom remain shared with the
desktop runtime.

The generated runtime is intentionally ignored by Git. It contains the pinned
`node_modules` browser distributions and the audited local PMTiles archive,
which are already excluded from the repository.

## Prepare on Windows or macOS

From the repository root:

```powershell
npm.cmd ci --ignore-scripts
.\.venv\Scripts\python.exe -B build_mobile_runtime.py
npm.cmd run test:web
.\.venv\Scripts\python.exe -B -m unittest -v
```

On macOS, use `npm ci --ignore-scripts` and the available Python interpreter:

```bash
npm ci --ignore-scripts
python3 -B build_mobile_runtime.py
```

The staging command verifies the Dierkes render manifest and basemap provenance,
then writes `ios/Generated/Runtime/runtime-manifest.json` plus exactly the files
owned by that manifest. It fails rather than packaging missing or altered data.

## Generate and build on macOS

Install [XcodeGen](https://github.com/yonaskolb/XcodeGen), then run:

```bash
cd ios
xcodegen generate
open ClimbingFieldShell.xcodeproj
```

In Xcode:

1. Select the `ClimbingFieldShell` target and choose a development team.
2. Change the bundle identifier if `org.openbeta.offline.ClimbingFieldShell` is
   unavailable to that team.
3. Run the `ClimbingFieldShell` scheme on an iPhone simulator first.
4. Run tests with Product > Test.
5. Install on a physical iPhone and iPad for the field gates below.

The equivalent command-line simulator build is:

```bash
xcodebuild \
  -project ClimbingFieldShell.xcodeproj \
  -scheme ClimbingFieldShell \
  -destination 'platform=iOS Simulator,name=iPhone 16' \
  test
```

## Security boundary

- `PackStore` hashes every bundled runtime file before the web view is created.
- Only the manifest-declared Dierkes basemap may be read through `PackBridge`.
- Each bridge read is integer-checked, bounds-checked, and limited to 8 MiB.
- Web content is served from the private `offline-map://app/` scheme.
- The web view uses an ephemeral data store and has no runtime network fallback.
- External HTTP(S) navigation is blocked in the web view; a user-activated
  attribution link opens in the system browser.

## Required physical-device gates

Before TestFlight distribution:

1. Launch once in airplane mode immediately after installation.
2. Force quit and cold-launch in airplane mode.
3. Restart the device and cold-launch in airplane mode.
4. Pan and zoom repeatedly from z11 through z18.
5. Confirm the map still represents exactly 109 routes at every zoom.
6. Rotate during active panning and exercise iPad split-screen.
7. Background and foreground the app repeatedly.
8. Profile memory and bridge latency on the oldest supported device.

The app icon and App Store metadata are release assets, not runtime inputs, and
must be added before archiving for distribution.
