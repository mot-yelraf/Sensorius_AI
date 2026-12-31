import { test, expect } from '@playwright/test';

const sid = 'ecowitt-pr-check';

test('soil battery gauge and row icon follow the measured voltage', async ({ page }) => {
  const probe = 'soil-ecowitt-fixture';
  let voltage = 1.60;
  await page.route('**/*json_only=true*', route => route.fulfill({ json: {
    available: [probe], values: { [probe]: {
      'Soil Moisture': 49, ...(voltage === null ? {} : { 'Battery Voltage': voltage }),
    } },
    timestamps: {}, stats: {}, statuses: { [probe]: 'online' },
  } }));
  await page.goto(`/?station=${probe}`);
  const icon = page.locator(`#${probe}_battery`);
  const card = page.locator('.metric-container[data-metric="Battery Voltage"]');
  const canvas = card.locator('.gauge-view canvas');
  await expect(canvas).toBeVisible();
  await expect(icon).toHaveAttribute('aria-label', 'Battery Voltage: 1.60 V');
  await expect(icon).toHaveCSS('mask-image', /battery-ok\.svg/);
  const filledRows = () => canvas.evaluate(el => {
    const top = Math.ceil(el.height * 0.21);
    const height = Math.floor(el.height * 0.57);
    const pixels = el.getContext('2d').getImageData(Math.floor(el.width / 2), top, 1, height).data;
    return Array.from({ length: height }, (_, row) => pixels[row * 4 + 3]).filter(alpha => alpha === 255).length;
  });
  let previousHeight = await filledRows();
  expect(previousHeight).toBeGreaterThan(0);
  for (const [reading, color] of [
    [1.60, 'rgb(40, 167, 69)'], [1.48, 'rgb(131, 201, 93)'], [1.40, 'rgb(255, 184, 107)'],
    [1.32, 'rgb(240, 120, 32)'], [1.20, 'rgb(220, 53, 69)'], [null, 'rgb(108, 117, 125)'],
  ]) {
    voltage = reading;
    await page.evaluate(() => window.updateGauges({ ignoreVisibility: true, ignoreModal: true }));
    await expect(icon).toHaveCSS('background-color', color);
    const label = reading === null ? '--' : `${reading.toFixed(2)} V`;
    await expect(card.locator('.metric-current-value span').first()).toHaveText(label);
    const height = await filledRows();
    if (reading === 1.20 || reading === null) expect(height).toBe(0);
    else if (reading < 1.60) expect(height).toBeLessThan(previousHeight);
    previousHeight = height;
  }
});

test('array battery updates beside Online and in Sensor Info', async ({ page }, testInfo) => {
  let currentState = 'OK';
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
  await page.route('**/*json_only=true*', route => route.fulfill({ json: {
    available: [sid], values: { [sid]: { Temperature: 20 } }, timestamps: {}, stats: {},
    statuses: { [sid]: 'online' }, battery_statuses: { [sid]: currentState },
  } }));
  await page.route('**/sensor-settings/statistics?*', route => route.fulfill({ json: {
    ok: true, is_ecowitt: true, battery_status: 'LOW', gateway_ip: '192.0.2.11',
  } }));
  await page.goto('/?battery=OK');
  const icon = page.locator(`#${sid}_battery`);
  await expect(icon).toHaveAttribute('alt', 'Battery Status: OK');
  expect(await icon.evaluate(el => el.previousElementSibling.id)).toBe(`${sid}_statusdot`);
  for (const state of ['LOW', 'UNKNOWN', 'OK']) {
    currentState = state;
    await page.evaluate(() => window.updateGauges({ ignoreVisibility: true, ignoreModal: true }));
    await expect(icon).toHaveAttribute('src', `/ui_static/icons/battery-${state.toLowerCase()}.svg`);
    await expect(icon).toHaveAttribute('alt', `Battery Status: ${state}`);
  }
  await page.locator(`#${sid}_header a`).click();
  const modal = page.locator('#sensorSettingsModal');
  await modal.getByRole('button', { name: 'Sensor Info', exact: true }).click();
  await expect(modal.locator('[data-stat-value="battery-status"]')).toHaveText('LOW');
  await expect(modal.locator('[data-stat-value="gateway-ip"]')).toHaveText('192.0.2.11');
  await page.screenshot({ path: testInfo.outputPath('battery-sensor-info.png') });
});

for (const station of [sid, 'weewx-station', 'custom-weather-station', 'acurite-station']) {
  for (const width of [1440, 390]) {
    test(`Caelus ${station} battery footer displays all states at ${width}px`, async ({ page }, testInfo) => {
      await page.setViewportSize({ width, height: 1000 });
      let payload = {};
      await page.route('**/api/weather-forecast-app/current-readings', route => route.fulfill({ json: payload }));
      for (const [state, label] of [['OK', 'Ok'], ['LOW', 'Replace'], ['UNKNOWN', 'Unknown']]) {
        payload = { ok: true, is_ecowitt: station === sid, is_weewx: station !== sid && !station.startsWith('acurite-'), is_acurite: station.startsWith('acurite-'), sensor_id: station, location: 'Weather Station', battery_status: state, display_metrics: [{ name: 'Temperature', value: 9.89, unit: '°C' }] };
        await page.goto(`/weather-forecast?battery=${state}&station=${station}`);
        await expect(page.locator('[data-readings-battery]')).toBeVisible();
        await expect(page.locator('[data-battery-state]')).toHaveText(label);
        await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
        await expect(page.locator("[data-readings-primary-value]")).toHaveText("9.89");
        const footer = page.locator('[data-readings-footer]');
        const battery = footer.locator('[data-readings-battery]');
        await expect(battery).toBeVisible();
        const status = battery.locator('[data-battery-state]');
        const image = battery.locator('img');
        await expect(status).toHaveText(label);
        await expect(image).toHaveAttribute('src', `/ui_static/icons/battery-${state.toLowerCase()}.svg`);
        const bounds = await footer.boundingBox();
        const icon = await image.boundingBox();
        const heading = await battery.getByText('Battery Status', {exact: true}).boundingBox();
        const statusBounds = await status.boundingBox();
        expect(heading.y + heading.height).toBeLessThanOrEqual(icon.y);
        expect(statusBounds.x + statusBounds.width).toBeLessThanOrEqual(icon.x);
        expect(icon.x + icon.width).toBeLessThanOrEqual(bounds.x + bounds.width + 1);
        await expect.poll(() => battery.locator('img').evaluate(el => el.complete && el.naturalWidth > 0)).toBe(true);
        await page.screenshot({ path: testInfo.outputPath(`battery-${state.toLowerCase()}-${width}.png`), fullPage: true });
      }
      payload = { ok: true, sensor_id: 'aht-pr-check', display_metrics: [] };
      await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
      await expect(page.locator('[data-readings-battery]')).toBeHidden();
    });
  }
}
