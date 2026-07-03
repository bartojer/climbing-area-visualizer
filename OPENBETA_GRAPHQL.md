# OpenBeta GraphQL Reference

Last verified: 2026-06-16

## Endpoint

- GraphQL endpoint: `https://api.openbeta.io/graphql`
- Main docs: <https://docs.openbeta.io/>
- GraphQL server repo: <https://github.com/OpenBeta/openbeta-graphql>

## Purpose

Use GraphQL for:

- area hierarchy traversal
- stable UUID lookups
- area and climb coordinates
- route type flags
- grade fields

Use the Parquet export for:

- fast bulk route filtering
- offline analysis
- route tables for map/search pipelines

## Key Queries

Top-level queries confirmed live:

- `countries`
- `area`
- `areas`
- `climb`
- `bulkAreas`
- `stats`
- `cragsNear`
- `cragsWithin`

For this project, `countries`, `area`, and `areas` are the most useful starting points.

## Practical Data Model

### Area

Commonly useful fields:

- `uuid`
- `area_name`
- `pathTokens`
- `ancestors`
- `metadata { lat lng }`
- `children { uuid area_name }`
- `climbs { ... }`

Notes:

- `ancestors` is an array of UUID strings, not nested objects.
- `children` are immediate descendants only.
- many non-leaf areas have empty `climbs` arrays.

### Climb

Commonly useful fields:

- `uuid`
- `name`
- `yds`
- `grades { yds font french }`
- `type { trad sport bouldering aid ice mixed alpine snow tr }`
- `metadata { lat lng left_right_index }`
- `fa`

Notes:

- `type.*` fields are sparse; treat null as false in your app.
- route coordinates often match the containing crag/area coordinate.

## Verified USA Hierarchy UUIDs

These were verified against the live API on 2026-06-16:

- `USA`: `1db1e8ba-a40e-587c-88a4-64f5ea814b8e`
- `Idaho`: `f4466c3f-1d59-56da-9fa9-8ef51d12d53e`
- `South Idaho`: `76021131-7623-5f5b-9efb-5dda911ccca8`
- `City of Rocks`: `abbebc02-c1f8-57b0-bcba-ee8efb064ed2`
- `Elephant Rock` under `City of Rocks`: `76d5c5ba-8b18-5226-85cc-ec15ed04cb89`
- `Elephant Rock` under `City of Rocks Bouldering`: `79ff96fb-854e-5f02-a3a3-0982f648028c`

## Recommended Traversal Pattern

1. Start at `countries`.
2. Select the `USA` node by UUID.
3. Traverse to `Idaho`, then `South Idaho`, then `City of Rocks`.
4. Recurse through `children` until you reach areas that contain `climbs`.
5. Fetch climbs from leaf or near-leaf nodes.

Do not use name search as your primary identity mechanism. `areas(filter: { area_name: { match: "..." } })` can return multiple places with the same name.

## Copy-Paste Queries

### List countries and find USA

```graphql
query Countries {
  countries {
    uuid
    area_name
    pathTokens
    children {
      uuid
      area_name
    }
  }
}
```

### Get Idaho and its immediate subregions

```graphql
query Idaho {
  area(uuid: "f4466c3f-1d59-56da-9fa9-8ef51d12d53e") {
    uuid
    area_name
    pathTokens
    metadata {
      lat
      lng
    }
    children {
      uuid
      area_name
    }
  }
}
```

### Get South Idaho

```graphql
query SouthIdaho {
  area(uuid: "76021131-7623-5f5b-9efb-5dda911ccca8") {
    uuid
    area_name
    pathTokens
    metadata {
      lat
      lng
    }
    children {
      uuid
      area_name
    }
  }
}
```

### Get City of Rocks

```graphql
query CityOfRocks {
  area(uuid: "abbebc02-c1f8-57b0-bcba-ee8efb064ed2") {
    uuid
    area_name
    pathTokens
    metadata {
      lat
      lng
    }
    ancestors
    children {
      uuid
      area_name
    }
  }
}
```

### Get a leaf area with climbs

This verified cleanly for `Elephant Rock` under `City of Rocks Bouldering`.

```graphql
query ElephantRockBouldering {
  area(uuid: "79ff96fb-854e-5f02-a3a3-0982f648028c") {
    uuid
    area_name
    pathTokens
    metadata {
      lat
      lng
    }
    climbs {
      uuid
      name
      yds
      grades {
        yds
        font
        french
      }
      type {
        trad
        sport
        bouldering
        aid
        ice
        mixed
        alpine
        snow
        tr
      }
      metadata {
        lat
        lng
        left_right_index
      }
      fa
    }
  }
}
```

## Example Responses We Verified

### City of Rocks

- `pathTokens`: `["USA", "Idaho", "South Idaho", "City of Rocks"]`
- `metadata.lat`: `42.07740348173516`
- `metadata.lng`: `-113.71446225782776`

### Elephant Rock under City of Rocks Bouldering

- `pathTokens`: `["USA", "Idaho", "South Idaho", "City of Rocks", "City of Rocks Bouldering", "Elephant Rock"]`
- contained climb:
  - `American Standard`
  - `yds`: `V6-7`
  - `grades.font`: `7A+`
  - `type.bouldering`: `true`

## Practical Caveats

- Name matches are ambiguous. `City of Rocks` and `Elephant Rock` both exist in multiple states.
- Some areas have no climbs directly attached even when they clearly contain subareas that do.
- The fixed-position meaning of `pathTokens` can vary by depth. It is useful, but not a substitute for a proper area tree.
- The older `OpenBeta/climbing-data` raw dump is not the main source path right now because its raw route files are marked temporarily unavailable.

## Licensing / Provenance Notes

- Current OpenBeta data distribution is described as `CC0` in:
  - <https://github.com/OpenBeta/climbing-data>
  - <https://github.com/OpenBeta/parquet-exporter>
- The GraphQL server code is `AGPLv3`, which applies to the server codebase, not the exported route data itself.
- Historical data lineage may include older imported material, so keep lightweight provenance notes in your own pipeline if redistribution details matter.

## Suggested Local Workflow

For this project:

1. Use `openbeta-climbs.parquet` for route-level bulk filtering.
2. Use GraphQL to crawl and store the USA area tree.
3. Join the two in your app around geography, hierarchy, and type/grade filtering.

If you only need Idaho or South Idaho first, start from the UUIDs above and crawl downward.
