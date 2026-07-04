import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import test from "node:test";

import {chartGeometry, compactCount} from "../chart-renderer.mjs";

const registryPath = new URL(
  "../../data/dierkes_render/f0824c1430e62b6f-c2-dierkes-r3/climbing/charts.json",
  import.meta.url,
);
const registry = JSON.parse(await readFile(registryPath, "utf8"));

test("compact counts match the Python renderer contract", () => {
  assert.equal(compactCount(999), "999");
  assert.equal(compactCount(1_250), "1.3k");
  assert.equal(compactCount(12_500), "13k");
  assert.equal(compactCount(1_200_000), "1.2m");
});

test("every Dierkes chart conserves counts and aligned ring angles", () => {
  for (const chart of registry.charts) {
    const geometry = chartGeometry(chart, registry);
    assert.equal(geometry.total, chart.total);
    const inner = geometry.sectors.filter((sector) => sector.ring === "difficulty");
    const outer = geometry.sectors.filter((sector) => sector.ring === "type");
    assert.equal(inner.reduce((sum, sector) => sum + sector.count, 0), chart.total);
    assert.equal(outer.reduce((sum, sector) => sum + sector.count, 0), chart.total);
    for (const difficultySector of inner) {
      const matching = outer.filter(
        (sector) => sector.difficulty === difficultySector.key,
      );
      assert.ok(matching.length > 0);
      assert.ok(Math.abs(matching[0].start - difficultySector.start) < 1e-12);
      assert.ok(Math.abs(matching.at(-1).end - difficultySector.end) < 1e-12);
    }
  }
});
