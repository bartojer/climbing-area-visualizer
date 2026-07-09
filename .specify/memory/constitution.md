<!--
Sync Impact Report
- Version change: template -> 1.0.0
- Modified principles:
  - template principle 1 -> OpenBeta Source of Truth
  - template principle 2 -> Offline-First Determinism
  - template principle 3 -> UUID Subtree Selection
  - template principle 4 -> Route Classification and Ordering
  - template principle 5 -> Frozen Artifact Verification
- Added sections:
  - Data Source and Runtime Constraints
  - Build, Test, and Release Discipline
- Removed sections:
  - None
- Templates requiring updates:
  - no changes required / .specify/templates/plan-template.md
  - no changes required / .specify/templates/spec-template.md
  - no changes required / .specify/templates/tasks-template.md
  - pending / .specify/templates/commands/ (no command files present in this repo)
- Follow-up TODOs:
  - TODO(RATIFICATION_DATE): original adoption date is not recorded in the repository
-->

# Climbing Project Constitution

## Core Principles

### OpenBeta Source of Truth
All climbing hierarchy, area identity, route identity, route type flags, grades, and
coordinates MUST come from OpenBeta data. Use the live OpenBeta GraphQL API for
hierarchy discovery and UUID traversal, and use the OpenBeta Parquet export for bulk
route filtering and offline analysis. Do not use legacy climbing-data route files as
the primary source.

Rationale: the project depends on a single authoritative climbing data model to keep
captures, catalogs, and rendered output reproducible.

### Offline-First Determinism
The runtime MUST remain fully offline after installation. No CDN, runtime API, glyph,
sprite, or network fallback is permitted in the delivered browser experience. All
runtime inputs used by the map, charts, and catalog generation MUST be committed,
versioned artifacts.

Rationale: the product is an offline climbing map and must remain usable without
network access or hidden remote dependencies.

### UUID Subtree Selection
Area packs MUST be selected by UUID subtree, not by clipping global aggregates to a
bounding box. Hierarchy traversal MUST preserve parent-child ownership and immutable
capture IDs. Treat capture/build IDs and frozen data paths as immutable artifacts; if
new output is needed, create a new directory instead of overwriting a validated build.

Rationale: subtree selection is the only reliable way to preserve hierarchy integrity
and avoid accidental cross-area contamination.

### Route Classification and Ordering
Exclude bouldering and mixed routes from roped render packs. When roped type flags
overlap, assign the lowest type in this order: top rope, sport, trad. Prefer YDS
grades; when YDS is absent or unparseable and French is present, use the canonical
conversion in `openbeta_map/classification.py`. Difficulty buckets are 5.9 and lower,
5.10-5.12, and 5.13+.

Rationale: route classification must be stable enough to preserve chart counts,
semantic zoom, and the visual contract across rebuilds.

### Frozen Artifact Verification
Every build that produces snapshots, catalogs, render packs, or basemaps MUST include
verification that route counts, hierarchy ownership, semantic zoom, and provenance
still reconcile. Runtime chart matrices are the visual contract; do not introduce
static PNG or SVG chart assets into the Dierkes render pack. Validation failures are
release blockers, not warnings.

Rationale: the repository contains audited frozen artifacts, and any regression in
those artifacts breaks user trust and downstream reproducibility.

## Data Source and Runtime Constraints

- Use OpenBeta only unless scope is explicitly expanded.
- Select area packs by UUID subtree, never by clipping global aggregates to a
  bounding box.
- Preserve the validated Dierkes pilot behavior where applicable: 109 eligible routes
  across every zoom, seven bands from zoom 11 through 17, and 48 CSS-pixel charts
  rendered from 96-pixel images at 2x density.
- Keep the browser runtime offline after installation, with no fallback to remote
  assets or services.
- Circle charts are the only climbing symbols.
- The OpenStreetMap attribution link may exist in the UI, but it MUST not be required
  for normal operation.

## Build, Test, and Release Discipline

- Use the repository's pinned tooling and platform-specific launch scripts where they
  exist.
- Run the relevant Python and JavaScript test suites before shipping changes that
  affect data processing, rendering, or runtime behavior.
- Add regression tests for classification, count conservation, hierarchy ownership,
  semantic zoom, server range requests, or chart geometry when changing those
  contracts.
- Keep changes scoped to one coherent build or feature; do not overwrite validated
  artifact directories.
- Preserve exact dependency pins unless a deliberate dependency update is being
  made and verified.

## Governance

This constitution overrides informal practice, local habits, and template defaults.
Any change to a MUST-level principle requires an explicit constitution amendment and
an accompanying update to dependent templates or runtime guidance where applicable.

Versioning follows semantic versioning:

- MAJOR for backward-incompatible governance changes or principle removals/redefinitions
- MINOR for new principles or materially expanded guidance
- PATCH for clarifications, wording fixes, and non-semantic refinements

Compliance review is required for any change that affects data sourcing, route
filtering, offline guarantees, artifact immutability, chart geometry, or validation
contracts. If a change conflicts with this constitution, the change must be revised;
the constitution is not to be silently bypassed.

**Version**: 1.0.0 | **Ratified**: TODO(RATIFICATION_DATE): original adoption date not recorded | **Last Amended**: 2026-07-08
