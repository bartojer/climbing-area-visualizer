# Mobile Offline Deployment Discovery and Designs

Status: Design 3 core implemented on `codex/port-to-phone`; Mac compilation and
physical-device validation remain release gates

Date: 2026-07-04

## 1. Objective

Run the existing OpenBeta Dierkes map on a phone or tablet with no network
service in the field, with particular attention to iPhone and iPad. Installation
or pack transfer may happen beforehand while online. Once the application says
the pack is ready, airplane mode, device restart, and application restart must
not remove any required map capability.

This document develops three designs in sequence. Each design is reviewed before
the next design incorporates what was learned. Design 2 is intentionally very
different from Design 1. Design 3 combines the strongest parts of both.

The implemented Design 3 core consists of the shared JavaScript runtime adapter,
native PMTiles byte source, immutable mobile-runtime builder, Swift `WKWebView`
shell, signed-bundle verification, XcodeGen project, and native tests. The PWA
fallback remains a later deployment phase; it is not required for the native
iOS field install.

## 2. Existing Runtime Discovery

The repository already has a clean data/runtime boundary but only one delivery
adapter:

- `serve_offline_map.py` serves repository files from `127.0.0.1` and implements
  the byte-range responses required by PMTiles.
- `web/app.mjs` uses MapLibre GL JS and PMTiles `FetchSource` indirectly through
  an HTTP URL tied to `window.location.origin`.
- The browser shell, dependencies, Dierkes PMTiles, and Dierkes render pack total
  approximately 1.70 MiB on disk. Of that, the PMTiles archive is 615,479 bytes
  and the render pack is 33,593 bytes. Size is not a constraint for this pilot.
- The render pack is already immutable and self-describing. Its manifest pins a
  build ID, root UUID, hashes, seven zoom bands, and exact conservation of 109
  eligible routes.
- The UI already accounts for safe-area insets and has a phone breakpoint.
- There is no web app manifest, service worker, browser persistence check,
  install flow, or device-local PMTiles adapter.

The current Windows launcher cannot run on stock iOS. Binding it to a laptop's
LAN address would let a phone view the map only while the laptop and local
network remain available. It would not satisfy independent field use.

## 3. Platform Findings

### 3.1 iOS can install a Home Screen web app

Apple documents an explicit Safari flow: Add to Home Screen, enable “Open as Web
App,” and launch from the resulting icon. A web app manifest with standalone or
fullscreen display provides the intended installed behavior.

This is viable only from a trustworthy origin. A production service worker and
the Storage API require HTTPS. The development exception for HTTP localhost is
same-device; `http://<laptop-LAN-address>` is not the phone's localhost and must
not be treated as the install architecture.

### 3.2 Browser storage is large enough but is not automatically durable

For Safari 17 and later, WebKit describes a browser-origin quota up to 60% of
disk and an overall browser quota up to 80%. A standalone Home Screen web app
receives the browser-app class of quota. This easily covers the 1.70 MiB pilot.

Capacity is not the same as durability. WebKit storage begins in best-effort
mode and may be evicted under storage pressure. The application can call
`navigator.storage.persist()` and must inspect the returned result; WebKit uses
heuristics, including whether the site is a Home Screen web app, rather than
guaranteeing approval.

Home Screen web apps are exempt from WebKit's ITP seven-day deletion rule, but
their site data is isolated from Safari. Therefore a pack downloaded in a Safari
tab is not evidence that the installed Home Screen app owns that pack. Offline
onboarding must continue from the installed icon and finish there.

### 3.3 PMTiles requires deliberate local byte access

PMTiles readers normally issue HTTP Range requests. The current Python server
provides exactly that contract. The installed web app cannot assume an HTTP
server remains available.

The pinned PMTiles JavaScript package also provides `FileSource`, which reads
byte slices from a browser `File`. For the tiny Dierkes archive, the application
can retrieve a stored `Blob`, expose it as a `File`, and register a `PMTiles`
instance with the existing MapLibre protocol. This removes runtime HTTP range
requests. Larger Idaho or national packs should use a chunked or file-backed
custom source rather than materializing the entire archive in memory.

MapLibre Native iOS offers a second path. Its current documentation states that
PMTiles has been supported since iOS library version 6.10.0 and accepts
`pmtiles://asset://...` or `pmtiles://file://...` sources. That makes a bundled
or downloaded archive a first-class native file, with no local server.

### 3.4 Native installation is more operationally expensive

An iOS binary requires an Xcode project, signing, an Apple developer workflow,
and a distribution choice. Apple supports public, unlisted-by-direct-link, and
private organizational distribution. TestFlight is suitable for a pilot but is
not a permanent field distribution mechanism.

Apple also requires App Store apps to provide utility beyond a repackaged
website. A minimal web-view wrapper is therefore both a reliability choice and
an App Review risk unless it adds genuinely native field functionality.

## 4. Shared Acceptance Contract

All three designs are evaluated against the same contract:

1. No CDN, API, glyph, sprite, telemetry, or network fallback after install.
2. Dierkes is selected by UUID subtree and remains exactly 109 routes at every
   zoom from 11 through 17.
3. The existing chart matrices remain the visual contract. No static chart PNG
   or SVG assets are added to the render pack.
4. The basemap and climbing pack remain independently versioned and licensed.
5. Installation has an explicit `Ready offline` state based on byte presence,
   expected size, manifest hashes, and a successful PMTiles header/tile probe.
6. A failed or incomplete update never replaces the last verified pack.
7. Airplane-mode launch works after force quit and device restart.
8. The UI works in iPhone portrait/landscape and iPad split-screen layouts,
   respects safe areas, and does not place controls under browser or system UI.
9. “Offline” means verified local ownership, not merely a recently warm HTTP
   cache.

## 5. Design 1 — Installable PWA with Browser-Owned Pack

### 5.1 Architecture

Host the current web application on a small HTTPS origin. Add a web app manifest,
an app icon, and a service worker. The service worker caches only the versioned
application shell and small JSON/GeoJSON assets. The Dierkes PMTiles file is
downloaded explicitly by the application into browser-owned storage.

```mermaid
flowchart LR
    H["HTTPS static host"] --> I["Safari: Add to Home Screen"]
    I --> W["Installed Home Screen web app"]
    W --> S["Service worker: app shell"]
    W --> P["Pack store: manifest + PMTiles Blob"]
    P --> F["PMTiles FileSource"]
    F --> M["MapLibre GL JS"]
```

The static host is an installation source, not a runtime dependency. Every
production URL is same-origin and immutable by build ID. The service worker must
never silently fall back to the network after the ready state has been reached.

### 5.2 Install and update flow

1. User opens the HTTPS site in Safari and chooses Add to Home Screen with Open
   as Web App enabled.
2. The Safari page explains that installation is incomplete and directs the
   user to open the new icon while still online.
3. In the installed app, the user taps `Download Dierkes for offline use`.
4. The app requests persistent storage, reports whether it was granted, then
   downloads the versioned shell and pack into the installed app's own storage.
5. It verifies every manifest hash, opens the PMTiles header, reads the known
   probe tile, and checks all seven climbing zoom files.
6. Only then does it set an installed record and show `Ready offline` with build
   ID, pack size, and verification time.
7. Updates download to a staging cache/store. Activation is an atomic manifest
   pointer change after verification. The previous pack remains until the next
   successful launch.

For Dierkes, a cached `Response.blob()` can become a `File` and feed the pinned
PMTiles `FileSource`. This is simple and safe at 615 KB. Set an explicit maximum
pack size for this implementation; do not accidentally extend the whole-Blob
strategy to Idaho without measuring peak memory on target devices.

### 5.3 Required repository changes

- Add a web app manifest, iOS app icons, standalone display metadata, and an
  immutable service worker.
- Convert root-absolute imports and asset paths to a deployment base-path
  helper.
- Extract a `BasemapSource` boundary from `web/app.mjs`; retain `FetchSource` for
  desktop and add stored-Blob `FileSource` for PWA.
- Add a pack installer/verifier and a visible storage health screen.
- Add service-worker tests, offline browser tests, and a clean-profile iOS test
  script/checklist.
- Host exact production files over HTTPS with no third-party runtime assets.

### 5.4 Review of Design 1

Strengths:

- Smallest code change and keeps the proven MapLibre GL/chart renderer.
- Works on iOS, iPadOS, Android, and desktop from one implementation.
- No App Store review, developer membership, or Xcode project is required.
- Dierkes is far below known browser storage capacity.

Issues found:

- The install flow is easy to get wrong. Users must install, reopen from the
  icon, download again in that isolated context, and wait for explicit success.
- Persistence is requested, not guaranteed. Even a correctly installed pack can
  be evicted under device storage pressure; the app must detect this and stop
  claiming offline readiness.
- Service-worker version skew can mix an old shell with a new manifest unless
  shell and pack activation are independently atomic.
- A whole-Blob `FileSource` is appropriate for Dierkes but not a scalable Idaho
  decision.
- A field user who deletes site data or the Home Screen app loses the pack with
  no OS-level reinstall guarantee.

Review decision: this is a valid low-cost pilot and cross-platform fallback, but
it does not provide the strongest possible iOS reliability guarantee. Design 2
therefore removes browser storage and the web runtime entirely.

## 6. Design 2 — Fully Native Swift Application

### 6.1 Architecture

Build a Swift/SwiftUI application using MapLibre Native iOS. Bundle the Dierkes
PMTiles file and climbing render pack as signed application resources. Recreate
the map style, chart image generation, zoom-band sources, labels, status UI, and
error states with native APIs.

```mermaid
flowchart LR
    B["Signed iOS app bundle"] --> A["PMTiles asset"]
    B --> C["OpenBeta render pack"]
    A --> N["MapLibre Native"]
    C --> G["Swift chart generator"]
    G --> N
    N --> U["SwiftUI/UIKit field UI"]
```

The style uses a local `pmtiles://asset://...` URL. Climbing GeoJSON is loaded
from bundle resources. Nine-cell matrices are rendered into in-memory `UIImage`
objects and registered by `icon_id`; generated files are not added to the pack.

For the pilot, all data ships in the app bundle. Later pack downloads go into
`Application Support/Packs/<build-id>/`, are excluded from backup if
re-downloadable, verified before activation, and are read with
`pmtiles://file://...`. No offline-pack downloader is needed because MapLibre's
PMTiles source reads the complete local archive directly.

### 6.2 Distribution

- Use TestFlight only for development and a time-bounded device pilot.
- Use public App Store distribution if this becomes a general climbing product.
- Consider unlisted App Store distribution for a controlled but non-organizational
  field audience.
- Use private distribution only when every recipient belongs to a managed
  business or school deployment.

The application must remain useful without sign-in. Offline location display,
pack health, native sharing/export of diagnostics, and pack management would
make the product more than a repackaged website and reduce App Review 4.2 risk.

### 6.3 Required repository changes

- Add an Xcode project and pin MapLibre Native through Swift Package Manager.
- Create Swift equivalents for the current map style and chart renderer.
- Build a generated conformance fixture shared by Python, JavaScript, and Swift
  chart tests.
- Add a pack manifest decoder, hash verifier, atomic activation state, and local
  PMTiles probe.
- Add iOS snapshot/UI tests and physical-device airplane-mode tests.
- Establish signing, privacy metadata, App Store metadata, and release ownership.

### 6.4 Review of Design 2

Strengths:

- Bundled files are ordinary signed application resources, not evictable website
  storage. This is the strongest first-launch and airplane-mode guarantee.
- Native MapLibre reads asset/file PMTiles directly and is optimized for mobile.
- Native location, files, diagnostics, accessibility, and pack management have
  clear platform APIs.
- Installation and updates follow familiar OS behavior.

Issues found:

- It duplicates the entire rendering surface. The Python chart oracle and
  JavaScript implementation gain a third Swift implementation that can drift.
- MapLibre GL JS and MapLibre Native do not have identical style/render behavior;
  screenshots and collision spacing require recalibration.
- It creates an iOS-specific product and leaves Android/tablet web delivery as a
  separate implementation.
- It requires macOS/Xcode, signing, ongoing Apple release operations, and App
  Review. Those are substantial costs for a 1.70 MiB pilot.
- Native PMTiles support does not remove the work of recreating chart image
  registration and seven declarative zoom bands.

Review decision: this maximizes storage reliability but pays for it with a broad
rewrite and permanent platform divergence. Design 3 retains native file
ownership while reusing the tested web renderer.

## 7. Design 3 — Native iOS Field Shell plus Shared Web Renderer

### 7.1 Recommendation

Use a small native iOS shell to own verified pack files and host the existing
MapLibre GL JS application in `WKWebView`. Keep the PWA build as the Android,
desktop, and no-App-Store fallback. Both surfaces consume the exact same web
bundle, pack manifest, chart matrices, GeoJSON, and validation fixtures.

This is the recommended production direction when “must work offline on iOS” is
a hard requirement. Design 1 remains the fastest validation milestone and a
useful fallback, but the native shell is the authoritative iOS field install.

```mermaid
flowchart TB
    R["One versioned web renderer + OpenBeta pack"] --> P["HTTPS PWA"]
    R --> X["Signed iOS field shell"]
    P --> BP["Browser pack store + FileSource"]
    X --> NF["Bundle/Application Support pack files"]
    NF --> BR["Native PMTiles byte bridge"]
    BR --> W["WKWebView MapLibre GL JS"]
    BP --> MW["Browser MapLibre GL JS"]
    W --> V["Same chart and zoom fixtures"]
    MW --> V
```

### 7.2 Native/web boundary

The web renderer receives an environment object at startup:

```text
RuntimeEnvironment
  loadJson(logicalPath) -> Promise<object>
  openPmtiles(packId, logicalPath) -> PMTiles Source
  getPackStatus() -> verified build metadata
  reportDiagnostic(event) -> void
```

Browser implementation:

- `loadJson` reads same-origin cached immutable responses.
- `openPmtiles` uses the stored `Blob` as the pinned PMTiles `FileSource`.
- readiness comes from browser manifest/hash/probe validation.

iOS implementation:

- `WKWebView` loads the signed local web bundle with narrowly scoped read access.
- `loadJson` reads bundled or activated pack files through a registered custom
  scheme handler.
- `openPmtiles` uses a custom PMTiles `Source` whose `getBytes(offset, length)`
  asks Swift for an exact slice of the local file. The bridge returns only data
  files named by the verified active manifest; JavaScript cannot request an
  arbitrary filesystem path.
- Swift performs bounds checks, uses read-only file handles, and rejects stale
  request IDs after navigation or cancellation.
- readiness comes from native verification state and an independent JavaScript
  header/tile probe.

The first spike must prove the byte bridge before product work. If bridge
latency or binary transfer overhead is unacceptable, the contingency is an
Apple-supported `WKURLSchemeHandler` that serves the same exact byte ranges.
Do not add an embedded loopback HTTP server unless both direct approaches fail;
it adds a server lifecycle and another attack surface without improving the
data contract.

### 7.3 Data lifecycle

The initial Dierkes pack ships in the signed application bundle, so the first
launch works in airplane mode immediately. A future update service is optional,
not required for startup.

Downloaded packs use this state machine:

```text
absent -> downloading -> staged -> verified -> active
                         |            |
                         +-> rejected +-> rollback to previous active
```

- Downloads write only to a new immutable build-ID directory.
- Swift verifies size and SHA-256 from the manifest and probes the PMTiles file.
- JavaScript loads the staged pack and runs route conservation/zoom smoke checks.
- Activation changes one small pointer after both checks pass.
- The previous pack remains until the new pack survives one cold launch.
- The app never performs automatic network fallback when an active pack fails.

### 7.4 Native value beyond a wrapper

To justify the shell and satisfy actual field needs, the iOS application owns:

- installed-pack status, storage usage, update, rollback, and delete controls;
- optional current-location display with an explicit permission flow and a
  manual-location fallback;
- a one-tap offline readiness test and human-readable diagnostic export;
- device-level handling of low-storage and corrupted-pack states;
- a native onboarding checklist that cannot declare success before a cold
  airplane-mode verification.

The map itself stays in the shared renderer. These features improve field
reliability without forking the map/cartography implementation.

### 7.5 Review of Design 3

Strengths:

- Signed bundle/Application Support files provide native durability on iOS.
- Reuses the tested JavaScript map, circle-chart geometry, CSS, zoom bands, and
  responsive behavior rather than recreating them in Swift.
- Preserves one immutable OpenBeta pack format across PWA, desktop localhost,
  and native iOS.
- Keeps a cross-platform PWA path while providing a stronger iOS guarantee.
- Native functionality is centered on real field concerns, not cosmetic wrapper
  code.

Remaining issues and mitigations:

- `WKWebView` custom-source binary performance is unproven. Gate the design on a
  physical-device spike that pans repeatedly at zoom 17 and records range-read
  latency, memory, and cancellation behavior.
- A web view still has WebGL lifecycle/memory behavior. Test background/foreground,
  memory warning, rotation, split-screen, and repeated cold launches.
- The iOS shell still needs signing and review. Start with TestFlight, and add
  pack management/readiness diagnostics before App Store submission.
- There are now two storage adapters. Run the same PMTiles header and known-tile
  byte fixtures against desktop `FetchSource`, PWA `FileSource`, and the native
  bridge.
- Bundled data updates require an app release until remote pack updates are
  implemented. This is acceptable for the Dierkes pilot and preferable to
  making first-launch offline behavior depend on a server.

Review decision: proceed if the byte-bridge spike passes. If it fails, ship the
PWA pilot and reconsider either `WKURLSchemeHandler` or the fully native Design
2 using measured evidence rather than assumption.

## 8. Decision Matrix

| Criterion | Design 1: PWA | Design 2: Native | Design 3: Native shell + web |
| --- | --- | --- | --- |
| First launch can be offline | No | Yes | Yes |
| iOS storage eviction risk | Medium | Low | Low |
| Reuses current renderer | Full | None | Full |
| Cross-platform | Strong | Weak | Strong with two shells |
| Installation friction | Low but unusual flow | App distribution | App distribution on iOS |
| Implementation cost | Low | High | Medium |
| Long-term renderer drift | Low | High | Low |
| App Review exposure | None | Yes | Yes |
| Dierkes fit | Good | Overbuilt | Best hard-offline fit |
| Idaho scaling | Needs file-backed source | Good | Good if native bridge passes |

## 9. Implementation Sequence

### Phase 0 — Refactor without changing desktop behavior

1. Extract `RuntimeEnvironment` and retain the current localhost `FetchSource`.
2. Make web asset paths base-aware and keep all runtime dependencies vendored.
3. Add one adapter conformance suite using the existing PMTiles header and probe
   tile hash from basemap provenance.
4. Add a generated chart fixture consumable by future Swift tests.

Exit gate: current Python and JavaScript suites pass, and the desktop map is
visually unchanged.

### Phase 1 — PWA field experiment

1. Add HTTPS deployment, manifest, service worker, installed-context onboarding,
   persistence reporting, stored-Blob `FileSource`, and readiness verification.
2. Test on at least one currently supported iPhone and one iPad.
3. Run the complete field test matrix below.

Exit gate: three clean installs complete the installed-icon download flow and
pass cold airplane-mode launch. Record whether persistence was granted.

### Phase 2 — iOS byte-bridge spike

1. Create a minimal `WKWebView` shell with the signed web bundle and Dierkes pack.
2. Implement bounded native range reads behind the PMTiles `Source` interface.
3. Compare returned header and known-tile bytes with `FetchSource` fixtures.
4. Profile zoom-17 pan, repeated launch, foreground/background, and rotation on
   the oldest supported device.

Exit gate: exact bytes, no failed tiles, no unbounded memory growth, and panning
performance comparable to mobile Safari.

### Phase 3 — Field shell

Add native readiness, pack state, corruption handling, diagnostics, and optional
location. Distribute through TestFlight for the pilot. Decide public versus
unlisted App Store distribution only after the field workflow is stable.

## 10. Required Device Test Matrix

Run every release candidate through these cases:

| Scenario | Expected result |
| --- | --- |
| Install while online, then airplane mode | All seven zoom bands and basemap render |
| Force quit in airplane mode | Cold launch succeeds |
| Restart device in airplane mode | Cold launch succeeds |
| Pan/zoom repeatedly at z11–z18 | No missing tiles, chart loss, or network errors |
| Rotate during tile reads | No crash or stale tile callbacks |
| iPad split-screen resize | Map and controls remain usable |
| Low-storage simulation | Readiness is revoked or warning is explicit; no false success |
| Corrupt one staged file | Update rejected; prior active pack remains usable |
| Interrupt update | Staged data ignored; prior active pack remains usable |
| Block every outbound request | No runtime fallback attempt after ready state |
| Inspect each zoom matrix | Exactly 109 routes conserved at every zoom |
| Accessibility text scaling/VoiceOver | Controls and readiness state remain operable |

## 11. Sources

- Apple Support, [Turn a website into an app in Safari on iPhone](https://support.apple.com/en-in/guide/iphone/iphea86e5236/ios)
- WebKit, [Updates to Storage Policy](https://webkit.org/blog/14403/updates-to-storage-policy/)
- WebKit, [Tracking Prevention in WebKit](https://webkit.org/tracking-prevention/)
- MDN, [Secure contexts](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Secure_Contexts)
- Protomaps, [PMTiles concepts](https://docs.protomaps.com/pmtiles/)
- Protomaps, [PMTiles for MapLibre GL](https://docs.protomaps.com/pmtiles/maplibre)
- MapLibre, [Working with PMTiles on iOS](https://maplibre.org/maplibre-native/ios/latest/documentation/maplibre-native-for-ios/pmtiles/)
- Apple Developer, [WKURLSchemeHandler](https://developer.apple.com/documentation/webkit/wkurlschemehandler)
- Apple Developer, [App distribution methods](https://developer.apple.com/help/app-store-connect/manage-your-apps-availability/set-distribution-methods)
- Apple Developer, [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)
