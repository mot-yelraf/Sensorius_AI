import { test, expect } from '@playwright/test';

test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

test.beforeEach(async ({ page }) => {
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
  await page.goto('/', { waitUntil: 'domcontentloaded' });
});

async function openGeneral(page) {
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  await expect(page.locator('#setupPiModal')).toBeVisible();
  return page.locator('#setupPiModal');
}

async function assertFits(root) {
  expect(await root.evaluate(element => {
    const body = element.querySelector('.system-settings-body, .modal-body');
    return body.scrollWidth <= body.clientWidth + 1;
  })).toBe(true);
}

test('mobile General Settings drills down, preserves edits, and saves within the section', async ({ page }) => {
  const dashboardWidth = await page.evaluate(() => innerWidth);
  const root = await openGeneral(page);
  const back = root.getByRole('button', { name: '< Back', exact: true });
  await expect(root.locator('.system-settings-content')).toBeHidden();
  await expect(back).toBeHidden();
  await root.getByRole('button', { name: 'General Settings', exact: true }).tap();
  await expect(root.locator('#systemSettingsMenu')).toBeHidden();
  await expect(root.locator('#astral_lat')).toBeHidden();
  await root.locator('summary').filter({ hasText: /^Astral$/ }).tap();
  await root.locator('#astral_lat').fill('39.75');
  await expect(root.locator('summary').filter({ hasText: /^Display$/ })).toBeHidden();
  await assertFits(root);
  await back.tap();
  await root.locator('summary').filter({ hasText: /^Astral$/ }).tap();
  await expect(root.locator('#astral_lat')).toHaveValue('39.75');
  let saved;
  await page.route('**/submit-pi-setup', async route => {
    saved = route.request().postData();
    await route.fulfill({ json: { status: 'ok' } });
  });
  await root.locator('[data-runtime-section="system-astral"]').getByRole('button', { name: 'Save', exact: true }).tap();
  await expect.poll(() => saved).toContain('39.75');
  await back.tap();
  await back.tap();
  await expect(root.locator('#systemSettingsMenu')).toBeVisible();
  await root.getByRole('button', { name: 'Edit Locations', exact: true }).tap();
  await expect(root.locator('#pane-locations')).toBeVisible();
  await back.tap();
  await root.getByRole('button', { name: 'Close General Settings' }).tap();
  await expect.poll(() => page.evaluate(() => innerWidth)).toBe(dashboardWidth);
  await openGeneral(page);
  await expect(root.locator('.system-settings-content')).toBeHidden();
});

test('Astral coordinates sync with degrees, minutes, seconds, and direction', async ({ page }) => {
  const submissions = [];
  await page.route('**/submit-pi-setup', async route => {
    const body = new URLSearchParams(route.request().postData());
    submissions.push(body);
    await route.fulfill({ json: { ok: true, astral: body.get('astral_lat') ? null : {
      ok: true, lat: 32.79, lon: -108.2749,
    } } });
  });
  const root = await openGeneral(page);
  await root.getByRole('button', { name: 'General Settings', exact: true }).tap();
  await root.locator('summary').filter({ hasText: /^Astral$/ }).tap();
  const latitude = root.getByRole('group', { name: 'Latitude', exact: true });
  const longitude = root.getByRole('group', { name: 'Longitude', exact: true });
  const latDecimal = root.locator('#astral_lat');
  const lonDecimal = root.locator('#astral_lon');
  const save = root.locator('[data-runtime-section="system-astral"]').getByRole('button', { name: 'Save', exact: true });
  await latDecimal.fill('32.790000');
  await lonDecimal.fill('-108.274900');
  await expect(latitude.getByRole('textbox', { name: 'Degrees' })).toHaveValue('32');
  await expect(latitude.getByRole('textbox', { name: 'Minutes' })).toHaveValue('47');
  await expect(latitude.getByRole('textbox', { name: 'Seconds' })).toHaveValue('24');
  await expect(longitude.getByRole('textbox', { name: 'Degrees' })).toHaveValue('108');
  await expect(longitude.getByRole('textbox', { name: 'Seconds' })).toHaveValue('30');
  await expect(longitude.getByRole('combobox', { name: 'Direction' })).toHaveValue('W');

  const latMinutes = latitude.getByRole('textbox', { name: 'Minutes' });
  await latMinutes.fill('60');
  await save.tap();
  expect(await latMinutes.evaluate(input => input.validity.valid)).toBe(false);
  expect(submissions).toHaveLength(0);
  await latMinutes.fill('30');
  await latitude.getByRole('combobox', { name: 'Direction' }).selectOption('S');
  await expect(latDecimal).toHaveValue('-32.506667');
  await save.tap();
  await expect.poll(() => submissions.length).toBe(1);
  expect(submissions[0].get('astral_lat')).toBe('-32.506667');
  expect(submissions[0].get('astral_lon')).toBe('-108.274900');

  await latDecimal.clear();
  await lonDecimal.clear();
  await expect(latitude.getByRole('textbox', { name: 'Degrees' })).toHaveValue('');
  await expect(longitude.getByRole('textbox', { name: 'Seconds' })).toHaveValue('');
  await save.tap();
  await expect.poll(() => submissions.length).toBe(2);
  await expect(lonDecimal).toHaveValue('-108.274900');
  await expect(longitude.getByRole('textbox', { name: 'Degrees' })).toHaveValue('108');
  await expect(longitude.getByRole('combobox', { name: 'Direction' })).toHaveValue('W');
  await assertFits(root);
});

test('General Settings section menus fit a narrow phone screen', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 });
  const root = await openGeneral(page);
  for (const menuName of ['General Settings', 'Integrations', 'Advanced', 'Add Device']) {
    await root.getByRole('button', { name: menuName, exact: true }).tap();
    const summaries = await root.locator('.settings-pane:not([hidden]) details > summary:visible').all();
    for (const summary of summaries) {
      await summary.tap();
      await assertFits(root);
      const back = root.getByRole('button', { name: '< Back', exact: true });
      await expect(back).toBeInViewport();
      await back.tap();
    }
    await root.getByRole('button', { name: '< Back', exact: true }).tap();
  }
});

test('nested theme views retain the Display Save button and edited values', async ({ page }, testInfo) => {
  const root = await openGeneral(page);
  await root.getByRole('button', { name: 'General Settings', exact: true }).tap();
  await root.locator('summary').filter({ hasText: /^Display$/ }).tap();
  await root.locator('#metric_set').selectOption('All');
  await root.locator('summary').filter({ hasText: /^Sensorius Dashboard Theme$/ }).tap();
  await expect(root.locator('#metric_set')).toBeHidden();
  await expect(root.locator('[data-runtime-section="system-display"]').getByRole('button', { name: 'Save', exact: true })).toBeVisible();
  await root.locator('input[name="dashboard_background_theme"][value="flower"]').check();
  await assertFits(root);
  await page.screenshot({ path: testInfo.outputPath('mobile-theme.png') });
  await root.getByRole('button', { name: '< Back', exact: true }).tap();
  await expect(root.locator('#metric_set')).toHaveValue('All');
  await expect(root.locator('input[name="dashboard_background_theme"][value="flower"]')).toBeChecked();
  await root.getByRole('button', { name: '< Back', exact: true }).tap();
  await root.getByRole('button', { name: '< Back', exact: true }).tap();
  await page.setViewportSize({ width: 375, height: 812 });
  await expect(root.locator('.system-settings-content')).toBeHidden();
  await page.screenshot({ path: testInfo.outputPath('mobile-settings-menu.png') });
});

test('Notifications and Announcements save independently on mobile', async ({ page }) => {
  let saved;
  await page.route('**/submit-pi-setup', async route => {
    saved = new URLSearchParams(route.request().postData());
    await route.fulfill({ json: { ok: true, message: 'Saved.' } });
  });
  const root = await openGeneral(page);
  await root.getByRole('button', { name: 'General Settings', exact: true }).tap();
  await root.getByText('Notifications & Announcements', { exact: true }).tap();
  const group = root.locator('[data-runtime-section="system-notifications"]');
  await expect(group.locator('details[open]')).toHaveCount(0);
  await group.getByText('Announcements', { exact: true }).tap();
  const announcements = group.locator('[data-runtime-section="notification-announcements"]');
  const voice = announcements.getByLabel('Announcement voice');
  const dialect = announcements.getByLabel('Speech language and dialect');
  await expect(voice.locator('option')).toHaveText(['Female', 'Male']);
  await expect(voice).toHaveValue('female');
  await expect(dialect).toHaveValue('display');
  await expect(announcements.locator('#announcement-voice-info')).toHaveText('Samantha (English (US)) · macOS');
  const indonesian = dialect.locator('option[value="id-ID"]');
  const caribbean = dialect.locator('option[value="en-029"]');
  await expect(indonesian).toBeEnabled();
  await expect(indonesian).toHaveText('Bahasa Indonesia · macOS say');
  await expect(indonesian).toHaveCSS('background-color', 'rgb(220, 239, 220)');
  await expect(caribbean).toHaveText('English — Caribbean');
  await expect(caribbean).not.toHaveCSS('background-color', 'rgb(220, 239, 220)');
  await voice.selectOption('male');
  await expect(announcements.locator('#announcement-voice-info')).toHaveText('Reed (English (US)) · macOS');
  await expect(indonesian).toBeDisabled();
  await expect(indonesian).not.toHaveCSS('background-color', 'rgb(220, 239, 220)');
  await dialect.selectOption('en-GB');
  await expect(announcements.locator('#announcement-voice-info')).toHaveText('Daniel · macOS');
  const hostTest = page.waitForRequest(request => request.url().includes('/announcements/test-host?'));
  await page.route('**/announcements/test-host?*', route => route.fulfill({ json: { ok: true } }));
  await announcements.getByRole('button', { name: 'Test host audio' }).tap();
  expect(Object.fromEntries(new URL((await hostTest).url()).searchParams)).toEqual({ voice: 'male', dialect: 'en-GB' });
  await page.evaluate(() => {
    window.addEventListener('sensorius:announcements-changed', () => { document.body.dataset.voiceUpdated = 'true'; }, { once: true });
  });
  await assertFits(root);
  await announcements.getByRole('button', { name: 'Save', exact: true }).tap();
  await expect.poll(() => saved && [...saved]).toEqual([['announcement_dialect', 'en-GB'], ['announcement_voice', 'male']]);
  await expect(page.locator('body')).toHaveAttribute('data-voice-updated', 'true');

  await group.getByText('Notifications', { exact: true }).tap();
  const notifications = group.locator('[data-runtime-section="notification-email"]');
  await assertFits(root);
  await notifications.getByRole('button', { name: 'Save', exact: true }).tap();
  await expect.poll(() => saved?.get('email_enabled')).toBeTruthy();
  expect(saved.has('announcement_voice')).toBe(false);
  expect(saved.has('announcement_dialect')).toBe(false);
});

test('desktop settings retain their side menu and expansion state across resize', async ({ browser, baseURL }) => {
  const page = await browser.newPage({ baseURL, viewport: { width: 1280, height: 900 } });
  try {
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    const root = await openGeneral(page);
    const display = root.locator('[data-runtime-section="system-display"]');
    await expect(root.locator('.mobile-settings-nav')).toBeHidden();
    await display.locator(':scope > summary').click();
    await root.locator('#metric_set').selectOption('All');
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(root.locator('.system-settings-content')).toBeHidden();
    await page.setViewportSize({ width: 1280, height: 900 });
    await expect(root.locator('#systemSettingsMenu')).toBeVisible();
    await expect(display).toHaveAttribute('open');
    await expect(root.locator('#metric_set')).toHaveValue('All');
  } finally {
    await page.close();
  }
});

for (const kind of ['Sensor', 'Switch']) {
  test(`${kind} Settings uses the same menu and Back flow`, async ({ page }, testInfo) => {
    await page.evaluate(kind => {
      if (kind === 'Sensor') return window.editSensorSettings('aht-pr-check');
      return window.editSwitchSettings('switch-pr-check');
    }, kind);
    const root = page.locator(`#${kind.toLowerCase()}SettingsModal`);
    await expect(root.locator('.mobile-settings-content')).toBeHidden();
    await root.getByRole('button', { name: `${kind} Settings`, exact: true }).tap();
    await root.locator('#location').fill('South Greenhouse');
    if (kind === 'Sensor') {
      const finish = root.getByLabel('Metric Tile Style');
      await finish.selectOption('Mahogany & Brass');
      const finishBox = await finish.boundingBox();
      const locationBox = await root.getByLabel('Location', {exact: true}).boundingBox();
      expect(finishBox.y).toBeCloseTo(locationBox.y, 0);
      expect(finishBox.x).toBeGreaterThan(locationBox.x + locationBox.width);
      expect(await finish.evaluate(el => {
        const style = getComputedStyle(el);
        const context = document.createElement('canvas').getContext('2d');
        context.font = style.font;
        return context.measureText(el.selectedOptions[0].textContent.trim()).width <=
          el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      })).toBe(true);
    }
    await assertFits(root);
    await page.screenshot({ path: testInfo.outputPath(`mobile-${kind.toLowerCase()}-settings.png`) });
    await root.getByRole('button', { name: '< Back', exact: true }).tap();
    await root.getByRole('button', { name: `${kind} Info`, exact: true }).tap();
    await expect(root.locator('#location')).toBeHidden();
    await root.getByRole('button', { name: '< Back', exact: true }).tap();
    await root.getByRole('button', { name: `${kind} Settings`, exact: true }).tap();
    await expect(root.locator('#location')).toHaveValue('South Greenhouse');
    if (kind === 'Sensor') await expect(root.getByLabel('Metric Tile Style')).toHaveValue('Mahogany & Brass');
  });
}
