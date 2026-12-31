import { test, expect } from '@playwright/test';

test('magnifier follows the pointer and mirrors dashboard text and live canvas pixels', async ({ page }) => {
  await page.setViewportSize({ width: 1100, height: 760 });
  await page.route('https://cdn.jsdelivr.net/**', route => route.abort());
  let temperature = 72.4;
  await page.route('**/*json_only=true*', route => route.fulfill({ json: {
    values: { 'aht-pr-check': { Temperature: temperature } },
  } }));
  await page.goto('/');
  const button = page.getByRole('button', { name: 'Magnify dashboard' });
  await expect(button).toHaveAttribute('aria-pressed', 'false');
  await button.focus();
  await page.keyboard.press('Space');
  await expect(button).toHaveAttribute('aria-pressed', 'true');

  const source = page.locator('#aht-pr-check_TemperatureGauge');
  await source.scrollIntoViewIfNeeded();
  const bounds = await source.boundingBox();
  const center = { x: bounds.x + bounds.width / 2, y: bounds.y + bounds.height / 2 };
  await page.mouse.move(center.x, center.y);
  const lens = page.locator('.dashboard-magnifier');
  await expect(lens).toBeVisible();
  const mirror = page.frameLocator('.dashboard-magnifier iframe');
  await expect(mirror.locator('#aht-pr-check_Temperature_val')).toHaveText('72.4 °C');
  await expect(page.locator('#aht-pr-check_Temperature_val')).toHaveCount(1);
  expect(await lens.locator('iframe').evaluate(frame => new DOMMatrix(getComputedStyle(frame).transform).a)).toBe(2);

  const lensBounds = await lens.boundingBox();
  await page.mouse.move(center.x + 15, center.y + 10);
  await expect.poll(async () => (await lens.boundingBox()).x).not.toBe(lensBounds.x);
  const hitTest = await lens.evaluate(element => {
    const { x, y } = element.getBoundingClientRect();
    return element.contains(document.elementFromPoint(x + 12, y + 12));
  });
  expect(hitTest).toBe(false);

  await source.evaluate(canvas => {
    const context = canvas.getContext('2d');
    context.fillStyle = '#e01070';
    context.fillRect(0, 0, canvas.width, canvas.height);
  });
  await expect.poll(() => lens.locator('canvas').evaluate(canvas =>
    Array.from(canvas.getContext('2d').getImageData(canvas.width / 2, canvas.height / 2, 1, 1).data)
  )).toEqual([224, 16, 112, 255]);
  const screenshot = await lens.screenshot();
  const paintedPixel = await page.evaluate(async encoded => {
    const image = new Image();
    image.src = 'data:image/png;base64,' + encoded;
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = image.width;
    canvas.height = image.height;
    const context = canvas.getContext('2d');
    context.drawImage(image, 0, 0);
    return Array.from(context.getImageData(image.width / 2, image.height / 2, 1, 1).data);
  }, screenshot.toString('base64'));
  expect(paintedPixel).toEqual([224, 16, 112, 255]);
  temperature = 18.5;
  await page.evaluate(() => window.updateGauges({ ignoreVisibility: true, ignoreModal: true }));
  await expect(mirror.locator('#aht-pr-check_Temperature_val')).toHaveText('18.5 °C');

  await page.keyboard.press('Escape');
  await expect(lens).toHaveCount(0);
  await expect(button).toHaveAttribute('aria-pressed', 'false');
  await button.click();
  await expect(button).toHaveAttribute('aria-pressed', 'true');
  await button.click();
  await expect(lens).toHaveCount(0);
});

test.describe('touch magnifier', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  test.beforeEach(async ({ page }) => {
    await page.route('https://cdn.jsdelivr.net/**', route => route.abort());
  });

  test('mobile dashboard scrolls natively while the magnifier follows a finger drag', async ({ page }) => {
    await page.goto('/');
    const button = page.getByRole('button', { name: 'Magnify dashboard' });
    await button.tap();
    await expect(button).toHaveAttribute('aria-pressed', 'true');
    const label = page.locator('#moonBox .astro-title');
    const point = await label.boundingBox();
    const touch = { x: point.x + point.width / 2, y: point.y + point.height / 2 };
    const session = await page.context().newCDPSession(page);
    await session.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [touch] });
    const lens = page.locator('.dashboard-magnifier');
    await expect(lens).toBeVisible();
    const initialScroll = await page.evaluate(() => window.scrollY);
    await session.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ ...touch, y: touch.y - 40 }] });
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(initialScroll);
    await expect(lens).toBeVisible();
    const scrollDuringSwipe = await page.evaluate(() => window.scrollY);
    const nextY = touch.y - 100;
    const lensHeight = await lens.evaluate(element => element.clientHeight);
    await session.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ ...touch, y: nextY }] });
    await expect.poll(() => lens.locator('iframe').evaluate(frame => new DOMMatrix(getComputedStyle(frame).transform).f))
      .toBeCloseTo(lensHeight / 2 - nextY * 2, 0);
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(scrollDuringSwipe);
    await session.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await expect(lens).toBeVisible();
    await button.tap();
    await expect(lens).toHaveCount(0);
    await expect(page.locator('.dashboard')).not.toHaveClass(/is-touch-magnifying/);
  });

  for (const [name, url, target] of [
    ['Ponoma', '/calendar', '#cosmicAttributesTitle'],
    ['Caelus', '/weather-forecast', '#station-title'],
  ]) {
    test(`${name} puts its magnifier immediately left of Close`, async ({ page }) => {
      await page.goto(url);
      const button = page.getByRole('button', { name: `Magnify ${name}` });
      const close = page.getByRole('link', { name: 'Return to Sensorius dashboard' });
      const buttonBounds = await button.boundingBox();
      const closeBounds = await close.boundingBox();
      expect(buttonBounds.x + buttonBounds.width).toBeLessThan(closeBounds.x);
      expect(buttonBounds.y).toBeCloseTo(closeBounds.y, 0);
      await expect(button).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
      await button.tap();
      await expect(button).toHaveAttribute('aria-pressed', 'true');
      await expect(button).not.toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
      const label = page.locator(target);
      await label.tap();
      const lens = page.locator('.dashboard-magnifier');
      await expect(lens).toBeVisible();
      await expect(page.frameLocator('.dashboard-magnifier iframe').locator(target)).toHaveText(await label.textContent());
      await button.tap();
      await expect(lens).toHaveCount(0);
      await expect(button).toHaveAttribute('aria-pressed', 'false');
      await expect(button).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    });
  }

  test('Moon Phase has its own magnifier and closes it with the dashboard', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: 'Open Lunar Calendar' }).tap();
    const moon = page.locator('#caelusMoonDialog');
    const button = moon.getByRole('button', { name: 'Magnify Moon Phase' });
    const close = moon.getByRole('button', { name: 'Close Lunar Calendar' });
    await expect(button).toBeVisible();
    const buttonBounds = await button.boundingBox();
    const closeBounds = await close.boundingBox();
    expect(buttonBounds.x + buttonBounds.width).toBeLessThan(closeBounds.x);
    await expect(button).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    await moon.evaluate(dialog => { dialog.scrollTop = 30; });
    await button.tap();
    await expect(button).toHaveAttribute('aria-pressed', 'true');
    await expect(button).toHaveCSS('background-color', 'rgb(126, 196, 193)');
    await moon.locator('.caelus-live-label').tap();
    const lens = page.locator('.dashboard-magnifier');
    await expect(lens).toBeVisible();
    const mirror = page.frameLocator('.dashboard-magnifier iframe').locator('#caelusMoonDialog');
    await expect.poll(() => mirror.evaluate(dialog => dialog.scrollTop)).toBe(await moon.evaluate(dialog => dialog.scrollTop));
    await button.tap();
    await expect(button).toHaveAttribute('aria-pressed', 'false');
    await expect(button).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    await button.tap();
    await close.tap();
    await expect(lens).toHaveCount(0);
    await page.getByRole('button', { name: 'Open Lunar Calendar' }).tap();
    await expect(button).toHaveAttribute('aria-pressed', 'false');
  });
});
