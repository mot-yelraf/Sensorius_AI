import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

test.use({ hasTouch: true });

test('wind rose draws seven matching bands with four staggered above three', async ({ page }) => {
  await page.goto('/healthz');
  const roses = await page.evaluate(async () => {
    const { renderWindRose } = await import('/ui_static/js/metric_visuals.js');
    const ts = ['0', '1', '2', '3', '4', '5', '6'];
    const directions = {ts, vals: [0, 0, 0, 0, 0, 0, 90]};
    const speeds = {ts, vals: [0, 5, 10, 15, 20, 30, 40].map(kmh => kmh / 1.609344)};
    return [
      {width: 260, height: 205, config: {unit: 'km/h', display_factor: 1.609344}},
      {width: 500, height: 415, config: {unit: 'mph'}},
    ].map(({ width, height, config }) => {
      const canvas = document.createElement('canvas');
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext('2d');
      const labels = [];
      const percentages = [];
      const bearings = [];
      const centerFontSizes = [];
      const colors = [];
      const swatches = [];
      const fillText = ctx.fillText.bind(ctx);
      ctx.fillText = (label, x, y) => {
        if (/^\d+[+-]/.test(label)) labels.push({label, center: x - 6 + ctx.measureText(label).width / 2, y});
        if (label.endsWith('%')) percentages.push(label);
        if (/^[NSEW]{1,2}$/.test(label)) bearings.push(label);
        if (x === width / 2 && (label === 'N' || label.endsWith('%'))) {
          centerFontSizes.push(Number(ctx.font.match(/([\d.]+)px/)[1]));
        }
        fillText(label, x, y);
      };
      const fill = ctx.fill.bind(ctx);
      ctx.fill = () => { colors.push(ctx.fillStyle); fill(); };
      const fillRect = ctx.fillRect.bind(ctx);
      ctx.fillRect = (x, y, width, height) => {
        swatches.push(ctx.fillStyle);
        fillRect(x, y, width, height);
      };
      renderWindRose(canvas, directions, speeds, '24hr', config);
      return {labels, colors: colors.slice(0, -1), swatches, percentages, bearings, centerFontSizes};
    });
  });
  expect(roses[0].labels.map(({ label }) => label)).toEqual(['0-5', '5-10', '10-15', '15-20', '20-30', '30-40', '40+']);
  expect(roses[1].labels.map(({ label }) => label)).toEqual(['0-3', '3-6', '6-9', '9-12', '12-19', '19-25', '25+']);
  for (const { labels, colors, swatches, percentages, bearings, centerFontSizes } of roses) {
    expect(colors).toEqual(swatches);
    expect(new Set(swatches).size).toBe(7);
    expect(bearings).toEqual(['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW', 'N']);
    expect(percentages).toEqual(['85.7%']);
    expect(centerFontSizes.slice(-2)).toEqual([9.3, 8.37]);
    for (const [index, item] of labels.entries()) {
      expect(item.y).toBe(index % 2 === 0 ? labels[0].y : labels[1].y);
      if (index % 2 === 1) {
        expect(item.y).toBeGreaterThan(labels[0].y);
        expect(item.center).toBeCloseTo((labels[index - 1].center + labels[index + 1].center) / 2);
      }
    }
  }
});

test('Caelus places a newly reported metric in its saved position', async ({ page }) => {
  await page.route('https://cdn.jsdelivr.net/**', route => route.abort());
  await page.route('**/api/weather-forecast-app/current-readings', route => route.fulfill({status: 503, body: ''}));
  await page.goto('/weather-forecast?metrics=true');
  const cards = page.locator('#stationMetricGrid .metric-container');
  await expect(cards.first()).toHaveAttribute('data-metric', 'Temperature');
  const full = await page.locator('#caelus-metrics-config').evaluate(el => JSON.parse(el.textContent));
  const partial = {...full, station_metrics: full.station_metrics.slice(1)};
  await page.evaluate(detail => window.dispatchEvent(new CustomEvent('caelus-readings', {detail})), partial);
  await expect(cards.first()).toHaveAttribute('data-metric', 'Rel-Humidity');
  await page.evaluate(detail => window.dispatchEvent(new CustomEvent('caelus-readings', {detail})), full);
  await expect(cards.first()).toHaveAttribute('data-metric', 'Temperature');
});

test('Caelus shows the supplied display label for a USB weather station', async ({ page }) => {
  await page.route('https://cdn.jsdelivr.net/**', route => route.abort());
  await page.route('**/api/weather-forecast-app/current-readings', route => route.fulfill({ status: 503, body: '' }));
  await page.goto('/weather-forecast?metrics=true');
  const initial = await page.locator('#caelus-metrics-config').evaluate(el => JSON.parse(el.textContent));
  const readings = { ...initial, sensor_id: 'davis-550e8400-e29b-41d4-a716-446655440000', sensor_label: 'DAVIS-440000' };
  await page.evaluate(detail => window.dispatchEvent(new CustomEvent('caelus-readings', { detail })), readings);
  await expect(page.locator('#stationMetricsLabel')).toContainText('DAVIS-440000');
  await expect(page.locator('#stationMetricsLabel')).not.toContainText('550E8400');
});

for (const finish of ['Theme', 'Chrome', 'Brass', 'Mahogany & Brass']) {
  test(`Caelus ${finish} metrics draw, expand, preserve units and cycle views`, async ({ page }) => {
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const libraries = [
      ['gaugeJS', 'gaugeJS/dist/gauge.min.js'],
      ['chart.js', 'chart.js/dist/chart.umd.js'],
    ];
    await page.route('https://cdn.jsdelivr.net/**', route => {
      const library = libraries.find(([key]) => route.request().url().includes(key));
      if (!library) return route.abort();
      return route.fulfill({contentType: 'application/javascript', body: readFileSync(`node_modules/${library[1]}`)});
    });
    await page.route('**/embed.windy.com/**', route => route.fulfill({body: ''}));
    await page.route('**/api/weather-forecast-app/current-readings', route => route.fulfill({status: 503, body: ''}));
    await page.route('**/api/weather-forecast-app/historical-averages**', route => route.fulfill({json: {status: 'unavailable'}}));
    await page.route('**/api/rain-climate', route => route.fulfill({json: {status: 'unavailable'}}));
    await page.route('**/graph-data?*', route => {
      const query = new URL(route.request().url()).searchParams;
      const sensor = query.get('sensor_id');
      const metric = query.get('metric1');
      const hours = query.get('range') === '6h' ? 6 : 24;
      const ts = Array.from({length: 25}, (_, index) => new Date(Date.now() - (24 - index) * hours * 3600000 / 24).toISOString());
      const key = `${sensor}::${metric}`;
      const series = {[key]: {ts, vals: ts.map((_, index) => metric === 'Wind Direction' ? index * 15 : 15 + index / 4)}};
      if (metric === 'Wind Direction') series[`${sensor}::Wind Speed`] = {ts, vals: ts.map(() => 6)};
      return route.fulfill({json: {series, simple_avg: {[key]: {ts, vals: ts.map(() => 18)}}}});
    });
    const path = `/weather-forecast?metrics=true&tile_style=${encodeURIComponent(finish)}`;
    await page.goto(path);
    const toggle = page.locator('#stationMetricsToggle');
    const cards = page.locator('#stationMetricGrid .metric-container');
    await toggle.scrollIntoViewIfNeeded();
    await expect(cards).toHaveCount(10);
    await expect(page.locator('#stationMetricGrid [data-metric="Rain Rate"]')).toHaveCount(0);
    await expect(page.locator('[data-current-readings]')).not.toContainText('Rain Rate');
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(toggle).toHaveAttribute('data-tile-style', finish);
    const first = cards.first();
    expect((await first.boundingBox()).width).toBeLessThanOrEqual(260);
    await expect(first.locator('.metric-current-value')).toContainText('20 °C');
    await expect(first.locator('.metric-stats')).toContainText('Min');
    await expect(first.locator('.metric-stats')).toContainText('2026/09/09');
    await expect(first.locator('.metric-trend')).toHaveCount(1);
    const painted = canvas => canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data.some((value, index) => index % 4 === 3 && value > 0);
    await expect.poll(() => first.locator('.gauge-view canvas').evaluate(painted)).toBe(true);
    await expect(cards.filter({visible: true})).toHaveCount(6);
    await expect(page.getByText('Select a tile to cycle', {exact: false})).toHaveCount(0);
    await toggle.click();
    await expect(cards.filter({visible: true})).toHaveCount(10);
    const rows = await cards.evaluateAll(nodes => nodes.map(node => node.getBoundingClientRect().top));
    expect(rows.slice(0, 6)).toEqual(Array(6).fill(rows[0]));
    expect(rows.slice(6)).toEqual(Array(4).fill(rows[6]));
    expect(rows[6]).toBeGreaterThan(rows[0]);
    await expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await first.click();
    await expect(first).toHaveAttribute('data-display-style', 'Graph24hr');
    await expect(first.locator('.metric-status')).toHaveText('');
    await expect.poll(() => first.locator('.graph-view canvas').evaluate(canvas => Boolean(window.Chart.getChart(canvas)))).toBe(true);
    await expect.poll(() => first.locator('.graph-view canvas').evaluate(painted)).toBe(true);
    const chart = await first.locator('.graph-view canvas').evaluate(canvas => {
      const chart = window.Chart.getChart(canvas);
      return {zones: chart.options.plugins.micrographZones.length, datasets: chart.data.datasets.length};
    });
    expect(chart.zones).toBeGreaterThan(0);
    expect(chart.datasets).toBe(2);
    await first.click();
    await expect(first).toHaveAttribute('data-display-style', 'Graph6hr');
    await first.click();
    await expect(first).toHaveAttribute('data-display-style', 'Gauge');
    const wind = page.locator('#stationMetricGrid [data-metric="Wind Direction"]');
    await wind.scrollIntoViewIfNeeded();
    await expect(wind.locator('.metric-current-value')).toContainText('9.66 km/h');
    await wind.click();
    await expect(wind.locator('.graph-view canvas')).toHaveAttribute('aria-label', /wind rose/);
    await expect.poll(() => wind.locator('.graph-view canvas').evaluate(painted)).toBe(true);
    await page.reload();
    await expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await toggle.click();
    const visible = cards.filter({visible: true});
    for (const width of [320, 390, 844]) {
      await page.setViewportSize({width, height: 844});
      await expect(visible).toHaveCount(3);
      const boxes = await visible.evaluateAll(nodes => nodes.map(node => {
        const {left, right, top} = node.getBoundingClientRect();
        return {left, right, top};
      }));
      boxes.forEach((box, index) => {
        expect(box.top).toBe(boxes[0].top);
        expect(box.left).toBeGreaterThanOrEqual(0);
        expect(box.right).toBeLessThanOrEqual(width);
        if (index) expect(box.left).toBeGreaterThan(boxes[index - 1].right);
      });
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    }
    await page.setViewportSize({width: 390, height: 844});
    await toggle.tap();
    await expect(visible).toHaveCount(10);
    const phoneRows = await visible.evaluateAll(nodes => nodes.map(node => node.getBoundingClientRect().top));
    expect(phoneRows.slice(0, 3)).toEqual(Array(3).fill(phoneRows[0]));
    expect(phoneRows.slice(3, 6)).toEqual(Array(3).fill(phoneRows[3]));
    expect(phoneRows[3]).toBeGreaterThan(phoneRows[0]);
    await expect.poll(() => first.locator('.gauge-view canvas').evaluate(painted)).toBe(true);
    await first.tap();
    await expect(first).toHaveAttribute('data-display-style', 'Graph24hr');
    await expect.poll(() => first.locator('.graph-view canvas').evaluate(painted)).toBe(true);
    await toggle.tap();
    await expect(visible).toHaveCount(3);
    await expect(errors).toEqual([]);
  });
}
