import { test, expect } from '@playwright/test';

for (const width of [1440, 390]) {
  test(`AcuRite setup saves console selection and reports errors at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 1000 });
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
    await page.route('**/ecowitt/status', route => route.fulfill({ json: { enabled: false, inventory: [] } }));
    await page.route('**/acurite/status', route => route.fulfill({ json: {
      model: '01536', enabled: false, state: 'disabled', label: 'AcuRite USB', poll_interval_sec: 60,
    } }));
    let saved;
    let rejected = false;
    await page.route('**/acurite/save', route => {
      saved = route.request().postDataJSON();
      return route.fulfill({ status: rejected ? 400 : 200, json: rejected
        ? { ok: false, error: 'Data retrieval interval must be 60–3600 seconds.' }
        : { ok: true, enabled: saved.enabled } });
    });
    await page.route('**/acurite/disable', route => route.fulfill({ json: { ok: true, enabled: false } }));
    await page.goto('/');
    await page.getByRole('link', { name: 'Open General Settings' }).click();
    const modal = page.locator('#setupPiModal');
    await modal.getByRole('button', { name: 'Add Device', exact: true }).click();
    await modal.locator('#add-weather-section > summary').click();
    await modal.locator('#add-acurite-section summary').click();
    await expect(modal.locator('#add-acurite-section')).not.toContainText('USB data requests follow this interval.');
    await expect(modal.locator('#acurite-mode-help')).toHaveCount(0);
    await modal.locator('#acurite-model').selectOption('02032');
    await modal.locator('#acurite-usb-serial').fill('console-123');
    await modal.locator('#acurite-poll-interval').fill('300');
    await expect(modal.locator('#acurite-enabled')).not.toBeChecked();
    await modal.locator('#acurite-enabled').check();
    await modal.locator('#btn-acurite-save').click();
    await expect(modal.locator('#acurite-status')).toContainText('Console saved');
    await expect(modal.locator('#acurite-summary-status')).toHaveText('Waiting for observations');
    expect(saved).toEqual({ enabled: true, model: '02032', usb_serial: 'console-123', poll_interval_sec: '300' });
    await modal.locator('#acurite-enabled').uncheck();
    await expect(modal.locator('#acurite-summary-status')).toHaveText('Waiting for observations');
    await modal.locator('#btn-acurite-save').click();
    await expect(modal.locator('#acurite-status')).toContainText('historical readings retained');
    await expect(modal.locator('#acurite-summary-status')).toHaveText('Disabled · history retained');
    expect(saved.enabled).toBe(false);
    rejected = true;
    await modal.locator('#btn-acurite-save').click();
    await expect(modal.locator('#acurite-status')).toContainText('60–3600');
    await expect(modal.locator('#acurite-summary-status')).toHaveText('Disabled · history retained');
    await expect(modal.locator('#btn-acurite-save')).toBeEnabled();
    await page.screenshot({ path: testInfo.outputPath(`acurite-setup-${width}.png`), fullPage: true });
  });
}

for (const width of [1440, 390]) {
  test(`Wireless Devices groups console setup and supports Davis and Oregon at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 1000 });
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
    const saved = {};
    let rejected = false;
    await page.route('**/ecowitt/status', route => route.fulfill({ json: { enabled: true, observation_fresh: true } }));
    await page.route('**/uwn/status', route => route.fulfill({ json: { enabled: true, reporting_ids: ['UWN-8FDA98'] } }));
    await page.route('**/acurite/status', route => route.fulfill({ json: {
      enabled: true, state: 'offline', connected: true, observation_fresh: false,
    } }));
    for (const kind of ['davis', 'oregon']) {
      await page.route(`**/${kind}/status`, route => route.fulfill({ json: {
        enabled: false, state: 'disabled', port: '/dev/cu.usbserial-test', baud_rate: 19200,
        model: 'WMR100', usb_serial: '', poll_interval_sec: 60,
      } }));
      await page.route(`**/${kind}/save`, route => {
        saved[kind] = route.request().postDataJSON();
        return route.fulfill({ status: rejected ? 400 : 200, json: rejected
          ? { ok: false, error: 'Invalid console configuration.' } : { ok: true } });
      });
      await page.route(`**/${kind}/disable`, route => route.fulfill({ json: { ok: true } }));
    }
    await page.goto('/');
    await page.getByRole('link', { name: 'Open General Settings' }).click();
    const modal = page.locator('#setupPiModal');
    await modal.getByRole('button', { name: 'Add Device', exact: true }).click();
    await expect(modal.locator('#pane-add > .integrations-list > details > summary')).toHaveText(['Nodus Device', 'Wireless Devices']);
    const weather = modal.locator('#add-weather-section');
    await expect(weather.locator('[data-mobile-title]')).toHaveText([
      'Ecowitt Gateway', 'Universal Weather Node', 'AcuRite USB Console', 'Davis Vue USB Console', 'Oregon Scientific USB Console',
    ]);
    if (width < 700) {
      await expect(modal.locator('#add-davis-section > summary')).toBeHidden();
      await weather.locator(':scope > summary').click();
      await modal.getByRole('button', { name: '< Back', exact: true }).click();
    }
    await expect(modal.locator('#add-davis-section > summary')).toBeHidden();
    await weather.locator(':scope > summary').click();
    for (const [kind, status] of Object.entries({
      ecowitt: 'Receiving fresh observations',
      uwn: 'Receiving fresh observations',
      acurite: 'Waiting for observations',
      davis: 'Disabled · history retained',
      oregon: 'Disabled · history retained',
    })) {
      const badge = modal.locator(`#${kind}-summary-status`);
      await expect(badge).toBeVisible();
      await expect(badge).toHaveText(status);
      const section = modal.locator(`#add-${kind}-section`);
      await expect(section).not.toHaveAttribute('open');
      const bounds = await badge.boundingBox();
      const rowBounds = await section.boundingBox();
      expect(bounds.x + bounds.width).toBeLessThanOrEqual(rowBounds.x + rowBounds.width);
    }
    await page.screenshot({ path: testInfo.outputPath(`weather-station-status-${width}.png`) });
    for (const kind of ['davis', 'oregon']) {
      await modal.locator(`#add-${kind}-section > summary`).click();
      if (width < 700) {
        await expect(modal.locator('.mobile-settings-title')).toHaveText(
          kind === 'davis' ? 'Davis Vue USB Console' : 'Oregon Scientific USB Console',
        );
      }
      if (kind === 'davis') {
        await modal.locator('#davis-port').fill('/dev/cu.usbserial-123');
        await modal.locator('#davis-baud-rate').selectOption('9600');
      } else {
        await expect(modal.locator('label[for="oregon-poll-interval"]')).toHaveText('Snapshot interval (seconds)');
        await expect(modal.locator('#add-oregon-section')).not.toContainText('Incoming USB reports are received continuously.');
        await modal.locator('#oregon-model').selectOption('WMR88A');
        await modal.locator('#oregon-usb-serial').fill('oregon-123');
      }
      await modal.locator(`#${kind}-poll-interval`).fill('300');
      await expect(modal.locator(`#${kind}-enabled`)).not.toBeChecked();
      await modal.locator(`#${kind}-enabled`).check();
      await modal.locator(`#btn-${kind}-save`).click();
      await expect(modal.locator(`#${kind}-status`)).toContainText('Console saved');
      expect(saved[kind]).toEqual(kind === 'davis'
        ? { enabled: true, port: '/dev/cu.usbserial-123', baud_rate: '9600', poll_interval_sec: '300' }
        : { enabled: true, model: 'WMR88A', usb_serial: 'oregon-123', poll_interval_sec: '300' });
      await modal.locator(`#${kind}-enabled`).uncheck();
      await modal.locator(`#btn-${kind}-save`).click();
      await expect(modal.locator(`#${kind}-status`)).toContainText('historical readings retained');
      expect(saved[kind].enabled).toBe(false);
      rejected = true;
      await modal.locator(`#btn-${kind}-save`).click();
      await expect(modal.locator(`#${kind}-status`)).toContainText('Invalid console configuration');
      await expect(modal.locator(`#btn-${kind}-save`)).toBeEnabled();
      rejected = false;
      await page.screenshot({ path: testInfo.outputPath(`${kind}-setup-${width}.png`), fullPage: false });
      if (width < 700) await modal.getByRole('button', { name: '< Back', exact: true }).click();
      else {
        await modal.locator(`#add-${kind}-section > summary`).focus();
        await modal.locator(`#add-${kind}-section > summary`).press('Enter');
      }
      await expect(modal.locator(`#${kind}-poll-interval`)).toBeHidden();
    }
  });
}

for (const enabled of [false, true]) {
  test(`Wireless Devices checkboxes restore saved enabled=${enabled}`, async ({ page }) => {
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
    for (const kind of ['ecowitt', 'acurite', 'davis', 'oregon']) {
      await page.route(`**/${kind}/status`, route => route.fulfill({ json: {
        enabled, inventory: [], ...(kind === 'davis' ? {port: '/dev/cu.usbserial-test'} : {}),
        ...(kind === 'acurite' ? {state: 'offline', connected: false} : {}),
      } }));
    }
    await page.route('**/uwn/status', route => route.fulfill({ status: 503 }));
    let disabled = false;
    await page.route('**/ecowitt/disable', route => {
      disabled = true;
      return route.fulfill({ json: { ok: true } });
    });
    await page.goto('/');
    await page.getByRole('link', { name: 'Open General Settings' }).click();
    const modal = page.locator('#setupPiModal');
    await modal.getByRole('button', { name: 'Add Device', exact: true }).click();
    for (const kind of ['ecowitt', 'acurite', 'davis', 'oregon']) {
      await expect(modal.locator(`#${kind}-enabled`)).toBeChecked({ checked: enabled });
    }
    await modal.locator('#add-weather-section > summary').click();
    await expect(modal.locator('#uwn-summary-status')).toHaveText('Status unavailable');
    await expect(modal.locator('#acurite-summary-status')).toHaveText(enabled ? 'Offline' : 'Disabled · history retained');
    await modal.locator('#add-ecowitt-section > summary').click();
    await modal.locator('#ecowitt-enabled').uncheck();
    await modal.locator('#btn-ecowitt-save').click();
    await expect.poll(() => disabled).toBe(true);
    await expect(modal.locator('#ecowitt-status')).toContainText('polling disabled');
    await expect(modal.locator('#ecowitt-summary-status')).toHaveText('Disabled · history retained');
  });
}
