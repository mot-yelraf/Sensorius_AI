(() => {
function makeSmoothSkyYMapper(yBase, topY, bottomY, maxElev, minElev){
  const rawTop = Number(topY);
  const rawBottom = Number(bottomY);
  const top = Number.isFinite(rawTop) ? Math.min(yBase - 1, rawTop) : yBase - 1;
  const bottom = Number.isFinite(rawBottom) ? Math.max(yBase + 1, rawBottom) : yBase + 1;
  const abovePx = Math.max(1, yBase - top);
  const belowPx = Math.max(1, bottom - yBase);
  const maxE = Math.max(1, Math.abs(Number(maxElev) || 1));
  const minE = Math.max(1, Math.abs(Number(minElev) || 1));
  const posScale = abovePx / maxE;
  const negScale = belowPx / minE;
  const bandLimit = Math.max(1, Math.min(maxE, minE));
  const band = Math.max(0.5, Math.min(bandLimit, 12, Math.max(5, bandLimit * 0.35)));
  const hermite = (t, y0, m0, y1, m1, span) => {
    const tt = Math.max(0, Math.min(1, t));
    const t2 = tt * tt;
    const t3 = t2 * tt;
    return ((2 * t3 - 3 * t2 + 1) * y0) + ((t3 - 2 * t2 + tt) * span * m0) + ((-2 * t3 + 3 * t2) * y1) + ((t3 - t2) * span * m1);
  };
  const midSlope = -((posScale + negScale) / 2);
  return (e) => {
    const elev = Number(e);
    if (!Number.isFinite(elev)) return yBase;
    if (elev >= band) return yBase - (Math.min(elev, maxE) * posScale);
    if (elev <= -band) return yBase - (Math.max(elev, -minE) * negScale);
    if (elev < 0) {
      const t = (elev + band) / band;
      return hermite(t, yBase + (band * negScale), -negScale, yBase, midSlope, band);
    }
    return hermite(elev / band, yBase, midSlope, yBase - (band * posScale), -posScale, band);
  };
}
function sunMoon29Label(day){
  const direct = String((day && day.label) || '').trim();
  if (direct) return direct;
  const raw = String((day && day.date) || '').trim();
  const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return raw || '--';
  const mons = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  return `${mons[Math.max(0, Math.min(11, parseInt(m[2], 10) - 1))]}${parseInt(m[3], 10)}`;
}

function drawMonth(c, meta, data, viewMode = 'local', moonSnapshots = new Map()){
  if (!c || !meta) return;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  const days = Array.isArray(data && data.position_29d) ? data.position_29d : [];
  const padL = 30, padR = 12, padT = 8, padB = 8;
  const graphW = Math.max(1, c.width - padL - padR);
  const contentH = Math.max(1, c.height - padT - padB);
  const graphH = Math.max(48, Math.round(contentH * 0.64));
  const labelY = padT + graphH + 7;
  const moonY = Math.min(c.height - padB - 7, labelY + 17);
  const yBase = padT + (graphH * 0.56);
  ctx.fillStyle = '#fff9d6';
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.fillStyle = '#dff1ff';
  ctx.fillRect(padL, padT, graphW, Math.max(1, yBase - padT));
  ctx.fillStyle = '#000000';
  ctx.fillRect(padL, yBase, graphW, Math.max(1, (padT + graphH) - yBase));
  ctx.strokeStyle = '#8fa4b3';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(padL, yBase);
  ctx.lineTo(c.width - padR, yBase);
  ctx.stroke();
  const fromSeries = (items, dayIdx) => {
    if (!Array.isArray(items)) return [];
    return items.map((p) => {
      const minuteRaw = Array.isArray(p) ? p[0] : (p && p.m);
      const elevRaw = Array.isArray(p) ? p[1] : (p && p.e);
      const minute = Number(minuteRaw);
      const elev = Number(elevRaw);
      if (!Number.isFinite(minute) || !Number.isFinite(elev)) return null;
      return { x: (dayIdx * 1440) + Math.max(0, Math.min(1440, minute)), e: elev };
    }).filter(Boolean);
  };
  const sunPoints = [];
  const moonPoints = [];
  days.forEach((day, dayIdx) => {
    sunPoints.push(...fromSeries(day && day.sun, dayIdx));
    moonPoints.push(...fromSeries(day && day.moon, dayIdx));
  });
  const allElevs = sunPoints.concat(moonPoints).map((p) => p.e).filter((v) => Number.isFinite(v));
  if (!days.length || !allElevs.length) {
    meta.textContent = '29 day position data unavailable';
    return;
  }
  const totalMin = Math.max(1440, days.length * 1440);
  const maxElev = Math.max(20, ...allElevs.filter((v) => v > 0));
  const minElev = Math.min(-18, ...allElevs.filter((v) => v < 0));
  const xForMin = (m) => padL + ((Math.max(0, Math.min(totalMin, m)) / totalMin) * graphW);
  const yForElev = makeSmoothSkyYMapper(yBase, padT + 2, padT + graphH - 2, maxElev, minElev);
  const drawTinyMoonPhase = (day, cx, cy) => {
    if (!day) return;
    const snapshot = moonSnapshots.get(day.date);
    const rawPhase = Number(day.moon_phase_value);
    if (!snapshot && (day.moon_phase_value == null || !Number.isFinite(rawPhase))) return;
    const phase = ((rawPhase % 28) + 28) % 28;
    const moonPhaseCardSize = 88;
    const r = (moonPhaseCardSize * 0.15) / 2;
    const size = Math.max(12, Math.ceil((r * 2) + 4));
    const x = size / 2;
    const y = size / 2;
    const lat = Number(data && data.lat);
    const localFallback = Number.isFinite(lat) && lat < 0 ? -60 : 60;
    const referenceFallback = phase > 14 ? 180 : 0;
    const orientation = snapshot ?? {
      bright_limb_angle: 90 + (day.moon_visible_angle ?? (referenceFallback + localFallback)),
      reference_bright_limb_angle: 90 + (day.moon_reference_angle ?? referenceFallback),
    };
    const illumination = snapshot
      ? snapshot.illumination / 100
      : (1 - Math.cos(2 * Math.PI * phase / 28)) / 2;
    const light = window.CaelusMoon?.moonLightVector(illumination, orientation, viewMode);
    if (!light) return;
    const phaseCanvas = document.createElement('canvas');
    phaseCanvas.width = size;
    phaseCanvas.height = size;
    const phaseCtx = phaseCanvas.getContext('2d');
    const image = phaseCtx.createImageData(size, size);
    const pix = image.data;
    for (let py = 0; py < size; py++) {
      for (let px = 0; px < size; px++) {
        const dx = (px + 0.5 - x) / r;
        const dy = (y - py - 0.5) / r;
        const rr = dx * dx + dy * dy;
        const off = (py * size + px) * 4;
        if (rr > 1) { pix[off + 3] = 0; continue; }
        const dz = Math.sqrt(Math.max(0, 1 - rr));
        const dot = dx * light.x + dy * light.y + dz * light.z;
        const edge = Math.max(-1, Math.min(1, dot / 0.06));
        const blend = (edge + 1) * 0.5;
        const litMix = Math.pow(blend, 0.82);
        const rim = Math.pow(Math.max(0, dz), 0.65);
        const darkR = 74, darkG = 78, darkB = 86;
        const litR = 244, litG = 242, litB = 234;
        pix[off + 0] = Math.round(Math.max(0, Math.min(255, darkR + ((litR - darkR) * litMix) + (rim * 8))));
        pix[off + 1] = Math.round(Math.max(0, Math.min(255, darkG + ((litG - darkG) * litMix) + (rim * 7))));
        pix[off + 2] = Math.round(Math.max(0, Math.min(255, darkB + ((litB - darkB) * litMix) + (rim * 5))));
        pix[off + 3] = 255;
      }
    }
    phaseCtx.putImageData(image, 0, 0);
    ctx.drawImage(phaseCanvas, cx - x, cy - y);
    ctx.strokeStyle = '#58524a';
    ctx.lineWidth = 0.75;
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.stroke();
  };
  ctx.save();
  ctx.strokeStyle = 'rgba(39, 49, 58, 0.22)';
  ctx.fillStyle = '#27313a';
  ctx.font = '9px system-ui, -apple-system, BlinkMacSystemFont, sans-serif';
  ctx.textBaseline = 'top';
  for (let i = 0; i <= days.length; i++) {
    const x = xForMin(i * 1440);
    ctx.beginPath();
    ctx.moveTo(x, padT);
    ctx.lineTo(x, c.height - padB);
    ctx.stroke();
    if (i < days.length) {
      ctx.textAlign = 'center';
      ctx.fillText(sunMoon29Label(days[i]), xForMin(i * 1440 + 720), labelY);
    }
  }
  ctx.restore();
  days.forEach((day, dayIdx) => {
    drawTinyMoonPhase(day, xForMin((dayIdx * 1440) + 720), moonY);
  });
  const drawPath = (pts, color, width) => {
    if (!Array.isArray(pts) || pts.length < 2) return;
    const sorted = pts.slice().sort((a, b) => a.x - b.x);
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    const xy = sorted.map((p) => ({x: xForMin(p.x), y: yForElev(p.e)})).filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y));
    if (xy.length < 2) { ctx.restore(); return; }
    ctx.moveTo(xy[0].x, xy[0].y);
    for (let i = 1; i < xy.length - 1; i++) {
      const p = xy[i];
      const next = xy[i + 1];
      const midX = (p.x + next.x) / 2;
      const midY = (p.y + next.y) / 2;
      ctx.quadraticCurveTo(p.x, p.y, midX, midY);
    }
    const last = xy[xy.length - 1];
    const prev = xy[xy.length - 2];
    ctx.quadraticCurveTo(prev.x, prev.y, last.x, last.y);
    ctx.stroke();
    ctx.restore();
  };
  drawPath(sunPoints, '#f3d34a', 1.55);
  drawPath(moonPoints, '#69bdf2', 1.35);
  ctx.save();
  ctx.font = '10px system-ui, -apple-system, BlinkMacSystemFont, sans-serif';
  ctx.textBaseline = 'top';
  ctx.textAlign = 'right';
  ctx.fillStyle = '#8d7115';
  ctx.fillText('Sun', c.width - padR - 42, padT + 4);
  ctx.fillStyle = '#2e78a9';
  ctx.fillText('Moon', c.width - padR - 4, padT + 4);
  ctx.restore();
  const firstLabel = sunMoon29Label(days[0]);
  const lastLabel = sunMoon29Label(days[days.length - 1]);
  meta.textContent = `${firstLabel} - ${lastLabel}`;
}


const dayPadding = 7;

function dayMinute(value){
  const time = /^(\d{1,2}):(\d{2})$/.exec(value || '');
  if (!time) return null;
  const hour = Number(time[1]);
  const minute = Number(time[2]);
  return hour < 24 && minute < 60 ? hour * 60 + minute : null;
}

function dayX(canvas, minute){
  return dayPadding + (canvas.width - dayPadding * 2) * minute / 1440;
}

function drawDay(canvas, data, now = new Date()){
  const ctx = canvas.getContext('2d');
  const { width, height } = canvas;
  ctx.clearRect(0, 0, width, height);
  if (!data?.ok) return;

  const series = (points, events) => {
    const samples = (points || []).filter(point => Number.isFinite(point.m) && Number.isFinite(point.e));
    if (samples.length < 2) return [];
    const crossings = [...new Set(events.map(dayMinute).filter(minute => minute != null))];
    return [
      ...samples.filter(point => crossings.every(minute => Math.abs(point.m - minute) > 10)),
      ...crossings.map(m => ({ m, e: 0 })),
    ].sort((a, b) => a.m - b.m);
  };
  const sun = series(data.sun_points, [data.sunrise, data.sunset]);
  const moon = series(data.moon_points, [data.moon_rise_today, data.moon_set_today]);
  const elevations = [...sun, ...moon].map(point => point.e);
  if (!elevations.length) return;

  const horizon = Math.round(height * 0.53);
  const scale = Math.min(
    (horizon - dayPadding) / Math.max(20, ...elevations),
    (height - horizon - dayPadding) / Math.max(18, ...elevations.map(value => -value)),
  );
  const x = (minute) => dayX(canvas, minute);
  const y = (elevation) => horizon - elevation * scale;
  ctx.fillStyle = '#dff1ff';
  ctx.fillRect(0, 0, width, horizon);
  ctx.fillStyle = '#080f1c';
  ctx.fillRect(0, horizon, width, height - horizon);
  ctx.fillStyle = '#8195a8';
  ctx.fillRect(0, horizon, width, 1);

  const clock = new Intl.DateTimeFormat('en-GB', {
    timeZone: data.tz || 'UTC', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).format(now);
  const minute = dayMinute(clock);
  for (const [points, color, events] of [
    [sun, '#f3c442', [data.sunrise, data.sun_noon, data.sunset]],
    [moon, '#69bdf2', [data.moon_rise_today, data.moon_set_today]],
  ]) {
    if (points.length < 2) continue;
    const secants = points.slice(1).map((point, i) => (point.e - points[i].e) / (point.m - points[i].m));
    const slopes = points.map((_point, i) => {
      const left = secants[i - 1] ?? secants[i];
      const right = secants[i] ?? left;
      return left * right > 0 ? 2 * left * right / (left + right) : 0;
    });
    ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(x(points[0].m), y(points[0].e));
    let markerY;
    for (let i = 1; i < points.length; i++) {
      const before = points[i - 1];
      const after = points[i];
      const third = (after.m - before.m) / 3;
      const first = before.e + third * slopes[i - 1];
      const second = after.e - third * slopes[i];
      ctx.bezierCurveTo(x(before.m + third), y(first), x(after.m - third), y(second), x(after.m), y(after.e));
      if (minute != null && minute >= before.m && minute <= after.m) {
        const t = (minute - before.m) / (after.m - before.m);
        const u = 1 - t;
        markerY = y(u ** 3 * before.e + 3 * u ** 2 * t * first + 3 * u * t ** 2 * second + t ** 3 * after.e);
      }
    }
    ctx.strokeStyle = '#263b54';
    ctx.lineWidth = 4;
    ctx.stroke();
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.25;
    ctx.stroke();
    ctx.fillStyle = color;
    if (markerY != null) {
      ctx.beginPath();
      ctx.arc(x(minute), markerY, 4, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#263b54';
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    for (const event of events.map(dayMinute).filter(value => value != null)) {
      const tickY = points === sun ? 0 : height - 5;
      ctx.fillStyle = points === sun ? '#8d7115' : color;
      ctx.fillRect(x(event) - 1, tickY, 2, 5);
    }
  }
}

window.SensoriusSkyPositions = { dayMinute, dayX, drawDay, drawMonth };
})();
