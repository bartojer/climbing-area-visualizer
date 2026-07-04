const FULL_CIRCLE = Math.PI * 2;

export function compactCount(count) {
  if (!Number.isInteger(count) || count < 0) {
    throw new TypeError("Count must be a non-negative integer");
  }
  if (count < 1_000) return String(count);
  if (count < 10_000) return `${(count / 1_000).toFixed(1).replace(/\.0$/, "")}k`;
  if (count < 1_000_000) return `${Math.round(count / 1_000)}k`;
  return `${(count / 1_000_000).toFixed(1).replace(/\.0$/, "")}m`;
}

export function chartGeometry(chart, registry) {
  const counts = chart.counts;
  const difficulties = registry.matrix_order.difficulties;
  const types = registry.matrix_order.types;
  if (!Array.isArray(counts) || counts.length !== difficulties.length * types.length) {
    throw new Error("Chart counts do not match the declared matrix order");
  }
  if (counts.some((count) => !Number.isInteger(count) || count < 0)) {
    throw new Error("Chart counts must be non-negative integers");
  }
  const total = counts.reduce((sum, count) => sum + count, 0);
  if (total <= 0 || total !== chart.total) {
    throw new Error("Chart total is invalid");
  }

  let angle = -Math.PI / 2;
  const sectors = [];
  difficulties.forEach((difficulty, difficultyIndex) => {
    const offset = difficultyIndex * types.length;
    const difficultyCount = counts
      .slice(offset, offset + types.length)
      .reduce((sum, count) => sum + count, 0);
    if (difficultyCount === 0) return;
    const difficultyEnd = angle + FULL_CIRCLE * difficultyCount / total;
    sectors.push({
      ring: "difficulty",
      key: difficulty,
      count: difficultyCount,
      start: angle,
      end: difficultyEnd,
      color: registry.palette.difficulties[difficulty],
    });

    let typeAngle = angle;
    types.forEach((type, typeIndex) => {
      const count = counts[offset + typeIndex];
      if (count === 0) return;
      const typeEnd = typeAngle + FULL_CIRCLE * count / total;
      sectors.push({
        ring: "type",
        key: type,
        difficulty,
        count,
        start: typeAngle,
        end: typeEnd,
        color: registry.palette.types[type],
      });
      typeAngle = typeEnd;
    });
    angle = difficultyEnd;
  });
  return {total, sectors};
}

function drawAnnularSector(context, center, innerRadius, outerRadius, sector) {
  context.beginPath();
  context.arc(center, center, outerRadius, sector.start, sector.end, false);
  context.arc(center, center, innerRadius, sector.end, sector.start, true);
  context.closePath();
  context.fillStyle = sector.color;
  context.fill();
  context.stroke();
}

export function renderChartImage(chart, registry) {
  const size = registry.pixel_size;
  const geometry = chartGeometry(chart, registry);
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d", {willReadFrequently: true});
  if (!context) throw new Error("Canvas 2D is unavailable");

  const center = size / 2;
  const outerRadius = size * 0.485;
  const outerInner = size * 0.365;
  const innerOuter = size * 0.345;
  const innerInner = size * 0.205;
  const stroke = Math.max(0.7, size / 80);

  context.beginPath();
  context.arc(center, center, outerRadius, 0, FULL_CIRCLE);
  context.fillStyle = "rgba(255, 255, 255, 0.94)";
  context.fill();
  context.strokeStyle = "#fff";
  context.lineWidth = stroke;
  context.lineJoin = "round";

  geometry.sectors
    .filter((sector) => sector.ring === "difficulty")
    .forEach((sector) => drawAnnularSector(
      context, center, innerInner, innerOuter, sector,
    ));
  geometry.sectors
    .filter((sector) => sector.ring === "type")
    .forEach((sector) => drawAnnularSector(
      context, center, outerInner, outerRadius, sector,
    ));

  context.beginPath();
  context.arc(center, center, innerInner - stroke, 0, FULL_CIRCLE);
  context.fillStyle = "#fffdf7";
  context.fill();

  const label = compactCount(geometry.total);
  const fontSize = size * (label.length <= 3 ? 0.24 : 0.19);
  context.fillStyle = "#17231f";
  context.font = `700 ${fontSize}px "Trebuchet MS", "Segoe UI", sans-serif`;
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillText(label, center, center + fontSize * 0.04);

  return {
    width: size,
    height: size,
    data: context.getImageData(0, 0, size, size).data,
  };
}
