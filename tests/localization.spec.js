import { expect, test } from '@playwright/test';

test('viewer locale persists through live readings and into settings and Graphum', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, locale: 'fr-FR' });
  try {
    const page = await context.newPage();
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
    await page.route('**/device-locations', route => route.fulfill({ json: [] }));
    await page.route('**/sensor-ids', route => route.fulfill({ json: ['aht-pr-check'] }));
    await page.route('**/sensor-metrics?*', route => route.fulfill({
      json: ['Temperature', 'Ambient VPD', 'Dewpoint Depression', 'dewVPD Risk', 'Plant Dewpoint Deficit'],
    }));
    await page.route('**/*json_only=true*', route => route.fulfill({ json: {
      available: ['aht-pr-check'],
      values: { 'aht-pr-check': { Temperature: 23.4 } },
      stats: { 'aht-pr-check': { Temperature: { min: 20.1, min_ts: '2026-11-28T13:05:09-07:00' } } },
    } }));

    const response = await page.goto('/');
    expect(response.headers()['content-language']).toBe('fr-CA');
    await expect(page.locator('html')).toHaveAttribute('lang', 'fr-CA');
    await expect(page.locator('#moonBox .moon-side.left .moon-label')).toHaveText(['Lever', 'Coucher']);
    expect(await page.evaluate(() => window.sensoriusLocale.region)).toBe('fr-FR');
    const tile = page.locator('#aht-pr-check_Temperature_container');
    await expect(tile.locator('.metric-current-value')).toContainText('23,4');
    await expect(tile.locator('.metric-stats')).toContainText('28/11/2026');
    await expect(tile.locator('.metric-stats')).toContainText('13:05:09');
    await expect(tile.locator('.metric-stats')).toContainText('Moy.');
    await expect(page.locator('.metric-container[data-metric="Ambient VPD"] .metric-title')).toContainText('VPD de l’air');
    await expect(page.locator('.metric-container[data-metric="Dew Point"] .metric-title')).toContainText('Point de rosée');

    await page.getByRole('link', { name: 'Ouvrir les paramètres généraux' }).click();
    const modal = page.locator('#setupPiModal');
    const display = modal.locator('[data-runtime-section="system-display"]');
    await display.locator('summary').first().click();
    const language = display.getByLabel('Langue et région');
    await expect(language).toHaveValue('system');
    await expect(language.locator('option')).toHaveCount(14);
    await expect(language.locator('option[value="fr-CA"]')).toHaveText('Français (Canada)');
    await modal.getByRole('button', { name: 'Fermer les paramètres généraux' }).click();

    await page.getByRole('link', { name: 'Graphiques en plein écran' }).click();
    await expect(page.locator('#fullscreen_graph_container').getByText('Capteurs et mesures')).toBeVisible();
    await expect(page.locator('#fullscreenGraphRangeTitle')).toHaveText('24 dernières heures');
    const options = page.locator('#fullscreenSensorOptions');
    await expect(options.locator('input[data-metric="Dewpoint Depression"] + span')).toHaveText('Écart au point de rosée');
    await expect(options.locator('input[data-metric="dewVPD Risk"] + span')).toHaveText('Risque DewVPD');
    await expect(options.locator('input[data-metric="Plant Dewpoint Deficit"] + span')).toHaveText('Écart au point de rosée de la plante');
    const custom = page.locator('.fullscreen-time-grid label').filter({
      has: page.getByRole('radio', { name: 'Période personnalisée' }),
    });
    const customLabel = custom.locator('span');
    await expect(customLabel).toHaveText('Perso.');
    expect(await customLabel.evaluate(element => {
      const range = new Range();
      range.selectNodeContents(element);
      const style = getComputedStyle(element);
      return range.getBoundingClientRect().width <=
        element.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    })).toBe(true);
    await customLabel.click();
    await expect(page.getByRole('radio', { name: 'Période personnalisée' })).toBeChecked();
  } finally {
    await context.close();
  }
});

test('Arabic uses RTL and Arabic regional numerals in dashboard HTML', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, locale: 'ar-EG' });
  try {
    const page = await context.newPage();
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ contentType: 'application/javascript', body: '' }));
    const response = await page.goto('/');
    expect(response.headers()['content-language']).toBe('ar');
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
    await expect(page.locator('html')).toHaveAttribute('lang', 'ar');
    expect(await page.evaluate(() => window.sensoriusLocale.number(23.4))).toBe('٢٣٫٤');
  } finally {
    await context.close();
  }
});

test.describe('French integrated views', () => {
  test.use({ locale: 'fr-FR' });

  test('Saved Automations and the new rule editor translate labels while preserving rule values', async ({ page }) => {
    const actor = 'switch-01::relay1';
    const rules = [{
      rule_id: 'existing-rule', enabled: false,
      script_json: JSON.stringify({ name: 'Aération', enabled: false }),
    }];
    let saved;
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
    await page.route('**/sensor-directory', route => route.fulfill({ json: [] }));
    await page.route('**/automation-context', route => route.fulfill({ json: {
      actors: [{ switch_id: 'switch-01', value: actor, display: 'Ventilateur' }],
      executor_switch_id: '__system__', calendar_timezone: 'America/Denver',
    } }));
    await page.route('**/advanced/automations?*', route => route.fulfill({ json: { items: rules } }));
    await page.route('**/submit-advanced-trigger', route => {
      const { rule_id, script_json } = route.request().postDataJSON();
      saved = JSON.parse(script_json);
      rules.push({ rule_id, enabled: saved.enabled, script_json });
      return route.fulfill({ json: { ok: true, rule_id } });
    });

    await page.goto('/');
    await page.getByRole('link', { name: 'Ouvrir les paramètres généraux' }).click();
    const modal = page.locator('#setupPiModal');
    await modal.getByRole('button', { name: 'Automatisations', exact: true }).click();
    await expect(modal.locator('#pane-automations')).toHaveAttribute('data-automation-init', '1');
    await expect(modal.locator('#automationChooser .list-header')).toHaveText('Automatisations enregistrées');
    await expect(modal.locator('.automation-saved-footer button')).toHaveText([
      'Supprimer le groupe', 'Ajouter un groupe', 'Exporter', 'Importer', 'Bibliothèque', 'Nouvelle',
    ]);
    await modal.locator('#btnNewFromList').click();
    const editor = modal.locator('#automationEditorWrap');
    await expect.poll(() => editor.evaluate(element => element.inert)).toBe(false);
    await expect(editor.locator('.pane-footer button')).toHaveText([
      'Automatisations enregistrées', 'Dupliquer', 'Nouvelle', 'Supprimer',
    ]);
    await editor.getByLabel('Nom de l’automatisation').fill('Ventilation');
    const enabled = editor.getByLabel('Activer', { exact: true });
    await expect(enabled.locator('option')).toHaveText(['Oui', 'Non']);
    await enabled.selectOption({ label: 'Non' });

    const firstType = editor.getByRole('combobox', { name: 'Type', exact: true }).first();
    await expect(firstType.locator('option')).toHaveText([
      'Capteur', 'Heure du jour', 'Minuterie', 'Switch state changes', 'Astronomie',
      'Calendrier', 'Temps violent', 'État du système', 'Ou',
    ]);
    await firstType.selectOption({ label: 'Minuterie' });
    await editor.getByLabel('Durée', { exact: true }).fill('5');
    await editor.getByLabel('Intervalle', { exact: true }).selectOption({ label: '15 minutes' });
    await editor.getByRole('button', { name: 'Ajouter une condition' }).click();
    await editor.getByRole('combobox', { name: 'Type', exact: true }).last().selectOption({ label: 'Heure du jour' });
    await expect(editor.locator('.cond.time label')).toHaveText(['Type', 'Heure de début', 'Heure de fin']);
    await expect(editor.locator('.dow-pill').first()).toHaveText('lun.');
    await editor.locator('.start-time .time-hour').selectOption('7');
    await editor.locator('.start-time .time-minute').selectOption('15');
    await editor.locator('.end-time .time-hour').selectOption('5');
    await editor.locator('.end-time .time-period').selectOption('PM');

    await editor.getByLabel('Acteurs').first().selectOption(actor);
    await editor.getByLabel('Définir l’état').first().selectOption({ label: 'Oui' });
    await editor.getByLabel('Rétablissement').first().selectOption({ label: 'Revenir à l’état précédent' });
    await editor.getByLabel('Délai d’action (s)').first().fill('3');
    await editor.getByRole('button', { name: 'Ajouter une action' }).click();
    await editor.getByLabel('Acteurs').last().selectOption({ label: 'Alerte' });
    await editor.getByRole('button', { name: 'Enregistrer', exact: true }).click();
    await expect.poll(() => saved).toEqual({
      name: 'Ventilation', enabled: false,
      conditions: [
        { type: 'timer', duration_min: 5, period_min: 15 },
        { type: 'time', start: '07:15', end: '17:00', days: [0, 1, 2, 3, 4, 5, 6] },
      ],
      actions: [
        { type: 'switch', switch_key: actor, set: true, revert_action: 'previous_state', delay_s: 3 },
        { type: 'none', executor_switch_id: '__system__' },
      ],
    });
  });

  test('Settings translates section and theme labels and clears the dashboard order note', async ({ page }) => {
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
    await page.route('**/sensor-directory', route => route.fulfill({ json: [] }));
    await page.goto('/');
    await page.getByRole('link', { name: 'Ouvrir les paramètres généraux' }).click();
    const settings = page.locator('#setupPiModal');
    const section = name => settings.locator(`[data-runtime-section="${name}"]`);
    const summary = name => section(name).locator(':scope > summary');

    await summary('system-astral').click();
    await expect(section('system-astral').locator('label')).toHaveText(['Latitude', 'Longitude', 'Altitude (ft)']);
    await expect(summary('system-general')).toHaveText('Paramètres réseau');
    await expect(summary('system-wifi')).toHaveText('Mise à jour du Wi-Fi de Nodus');
    await expect(summary('system-notifications')).toHaveText('Notifications et annonces');
    await expect(summary('notification-email')).toHaveText('Notifications');
    await expect(summary('notification-announcements')).toHaveText('Annonces');

    await summary('system-display').click();
    await expect(summary('display-dashboard-order')).toHaveText('Ordre du tableau de bord Sensorius');
    await summary('display-dashboard-order').click();
    const order = section('display-dashboard-order');
    await expect(order.locator('label')).toHaveText(['Rangée des capteurs', 'Rangée des interrupteurs']);
    await expect(order.locator('.theme-section-content > p:not([role="status"])')).toHaveCount(0);
    await expect(order.locator('#dashboard-row-order-status')).toHaveAttribute('aria-live', 'polite');
    await expect(order.getByRole('button', { name: /Descendre/ }).first()).toBeVisible();

    await expect(summary('display-dashboard-theme')).toHaveText('Thème du tableau de bord Sensorius');
    await expect(section('display-dashboard-theme').locator('.thumbnail-label')).toHaveText([
      'Par défaut', 'Racine', 'Feuille', 'Fleur', 'Fruit',
    ]);
    await expect(summary('display-caelus-theme')).toHaveText('Thème de Caelus');
    await expect(summary('display-calendar-theme')).toHaveText('Thème du calendrier Ponoma');
    await expect(section('display-calendar-theme').locator('.thumbnail-label')).toHaveText([
      'Outils de jardin', 'Printemps', 'Été', 'Automne', 'Hiver',
    ]);

    await expect(summary('system-weather-forecast')).toHaveText('Prévisions météo');
    await summary('system-weather-forecast').click();
    await expect(section('system-weather-forecast').locator('label')).toHaveText([
      'Capteur des relevés actuels', 'Fournisseur de prévisions',
      'Premier gel habituel', 'Dernier gel habituel', 'Saisons du jardin',
    ]);
    await expect(settings.locator('#weather_forecast_sensor_id option[value=""]')).toHaveText('Aucune sélection');
    await settings.getByRole('button', { name: 'Avancé', exact: true }).click();
    await expect(settings.locator('#pane-advanced .pane-title')).toHaveText('Avancé');
  });

  test('calendar translates generated guidance and Astral details', async ({ page }) => {
    await page.clock.setFixedTime(new Date('2026-09-15T18:00:00Z'));
    await page.addInitScript(() => { window.print = () => { document.body.dataset.printed = 'true'; }; });
    const windowMessage = (start, end) => ({
      text: '{start} to {end}',
      values: { start: { kind: 'clock', value: start }, end: { kind: 'clock', value: end } },
    });
    const hints = [
      'Biodynamic Hints',
      {
        text: 'Caution: Traditional Rest period ({event}): {window}. Defer optional sowing during this window.',
        values: { event: { kind: 'label', value: 'Perigee' }, window: windowMessage('00:00', '13:37') },
      },
      {
        text: 'Caution: Caelus forecasts an overnight air freeze ({low} {unit} at {time}). Protect frost-sensitive plants and postpone tender outdoor transplants.',
        values: { low: { kind: 'number', value: 27.5 }, unit: '°F', time: { kind: 'clock', value: '03:00' } },
      },
      {
        text: 'Timing: {part} focus window: {window}. {activity}',
        values: {
          part: { kind: 'label', value: 'Flower' },
          window: windowMessage('13:37', '24:00'),
          activity: { text: 'Check which blooms are ready to pick and look for pollinator activity.', values: {} },
        },
      },
    ];
    await page.route(/\/api\/biodynamic-calendar-app\/calendar(?:\?.*)?$/, route => route.fulfill({ json: {
      ok: true, month_label: 'September 2026', calendar: [{
        date: '2026-09-15', day: 15, in_month: true, is_today: true, sunrise: '06:45',
        sunset: '19:10', daylight_minutes: 745, dominant_sign: 'Taurus', segments: [],
      }], astro: { ok: false, tz: 'America/Denver' },
    } }));
    await page.route('**/api/biodynamic-calendar-app/daily-summary?*', route => route.fulfill({ json: {
      ok: true, summary: 'Legacy English summary', summary_sections: [
        hints,
        ['Selected Day', { text: 'Date: {date}', values: { date: { kind: 'date', value: '2026-09-15' } } }],
        ['Astral Notes', { text: 'Sunrise: {time}', values: { time: { kind: 'clock', value: '06:45' } } }],
      ],
    } }));
    await page.route('**/api/biodynamic-calendar-app/report-hints?*', route => route.fulfill({ json: {
      ok: true, hints: { '2026-09-15': hints },
    } }));
    await page.goto('/calendar');
    await expect(page).toHaveTitle('Ponoma playwright');
    await expect(page.getByRole('heading', { name: 'Ponoma playwright' })).toBeVisible();
    const legendLabels = ['Racine', 'Feuille', 'Fleur', 'Fruit', 'Repos', 'Transition'];
    await expect(page.locator('.calendar-legend:not(.range-legend) > span')).toHaveText(legendLabels);
    await expect(page.locator('.range-legend > span')).toHaveText(legendLabels);
    await page.locator('#calendar [data-date="2026-09-15"]').click();
    await page.getByText('Résumé', { exact: true }).click();
    await expect(page.locator('#dailySummary h3')).toHaveText(['Précautions', 'Activités recommandées']);
    const caution = 'Période de repos traditionnelle (Périgée) : de 0:00 à 13:37';
    const activity = 'Plage pour les cultures de type Fleur : de 13:37 à 0:00';
    await expect(page.locator('#dailySummary')).toContainText(caution);
    await expect(page.locator('#dailySummary')).toContainText(activity);
    await expect(page.locator('#dailySummary')).toContainText('Caelus prévoit un gel nocturne de l’air (27,5 °F à 3:00).');
    await page.getByText('Détails astronomiques', { exact: true }).click();
    await expect(page.locator('.astral-details-body')).toContainText('15 septembre 2026');
    await expect(page.locator('.astral-details-body')).toContainText('Lever du Soleil : 6:45');
    await page.locator('#printBtn').click();
    await expect(page.locator('body')).toHaveAttribute('data-printed', 'true');
    await expect(page.locator('#printReport')).toContainText(caution);
    await expect(page.locator('#printReport')).toContainText(activity);
    await expect(page.locator('#printReport')).toContainText('Caelus prévoit un gel nocturne de l’air (27,5 °F à 3:00).');
  });

  test('switch labels fit the slider before and after a live state change', async ({ page }) => {
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
    let socket;
    await page.routeWebSocket('**/ws/switch-updates', route => { socket = route; });
    await page.goto('/?switches=true');
    const slider = page.locator('.switch-state-slider');
    async function expectLabel(label) {
      await expect(slider).toHaveText(label);
      const fits = await slider.evaluate(button => {
        const text = new Range();
        text.selectNodeContents(button);
        const style = getComputedStyle(button);
        return text.getBoundingClientRect().width <=
          button.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      });
      expect(fits).toBe(true);
    }

    await expectLabel('Non');
    await expect.poll(() => Boolean(socket)).toBe(true);
    const key = await slider.getAttribute('data-switch-key');
    socket.send(JSON.stringify({ type: 'switch_event', key, state: true, state_confirmed: true }));
    await expectLabel('Oui');
    await expect(slider).toHaveAttribute('aria-checked', 'true');
  });

  test('Caelus localizes the dated forecast heading for both forecast providers', async ({ page }) => {
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
    for (const native of [false, true]) {
      const response = await page.goto(`/weather-forecast?native=${native}`);
      expect(response.headers()['content-language']).toBe('fr-CA');
      const panel = page.locator('.forecast-panel');
      await expect(panel.locator('[data-forecast-heading-date]')).toHaveText('Prévisions pour le mercredi 9 septembre 2026');
      const synopsis = panel.locator('.forecast-synopsis');
      await expect(synopsis).toContainText('puis averses de pluie vers 20:00');
      await expect(synopsis).toContainText('Températures de');
      await expect(synopsis).not.toContainText('Sunny, with');
    }
  });

  test('Caelus translates tile headings and keeps them localized after live updates', async ({ page }) => {
    await page.route('https://cdn.jsdelivr.net/**', route => route.fulfill({ body: '' }));
    await page.route('**/api/weather-forecast-app/astronomy', route => route.fulfill({ json: {
      name: 'Full moon', illumination: 100, age_days: 14,
      next_season_label: 'December Solstice', updated_at: '2026-11-28T12:00:00Z', daylight_minutes: 720,
    } }));
    await page.goto('/weather-forecast?metrics=true');
    await expect(page).toHaveTitle('Prévisions météo playwright');
    await expect(page.locator('.readings-panel .eyebrow')).toHaveText('Relevés actuels - 9 septembre');
    await expect(page.locator('.forecast-panel .eyebrow')).toHaveText('Prévisions pour le mercredi 9 septembre 2026');
    await expect(page.locator('.forecast-panel h3')).toHaveText('Prévisions de maintenant à minuit');
    await expect(page.locator('.daylight-card .eyebrow')).toHaveText('Soleil et Lune - 9 septembre');
    await expect(page.locator('#daylightDuration')).toHaveText('09h 47m de lumière du jour');
    await expect(page.locator('#nextSeasonHeading')).toHaveText('Prochain changement de saison');
    await expect(page.locator('.map-card .eyebrow')).toHaveText('La météo en mouvement');
    const map = page.locator('.map-card');
    await expect(map.getByRole('button', { name: 'Cliquez pour interagir avec la carte' })).toBeVisible();
    const layers = map.getByRole('list', { name: 'Couches de la carte' });
    await expect(layers.getByRole('listitem')).toHaveText(['Radar', 'Satellite', 'Vent', 'Pluie et orages', 'Température']);
    await expect(layers.locator('[aria-current="true"]')).toHaveText('Radar');
    await expect(page.locator('[data-reset-windy]')).toHaveText('Recharger');
    await expect(page.locator('#forecastDialogTitle')).toHaveText('Prévisions sur 6 jours');
    await expect(page.locator('#stationMetricGrid [data-metric="Wind Direction"] .metric-title')).toContainText('Direction du vent');
    await expect(page.locator('.forecast-day time').first()).toContainText('sept.');
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    await expect(page.locator('.readings-panel .eyebrow')).toHaveText('Relevés actuels - 28 novembre');
    await expect(page.locator('.daylight-card .eyebrow')).toHaveText('Soleil et Lune - 28 novembre');
    await expect(page.locator('#daylightDuration')).toHaveText('12h 00m de lumière du jour');
  });
});
