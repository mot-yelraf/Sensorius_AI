import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { parse } from 'acorn';

function checkScript(source, sourceType = 'script') {
  const comments = [];
  parse(source, { ecmaVersion: 'latest', sourceType, onComment: comments });
  expect(comments).toEqual([]);
}

test('rendered scripts and extracted application assets contain no JavaScript comments', async ({ request, page }) => {
  const response = await request.get('/');
  expect(response.ok()).toBeTruthy();
  const html = await response.text();
  const scripts = await page.evaluate(source => Array.from(
    new DOMParser().parseFromString(source, 'text/html').querySelectorAll('script'),
    script => ({ type: script.type, external: script.hasAttribute('src'), source: script.textContent })
  ), html);
  expect(scripts.length).toBeGreaterThan(0);
  for (const script of scripts) {
    if (script.type === 'application/json') {
      expect(() => JSON.parse(script.source)).not.toThrow();
    } else if (!script.external) {
      checkScript(script.source, script.type === 'module' ? 'module' : 'script');
    }
  }
  for (const name of ['dashboard_runtime.js', 'dashboard_magnifier.js', 'graph_workspace.js', 'localization.js', 'metric_visuals.js', 'automation_library.js', 'automation_transfer.js']) {
    const asset = await request.get(`/ui_static/js/${name}`);
    expect(asset.ok()).toBeTruthy();
    checkScript(await asset.text(), ['graph_workspace.js', 'localization.js'].includes(name) ? 'script' : 'module');
  }
  const comments = [];
  parse('const x = 1; // forbidden\n/* forbidden */ const y = 2;', { ecmaVersion: 'latest', onComment: comments });
  expect(comments.map(item => item.type)).toEqual(['Line', 'Block']);
});

test('dashboard and Caelus load the wind-rose renderer at their app version', async ({ page }) => {
  await page.route('https://cdn.jsdelivr.net/**', route => route.abort());
  for (const [path, entry] of [
    ['/', '/ui_static/js/dashboard_runtime.js'],
    ['/weather-forecast?metrics=true', '/ui_static/weather_forecast/metrics.js'],
  ]) {
    const assets = [];
    const recordAsset = request => assets.push(new URL(request.url()));
    page.on('request', recordAsset);
    await page.goto(path, { waitUntil: 'load' });
    page.off('request', recordAsset);
    const entryVersion = assets.find(url => url.pathname === entry)?.searchParams.get('v');
    expect(entryVersion).toBeTruthy();
    expect(assets.filter(url => url.pathname === '/ui_static/js/metric_visuals.js').map(url => url.searchParams.get('v'))).toEqual([entryVersion]);
  }
});

test('Graphum switch labels remain literal text and preserve checkbox identity', async ({ page }) => {
  const label = "Relay 'quoted' <img src=x onerror=alert(1)> & pump";
  await page.setContent('<script id="graph-config" type="application/json">{}</script><select id="switch_select"><option value="switch-test">Switch</option></select><div id="channel_checkboxes"></div>');
  await page.locator('#graph-config').evaluate((element, value) => {
    element.textContent = JSON.stringify({ SWITCH_MAP: { 'switch-test': [value] } });
  }, label);
  await page.addScriptTag({ path: 'ui_static/js/graph_workspace.js' });
  await page.evaluate(() => renderSwitchChannels());
  const checkbox = page.locator('#channel_checkboxes input');
  await expect(checkbox).toHaveAttribute('type', 'checkbox');
  await expect(checkbox).toHaveAttribute('data-label', label);
  await expect(checkbox).toHaveAttribute('id', 'ch_' + Buffer.from('switch-test::' + label).toString('base64').replace(/=/g, ''));
  await expect(page.locator('#channel_checkboxes label')).toHaveText(' ' + label);
  await expect(page.locator('#channel_checkboxes img')).toHaveCount(0);
  await checkbox.check();
  await expect(checkbox).toBeChecked();
});

for (const deviceScaleFactor of [1, 2]) {
test.describe(`canvas pixel scale ${deviceScaleFactor}`, () => {
test.use({ deviceScaleFactor });
for (const gaugeSize of ['Small', 'Large']) {
for (const tileStyle of ['Theme', 'Chrome', 'Brass', 'Mahogany & Brass']) {
for (const width of gaugeSize === 'Large' ? [1280] : [1280, 390]) {
  test(`real Gauge and Chart libraries draw ${gaugeSize} ${tileStyle} metric cards at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const libraries = [
      ['gaugeJS', 'gaugeJS/dist/gauge.min.js'],
      ['chart.js@', 'chart.js/dist/chart.umd.js'],
      ['chartjs-adapter', 'chartjs-adapter-date-fns/dist/chartjs-adapter-date-fns.bundle.min.js'],
      ['chartjs-plugin-annotation', 'chartjs-plugin-annotation/dist/chartjs-plugin-annotation.min.js'],
    ];
    await page.route('https://cdn.jsdelivr.net/**', route => {
      const entry = libraries.find(([key]) => route.request().url().includes(key));
      if (!entry) throw new Error('Unexpected library request');
      return route.fulfill({ contentType: 'application/javascript', body: readFileSync(`node_modules/${entry[1]}`) });
    });
    let value = 72.4;
    let currentFinish = tileStyle;
    await page.route('**/*json_only=true*', async route => route.fulfill({ json: {
      available: ['aht-pr-check'], values: { 'aht-pr-check': { Temperature: value } },
      timestamps: { 'aht-pr-check': String(value) }, stats: {},
      expected_gauge_map: await page.locator('#dashboard-config').evaluate(el => JSON.parse(el.textContent).expectedGaugeMap),
      metric_tile_style_map: { 'aht-pr-check': currentFinish },
    } }));
    await page.route('**/graph-data?*', route => {
      const query = new URL(route.request().url()).searchParams;
      const key = `${query.get('sensor_id')}::${query.get('metric1')}`;
      const duration = query.get('range') === '6h' ? 6 : 24;
      const ts = Array.from({ length: 49 }, (_, i) => new Date(Date.UTC(2026, 9, 26) + i * duration * 3600000 / 48).toISOString());
      return route.fulfill({ json: { series: {
        [key]: { ts, vals: ts.map((_, i) => 68 + i / 8) },
      }, simple_avg: { [key]: { ts, vals: ts.map(() => 69) } } } });
    });
    await page.route('**/device-locations', route => route.fulfill({ json: [] }));
    await page.route('**/sensor-ids', route => route.fulfill({ json: ['aht-pr-check'] }));
    await page.route('**/sensor-metrics?*', route => route.fulfill({ json: ['Temperature'] }));
    await page.route('**/graph-setups', route => route.fulfill({ json: { setups: [] } }));
    await page.goto('/?tile_style=' + encodeURIComponent(tileStyle) + '&gauge_size=' + gaugeSize, { waitUntil: 'load' });
    const card = page.locator('#aht-pr-check_Temperature_container');
    await card.scrollIntoViewIfNeeded();
    await expect(card).toHaveAttribute('data-tile-style', tileStyle);
    if (tileStyle !== 'Theme') {
      expect(await card.locator('.gauge-view').evaluate(el => getComputedStyle(el).borderRadius)).toBe('50%');
      expect(await card.evaluate(el => getComputedStyle(el).backgroundImage)).toContain('linear-gradient');
    }
    await expect.poll(() => page.evaluate(() => window['aht-pr-check_Temperature_gauge'] instanceof window.Gauge)).toBe(true);
    const painted = canvas => {
      const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
      return pixels.some((v, i) => i % 4 === 3 && v > 0);
    };
    await expect.poll(() => card.locator('.gauge-view canvas').evaluate(painted)).toBe(true);
    if (tileStyle !== 'Theme') {
      const centerError = await card.evaluate(el => {
        const canvas = el.querySelector('.gauge-view canvas');
        const gauge = window['aht-pr-check_Temperature_gauge'];
        const dial = el.querySelector('.gauge-view').getBoundingClientRect();
        const rect = canvas.getBoundingClientRect();
        const pivot = canvas.height * gauge.paddingTop + gauge.availableHeight - (gauge.radius + gauge.lineWidth / 2) * gauge.extraPadding;
        return {
          x: Math.abs(rect.left + rect.width / 2 - (dial.left + dial.width / 2)),
          y: Math.abs(rect.top + rect.height * pivot / canvas.height - (dial.top + dial.height / 2)),
          face: getComputedStyle(el.querySelector('.gauge-view'), '::before').backgroundImage,
        };
      });
      expect(centerError.x).toBeLessThan(1);
      expect(centerError.y).toBeLessThan(1);
      expect(centerError.face).toContain('gradient(');
    }

    await card.locator('.gauge-view').click();
    await expect.poll(() => card.locator('.micrograph-canvas').evaluate(canvas => {
      const chart = window.Chart.getChart(canvas);
      return chart?.data.datasets[0].data.length || 0;
    })).toBe(49);
    await expect.poll(() => card.locator('.micrograph-canvas').evaluate(painted)).toBe(true);
    if (deviceScaleFactor === 2 && gaugeSize === 'Small' && tileStyle === 'Theme') {
      await test.step('redraw at full size after the high-DPI canvas context resets', async () => {
        const result = await card.locator('.micrograph-canvas').evaluate(canvas => {
          const chart = window.Chart.getChart(canvas);
          const { left, right, top, bottom } = chart.chartArea;
          const x = Math.floor((left + (right - left) * 0.75) * chart.currentDevicePixelRatio);
          const y = Math.floor((top + (bottom - top) * 0.5) * chart.currentDevicePixelRatio);
          const before = Array.from(chart.ctx.getImageData(x, y, 1, 1).data);
          canvas.width = canvas.width;
          const resetScale = chart.ctx.getTransform().a;
          chart.update('none');
          return {
            before, after: Array.from(chart.ctx.getImageData(x, y, 1, 1).data),
            resetScale, restoredScale: chart.ctx.getTransform().a,
          };
        });
        expect(result.resetScale).toBe(1);
        expect(result.restoredScale).toBe(2);
        expect(result.before[3]).toBeGreaterThan(0);
        expect(result.after).toEqual(result.before);
      });
    }
    const checkDataHover = async (constrain = false) => {
      const canvas = card.locator('.micrograph-canvas');
      await expect(card).toHaveAttribute('data-micrograph-loading', '0');
      await expect.poll(() => canvas.evaluate(el => window.Chart.getChart(el)?.data.datasets.length)).toBe(2);
      await canvas.evaluate((el, constrain) => {
        if (constrain) el.style.setProperty('max-width', '88%', 'important');
        else el.style.removeProperty('max-width');
      }, constrain);
      const targets = await canvas.evaluate(el => {
        const chart = window.Chart.getChart(el);
        const rect = el.getBoundingClientRect();
        const area = chart.chartArea;
        const points = chart.getDatasetMeta(0).data;
        return [
          { x: points[12].x, y: area.top + 4, index: 12 },
          { x: points[24].x, y: chart.getDatasetMeta(1).data[24].y, index: 24 },
          { x: points[48].x + 3, y: points[48].y, index: 48 },
          { x: area.right - 1, y: (area.top + area.bottom) / 2, index: 48 },
          { x: points[48].x, y: points[48].y, index: 48 },
          { x: points[0].x, y: points[0].y, index: 0 },
        ].map(point => ({
          x: rect.left + point.x * rect.width / chart.width,
          y: rect.top + point.y * rect.height / chart.height,
          index: point.index,
        }));
      });
      for (const target of targets) {
        await page.mouse.move(target.x, target.y);
        await expect.poll(() => canvas.evaluate(el => {
          const chart = window.Chart.getChart(el);
          return {
            tooltip: chart.tooltip.opacity > 0 ? chart.tooltip.dataPoints.map(item => [item.datasetIndex, item.dataIndex]) : [],
            active: chart.getActiveElements().map(item => [item.datasetIndex, item.index]),
          };
        })).toEqual({ tooltip: [[0, target.index]], active: [[0, target.index]] });
      }
    };
    await checkDataHover();
    await checkDataHover(true);
    await page.screenshot({ path: testInfo.outputPath('metric-cards.png') });
    for (const nextStyle of ['Graph6hr', 'Gauge', 'Graph24hr']) {
      await card.click({ delay: 300 });
      await expect(card).toHaveAttribute('data-display-style', nextStyle);
      await expect(card).toHaveAttribute('data-tile-style', tileStyle);
      if (nextStyle.startsWith('Graph')) {
        await checkDataHover();
        await checkDataHover(true);
      }
    }
    currentFinish = tileStyle === 'Theme' ? 'Chrome' : 'Theme';
    value = 81.2;
    await page.evaluate(() => window.updateGauges({ ignoreVisibility: true, ignoreModal: true }));
    await expect(card.locator('[id$="_val"]')).toContainText('81.2');
    await expect(card).toHaveAttribute('data-display-style', 'Graph24hr');
    for (const metricCard of await page.locator('.metric-container').all()) {
      await expect(metricCard).toHaveAttribute('data-tile-style', currentFinish);
    }
    await page.getByRole('link', { name: 'Full Screen Graphs' }).click();
    await expect(page.locator('.fullscreen-metric-checkbox')).toHaveCount(1);
    await page.locator('#fullscreenSensorOptions .graph-option-group > summary').click();
    await page.locator('.fullscreen-metric-checkbox').check();
    await expect.poll(() => page.evaluate(() => window.graphChart?.data.datasets[0]?.data.length || 0)).toBe(49);
    await expect.poll(() => page.locator('#fullscreen_graph').evaluate(painted)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath('graph-workspace.png') });
    await page.getByRole('button', { name: 'Return to dashboard' }).click();
    await expect(card).toBeVisible();
    expect(errors).toEqual([]);
  });
}
}
}
});
}
