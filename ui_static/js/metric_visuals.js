export function convertMetricValue(value, config = {}, rate = false) {
  if (value == null || value === '') return null;
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return null;
  const factor = Number(config.display_factor ?? 1);
  const offset = rate ? 0 : Number(config.display_offset ?? 0);
  return numeric * (Number.isFinite(factor) ? factor : 1) + (Number.isFinite(offset) ? offset : 0);
}

export const gaugeZonesBackgroundMicro = {
  id: 'gaugeZonesBackgroundMicro',
  beforeDraw(chart){
    const { ctx, chartArea, scales, options } = chart;
    const zones = options?.plugins?.micrographZones;
    if (!Array.isArray(zones) || !zones.length) return;
    const y = scales?.y || Object.values(scales).find(s => s.type==='linear');
    if (!y || !chartArea) return;
    const topBound = Math.min(chartArea.top, chartArea.bottom);
    const bottomBound = Math.max(chartArea.top, chartArea.bottom);
    ctx.save();
    zones.forEach(z => {
      if (!z) return;
      const zMin = Number(z.min);
      const zMax = Number(z.max);
      const color = z.color || z.strokeStyle;
      if (!Number.isFinite(zMin) || !Number.isFinite(zMax) || !color) return;
      const rawTop = y.getPixelForValue(zMax);
      const rawBottom = y.getPixelForValue(zMin);
      const yTop = Math.max(topBound, Math.min(bottomBound, Math.min(rawTop, rawBottom)));
      const yBottom = Math.max(topBound, Math.min(bottomBound, Math.max(rawTop, rawBottom)));
      if (yBottom <= yTop) return;
      ctx.fillStyle = color;
      ctx.fillRect(chartArea.left, yTop, chartArea.right - chartArea.left, yBottom - yTop);
    });
    ctx.restore();
  }
};

export function renderWindRose(canvas, directionSeries, speedSeries, rangeLabel, speedConfig = {}, chartMap = new Map()) {
  if (!canvas || !directionSeries || !speedSeries) return false;
  const directionTs = Array.isArray(directionSeries.ts) ? directionSeries.ts : [];
  const directions = Array.isArray(directionSeries.vals) ? directionSeries.vals : [];
  const speedTs = Array.isArray(speedSeries.ts) ? speedSeries.ts : [];
  const speeds = Array.isArray(speedSeries.vals) ? speedSeries.vals : [];
  const speedByTimestamp = new Map();
  speedTs.forEach((ts, index) => {
    const speed = Number(speeds[index]);
    if (Number.isFinite(speed)) speedByTimestamp.set(String(ts), speed);
  });
  const speedBands = [
    { maxKmh: 5, color: '#197447' },
    { maxKmh: 10, color: '#4b963b' },
    { maxKmh: 15, color: '#87a52b' },
    { maxKmh: 20, color: '#c2a022' },
    { maxKmh: 30, color: '#db791d' },
    { maxKmh: 40, color: '#cc482c' },
    { maxKmh: Infinity, color: '#992438' },
  ];
  const kmhPerMph = 1.609344;
  const speedUnit = String(speedConfig.unit || speedConfig.source_unit || 'mph').trim();
  const displayBandLimit = kmh => speedUnit === 'km/h' ? kmh : Math.round(kmh / kmhPerMph);
  const directionNames = ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSW','SW','WSW','W','WNW','NW','NNW'];
  const bins = directionNames.map(() => speedBands.map(() => 0));
  let sampleCount = 0;
  let speedTotal = 0;
  directions.forEach((rawDirection, index) => {
    const direction = Number(rawDirection);
    let rawSpeed = speedByTimestamp.get(String(directionTs[index]));
    if (!Number.isFinite(rawSpeed) && directions.length === speeds.length) rawSpeed = Number(speeds[index]);
    const speed = convertMetricValue(rawSpeed, speedConfig);
    if (!Number.isFinite(direction) || !Number.isFinite(speed) || speed < 0) return;
    const normalized = ((direction % 360) + 360) % 360;
    const directionIndex = Math.floor((normalized + 11.25) / 22.5) % 16;
    const speedKmh = rawSpeed * kmhPerMph;
    const speedIndex = speedBands.findIndex(band => speedKmh < band.maxKmh);
    if (speedIndex < 0) return;
    bins[directionIndex][speedIndex] += 1;
    sampleCount += 1;
    speedTotal += speed;
  });
  if (!sampleCount) return false;
  const oldChart = chartMap.get(canvas);
  if (oldChart && typeof oldChart.destroy === 'function') oldChart.destroy();
  chartMap.delete(canvas);
  const ctx = canvas.getContext('2d');
  const width = Number(canvas.width) || 260;
  const height = Number(canvas.height) || 205;
  ctx.clearRect(0, 0, width, height);
  const style = window.getComputedStyle ? window.getComputedStyle(canvas) : null;
  const textColor = (style && style.color) || '#f2f6fb';
  const centerX = width / 2;
  const legendHeight = 44;
  const centerY = (height - legendHeight) / 2 + 2;
  const radius = Math.max(34, Math.min(width / 2 - 25, (height - legendHeight) / 2 - 16));
  const innerRadius = Math.max(13, radius * 0.23);
  const directionTotals = bins.map(parts => parts.reduce((sum, count) => sum + count, 0));
  const maxDirectionCount = Math.max(1, ...directionTotals);
  const peakFrequency = maxDirectionCount * 100 / sampleCount;
  const formatPercent = percent => percent.toFixed(1).replace(/\.0$/, '');
  const ringFractions = [0.25, 0.5, 0.75, 1];
  const ringRadius = fraction => innerRadius + (radius - innerRadius) * fraction;
  const bearingAngle = index => index * (Math.PI * 2 / 16) - Math.PI / 2;
  const compassPoints = directionNames.filter((_, index) => index % 2 === 0);
  ctx.save();
  ctx.strokeStyle = textColor;
  ctx.globalAlpha = 0.24;
  ctx.lineWidth = 1;
  ringFractions.forEach(fraction => {
    ctx.beginPath();
    ctx.arc(centerX, centerY, ringRadius(fraction), 0, Math.PI * 2);
    ctx.stroke();
  });
  compassPoints.forEach((_, index) => {
    const angle = bearingAngle(index * 2);
    const x = Math.cos(angle);
    const y = Math.sin(angle);
    ctx.beginPath();
    ctx.moveTo(centerX + innerRadius * x, centerY + innerRadius * y);
    ctx.lineTo(centerX + radius * x, centerY + radius * y);
    ctx.stroke();
  });
  ctx.globalAlpha = 1;
  const sectorHalfWidth = (Math.PI * 2 / 16) * 0.39;
  bins.forEach((parts, directionIndex) => {
    const centerAngle = bearingAngle(directionIndex);
    let cumulative = 0;
    parts.forEach((count, speedIndex) => {
      if (!count) return;
      const previous = cumulative;
      cumulative += count;
      const inner = innerRadius + (radius - innerRadius) * previous / maxDirectionCount;
      const outer = innerRadius + (radius - innerRadius) * cumulative / maxDirectionCount;
      const startAngle = centerAngle - sectorHalfWidth;
      const endAngle = centerAngle + sectorHalfWidth;
      ctx.beginPath();
      ctx.arc(centerX, centerY, outer, startAngle, endAngle);
      ctx.arc(centerX, centerY, inner, endAngle, startAngle, true);
      ctx.closePath();
      ctx.fillStyle = speedBands[speedIndex].color;
      ctx.fill();
    });
  });
  ctx.fillStyle = textColor;
  ctx.font = '600 11px system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  compassPoints.forEach((name, index) => {
    const angle = bearingAngle(index * 2);
    ctx.fillText(name, centerX + (radius + 11) * Math.cos(angle), centerY + (radius + 11) * Math.sin(angle));
  });
  ctx.font = '600 8px system-ui, sans-serif';
  ctx.strokeStyle = 'rgba(255,255,255,0.9)';
  ctx.lineWidth = 2.5;
  ctx.lineJoin = 'round';
  ctx.fillStyle = '#17232b';
  const frequencyLabelAngle = bearingAngle(1);
  ringFractions.forEach(fraction => {
    const distance = ringRadius(fraction);
    const x = centerX + distance * Math.cos(frequencyLabelAngle);
    const y = centerY + distance * Math.sin(frequencyLabelAngle);
    const label = `${formatPercent(peakFrequency * fraction)}%`;
    ctx.strokeText(label, x, y);
    ctx.fillText(label, x, y);
  });
  ctx.textBaseline = 'alphabetic';
  const dominantIndex = directionTotals.indexOf(maxDirectionCount);
  const dominantPercent = formatPercent(peakFrequency);
  ctx.beginPath();
  ctx.arc(centerX, centerY, innerRadius - 1, 0, Math.PI * 2);
  ctx.fillStyle = 'rgba(15,23,36,0.92)';
  ctx.fill();
  ctx.fillStyle = '#f2f6fb';
  ctx.font = '600 10px system-ui, sans-serif';
  ctx.fillText(directionNames[dominantIndex], centerX, centerY - 1);
  ctx.font = '9px system-ui, sans-serif';
  ctx.fillText(`${dominantPercent}%`, centerX, centerY + 9);
  const legendBottom = height - 10;
  const legendColumnWidth = Math.min(90, (width - 12) / 4);
  ctx.font = '9px system-ui, sans-serif';
  ctx.textAlign = 'left';
  speedBands.forEach((band, index) => {
    const min = displayBandLimit(speedBands[index - 1]?.maxKmh ?? 0);
    const label = Number.isFinite(band.maxKmh) ? `${min}-${displayBandLimit(band.maxKmh)}` : `${min}+`;
    const y = legendBottom - (index % 2 === 0 ? 14 : 0);
    const itemCenter = centerX + (index - 3) * legendColumnWidth / 2;
    const x = itemCenter - (12 + ctx.measureText(label).width) / 2;
    ctx.fillStyle = band.color;
    ctx.fillRect(x, y - 8, 9, 9);
    ctx.fillStyle = textColor;
    ctx.fillText(label, x + 12, y);
  });
  ctx.textAlign = 'right';
  ctx.fillText(speedUnit, width - 4, legendBottom);
  ctx.restore();
  const averageSpeed = speedTotal / sampleCount;
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', `${rangeLabel} wind rose. Rings show percentage of readings. Dominant direction ${directionNames[dominantIndex]} at ${dominantPercent} percent. Average wind speed ${averageSpeed.toFixed(1)} ${speedUnit}.`);
  canvas.title = `${rangeLabel} wind rose — ${sampleCount} samples — dominant ${directionNames[dominantIndex]} ${dominantPercent}% — average ${averageSpeed.toFixed(1)} ${speedUnit}`;
  return true;
}
