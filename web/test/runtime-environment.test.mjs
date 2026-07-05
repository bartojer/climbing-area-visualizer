import assert from "node:assert/strict";
import test from "node:test";

import {
  BASEMAP_PATH,
  NativeRangeSource,
  RuntimeEnvironment,
} from "../runtime-environment.mjs";

function base64(bytes) {
  return Buffer.from(bytes).toString("base64");
}

function fakeGlobal() {
  return {
    atob(value) {
      return Buffer.from(value, "base64").toString("binary");
    },
  };
}

test("desktop runtime resolves root paths against the current origin", async () => {
  let requestedUrl;
  const environment = new RuntimeEnvironment({
    locationHref: "http://127.0.0.1:8765/web/",
    fetchImpl: async (url) => {
      requestedUrl = url;
      return {ok: true, json: async () => ({ready: true})};
    },
    nativeHandler: null,
  });

  assert.deepEqual(await environment.loadJson("/data/manifest.json"), {ready: true});
  assert.equal(requestedUrl, "http://127.0.0.1:8765/data/manifest.json");
  const protocol = {add() { throw new Error("desktop must not register an archive"); }};
  assert.equal(
    environment.configureBasemap(protocol, {}),
    `pmtiles://http://127.0.0.1:8765${BASEMAP_PATH}`,
  );
});

test("native range source returns exact immutable byte slices", async () => {
  const globalObject = fakeGlobal();
  let message;
  const source = new NativeRangeSource({
    handler: {postMessage(value) { message = value; }},
    etag: "abc123",
    sessionId: "session-a",
    globalObject,
  });

  const resultPromise = source.getBytes(10, 4);
  assert.deepEqual(message, {
    type: "readRange",
    requestId: "session-a:native-basemap:1",
    path: BASEMAP_PATH,
    offset: 10,
    length: 4,
  });
  globalObject.__DIERKES_NATIVE_RANGE_RESPONSE__({
    requestId: message.requestId,
    data: base64([1, 2, 3, 4]),
  });
  const result = await resultPromise;
  assert.deepEqual([...new Uint8Array(result.data)], [1, 2, 3, 4]);
  assert.equal(result.etag, "abc123");
});

test("native runtime registers a PMTiles archive backed by the bridge", () => {
  const globalObject = fakeGlobal();
  const handler = {postMessage() {}};
  let addedArchive;
  class FakePMTiles {
    constructor(source) {
      this.source = source;
    }
  }
  const environment = new RuntimeEnvironment({
    locationHref: "offline-map://app/web/index.html",
    fetchImpl: async () => ({ok: true, json: async () => ({})}),
    nativeHandler: handler,
    globalObject,
  });

  const url = environment.configureBasemap(
    {add(archive) { addedArchive = archive; }},
    {PMTiles: FakePMTiles},
    {
      etag: "verified-hash",
      path: "data/basemaps/dierkes/replacement.pmtiles",
    },
  );

  assert.equal(url, "pmtiles://native-basemap");
  assert.ok(addedArchive instanceof FakePMTiles);
  assert.ok(addedArchive.source instanceof NativeRangeSource);
  assert.equal(addedArchive.source.etag, "verified-hash");
  assert.equal(addedArchive.source.path, "/data/basemaps/dierkes/replacement.pmtiles");
  assert.equal(environment.resolve("/data/test.json"), "offline-map://app/data/test.json");
  assert.equal(environment.readyLabel(109), "109 routes · verified on device");
});

test("native range responses cannot cross document sessions", async () => {
  const globalObject = fakeGlobal();
  const messages = [];
  const handler = {postMessage(value) { messages.push(value); }};
  const oldSource = new NativeRangeSource({handler, sessionId: "old", globalObject});
  const oldRead = oldSource.getBytes(0, 2);
  const oldMessage = messages.at(-1);

  delete globalObject.__DIERKES_NATIVE_RANGE_RESPONSE__;
  const newSource = new NativeRangeSource({handler, sessionId: "new", globalObject});
  const newRead = newSource.getBytes(10, 2);
  const newMessage = messages.at(-1);

  globalObject.__DIERKES_NATIVE_RANGE_RESPONSE__({
    requestId: oldMessage.requestId,
    data: base64([1, 2]),
  });
  globalObject.__DIERKES_NATIVE_RANGE_RESPONSE__({
    requestId: newMessage.requestId,
    data: base64([3, 4]),
  });

  assert.deepEqual([...new Uint8Array((await newRead).data)], [3, 4]);
  oldSource.handleResponse({requestId: oldMessage.requestId, data: base64([1, 2])});
  assert.deepEqual([...new Uint8Array((await oldRead).data)], [1, 2]);
});

test("native range source rejects malformed and aborted reads", async () => {
  const globalObject = fakeGlobal();
  let message;
  const source = new NativeRangeSource({
    handler: {postMessage(value) { message = value; }},
    sessionId: "malformed-session",
    globalObject,
  });

  await assert.rejects(source.getBytes(-1, 2), /offset/);
  await assert.rejects(source.getBytes(0, 0), /length/);

  const malformed = source.getBytes(0, 3);
  globalObject.__DIERKES_NATIVE_RANGE_RESPONSE__({
    requestId: message.requestId,
    data: base64([1, 2]),
  });
  await assert.rejects(malformed, /expected 3/);

  const controller = new AbortController();
  const aborted = source.getBytes(0, 1, controller.signal);
  controller.abort();
  await assert.rejects(aborted, {name: "AbortError"});
});
