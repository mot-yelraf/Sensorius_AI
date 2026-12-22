/** Recapture documentation UI from an isolated fixture.
 * Usage: npm run docs:screenshots -- --output-dir /absolute/staging/directory
 * Optionally pass --only filename.png,another.png to refresh selected captures.
 * The desktop Caelus capture also loads the public Windy map using example coordinates.
 * Reserved example.com names and 192.0.2.0/24 addresses are intentional.
 */
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir, mkdtemp, readFile, rm} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {chromium} from 'playwright';

const root = path.resolve(import.meta.dirname, '..');
const outputIndex = process.argv.indexOf('--output-dir');
const output = outputIndex < 0 ? path.join(root, 'assets/screenshots') : path.resolve(process.argv[outputIndex + 1]);
const onlyIndex = process.argv.indexOf('--only');
const selected = onlyIndex < 0 ? null : new Set(process.argv[onlyIndex + 1].split(','));
const shouldCapture = filename => !selected || selected.has(filename);
const runtime = await mkdtemp(path.join(os.tmpdir(), 'sensorius-docs-'));
const captureId = randomUUID();
const origin = 'http://127.0.0.1:18772';
const now = Date.parse('2026-10-14T12:00:00Z');
const epoch = now / 1000;
const devices = [
  {device_id: 'co2-demo01', board_type: 'pico2w', firmware_version: 'v0.26.287.1', ip: '192.0.2.10', eligible: true},
  {device_id: 'avpd-demo02', board_type: 'xesp32s3', firmware_version: 'v0.26.287.1', ip: '192.0.2.20', eligible: true},
];
const ecowitt = {
  gateway_url: 'http://192.0.2.40', gateway_model: 'GW1200', label: 'Receiving Ecowitt weather data',
  enabled: true, observation_fresh: true,
  inventory: [
    {id: '12924', name: 'Outdoor weather array', family: 'WH69', reporting: true},
    {id: '52A1', name: 'Garden bed', model: 'WH52', channel: 1, reporting: true},
  ],
  soil_sensor_ids: ['52A1'], soil_interval_sec: 1800,
  smart_plugs: [{id: 1001, online: true, state: false}], poll_interval_sec: 60,
  smart_plug_interval_sec: 30, live_metric_count: 9, last_accepted_reading: '2026-10-14T11:59:55+00:00',
};
const payloads = {
  '/advanced/status': {auto_archive: true, archive_destination: 'folder', archive_folder_picker: true,
    archive_folder_path: '/mnt/cloud/Sensorius', db_retention_days: 90},
  '/advanced/database/status': {database_size: '2.4 GiB', disk_free: '182.1 GiB'},
  '/ecowitt/status': ecowitt,
  '/uwn/status': {enabled: false},
  '/acurite/status': {enabled: false},
  '/davis/status': {enabled: false},
  '/oregon/status': {enabled: false},
  '/api/nodus-ota/devices': {ok: true, devices},
  '/api/nodus-ota/jobs': {ok: true, jobs: []},
  '/device-locations': [
    {type: 'sensor', id: 'avpd-demo02', location: 'Greenhouse'},
    {type: 'sensor', id: 'co2-demo01', location: 'Garden Beds'},
    {type: 'switch', id: 'switch-demo', location: 'Greenhouse'},
  ],
  '/halt-device-list': {devices: ['avpd-demo02', 'co2-demo01', 'switch-demo']},
  '/scan-nodus-setup': {platform: 'Linux', found: true, ssids: ['Nodus_Setup'], message: 'Nodus setup network found'},
  '/remove-device-list': {
    devices: ['avpd-demo02', 'co2-demo01', 'ecowitt-demo', 'switch-demo'],
    device_details: Object.fromEntries([
      ['avpd-demo02', '192.0.2.20'], ['ecowitt-demo', '192.0.2.40'],
      ['co2-demo01', '192.0.2.10'], ['switch-demo', '192.0.2.30'],
    ].map(([id, ip]) => [id, {url: `http://${ip}:8000`, last_seen_s: 5}])),
  },
  '/sensor-settings/statistics': {ok: true, offline_events_24h: 1, last_offline_epoch: epoch - 1800,
    last_offline_event_label: '2026-10-14 11:30:00 UTC', last_packet_epoch: epoch - 5, data_packets_received: 1200},
  '/switch-settings/statistics': {ok: true, offline_events_24h: 0, switch_last_packet_epoch: epoch - 5,
    switch_channel_state_stats: [
      {channel_id: 's1-demo', row_label: 'S1 current state, age:', state: 'Off', state_epoch: epoch - 1800},
      {channel_id: 's2-demo', row_label: 'S2 current state, age:', state: 'On', state_epoch: epoch - 600},
    ]},
  '/advanced/automations': {groups: ['Indoor', 'Outdoor', 'Greenhouse', 'Other'], items: [
    {rule_id: 'lettuce-temperature-low', group: 'Greenhouse', switch_id: '__system__', enabled: false,
      script_json: JSON.stringify({name: 'Lettuce / Seedling / Temperature low alert', enabled: false,
        conditions: [{type: 'calendar', calendar_kind: 'date_range', calendar_start: '2026-10-14', calendar_end: '2026-11-01', calendar_timezone: 'UTC'},
          {type: 'sensor', sensor: 'avpd-demo02', metric: 'Temperature', op: '<', value: 10, hyst: 1}],
        actions: [{type: 'none', executor_switch_id: '__system__'}]})},
    {rule_id: 'lettuce-bd-tending', group: 'Greenhouse', switch_id: '__system__', enabled: false,
      script_json: JSON.stringify({name: 'Lettuce / Seedling / Favorable BD tending period', enabled: false,
        conditions: [{type: 'calendar', calendar_kind: 'bd_transitions', calendar_event: 'water', executor_switch_id: '__system__'}],
        actions: [{type: 'none', executor_switch_id: '__system__'}]})},
  ]},
  '/sensor-ids': ['avpd-demo02', 'co2-demo01'],
  '/sensor-metrics': ['Temperature', 'Rel-Humidity', 'Ambient VPD', 'Light Intensity'],
  '/graph-setups': {setups: []},
  '/sensor-directory': [{id: 'avpd-demo02', label: 'Greenhouse climate'}], '/notifications/rules': {rules: []},
  '/timezone-options': {options: ['UTC']},
};
const host = spawn(process.env.SENSORIUS_PYTHON || 'python3', [
  '-m', 'uvicorn', 'testApparatus.playwright_host:app', '--host', '127.0.0.1', '--port', '18772',
], {cwd: root, env: {...process.env, SENSORIUS_RUNTIME_ROOT: runtime, SENSORIUS_GUI: 'false',
  SENSORIUS_DOCS_CAPTURE_ID: captureId, SENSORIUS_EMAIL_ENABLED: 'false'}, stdio: ['ignore', 'ignore', 'pipe']});
let hostError = '';
host.stderr.on('data', data => { hostError = (hostError + data.toString()).slice(-3000); });
let browser;
try {
  await mkdir(output, {recursive: true});
  let ready = false;
  for (let attempt = 0; attempt < 100; attempt++) {
    if (host.exitCode !== null) throw new Error(`Isolated capture host failed: ${hostError}`);
    try {
      const response = await fetch(`${origin}/documentation-capture`);
      const data = await response.json();
      if (data.capture_id === captureId) { ready = true; break; }
    } catch { /* Wait only for our nonce-identified fixture, never another hub. */ }
    await delay(100);
  }
  assert(ready, 'The isolated documentation fixture did not become ready');
  browser = await chromium.launch({headless: true});
  const context = await browser.newContext({viewport: {width: 1200, height: 1200}, timezoneId: 'UTC', locale: 'en-US', serviceWorkers: 'block'});
  context.setDefaultTimeout(15000);
  let blockedWrites = 0;
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) {
      const library = [
        ['gaugeJS', 'gaugeJS/dist/gauge.min.js'],
        ['chart.js@', 'chart.js/dist/chart.umd.js'],
        ['chartjs-adapter', 'chartjs-adapter-date-fns/dist/chartjs-adapter-date-fns.bundle.min.js'],
        ['chartjs-plugin-annotation', 'chartjs-plugin-annotation/dist/chartjs-plugin-annotation.min.js'],
      ].find(([key]) => url.href.includes(key));
      return route.fulfill({contentType: 'application/javascript', body: library ? await readFile(path.join(root, 'node_modules', library[1])) : ''});
    }
    if (route.request().method() !== 'GET') {
      blockedWrites++;
      return route.fulfill({status: 405, json: {ok: false, error: 'Documentation capture is read-only'}});
    }
    if (url.pathname === '/graph-data') {
      const key = `${url.searchParams.get('sensor_id') || 'avpd-demo02'}::${url.searchParams.get('metric1') || 'Ambient VPD'}`;
      const ts = Array.from({length: 49}, (_, i) => new Date(now - 86400000 + i * 1800000).toISOString());
      return route.fulfill({json: {series: {[key]: {ts, vals: ts.map((_, i) => 1.2 + Math.sin(i / 8) * .3)}}}});
    }
    if (url.pathname === '/advanced/automation-library') return route.continue();
    if (url.pathname === '/sensor-metrics' && url.searchParams.get('input_units') === 'true') {
      return route.fulfill({json: {
        Temperature: {native_unit: '°C', unit: '°F', factor: 1.8, offset: 32},
        'Rel-Humidity': {native_unit: '%', unit: '%'},
        'Ambient VPD': {native_unit: 'kPa', unit: 'kPa'},
      }});
    }
    if (Object.hasOwn(payloads, url.pathname)) return route.fulfill({json: payloads[url.pathname]});
    if (['/edit-system', '/edit-sensor', '/edit-switch'].includes(url.pathname)) {
      url.searchParams.set('documentation', 'true');
      return route.continue({url: url.toString()});
    }
    if (['/', '/calendar', '/weather-forecast', '/api/weather-climate'].includes(url.pathname) || url.pathname.startsWith('/ui_static/')) return route.continue();
    // Background API requests receive empty fixture data, never live services.
    return route.fulfill({json: {ok: true, active: false, events: [], rules: [], items: []}});
  });

  async function pageWithDashboard() {
    const page = await context.newPage();
    await page.clock.setFixedTime(now);
    await page.goto(`${origin}/?documentation=true`);
    await page.waitForFunction(() => !!window.BackdropModal);
    return page;
  }

  async function auditAndCapture(page, locator, filename, frame) {
    await locator.waitFor({state: 'visible'});
    await page.evaluate(() => document.fonts.ready);
    // Check the rendered data before encoding pixels, including visible controls.
    const text = await locator.evaluate(element => [element.innerText,
      ...[...element.querySelectorAll('input, textarea, select')]
        .filter(control => control.getClientRects().length && getComputedStyle(control).visibility !== 'hidden')
        .map(control => control.value),
    ].join('\n'));
    for (const address of text.match(/\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b/g) || []) {
      assert(address.endsWith('@example.com'), `${filename}: non-example email detected`);
    }
    for (const ip of text.match(/\b(?:\d{1,3}\.){3}\d{1,3}\b/g) || []) {
      if (ip.split('.').some(part => Number(part) > 255)) continue;
      assert(ip.startsWith('192.0.2.'), `${filename}: non-documentation IP detected`);
    }
    assert(!/\b[\w-]+\.local\b|\/Users\/|\/home\/|\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b/i.test(text), `${filename}: private host/path/device identity detected`);
    const domains = text.match(/\b(?:[A-Za-z0-9-]+\.)+(?:com|net|org|arpa|test)\b/gi) || [];
    for (const domain of domains) assert(domain === 'example.com' || domain.endsWith('.example.com'), `${filename}: unexpected hostname detected`);
    const options = {path: path.join(output, filename), animations: 'disabled'};
    if (frame) await page.screenshot({...options, ...(frame === 'viewport' ? {} : {clip: frame})});
    else await locator.screenshot(options);
    console.log(`Captured and checked ${filename}`);
  }

  async function astronomy(view) {
    const response = await context.request.get(`${origin}/documentation-capture/astronomy?view=${view}`);
    assert(response.ok(), 'Example astronomy request failed');
    return response.json();
  }

  const calendarFile = 'biodynamic-calendar-overview.png';
  const dashboardFile = 'dashboard-overview.png';
  const mobileFile = 'sai_mobile_dashboard.png';
  if ([calendarFile, dashboardFile, mobileFile].some(shouldCapture)) {
    const example = await astronomy('dashboard');
    assert(example.biodynamic.ok && example.astro.ok && example.astro.cosmic_attributes?.planet_zodiac?.length,
      'The example calendar requires the bundled ephemeris');
    if (shouldCapture(calendarFile)) {
      const page = await context.newPage();
      await page.setViewportSize({width: 1540, height: 1170});
      await page.clock.setFixedTime(now);
      await page.route('**/api/biodynamic-calendar-app/calendar', route => route.fulfill({json: example.biodynamic}));
      await page.route('**/api/biodynamic-calendar-app/calendar-range?*', route => route.fulfill({json: {
        ok: true, months: [example.biodynamic],
      }}));
      await page.route('**/api/biodynamic-calendar-app/daily-summary?*', route => route.fulfill({json: {
        ok: true, summary: 'Biodynamic Hints\nCheck young plants and keep the garden beds evenly watered.',
      }}));
      await page.goto(`${origin}/calendar?documentation=true`);
      await page.locator('#calendar .selected[data-date="2026-10-14"]').waitFor();
      await page.locator('#planetaryAttributes .cosmic-group').first().waitFor();
      await auditAndCapture(page, page.locator('main.page'), calendarFile, 'viewport');
      await page.close();
    }
    for (const filename of [dashboardFile, mobileFile].filter(shouldCapture)) {
      const page = await context.newPage();
      const mobile = filename === mobileFile;
      const width = mobile ? 393 : 1920;
      await page.setViewportSize({width, height: mobile ? 1300 : 921});
      await page.clock.setFixedTime(now);
      await page.route('**/announcements/availability', route => route.fulfill({json: {available: true}}));
      await page.route('**/*json_only=true*', route => route.fulfill({json: {...example, values: {}}}));
      await page.route('**/api/weather-forecast?*', route => route.fulfill({json: {
        ok: true, provider: 'open_meteo', location: {timezone: 'America/Denver'},
        current_24h: {overall: 'Partly cloudy', temp_range: '44–68°F', rh_range: '36–73%',
          wind: 'Northwest at 4–9 mph', precip_probability: 10},
      }}));
      await page.goto(`${origin}/?documentation=true`);
      await page.waitForFunction(() => document.getElementById('update_time')?.textContent.includes('2026'));
      await page.waitForFunction(() => window.__updateGaugesLastOk);
      await page.waitForFunction(() => document.getElementById('bioDaylightLine')?.textContent.includes('Sunrise'));
      await page.waitForFunction(() => document.getElementById('forecastOverall')?.textContent === 'Partly cloudy');
      await page.locator('#playAnnouncements:enabled').waitFor();
      const sensorGroup = page.locator('#group_co2-demo01');
      assert.match(await sensorGroup.locator('.sensor-group-title').innerText(), /\bCO2-DEMO01\b/);
      const bounds = await (mobile ? sensorGroup : sensorGroup.locator('.metric-container[data-metric="CO2"]')).boundingBox();
      await auditAndCapture(page, page.locator('body'), filename, {
        x: 0, y: 0, width, height: Math.ceil(bounds.y + bounds.height + (mobile ? 8 : 35)),
      });
      await page.close();
    }
  }

  const caelusFiles = ['weather-forecast-overview.png', 'weather-forecast-mobile.png', 'weather-forecast-mobile-metrics.png'];
  if (caelusFiles.some(shouldCapture)) {
    const positions = await astronomy('caelus');
    assert(positions.ok && positions.sun_points.length && positions.moon_points.length, 'Caelus sky positions are missing');
    for (const filename of caelusFiles.filter(shouldCapture)) {
      const mobile = filename.includes('-mobile');
      const width = mobile ? 393 : 1540;
      const page = await context.newPage();
      await page.setViewportSize({width, height: mobile ? 1100 : 1800});
      if (mobile) await page.clock.setFixedTime(Date.parse('2026-09-09T15:20:00Z'));
      if (!mobile) {
        await page.route(/^https:\/\/(?:[a-z0-9-]+\.)*windy\.com\//i, route =>
          ['GET', 'HEAD'].includes(route.request().method()) ? route.continue() : route.abort());
      }
      await page.route('**/api/sky-positions', route => route.fulfill({json: positions}));
      await page.route('**/api/weather-climate', async route => {
        const response = await route.fetch();
        await route.fulfill({response, json: {...await response.json(), date: positions.date}});
      });
      await page.goto(`${origin}/weather-forecast?documentation=true&metrics=true&station=ecowitt-demo&battery=OK`);
      if (!mobile || filename.endsWith('-metrics.png')) {
        if (mobile) await page.locator('#stationMetricsToggle').click();
        const metrics = page.locator('.station-metrics');
        if (mobile) {
          await metrics.scrollIntoViewIfNeeded();
          await page.locator('#stationMetricGrid .metric-container').first().scrollIntoViewIfNeeded();
        }
        await page.waitForFunction(() => {
          const gauges = [...document.querySelectorAll('#stationMetricGrid .gauge-view canvas')].slice(0, 6);
          return gauges.length === 6 && gauges.every(canvas => canvas.getContext('2d')
            .getImageData(0, 0, canvas.width, canvas.height).data.some((value, index) => index % 4 === 3 && value > 0));
        });
        const section = await metrics.boundingBox();
        const lastCard = await metrics.locator('.metric-container').nth(5).boundingBox();
        if (!mobile) {
          await page.waitForFunction(() => document.getElementById('solarNoonTime')?.textContent.includes(':'));
          await page.locator('[data-weather-history][data-status="ready"]').waitFor();
          const map = page.frameLocator('[data-windy-map]');
          await map.locator('img.leaflet-tile-loaded').first().waitFor({state: 'attached'});
          await map.getByText('it appears that you are offline', {exact: false}).waitFor({state: 'hidden'});
        }
        const y = mobile ? Math.floor(section.y) : 0;
        await auditAndCapture(page, mobile ? metrics : page.locator('main.dashboard-shell'), filename, {
          x: 0, y, width, height: Math.ceil(lastCard.y + lastCard.height - y + (mobile ? 3 : 12)),
        });
      } else {
        await page.waitForFunction(() => document.getElementById('solarNoonTime')?.textContent.includes(':'));
        await page.locator('[data-weather-history][data-status="ready"]').waitFor();
        const panel = page.locator(mobile ? '.readings-panel' : '#conditions');
        const bounds = await panel.boundingBox();
        await auditAndCapture(page, panel, filename, {
          x: 0, y: 0, width, height: Math.ceil(bounds.y + bounds.height + 10),
        });
      }
      await page.close();
    }
  }

  async function systemCapture(filename, pane, section, prepare) {
    if (!shouldCapture(filename)) return;
    console.log(`Preparing ${filename}`);
    const page = await pageWithDashboard();
    page.on('pageerror', error => console.error(error.message));
    await page.getByRole('link', {name: 'Open General Settings'}).click();
    const modal = page.locator('#setupPiModal');
    await modal.getByRole('button', {name: 'Device Maintenance', exact: true}).waitFor({state: 'visible'});
    if (pane) await modal.getByRole('button', {name: pane, exact: true}).click();
    if (pane === 'Automations') {
      await page.setViewportSize({width: 1200, height: 1600});
      await page.waitForFunction(() => document.querySelector('#pane-automations')?.dataset.automationInit === '1' && !document.querySelector('#automationEditorWrap')?.inert);
    }
    if (section) {
      await modal.locator('details').evaluateAll(details => details.forEach(detail => { detail.open = false; }));
      await modal.locator('details').evaluateAll((details, label) => {
        const target = details.find(detail => {
          const summary = detail.querySelector(':scope > summary');
          return (summary?.querySelector('[data-mobile-title]') || summary)?.textContent.trim() === label;
        });
        if (!target) throw new Error('Documentation section not found');
        for (let ancestor = target.parentElement.closest('details'); ancestor; ancestor = ancestor.parentElement.closest('details')) ancestor.open = true;
      }, section);
      await modal.getByText(section, {exact: true}).filter({visible: true}).click();
    }
    assert.equal(await modal.locator('#hostname').inputValue(), 'hub.example.com');
    assert.equal(await modal.locator('#email_username').inputValue(), 'operator@example.com');
    if (section === 'Update Device') await page.waitForFunction(() => document.querySelector('#ota-device-list')?.textContent.includes('avpd-demo02'));
    if (section === 'Remove Device') await page.waitForFunction(() => document.querySelectorAll('#remove-device-list input').length === 4);
    if (pane === 'Add Device') await page.waitForFunction(() => document.querySelector('#ecowitt-sensor-list')?.textContent.includes('Ecowitt-12924'));
    if (prepare) await prepare(page, modal);
    if (section || pane === 'Automations') {
      // Give expanded sections enough space for their Save controls in the guide.
      await modal.locator('.system-settings-shell').evaluate(shell => {
        const scrollAreas = [...shell.querySelectorAll('*')].filter(element =>
          element.clientHeight > 0 && /auto|scroll/.test(getComputedStyle(element).overflowY));
        const overflow = Math.max(0, ...scrollAreas.map(element => element.scrollHeight - element.clientHeight));
        if (overflow) shell.style.height = `${shell.getBoundingClientRect().height + overflow + 24}px`;
      });
    }
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    if (section && !filename.includes('custom-theme')) {
      const complete = await modal.locator('details[open]').first().evaluate(detail => {
        const scroll = detail.closest('.integrations-list, .advanced-sections');
        return detail.getBoundingClientRect().bottom <= scroll.getBoundingClientRect().bottom + 1;
      });
      assert(complete, `${filename}: expanded section would be clipped`);
    }
    if (filename.startsWith('system-automation-library')) {
      const complete = await modal.locator('#automationLibrary').evaluate(library => {
        library.scrollTop = 0;
        const bounds = library.getBoundingClientRect();
        return library.querySelector('.pane-footer').getBoundingClientRect().bottom <= bounds.bottom + 1;
      });
      assert(complete, `${filename}: Library footer would be clipped`);
    }
    await auditAndCapture(page, modal.locator('.system-settings-shell'), filename);
    await page.close();
  }

  await systemCapture('system-settings-overview.png', null, 'Network Settings');
  await systemCapture('system-settings-notifications.png', null, 'Notifications');
  await systemCapture('system-settings-add-device-ecowitt.png', 'Add Device', 'Ecowitt Gateway', async (page, modal) => {
    await modal.locator('#ecowitt-sensors-section > summary').click();
    await modal.locator('#ecowitt-switches-section > summary').click();
  });
  await systemCapture('system-settings-update-device.png', 'Device Maintenance', 'Update Device');
  await systemCapture('system-settings-halt-device.png', 'Device Maintenance', 'Halt Device', async page => {
    await page.waitForFunction(() => document.querySelectorAll('#halt-device-list input').length === 3);
  });
  await systemCapture('system-settings-remove-device.png', 'Device Maintenance', 'Remove Device');
  for (const [filename, section] of [
    ['astral', 'Astral'], ['display', 'Display'], ['nodus-wifi-update', 'Nodus Wifi Update'],
    ['weather-forecast', 'Weather Forecast'],
  ]) await systemCapture(`system-settings-${filename}.png`, null, section, section === 'Display' ? async (page, modal) => {
    await page.setViewportSize({width: 1200, height: 1600});
    await modal.locator('.theme-section:not(.dashboard-order-section) > summary').evaluateAll(items => items.forEach(item => item.click()));
  } : null);
  await systemCapture('system-settings-display-order.png', null, 'Display', async (page, modal) => {
    await page.setViewportSize({width: 1200, height: 1600});
    await modal.locator('.dashboard-order-section > summary').click();
    await modal.locator('#dashboard-row-order-list [role="listitem"]').nth(2).waitFor();
    await modal.locator('#dashboard-switch-order-list [role="listitem"]').nth(1).waitFor();
  });
  for (const integration of ['FarmOS', 'Home Assistant', 'WeeWX']) {
    const filename = integration.toLowerCase().replaceAll(' ', '-');
    await systemCapture(`system-integrations-${filename}.png`, 'Integrations', integration);
  }
  for (const count of [1, 2]) {
    await systemCapture(`system-settings-custom-theme${count === 2 ? '-images' : ''}.png`, null, 'Display', async (page, modal) => {
      await modal.getByText('Sensorius Dashboard Theme', {exact: true}).filter({visible: true}).click();
      await modal.locator('.open-custom-theme[data-theme-section="sensorius"]').click();
      await modal.locator('#custom-theme-name').fill('High Desert Garden');
      for (let index = 0; index < count; index++) {
        if (index) await modal.locator('#custom-theme-add-image').click();
        const row = modal.locator('.custom-theme-image-row').nth(index);
        await row.locator('input[type="file"]').setInputFiles(path.join(root, `ui_static/backgrounds/${index ? 'leaf' : 'fruit'}-greenhouse.webp`));
        await row.locator('.custom-theme-image-name').fill(index ? 'Garden Beds' : 'Tomato House');
        await row.locator('.custom-theme-palette').selectOption(index ? 'pale_sage' : 'pale_fruit');
      }
    });
  }
  await systemCapture('system-settings-edit-locations.png', 'Edit Locations', null, async page => {
    await page.waitForFunction(() => document.querySelectorAll('#locations-list .location-input').length === 3);
  });
  await systemCapture('system-settings-advanced.png', 'Advanced', 'Database', async (_page, modal) => {
    await modal.getByRole('button', {name: 'Choose Folder'}).waitFor({state: 'visible'});
  });
  await systemCapture('system-automations-list.png', 'Automations', null, async (page, modal) => {
    await modal.locator('.automation-group[data-group="Greenhouse"] > summary').click();
    await modal.getByText('Lettuce / Seedling / Temperature low alert', {exact: true}).waitFor();
    assert.equal(await modal.locator('#btnAutomationLibrary').isVisible(), true);
  });
  await systemCapture('system-automation-definition.png', 'Automations', null, async (page, modal) => {
    await modal.locator('.automation-group[data-group="Greenhouse"] > summary').click();
    await modal.getByText('Lettuce / Seedling / Temperature low alert', {exact: true}).click();
    assert.equal(await modal.locator('#autoEnabled').inputValue(), 'false');
  });
  for (const review of [false, true]) {
    await systemCapture(`system-automation-library${review ? '-review' : ''}.png`, 'Automations', null, async (page, modal) => {
      await modal.getByRole('button', {name: 'Library', exact: true}).click();
      const library = modal.locator('#automationLibrary');
      await library.getByLabel('Crop type', {exact: true}).selectOption('Leaf');
      const bundle = library.locator('.library-bundle');
      await bundle.locator('summary').click();
      await bundle.getByLabel('Temperature low alert', {exact: true}).check();
      assert.equal(await modal.locator('#automationChooser').isVisible(), false);
      if (review) {
        await library.getByRole('button', {name: 'Review Selected (1)', exact: true}).click();
        await library.getByLabel('Shared temperature sensor / metric', {exact: true}).selectOption(JSON.stringify(['avpd-demo02', 'Temperature']));
        await library.getByLabel('Stage start', {exact: true}).fill('2026-10-14');
        await library.getByLabel('Stage end (exclusive)', {exact: true}).fill('2026-11-01');
        await library.getByLabel('Threshold (°F)', {exact: true}).fill('50');
        await library.getByLabel('Hysteresis (same units)', {exact: true}).fill('1.8');
        assert.equal(await library.getByRole('button', {name: 'Import Selected (1)', exact: true}).isVisible(), true);
      }
    });
  }
  for (const [platform, filename] of [['Linux', 'linux-rpi'], ['Darwin', 'macos']]) {
    payloads['/scan-nodus-setup'] = {platform, found: platform === 'Linux', ssids: ['Nodus_Setup'],
      manual_join_required: platform === 'Darwin', current_ssid: 'Example Garden',
      message: platform === 'Darwin' ? 'Join a Nodus setup network in macOS Wi-Fi, then click Add.' : 'Nodus setup network found'};
    await systemCapture(`system-settings-add-device-${filename}.png`, 'Add Device', platform === 'Darwin' ? 'Wireless Devices' : 'Nodus Device', async (page, modal) => {
      if (platform === 'Darwin') {
        await page.setViewportSize({width: 1400, height: 1000});
        assert.equal(await modal.locator('#add-nodus-section').evaluate(element => element.open), false);
        assert.equal(await modal.locator('#add-weather-section').evaluate(element => element.open), true);
        assert.equal(await modal.locator('#add-weather-section > .integration-block-content > details').count(), 5);
        assert.equal(await modal.locator('#add-weather-section details[open]').count(), 0);
      } else {
        await page.waitForFunction(() => !document.querySelector('#btn-onboard-add').disabled);
      }
    });
    if (platform === 'Linux') await systemCapture('system-settings-add-device.png', 'Add Device', 'Nodus Device');
  }
  if (shouldCapture('sai_mobile_settings_1.png') || shouldCapture('sai_mobile_settings_2.png')) {
    const mobile = await pageWithDashboard();
    await mobile.setViewportSize({width: 390, height: 844});
    await mobile.getByRole('link', {name: 'Open General Settings'}).click();
    const modal = mobile.locator('#setupPiModal');
    if (shouldCapture('sai_mobile_settings_1.png')) {
      await auditAndCapture(mobile, modal.locator('.system-settings-shell'), 'sai_mobile_settings_1.png');
    }
    if (shouldCapture('sai_mobile_settings_2.png')) {
      await modal.getByRole('button', {name: 'General Settings', exact: true}).click();
      await auditAndCapture(mobile, modal.locator('.system-settings-shell'), 'sai_mobile_settings_2.png');
    }
    await mobile.close();
  }
  if (shouldCapture('sensor-settings-display-metrics.png')) {
    const page = await pageWithDashboard();
    await page.evaluate(() => window.editSensorSettings('avpd-demo02'));
    const modal = page.locator('#sensorSettingsModal');
    await modal.getByLabel('Metric Tile Style').selectOption('Chrome');
    await auditAndCapture(page, modal, 'sensor-settings-display-metrics.png');
    await page.close();
  }
  for (const [kind, id, filename] of [
    ['sensor', 'avpd-demo02', 'sensor-settings-device-info.png'],
    ['switch', 'switch-demo', 'switch-settings-device-info.png'],
  ]) {
    if (!shouldCapture(filename)) continue;
    const page = await pageWithDashboard();
    await page.evaluate(({kind, id}) => kind === 'sensor' ? window.editSensorSettings(id) : window.editSwitchSettings(id), {kind, id});
    const modal = page.locator(`#${kind}SettingsModal`);
    await modal.getByRole('button', {name: kind === 'sensor' ? 'Sensor Info' : 'Switch Info', exact: true}).click();
    await page.waitForFunction(() => document.querySelector('.modal:not(#setupPiModal) [data-stat-value="last-packet"]')?.textContent.includes('5s'));
    await auditAndCapture(page, modal, filename);
    await page.close();
  }
  for (const filename of ['graph-vpd-24-hour.png', 'sai_mobile_graph_selectors.png']) {
    if (!shouldCapture(filename)) continue;
    const page = await pageWithDashboard();
    const mobile = filename.startsWith('sai_mobile');
    if (mobile) await page.setViewportSize({width: 390, height: 844});
    await page.getByRole('link', {name: 'Full Screen Graphs'}).click();
    await page.locator('#fullscreenSensorOptions .graph-option-group > summary').first().click();
    await page.locator('.fullscreen-metric-checkbox[data-sensor="avpd-demo02"][data-metric="Ambient VPD"]').check();
    await page.waitForFunction(() => window.graphChart?.data.datasets[0]?.data.length === 49);
    if (mobile) await page.locator('.fullscreen-graph-body').evaluate(element => { element.scrollTop = element.scrollHeight; });
    await auditAndCapture(page, page.locator('#fullscreen_graph_container'), filename);
    await page.close();
  }
  assert.equal(blockedWrites, 0, 'A documentation capture attempted to mutate runtime state');
  console.log('Documentation screenshots recaptured using the isolated documentation fixture.');
} finally {
  await browser?.close();
  host.kill('SIGTERM');
  await new Promise(resolve => { if (host.exitCode !== null) resolve(); else host.once('exit', resolve); });
  await rm(runtime, {recursive: true, force: true});
}
