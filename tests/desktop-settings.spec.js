import { test, expect } from '@playwright/test';

test('sensor metric cards reorder with their styles and submit the whole layout', async ({ page }) => {
  await page.setViewportSize({width: 1280, height: 900});
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({body: ''}));
  let saved;
  await page.route('**/submit-sensor-settings', route => {
    saved = JSON.parse(new URLSearchParams(route.request().postData()).get('metric_layout'));
    return route.fulfill({json: {ok: true}});
  });
  await page.goto('/');
  await page.evaluate(() => window.editSensorSettings('aht-pr-check'));
  const modal = page.locator('#sensorSettingsModal');
  const cards = modal.locator('[data-layout-metric]');
  await expect(cards).toHaveCount(7);
  const titles = cards.locator('.metric-layout-heading label');
  await expect(titles.first()).toHaveCSS('-webkit-line-clamp', '2');
  expect(await titles.evaluateAll(labels => labels.every(label =>
    label.clientHeight <= 2 * parseFloat(getComputedStyle(label).lineHeight) + 1
  ))).toBe(true);
  expect(await cards.nth(5).evaluate(el => el.offsetTop)).toBe(await cards.first().evaluate(el => el.offsetTop));
  expect(await cards.nth(6).evaluate(el => el.offsetTop)).toBeGreaterThan(await cards.first().evaluate(el => el.offsetTop));

  const risk = modal.locator('[data-layout-metric="DewVPD Risk"]');
  await risk.getByRole('combobox').selectOption('Graph6hr');
  await risk.getByRole('button').press('ArrowUp');
  await expect(cards.first()).toHaveAttribute('data-layout-metric', 'DewVPD Risk');
  await expect(risk.getByRole('combobox')).toHaveValue('Graph6hr');

  const handle = risk.getByRole('button');
  await handle.scrollIntoViewIfNeeded();
  const from = await handle.boundingBox();
  const to = await cards.nth(2).boundingBox();
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, {steps: 8});
  await page.mouse.up();
  await expect(cards.nth(2)).toHaveAttribute('data-layout-metric', 'DewVPD Risk');
  await modal.getByRole('button', {name: 'Save', exact: true}).click();
  await expect.poll(() => saved?.[2]).toEqual(['DewVPD Risk', 'Graph6hr']);
  expect(saved).toHaveLength(7);
});

// Screen geometry can disagree with the available desktop window geometry.
for (const screenWidth of [1, 600]) {
  test(`wide desktop settings ignore a ${screenWidth}px screen report`, async ({ browser, baseURL }, testInfo) => {
    const page = await browser.newPage({
      baseURL,
      viewport: { width: 1280, height: 900 },
      screen: { width: screenWidth, height: 900 },
      hasTouch: false,
      isMobile: false,
    });
    try {
      await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
      await page.goto('/', { waitUntil: 'domcontentloaded' });
      // Confirm the browser really matches the old, faulty screen-only fallback.
      expect(await page.evaluate(() => matchMedia('(max-device-width:700px)').matches)).toBe(true);
      await page.getByRole('link', { name: 'Open General Settings' }).click();
      const general = page.locator('#setupPiModal');
      await expect(general).toBeVisible();
      await expect(general).not.toHaveClass(/(^|\s)mobile-settings(\s|$)/);
      await expect(general.locator('.mobile-settings-nav')).toBeHidden();
      await expect(general.locator('.system-settings-menu')).toBeVisible();
      await expect(general.locator('.system-settings-content')).toBeVisible();
      const display = general.locator('[data-runtime-section="system-display"]');
      await display.locator(':scope > summary').click();
      const selectors = ['language_mode', 'unit_system', 'metric_set', 'display_style'];
      const columns = [];
      for (const id of selectors) {
        const control = display.locator(`#${id}`);
        await expect(control).toBeVisible();
        columns.push(await control.boundingBox());
      }
      for (let index = 1; index < columns.length; index++) {
        expect(columns[index].y).toBeCloseTo(columns[0].y, 0);
        expect(columns[index].x).toBeGreaterThan(columns[index - 1].x);
      }
      const gaugeSize = display.locator('#gauge_size');
      await expect(gaugeSize).toBeVisible();
      const gaugeBox = await gaugeSize.boundingBox();
      const displayStyleBox = columns.at(-1);
      expect(gaugeBox.x).toBeCloseTo(displayStyleBox.x, 0);
      expect(gaugeBox.y).toBeGreaterThan(displayStyleBox.y + displayStyleBox.height);
      await display.locator('#display_style').selectOption('Graph24hr');
      await expect(gaugeSize).toBeHidden();
      const order = display.locator('details').filter({ has: page.locator('summary', { hasText: /^Sensorius Dashboard Order$/ }) });
      await order.locator('summary').click();
      await expect(order.locator('#sensor_row_order')).toHaveValue('location_device');
      await expect(order.locator('#switch_row_order')).toHaveValue('location_device');
      await order.locator('#sensor_row_order').selectOption('existing');
      await expect(order.locator('#sensor_row_order')).toHaveValue('existing');
      await expect(order.locator('#switch_row_order')).toHaveValue('location_device');
      const sections = await display.locator('details > summary').allTextContents();
      expect(sections.indexOf('Sensorius Dashboard Order')).toBeLessThan(sections.indexOf('Sensorius Dashboard Theme'));
      await general.getByRole('button', { name: 'Close General Settings' }).click();
      for (const kind of ['Sensor', 'Switch']) {
        await page.evaluate(kind => kind === 'Sensor'
          ? window.editSensorSettings('aht-pr-check')
          : window.editSwitchSettings('switch-pr-check'), kind);
        const root = page.locator(`#${kind.toLowerCase()}SettingsModal`);
        await expect(root).toBeVisible();
        await expect(root).not.toHaveClass(/(^|\s)mobile-settings(\s|$)/);
        await expect(root.locator('.mobile-settings-nav')).toBeHidden();
        await expect(root.locator('.mobile-settings-menu')).toBeVisible();
        await expect(root.locator('.mobile-settings-content')).toBeVisible();
        await expect(root.locator('#location')).toBeVisible();
        if (kind === 'Sensor') {
          const finish = root.getByLabel('Metric Tile Style');
          await finish.scrollIntoViewIfNeeded();
          await expect(finish).toHaveValue('Theme');
          const finishBox = await finish.boundingBox();
          const locationBox = await root.getByLabel('Location', {exact: true}).boundingBox();
          expect(finishBox.y).toBeCloseTo(locationBox.y, 0);
          expect(finishBox.x).toBeGreaterThan(locationBox.x + locationBox.width);
          expect(finishBox.width).toBeCloseTo(locationBox.width, 0);
          const metricsBox = await root.locator('.display-metrics-section').boundingBox();
          expect(finishBox.y + finishBox.height).toBeLessThan(metricsBox.y);
          await expect(finish.locator('option')).toHaveText(['Theme', 'Chrome', 'Brass', 'Mahogany & Brass']);
          await finish.selectOption('Mahogany & Brass');
          await expect(finish).toHaveValue('Mahogany & Brass');
          await expect(finish).toHaveCSS('appearance', 'none');
          expect(await finish.evaluate(el => {
            const style = getComputedStyle(el);
            const context = document.createElement("canvas").getContext("2d");
            context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
            return context.measureText(el.selectedOptions[0].textContent.trim()).width <= el.clientWidth - Number.parseFloat(style.paddingLeft) - Number.parseFloat(style.paddingRight);
          })).toBe(true);
          await page.screenshot({ path: testInfo.outputPath('sensor-tile-style-setting.png') });
        }
        await page.goto('/', { waitUntil: 'domcontentloaded' });
      }
      await expect(page.locator('meta[name="viewport"]')).toHaveAttribute('content', 'width=device-width, initial-scale=1');
    } finally {
      await page.close();
    }
  });
}

test('General Settings submits recurring frost dates and garden season mode', async ({ page }) => {
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
  const submissions = [];
  await page.route('**/submit-pi-setup', route => {
    submissions.push(Object.fromEntries(new URLSearchParams(route.request().postData())));
    return route.fulfill({ json: { ok: true } });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  const section = page.locator('#setupPiModal [data-runtime-section="system-weather-forecast"]');
  await section.locator(':scope > summary').click();
  const first = section.getByRole('textbox', { name: 'Typical first frost' });
  const last = section.getByRole('textbox', { name: 'Typical last frost' });
  const save = section.getByRole('button', { name: 'Save', exact: true });
  await first.fill('10-21');
  await last.fill('04-21');
  await section.getByRole('combobox', { name: 'Garden seasons' }).selectOption('neutral');
  await save.click();
  await expect.poll(() => submissions[0]).toMatchObject({
    weather_forecast_first_frost: '10-21',
    weather_forecast_last_frost: '04-21',
    weather_forecast_season_mode: 'neutral',
  });
  await last.clear();
  await save.click();
  await expect.poll(() => submissions[1]?.weather_forecast_last_frost).toBe('');
});
