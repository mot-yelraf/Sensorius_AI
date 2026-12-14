import {test, expect} from '@playwright/test';

test('dashboard announcement playback and General Settings work below the graphic', async ({page}) => {
  let available = false;
  let playRequests = 0;
  await page.route('**/announcements/availability', route => route.fulfill({json: {available}}));
  await page.route('**/announcements/play', route => {
    playRequests++;
    return available
      ? route.fulfill({status: 202, json: {queued: 2}})
      : route.fulfill({status: 422, json: {detail: 'No enabled announcements.'}});
  });
  await page.goto('/');
  const clock = await page.locator('#update_time').boundingBox();
  const brand = await page.locator('.dashboard-brand-image').boundingBox();
  const megaphone = page.getByRole('button', {name: 'Play announcements'});
  const speaker = await megaphone.boundingBox();
  const gear = page.getByRole('link', {name: 'Open General Settings'});
  const settings = await gear.boundingBox();
  expect(clock.y + clock.height).toBeLessThanOrEqual(brand.y);
  expect(brand.y + brand.height).toBeLessThanOrEqual(speaker.y);
  expect(brand.y + brand.height).toBeLessThanOrEqual(settings.y);
  await expect(megaphone).toBeDisabled();
  await expect(megaphone).toHaveCSS('filter', 'grayscale(1)');
  await megaphone.evaluate(button => button.click());
  expect(playRequests).toBe(0);
  available = true;
  await page.evaluate(() => window.dispatchEvent(new Event('sensorius:announcements-changed')));
  await expect(megaphone).toBeEnabled();
  await megaphone.click();
  await expect.poll(() => playRequests).toBe(1);
  await expect(megaphone).toBeEnabled();
  available = false;
  await megaphone.click();
  await expect.poll(() => playRequests).toBe(2);
  await expect(megaphone).toBeDisabled();
  await expect(page.getByText('No enabled announcements.')).toHaveCount(0);
  await expect(page.locator('#announcementStatus')).toHaveCount(0);
  await gear.click();
  await expect(page.locator('#setupPiModal')).toBeVisible();
});

test('Announce can save and reload ordered speech content without a switch', async ({page}) => {
  let script = {name: 'Voice update', enabled: true, conditions: [
    {type: 'time', start: '08:00', end: '08:05'},
  ], actions: [{type: 'none', executor_switch_id: '__system__'}]};
  const saves = [];
  await page.route('**/announcements/availability', route => route.fulfill({
    json: {available: script.enabled && script.actions.some(action => action.type === 'announce')},
  }));
  await page.route('**/sensor-directory', route => route.fulfill({json: [{id: 'greenhouse', label: 'Greenhouse'}]}));
  await page.route('**/sensor-metrics?*', route => route.fulfill({json: {Temperature: {unit: '°C'}}}));
  await page.route('**/automation-context', route => route.fulfill({json: {
    actors: [], email_enabled: false, executor_switch_id: '__system__',
  }}));
  await page.route('**/advanced/automations?*', route => route.fulfill({json: {
    items: [{rule_id: 'voice', enabled: true, script_json: JSON.stringify(script)}],
  }}));
  await page.route('**/submit-advanced-trigger', route => {
    script = JSON.parse(route.request().postDataJSON().script_json);
    saves.push(script);
    return route.fulfill({json: {ok: true, rule_id: 'voice'}});
  });
  await page.goto('/');
  const megaphone = page.getByRole('button', {name: 'Play announcements'});
  await expect(megaphone).toBeDisabled();
  await page.getByRole('link', {name: 'Open General Settings'}).click();
  const modal = page.locator('#setupPiModal');
  await modal.getByRole('button', {name: 'Automations', exact: true}).click();
  await modal.locator('.automation-group[data-group="Other"] > summary').click();
  await modal.getByText('Voice update', {exact: true}).click();

  await modal.getByRole('combobox', {name: 'Actors'}).selectOption('announce');
  const editor = modal.getByRole('group', {name: 'What to announce'});
  await editor.getByRole('textbox', {name: 'Message to speak'}).fill('Good morning');
  await editor.getByRole('button', {name: 'Add item'}).click();
  await editor.getByRole('combobox', {name: 'Announcement item type'}).last().selectOption('sensor');
  await editor.getByRole('combobox', {name: 'Announcement sensor'}).selectOption('greenhouse');
  await editor.getByRole('combobox', {name: 'Announcement metric'}).selectOption('Temperature');
  await editor.getByRole('button', {name: 'Move announcement item up'}).last().click();
  await modal.locator('#btnSetAutomation').click();

  await expect.poll(() => saves.length).toBe(1);
  await expect(megaphone).toBeEnabled();
  expect(saves[0].actions).toEqual([{type: 'announce', items: [
    {type: 'sensor', sensor: 'greenhouse', metric: 'Temperature'},
    {type: 'message', text: 'Good morning'},
  ]}]);
  await expect(editor.getByRole('combobox', {name: 'Announcement item type'}).first()).toHaveValue('sensor');
  await expect(editor.getByRole('combobox', {name: 'Announcement metric'})).toHaveValue('Temperature');
});

test('a switch transition trigger saves and reloads its channel and direction', async ({page}) => {
  const key = 'sw1::S1-test';
  let script = {name: 'Fan status', enabled: true, conditions: [
    {type: 'time', start: '08:00', end: '08:05'},
  ], actions: [{type: 'announce', items: [{type: 'switch', switch_key: key}]}]};
  const saves = [];
  await page.route('**/sensor-directory', route => route.fulfill({status: 503}));
  await page.route('**/automation-context', route => route.fulfill({json: {
    actors: [{value: key, label: 'Fan'}], email_enabled: false, executor_switch_id: '__system__',
  }}));
  await page.route('**/advanced/automations?*', route => route.fulfill({json: {
    items: [{rule_id: 'fan-status', enabled: true, script_json: JSON.stringify(script)}],
  }}));
  await page.route('**/submit-advanced-trigger', route => {
    script = JSON.parse(route.request().postDataJSON().script_json);
    saves.push(script);
    return route.fulfill({json: {ok: true, rule_id: 'fan-status'}});
  });
  await page.goto('/');
  await page.getByRole('link', {name: 'Open General Settings'}).click();
  const modal = page.locator('#setupPiModal');
  await modal.getByRole('button', {name: 'Automations', exact: true}).click();
  await modal.locator('.automation-group[data-group="Other"] > summary').click();
  await modal.getByText('Fan status', {exact: true}).click();

  await modal.getByRole('combobox', {name: 'Type', exact: true}).selectOption('switch_change');
  await modal.getByRole('combobox', {name: 'Switch', exact: true}).selectOption(key);
  await modal.getByRole('combobox', {name: 'When', exact: true}).selectOption('off');
  await modal.locator('#btnSetAutomation').click();
  await expect.poll(() => saves.length).toBe(1);
  expect(saves[0].conditions).toEqual([{type: 'switch_change', switch_key: key, direction: 'off'}]);
  await expect(modal.getByRole('combobox', {name: 'Switch', exact: true})).toHaveValue(key);
  await expect(modal.getByRole('combobox', {name: 'When', exact: true})).toHaveValue('off');
});
