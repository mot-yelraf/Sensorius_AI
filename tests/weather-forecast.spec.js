import { test, expect } from '@playwright/test';

test('Weather in motion rotates through five layers every 13 seconds when idle and visible', async ({ page }) => {
  await page.route('https://embed.windy.com/**', route => route.fulfill({ contentType: 'text/html', body: 'Windy map' }));
  const now = new Date('2026-09-09T16:00:00Z');
  await page.clock.install({ time: now });
  await page.clock.pauseAt(new Date(now.getTime() + 1_000));
  await page.goto('/weather-forecast?documentation=true&units=Metric');

  const tile = page.locator('.map-card');
  const map = tile.locator('[data-windy-map]');
  const activate = tile.getByRole('button', { name: 'Click to interact with map' });
  const layers = tile.getByRole('list', { name: 'Map layers' });
  const interaction = tile.locator('[data-windy-interaction]');
  const waitForMapIntersection = () => interaction.evaluate(element => new Promise(resolve => {
    const observer = new IntersectionObserver(([entry]) => {
      observer.disconnect();
      resolve(entry.isIntersecting);
    });
    observer.observe(element);
  }));
  const expectLayer = async layer => {
    const params = new URL(await map.getAttribute('src')).searchParams;
    expect(params.get('overlay')).toBe(layer);
    expect(params.get('lat')).toBe('39.7000');
    expect(params.get('lon')).toBe('-104.9000');
    expect(params.get('metricWind')).toBe('km/h');
    const current = layers.locator('[aria-current="true"]');
    await expect(current).toHaveCount(1);
    await expect(current).toHaveAttribute('data-windy-overlay', layer);
    await expect(current).not.toHaveCSS('border-top-color', 'rgba(0, 0, 0, 0)');
  };

  await expect(layers.getByRole('listitem')).toHaveText(['Radar', 'Satellite', 'Wind', 'Rain and thunder', 'Temperature']);
  await interaction.scrollIntoViewIfNeeded();
  expect(await waitForMapIntersection()).toBe(true);
  await page.clock.runFor(12_999);
  await expectLayer('radar');
  await page.clock.runFor(1);
  await expectLayer('satellite');

  for (const layer of ['wind', 'rain', 'temp', 'radar']) {
    await page.clock.runFor(13_000);
    await expectLayer(layer);
  }

  await expect(map).toHaveCSS('pointer-events', 'none');
  await activate.click();
  await expect(tile).toHaveClass(/is-active/);
  await expect(map).toHaveCSS('pointer-events', 'auto');
  await page.clock.runFor(26_000);
  await expectLayer('radar');
  await page.mouse.move(0, 0);
  await expect(activate).toBeVisible();
  await page.clock.runFor(13_000);
  await expectLayer('satellite');

  await page.locator('.caelus-title-line').scrollIntoViewIfNeeded();
  expect(await waitForMapIntersection()).toBe(false);
  await page.clock.runFor(26_000);
  await expectLayer('satellite');
});

// Allow the added FL/WC rows and legend while keeping all forecast content bounded.
const cardBudgets = [{ width: 1440, height: 546 }, { width: 1024, height: 620 }, { width: 390, height: 810 }];
for (const budget of cardBudgets) {
  test(`Caelus daily ranges fit the existing card at ${budget.width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width: budget.width, height: 1000 });
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      return url.hostname === '127.0.0.1' || url.hostname === 'localhost' ? route.continue() : route.abort();
    });
    for (const units of ['Metric', 'Imperial']) {
      const response = await page.goto(`/weather-forecast?units=${units}`, { waitUntil: 'domcontentloaded' });
      expect(response.ok()).toBe(true);
      const caelusIcon = page.getByRole('img', { name: 'Caelus', exact: true });
      await expect(caelusIcon).toBeVisible();
      await expect(caelusIcon).toHaveAttribute('title', /primordial god of the sky in Roman mythology[\s\S]*— Wikipedia, ‘Caelus’$/);
      const card = page.locator('.forecast-panel');
      await expect(card.locator('[data-forecast-heading-date]')).toHaveText('Forecast for Wednesday, September 9 2026');
      await expect(card.getByRole('heading', { name: 'Partly cloudy' })).toBeVisible();
      await expect(card.locator('.forecast-main-icon img')).toHaveAttribute('src', /\/partly-cloudy\.svg\?/);
      const rangeHeading = card.getByRole('heading', { name: 'Forecast from Now until Midnight' });
      const historyHeading = card.locator('.forecast-history-label');
      await expect(rangeHeading).toBeVisible();
      await expect(rangeHeading).toHaveCSS('font-weight', '700');
      await expect(historyHeading).toHaveCSS('font-weight', '700');
      await expect(rangeHeading).toHaveCSS('font-size', await historyHeading.evaluate(el => getComputedStyle(el).fontSize));
      await expect(card).not.toContainText('Updated from');
      await expect(card.getByRole('button', { name: '6-day details' })).toHaveCount(0);
      await expect(card.locator('.forecast-synopsis')).toContainText('then rain showers around 8 PM');
      await expect(card.locator('.forecast-hour:visible').first()).toContainText('RH 55%');
      await expect(card.locator('.forecast-hour:visible').first()).toContainText(units === 'Metric' ? 'Wind 14 km/h' : 'Wind 9 mph');
      const initialHeight = (await card.boundingBox()).height;
      const history = card.locator('[data-weather-history]');
      await expect(history).toHaveAttribute('data-status', 'ready');
      await expect(history).toContainText('Historical Min, Max, Avg 1991–2026 for 18-Sep');
      await expect(history).toHaveAttribute('title', /through 2026-09-13.*35 samples/);
      await expect(history.locator('[data-history-value="temperature_c"]')).toHaveText(units === 'Metric' ? 'Min 6.7°C (1993)Max 30.7°C (2016)Avg 20.0°C' : 'Min 44.1°F (1993)Max 87.3°F (2016)Avg 68.0°F');
      await expect(history.locator('[data-history-value="humidity_pct"]')).toHaveText('Min 10% (1993)Max 100% (2016)Avg 55%');
      await expect(history.locator('[data-history-value="wind_kmh"]')).toHaveText(units === 'Metric' ? 'Min 0.3 km/h (1993)Max 28.2 km/h (2016)Avg 16.1 km/h' : 'Min 0.2 mph (1993)Max 17.5 mph (2016)Avg 10.0 mph');
      await expect(history.locator('[data-history-value="rain_mm"]')).toHaveText(units === 'Metric' ? 'Min 0.0 mm (1993)Max 21.1 mm (2016)Avg 2.5 mm' : 'Min 0.00 in (1993)Max 0.83 in (2016)Avg 0.10 in');
      const originalHeight = (await card.boundingBox()).height;
      expect(originalHeight).toBe(initialHeight);
      const days = card.locator('.forecast-day');
      await expect(days).toHaveCount(6);
      for (const day of await days.all()) {
        await expect(day.locator('time')).toBeVisible();
        await expect(day.locator('.forecast-glyph')).toBeVisible();
        await expect(day).toContainText(units === 'Metric' ? '17.8-30.0°C' : '64-86°F');
        await expect(day).toContainText('RH 35-85%');
        await expect(day).toContainText(units === 'Metric' ? 'Wind 4-29 km/h' : 'Wind 2-18 mph');
        await expect(day).toContainText('Rain 59%');
        expect(await day.evaluate(element => Array.from(element.querySelectorAll('time, strong, small')).every(row => row.scrollWidth <= row.clientWidth + 1))).toBe(true);
      }
      expect((await card.boundingBox()).height).toBeLessThanOrEqual(budget.height);
      await card.screenshot({ path: testInfo.outputPath(`forecast-${units}.png`) });
      await card.getByRole('button', { name: 'Show next forecast hour' }).click();
      await expect(card.locator('[data-hourly-status]')).toHaveText('Hours 2–9 of 24');
      await page.goto(`/weather-forecast?units=${units}&native=true`);
      const synopsis = card.locator('.forecast-synopsis');
      await expect(synopsis).toContainText('This Afternoon (NWS · original units)');
      await expect(history).toHaveAttribute('data-status', 'ready');
      expect((await card.boundingBox()).height).toBe(originalHeight);
      await synopsis.focus();
      await page.keyboard.press('End');
      await expect.poll(() => synopsis.evaluate(el => el.scrollTop)).toBeGreaterThan(0);
    }
  });
}


test('all nine bundled glyphs render without remote assets or emoji fonts', async ({ page }, testInfo) => {
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    return ['127.0.0.1', 'localhost'].includes(url.hostname) ? route.continue() : route.abort();
  });
  await page.goto('/weather-forecast');
  const glyphs = ['sunny', 'partly-cloudy', 'cloudy', 'rain', 'snow', 'thunder', 'fog', 'clear-night', 'partly-cloudy-night'];
  await page.setContent(`<body style="background:#163c49;color:white;font-family:Arial;display:flex;flex-wrap:wrap;gap:20px;padding:24px">${glyphs.map(key => `<figure style="margin:0;text-align:center;width:160px"><img alt="${key}" width="96" height="96" src="/ui_static/weather_forecast/glyphs/${key}.svg"><figcaption>${key}</figcaption></figure>`).join('')}</body>`);
  await page.locator('img').evaluateAll(images => Promise.all(images.map(image => image.decode())));
  for (const img of await page.locator('img').all()) {
    expect(await img.evaluate(image => image.naturalWidth)).toBeGreaterThan(0);
  }
  await page.screenshot({ path: testInfo.outputPath('nine-weather-glyphs.png') });
});


test('historical averages load asynchronously and show missing values without changing card height', async ({ page }) => {
  let calls = 0;
  await page.route('**/api/weather-climate', route => route.fulfill({ json: ++calls === 1
    ? { status: 'warming' } : { status: 'unavailable' } }));
  await page.goto('/weather-forecast', { waitUntil: 'domcontentloaded' });
  const row = page.locator('[data-weather-history]');
  await expect(row).toHaveAttribute('data-status', 'warming');
  const height = (await page.locator('.forecast-panel').boundingBox()).height;
  await expect(row).toHaveAttribute('data-status', 'unavailable', { timeout: 10000 });
  await expect(row.locator('[data-history-value]')).toHaveText(Array(4).fill('Min —Max —Avg —'));
  expect((await page.locator('.forecast-panel').boundingBox()).height).toBe(height);
});


for (const width of [1440, 390]) {
  test(`thermal readings and hourly estimates render at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 1000 });
    await page.route('**/*', route => ['127.0.0.1', 'localhost'].includes(new URL(route.request().url()).hostname) ? route.continue() : route.abort());
    for (const station of ['ecowitt-pr-check', 'weewx-station', 'custom-weather-station', 'aht-local']) {
      for (const units of ['Imperial', 'Metric']) {
        await page.goto(`/weather-forecast?thermal=true&station=${station}&units=${units}`);
        const current = page.locator('[data-readings-thermal]');
        if (station === 'aht-local') {
          await expect(current).toBeHidden();
        } else {
          await expect(current).toBeVisible();
          await expect(current).toContainText(units === 'Imperial' ? 'Feels Like5.9 °FWind Chill6.2 °F' : 'Feels Like-14.5 °CWind Chill-14.3 °C');
          expect(await current.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
        }
        const hour = page.locator('.forecast-hour:visible').first();
        await expect(hour.locator('[aria-label="Feels Like"]')).toContainText(units === 'Imperial' ? 'FL 87.6°F' : 'FL 30.9°C');
        await expect(hour.locator('[aria-label="Wind Chill"]')).toHaveText('WC —');
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        if (station === 'ecowitt-pr-check') {
          await page.locator('.conditions-row').screenshot({ path: testInfo.outputPath(`thermal-${width}-${units}.png`) });
        }
      }
    }
  });
}


test('current readings show the station ID and measurement time through live updates', async ({ page }) => {
  await page.clock.install();
  let payload = {
    ok: true, sensor_id: 'ecowitt-f85b1b51804c', sensor_label: 'ECOWITT-51804C', is_ecowitt: true,
    location: 'Weather Station', timestamp: '2026-09-09T16:24:00Z',
    display_metrics: [{ name: 'Temperature_F', value: 39.9, unit: '°F' }],
    thermal_metrics: [{ key: 'feels_like', name: 'Feels Like', value: 37.3, unit: '°F' }, { key: 'wind_chill', name: 'Wind Chill', value: null, unit: '°F' }],
    refresh_interval_sec: 60,
  };
  await page.route('**/api/weather-forecast-app/current-readings', route => route.fulfill({ json: payload }));
  await page.goto('/weather-forecast?thermal=true&station=ecowitt-f85b1b51804c');
  const sensor = page.locator('[data-readings-sensor]');
  const footer = page.locator('[data-readings-footer]');
  const measurementTime = footer.locator('time[data-readings-time]');
  const measurementLabel = footer.getByText('Last Reading', {exact: true});
  const current = page.locator('[data-readings-thermal]');
  await expect(page.locator('.station-intro')).not.toContainText('Last observation');
  await expect(sensor).toHaveText('ECOWITT-51804C');
  await expect(measurementTime).toHaveText('Sep 9, 2026 · 9:00 AM');
  await expect(page.locator('.readings-panel').getByText('Live', {exact: true})).toHaveCount(0);
  expect((await measurementLabel.boundingBox()).y).toBeLessThan((await measurementTime.boundingBox()).y);
  await page.clock.fastForward(61000);
  await expect(current).toHaveText('Feels Like37.3 °FWind Chill—');
  await expect(sensor).toHaveText('ECOWITT-51804C');
  await expect(measurementTime).toHaveText('Sep 9, 2026 · 10:24 AM');
  await expect(measurementTime).toHaveAttribute('datetime', payload.timestamp);
  await expect(footer).not.toContainText('Station reporting');
  payload = { ok: false, sensor_id: 'aht-local', location: 'Greenhouse', display_metrics: [] };
  await page.clock.fastForward(61000);
  await expect(sensor).toHaveText('aht-local');
  await expect(measurementTime).toBeHidden();
  await expect(measurementLabel).toBeHidden();
  await expect(current).toBeHidden();
  await expect(current).toBeEmpty();
});

test('the Current Readings icon follows the refreshed hourly forecast', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-09-09T15:58:00Z') });
  await page.clock.pauseAt(new Date('2026-09-09T15:58:30Z'));
  await page.route('**/weather-forecast?force_refresh=true', async route => {
    const response = await route.fetch();
    const body = (await response.text()).replaceAll('/partly-cloudy.svg?', '/rain.svg?');
    await route.fulfill({ response, body });
  });
  await page.goto('/weather-forecast', { waitUntil: 'domcontentloaded' });
  const readingsIcon = page.locator('[data-readings-weather-icon] img');
  const forecastIcon = page.locator('.forecast-main-icon img');
  await expect(readingsIcon).toHaveAttribute('src', /\/partly-cloudy\.svg\?/);
  await expect(readingsIcon).toHaveAttribute('src', await forecastIcon.getAttribute('src'));
  await expect(page.locator('#daylightDuration')).toHaveText('09h 47m of daylight');
  await page.clock.fastForward(90_100);
  await expect(readingsIcon).toHaveAttribute('src', /\/rain\.svg\?/);
  await expect(readingsIcon).toHaveAttribute('src', await forecastIcon.getAttribute('src'));
});

test('the full-width Windy map reloads and Caelus headings use the station-local date', async ({ page }) => {
  let windyLoads = 0;
  await page.route('https://embed.windy.com/**', route => {
    windyLoads++;
    return route.fulfill({ body: '<p>Radar</p>', contentType: 'text/html' });
  });
  await page.route('**/api/weather-forecast-app/astronomy', route => route.fulfill({
    json: { updated_at: '2026-09-11T02:00:00Z' },
  }));
  await page.goto('/weather-forecast');
  const map = page.locator('.map-card');
  const reload = map.getByRole('button', { name: 'Reload', exact: true });
  const readingsHeading = page.locator('.readings-panel .eyebrow');
  const sunMoonHeading = page.locator('.daylight-card .eyebrow');
  await expect(map).not.toContainText('Regional radar');
  await expect(page.getByRole('heading', { name: 'Lunar Calendar', exact: true })).toHaveCount(0);
  await expect(readingsHeading).toHaveText('Current readings - September 9');
  await expect(sunMoonHeading).toHaveText('Sun & Moon - September 9');
  const styles = await page.locator('.readings-panel .eyebrow, .forecast-panel [data-forecast-heading-date], .daylight-card .eyebrow, .map-card .eyebrow')
    .evaluateAll(headings => headings.map(heading => {
      const { fontFamily, fontSize, fontWeight, letterSpacing, textTransform } = getComputedStyle(heading);
      return { fontFamily, fontSize, fontWeight, letterSpacing, textTransform };
    }));
  expect(styles).toEqual(Array(4).fill(styles[0]));
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 844 });
    const [row, card, iframe, header, title, activate, layers, tools] = await page.locator('#map').evaluate(element => {
      const selectors = ['.map-card', 'iframe', '.map-heading', '.map-title .eyebrow', '[data-windy-activate]', '.map-layers', '.map-tools'];
      return [element, ...selectors.map(selector => element.querySelector(selector))].map(part => part.getBoundingClientRect().toJSON());
    });
    expect(card.x).toBeCloseTo(row.x, 0);
    expect(card.width).toBeCloseTo(row.width, 0);
    expect(card.width - iframe.width).toBeLessThanOrEqual(2);
    expect(activate.x).toBeCloseTo(title.x, 0);
    expect(activate.y).toBeGreaterThanOrEqual(title.bottom);
    expect(activate.height).toBeLessThanOrEqual(28);
    expect(layers.x + layers.width / 2).toBeCloseTo(header.x + header.width / 2, 0);
    if (width === 1440) {
      expect(layers.x).toBeGreaterThan(activate.right);
      expect(layers.right).toBeLessThan(tools.x);
    } else {
      expect(layers.y).toBeGreaterThanOrEqual(activate.bottom);
    }
  }
  await map.locator('iframe').evaluate(frame => { frame.src = 'https://embed.windy.com/embed2.html'; });
  await expect.poll(() => windyLoads).toBe(1);
  await reload.click();
  await expect.poll(() => windyLoads).toBe(2);
  await expect(reload).toBeEnabled();
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(readingsHeading).toHaveText('Current readings - September 10');
  await expect(sunMoonHeading).toHaveText('Sun & Moon - September 10');
});

test('Caelus renders the equinox and local equilux and updates the equilux row', async ({ page }) => {
  await page.route('https://embed.windy.com/**', route => route.abort());
  let nextEquilux = { label: 'Spring Equilux', date: 'Sep 19, 2026', at: '2026-09-19' };
  await page.route('**/api/weather-forecast-app/astronomy', route => route.fulfill({ json: {
    updated_at: '2026-09-09T15:00:00Z',
    next_season_label: 'September Equinox', next_season_date: 'Sep 23, 2026',
    next_season_at: '2026-09-23T10:05:00+10:00', next_equilux: nextEquilux,
  } }));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/weather-forecast?documentation=true');
  const seasonal = page.getByRole('region', { name: 'Next seasonal event' });
  const equilux = seasonal.locator('#nextEquilux');
  await expect(seasonal.locator('#nextSeasonLabel')).toHaveText('September Equinox');
  await expect(equilux).toBeVisible();
  await expect(equilux.locator('strong')).toHaveText('Autumn Equilux');

  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(equilux.locator('strong')).toHaveText('Spring Equilux');
  await expect(equilux.locator('time')).toHaveText('Sep 19, 2026');
  await expect(equilux.locator('time')).toHaveAttribute('datetime', '2026-09-19');
  await expect(seasonal.locator('#nextSeasonDate')).toHaveText('Sep 23, 2026');

  nextEquilux = null;
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(equilux).toBeHidden();
});

test('Caelus draws a day and night chart with aligned event times', async ({ page }) => {
  const sun = [[0, -40], [360, 0], [720, 53], [1080, 0], [1440, -40]];
  const moon = [[0, 40], [250, 0], [720, -30], [1050, 0], [1440, 40]];
  await page.addInitScript(() => {
    const bezier = CanvasRenderingContext2D.prototype.bezierCurveTo;
    window.daySkySegments = [];
    CanvasRenderingContext2D.prototype.bezierCurveTo = function (...args) {
      if (this.canvas.id === 'daySkyCanvas') window.daySkySegments.push(args);
      return bezier.apply(this, args);
    };
  });
  await page.route('**/api/sky-positions', route => route.fulfill({ json: {
    ok: true, tz: 'America/Denver', sunrise: '06:00', sun_noon: '12:00', sunset: '18:00',
    moon_rise_today: '17:30', moon_set_today: '04:10',
    sun_points: sun.map(([m, e]) => ({ m, e })), moon_points: moon.map(([m, e]) => ({ m, e })),
  } }));
  await page.route('**/api/weather-forecast-app/astronomy', route => route.fulfill({ json: {
    updated_at: '2026-09-09T16:24:00Z', sunrise: '06:00', solar_noon: '12:00', sunset: '18:00',
    moonrise: '17:30', moonset: '04:10', daylight_minutes: 720,
  } }));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/weather-forecast');
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  const chart = page.getByRole('img', { name: '24 hour Sun and Moon position chart' });
  await expect(page.locator('#solarNoonTime')).toHaveText('12:00 PM');
  await expect(page.locator('#mapMoonriseTime')).toHaveText('5:30 PM');
  await expect(page.locator('#mapMoonsetTime')).toHaveText('4:10 AM');
  await expect(page.locator('#daylightDuration')).toHaveText('12h 00m of daylight');
  const graph = await chart.boundingBox();
  expect((await page.locator('#mapSunsetTime').boundingBox()).y).toBeLessThan(graph.y);
  expect((await page.locator('#mapMoonriseTime').boundingBox()).y).toBeGreaterThan(graph.y + graph.height);
  await expect.poll(() => chart.evaluate(canvas => {
    const context = canvas.getContext('2d');
    return [[100, 40], [300, 40], [500, 40], [300, 195]].map(([x, y]) => Array.from(context.getImageData(x, y, 1, 1).data));
  })).toEqual([[223, 241, 255, 255], [223, 241, 255, 255], [223, 241, 255, 255], [8, 15, 28, 255]]);
  const sunriseJoins = await chart.evaluate(canvas => {
    const crossing = window.SensoriusSkyPositions.dayX(canvas, 360);
    const segments = window.daySkySegments;
    const index = segments.findIndex(segment => segment[4] === crossing);
    const incoming = segments[index];
    const outgoing = segments[index + 1];
    const [x, y] = incoming.slice(4);
    return [(y - incoming[3]) / (x - incoming[2]), (outgoing[1] - y) / (outgoing[0] - x)];
  });
  expect(sunriseJoins[0]).toBeCloseTo(sunriseJoins[1], 8);
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 844 });
    await expect.poll(async () => {
      const alignment = await chart.evaluate(canvas => [
        ['mapSunriseTime', 360], ['solarNoonTime', 720], ['mapSunsetTime', 1080],
        ['mapMoonriseTime', 1050], ['mapMoonsetTime', 250],
      ].map(([id, minute]) => {
        const label = document.getElementById(id).parentElement.getBoundingClientRect();
        const graph = canvas.getBoundingClientRect();
        const x = graph.left + canvas.clientLeft + window.SensoriusSkyPositions.dayX(canvas, minute) / canvas.width * canvas.clientWidth;
        return Math.abs(label.left + label.width / 2 - x);
      }));
      return Math.max(...alignment);
    }).toBeLessThan(1.5);
  }
});
