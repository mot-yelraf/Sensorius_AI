import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

async function graphFixture(page) {
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
  await page.route('**/device-locations', route => route.fulfill({ json: [] }));
  await page.route('**/sensor-ids', route => route.fulfill({ json: ['aht-pr-check'] }));
  await page.route('**/sensor-metrics?*', route => route.fulfill({ json: ['Temperature', 'Rel-Humidity', 'Ambient VPD', 'Dew Point'] }));
  await page.route('**/graph-data?*', route => route.fulfill({ json: { no_data: true } }));
  await page.goto('/', { waitUntil: 'domcontentloaded' });
}

async function assertMobileGraph(page) {
  const geometry = await page.locator('#fullscreen_graph_container').evaluate(root => {
    const box = selector => root.querySelector(selector).getBoundingClientRect().toJSON();
    const controls = root.querySelector('.fullscreen-graph-controls');
    return {
      root: root.getBoundingClientRect().toJSON(), chart: box('#fullscreen_data_panel'),
      main: box('.fullscreen-graph-main'), controls: box('.fullscreen-graph-controls'),
      canvas: box('#fullscreen_graph'), time: box('.fullscreen-time-grid'),
      metrics: box('#fullscreenSensorOptions'), clipped: controls.scrollHeight > controls.clientHeight + 1,
      overflow: root.querySelector('.fullscreen-graph-body').scrollWidth > root.clientWidth + 1,
    };
  });
  expect(geometry.main.bottom).toBeLessThanOrEqual(geometry.controls.top + 1);
  expect(geometry.time.bottom).toBeLessThan(geometry.metrics.top);
  expect(geometry.chart.width).toBeGreaterThan(geometry.root.width - 24);
  expect(geometry.canvas.bottom).toBeLessThanOrEqual(geometry.chart.bottom);
  expect(geometry.chart.height).toBeGreaterThanOrEqual(240);
  expect(geometry.clipped).toBe(false);
  expect(geometry.overflow).toBe(false);
  const labels = page.locator('.fullscreen-time-grid label:visible');
  await expect(labels).toHaveCount(12);
  for (const label of await labels.all()) {
    await label.tap();
    await expect(label.locator('input')).toBeChecked();
  }
  await expect(page.locator('#start_time')).toBeVisible();
  const metric = page.locator('.fullscreen-metric-checkbox').last();
  const group = metric.locator('xpath=ancestor::details');
  if (!await group.evaluate(element => element.open)) await group.locator(':scope > summary').click();
  await metric.check();
  await expect(metric).toBeChecked();
  await metric.uncheck();
}

for (const viewport of [{ width: 390, height: 844 }, { width: 844, height: 390 }]) {
  test(`phone Graphum shows chart then every selector at ${viewport.width}x${viewport.height}`, async ({ browser, baseURL }, testInfo) => {
    const page = await browser.newPage({ baseURL, viewport, isMobile: true, hasTouch: true });
    try {
      await graphFixture(page);
      const dashboardWidth = await page.evaluate(() => innerWidth);
      await page.getByRole('link', { name: 'Full Screen Graphs' }).tap();
      await expect(page.locator('.fullscreen-metric-checkbox')).toHaveCount(4);
      await expect(page.locator('.graph-option-group[open]')).toHaveCount(0);
      await assertMobileGraph(page);
      await page.locator('.fullscreen-time-grid label').filter({ hasText: /^24Hr$/ }).tap();
      await page.locator('.fullscreen-graph-body').evaluate(element => { element.scrollTop = 0; });
      await page.screenshot({ path: testInfo.outputPath('mobile-graph.png') });
      await page.setViewportSize({ width: viewport.height, height: viewport.width });
      await assertMobileGraph(page);
      await page.getByRole('button', { name: 'Return to dashboard' }).tap();
      await page.setViewportSize(viewport);
      await expect.poll(() => page.evaluate(() => innerWidth)).toBe(dashboardWidth);
    } finally {
      await page.close();
    }
  });
}

test('desktop Graphum retains its left selectors and right chart', async ({ page }) => {
  await graphFixture(page);
  await page.getByRole('link', { name: 'Full Screen Graphs' }).click();
  await expect(page.locator('.fullscreen-metric-checkbox')).toHaveCount(4);
  await expect(page.locator('.graph-option-group[open]')).toHaveCount(0);
  const controls = await page.locator('.fullscreen-graph-controls').boundingBox();
  const graph = await page.locator('.fullscreen-graph-main').boundingBox();
  expect(controls.x + controls.width).toBeLessThanOrEqual(graph.x);
  expect(controls.y).toBe(graph.y);
});

test('Graphum shows the closest reading when hovering near a data line between samples', async ({ page }) => {
  const libraries = {
    'chart.js@': 'chart.js/dist/chart.umd.js',
    'chartjs-adapter-date-fns': 'chartjs-adapter-date-fns/dist/chartjs-adapter-date-fns.bundle.min.js',
    'chartjs-plugin-annotation': 'chartjs-plugin-annotation/dist/chartjs-plugin-annotation.min.js',
  };
  await page.route('https://cdn.jsdelivr.net/**', route => {
    const library = Object.keys(libraries).find(key => route.request().url().includes(key));
    return route.fulfill({ contentType: 'application/javascript', body: library ? readFileSync(`node_modules/${libraries[library]}`) : '' });
  });
  await page.route('**/device-locations', route => route.fulfill({ json: [] }));
  await page.route('**/sensor-ids', route => route.fulfill({ json: ['aht-pr-check'] }));
  await page.route('**/sensor-metrics?*', route => route.fulfill({ json: ['Temperature', 'Rel-Humidity'] }));
  const stamp = hour => new Date(Date.UTC(2026, 10, 28, hour)).toISOString();
  const temperature = 'aht-pr-check::Temperature';
  const humidity = 'aht-pr-check::Rel-Humidity';
  await page.route('**/graph-data?*', route => {
    const metrics = new URL(route.request().url()).searchParams;
    if (!metrics.has('metric2')) return route.fulfill({ json: { no_data: true } });
    return route.fulfill({ json: {
      window: { since_iso: stamp(0), until_iso: stamp(24) },
      series: {
        [temperature]: { ts: [0, 12, 24].map(stamp), vals: [12, 18, 60] },
        [humidity]: { ts: [0, 8, 24].map(stamp), vals: [60, 64, 72] },
      },
      simple_avg: { [temperature]: { ts: [0, 24].map(stamp), vals: [30, 30] } },
    } });
  });
  await page.goto('/');
  await page.getByRole('link', { name: 'Full Screen Graphs' }).click();
  await page.locator('#fullscreenSensorOptions .graph-option-group > summary').click();
  await page.locator('.fullscreen-metric-checkbox[data-metric="Temperature"]').check();
  await page.locator('.fullscreen-metric-checkbox[data-metric="Rel-Humidity"]').check();
  const canvas = page.locator('#fullscreen_graph');
  await expect.poll(() => canvas.evaluate(el => window.Chart.getChart(el)?.data.datasets.length)).toBe(3);

  const targets = await canvas.evaluate(el => {
    const chart = window.Chart.getChart(el);
    const rect = el.getBoundingClientRect();
    const point = (fraction, dataset, offset = 0) => {
      const x = chart.chartArea.left + fraction * chart.chartArea.width;
      const y = chart.getDatasetMeta(dataset).dataset.interpolate({ x }, 'x').y + offset;
      return { x: rect.left + x * rect.width / chart.width, y: rect.top + y * rect.height / chart.height };
    };
    return {
      temperature: point(0.22, 0, -12),
      humidity: point(0.72, 2, -12),
      average: point(0.22, 1),
    };
  });
  const tooltip = () => canvas.evaluate(el => {
    const chart = window.Chart.getChart(el);
    return chart.tooltip.opacity ? chart.tooltip.dataPoints.map(item => [item.datasetIndex, item.dataIndex, item.parsed.y]) : [];
  });
  for (const [target, expected] of [
    [targets.temperature, [[0, 0, 12]]],
    [targets.humidity, [[2, 2, 72]]],
    [targets.average, []],
  ]) {
    await page.mouse.move(target.x, target.y);
    await expect.poll(tooltip).toEqual(expected);
  }
  await page.mouse.move(targets.temperature.x, targets.temperature.y);
  await expect.poll(tooltip).toEqual([[0, 0, 12]]);
  await page.getByRole('button', { name: 'Return to dashboard' }).hover();
  await expect.poll(tooltip).toEqual([]);
});

test('Graphum exposes archived equipment, a year preset, and missing history warnings', async ({ page }) => {
  await page.route('**/device-locations', route => route.fulfill({ json: [] }));
  await page.route('**/sensor-ids', route => route.fulfill({ json: [] }));
  await page.route('**/graph-archive-options', route => route.fulfill({ json: {
    available: true,
    sensors: { 'retired-station': ['Temperature'] },
    switches: { 'retired-switch': ['Fan'] },
  } }));
  await page.route('**/graph-data?*', route => route.fulfill({ json: {
    no_data: true,
    archive_warning: 'Some dates in the selected range have no local archive.',
  } }));
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.getByRole('link', { name: 'Full Screen Graphs' }).click();
  await page.locator('#graphArchiveYear').click();
  await expect(page.getByRole('radio', { name: '1 year', exact: true })).toBeChecked();
  await page.locator('#fullscreenSensorOptions').getByText('retired-station', { exact: true }).click();
  await page.locator('#fullscreenSwitchOptions').getByText('retired-switch', { exact: true }).click();
  const updated = page.waitForRequest(request => {
    const query = new URL(request.url()).searchParams;
    return query.get('range') === '365d' && query.get('switch_channels') === 'retired-switch::Fan';
  });
  await page.getByRole('checkbox', { name: 'Temperature', exact: true }).check();
  await page.getByRole('checkbox', { name: 'Fan', exact: true }).check();
  expect(new URL((await updated).url()).searchParams.get('sensor_id1')).toBe('retired-station');
  await expect(page.locator('#graphArchiveWarning')).toContainText('no local archive');
});
