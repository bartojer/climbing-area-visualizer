import assert from "node:assert/strict";
import test from "node:test";

import {
  areaLabelImageId,
  collectAreaLabels,
  fitLabelText,
} from "../area-label-renderer.mjs";

const area = {
  properties: {
    feature_id: "area-1",
    kind: "area",
    name: "Roman Wall",
  },
};

test("area label IDs are stable and feature-specific", () => {
  assert.equal(areaLabelImageId("area-1"), "area-label:area-1");
  assert.throws(() => areaLabelImageId(""), /non-empty string/);
});

test("only individual areas receive labels", () => {
  const labels = collectAreaLabels([{features: [
    area,
    {
      properties: {
        feature_id: "cluster-1",
        kind: "cluster",
        name: "2 nearby crags",
      },
    },
  ]}]);

  assert.deepEqual([...labels], [["area-label:area-1", "Roman Wall"]]);
});

test("repeated zoom appearances must retain the same area name", () => {
  assert.throws(
    () => collectAreaLabels([
      {features: [area]},
      {features: [{properties: {...area.properties, name: "Changed"}}]},
    ]),
    /changes while retaining ID/,
  );
});

test("label text is bounded by measured width and character count", () => {
  const measureCharacters = (text) => text.length;
  assert.equal(fitLabelText("Roman Wall", 20, measureCharacters), "Roman Wall");
  assert.equal(fitLabelText("A very long area name", 8, measureCharacters), "A very…");

  const characterBounded = fitLabelText("a".repeat(200), 1_000, measureCharacters);
  assert.equal(characterBounded.length, 160);
  assert.ok(characterBounded.endsWith("…"));
});
