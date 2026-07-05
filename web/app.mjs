import {renderChartImage} from "./chart-renderer.mjs";
import {
  collectAreaLabels,
  renderAreaLabelImage,
} from "./area-label-renderer.mjs";
import {
  BUILD_ROOT,
  createRuntimeEnvironment,
} from "./runtime-environment.mjs";

const CENTER = [-114.388529, 42.596364];

const status = document.querySelector("#status");
const errorPanel = document.querySelector("#error");
const errorTitle = document.querySelector("#error-title");
const errorMessage = document.querySelector("#error-message");

function basemapStyle(basemapUrl) {
  return {
    version: 8,
    sources: {
      basemap: {
        type: "vector",
        url: basemapUrl,
        attribution: "© OpenStreetMap contributors",
      },
    },
    layers: [
      {id: "background", type: "background", paint: {"background-color": "#e8e2d3"}},
      {id: "earth", type: "fill", source: "basemap", "source-layer": "earth", paint: {"fill-color": "#e8e2d3"}},
      {id: "landcover", type: "fill", source: "basemap", "source-layer": "landcover", paint: {"fill-color": "#ced7b2", "fill-opacity": 0.55}},
      {id: "landuse", type: "fill", source: "basemap", "source-layer": "landuse", paint: {"fill-color": ["match", ["get", "kind"], "park", "#c7d6a5", "wood", "#bdcfab", "#ddd8c5"], "fill-opacity": 0.7}},
      {id: "water", type: "fill", source: "basemap", "source-layer": "water", paint: {"fill-color": "#83b9c5"}},
      {id: "buildings", type: "fill", source: "basemap", "source-layer": "buildings", minzoom: 13, paint: {"fill-color": "#c8bca8", "fill-outline-color": "#b2a58e"}},
      {id: "roads-casing", type: "line", source: "basemap", "source-layer": "roads", paint: {"line-color": "#b5aa96", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 1.4, 16, 4.5]}},
      {id: "roads", type: "line", source: "basemap", "source-layer": "roads", paint: {"line-color": "#f7f1e3", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 0.8, 16, 3]}},
      {id: "boundaries", type: "line", source: "basemap", "source-layer": "boundaries", paint: {"line-color": "#9c917d", "line-width": 1, "line-dasharray": [3, 2]}},
    ],
  };
}

async function start() {
  if (!window.maplibregl || !window.pmtiles) {
    throw new Error("Local MapLibre or PMTiles library is missing");
  }

  const environment = createRuntimeEnvironment();
  const manifest = await environment.loadJson(`${BUILD_ROOT}/manifest.json`);
  const registry = await environment.loadJson(`${BUILD_ROOT}/${manifest.chart_registry}`);
  const charts = new Map(registry.charts.map((chart) => [chart.icon_id, chart]));
  const zoomEntries = Object.entries(manifest.zoom_files);
  const zoomCollections = await Promise.all(
    zoomEntries.map(async ([zoom, path]) => [
      zoom,
      await environment.loadJson(`${BUILD_ROOT}/${path}`),
    ]),
  );
  const areaLabels = collectAreaLabels(zoomCollections.map(([, collection]) => collection));

  const protocol = new window.pmtiles.Protocol({metadata: true});
  window.maplibregl.addProtocol("pmtiles", protocol.tile);
  const packMetadata = window.__DIERKES_PACK_METADATA__;
  const basemapUrl = environment.configureBasemap(
    protocol,
    window.pmtiles,
    {
      etag: packMetadata?.basemapSha256,
      path: packMetadata?.basemapPath,
    },
  );
  const map = new window.maplibregl.Map({
    container: "map",
    style: basemapStyle(basemapUrl),
    center: CENTER,
    zoom: 13.2,
    minZoom: manifest.min_zoom,
    maxZoom: 18,
    maxBounds: [[-114.42, 42.577], [-114.36, 42.613]],
    attributionControl: false,
    fadeDuration: 0,
  });
  map.addControl(new window.maplibregl.NavigationControl({showCompass: false}), "top-right");
  map.addControl(new window.maplibregl.AttributionControl({compact: true}), "bottom-right");

  map.on("styleimagemissing", (event) => {
    const chart = charts.get(event.id);
    if (chart && !map.hasImage(event.id)) {
      map.addImage(event.id, renderChartImage(chart, registry), {
        pixelRatio: registry.pixel_ratio,
      });
      return;
    }
    const areaName = areaLabels.get(event.id);
    if (areaName && !map.hasImage(event.id)) {
      map.addImage(event.id, renderAreaLabelImage(areaName, registry.pixel_ratio), {
        pixelRatio: registry.pixel_ratio,
      });
    }
  });

  let mapLoaded = false;
  map.on("error", (event) => {
    const message = event.error?.message || "Unknown map error";
    errorTitle.textContent = mapLoaded
      ? "Local map data disconnected"
      : "Map could not start";
    errorMessage.textContent = mapLoaded
      ? environment.runtimeErrorMessage()
      : message;
    errorPanel.classList.toggle("runtime-error", mapLoaded);
    errorPanel.hidden = false;
  });

  map.on("load", () => {
    mapLoaded = true;
    zoomCollections.forEach(([zoomText, collection]) => {
      const zoom = Number(zoomText);
      const sourceId = `climbing-z${zoomText}`;
      map.addSource(sourceId, {type: "geojson", data: collection});
      map.addLayer({
        id: `${sourceId}-charts`,
        type: "symbol",
        source: sourceId,
        minzoom: zoom,
        maxzoom: zoom === manifest.max_zoom ? 18 : zoom + 1,
        layout: {
          "icon-image": ["get", "icon_id"],
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
          "icon-padding": 0,
        },
      });
      map.addLayer({
        id: `${sourceId}-area-labels`,
        type: "symbol",
        source: sourceId,
        minzoom: zoom,
        maxzoom: zoom === manifest.max_zoom ? 18 : zoom + 1,
        filter: ["==", ["get", "kind"], "area"],
        layout: {
          "icon-image": ["concat", "area-label:", ["get", "feature_id"]],
          "icon-anchor": "bottom",
          "icon-offset": [0, -30],
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
          "icon-padding": 0,
        },
      });
    });
    status.textContent = environment.readyLabel(manifest.included_route_count);
    status.classList.add("ready");
    window.__DIERKES_MAP_READY__ = true;
  });
}

start().catch((error) => {
  status.textContent = "Offline map unavailable";
  errorTitle.textContent = "Map could not start";
  errorMessage.textContent = error.message;
  errorPanel.classList.remove("runtime-error");
  errorPanel.hidden = false;
  console.error(error);
});
