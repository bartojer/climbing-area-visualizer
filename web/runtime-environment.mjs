export const BUILD_ROOT = "/data/dierkes_render/f0824c1430e62b6f-c2-dierkes-r3";
export const BASEMAP_PATH = "/data/basemaps/dierkes/20260703/dierkes-z0-15.pmtiles";

const NATIVE_RESPONSE_CALLBACK = "__DIERKES_NATIVE_RANGE_RESPONSE__";

function abortError() {
  return new DOMException("The operation was aborted", "AbortError");
}

function decodeBase64(value, globalObject) {
  const binary = globalObject.atob(value);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return bytes.buffer;
}

function createSessionId(globalObject) {
  if (typeof globalObject.crypto?.randomUUID === "function") {
    return globalObject.crypto.randomUUID();
  }
  const random = Math.floor(Math.random() * Number.MAX_SAFE_INTEGER).toString(36);
  return `${Date.now().toString(36)}-${random}`;
}

function normalizedRootPath(path) {
  if (typeof path !== "string" || !path) {
    throw new TypeError("Basemap path must be a non-empty string");
  }
  return path.startsWith("/") ? path : `/${path}`;
}

export class NativeRangeSource {
  constructor({
    handler,
    path = BASEMAP_PATH,
    key = "native-basemap",
    etag = undefined,
    sessionId = undefined,
    globalObject = globalThis,
  }) {
    if (!handler || typeof handler.postMessage !== "function") {
      throw new TypeError("NativeRangeSource requires a message handler");
    }
    this.handler = handler;
    this.path = path;
    this.key = key;
    this.etag = etag;
    this.globalObject = globalObject;
    this.sessionId = sessionId ?? createSessionId(globalObject);
    this.nextRequestId = 1;
    this.pending = new Map();

    const existingCallback = globalObject[NATIVE_RESPONSE_CALLBACK];
    if (existingCallback && existingCallback.__nativeRangeSource !== this) {
      throw new Error("Only one native PMTiles range source may be active");
    }
    const callback = (response) => this.handleResponse(response);
    callback.__nativeRangeSource = this;
    globalObject[NATIVE_RESPONSE_CALLBACK] = callback;
  }

  getKey() {
    return this.key;
  }

  getBytes(offset, length, signal, requestedEtag) {
    if (!Number.isSafeInteger(offset) || offset < 0) {
      return Promise.reject(new RangeError("PMTiles offset must be a non-negative integer"));
    }
    if (!Number.isSafeInteger(length) || length <= 0) {
      return Promise.reject(new RangeError("PMTiles length must be a positive integer"));
    }
    if (requestedEtag && this.etag && requestedEtag !== this.etag) {
      return Promise.reject(new Error("Native PMTiles ETag changed during a read"));
    }
    if (signal?.aborted) return Promise.reject(abortError());

    const requestId = `${this.sessionId}:${this.key}:${this.nextRequestId}`;
    this.nextRequestId += 1;
    return new Promise((resolve, reject) => {
      const abort = () => {
        this.pending.delete(requestId);
        reject(abortError());
      };
      signal?.addEventListener("abort", abort, {once: true});
      this.pending.set(requestId, {resolve, reject, length, signal, abort});
      try {
        this.handler.postMessage({
          type: "readRange",
          requestId,
          path: this.path,
          offset,
          length,
        });
      } catch (error) {
        this.pending.delete(requestId);
        signal?.removeEventListener("abort", abort);
        reject(error);
      }
    });
  }

  handleResponse(response) {
    const request = this.pending.get(response?.requestId);
    if (!request) return;
    this.pending.delete(response.requestId);
    request.signal?.removeEventListener("abort", request.abort);
    if (response.error) {
      request.reject(new Error(response.error));
      return;
    }
    try {
      const data = decodeBase64(response.data, this.globalObject);
      if (data.byteLength !== request.length) {
        throw new Error(
          `Native PMTiles range returned ${data.byteLength} bytes; expected ${request.length}`,
        );
      }
      request.resolve({data, etag: this.etag});
    } catch (error) {
      request.reject(error);
    }
  }
}

export class RuntimeEnvironment {
  constructor({
    locationHref = globalThis.location?.href,
    fetchImpl = globalThis.fetch?.bind(globalThis),
    nativeHandler = globalThis.webkit?.messageHandlers?.packBridge,
    globalObject = globalThis,
  } = {}) {
    if (!locationHref) throw new Error("RuntimeEnvironment requires a base URL");
    if (!fetchImpl) throw new Error("RuntimeEnvironment requires fetch");
    this.locationHref = locationHref;
    this.fetchImpl = fetchImpl;
    this.nativeHandler = nativeHandler;
    this.globalObject = globalObject;
    this.kind = nativeHandler ? "ios-native" : "localhost";
  }

  resolve(path) {
    return new URL(path, this.locationHref).href;
  }

  async loadJson(path) {
    const response = await this.fetchImpl(this.resolve(path));
    if (!response.ok) throw new Error(`${path} returned HTTP ${response.status}`);
    return response.json();
  }

  configureBasemap(protocol, pmtilesLibrary, {etag, path = BASEMAP_PATH} = {}) {
    const basemapPath = normalizedRootPath(path);
    if (!this.nativeHandler) {
      return `pmtiles://${this.resolve(basemapPath)}`;
    }
    const source = new NativeRangeSource({
      handler: this.nativeHandler,
      path: basemapPath,
      etag,
      globalObject: this.globalObject,
    });
    protocol.add(new pmtilesLibrary.PMTiles(source));
    return `pmtiles://${source.getKey()}`;
  }

  readyLabel(routeCount) {
    return this.kind === "ios-native"
      ? `${routeCount} routes · verified on device`
      : `${routeCount} routes · stored locally`;
  }

  runtimeErrorMessage() {
    return this.kind === "ios-native"
      ? "Close and reopen the app. If the problem persists, reinstall the verified pack."
      : "Restart the local server and reload this page.";
  }
}

export function createRuntimeEnvironment(options) {
  return new RuntimeEnvironment(options);
}
