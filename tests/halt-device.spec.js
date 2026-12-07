import { test, expect } from '@playwright/test';

for (const viewport of [{ width: 1280, height: 900 }, { width: 390, height: 844 }]) {
  test(`device maintenance groups update, halt and remove at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
    await page.route('**/halt-device-list', route => route.fulfill({ json: { devices: ['nodus-capable'] } }));
    await page.route('**/remove-device-list', route => route.fulfill({ json: { devices: ['nodus-capable', 'nodus-legacy'], device_details: {} } }));
    const otaRequests = [];
    await page.route('**/api/nodus-ota/devices', route => {
      otaRequests.push('devices');
      return route.fulfill({ json: { ok: true, devices: [{ device_id: 'nodus-capable', eligible: true }] } });
    });
    await page.route('**/api/nodus-ota/jobs', route => route.fulfill({ json: { ok: true, jobs: [] } }));
    const haltRequests = [];
    await page.route('**/halt-device', async route => {
      haltRequests.push(route.request().postDataJSON());
      await route.fulfill({ json: { results: [{ device_id: 'nodus-capable', halted: true, relays: 'held' }] } });
    });
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    await page.getByRole('link', { name: 'Open General Settings' }).click();
    const modal = page.locator('#setupPiModal');
    await modal.getByRole('button', { name: 'Device Maintenance', exact: true }).click();
    const maintenance = modal.locator('#pane-device-management');
    await expect(maintenance.locator('details > summary')).toHaveText(['Update Device', 'Halt Device', 'Remove Device']);
    await expect(maintenance.locator('details[open]')).toHaveCount(0);
    expect(otaRequests).toEqual([]);
    const update = maintenance.locator('[data-runtime-section="device-update"]');
    await update.locator('summary').click();
    await expect(update.locator('#ota-device-list')).toContainText('nodus-capable');
    await expect(update.locator('#ota-job-history')).toHaveText('No OTA job history.');
    await expect(update.locator('#btn-ota-start')).toBeDisabled();
    expect(otaRequests).toEqual(['devices']);
    if (viewport.width < 700) {
      await modal.getByRole('button', { name: '< Back', exact: true }).click();
    } else {
      await update.locator('summary').click();
    }
    await expect(update.locator('#ota-package-path')).toBeHidden();
    const halt = modal.locator('[data-runtime-section="device-halt"]');
    const remove = modal.locator('[data-runtime-section="device-remove"]');
    await expect(halt).not.toHaveAttribute('open');
    await expect(remove).not.toHaveAttribute('open');
    await expect(modal.locator('#halt-device-confirm')).toBeHidden();
    await expect(modal.locator('#remove-device-run')).toBeHidden();
    await halt.locator('summary').click();
    await expect(modal.locator('#halt-device-list input')).toHaveCount(1);
    await expect(halt).not.toContainText('nodus-legacy');
    const haltButton = modal.locator('#halt-device-run');
    await expect(haltButton).toBeDisabled();
    await modal.locator('#halt-device-confirm').check();
    await expect(haltButton).toBeDisabled();
    await modal.locator('#halt-device-list input').check();
    await expect(haltButton).toBeEnabled();
    await modal.locator('#halt-device-confirm').uncheck();
    await expect(haltButton).toBeDisabled();
    await modal.locator('#halt-device-confirm').check();
    await haltButton.click();
    await expect(modal.locator('#halt-device-status')).toContainText('halt confirmed; ready to unplug');
    expect(haltRequests).toEqual([{ device_ids: ['nodus-capable'], acknowledged: true }]);
    await expect(modal.locator('#halt-device-confirm')).not.toBeChecked();
    await expect(haltButton).toBeDisabled();
    if (viewport.width < 700) {
      await modal.getByRole('button', { name: '< Back', exact: true }).click();
    } else {
      await halt.locator('summary').click();
    }
    await remove.locator('summary').click();
    await expect(modal.locator('#remove-device-list input')).toHaveCount(2);
    const removeButton = modal.locator('#remove-device-run');
    await modal.locator('#remove-device-list input').first().check();
    await expect(removeButton).toBeDisabled();
    await modal.locator('#remove-device-confirm').check();
    await expect(removeButton).toBeEnabled();
    await modal.locator('#remove-device-confirm').uncheck();
    await expect(removeButton).toBeDisabled();
    await page.screenshot({ path: `/private/tmp/halt-remove-${viewport.width}.png` });
  });
}

test('removal shows available devices first and reports the current cleanup step', async ({ page }) => {
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
  await page.route('**/halt-device-list', route => route.fulfill({ json: { devices: [] } }));
  await page.route('**/remove-device-list?include_history=false', route =>
    route.fulfill({ json: { devices: ['nodus-live'], device_details: {} } }));
  let releaseHistory;
  const historyReady = new Promise(resolve => { releaseHistory = resolve; });
  await page.route('**/remove-device-list', async route => {
    await historyReady;
    await route.fulfill({ json: { devices: ['nodus-history', 'nodus-live'], device_details: {} } });
  });
  await page.route('**/remove-device?background=true', async route => {
    expect(route.request().postDataJSON()).toEqual({ device_ids: ['nodus-live'] });
    await route.fulfill({ status: 202, json: { job_id: 'job-1' } });
  });
  let phase = { state: 'running', message: 'Clearing retained MQTT and Home Assistant entries' };
  await page.route('**/remove-device/jobs/job-1', route => route.fulfill({ json: phase }));

  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  const modal = page.locator('#setupPiModal');
  await modal.getByRole('button', { name: 'Device Maintenance', exact: true }).click();
  await modal.locator('[data-runtime-section="device-remove"] summary').click();
  const devices = modal.locator('#remove-device-list');
  const liveDevice = devices.getByRole('checkbox', { name: 'nodus-live' });
  await expect(liveDevice).toBeVisible();
  await expect(devices).toContainText('Checking for devices with saved history');
  await liveDevice.check();
  await modal.locator('#remove-device-confirm').check();
  releaseHistory();
  await expect(devices.getByRole('checkbox', { name: 'nodus-history' })).toBeVisible();
  await expect(liveDevice).toBeChecked();

  const removeButton = modal.locator('#remove-device-run');
  await removeButton.click();
  const toast = page.locator('.remove-device-toast');
  await expect(toast).toContainText(phase.message);
  await expect(removeButton).toBeDisabled();
  phase = { state: 'running', message: 'Deleting saved history for nodus-live (1 of 1)' };
  await expect(toast).toContainText(phase.message);
  phase = { state: 'complete' };
  await expect(toast).toContainText('Removed nodus-live. Reloading dashboard');
});
