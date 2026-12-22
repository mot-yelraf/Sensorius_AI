import { test, expect } from '@playwright/test';

test('all settings sections start collapsed and reset when the runtime changes', async ({ page }) => {
  let runtime = 'before-restart';
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
  await page.route('**/advanced/status', route => route.fulfill({ json: {
    runtime_instance_id: runtime, restart_enabled: false,
  } }));
  await page.goto('/');
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  const modal = page.locator('#setupPiModal');
  const openSections = modal.locator('details[open]');
  await expect(modal.locator('details')).toHaveCount(31);
  await expect(openSections).toHaveCount(0);
  const advanced = modal.getByRole('button', { name: 'Advanced', exact: true });
  await advanced.click();
  await expect.poll(() => page.evaluate(() => window.__sensoriusExpandableSectionState.runtimeInstanceId)).toBe(runtime);
  await modal.getByRole('button', { name: 'General Settings', exact: true }).click();
  await modal.locator('[data-runtime-section="system-display"] > summary').click();
  await modal.locator('[data-runtime-section="display-dashboard-theme"] > summary').click();
  const display = modal.locator('[data-runtime-section="system-display"]');
  await expect(display.getByLabel('Announcement voice')).toHaveCount(0);
  const notifications = modal.locator('[data-runtime-section="system-notifications"]');
  await notifications.locator(':scope > summary').click();
  await expect(notifications.locator('details[open]')).toHaveCount(0);
  const email = notifications.locator('[data-runtime-section="notification-email"]');
  const voice = notifications.locator('[data-runtime-section="notification-announcements"]');
  await email.getByText('Notifications', { exact: true }).click();
  await expect(email.getByRole('button', { name: 'Send Test Email' })).toBeVisible();
  await email.getByText('Notifications', { exact: true }).click();
  await expect(email.getByRole('button', { name: 'Send Test Email' })).toBeHidden();
  await voice.getByText('Announcements', { exact: true }).click();
  await expect(voice.getByRole('button', { name: 'Test host audio' })).toBeVisible();
  const [selector, preview, host] = await Promise.all([
    voice.getByLabel('Announcement voice').boundingBox(),
    voice.getByRole('button', { name: 'Preview voice' }).boundingBox(),
    voice.getByRole('button', { name: 'Test host audio' }).boundingBox(),
  ]);
  expect(preview.y - (selector.y + selector.height)).toBeGreaterThanOrEqual(12);
  expect(Math.abs((preview.x + host.x + host.width) / 2 - (selector.x + selector.width / 2))).toBeLessThan(2);
  await modal.getByRole('button', { name: 'Add Device', exact: true }).click();
  for (const id of ['add-nodus-section', 'add-weather-section', 'add-acurite-section', 'add-uwn-section',
    'add-ecowitt-section', 'ecowitt-sensors-section', 'ecowitt-switches-section']) {
    await modal.locator(`#${id} > summary`).click();
  }
  await modal.getByRole('button', { name: 'Device Maintenance', exact: true }).click();
  await modal.locator('[data-runtime-section="device-update"] > summary').click();
  await expect(openSections).toHaveCount(12);
  await advanced.click();
  await expect(openSections).toHaveCount(12);
  runtime = 'after-restart';
  await advanced.click();
  await expect.poll(() => page.evaluate(() => window.__sensoriusExpandableSectionState.runtimeInstanceId)).toBe(runtime);
  await expect(openSections).toHaveCount(0);
  await page.reload();
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  await expect(page.locator('#setupPiModal details[open]')).toHaveCount(0);
});
