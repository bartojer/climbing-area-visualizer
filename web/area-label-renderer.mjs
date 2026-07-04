const LABEL_PREFIX = "area-label:";
const MAX_LABEL_CHARACTERS = 160;
const MAX_LABEL_WIDTH = 220;

export function areaLabelImageId(featureId) {
  if (typeof featureId !== "string" || featureId.length === 0) {
    throw new TypeError("Area label feature ID must be a non-empty string");
  }
  return `${LABEL_PREFIX}${featureId}`;
}

export function collectAreaLabels(collections) {
  const labels = new Map();
  for (const collection of collections) {
    for (const feature of collection.features) {
      const properties = feature.properties;
      if (properties?.kind !== "area") continue;
      if (typeof properties.name !== "string" || properties.name.length === 0) {
        throw new Error(`Area ${properties?.feature_id || "<unknown>"} has no name`);
      }
      const imageId = areaLabelImageId(properties.feature_id);
      const prior = labels.get(imageId);
      if (prior !== undefined && prior !== properties.name) {
        throw new Error(`Area label changes while retaining ID: ${properties.feature_id}`);
      }
      labels.set(imageId, properties.name);
    }
  }
  return labels;
}

export function fitLabelText(name, maxWidth, measureText) {
  if (typeof name !== "string" || name.length === 0) {
    throw new TypeError("Area label name must be a non-empty string");
  }
  if (!Number.isFinite(maxWidth) || maxWidth <= 0) {
    throw new TypeError("Area label width must be positive");
  }
  if (typeof measureText !== "function") {
    throw new TypeError("Area label measurement must be a function");
  }

  const characterBounded = name.length > MAX_LABEL_CHARACTERS
    ? `${name.slice(0, MAX_LABEL_CHARACTERS - 1).trimEnd()}…`
    : name;
  if (measureText(characterBounded) <= maxWidth) return characterBounded;

  let low = 0;
  let high = Math.min(name.length, MAX_LABEL_CHARACTERS - 1);
  let fitted = "…";
  while (low <= high) {
    const middle = Math.floor((low + high) / 2);
    const candidate = `${name.slice(0, middle).trimEnd()}…`;
    if (measureText(candidate) <= maxWidth) {
      fitted = candidate;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }
  return fitted;
}

export function renderAreaLabelImage(name, pixelRatio = 2) {
  if (typeof name !== "string" || name.length === 0) {
    throw new TypeError("Area label name must be a non-empty string");
  }
  if (!Number.isFinite(pixelRatio) || pixelRatio <= 0 || pixelRatio > 4) {
    throw new TypeError("Area label pixel ratio must be greater than 0 and at most 4");
  }
  const fontSize = 12 * pixelRatio;
  const horizontalPadding = 6 * pixelRatio;
  const verticalPadding = 4 * pixelRatio;
  const maxTextWidth = MAX_LABEL_WIDTH * pixelRatio;
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", {willReadFrequently: true});
  if (!context) throw new Error("Canvas 2D is unavailable");

  context.font = `700 ${fontSize}px "Trebuchet MS", "Segoe UI", sans-serif`;
  const displayName = fitLabelText(
    name,
    maxTextWidth,
    (text) => context.measureText(text).width,
  );
  canvas.width = Math.ceil(context.measureText(displayName).width + horizontalPadding * 2);
  canvas.height = fontSize + verticalPadding * 2;

  const drawContext = canvas.getContext("2d", {willReadFrequently: true});
  if (!drawContext) throw new Error("Canvas 2D is unavailable");
  drawContext.fillStyle = "rgba(255, 253, 247, 0.9)";
  drawContext.strokeStyle = "rgba(23, 35, 31, 0.22)";
  drawContext.lineWidth = pixelRatio;
  drawContext.beginPath();
  drawContext.roundRect(
    pixelRatio / 2,
    pixelRatio / 2,
    canvas.width - pixelRatio,
    canvas.height - pixelRatio,
    5 * pixelRatio,
  );
  drawContext.fill();
  drawContext.stroke();
  drawContext.fillStyle = "#17231f";
  drawContext.font = `700 ${fontSize}px "Trebuchet MS", "Segoe UI", sans-serif`;
  drawContext.textAlign = "center";
  drawContext.textBaseline = "middle";
  drawContext.fillText(displayName, canvas.width / 2, canvas.height / 2);

  return {
    width: canvas.width,
    height: canvas.height,
    data: drawContext.getImageData(0, 0, canvas.width, canvas.height).data,
  };
}
