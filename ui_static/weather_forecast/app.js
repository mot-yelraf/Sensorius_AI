(function () {
  const { translate: t, date: localeDate, region } = window.sensoriusLocale;

  function formatForecastDate(value, options) {
    const day = new Date(`${value}T00:00:00Z`);
    return Number.isFinite(day.getTime()) ? localeDate(day, { timeZone: "UTC", ...options }) : "";
  }

  function localizeForecastDates(root = document) {
    if (region === "en-US") return;
    const title = root.querySelector("[data-forecast-heading-date]");
    if (title) {
      const date = formatForecastDate(title.dateTime, { weekday: "long", month: "long", day: "numeric", year: "numeric" });
      if (date) title.textContent = t("Forecast for {date}", { date });
    }
    root.querySelectorAll("[data-forecast-date]").forEach((heading) => {
      const label = formatForecastDate(heading.dataset.forecastDate, { weekday: "short", month: "short", day: "numeric" });
      if (label) heading.textContent = label;
    });
  }

  localizeForecastDates();
  const forecastDialog = document.getElementById("forecastDialog");
  forecastDialog?.querySelectorAll("[data-close-forecast]").forEach((button) => {
    button.addEventListener("click", () => forecastDialog.close());
  });
  forecastDialog?.addEventListener("click", (event) => {
    if (event.target === forecastDialog) forecastDialog.close();
  });

  function initializeHourlyCarousels(root = document) {
    root.querySelectorAll("[data-hourly-carousel]").forEach((carousel) => {
      if (carousel.dataset.initialized === "true") return;
      carousel.dataset.initialized = "true";
      const hours = Array.from(carousel.querySelectorAll("[data-hourly-index]"));
      const previousButton = carousel.querySelector("[data-hourly-previous]");
      const nextButton = carousel.querySelector("[data-hourly-next]");
      const status = carousel.parentElement?.querySelector("[data-hourly-status]");
      const pageSize = Number(carousel.dataset.pageSize) || 8;
      let pageStart = 0;

      function showPage() {
        const pageEnd = Math.min(pageStart + pageSize, hours.length);
        hours.forEach((hour, index) => {
          hour.hidden = index < pageStart || index >= pageEnd;
        });
        if (previousButton) previousButton.hidden = pageStart === 0;
        if (nextButton) nextButton.hidden = pageEnd >= hours.length;
        if (status) status.textContent = `Hours ${pageStart + 1}–${pageEnd} of ${hours.length}`;
      }

      previousButton?.addEventListener("click", () => {
        pageStart = Math.max(0, pageStart - 1);
        showPage();
      });
      nextButton?.addEventListener("click", () => {
        pageStart = Math.min(Math.max(0, hours.length - pageSize), pageStart + 1);
        showPage();
      });
      showPage();
    });
  }

  function initializeForecastButtons(root = document) {
    root.querySelectorAll("[data-open-forecast]").forEach((button) => {
      if (button.dataset.initialized === "true") return;
      button.dataset.initialized = "true";
      button.addEventListener("click", () => forecastDialog?.showModal());
    });
  }

  initializeHourlyCarousels();
  initializeForecastButtons();

  const dashboardReturn = document.getElementById("dashboardReturn");
  dashboardReturn?.addEventListener("click", () => dashboardReturn.classList.add("is-loading"));
  window.addEventListener("pageshow", () => dashboardReturn?.classList.remove("is-loading"));

  const caelusThemeView = document.getElementById("caelusThemeView");
  const caelusThemeButtons = Array.from(document.querySelectorAll("[data-caelus-preview-theme]"));
  const caelusThemeCloseButton = document.getElementById("closeCaelusThemeBtn");
  let caelusThemeReturnFocus = null;
  let savedCaelusTheme = Array.from(document.body.classList)
    .find((name) => name.startsWith("theme-"))?.slice(6) || "pollinator";
  let savedCaelusCustomStyle = document.body.getAttribute("style") || "";

  function applyCaelusPreviewTheme(theme) {
    const supported = new Set(["pollinator", "garden", "island", "river", "desert"]);
    const nextTheme = supported.has(theme) ? theme : "pollinator";
    Array.from(document.body.classList)
      .filter((name) => name.startsWith("theme-"))
      .forEach((name) => document.body.classList.remove(name));
    document.body.classList.add(`theme-${nextTheme}`);
    caelusThemeButtons.forEach((button) => {
      const active = button.dataset.caelusPreviewTheme === nextTheme;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
  }

  async function saveCaelusThemeSelection() {
    const button = document.getElementById('saveCaelusThemeBtn');
    const status = document.getElementById('caelusThemeSaveStatus');
    const theme = document.querySelector('[data-caelus-preview-theme].is-active')?.dataset.caelusPreviewTheme;
    if (!button || !theme || button.disabled) return;
    button.disabled = true;
    button.textContent = 'Saving…';
    status.hidden = true;
    try {
      const response = await fetch('/api/themes/selection', {
        method: 'POST',
        body: new URLSearchParams({section: 'caelus', theme})
      });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'Could not save the theme. Please try again.');
      savedCaelusTheme = theme;
      applyCaelusPreviewTheme(theme);
      closeCaelusThemeView();
    } catch (error) {
      status.textContent = error.message || 'Could not save the theme. Please try again.';
      status.hidden = false;
    } finally {
      button.disabled = false;
      button.textContent = 'Save';
    }
  }

  function openCaelusThemeView() {
    document.getElementById('caelusThemeSaveStatus').hidden = true;
    if (!caelusThemeView || document.body.classList.contains("caelus-theme-preview-mode")) return;
    caelusThemeReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    savedCaelusTheme = Array.from(document.body.classList)
      .find((name) => name.startsWith("theme-"))?.slice(6) || savedCaelusTheme;
    savedCaelusCustomStyle = document.body.getAttribute("style") || "";
    if (savedCaelusTheme === "custom") {
      document.body.removeAttribute("style");
      applyCaelusPreviewTheme("pollinator");
    } else {
      applyCaelusPreviewTheme(savedCaelusTheme);
    }
    caelusThemeView.hidden = false;
    document.body.classList.add("caelus-theme-preview-mode");
    document.querySelector("main.dashboard-shell")?.setAttribute("aria-hidden", "true");
    caelusThemeCloseButton?.focus({preventScroll: true});
  }

  function closeCaelusThemeView() {
    if (!caelusThemeView || !document.body.classList.contains("caelus-theme-preview-mode")) return;
    document.body.classList.remove("caelus-theme-preview-mode");
    caelusThemeView.hidden = true;
    document.querySelector("main.dashboard-shell")?.removeAttribute("aria-hidden");
    if (savedCaelusTheme === "custom") {
      Array.from(document.body.classList)
        .filter((name) => name.startsWith("theme-"))
        .forEach((name) => document.body.classList.remove(name));
      document.body.classList.add("theme-custom");
      if (savedCaelusCustomStyle) document.body.setAttribute("style", savedCaelusCustomStyle);
    } else {
      applyCaelusPreviewTheme(savedCaelusTheme);
    }
    if (caelusThemeReturnFocus?.isConnected) caelusThemeReturnFocus.focus({preventScroll: true});
    caelusThemeReturnFocus = null;
  }

  document.querySelectorAll("[data-open-caelus-theme]").forEach((button) => {
    button.addEventListener("click", openCaelusThemeView);
  });
  caelusThemeButtons.forEach((button) => {
    button.addEventListener("click", () => applyCaelusPreviewTheme(button.dataset.caelusPreviewTheme || "pollinator"));
  });
  document.getElementById('saveCaelusThemeBtn')?.addEventListener('click', saveCaelusThemeSelection);
  caelusThemeCloseButton?.addEventListener("click", closeCaelusThemeView);
  caelusThemeView?.addEventListener("click", (event) => {
    if (event.target === caelusThemeView) closeCaelusThemeView();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.body.classList.contains("caelus-theme-preview-mode")) {
      event.preventDefault();
      closeCaelusThemeView();
    }
  });

  function displayReading(value) {
    return value == null ? "—" : String(value);
  }

  function renderObservationTime(panel, timestamp) {
    const observation = panel.querySelector("[data-readings-observation]");
    const time = observation.querySelector("[data-readings-time]");
    const hasOffset = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(timestamp || "");
    const observed = new Date(timestamp && !hasOffset ? `${timestamp}Z` : timestamp || "");
    observation.hidden = !Number.isFinite(observed.getTime());
    if (observation.hidden) {
      time.removeAttribute("datetime");
      time.textContent = "";
      return;
    }
    const timeZone = hasOffset ? panel.dataset.stationTimezone : "UTC";
    const date = localeDate(observed, {timeZone, year: "numeric", month: "short", day: "numeric"});
    const clock = localeDate(observed, {timeZone, hour: "numeric", minute: "2-digit"});
    time.dateTime = timestamp;
    time.textContent = `${date} · ${clock}`;
  }

  function renderCurrentReadings(payload) {
    window.dispatchEvent(new CustomEvent("caelus-readings", {detail: payload}));
    const panel = document.querySelector("[data-current-readings]");
    if (!panel) return;
    const metrics = Array.isArray(payload.display_metrics) ? payload.display_metrics : [];
    const primary = metrics[0];
    panel.querySelector("[data-readings-sensor]").textContent = payload.sensor_label || payload.sensor_id || t("Sensor not selected");
    panel.querySelector("[data-readings-primary-value]").textContent = displayReading(primary?.value);
    panel.querySelector("[data-readings-primary-unit]").textContent = primary?.unit || "";
    panel.querySelector("[data-readings-primary-name]").textContent = t(primary?.name || "No Display Metrics configured");
    const thermal = panel.querySelector("[data-readings-thermal]");
    const thermalMetrics = Array.isArray(payload.thermal_metrics) ? payload.thermal_metrics : [];
    thermal.hidden = thermalMetrics.length === 0;
    thermal.replaceChildren();
    thermalMetrics.forEach((metric) => {
      const row = document.createElement("div");
      const name = document.createElement("span");
      const value = document.createElement("strong");
      name.textContent = t(metric.name);
      value.textContent = `${displayReading(metric.value)}${metric.value == null ? "" : ` ${metric.unit}`}`;
      row.append(name, value);
      thermal.append(row);
    });
    const list = panel.querySelector("[data-readings-list]");
    list.replaceChildren();
    metrics.slice(1).forEach((metric) => {
      const row = document.createElement("div");
      const name = document.createElement("span");
      const value = document.createElement("strong");
      name.textContent = t(metric.name || "Metric");
      value.textContent = `${displayReading(metric.value)}${metric.value == null || !metric.unit ? "" : ` ${metric.unit}`}`;
      row.append(name, value);
      list.append(row);
    });
    renderObservationTime(panel, payload.timestamp);
    const battery = panel.querySelector('[data-readings-battery]');
    battery.hidden = !(payload.is_ecowitt || payload.is_weewx || payload.is_acurite || payload.is_usb_weather);
    const batteryStatus = ['OK', 'LOW'].includes(payload.battery_status) ? payload.battery_status : 'UNKNOWN';
    const batteryIcon = battery.querySelector('[data-battery-icon]');
    batteryIcon.src = `/ui_static/icons/battery-${batteryStatus.toLowerCase()}.svg`;
    battery.querySelector('[data-battery-state]').textContent = t({ OK: 'Ok', LOW: 'Replace', UNKNOWN: 'Unknown' }[batteryStatus]);
    panel.dataset.refreshIntervalSec = String(payload.refresh_interval_sec || 60);
  }

  let readingsTimer = 0;
  async function refreshCurrentReadings() {
    if (!document.hidden) {
      try {
        const response = await fetch("/api/weather-forecast-app/current-readings", {cache: "no-store"});
        if (response.ok) renderCurrentReadings(await response.json());
      } catch (_error) {
        // Keep the last good reading visible until the next sensor interval.
      }
    }
    const panel = document.querySelector("[data-current-readings]");
    const seconds = Math.max(15, Math.min(3600, Number(panel?.dataset.refreshIntervalSec) || 60));
    window.clearTimeout(readingsTimer);
    readingsTimer = window.setTimeout(refreshCurrentReadings, seconds * 1000);
  }

  let historyTimer;
  let historyInFlight = false;
  let historyStopped = false;
  async function refreshHistoricalAverages() {
    if (historyInFlight || historyStopped) return;
    clearTimeout(historyTimer);
    let delay = 300000;
    historyInFlight = true;
    try {
      if (!document.hidden && document.querySelector('[data-weather-history]')) {
        const response = await fetch('/api/weather-climate', { cache: 'no-store', signal: AbortSignal.timeout(10000) });
        if (!response.ok) throw new Error('Historical statistics unavailable');
        const payload = await response.json();
        renderHistoricalAverages(payload);
        if (payload.status === 'warming') delay = 3000;
      }
    } catch (_) {
      renderHistoricalAverages({ status: 'unavailable' });
    } finally {
      historyInFlight = false;
      if (!historyStopped) historyTimer = setTimeout(refreshHistoricalAverages, delay);
    }
  }

  function renderHistoricalAverages(payload) {
    const row = document.querySelector('[data-weather-history]');
    if (!row) return;
    const ready = payload.status === 'ready';
    const imperial = row.dataset.unitSystem === 'Imperial';
    const averages = ready ? payload.averages || {} : {};
    const format = (value, factor, offset, digits, unit) => Number.isFinite(value)
      ? (value * factor + offset).toFixed(digits) + unit : '—';
    const formats = {
      temperature_c: [imperial ? 1.8 : 1, imperial ? 32 : 0, 1, imperial ? '°F' : '°C'],
      humidity_pct: [1, 0, 0, '%'],
      wind_kmh: [imperial ? 1 / 1.609344 : 1, 0, 1, imperial ? ' mph' : ' km/h'],
      rain_mm: [imperial ? 1 / 25.4 : 1, 0, imperial ? 2 : 1, imperial ? ' in' : ' mm'],
    };
    row.querySelectorAll('[data-history-value]').forEach(node => {
      const field = node.dataset.historyValue;
      const lines = ['min', 'max'].map(kind => {
        const record = averages.extremes?.[kind]?.[field];
        const value = format(record?.value, ...formats[field]);
        return `${kind === 'min' ? 'Min' : 'Max'} ${value}${value !== '—' && Number.isInteger(record?.year) ? ` (${record.year})` : ''}`;
      });
      lines.push(`Avg ${format(averages[field], ...formats[field])}`);
      node.replaceChildren(...lines.map(text => {
        const line = document.createElement('span');
        line.textContent = text;
        return line;
      }));
    });
    row.dataset.status = payload.status;
    const dateParts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(payload.date || '');
    const monthNames = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const displayDate = region === "en-US"
      ? (dateParts && monthNames[Number(dateParts[2]) - 1] ? `${dateParts[3]}-${monthNames[Number(dateParts[2]) - 1]}` : '')
      : formatForecastDate(payload.date, { month: "short", day: "numeric" });
    row.querySelector('.forecast-history-label').textContent = ready && payload.baseline && displayDate
      ? t('Historical Min, Max, Avg {baseline} for {date}', { baseline: payload.baseline, date: displayDate })
      : t('Historical Min, Max, Avg since 1991');
    row.title = ready
      ? `Daily minima, maxima and averages for the same calendar date as ${payload.date} across available years, using history from ${payload.start_date || "1991-01-01"} through ${payload.end_date || "the latest available date"} at the hub location (${averages.samples || "available"} samples). Open-Meteo / ERA5. Tied extremes show the earliest year. Rain is a daily amount, not a probability; dry days are included.`
      : (payload.status === 'warming' ? 'Historical statistics are loading' : 'Historical statistics are unavailable');
  }
  refreshHistoricalAverages();
  window.addEventListener('pagehide', () => { historyStopped = true; clearTimeout(historyTimer); });
  window.addEventListener('pageshow', event => { if (event.persisted) { historyStopped = false; refreshHistoricalAverages(); } });

  let forecastHour = Math.floor(Date.now() / (60 * 60 * 1000));
  let forecastTimer = 0;
  async function refreshHourlyForecast() {
    if (!document.hidden) {
      try {
        const response = await fetch("/weather-forecast?force_refresh=true", {cache: "no-store"});
        if (response.ok) {
          const nextDocument = new DOMParser().parseFromString(await response.text(), "text/html");
          const nextPanel = nextDocument.querySelector(".forecast-panel");
          const currentPanel = document.querySelector(".forecast-panel");
          if (nextPanel && currentPanel) {
            currentPanel.replaceWith(nextPanel);
            const nextReadingsIcon = nextDocument.querySelector("[data-readings-weather-icon]");
            if (nextReadingsIcon) document.querySelector("[data-readings-weather-icon]")?.replaceWith(nextReadingsIcon);
            localizeForecastDates(nextPanel);
            window.renderSevereWeather?.();
            initializeHourlyCarousels(nextPanel);
            initializeForecastButtons(nextPanel);
            refreshHistoricalAverages();
          }
          forecastHour = Math.floor(Date.now() / (60 * 60 * 1000));
        }
      } catch (_error) {
        // Keep the last good hourly forecast visible until the next attempt.
      }
    }
    scheduleHourlyForecast();
  }

  function scheduleHourlyForecast() {
    const hourMs = 60 * 60 * 1000;
    const delay = hourMs - (Date.now() % hourMs);
    window.clearTimeout(forecastTimer);
    forecastTimer = window.setTimeout(refreshHourlyForecast, delay + 50);
  }

  const initialReadings = document.querySelector("[data-current-readings]");
  if (initialReadings) renderObservationTime(initialReadings, initialReadings.querySelector("[data-readings-time]").dateTime);
  const initialReadingsInterval = Math.max(15, Math.min(3600, Number(initialReadings?.dataset.refreshIntervalSec) || 60));
  readingsTimer = window.setTimeout(refreshCurrentReadings, initialReadingsInterval * 1000);
  scheduleHourlyForecast();

  function formatSolarTime(value) {
    const match = String(value || "").match(/^(\d{1,2}):(\d{2})$/);
    if (!match) return "—";
    const hour24 = Number(match[1]);
    if (!Number.isFinite(hour24) || hour24 > 23) return "—";
    const hour12 = (hour24 % 12) || 12;
    return `${hour12}:${match[2]} ${hour24 < 12 ? "AM" : "PM"}`;
  }

  const daySky = document.getElementById("daySkyCanvas");
  const daySkyStatus = document.getElementById("daySkyStatus");
  const skyCharts = window.SensoriusSkyPositions;
  let skyPositions = null;
  let skyAstronomy = {};
  let skyPositionsInFlight = false;
  const skyEvents = [
    ["mapSunriseTime", "sunrise", "sunrise"],
    ["solarNoonTime", "sun_noon", "solar_noon"],
    ["mapSunsetTime", "sunset", "sunset"],
    ["mapMoonriseTime", "moon_rise_today", "moonrise"],
    ["mapMoonsetTime", "moon_set_today", "moonset"],
  ];

  function renderSkyTimes() {
    const tracks = new Map();
    for (const [id, key, fallback] of skyEvents) {
      const time = document.getElementById(id);
      const label = time.parentElement;
      const track = label.parentElement;
      const raw = skyPositions?.ok ? skyPositions[key] : undefined;
      if (raw !== undefined) {
        time.textContent = formatSolarTime(raw);
      } else if (fallback in skyAstronomy || `${fallback}_display` in skyAstronomy) {
        time.textContent = skyAstronomy[`${fallback}_display`] || formatSolarTime(skyAstronomy[fallback]);
      }
      if (!tracks.has(track)) tracks.set(track, []);
      tracks.get(track).push({label, minute: skyCharts?.dayMinute(raw)});
    }
    for (const [track, events] of tracks) {
      if (!track.classList.toggle("is-positioned", events.some(event => event.minute != null))) continue;
      const width = track.clientWidth;
      const gap = 4;
      const labels = events.map(({label, minute}, index) => {
        const center = minute == null ? width * (index + 0.5) / events.length :
          daySky.clientLeft + skyCharts.dayX(daySky, minute) / daySky.width * daySky.clientWidth;
        return {label, center, half: label.offsetWidth / 2};
      }).sort((a, b) => a.center - b.center);
      let edge = 0;
      for (const item of labels) {
        item.center = Math.max(edge + item.half, Math.min(item.center, width - item.half));
        edge = item.center + item.half + gap;
      }
      edge = width;
      for (const item of labels.reverse()) {
        item.center = Math.min(item.center, edge - item.half);
        edge = item.center - item.half - gap;
        item.label.style.setProperty("--sky-event-offset", `${item.center - width / 2}px`);
      }
    }
  }

  async function refreshSkyPositions() {
    if (!skyCharts || skyPositionsInFlight || document.hidden) return;
    skyPositionsInFlight = true;
    try {
      const response = await fetch("/api/sky-positions", {cache: "no-store"});
      if (!response.ok) throw new Error(`sky_positions_${response.status}`);
      skyPositions = await response.json();
      skyCharts.drawDay(daySky, skyPositions);
      renderSkyTimes();
      daySkyStatus.textContent = skyPositions.ok ? "" : t("Position data unavailable");
    } catch (_error) {
      if (!skyPositions) {
        daySkyStatus.textContent = t("Position data unavailable");
      }
    } finally {
      skyPositionsInFlight = false;
    }
  }
  refreshSkyPositions();
  new ResizeObserver(renderSkyTimes).observe(daySky);
  window.setInterval(() => { if (!document.hidden && skyPositions) skyCharts.drawDay(daySky, skyPositions); }, 60000);

  const windyCard = document.querySelector("[data-windy-card]");
  if (windyCard) {
    const windyFrame = windyCard.querySelector("[data-windy-map]");
    const windyResetButton = windyCard.querySelector("[data-reset-windy]");
    const windyInteraction = windyCard.querySelector("[data-windy-interaction]");
    const windyActivateButton = windyCard.querySelector("[data-windy-activate]");
    const windyLayers = Array.from(windyCard.querySelectorAll("[data-windy-overlay]"));
    const windyRadarUrl = windyFrame.getAttribute("src");
    const windyLayerUrls = windyRadarUrl ? windyLayers.map((layer) => {
      const { windyOverlay, windyProduct } = layer.dataset;
      if (!windyProduct) return windyRadarUrl;
      const url = new URL(windyRadarUrl);
      url.searchParams.set("overlay", windyOverlay);
      url.searchParams.set("product", windyProduct);
      return url.href;
    }) : [];
    let windyLayer = 0;
    let windyVisible = false;
    let windyTimer;

    function scheduleWindyRotation() {
      window.clearTimeout(windyTimer);
      if (!windyLayerUrls.length || !windyVisible || document.hidden || windyResetButton.disabled || windyCard.classList.contains("is-active")) return;
      windyTimer = window.setTimeout(() => {
        windyLayers[windyLayer].removeAttribute("aria-current");
        windyLayer = (windyLayer + 1) % windyLayerUrls.length;
        windyLayers[windyLayer].setAttribute("aria-current", "true");
        windyFrame.src = windyLayerUrls[windyLayer];
        scheduleWindyRotation();
      }, 13_000);
    }

    new IntersectionObserver(([entry]) => {
      windyVisible = entry.isIntersecting;
      scheduleWindyRotation();
    }).observe(windyInteraction);
    document.addEventListener("visibilitychange", scheduleWindyRotation);

    const setWindyActive = (active) => {
      windyCard.classList.toggle("is-active", active);
      windyFrame.setAttribute("tabindex", active ? "0" : "-1");
      scheduleWindyRotation();
    };
    const activateWindy = () => {
      setWindyActive(true);
      windyFrame.focus({ preventScroll: true });
    };
    windyActivateButton.addEventListener("click", activateWindy);
    windyInteraction.addEventListener("click", activateWindy);
    windyCard.addEventListener("mouseleave", () => setWindyActive(false));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && windyCard.classList.contains("is-active")) {
        setWindyActive(false);
        windyActivateButton.focus();
      }
    });
    windyResetButton.addEventListener("click", () => {
      const mapUrl = windyFrame.getAttribute("src");
      if (!mapUrl) return;
      windyResetButton.disabled = true;
      windyResetButton.textContent = t("Reloading…");
      scheduleWindyRotation();
      windyFrame.addEventListener("load", () => {
        windyResetButton.disabled = false;
        windyResetButton.textContent = t("Reload");
        scheduleWindyRotation();
      }, {once: true});
      windyFrame.src = mapUrl;
    });
  }

  const stationHeadingDates = document.querySelectorAll("[data-station-heading-date]");
  const stationDate = stationHeadingDates[0];

  function renderStationDate(timestamp) {
    const observed = new Date(timestamp);
    if (!Number.isFinite(observed.getTime())) return;
    const date = localeDate(observed, {
      timeZone: stationDate.dataset.stationTimezone, month: "long", day: "numeric",
    });
    stationHeadingDates.forEach((headingDate) => {
      headingDate.dateTime = timestamp;
      headingDate.textContent = ` - ${date}`;
    });
  }

  async function refreshAstronomy() {
    if (document.hidden) return;
    try {
      const response = await fetch("/api/weather-forecast-app/astronomy", {cache: "no-store"});
      if (!response.ok) return;
      const moon = await response.json();
      renderStationDate(moon.updated_at);
      skyAstronomy = moon;
      renderSkyTimes();
      const minutes = moon.daylight_minutes;
      const daylight = Number.isInteger(minutes)
        ? t("{duration} of daylight", {
          duration: `${String(Math.floor(minutes / 60)).padStart(2, "0")}h ${String(minutes % 60).padStart(2, "0")}m`,
        })
        : "—";
      document.getElementById("daylightDuration").textContent = daylight;
      document.getElementById("nextSeasonLabel").textContent = t(moon.next_season_label ?? "—");
      const nextSeasonDate = document.getElementById("nextSeasonDate");
      nextSeasonDate.textContent = moon.next_season_date ?? "—";
      nextSeasonDate.setAttribute("datetime", moon.next_season_at || "");
      const equilux = moon.next_equilux;
      document.getElementById("nextEquilux").hidden = !equilux;
      document.getElementById("nextEquiluxLabel").textContent = equilux ? t(equilux.label) : "";
      const nextEquiluxDate = document.getElementById("nextEquiluxDate");
      nextEquiluxDate.textContent = equilux?.date ?? "";
      nextEquiluxDate.dateTime = equilux?.at ?? "";
      const eclipseList = document.getElementById("nextEclipseList");
      eclipseList.replaceChildren();
      const eclipses = Array.isArray(moon.next_eclipses) ? moon.next_eclipses.slice(0, 3) : [];
      if (!eclipses.length) {
        const emptyItem = document.createElement("li");
        emptyItem.className = "eclipse-empty";
        emptyItem.textContent = t("No visible eclipses for the next 12 months");
        eclipseList.append(emptyItem);
      } else {
        eclipses.forEach((eclipse) => {
          const item = document.createElement("li");
          const kind = document.createElement("strong");
          const date = document.createElement("time");
          kind.textContent = t(eclipse.kind || "Eclipse");
          date.textContent = eclipse.date || "—";
          date.setAttribute("datetime", eclipse.at || "");
          item.append(kind, date);
          eclipseList.append(item);
        });
      }
      document.getElementById("sunState").textContent = t(moon.location?.ok === false ? "Astral location unavailable" : moon.sun_is_up ? "Sun above horizon" : "Sun below horizon");
    } catch (_error) {
      return;
    }
  }

  renderStationDate(stationDate.dateTime);
  window.setInterval(refreshAstronomy, 5 * 60 * 1000);
  window.setInterval(refreshSkyPositions, 5 * 60 * 1000);
  document.addEventListener("visibilitychange", () => {
    refreshAstronomy();
    refreshSkyPositions();
    if (document.hidden) return;
    void refreshCurrentReadings();
    if (forecastHour !== Math.floor(Date.now() / (60 * 60 * 1000))) {
      window.clearTimeout(forecastTimer);
      void refreshHourlyForecast();
    }
  });
})();
