# Climbing Options Chart

`climbing_options_chart.py` creates an SVG nested-ring chart for a selected
OpenBeta area or group of areas.

- Inner ring: `5.9 and lower`, `5.10-5.12`, and `5.13+`
- Outer ring: top rope, sport, and trad within each difficulty segment
- Type overlap precedence: top rope, then sport, then trad
- Bouldering and mixed routes: excluded
- French-only grades: converted with the OpenBeta
  [sandbag route scale](https://github.com/OpenBeta/sandbag/blob/develop/src/data/routes.json)

Every included route has equal angular weight. Consequently, each inner-ring
difficulty span is exactly the sum of its outer-ring type spans.

## Recommended: select by UUID

```powershell
.\.venv\Scripts\python.exe climbing_options_chart.py `
  --area-uuid abbebc02-c1f8-57b0-bcba-ee8efb064ed2 `
  --output outputs\city-of-rocks-options.svg
```

The script resolves the UUID through OpenBeta GraphQL, walks its `children` tree
in small batches, uses GraphQL to identify mixed routes, and filters the local
Parquet with DuckDB.

Repeat `--area-uuid` to combine separate trees:

```powershell
.\.venv\Scripts\python.exe climbing_options_chart.py `
  --area-uuid FIRST_UUID `
  --area-uuid SECOND_UUID `
  --title "Weekend choices" `
  --output outputs\weekend-choices.svg
```

## Offline path selection

```powershell
.\.venv\Scripts\python.exe climbing_options_chart.py `
  --path "USA > Idaho > South Idaho > City of Rocks > Elephant Rock" `
  --offline `
  --output outputs\elephant-rock-options.svg
```

Offline mode supports paths through the Parquet `crag` level. It excludes rows
marked as bouldering, but cannot verify mixed routes because the current flat
Parquet schema does not export an `is_mixed` column. The SVG and JSON summary
show this limitation explicitly.

## Outputs

For an output named `city-of-rocks-options.svg`, the script also writes:

- `city-of-rocks-options-routes.csv`: every candidate route, conversion,
  assigned type, inclusion status, and exclusion reason
- `city-of-rocks-options-summary.json`: selectors, counts, the 3-by-3 matrix,
  overlap statistics, and provenance details

For a French conversion spanning a bucket boundary, the harder endpoint is used.
For example, French `5c` converts to `5.9/5.10a` and is grouped under
`5.10-5.12`. This is conservative for mixed-ability group planning.

## Verify

```powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt --cache-dir .\.pip-audit-cache
```
