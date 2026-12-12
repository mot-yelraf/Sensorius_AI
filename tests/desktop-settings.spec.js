import { test, expect } from '@playwright/test';

// Screen geometry can disagree with the available desktop window geometry.
for (const screenWidth of [1, 600]) {
  test(`wide desktop settings ignore a ${screenWidth}px screen report`, async ({ browser, baseURL }, testInfo) => {
    const page = await browser.newPage({
      baseURL,
      viewport: { width: 1280, height: 900 },
      screen: { width: screenWidth, height: 900 },
      hasTouch: false,
      isMobile: false,
    });
    try {
      await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
      await page.goto('/', { waitUntil: 'domcontentloaded' });
      // Confirm the browser really matches the old, faulty screen-only fallback.
      expect(await page.evaluate(() => matchMedia('(max-device-width:700px)').matches)).toBe(true);
      await page.getByRole('link', { name: 'Open General Settings' }).click();
      const general = page.locator('#setupPiModal');
      await expect(general).toBeVisible();
      await expect(general).not.toHaveClass(/(^|\s)mobile-settings(\s|$)/);
      await expect(general.locator('.mobile-settings-nav')).toBeHidden();
      await expect(general.locator('.system-settings-menu')).toBeVisible();
      await expect(general.locator('.system-settings-content')).toBeVisible();
      const display = general.locator('[data-runtime-section="system-display"]');
      await display.locator(':scope > summary').click();
      const selectors = ['language_mode', 'unit_system', 'metric_set', 'display_style'];
      const columns = [];
      for (const id of selectors) {
        const control = display.locator(`#${id}`);
        await expect(control).toBeVisible();
        columns.push(await control.boundingBox());
      }
      for (let index = 1; index < columns.length; index++) {
        expect(columns[index].y).toBeCloseTo(columns[0].y, 0);
        expect(columns[index].x).toBeGreaterThan(columns[index - 1].x);
      }
      const gaugeSize = display.locator('#gauge_size');
      await expect(gaugeSize).toBeVisible();
      const gaugeBox = await gaugeSize.boundingBox();
      const displayStyleBox = columns.at(-1);
      expect(gaugeBox.x).toBeCloseTo(displayStyleBox.x, 0);
      expect(gaugeBox.y).toBeGreaterThan(displayStyleBox.y + displayStyleBox.height);
      await display.locator('#display_style').selectOption('Graph24hr');
      await expect(gaugeSize).toBeHidden();
      const order = display.locator('details').filter({ has: page.locator('summary', { hasText: /^Sensorius Dashboard Order$/ }) });
      await order.locator('summary').click();
      await expect(order.locator('#sensor_row_order')).toHaveValue('location_device');
      await expect(order.locator('#switch_row_order')).toHaveValue('location_device');
      await order.locator('#sensor_row_order').selectOption('existing');
      await expect(order.locator('#sensor_row_order')).toHaveValue('existing');
      await expect(order.locator('#switch_row_order')).toHaveValue('location_device');
      const sections = await display.locator('details > summary').allTextContents();
      expect(sections.indexOf('Sensorius Dashboard Order')).toBeLessThan(sections.indexOf('Sensorius Dashboard Theme'));
      await general.getByRole('button', { name: 'Close General Settings' }).click();
      for (const kind of ['Sensor', 'Switch']) {
        await page.evaluate(kind => kind === 'Sensor'
          ? window.editSensorSettings('aht-pr-check')
          : window.editSwitchSettings('switch-pr-check'), kind);
        const root = page.locator(`#${kind.toLowerCase()}SettingsModal`);
        await expect(root).toBeVisible();
        await expect(root).not.toHaveClass(/(^|\s)mobile-settings(\s|$)/);
        await expect(root.locator('.mobile-settings-nav')).toBeHidden();
        await expect(root.locator('.mobile-settings-menu')).toBeVisible();
        await expect(root.locator('.mobile-settings-content')).toBeVisible();
        await expect(root.locator('#location')).toBeVisible();
        if (kind === 'Sensor') {
          const finish = root.getByLabel('Metric Tile Style');
          await finish.scrollIntoViewIfNeeded();
          await expect(finish).toHaveValue('Theme');
          const finishBox = await finish.boundingBox();
          const locationBox = await root.getByLabel('Location', {exact: true}).boundingBox();
          expect(finishBox.y).toBeCloseTo(locationBox.y, 0);
          expect(finishBox.x).toBeGreaterThan(locationBox.x + locationBox.width);
          expect(finishBox.width).toBeCloseTo(locationBox.width, 0);
          const metricsBox = await root.locator('.display-metrics-section').boundingBox();
          expect(finishBox.y + finishBox.height).toBeLessThan(metricsBox.y);
          await expect(finish.locator('option')).toHaveText(['Theme', 'Chrome', 'Brass', 'Mahogany & Brass']);
          await finish.selectOption('Mahogany & Brass');
          await expect(finish).toHaveValue('Mahogany & Brass');
          const selectProperties = ['appearance', 'minHeight', 'lineHeight', 'paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft', 'borderRadius', 'backgroundSize', 'backgroundPosition'];
          const finishStyle = await finish.evaluate((el, properties) => properties.map(key => getComputedStyle(el)[key]), selectProperties);
          const metricStyle = await root.locator('#metric_2').evaluate((el, properties) => properties.map(key => getComputedStyle(el)[key]), selectProperties);
          expect(finishStyle).toEqual(metricStyle);
          expect(await finish.evaluate(el => {
            const style = getComputedStyle(el);
            const context = document.createElement("canvas").getContext("2d");
            context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
            return context.measureText(el.selectedOptions[0].textContent.trim()).width <= el.clientWidth - Number.parseFloat(style.paddingLeft) - Number.parseFloat(style.paddingRight);
          })).toBe(true);
          await page.screenshot({ path: testInfo.outputPath('sensor-tile-style-setting.png') });
        }
        await page.goto('/', { waitUntil: 'domcontentloaded' });
      }
      await expect(page.locator('meta[name="viewport"]')).toHaveCount(0);
    } finally {
      await page.close();
    }
  });
}
