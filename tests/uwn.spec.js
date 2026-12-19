import { test, expect } from '@playwright/test';

test('UWN battery status appears between the connection dot and sensor ID', async ({ page }) => {
  const sid = 'uwn-e037c5';
  let batteries = { [sid]: 'OK' };
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
  await page.route('**/*json_only=true*', route => route.fulfill({ json: {
    available: [sid], values: { [sid]: { Temperature_F: 70 } }, timestamps: {}, stats: {},
    statuses: { [sid]: 'online' }, battery_statuses: batteries,
  } }));
  await page.goto(`/?station=${sid}&battery=OK`);
  const header = page.locator(`#${sid}_header`);
  const icon = header.locator(`#${sid}_statusdot + #${sid}_battery`);
  await expect(icon).toHaveAttribute('alt', 'Battery Status: OK');
  const refresh = () => page.evaluate(() => window.updateGauges({ ignoreVisibility: true, ignoreModal: true }));
  batteries = { [sid]: 'LOW' };
  await refresh();
  await expect(icon).toHaveAttribute('src', '/ui_static/icons/battery-low.svg');
  batteries = { [sid]: 'UNKNOWN' };
  await refresh();
  await expect(icon).toHaveAttribute('src', '/ui_static/icons/battery-unknown.svg');
  batteries = {};
  await refresh();
  await expect(icon).toHaveCount(0);
  batteries = { [sid]: 'OK' };
  await refresh();
  await expect(icon).toHaveAttribute('src', '/ui_static/icons/battery-ok.svg');
});

test('Add Device discovers UWN sensors, saves a selection, and configures the node', async ({ page }) => {
  const nodeUrl = 'http://weathernode.test';
  let saved;
  let configured;
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
  await page.route('**/uwn/status', route => route.fulfill({ json: { enabled: false, message: 'UWN polling is disabled.' } }));
  await page.route('**/uwn/discover', route => {
    expect(route.request().postDataJSON()).toEqual({ node_url: nodeUrl });
    return route.fulfill({ json: {
      ok: true, name: 'Garden', firmware: '4.1.6', unit_system: 'metric', cycle_sec: 30,
      sensors: [
        { internal_id: 'l12abcd', sensor_id: 'UWN-12ABCD', name: 'Outdoor array' },
        { internal_id: 'a7', sensor_id: 'UWN-A7', name: 'Greenhouse' },
      ],
    } });
  });
  await page.route('**/uwn/save', route => {
    saved = route.request().postDataJSON();
    return route.fulfill({ json: { ok: true, enabled: saved.enabled } });
  });
  await page.route('**/uwn/configure', route => {
    configured = route.request().postDataJSON();
    return route.fulfill({ json: { ok: true } });
  });

  await page.goto('/');
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  const modal = page.locator('#setupPiModal');
  await modal.getByRole('button', { name: 'Add Device', exact: true }).click();
  await modal.locator('#add-weather-section > summary').click();
  const section = modal.locator('#add-uwn-section');
  await section.locator(':scope > summary').click();
  await expect(section.getByRole('status')).toHaveText('UWN polling is disabled.');
  const cells = section.locator('#uwn-setup-grid > *');
  const positions = () => cells.evaluateAll(elements => elements.map(element => {
    const { left, top } = element.getBoundingClientRect();
    return { left, top };
  }));
  const [url, discovery, sensors, settings] = await positions();
  expect(url.top).toBe(discovery.top);
  expect(sensors.top).toBe(settings.top);
  expect(url.left).toBe(sensors.left);
  expect(discovery.left).toBe(settings.left);
  expect(discovery.left).toBeGreaterThan(url.left);
  expect(sensors.top).toBeGreaterThan(url.top);
  const retrievalInterval = cells.nth(3).getByLabel('Data Retrieval Interval (seconds)');
  await expect(retrievalInterval).toHaveValue('60');
  const settingsSummary = section.locator('#uwn-node-settings > summary');
  await settingsSummary.click();
  await expect(section.getByText('Find the node to load its settings.')).toBeVisible();
  await expect(section.getByLabel('Measurement cycle (seconds)')).toBeHidden();
  await settingsSummary.click();
  await section.getByLabel('Node URL').fill(nodeUrl);
  await section.getByRole('button', { name: 'Find UWN Sensors' }).click();
  await expect(section.locator('#uwn-node-info')).toHaveText('Garden · 4.1.6');
  await section.getByRole('checkbox', { name: /UWN-12ABCD/ }).check();
  await expect(section.getByRole('checkbox', { name: /UWN-A7/ })).not.toBeChecked();
  await retrievalInterval.fill('120');
  await section.getByRole('checkbox', { name: 'Enable UWN Polling' }).check();
  await section.getByRole('button', { name: 'Save UWN Sensors' }).click();
  await expect(section.getByRole('status')).toContainText('UWN sensors saved');
  expect(saved).toEqual({ node_url: nodeUrl, enabled: true, selected_ids: ['l12abcd'], poll_interval_sec: 120 });

  await settingsSummary.click();
  await expect(section.getByLabel('Measurement cycle (seconds)')).toHaveValue('30');
  await section.getByLabel('Measurement cycle (seconds)').fill('60');
  await section.getByLabel('Node units').selectOption('imperial');
  await section.getByLabel('Node admin password').fill('test-password');
  await section.getByRole('button', { name: 'Apply Node Settings' }).click();
  await expect(section.getByRole('status')).toHaveText('Node settings applied and verified.');
  expect(configured).toEqual({ node_url: nodeUrl, cycle_sec: 60, unit_system: 'imperial', password: 'test-password' });
  await expect(section.getByLabel('Node admin password')).toHaveValue('');

  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  await modal.getByRole('button', { name: 'Add Device', exact: true }).click();
  await modal.locator('#add-weather-section > summary').click();
  await section.locator(':scope > summary').click();
  await expect(retrievalInterval).toBeVisible();
  const stacked = await positions();
  for (const [index, cell] of stacked.entries()) {
    expect(cell.left).toBe(stacked[0].left);
    if (index) expect(cell.top).toBeGreaterThan(stacked[index - 1].top);
  }
});
