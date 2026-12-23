import { test, expect } from '@playwright/test';

const sid = 'ecowitt-2257';
const discovery = {
  gateway_url: 'http://gateway.test', gateway_model: 'GW1200A_V1.0.0',
  inventory: [
    { id: 'AB12', name: 'Weather array', reporting: true },
    { id: 'AB13', name: 'Temperature sensor', reporting: true },
    ...Array.from({ length: 5 }, (_, index) => ({
      id: `BB${index}`, name: `Garden ${index}`, model: index === 0 ? 'WH51' : 'WH52',
      channel: index + 1, reporting: index !== 4,
    })),
  ],
  weather_sensor_ids: ['AB12', 'AB13'],
  soil_sensor_ids: ['BB0', 'BB1', 'BB2', 'BB3'], soil_interval_sec: 1800,
  smart_plugs: [{ id: 2257, model: 2, online: true }, { id: 2258, model: 2, online: false }],
  smart_plug_ids: [2257],
  live_metric_count: 9, poll_interval_sec: 300, smart_plug_interval_sec: 30,
};

for (const width of [1280, 390]) test(`GW1200 discovery selects weather sensors, probes, and plugs at ${width}px`, async ({ page }, testInfo) => {
  await page.setViewportSize({ width, height: 900 });
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
  await page.route('**/ecowitt/status', route => route.fulfill({ json: { ...discovery, enabled: true, label: 'Online' } }));
  await page.route('**/ecowitt/discover', route => route.fulfill({ json: discovery }));
  let saved;
  let disabled = false;
  await page.route("**/ecowitt/disable", route => {
    disabled = true;
    return route.fulfill({ json: { ok: true } });
  });
  await page.route('**/ecowitt/save', route => {
    saved = route.request().postDataJSON();
    return route.fulfill({ json: { ...discovery, ...saved } });
  });
  await page.goto('/');
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  const modal = page.locator('#setupPiModal');
  await modal.getByRole('button', { name: 'Add Device', exact: true }).click();
  await modal.locator('#add-weather-section > summary').click();
  await modal.locator('#add-ecowitt-section > summary').click();
  await expect(modal.locator('#ecowitt-enabled')).toBeChecked();
  await expect(modal.locator('#ecowitt-sensors-section')).toHaveJSProperty('open', false);
  await expect(modal.locator('#ecowitt-switches-section')).toHaveJSProperty('open', false);
  await modal.getByRole('button', { name: 'Find Devices', exact: true }).click();
  const sensorSummary = modal.getByText('Discovered GW Sensors', { exact: true });
  const switchSummary = modal.getByText('Discovered Switches', { exact: true });
  await expect(sensorSummary).toBeVisible();
  await expect(switchSummary).toBeVisible();
  await expect(sensorSummary).toHaveCSS('font-size', '14.4px');
  expect(await sensorSummary.evaluate(element => getComputedStyle(element, '::before').display)).toBe('block');
  const weatherList = modal.locator('#ecowitt-sensor-list');
  const soilList = modal.locator('#ecowitt-soil-list');
  await expect(weatherList.getByRole('listitem')).toHaveCount(2);
  await expect(weatherList).toContainText('Weather array — Ecowitt-AB12');
  await expect(soilList.getByRole('listitem')).toHaveCount(5);
  await expect(soilList).toContainText('Ecowitt-BB1');
  const layout = await modal.locator('#add-ecowitt-section').evaluate(section => {
    const controls = id => section.querySelector(id).getBoundingClientRect();
    const field = id => section.querySelector(id).closest('.field-stack').getBoundingClientRect();
    return [
      [controls('#ecowitt-gateway-url'), controls('#btn-ecowitt-find')],
      [field('#ecowitt-sensor-list'), field('#ecowitt-polling-interval')],
      [field('#ecowitt-soil-list'), field('#ecowitt-soil-interval')],
      [controls('#ecowitt-smart-plug-list'), field('#ecowitt-smart-plug-interval')],
      [controls('#ecowitt-status'), controls('#btn-ecowitt-save')],
    ].map(([result, control]) => ({ right: result.right, controlX: control.x, controlY: control.y, y: result.y }));
  });
  for (const [index, row] of layout.entries()) {
    if (index) expect(row.y).toBeGreaterThan(layout[index - 1].y);
    if (width > 700) expect(row.controlX).toBeGreaterThan(row.right);
    else expect(row.controlY).toBeGreaterThan(row.y);
  }
  await page.screenshot({ path: testInfo.outputPath('ecowitt-discovery.png'), fullPage: true });
  await weatherList.getByRole('checkbox', { name: /Weather array/ }).uncheck();
  const fifthProbe = modal.getByRole('checkbox', { name: /WH52 · CH 5/ });
  await fifthProbe.check();
  await modal.getByRole('checkbox', { name: /2257 — online/ }).uncheck();
  await modal.getByRole('checkbox', { name: /2258 — offline/ }).check();
  await modal.getByRole('button', { name: 'Find Devices', exact: true }).click();
  await expect(modal.getByRole('checkbox', { name: /2258 — offline/ })).toBeChecked();
  await expect(modal.locator('#ecowitt-soil-interval')).toHaveValue('1800');
  await modal.locator('#ecowitt-soil-interval').fill('3600');
  await expect(modal.locator('#ecowitt-smart-plug-list [role="listitem"]')).toHaveCount(2);
  await expect(modal.locator('#ecowitt-smart-plug-list')).toContainText('2258 — offline');
  await switchSummary.click();
  await expect(modal.locator('#ecowitt-smart-plug-list')).toBeHidden();
  await expect(weatherList).toBeVisible();
  await expect(soilList).toBeVisible();
  await switchSummary.click();
  await modal.locator('#ecowitt-smart-plug-interval').fill('15');
  await sensorSummary.click();
  await expect(weatherList).toBeHidden();
  await expect(soilList).toBeHidden();
  await modal.getByRole('button', { name: 'Save Gateway', exact: true }).click();
  await expect.poll(() => saved?.smart_plug_interval_sec).toBe('15');
  expect(saved.soil_interval_sec).toBe('3600');
  expect(saved.weather_sensor_ids).toEqual(['AB13']);
  expect(saved.soil_sensor_ids).toEqual(['BB0', 'BB1', 'BB2', 'BB3', 'BB4']);
  expect(saved.smart_plug_ids).toEqual([2258]);
  expect(saved.enabled).toBe(true);
  await modal.locator('#ecowitt-enabled').uncheck();
  await modal.getByRole('button', { name: 'Save Gateway', exact: true }).click();
  await expect.poll(() => disabled).toBe(true);
  await expect(modal.locator('#ecowitt-status')).toContainText('polling disabled');
});

test('AC1100 uses switch card, canonical toggle key, and event list', async ({ page }, testInfo) => {
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
  let offline = false;
  await page.route('**/switch-status-update', route => route.fulfill({ json: offline ? {
    [`${sid}-1::Plug`]: { state: true, online: false, confirmed: true, error: 'AC1100 is offline at the gateway.' },
  } : {} }));
  let toggleUrl;
  let confirmToggle;
  const confirmation = new Promise(resolve => { confirmToggle = resolve; });
  await page.route('**/switch/toggle?**', async route => {
    toggleUrl = new URL(route.request().url());
    await confirmation;
    return route.fulfill({ json: { state: true, switch_id: sid, label: 'Plug', time: '', events: ['On 2026-09-10 12:00:00 (manual)'] } });
  });
  await page.goto('/ac1100-fixture');
  const toggle = page.locator(`button[data-switch-id="${sid}"][data-switch-name="Plug"]`);
  await expect(toggle).toHaveText('Off');
  await expect(page.locator('.ecowitt-plug-status')).toHaveText('Online');
  await expect(page.locator('.switch-device-title')).toHaveText('Ecowitt-2257 Greenhouse');
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-busy', 'true');
  await expect(toggle).toHaveText('Off');
  await expect(page.locator('.switch-command-status')).toBeEmpty();
  confirmToggle();
  await expect(toggle).toHaveText('On');
  await expect(toggle).toBeEnabled();
  await expect(page.locator('.switch-command-status')).toBeEmpty();
  expect(toggleUrl.searchParams.get('switch_key')).toBe(`${sid}-1::Plug`);
  await expect(page.locator('.switch-events-list li')).toHaveAttribute('data-raw-event', 'On 2026-09-10 12:00:00 (manual)');
  await expect(page.locator('.switch-history-plot canvas')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('ac1100-switch.png'), fullPage: true });
  offline = true;
  await expect(page.locator('.ecowitt-plug-status')).toHaveText('Offline');
  await expect(toggle).toHaveText('On');
});

test('renaming an AC1100 updates the switch row and keeps the device ID in the title', async ({ page }) => {
  const renamedDevice = 'ecowitt-2258';
  const savedName = "Dad's Lamp";
  let name = '';
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
  await page.route('**/ac1100-fixture?**', route => {
    const url = new URL(route.request().url());
    if (name) url.searchParams.set('switch_name', name);
    return route.continue({ url: url.href });
  });
  await page.route('**/submit-switch-settings', route => {
    const body = new URLSearchParams(route.request().postData());
    expect(body.get('switch_id')).toBe(renamedDevice);
    name = body.get('SWITCH_1_LABEL');
    return route.fulfill({ json: { ok: true, switch_name_changed: true, switch_tile_style_map: {} } });
  });
  await page.goto('/ac1100-fixture?plug_id=2258');
  const title = page.locator('.switch-device-title');
  await expect(title).toHaveText('Ecowitt-2258 Greenhouse');
  await expect(page.locator('.switch-table tbody tr > td').first()).toHaveText('Plug');
  await title.getByRole('link', { name: /open ecowitt-2258 settings/i }).click();
  const modal = page.locator('#switchSettingsModal');
  await modal.getByRole('textbox', { name: 'Switch name' }).fill(savedName);
  await Promise.all([
    page.waitForNavigation(),
    modal.getByRole('button', { name: 'Save', exact: true }).click(),
  ]);
  await expect(title).toHaveText('Ecowitt-2258 Greenhouse');
  await expect(page.locator('.switch-table tbody tr > td').first()).toHaveText(savedName);
  const switchKey = `${renamedDevice}-1::${savedName}`;
  const toggle = page.getByRole('switch', { name: savedName });
  await expect(toggle).toHaveAttribute('data-switch-key', switchKey);
  await page.route('**/switch/toggle?**', route => {
    const params = new URL(route.request().url()).searchParams;
    expect(params.get('switch_key')).toBe(switchKey);
    return route.fulfill({ json: { state: true, switch_id: renamedDevice, label: savedName } });
  });
  await toggle.click();
  await expect(toggle).toHaveText('On');
});
