import { replaceDashboardConfig } from './helpers/dashboard-config.js';
// @ts-check
import { test, expect } from '@playwright/test';

const defaultOrder = ['bioBox', 'moonBox', 'weatherForecastBox'];
const tileSelector = '.dash-top-row > .astro-box';
const order = page => page.locator(tileSelector).evaluateAll(tiles => tiles.map(tile => tile.id));

test.beforeEach(async ({ page }) => {
  await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({
    contentType: 'application/javascript', body: '',
  }));
});

test('moves tiles both ways, preserves order on reload, and isolates tile actions', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/', { waitUntil: 'load' });
  await expect(page.locator('.at-a-glance-order-controls')).toHaveCount(3);
  expect(await order(page)).toEqual(defaultOrder);
  await expect(page.getByRole('button', { name: 'Move Biodynamic Calendar left', exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Move Weather Forecast right', exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Move Moon Phase left', exact: true })).toHaveCSS('color', 'rgb(39, 49, 58)');
  await expect(page.getByRole('button', { name: 'Move Moon Phase left', exact: true })).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
  await expect(page.getByRole('button', { name: 'Move Moon Phase left', exact: true })).toHaveCSS('margin', '0px');
  const arrowBoxes = await page.locator('#moonBox .at-a-glance-order-controls button').evaluateAll(buttons =>
    buttons.map(button => ({ top: button.getBoundingClientRect().top, bottom: button.getBoundingClientRect().bottom })),
  );
  expect(arrowBoxes[0].bottom - arrowBoxes[0].top).toBe(7);
  expect(arrowBoxes[1].top - arrowBoxes[0].bottom).toBe(1);
  const titleBefore = await page.locator('#moonBox .astro-title').first().boundingBox();
  await page.getByRole('button', { name: 'Move Moon Phase left', exact: true }).click();
  expect(await order(page)).toEqual(['moonBox', 'bioBox', 'weatherForecastBox']);
  await expect(page.locator('#caelusMoonOverlay')).toHaveAttribute('aria-hidden', 'true');
  const titleAfter = await page.locator('#moonBox .astro-title').first().boundingBox();
  expect(titleAfter?.y).toBe(titleBefore?.y);
  await page.getByRole('button', { name: 'Move Moon Phase right', exact: true }).focus();
  await page.keyboard.press('Enter');
  expect(await order(page)).toEqual(defaultOrder);
  await expect(page.locator('#caelusMoonOverlay')).toHaveAttribute('aria-hidden', 'true');
  await page.getByRole('button', { name: 'Move Moon Phase left', exact: true }).click();
  await page.reload({ waitUntil: 'load' });
  expect(await order(page)).toEqual(['moonBox', 'bioBox', 'weatherForecastBox']);
  await expect(page.locator('.dashboard-brand-refresh #refresh_link')).toBeVisible();
  await page.screenshot({ path: 'test-results/at-a-glance-desktop.png', fullPage: false });
  await page.setViewportSize({ width: 390, height: 844 });
  const boxes = await page.locator(tileSelector).evaluateAll(tiles => tiles.map(tile => {
    const rect = tile.getBoundingClientRect();
    return { x: rect.x, y: rect.y, right: rect.right };
  }));
  boxes.forEach((box, i) => {
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.right).toBeLessThanOrEqual(390);
    if (i) {
      expect(box.y).toBeCloseTo(boxes[0].y, 0);
      expect(box.x).toBeGreaterThan(boxes[i - 1].right);
    }
  });
  await page.screenshot({ path: 'test-results/at-a-glance-mobile.png', fullPage: true });
});

for (const width of [320, 390, 844]) {
  test(`the phone dashboard fits three overview and metric tiles per row at ${width}px`, async ({ browser, baseURL }) => {
    const page = await browser.newPage({ baseURL, isMobile: true, hasTouch: true, viewport: { width, height: 844 } });
    try {
      await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
      await page.goto('/?gauge_size=Large', { waitUntil: 'domcontentloaded' });
      expect(await page.evaluate(() => innerWidth)).toBe(width);
      const bounds = locator => locator.evaluateAll(elements => elements.map(element => {
        const {left, right, top, bottom} = element.getBoundingClientRect();
        return {left, right, top, bottom};
      }));
      const assertRow = tiles => {
        expect(tiles).toHaveLength(3);
        tiles.forEach((tile, i) => {
          expect(tile.top).toBeCloseTo(tiles[0].top, 0);
          expect(tile.left).toBeGreaterThanOrEqual(0);
          expect(tile.right).toBeLessThanOrEqual(width);
          if (i) expect(tile.left).toBeGreaterThan(tiles[i - 1].right);
        });
      };
      assertRow(await bounds(page.locator(tileSelector)));
      const metrics = await bounds(page.locator('#row_aht-pr-check .metric-container').filter({visible: true}));
      assertRow(metrics.slice(0, 3));
      assertRow(metrics.slice(3, 6));
      expect(metrics[3].top).toBeGreaterThan(metrics[0].bottom);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    } finally {
      await page.close();
    }
  });
}

test('ignores invalid storage and tolerates unavailable browser storage', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('sensorius.atAGlanceOrder', '{invalid'));
  await page.goto('/', { waitUntil: 'load' });
  expect(await order(page)).toEqual(defaultOrder);
  await page.evaluate(() => Object.defineProperty(window, 'localStorage', { get() { throw new Error('blocked'); } }));
  await page.getByRole('button', { name: 'Move Biodynamic Calendar right', exact: true }).click();
  expect(await order(page)).toEqual(['moonBox', 'bioBox', 'weatherForecastBox']);
});

test('restores saved tile order after removing locations and Sun Position', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('sensorius.atAGlanceOrder', JSON.stringify([
    'weatherForecastBox', 'displayDeviceBox', 'bioBox', 'moonBox', 'sunBox',
  ])));
  await page.goto('/');
  expect(await order(page)).toEqual(['weatherForecastBox', 'bioBox', 'moonBox']);
});

test('shows the observer-local sunrise and sunset below the Biodynamic date', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-09-16T02:00:00Z'));
  const biodynamicData = {
    ok: true, tz: 'America/Denver',
    current: { sign: 'Taurus', element: 'Earth', plant_part: 'Root' },
    calendar: [
      { date: '2026-09-15', sunrise: '06:45', sunset: '19:10', segments: [] },
      { date: '2026-09-16', sunrise: '06:46', sunset: '19:08', segments: [] },
    ],
  };
  await page.route('**/', async route => {
    const response = await route.fetch();
    await route.fulfill({ response, body: replaceDashboardConfig(await response.text(), { biodynamicData }) });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  const date = page.locator('#bioDateLine');
  const daylight = page.locator('#bioDaylightLine');
  await expect(date).toHaveText('Tuesday, September 15');
  await expect(daylight).toHaveText('Sunrise - 6:45 AM Sunset - 7:10 PM');
  expect((await daylight.boundingBox()).y).toBeGreaterThan((await date.boundingBox()).y);
});

test('transparent arrows contrast with changing forecast and biodynamic backgrounds', async ({ page }) => {
  await page.goto('/', { waitUntil: 'load' });
  const weather = page.locator('#weatherForecastBox');
  const weatherArrow = weather.locator('[data-direction="left"]');
  for (const [scene, ink] of [
    ['clear-night', 'rgb(244, 248, 255)'],
    ['cloudy-day', 'rgb(20, 37, 45)'],
    ['rain-night', 'rgb(240, 247, 250)'],
  ]) {
    await weather.evaluate((tile, scene) => { tile.className = `astro-box forecast-scene-${scene}`; }, scene);
    await expect(weatherArrow).toHaveCSS('color', ink);
    await expect(weatherArrow).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
  }
  const bioArrow = page.locator('#bioBox [data-direction="right"]');
  for (const [accent, ink] of [['#111111', 'rgb(255, 255, 255)'], ['#ffffe0', 'rgb(39, 49, 58)']]) {
    const now = new Date();
    const payload = {
      ok: true, tz: 'UTC',
      current: { sign: 'Test', timestamp: now.toISOString(), element: 'Earth', plant_part: 'Root' },
      calendar: [-1, 0, 1].map(offset => ({
        date: new Date(now.getTime() + offset * 86400000).toISOString().slice(0, 10),
        segments: [
          { sign: 'Test', start: '00:00', end: '12:00', accent: '#ffffff', color: '#ffffff' },
          { sign: 'Test', start: '12:00', end: '24:00', accent, color: accent },
        ],
      })),
    };
    await page.route('**/', async route => {
      const response = await route.fetch();
      const html = replaceDashboardConfig(await response.text(), { biodynamicData: payload });
      await route.fulfill({ response, body: html });
    });
    await page.reload({ waitUntil: 'load' });
    await expect(bioArrow).toHaveCSS('color', ink);
    await expect(bioArrow).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
  }
});
