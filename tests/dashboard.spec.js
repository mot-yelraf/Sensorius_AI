import { replaceDashboardConfig } from './helpers/dashboard-config.js';
// @ts-check
import { test, expect } from '@playwright/test';

function successfulBiodynamicMonth(monthKey = '2026-09') {
  const [year, month] = monthKey.split('-').map(Number);
  const monthStart = new Date(Date.UTC(year, month - 1, 1));
  const gridStart = new Date(monthStart);
  gridStart.setUTCDate(1 - monthStart.getUTCDay());
  const calendar = Array.from({ length: 42 }, (_, offset) => {
    const current = new Date(gridStart);
    current.setUTCDate(gridStart.getUTCDate() + offset);
    const day = current.toISOString().slice(0, 10);
    return {
      date: day,
      day: current.getUTCDate(),
      weekday: current.toLocaleString('en-US', { weekday: 'short', timeZone: 'UTC' }),
      in_month: current.getUTCMonth() === month - 1,
      is_today: day === `${monthKey}-15`,
      sunrise: current.getUTCDate() === 17 ? '' : (current.getUTCDate() === 16 ? '06:46' : '06:45'),
      sunset: current.getUTCDate() === 17 ? '' : (current.getUTCDate() === 16 ? '19:08' : '19:10'),
      daylight_minutes: current.getUTCDate() === 17 ? null : (current.getUTCDate() === 16 ? 742 : 745),
      daylight_label: current.getUTCDate() === 15 ? '12 Hrs 25 Mins' : '',
      dominant_sign: 'Taurus',
      dominant_sign_abbr: 'Tau',
      dominant_element: 'Earth',
      dominant_plant_part: 'Root',
      dominant_color: '#e5b172',
      dominant_accent: '#644817',
      moon_direction: 'ascending',
      segments: [{ start: '00:00', end: '24:00', sign: 'Taurus', element: 'Earth', plant_part: 'Root', kind: 'sign' }],
      lunar_events: day === `${monthKey}-15` ? [{ label: 'Apogee', start: '11:58', end: '24:00' }] : [],
    };
  });
  return {
    ok: true,
    month_label: monthStart.toLocaleString('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' }),
    weekday_labels: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'],
    current: { sign: 'Taurus', element: 'Earth', plant_part: 'Root', window_start_hm: '00:00', window_end_hm: '24:00' },
    calendar,
    notes: {},
    plantings: [],
    astro: { ok: false, reason: 'Browser fixture' },
    location: { ok: true, latitude: 39.7392, longitude: -104.9903, timezone_name: 'America/Denver' },
  };
}

test.beforeEach(async ({ page }) => {
  await page.route('https://cdn.jsdelivr.net/**', async (route) => {
    await route.fulfill({ contentType: 'application/javascript', body: '' });
  });
  await page.addInitScript(() => {
    window.Gauge = class {
      setOptions() { return this; }
      set() {}
    };
    window.Chart = class {
      static getChart() { return null; }
      constructor() {}
      destroy() {}
    };
  });
});

test('renders the Sensorius dashboard and expands additional metrics', async ({ page }) => {
  const response = await page.goto('/', { waitUntil: 'domcontentloaded' });
  expect(response?.ok()).toBeTruthy();
  await expect(page).toHaveTitle(/Sensorius/i);
  await expect(page.locator('#update_time')).toHaveText(/^[A-Za-z]{3}, \d{2}\/\d{2}\/\d{4}, /);
  for (const id of ['moonDateLine', 'forecastDateLine']) {
    await expect(page.locator(`#${id}`)).toHaveText(/^[A-Za-z]+, [A-Za-z]+ \d{1,2}$/);
  }

  const sensorGroup = page.locator(".sensor-group[data-sensor-id='aht-pr-check']");
  await expect(sensorGroup).toBeVisible();
  await expect(sensorGroup.locator('.metric-container')).toHaveCount(8);

  const toggle = sensorGroup.locator('.sensor-collapse-toggle');
  await expect(toggle).toBeVisible();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  await expect(sensorGroup.locator('.metric-container').last()).toBeVisible();
});

test('keeps the header image above sensors after moving the bottom sensor up', async ({ page }) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.evaluate(() => {
    const dashboardContent = document.querySelector('.dashboard-content');
    const source = dashboardContent?.querySelector('.sensor-group[data-sensor-id]');
    if (!dashboardContent || !source) throw new Error('dashboard fixture is incomplete');
    const ecowitt = source.cloneNode(true);
    ecowitt.id = 'group_ecowitt-bottom-test';
    ecowitt.dataset.sensorId = 'ecowitt-bottom-test';
    ecowitt.dataset.dashboardRowId = 'ecowitt-bottom-test';
    ecowitt.querySelectorAll('[data-sensor-id]').forEach((element) => {
      element.setAttribute('data-sensor-id', 'ecowitt-bottom-test');
    });
    dashboardContent.appendChild(ecowitt);
    window.updateSensorOrderButtons();
  });

  let reordered = false;
  await page.route('**/dashboard/metric-position', async (route) => {
    const groups = await page.locator('.sensor-group[data-sensor-id]').evaluateAll((elements) =>
      elements.map((element) => element.getAttribute('data-sensor-id')),
    );
    const body = route.request().postDataJSON();
    const index = groups.indexOf(body.sensor_id);
    if (index > 0 && body.direction === 'up') {
      [groups[index - 1], groups[index]] = [groups[index], groups[index - 1]];
    }
    reordered = true;
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ status: 'ok', moved: true, order: groups }) });
  });

  const ecowitt = page.locator(".sensor-group[data-sensor-id='ecowitt-bottom-test']");
  await ecowitt.locator(".sensor-order-item[data-move='up']").click();
  await expect.poll(() => reordered).toBe(true);
  const image = page.locator('#sensor_header .dashboard-brand-image');
  await expect(image).toBeVisible();
  await expect(page.locator('#dashboard-overview-footer')).toHaveCount(0);
  const imageBox = await image.boundingBox();
  expect(imageBox.width).toBeCloseTo(230, 0);
  const sensorTop = await page.locator('.sensor-group[data-sensor-id]').evaluateAll((elements) =>
    Math.min(...elements.map((element) => element.getBoundingClientRect().top)),
  );
  expect(imageBox.y + imageBox.height).toBeLessThanOrEqual(sensorTop);
  for (const width of [1280, 375]) {
    await page.setViewportSize({ width, height: 900 });
    const brand = page.locator('.dashboard-brand');
    await brand.scrollIntoViewIfNeeded();
    const [brandBox, selector] = await brand.evaluate(element => {
      return [...element.querySelectorAll('.dashboard-brand-image, select')].map(child => child.getBoundingClientRect().toJSON());
    });
    const moonBox = await page.locator('#moonBox').boundingBox();
    if (width === 1280) {
      expect(brandBox.width).toBeCloseTo(moonBox.width, 1);
    } else {
      expect(brandBox.width).toBeGreaterThan(moonBox.width);
      expect(brandBox.x + brandBox.width / 2).toBeCloseTo(moonBox.x + moonBox.width / 2, 0);
    }
    const clock = page.locator('#update_time');
    for (const text of ['Tue 2026/10/13 01:11:11 AM', 'Wed 2026/12/30 08:58:58 PM']) {
      await clock.evaluate((element, value) => { element.textContent = value; }, text);
      expect((await clock.boundingBox()).width).toBeCloseTo(brandBox.width, 1);
      const textFits = await clock.evaluate((element) => {
        const range = document.createRange();
        range.selectNodeContents(element);
        const text = range.getBoundingClientRect();
        const pill = element.getBoundingClientRect();
        return text.left >= pill.left && text.right <= pill.right;
      });
      expect(textFits).toBe(true);
    }
    const actions = page.locator('.dashboard-header-actions');
    const row = await actions.locator('.dashboard-header-action').evaluateAll((buttons) => buttons.map((button) => {
      const { top, left, right } = button.getBoundingClientRect();
      return { label: button.getAttribute('aria-label'), top, left, right };
    }));
    expect(row.map(({ label }) => label)).toEqual([
      'Open General Settings', 'Full Screen Graphs', 'Play announcements', 'Preview Sensorius dashboard themes', 'Magnify dashboard',
    ]);
    for (const action of row) {
      expect(action.top).toBeGreaterThanOrEqual(brandBox.y + brandBox.height);
      expect(action.top).toBeCloseTo(row[0].top, 0);
      expect(action.left).toBeGreaterThanOrEqual(brandBox.x);
      expect(action.right).toBeLessThanOrEqual(brandBox.x + brandBox.width);
    }
    for (const [index, action] of row.entries()) {
      if (index) expect(row[index - 1].right).toBeLessThan(action.left);
    }
    expect((row[0].left + row.at(-1).right) / 2).toBeCloseTo(brandBox.x + brandBox.width / 2, 0);
    for (const [control, icon] of [
      ['.dashboard-settings', 'settings'],
      ['#playAnnouncements', 'megaphone'],
      ['#dashboardThemeBtn', 'theme'],
    ]) {
      const glyph = actions.locator(`${control} svg use`);
      await expect(glyph).toHaveAttribute('href', new RegExp(`^/ui_static/icons/dashboard-${icon}\\.svg\\?v=.+#icon$`));
      await expect.poll(() => glyph.evaluate(element => element.getBBox().width)).toBeGreaterThan(0);
    }
    expect(selector.y).toBeGreaterThan(brandBox.y + brandBox.height / 2);
    expect(selector.height).toBeLessThanOrEqual(28);
    const titleSpace = brandBox.y + brandBox.height - selector.y - selector.height;
    expect(titleSpace).toBeGreaterThanOrEqual(brandBox.height * 0.12);
    expect(titleSpace).toBeLessThanOrEqual(brandBox.height * 0.18);
    expect(selector.x).toBeGreaterThan(brandBox.x);
    expect(selector.x + selector.width).toBeLessThan(brandBox.x + brandBox.width);
    expect(selector.width).toBeLessThan(brandBox.width * 0.75);
    expect(selector.x + selector.width / 2).toBeCloseTo(brandBox.x + brandBox.width / 2, 0);
    await brand.screenshot({ path: test.info().outputPath(`dashboard-brand-${width}.png`) });
  }

});

test('sensor and switch settings use the system gear and open their dialogs', async ({ page }) => {
  await page.goto('/?switches=true');
  const systemGear = page.getByRole('link', { name: 'Open General Settings' }).locator('svg');
  const systemIcon = await systemGear.locator('use').getAttribute('href');
  const sensorSettings = page.getByRole('link', { name: 'Open AHT-PR-CHECK Settings' });
  const switchSettings = page.getByRole('link', { name: /Open switch-pr-check Settings/i });
  for (const link of [sensorSettings, switchSettings]) {
    const gear = link.locator('svg');
    await expect(gear.locator('use')).toHaveAttribute('href', systemIcon);
    await expect(gear).toHaveAttribute('width', await systemGear.getAttribute('width'));
    await expect.poll(() => gear.evaluate(element => element.getBBox().width)).toBeGreaterThan(0);
  }

  await sensorSettings.click();
  await expect(page.locator('#sensorSettingsModal')).toBeVisible();
  await page.getByRole('button', { name: 'Close Sensor Settings' }).click();
  await switchSettings.click();
  await expect(page.locator('#switchSettingsModal')).toBeVisible();
});

test('the header location selector submits the dashboard location filter', async ({ page }) => {
  await page.goto('/?documentation=true');
  const selector = page.getByRole('combobox', { name: 'Location', exact: true });
  await expect(selector).toHaveValue('All');
  await expect(page.locator('.dash-top-row select[name="sensor_id"]')).toHaveCount(0);
  const submitted = page.waitForRequest(request => {
    const url = new URL(request.url());
    return request.isNavigationRequest() && url.pathname === '/' && url.searchParams.has('sensor_id');
  });
  await selector.selectOption({ label: 'Greenhouse' });
  expect(new URL((await submitted).url()).searchParams.get('sensor_id')).toBe('loc:Greenhouse');
});

test('the visible part of the Sensorius graphic still refreshes the dashboard', async ({ page }) => {
  await page.goto('/?documentation=true', { waitUntil: 'domcontentloaded' });
  const refresh = page.getByRole('button', { name: 'Refresh Sensorius AI' });
  const navigation = page.waitForRequest(request => request.isNavigationRequest() && request.url() === page.url());
  await refresh.click({ position: { x: 24, y: 24 } });
  await navigation;
});

test('the graph matches the calendar bright limb by station date in both orientations', async ({ page }) => {
  const orientation = {
    name: 'First quarter', illumination: 50, bright_limb_angle: 0, disk_rotation: 270,
    reference_bright_limb_angle: 90, index: 2,
  };
  const upcoming = {
    ...orientation, bright_limb_angle: 270, reference_bright_limb_angle: 180,
    representative_date: '2026-09-10',
  };
  await page.route('**/api/weather-forecast-app/astronomy', route => route.fulfill({ json: {
    ...orientation, timezone: 'America/Denver', updated_at: '2026-09-10T03:00:00Z',
    previous_phases: [orientation], upcoming_phases: [upcoming],
  } }));
  await page.route('**/', async route => {
    const response = await route.fetch();
    const position_29d = ['2026-09-09', '2026-09-10', '2026-09-11'].map(date => ({
      date, moon_phase_value: 7, moon_visible_angle: 90, moon_reference_angle: 180,
      sun: [[0, -40], [720, 53], [1440, -40]], moon: [[0, 40], [720, -30], [1440, 40]],
    }));
    const astroData = {ok: true, tz: 'America/Denver', position_29d};
    await route.fulfill({ response, body: replaceDashboardConfig(await response.text(), { astroData }) });
  });
  const brightSide = () => page.evaluate(() => {
    const readDisk = (canvas, x, y, offset) => {
      const context = canvas.getContext('2d');
      const red = (px, py) => context.getImageData(px, py, 1, 1).data[0];
      const vertical = red(x, y - offset) - red(x, y + offset);
      const horizontal = red(x + offset, y) - red(x - offset, y);
      if (Math.abs(vertical) > Math.abs(horizontal)) return vertical > 0 ? 'top' : 'bottom';
      return horizontal > 0 ? 'right' : 'left';
    };
    const disks = Array.from(document.querySelectorAll('#caelusCurrentMoonDisk, .caelus-lunar-step canvas'));
    const graph = document.getElementById('sunMoon29Canvas');
    return [
      ...disks.map(disk => readDisk(disk, disk.width / 2, disk.height / 2, disk.width / 4)),
      ...[210, 569, 928].map(x => readDisk(graph, x, 118, 4)),
    ];
  });

  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.locator('#moonCalendarBtn').click();
  const live = page.locator('#caelusCurrentMoonDisk');
  await expect(live).toHaveAttribute('aria-label', /Observer-local view/);
  await expect.poll(brightSide).toEqual(['top', 'top', 'left', 'top', 'left', 'bottom']);

  await page.locator('#caelusMoonViewReference').click();
  await expect(page.locator('#caelusMoonViewReference')).toHaveAttribute('aria-pressed', 'true');
  await expect(live).toHaveAttribute('aria-label', /Reference north-up view/);
  await expect.poll(brightSide).toEqual(['right', 'right', 'bottom', 'right', 'bottom', 'left']);
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.locator('#moonViewReference')).toHaveAttribute('aria-pressed', 'true');
  await page.locator('#moonCalendarBtn').click();
  await expect.poll(brightSide).toEqual(['right', 'right', 'bottom', 'right', 'bottom', 'left']);

  await page.locator('#caelusMoonViewLocal').click();
  await expect.poll(brightSide).toEqual(['top', 'top', 'left', 'top', 'left', 'bottom']);
});

test('the lunar calendar can change orientation when saving the preference is blocked', async ({ page }) => {
  await page.addInitScript(() => {
    const setItem = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key === 'sensorius.moonViewMode') throw new DOMException('Blocked by browser settings', 'SecurityError');
      return setItem.call(this, key, value);
    };
  });
  await page.route('**/api/weather-forecast-app/astronomy', route => route.fulfill({ json: {
    name: 'First quarter', illumination: 50, bright_limb_angle: 0, disk_rotation: 270,
  } }));
  await page.goto('/');
  await page.locator('#moonCalendarBtn').click();
  const live = page.locator('#caelusCurrentMoonDisk');
  await expect(live).toHaveAttribute('aria-label', /Observer-local view/);
  await page.locator('#caelusMoonViewReference').click();
  await expect(live).toHaveAttribute('aria-label', /Reference north-up view/);
  await expect(page.locator('#caelusMoonViewReference')).toHaveAttribute('aria-pressed', 'true');
});

test('shows eclipse details in the Moon tile and Lunar Calendar', async ({ page }) => {
  await page.route('**/api/weather-forecast-app/astronomy', async (route) => {
    const eclipse = {
      kind: 'Partial lunar eclipse',
      date: 'Aug 27, 2026',
      at: '2026-08-27T22:12:00-06:00',
      starts_at: '2026-08-27T20:48:00-06:00',
      ends_at: '2026-08-27T23:38:00-06:00',
      time: '10:12 PM',
      starts: '8:48 PM',
      ends: '11:38 PM',
    };
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        eclipse_next_24h: eclipse,
        next_eclipses: [eclipse],
        previous_phases: [],
        upcoming_phases: [],
      }),
    });
  });

  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#moonEclipse24h')).toBeVisible();
  await expect(page.locator('#moonEclipse24hText')).toContainText('Partial lunar eclipse');
  await expect(page.locator('#moonEclipse24hText')).toContainText('8:48 PM–11:38 PM');

  await page.locator('#moonCalendarBtn').click();
  await expect(page.locator('#caelusUpcomingEclipseText')).toContainText('Partial lunar eclipse');
  await expect(page.locator('#caelusUpcomingEclipseText')).toContainText('Aug 27, 2026');
});

test('clears stale eclipse details at the next station-local midnight', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-08-28T23:59:30-06:00') });
  let astronomyRequests = 0;
  await page.route('**/api/weather-forecast-app/astronomy', async (route) => {
    astronomyRequests += 1;
    const eclipse = {
      kind: 'Partial lunar eclipse',
      date: 'Aug 27, 2026',
      starts: '7:43 PM',
      ends: '12:43 AM',
    };
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        timezone: 'America/Denver',
        eclipse_next_24h: astronomyRequests === 1 ? eclipse : null,
        next_eclipses: astronomyRequests === 1 ? [eclipse] : [],
        previous_phases: [],
        upcoming_phases: [],
      }),
    });
  });

  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#moonEclipse24h')).toBeVisible();
  await expect(page.locator('#update_time')).not.toHaveText('--');
  await page.clock.fastForward(60_000);
  await expect.poll(() => astronomyRequests).toBeGreaterThanOrEqual(2);
  await expect(page.locator('#moonEclipse24h')).toBeHidden();
});

test('shows the 29 day Sun and Moon graph below the Lunar Calendar', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-09-10T02:00:00Z'));
  const astroData = {
    ok: true, tz: 'America/Denver', position_29d: [{ label: 'Sep9', sun: [[0, -40], [720, 53], [1440, -40]],
      moon: [[0, 40], [720, -30], [1440, 40]], moon_phase_value: 16 }],
  };
  await page.route('**/', async route => {
    const response = await route.fetch();
    await route.fulfill({ response, body: replaceDashboardConfig(await response.text(), { astroData }) });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('.dash-top-row > .astro-box')).toHaveCount(3);
  await expect(page.locator('#sunBox')).toHaveCount(0);
  const lunarButton = page.getByRole('button', { name: 'Open Lunar Calendar', exact: true });
  await lunarButton.click();
  const dialog = page.getByRole('dialog', { name: 'Lunar Calendar' });
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('#caelusMoonDate')).toHaveText('September 9');
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 844 });
    const layout = await dialog.evaluate(element => {
      const box = selector => element.querySelector(selector).getBoundingClientRect().toJSON();
      return { header: box('header'), date: box('#caelusMoonDate'),
        modes: box('.caelus-moon-view-toggle'), magnifier: box('.caelus-moon-magnifier'), close: box('#caelusMoonClose') };
    });
    expect(layout.date.x + layout.date.width / 2).toBeCloseTo(layout.header.x + layout.header.width / 2, 0);
    expect(layout.modes.right).toBeLessThan(layout.magnifier.left);
    expect(layout.magnifier.right).toBeLessThan(layout.close.left);
    expect(layout.magnifier.left - layout.modes.right).toBeLessThan(16);
    expect(layout.close.left - layout.magnifier.right).toBeLessThan(16);
    expect(layout.modes.y + layout.modes.height / 2).toBeCloseTo(layout.close.y + layout.close.height / 2, 0);
  }
  const chart = dialog.getByRole('img', { name: '29 day Sun and Moon position and Moon phase chart' });
  await expect(chart).toBeVisible();
  await expect(dialog.locator('#sunMoon29Meta')).toHaveText('Sep9 - Sep9');
  expect((await chart.boundingBox()).y).toBeGreaterThan((await dialog.locator('.caelus-lunar-layout').boundingBox()).y);
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(lunarButton).toBeFocused();
});

test('renders the integrated Biodynamic Calendar and exercises its user workflows', async ({ page }) => {
  await page.route('**/advanced/automations?*', route => route.fulfill({json: {items: [{
    rule_id: 'linked-bd', enabled: false, group: 'Greenhouse',
    library_json: JSON.stringify({planting_id: 'lettuce'}),
    script_json: JSON.stringify({name: 'Lettuce BD reminder'}),
  }]}}));
  const noteWrites = [];
  const plantingWrites = [];
  await page.route('**/api/biodynamic-calendar-app/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname.endsWith('/calendar')) {
      const month = url.searchParams.get('month') || '2026-09';
      const astro = { ok: true, date: '2026-09-15', tz: 'America/Denver', cosmic_attributes: { planetary_aspects: [] } };
      await route.fulfill({ json: { ...successfulBiodynamicMonth(month), astro, plantings: plantingWrites.slice(-1) } });
      return;
    }
    if (url.pathname.endsWith('/calendar-range')) {
      const start = url.searchParams.get('start') || '2026-09';
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ok: true, plantings: plantingWrites.slice(-1), months: [{...successfulBiodynamicMonth(start), plantings: plantingWrites.slice(-1)}] }) });
      return;
    }
    if (url.pathname.endsWith('/daily-summary')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ok: true, summary: 'Biodynamic Hints\nSuggestion: tend roots.' }) });
      return;
    }
    if (url.pathname.endsWith('/note') && request.method() === 'POST') {
      noteWrites.push(request.postDataJSON());
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ok: true }) });
      return;
    }
    if (url.pathname.endsWith('/planting') && request.method() === 'POST') {
      const planting = { ...request.postDataJSON(), id: 'lettuce' };
      plantingWrites.push(planting);
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ok: true, planting, plantings: [planting] }) });
      return;
    }
    await route.continue();
  });

  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.getByRole('button', { name: 'PONOMA', exact: true }).click();
  await expect(page).toHaveURL(/\/calendar$/);
  await expect(page).toHaveTitle(/^Ponoma\b/);
  const ponomaHeading = page.getByRole('heading', { level: 1, name: /^Ponoma\b/ });
  await expect(ponomaHeading).toBeVisible();
  await expect(ponomaHeading).toHaveAttribute('title',
    'Pomona (/pəˈmoʊnə/, Latin: [poːˈmoːna]) was a goddess of fruit trees, fruitful abundance, plenty, gardens, and orchards in ancient Roman religion and myth.\n' +
    '— Wikipedia, ‘Pomona (mythology)’');
  await expect(page.getByRole('heading', { level: 2, name: 'A Maria Thun Biodynamic Calendar' })).toBeVisible();
  await expect(page.locator('#calendar .bio-day')).toHaveCount(42);
  await expect(page.locator('#monthLabel')).toHaveText('September 2026');
  await expect(page.locator('#cosmicAttributesTitle')).toHaveText('Moon Attributes - September 15');
  await expect(page.locator('#planetaryAspectsTitle')).toHaveText('Planetary Aspects - September 15');
  for (const id of ['cosmicAttributesTitle', 'planetaryAspectsTitle']) {
    const title = page.locator(`#${id}`);
    await expect(title).toHaveCSS('text-align', 'left');
    await expect(title.locator('..')).toHaveCSS('justify-content', 'flex-start');
  }
  await page.locator('#calendar [data-date="2026-09-15"]').click();
  await expect(page.locator('#dailySummary')).toContainText('tend roots');
  await expect(page.locator('#summaryLine')).toHaveText('Taurus Moon | Earth / Root | 12:00 AM to 12:00 AM');
  await expect(page.locator('#selectedFacts .segment-list li span')).toHaveText('12:00 AM to 12:00 AM');
  await expect(page.locator('#selectedFacts')).toContainText('Apogee 11:58 AM–12:00 AM');
  await expect(page.locator('#selectedSunTimes')).toHaveText('Sunrise: 6:45 AM / Sunset: 7:10 PM');
  await expect(page.locator('#selectedDaylight')).toHaveText('Hours of Daylight: 12 Hrs 25 Mins');
  await page.locator('#calendar [data-date="2026-09-16"]').click();
  await expect(page.locator('#selectedSunTimes')).toHaveText('Sunrise: 6:46 AM / Sunset: 7:08 PM');
  await expect(page.locator('#selectedDaylight')).toHaveText('Hours of Daylight: 12 Hrs 22 Mins');
  await page.locator('#calendar [data-date="2026-09-17"]').click();
  await expect(page.locator('#selectedSunTimes')).toHaveText('Sunrise: -- / Sunset: --');
  await expect(page.locator('#selectedDaylight')).toHaveText('Hours of Daylight: --');
  await page.locator('#calendar [data-date="2026-09-15"]').click();
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    const dateBox = await page.locator('.inspector-date').boundingBox();
    const daylightBox = await page.locator('.inspector-daylight').boundingBox();
    expect(daylightBox.x).toBeGreaterThanOrEqual(dateBox.x + dateBox.width);
    expect(daylightBox.x + daylightBox.width).toBeLessThanOrEqual(width);
    await page.locator('.inspector-head').screenshot({ path: test.info().outputPath(`selected-day-${width}.png`) });
  }
  await page.setViewportSize({ width: 1280, height: 720 });

  await page.locator('.inspector-section').filter({ hasText: 'Note' }).locator(':scope > summary').click();
  await page.locator('#noteInput').fill('Watered the root bed.');
  await page.locator('#saveNoteBtn').click();
  await expect.poll(() => noteWrites.length).toBe(1);
  expect(noteWrites[0]).toEqual({ date: '2026-09-15', note: 'Watered the root bed.' });

  await page.locator('.planting-panel > summary').click();
  await page.locator('#plantingEditor > summary').click();
  await page.locator('#plantingForm [name="name"]').fill('Lettuce');
  await page.locator('#plantingForm [name="start_date"]').fill('2026-09-15');
  await page.locator('.planting-stage-editor > summary').click();
  await page.locator('#plantingForm [name=environment]').selectOption('Greenhouse');
  await page.locator('#plantingForm [name=stage_seedling_start]').fill('2026-09-15');
  await page.locator('#plantingForm [name=stage_seedling_end]').fill('2026-09-25');
  await page.locator('#savePlantingBtn').click();
  await expect.poll(() => plantingWrites.length).toBe(1);
  expect(plantingWrites[0].name).toBe('Lettuce');
  expect(plantingWrites[0].environment).toBe('Greenhouse');
  expect(plantingWrites[0].stage_schedule).toEqual({seedling: {start: '2026-09-15', end: '2026-09-25'}});
  await expect(page.getByText('Linked automations (1)', {exact: true}).first()).toBeVisible();

  await page.locator('#nextBtn').click();
  await expect(page.locator('#monthLabel')).toHaveText('October 2026');
  await expect(page.locator('#cosmicAttributesTitle')).toHaveText('Moon Attributes - September 15');
  await expect(page.locator('#planetaryAspectsTitle')).toHaveText('Planetary Aspects - September 15');
});

test('supports keyboard expansion and keeps collapse controls consistent after resize and inventory changes', async ({ page }) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  const group = page.locator(".sensor-group[data-sensor-id='aht-pr-check']");
  const toggle = group.locator('.sensor-collapse-toggle');
  const lastMetric = group.locator('.metric-container').last();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(lastMetric).toBeHidden();
  await toggle.focus();
  await page.keyboard.press('Enter');
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  await expect(lastMetric).toBeVisible();
  await page.setViewportSize({ width: 720, height: 900 });
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  await expect(lastMetric).toBeVisible();
  await toggle.focus();
  await page.keyboard.press('Space');
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(lastMetric).toBeHidden();
  await group.evaluate((element) => {
    Array.from(element.querySelectorAll('.metric-container')).slice(6).forEach((card) => card.remove());
    window.dispatchEvent(new Event('resize'));
  });
  await expect(toggle).toBeHidden();
  await expect(group.locator('.metric-container')).toHaveCount(6);
  await expect(group.locator('.metric-container').last()).toBeVisible();
});

test('refreshes warming Sun and Moon data while a dashboard image is still loading', async ({ page }) => {
  let releaseImage;
  const imageGate = new Promise(resolve => { releaseImage = resolve; });
  await page.route('**/ui_static/weather_forecast/moon-surface.png*', async route => {
    await imageGate;
    await route.abort();
  });
  const warming = { ok: false, reason: 'warming', cache_status: 'warming' };
  let extrasRequests = 0;
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.pathname !== '/') return route.fallback();
    if (url.searchParams.get('json_only') === 'true') {
      if (url.searchParams.get('include_extras') === 'true') extrasRequests += 1;
      return route.fulfill({ json: {
        statuses: {},
        astro: { ok: true, moon_phase_value: 25.23, moon_lit_pct: 9,
          moon_phase_label: 'Waning Crescent', sun_points: [], moon_points: [], position_29d: [] },
        biodynamic: { ok: false },
      } });
    }
    const response = await route.fetch();
    const html = replaceDashboardConfig(await response.text(), { astroData: warming });
    await route.fulfill({ response, body: html });
  });
  try {
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    expect(await page.evaluate(() => document.readyState)).toBe('interactive');
    await expect.poll(() => extrasRequests, { timeout: 4000 }).toBeGreaterThan(0);
    await expect(page.locator('#moonBox')).toHaveAttribute('aria-busy', 'false');
    await expect(page.locator('#moonBox')).not.toContainText('Moon data unavailable');
    expect(await page.evaluate(() => document.readyState)).toBe('interactive');
  } finally {
    releaseImage();
  }
});

for (const initialResponse of ['warming', 'failed', 'missing', 'stalled']) {
  test(`recovers Sun and Moon data after ${initialResponse} extras without a reload`, async ({ page }) => {
    const warming = { ok: false, reason: 'warming', cache_status: 'warming' };
    let extrasRequests = 0;
    let pageRequests = 0;
    let releaseStalled;
    const stalledGate = new Promise(resolve => { releaseStalled = resolve; });
    await page.route('**/ui_static/js/dashboard_runtime.js?*', async route => {
      const response = await route.fetch();
      const script = (await response.text()).replace('const dashboardFetchTimeoutMs = 12000;', 'const dashboardFetchTimeoutMs = 500;');
      await route.fulfill({ response, body: script });
    });
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.pathname !== '/') return route.fallback();
      if (url.searchParams.get('json_only') === 'true') {
        if (url.searchParams.get('include_extras') !== 'true') return route.fallback();
        extrasRequests += 1;
        if (extrasRequests === 1) {
          if (initialResponse === 'failed') return route.fulfill({ status: 503, body: 'Unavailable' });
          if (initialResponse === 'missing') return route.fulfill({ json: { statuses: {} } });
          if (initialResponse === 'stalled') {
            await stalledGate;
            return route.fulfill({ json: { astro: warming, biodynamic: warming } }).catch(() => {});
          }
        }
        return route.fulfill({ json: {
          statuses: {},
          astro: extrasRequests < 3 ? warming : {
            ok: true, moon_phase_value: 25.23, moon_lit_pct: 9,
            moon_phase_label: 'Waning Crescent', sun_points: [], moon_points: [], position_29d: [],
          },
          biodynamic: { ok: false },
        } });
      }
      pageRequests += 1;
      const response = await route.fetch();
      const html = replaceDashboardConfig(await response.text(), { astroData: warming });
      await route.fulfill({ response, body: html });
    });
    try {
      await page.goto('/', { waitUntil: 'domcontentloaded' });
      await expect(page.locator('#moonBox')).toHaveAttribute('aria-busy', 'true');
      await expect(page.locator('#moonBox')).toHaveAttribute('aria-busy', 'false', { timeout: 20000 });
      await expect(page.locator('#moonBox')).not.toContainText('Moon data unavailable');
      expect(extrasRequests).toBe(3);
      expect(pageRequests).toBe(1);
    } finally {
      releaseStalled();
    }
  });
}

test('forecast synopsis stays readable without enlarging the dashboard tile', async ({ page }) => {
  let synopsis = 'Sunny.';
  await page.route(url => url.pathname === '/api/weather-forecast', route => route.fulfill({ json: {
    ok: true, provider: 'us', hourly: [], days: [],
    current_24h: { overall: 'Sunny', synopsis, temp_range: '20–25°C', rh_range: '40–60%', wind: '1-4 m/s', precip_probability: 10 },
  } }));
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  const tile = page.locator('#weatherForecastBox');
  await expect(page.locator('#forecastOverall')).toHaveText('Sunny.');
  const original = await tile.boundingBox();
  const longText = 'Today (NWS · original units): ' + 'Sunny, with a high near 80. West wind 5 to 10 mph. '.repeat(15);
  synopsis = longText;
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.locator('#forecastOverall')).toHaveText(longText.trim());
  const changed = await tile.boundingBox();
  expect(changed.width).toBe(original.width);
  expect(changed.height).toBe(original.height);
  await page.locator('#forecastOverall').focus();
  await page.keyboard.press('End');
  await expect.poll(() => page.locator('#forecastOverall').evaluate(el => el.scrollTop)).toBeGreaterThan(0);
});


test('moves the Switches row with the heading arrows and restores saved order', async ({ page }) => {
  await page.goto('/?switches=true', { waitUntil: 'domcontentloaded' });
  const rows = page.locator('.sensor-group[data-dashboard-row-id]');
  const switchRow = page.locator('#group_switches');
  await expect(rows.last()).toHaveAttribute('id', 'group_switches');
  await page.route('**/dashboard/metric-position', async (route) => {
    const body = route.request().postDataJSON();
    expect(body.sensor_id).toBe('__switches__');
    expect(body.include_switches).toBe(true);
    const order = body.direction === 'up'
      ? ['__switches__', 'aht-pr-check'] : ['aht-pr-check', '__switches__'];
    await route.fulfill({ json: { moved: true, order } });
  });
  await switchRow.getByRole('button', { name: 'Move Switches row up', exact: true }).click();
  await expect(rows.first()).toHaveAttribute('id', 'group_switches');
  await switchRow.getByRole('button', { name: 'Move Switches row down', exact: true }).click();
  await expect(rows.last()).toHaveAttribute('id', 'group_switches');
  await page.goto('/?switches=true&switches_first=true', { waitUntil: 'domcontentloaded' });
  await expect(rows.first()).toHaveAttribute('id', 'group_switches');
  await page.reload();
  await expect(rows.first()).toHaveAttribute('id', 'group_switches');
});

for (const scenario of [
  {name: 'automatic selection', before: '2026-09-15', after: '2026-09-16', selection: ''},
  {name: 'clicked current day', before: '2026-09-15', after: '2026-09-16', selection: '2026-09-15'},
  {name: 'cached next day', before: '2026-09-15', after: '2026-09-16', selection: '2026-09-16'},
  {name: 'another day at month end', before: '2026-10-31', after: '2026-11-01', selection: '2026-10-20'},
  {name: 'another month at year end', before: '2026-12-31', after: '2027-01-01', selection: '2026-11-20'},
]) {
  test(`BD calendar rollover updates ${scenario.name} in the calendar timezone`, async ({page}) => {
    // Browser midnight is earlier than Denver midnight, including winter standard time.
    const session = await page.context().newCDPSession(page);
    await session.send('Emulation.setTimezoneOverride', {timezoneId: 'UTC'});
    const offset = scenario.before === '2026-12-31' ? '-07:00' : '-06:00';
    await page.clock.install({time: new Date(`${scenario.before}T23:58:30${offset}`)});
    let today = scenario.before;
    const summaryDays = [];
    const calendarPayload = (month) => {
      const payload = successfulBiodynamicMonth(month);
      payload.astro.tz = 'America/Denver';
      payload.calendar.forEach(day => { day.is_today = day.date === today; });
      payload.notes = {[today]: `Note for ${today}`};
      return payload;
    };
    await page.route('**/api/biodynamic-calendar-app/**', async route => {
      const url = new URL(route.request().url());
      if (url.pathname.endsWith('/calendar')) {
        return route.fulfill({json: calendarPayload(url.searchParams.get('month') || today.slice(0, 7))});
      }
      if (url.pathname.endsWith('/calendar-range')) {
        return route.fulfill({json: {ok: true, months: [calendarPayload(url.searchParams.get('start'))]}});
      }
      if (url.pathname.endsWith('/daily-summary')) {
        const day = url.searchParams.get('day');
        summaryDays.push(day);
        return route.fulfill({json: {ok: true, summary: `Suggestion: Guidance for ${day}, generated ${today}`}});
      }
      return route.continue();
    });
    await page.goto('/calendar');
    await expect(page.locator('#dailySummary')).toContainText(`Guidance for ${today}`);
    if (scenario.selection) {
      if (scenario.selection.slice(0, 7) !== today.slice(0, 7)) {
        await page.locator('#prevBtn').click();
      }
      await page.locator(`#calendar [data-date="${scenario.selection}"]`).click();
      await expect(page.locator('#dailySummary')).toContainText(`Guidance for ${scenario.selection}`);
    }
    const selectedBefore = scenario.selection || today;
    const requestCount = summaryDays.length;
    await page.clock.runFor(60_000);
    await expect(page.locator('#calendar .selected')).toHaveAttribute('data-date', selectedBefore);
    expect(summaryDays).toHaveLength(requestCount);
    today = scenario.after;
    await page.clock.runFor(60_000);
    await expect(page.locator('#calendar .selected')).toHaveAttribute('data-date', today);
    await expect(page.locator('#calendar .today')).toHaveAttribute('data-date', today);
    await expect(page.locator('#dailySummary')).toContainText(`Guidance for ${today}, generated ${today}`);
    await expect(page.locator('#noteInput')).toHaveAttribute('data-date', today);
    await expect(page.locator('#noteInput')).toHaveValue(`Note for ${today}`);
    expect(summaryDays.at(-1)).toBe(today);
  });
}
