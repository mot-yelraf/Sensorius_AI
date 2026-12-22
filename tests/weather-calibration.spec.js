import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

const stations = [
  ['ecowitt-f85b1b51804c', 'ECOWITT-51804C'],
  ['acurite-b6a529ffb882c4f', 'ACURITE-882C4F'],
  ['davis-550e8400-e29b-41d4-a716-446655440000', 'DAVIS-440000'],
  ['oregon-b6a529ffb882c4f', 'OREGON-882C4F'],
];

for (const width of [1440, 390]) {
  for (const [sid, label] of [...stations, ['ecowitt-12924', 'Ecowitt-12924']]) {
    test(`weather header shortens only visible ID for ${sid} at ${width}px`, async ({ page }, testInfo) => {
      await page.setViewportSize({ width, height: 1000 });
      await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
      await page.route('**/*json_only=true*', route => route.fulfill({ json: {
        available: [sid], values: { [sid]: { Temperature: 21 } }, stats: {}, timestamps: {},
        statuses: { [sid]: 'online' }, battery_statuses: { [sid]: 'OK' },
      } }));
      await page.goto(`/?station=${sid}`);
      const header = page.locator(`#${sid}_header`);
      await expect(header).toContainText(label);
      await expect(header).not.toContainText(sid.toUpperCase());
      await expect(page.locator(`#group_${sid}`)).toHaveAttribute('data-sensor-id', sid);
      await header.locator('a').click();
      await expect(page.locator('#sensorSettingsModal')).toBeVisible();
      await expect(page.locator('#sensorSettingsModal')).toHaveAttribute('data-sensor-id', sid);
      await page.screenshot({ path: testInfo.outputPath(`weather-id-${width}.png`), fullPage: true });
    });
  }
}

for (const [sid, label] of stations.slice(1)) {
  test(`dashboard polling adds and updates ${label} without reloading`, async ({ page }) => {
    const filtered = sid.startsWith('davis-');
    const location = filtered ? 'Greenhouse' : 'Weather Station';
    const pressureMetric = 'Console Absolute Baro-Pressure';
    let values = {};
    let navigations = 0;
    page.on('framenavigated', frame => { if (frame === page.mainFrame()) navigations++; });
    await page.clock.install();
    await page.route('https://cdn.jsdelivr.net/**', route => {
      if (!route.request().url().includes('gaugeJS')) return route.fulfill({ body: '' });
      return route.fulfill({ contentType: 'application/javascript', body: readFileSync('node_modules/gaugeJS/dist/gauge.min.js') });
    });
    await page.route('**/*json_only=true*', route => {
      const view = new URL(route.request().url()).searchParams.get('sensor_id');
      const metrics = Object.keys(values);
      if (!view || !metrics.length) return route.fulfill({ json: { available: [], values: {} } });
      expect(view).toBe(filtered ? 'loc:Greenhouse' : 'All');
      return route.fulfill({ json: {
        available: [sid], values: { [sid]: values },
        weather_station_labels: { [sid]: label },
        expected_gauge_map: { [sid]: metrics },
        statuses: { [sid]: 'online' }, battery_statuses: { [sid]: 'LOW' }, locations: { [sid]: location },
      } });
    });

    await page.goto(filtered ? '/?documentation=true&sensor_id=loc:Greenhouse' : '/');
    await expect.poll(() => page.evaluate(() => window.__updateGaugesFinishedSeq || 0)).toBeGreaterThan(0);
    const group = page.locator(`#group_${sid}`);
    await expect(group).toHaveCount(0);
    values = { Temperature: 21 };
    await page.clock.fastForward(15000);
    await expect(group).toHaveAttribute('data-sensor-id', sid);
    await expect(group.locator('.sensor-group-title')).toContainText(label);
    await expect(group.locator('.sensor-group-title')).not.toContainText(sid.toUpperCase());
    await expect(group.locator('.sensor-status-dot')).toHaveAttribute('aria-label', 'Measurement status: online');
    await expect(group.locator('.sensor-battery-icon')).toHaveAttribute('alt', 'Battery Status: LOW');
    await expect(page.locator(`#sensor_id option[value="loc:${location}"]`)).toHaveCount(1);
    const temperature = group.locator('[data-metric="Temperature"].metric-container');
    await expect.poll(() => temperature.locator('.gauge-view canvas').evaluate(canvas => {
      return Boolean(window[`${canvas.id.slice(0, -5)}_gauge`]);
    })).toBe(true);

    values = { [pressureMetric]: 826, Temperature: 22 };
    await page.clock.fastForward(15000);
    const pressure = group.locator('.metric-container').first();
    await expect(pressure).toHaveAttribute('data-metric', pressureMetric);
    await expect(pressure.locator('.metric-title')).toContainText('Station Pressure');
    await expect(pressure).toHaveAttribute('data-sensor', sid);
    await page.clock.fastForward(15000);
    await expect(group.locator('.metric-container')).toHaveCount(2);
    expect(navigations).toBe(1);
  });
}

for (const width of [1440, 390]) {
  test(`AcuRite Sensor Calibration has offsets and read-only altitude at ${width}px`, async ({ page }, testInfo) => {
    const sid = stations[1][0];
    let saved;
    await page.setViewportSize({ width, height: 1000 });
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
    await page.route('**/calibration/device/apply', route => {
      saved = route.request().postDataJSON();
      return route.fulfill({ json: { status: 'success' } });
    });
    await page.goto('/');
    await page.evaluate(sid => window.editSensorSettings(sid), sid);
    const modal = page.locator('#sensorSettingsModal');
    await modal.getByRole('button', { name: 'Sensor Calibration', exact: true }).click();
    const temp = modal.locator('[data-key="Calibration.Device.TEMP_OFFSET"]');
    const rh = modal.locator('[data-key="Calibration.Device.RH_OFFSET"]');
    const altitude = modal.locator('[data-key="Calibration.Device.ALTITUDE_METERS"]');
    await expect(temp).toHaveAttribute('data-input-unit', '°F');
    await expect(rh).toBeVisible();
    await expect(altitude).toHaveAttribute('readonly', '');
    await expect(altitude).toHaveAttribute('data-input-unit', 'ft');
    await expect(altitude).toHaveAttribute('data-force-send', '1');
    await temp.fill('3.6');
    await rh.fill('-5');
    await modal.locator('#devCalApplyBtn').click();
    await expect.poll(() => saved?.sensor_id).toBe(sid);
    expect(saved.device_kind).toBe('acurite_usb');
    expect(saved.offsets.find(item => item.key.endsWith('TEMP_OFFSET')).value).toBe(3.6);
    expect(saved.offsets.find(item => item.key.endsWith('RH_OFFSET')).value).toBe(-5);
    await page.screenshot({ path: testInfo.outputPath(`acurite-calibration-${width}.png`), fullPage: true });
  });
}
