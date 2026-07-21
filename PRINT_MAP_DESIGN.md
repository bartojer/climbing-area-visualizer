# Print Map Design Notes

Status: implemented MVP

See `PRINT_MAP_MVP.md` for the current operating guide, source-data contract,
verification commands, and known limitations.

## MVP Decisions

- Generate print maps for an OpenBeta UUID subtree, with Dierkes Lake
  (`d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea`) as the first target.
- Display only the smallest positive areas in the selected subtree. Parent
  areas provide title/context, not additional chart markers.
- Preserve circle charts as the primary climbing symbol.
- Show area names, but not route names.
- Assume color printing for the MVP.
- Start with command-line generation before adding web UI export.
- Include provenance, attribution, source UUID, build IDs, and route inclusion
  rules in the PDF.

## TODO

- Define user-facing print behavior for catalog `direct_routes` synthetic nodes,
  which represent eligible direct routes under areas that also have child areas.
  The MVP can use Dierkes terminal crags, but a general subtree print exporter
  needs a stable rule so direct routes are not lost, duplicated, or hidden
  behind child-area charts.
