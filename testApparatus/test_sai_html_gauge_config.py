"""Test dashboard gauge metadata and generated markup.

The assertions protect configured metric presentation and related JavaScript
contracts emitted by the server-side dashboard renderer.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from sensorius.saiDisplayUnits import apply_display_units_to_gauge_config
from sensorius.saiHtml import APP_VERSION, get_gauge_config
from testApparatus.webui_contract_helpers import render_dashboard, render_graph_modal


def test_sgp_gauges_use_nodus_scales_and_palette():
    config = get_gauge_config()

    assert config["Equivalent CO2"]["ticks"] == [0, 400, 800, 1200, 1600, 2000, 3000]
    assert config["VOC Index"]["zones"] == [
        {"strokeStyle": "#66cc66", "min": 0, "max": 100},
        {"strokeStyle": "#ffcc00", "min": 100, "max": 150},
        {"strokeStyle": "#ffa500", "min": 150, "max": 200},
        {"strokeStyle": "#f00", "min": 200, "max": 300},
        {"strokeStyle": "#800080", "min": 300, "max": 400},
        {"strokeStyle": "#800000", "min": 400, "max": 500},
    ]
    assert config["NOx Index"]["zones"] == [
        {"strokeStyle": "#66cc66", "min": 0, "max": 50},
        {"strokeStyle": "#ffcc00", "min": 50, "max": 100},
        {"strokeStyle": "#ffa500", "min": 100, "max": 150},
        {"strokeStyle": "#f00", "min": 150, "max": 200},
        {"strokeStyle": "#800080", "min": 200, "max": 300},
        {"strokeStyle": "#800000", "min": 300, "max": 500},
    ]
    assert config["TVOC"]["zones"] == [
        {"strokeStyle": "#6aa9df", "min": 0, "max": 100}
    ]


def test_soil_fertility_index_gauge_config_uses_contract_scale_and_zones():
    cfg = get_gauge_config()["Soil Fertility Index"]

    assert cfg["unit"] == "%"
    assert cfg["min"] == 0
    assert cfg["max"] == 100
    assert cfg["ticks"] == [0, 25, 50, 75, 100]
    assert cfg["zones"] == [
        {"strokeStyle": "#f00", "min": 0, "max": 50},
        {"strokeStyle": "#ffcc00", "min": 50, "max": 75},
        {"strokeStyle": "#66cc66", "min": 75, "max": 100},
    ]


def test_fullscreen_graph_uses_soil_fertility_gauge_zone_backgrounds():
    html = "".join(render_graph_modal(switch_installed=False))

    assert '"GRAPH_GAUGE_CONFIG":' in html
    assert '"Soil Fertility Index"' in html
    assert "const gaugeZonesBackgroundGraph" in html
    assert "soilFertilityGaugeZones(metricName)" in html
    assert "gaugeZonesBackgroundGraph: { zonesByAxis: gaugeZonesByAxis }" in html
    assert "y1Opts.min = gaugeAxisBounds.y1.min" in html


def test_fullscreen_multiday_graph_marks_every_midnight_on_x_axis():
    html = "".join(render_graph_modal(switch_installed=False))

    assert "const useDailyXAxis = xSpanMs > (24 * 3600 * 1000);" in html
    assert "unit: useSixHourXAxis ? 'hour' : (useDailyXAxis ? 'day' : 'hour')" in html
    assert "autoSkip: !useDailyXAxis" in html
    assert "if (isMidnight(tval)) return fmtDate(tval);" in html
    assert "return isMidnight(v) ? 1.5 : 1;" in html


def test_fullscreen_graph_under_ten_days_adds_six_hour_markers():
    html = "".join(render_graph_modal(switch_installed=False))

    assert "const useSixHourXAxis = useDailyXAxis && xSpanMs < (10 * 24 * 3600 * 1000);" in html
    assert "afterBuildTicks: function(axis){" in html
    assert "const remainder = cursor.getHours() % 6;" in html
    assert "sixHourTicks.push({ value: cursor.getTime() });" in html
    assert "cursor.setHours(cursor.getHours() + 6);" in html
    assert "stepSize: useSixHourXAxis ? 6 : 1" in html
    assert "return useSixHourXAxis ? fmtDayMarkerTime(tval) : fmtTime(tval);" in html
    assert ": (useSixHourXAxis ? 'rgba(0,0,0,0.16)' : 'rgba(0,0,0,0.1)');" in html


def test_fullscreen_graph_defines_pressure_helper_in_modal_script_scope():
    html = "".join(render_graph_modal(switch_installed=False))

    helper = "function graphPressureMetric(metric){"
    call = "pressureMetric: graphPressureMetric(metricName)"
    assert helper in html
    assert call in html
    assert html.index(helper) < html.index(call)
    assert "pressureMetric: pressureTrendMetric(" not in html


def test_fullscreen_graph_modal_has_astral_selector_and_sky_panel():
    html = "".join(render_graph_modal(switch_installed=False))

    assert "id='fullscreen_graph_dashboard' title='Return to dashboard'" in html
    assert "class='fullscreen-graph-header'" in html
    assert "<h1 class='fullscreen-graph-title'>Sensorius Graphum</h1>" in html
    assert "Sensorius history" not in html
    assert "fullscreen-graph-eyebrow" not in html
    assert "class='fullscreen-graph-controls'" in html
    assert "<select id='astral_select' title='Astral graph selection' onchange='scheduleFullscreenGraphRefresh()'>" in html
    assert "<option value='sun_moon'>Sun &amp; Moon</option>" in html
    assert "value='14d'" in html
    assert "value='30d'" in html
    assert "value='60d'" in html
    assert "value='90d'" in html
    assert "Max range:" not in html
    assert "id='fullscreen_astral_graph'" in html
    assert "function drawFullscreenAstralGraph(payload, xMin, xMax)" in html
    assert "flex:0 0 clamp(120px, 18vh, 190px);" in html
    assert "#fullscreen_graph_container.has-astral #fullscreen_astral_panel{ display:block; }" in html
    assert "const padB = 34;" in html
    assert "const buildSmoothAstralKeys = (points) => {" in html
    assert "key.s = sign * Math.min(leftMag, rightMag);" in html
    assert "curveHermite((x - a.x) / span, a.y, a.s, b.y, b.s, span)" in html
    assert "const yForElev = graphSkyYMapper(yBase, padT + 2, padT + graphH - 2, maxElev, minElev);" in html
    assert "ctx.fillStyle = '#dff1ff';" in html
    assert "ctx.fillStyle = '#000000';" in html
    assert "astral: astralSel ? normalizeAstralMode(astralSel.value || 'none') : 'none'" in html


def test_fullscreen_graph_chrome_uses_dashboard_theme_without_recoloring_plot_panels():
    html = "".join(render_graph_modal(switch_installed=False))

    assert "background:var(--dashboard-dialog-bg)" in html
    assert "background:var(--dashboard-card-bg); color:var(--dashboard-card-text)" in html
    assert "background:var(--dashboard-dialog-panel)" in html
    assert "border-right:1px solid var(--dashboard-card-border)" in html
    assert "#fullscreen_data_panel{ flex:1 1 auto; background:#fff;" in html
    assert "background:#dff1ff;" in html
    assert "ctx.fillStyle = '#dff1ff';" in html


def test_fullscreen_graph_uses_live_checkbox_selections_with_four_item_cap():
    html = "".join(render_graph_modal(switch_installed=False))

    assert "id='fullscreenSensorOptions'" in html
    assert "id='fullscreenSwitchOptions'" in html
    assert "const payload = await fetchJSON('/device-locations');" in html
    assert "deviceId.className = 'graph-option-device-id';" in html
    assert "locationEl.className = 'graph-option-location';" in html
    assert "graphOptionGroup(entry.sensor, (sensorLocations || {})[entry.sensor])" in html
    assert "graphOptionGroup(switchId, (switchLocations || {})[switchId])" in html
    assert "id='graphSelectionCount'>0 of 4" in html
    assert "const FULLSCREEN_GRAPH_SELECTION_LIMIT = 4;" in html
    assert "function handleFullscreenSelectionChange(checkbox){" in html
    assert "scheduleFullscreenGraphRefresh();" in html
    assert "params.set('metric' + String(slot), item.metric);" in html
    assert "params.append('switch_channels', item.switchId + '::' + item.channel);" in html
    assert '" (Average: " + averageText' in html
    assert "label: 'Avg ' + averageText + (metricUnit ? ' ' + metricUnit : '')" in html
    assert "afterBuildTicks: function(axis){ addAverageAxisTicks(axis, 'y1'); }" in html
    assert "afterBuildTicks: function(axis){ addAverageAxisTicks(axis, 'y2'); }" in html
    assert "averageLabels.length ? averageLabels.join(' / ')" in html
    assert "'#1f77b4', '#2ca02c', '#7f3fbf', '#d97816'" in html
    assert "function notifyFullscreenGraphDataChanged(){" in html
    assert "fullscreenGraphRealtimeTimer = window.setInterval(notifyFullscreenGraphDataChanged, 15000);" in html
    assert "if(fullscreenGraphAbortController) fullscreenGraphAbortController.abort();" in html
    assert "signal:requestController.signal" in html
    assert "maintainAspectRatio: false,\n          animation: false," in html
    assert "id='graphSaveButton'" not in html
    assert "Saved Graph Setups" not in html


def test_dashboard_live_updates_notify_open_fullscreen_graph():
    html = "".join(render_graph_modal(switch_installed=False))
    dashboard_html = "".join(
        render_dashboard(
            "All",
            None,
            [],
            {},
            {},
            SimpleNamespace(expected_gauge_map={}),
            expected_gauge_map={},
        )
    )

    assert "window.notifyFullscreenGraphDataChanged = notifyFullscreenGraphDataChanged;" in html
    assert "window.notifyFullscreenGraphDataChanged('sensor');" in dashboard_html
    assert "window.notifyFullscreenGraphDataChanged('switch');" in dashboard_html


def test_dashboard_micrograph_uses_soil_fertility_gauge_scale():
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["soil-123"],
            {"soil-123": {"Soil Fertility Index": 82.0}},
            {"soil-123": {"Soil Fertility Index": {"min": 70.0, "avg": 82.0, "max": 92.0}}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=gauge_config,
            expected_gauge_map={"soil-123": ["Soil Fertility Index"]},
            expected_display_style_map={"soil-123": {"METRIC_1": "Graph24hr"}},
            display_style="Graph24hr",
        )
    )

    assert "isSoilFertilityIndex ? gaugeConfig?.['Soil Fertility Index']" in html
    assert "yScaleOptions.min = cfgMin" in html
    assert "yScaleOptions.max = cfgMax" in html


def test_dashboard_micrograph_moves_duration_to_card_title_and_shows_time_ticks():
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["avpd-test123"],
            {"avpd-test123": {"Ambient VPD": 1.2}},
            {"avpd-test123": {"Ambient VPD": {"min": 1.0, "avg": 1.1, "max": 1.3}}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={"avpd-test123": ["Ambient VPD"]},
            expected_display_style_map={"avpd-test123": {"METRIC_1": "Graph24hr"}},
            display_style="Gauge",
        )
    )

    assert "<div class='metric-title'>24hr Ambient VPD (kPa)</div>" in html
    assert "const durationPrefix = normalized === 'Graph6hr' ? '6hr '" in html
    assert "title.textContent = durationPrefix + baseTitle;" in html
    assert "title: { display: false }" in html
    assert "display: true," in html
    assert "unit: 'hour'," in html
    assert "major: { enabled: true }," in html
    assert "callback: formatXAxisTick" in html
    assert "return month + pad2(date.getDate());" in html
    assert "const hour12 = ((hour24 + 11) % 12) + 1;" in html
    assert "return clock + (hour24 < 12 ? ' AM' : ' PM');" in html
    assert "font: { size: 10 }," in html
    assert "displayFormats: { hour: 'h a' }" in html
    assert "const fixedThreeHourTicks = style === 'Graph24hr';" in html
    assert "if (!fixedThreeHourTicks) return;" in html
    assert "tickDate.getMinutes() === 0 && tickDate.getHours() % 3 === 0" in html
    assert "autoSkip: !fixedThreeHourTicks," in html
    assert "maxTicksLimit: fixedThreeHourTicks ? 9 : 6," in html


def test_metric_card_extrema_timestamps_use_twelve_hour_times():
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["temp-test123"],
            {"temp-test123": {"Temperature_F": 40.8}},
            {
                "temp-test123": {
                    "Temperature_F": {
                        "min": 36.4,
                        "avg": 40.8,
                        "max": 48.2,
                        "min_ts": "2026-08-11T00:56:35-06:00",
                        "max_ts": "2026-08-10T17:22:46-06:00",
                    }
                }
            },
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={"temp-test123": ["Temperature_F"]},
        )
    )

    assert "2026/08/11<br>12:56:35 AM" in html
    assert "2026/08/10<br>5:22:46 PM" in html


def test_dashboard_gauge_title_has_no_graph_duration():
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["avpd-test123"],
            {"avpd-test123": {"Ambient VPD": 1.2}},
            {"avpd-test123": {"Ambient VPD": {"min": 1.0, "avg": 1.1, "max": 1.3}}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={"avpd-test123": ["Ambient VPD"]},
            expected_display_style_map={"avpd-test123": {"METRIC_1": "Gauge"}},
            display_style="Graph24hr",
        )
    )

    assert "<div class='metric-title'>Ambient VPD (kPa)</div>" in html
    assert "<div class='metric-title'>24hr Ambient VPD (kPa)</div>" not in html


def test_weewx_wind_direction_micrograph_renders_speed_banded_wind_rose():
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["weewx-station"],
            {"weewx-station": {"Wind Direction": 270.0, "Wind Speed": 12.5}},
            {"weewx-station": {"Wind Speed": {"min": 2.0, "avg": 8.0, "max": 18.0}}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=gauge_config,
            expected_gauge_map={"weewx-station": ["Wind Direction"]},
            expected_display_style_map={"weewx-station": {"METRIC_1": "Graph24hr"}},
            display_style="Graph24hr",
        )
    )

    assert "function renderWindRoseMicrograph(canvas, directionSeries, speedSeries, rangeLabel)" in html
    assert "metricNormForRequest === 'wind direction'" in html
    assert "'&sensor_id2=' + encodeURIComponent(sensor)" in html
    assert "encodeURIComponent('Wind Speed')" in html
    assert "const directionNames = ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSW','SW','WSW','W','WNW','NW','NNW'];" in html
    assert "{ min: 0, max: 5, label: '0-5', color: '#75bce8' }" in html
    assert "{ min: 5, max: 15, label: '5-15', color: '#5290bf' }" in html
    assert "{ min: 15, max: 30, label: '15-30', color: '#2e6396' }" in html
    assert "{ min: 30, max: Infinity, label: '30+', color: '#0b376d' }" in html
    assert "return renderWindRose(canvas, directionSeries, speedSeries, rangeLabel, gaugeConfig?.['Wind Speed'] || {}, chartMap);" in html
    assert "Math.ceil(convertMetricValue(value, speedConfig) ?? value)" in html
    assert "const speed = convertMetricValue(rawSpeed, speedConfig);" in html
    assert "ctx.fillText(speedUnit, width - 3, legendY);" in html
    assert "renderWindRoseMicrograph(canvas, seriesObj, speedSeries, xTitleText)" in html
    assert "canvas.setAttribute('aria-label', `${rangeLabel} wind rose." in html
    assert "baseTitle = 'Wind-Rose';" in html
    assert "baseTitle = `Wind Direction (${unit})`;" in html
    assert "title.textContent = durationPrefix + baseTitle;" in html
    assert "window.updateMetricCardTitle(container, norm)" in html


def test_metric_wind_rose_converts_mph_bands_and_legend_to_kmh():
    gauge_config = apply_display_units_to_gauge_config(get_gauge_config(), "Metric")
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["weewx-station"],
            {"weewx-station": {"Wind Direction": 270.0, "Wind Speed": 12.5}},
            {"weewx-station": {"Wind Speed": {"min": 2.0, "avg": 8.0, "max": 18.0}}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=gauge_config,
            expected_gauge_map={"weewx-station": ["Wind Direction"]},
            expected_display_style_map={"weewx-station": {"METRIC_1": "Graph24hr"}},
            display_style="Graph24hr",
        )
    )

    assert '"Wind Speed": {"unit": "km/h"' in html
    assert '"display_factor": 1.609344' in html
    assert "const speedUnit = String(speedConfig.unit || speedConfig.source_unit || 'mph').trim();" in html
    assert "label: Number.isFinite(max) ? `${min}-${max}` : `${min}+`" in html
    assert "Average wind speed ${averageSpeed.toFixed(1)} ${speedUnit}." in html


def test_weewx_direction_only_compass_matches_wind_rose_canvas_height():
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["weewx-station"],
            {"weewx-station": {"Wind Direction": 270.0, "Wind Speed": 3.1}},
            {"weewx-station": {"Wind Speed": {"min": 0.0, "avg": 1.7, "max": 7.4}}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={"weewx-station": ["Wind Direction"]},
            expected_display_style_map={"weewx-station": {"METRIC_1": "Gauge"}},
            display_style="Gauge",
        )
    )

    compass = html[html.index("function drawCompassGauge"):html.index("function getMetricCanvasSize")]
    assert "const cssSize = 205;" in compass
    assert "class='micrograph-canvas' width='260' height='205'" in html


def test_wind_direction_card_uses_speed_for_current_value_and_stats():
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["ecowitt-e8db840f1543"],
            {"ecowitt-e8db840f1543": {"Wind Direction": 139.0, "Wind Speed": 3.6}},
            {"ecowitt-e8db840f1543": {
                "Wind Direction": {"min": 120.0, "avg": 139.0, "max": 160.0},
                "Wind Speed": {"min": 1.0, "avg": 2.5, "max": 4.0},
            }},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={"ecowitt-e8db840f1543": ["Wind Direction"]},
            expected_display_style_map={"ecowitt-e8db840f1543": {"METRIC_1": "Gauge"}},
            display_style="Gauge",
        )
    )

    assert "id='ecowitt-e8db840f1543_Wind_Direction_val'>3.6 mph" in html
    assert "<div>Avg<br>2.5</div>" in html


def test_dashboard_micrograph_no_data_does_not_show_toast():
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["offline-sensor"],
            {"offline-sensor": {}},
            {"offline-sensor": {}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=gauge_config,
            expected_gauge_map={"offline-sensor": ["Temperature"]},
            expected_display_style_map={"offline-sensor": {"METRIC_1": "Graph24hr"}},
            display_style="Graph24hr",
        )
    )

    assert "window.showToast('No data in selected graph window', 'warn');" not in html


def test_dashboard_renders_ecowitt_channel_metrics_and_marks_station_online():
    sensor_id = "ecowitt-e8db840f1543"
    metric = "WH31 CH1 Temperature"
    html = "".join(
        render_dashboard(
            "All",
            None,
            [sensor_id],
            {sensor_id: {metric: 20.0, "Soil Moisture CH3": 42.0}},
            {sensor_id: {}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={sensor_id: [metric, "Soil Moisture CH3"]},
        )
    )

    assert f"data-sensor='{sensor_id}' data-metric='{metric}'" in html
    assert f"data-sensor='{sensor_id}' data-metric='Soil Moisture CH3'" in html
    assert "title='Connection status: online'" in html


def test_dashboard_live_refresh_has_recovery_hooks():
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["avpd-2k7r1y"],
            {"avpd-2k7r1y": {"Ambient VPD": 2.8}},
            {"avpd-2k7r1y": {"Ambient VPD": {"min": 2.6, "avg": 3.1, "max": 4.0}}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=gauge_config,
            expected_gauge_map={"avpd-2k7r1y": ["Ambient VPD"]},
            expected_display_style_map={"avpd-2k7r1y": {"METRIC_1": "Graph24hr"}},
            display_style="Graph24hr",
        )
    )

    assert "function fetchWithTimeout" in html
    assert "window.__updateGaugesInFlight" in html
    assert "micrographInflightStaleMs" in html
    assert "canvas.dataset.micrographInflightAt" in html
    assert "document.addEventListener('visibilitychange'" in html


def test_dashboard_renders_overview_graphic_in_header():
    html = "".join(
        render_dashboard(
            "All",
            None,
            [],
            {},
            {},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={},
        )
    )
    css = (Path(__file__).resolve().parents[1] / "ui_static" / "css" / "app.css").read_text(encoding="utf-8")

    clock_at = html.index("<p id='update_time'>")
    header_at = html.index("<h2 id='sensor_header'>")
    header_end = html.index("</h2>", header_at)
    actions_at = html.index("<div class='dashboard-header-actions'>", header_end)
    actions_end = html.index("</div>", actions_at)
    settings_at = html.index("class='dashboard-header-action dashboard-settings'", actions_at)
    graph_at = html.index("class='dashboard-graph-icon'", actions_at)
    announcement_at = html.index("id='playAnnouncements'", actions_at)
    assert clock_at < header_at < header_end < actions_at < settings_at < graph_at < announcement_at < actions_end
    header = html[header_at:header_end]
    assert f"src='/ui_static/01-sensorius-overview-v5.png?v={APP_VERSION}'" in header
    assert "class='dashboard-header-action" not in header
    assert 'dashboard-overview-footer' not in html
    assert '--dashboard-header-width:230px;' in css
    assert 'width:var(--dashboard-header-width);' in css


def test_sensor_reordering_preserves_dashboard_content_parent():
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["sensor-a", "sensor-b"],
            {"sensor-a": {"Temperature": 20.0}, "sensor-b": {"Temperature": 21.0}},
            {"sensor-a": {}, "sensor-b": {}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={"sensor-a": ["Temperature"], "sensor-b": ["Temperature"]},
        )
    )

    start = html.index("window.applySensorGroupOrder = function(order)")
    end = html.index("window.reorderSensorGroup = async function", start)
    reorder_block = html[start:end]
    assert "(firstSensorGroup && firstSensorGroup.parentElement)" in reorder_block
    assert ".sensor-group[data-dashboard-row-id]" in reorder_block
    assert "completeOrder.filter((id) => groups.has(id))" in reorder_block
    assert "if (visibleOrder.every((id, index) => id === currentOrder[index])) return;" in reorder_block
    assert "visibleOrder.forEach" in reorder_block
    assert "if (switchGroup) dashboardContent.appendChild(switchGroup);" not in reorder_block
    assert 'overviewFooter' not in html
    ensure_start = html.index("function ensureSensorUI(sid, metricList, locationText)")
    ensure_end = html.index("window.DISPLAY_STYLES", ensure_start)
    ensure_block = html[ensure_start:ensure_end]
    assert "document.querySelector('.dashboard-content')" in ensure_block
    assert "parent.insertBefore(group, switchGroup)" in ensure_block
    assert "group.dataset.dashboardRowId = sid;" in ensure_block


def test_dashboard_metric_cards_render_and_refresh_trend_arrows():
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["avpd-2k7r1y"],
            {"avpd-2k7r1y": {"Ambient VPD": 2.8}},
            {
                "avpd-2k7r1y": {
                    "Ambient VPD": {
                        "min": 2.6,
                        "avg": 3.1,
                        "max": 4.0,
                        "trend": {
                            "rate_per_hour": -0.25,
                            "samples": 20,
                            "window_s": 1140,
                            "provisional": False,
                        },
                    }
                }
            },
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={"avpd-2k7r1y": ["Ambient VPD"]},
        )
    )

    assert "class='trend-arrow' data-metric='Ambient VPD' data-rate='-0.25'" in html
    assert "function trendThresholds(metric)" in html
    assert "return [span * .0025, span * .025]" in html
    assert "if (pressureTrendMetric(metric)) return [.1, 1]" in html
    assert "function trendAngle(score)" in html
    assert "<path d='M2 16H29M22 10L29 16L22 22'/>" in html
    assert "applyTrendArrow(trendArrowEl, statsMetric, stat.trend)" in html
    assert "initializeTrendArrows();" in html


def test_barometric_pressure_uses_one_decimal_in_gauges_and_graph_axes():
    gauge_config = get_gauge_config()

    assert gauge_config["Baro-Pressure"]["display_precision"] == 1
    assert gauge_config["Plant Baro-Pressure"]["display_precision"] == 1

    html = "".join(
        render_dashboard(
            "All",
            None,
            ["avpd-2k7r1y"],
            {"avpd-2k7r1y": {"Baro-Pressure": 1008.9}},
            {"avpd-2k7r1y": {}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=gauge_config,
            expected_gauge_map={"avpd-2k7r1y": ["Baro-Pressure"]},
        )
    )

    assert "1008.9 hPa" in html
    assert "if (isBarometricPressure) return num.toFixed(1);" in html
    assert "if (pressureAxis) return graphLocale.number(num, 1, 1);" in html
    assert "context.dataset.pressureMetric" in html


def test_dashboard_trend_arrow_uses_thin_extended_svg_geometry():
    css = (
        Path(__file__).resolve().parents[1] / "ui_static" / "css" / "app.css"
    ).read_text(encoding="utf-8")

    assert ".trend-arrow{" in css
    assert "width:1.025rem; height:1.85rem" in css
    assert "stroke-width:2" in css
    assert "stroke-linecap:round; stroke-linejoin:round" in css


def test_dashboard_switch_layout_drift_schedules_layout_refresh():
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["avpd-2k7r1y"],
            {"avpd-2k7r1y": {"Ambient VPD": 2.8}},
            {"avpd-2k7r1y": {"Ambient VPD": {"min": 2.6, "avg": 3.1, "max": 4.0}}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=gauge_config,
            expected_gauge_map={"avpd-2k7r1y": ["Ambient VPD"]},
            expected_display_style_map={"avpd-2k7r1y": {"METRIC_1": "Graph24hr"}},
            display_style="Graph24hr",
        )
    )

    start = html.index("async function updateGauges()")
    end = html.index("function refreshOnceAfterSensorAdded")
    block = html[start:end]

    assert "if (reason.startsWith('switch:')) {" in block
    assert "console.info('[layout-refresh-switch]', reason);" in block
    assert "if (scheduleLayoutRefresh(reason, sig)) { finishUpdateGaugesRun(finishOptions, { ok: true }); return; }" in block
    assert (
        "} else {      if (scheduleLayoutRefresh(layoutDrift.reason, sig)) "
        "{ finishUpdateGaugesRun(finishOptions, { ok: true }); return; }    }"
    ) in block.replace("\n", "")
    assert block.count("for (const sid of available)") == 1
    assert block.count("const values     = d.values") == 1


def test_dashboard_gauge_refresh_applies_sensor_statuses():
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["aht-rvwi73"],
            {"aht-rvwi73": {"Temperature": 25.2}},
            {"aht-rvwi73": {"Temperature": {"min": 24.0, "avg": 25.0, "max": 26.0}}},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={"aht-rvwi73": ["Temperature"]},
            expected_display_style_map={"aht-rvwi73": {"METRIC_1": "Graph24hr"}},
            display_style="Graph24hr",
        )
    )

    assert "function applySensorStatuses(data){" in html
    start = html.index("async function updateGauges()")
    end = html.index("function refreshOnceAfterSensorAdded")
    block = html[start:end]
    assert "if (typeof applySensorStatuses === 'function') applySensorStatuses(d);" in block


def test_dashboard_metric_refresh_isolates_bad_cards():
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["aqi-a", "aqi-b", "aqi-c"],
            {
                "aqi-a": {"Temperature": 72.0},
                "aqi-b": {"Temperature": None},
                "aqi-c": {"Temperature": 74.0},
            },
            {},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={
                "aqi-a": ["Temperature"],
                "aqi-b": ["Temperature"],
                "aqi-c": ["Temperature"],
            },
        )
    )

    assert "initGauge: metric card init failed" in html
    start = html.index("async function updateGauges()")
    end = html.index("function refreshOnceAfterSensorAdded")
    block = html[start:end]
    assert "updateGauges: status update failed" in block
    assert "updateGauges: layout drift check failed" in block
    assert "updateGauges: sensor UI sync failed" in block
    assert "updateGauges: metric update failed" in block
    assert "updateGauges: sensor update failed" in block


def test_pick_six_lazily_materializes_overflow_metric_canvases():
    metrics = ["Temperature", "Rel-Humidity", "Ambient VPD", "Dew Point", "CO2", "Air Quality", "Baro-Pressure"]
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["station-a"],
            {"station-a": {metric: 1.0 for metric in metrics}},
            {},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={"station-a": metrics},
            dashboard_metric_set="Pick 6",
        )
    )

    overflow_tag = next(tag for tag in html.split(">") if "id='station-a_Baro-Pressure_container'" in tag)
    assert "data-metric='Baro-Pressure'" in overflow_tag
    assert "data-display-style='Gauge'" in overflow_tag
    assert "data-lazy-metric-visual='1'" in overflow_tag
    assert "id='station-a_Baro-PressureGauge'" not in html
    assert "window.materializeExpandedMetricVisuals = function(group)" in html
    assert "window.releaseCollapsedMetricVisuals = function(group)" in html
    assert "gauge.__sensoriusCanvas = canvas;" in html
    assert "existingGauge.__sensoriusCanvas === canvas" in html


def test_moon_position_footer_falls_back_to_nearest_moon_event():
    astro_payload = {
        "ok": True,
        "lat": 40.0,
        "lon": -105.0,
        "tz": "America/Denver",
        "sunrise": "05:59",
        "sunset": "20:23",
        "sun_noon": "13:11",
        "sun_points": [],
        "moon_points": [],
        "moon_phase_value": 18.5,
        "moon_phase_label": "Waning Gibbous",
        "moon_lit_pct": 78,
        "moon_rise": "00:30",
        "moon_set": "10:32",
        "moon_rise_today": "",
        "moon_set_today": "10:32",
        "moon_declination": None,
        "moon_position_source": "",
        "moon_next_phase_label": "3rd Quarter",
        "moon_next_phase_date": "2026-06-08",
        "moon_visible_angle": None,
        "moon_reference_angle": None,
    }
    html = "".join(
        render_dashboard(
            "All",
            None,
            [],
            {},
            {},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={},
            astro_payload=astro_payload,
        )
    )

    assert "function pickMoonEventRaw(sameDay, nearest){" in html
    assert "const mrRaw = pickMoonEventRaw(data && data.moon_rise_today, data && data.moon_rise);" in html
    assert "moonRiseEl.textContent = fmtSun(mrRaw);" in html
    assert "const moonPhaseRiseRaw = pickMoonEventRaw(data && data.moon_rise_today, data && data.moon_rise);" in html
    assert "riseEl.textContent = fmtMoonTime(moonPhaseRiseRaw);" in html
    assert "const setMoonNextPhaseLabel = (rawLabel) => {" in html
    assert "const namedFullMoon = label !== 'New Moon' && /\\sMoon$/.test(label);" in html
    assert "nextPhaseLabelEl.append(document.createElement('br'));" in html
    assert '"moon_rise": "00:30"' in html


def test_sun_position_card_renders_29_day_overlay():
    astro_payload = {
        "ok": True,
        "lat": 40.0,
        "lon": -105.0,
        "tz": "America/Denver",
        "sunrise": "05:59",
        "sunset": "20:23",
        "sun_noon": "13:11",
        "sun_points": [],
        "moon_points": [],
        "moon_phase_value": 18.5,
        "moon_phase_label": "Waning Gibbous",
        "moon_lit_pct": 78,
        "moon_rise": "",
        "moon_set": "",
        "moon_rise_today": "",
        "moon_set_today": "",
        "moon_declination": None,
        "moon_position_source": "",
        "moon_next_phase_label": "3rd Quarter",
        "moon_next_phase_date": "2026-06-08",
        "moon_visible_angle": None,
        "moon_reference_angle": None,
        "position_29d": [
            {
                "date": "2026-06-10",
                "label": "Jun10",
                "sun": [[0, -20.1], [720, 68.2]],
                "moon": [[0, 12.4], [720, -6.5]],
                "moon_phase_value": 24.1,
                "moon_lit_pct": 39,
                "moon_visible_angle": 128.5,
            },
            {
                "date": "2026-06-11",
                "label": "Jun11",
                "sun": [[0, -20.2], [720, 68.3]],
                "moon": [[0, 2.4], [720, 8.5]],
                "moon_phase_value": 25.1,
                "moon_lit_pct": 27,
                "moon_visible_angle": 131.5,
            },
        ],
    }
    html = "".join(
        render_dashboard(
            "All",
            None,
            [],
            {},
            {},
            SimpleNamespace(expected_gauge_map={}),
            gauge_config=get_gauge_config(),
            expected_gauge_map={},
            astro_payload=astro_payload,
        )
    )

    assert "id='sunBox' aria-live='polite' role='button'" in html
    assert "id='moonBox' aria-live='polite'" in html
    assert "id='moonBox' aria-live='polite' role='button'" not in html
    assert "#sunBox{cursor:pointer;background:#ffb45f;border-color:#b96510;}" in html
    assert ".astro-box.card-loading .dashboard-card-spinner{display:inline-block;}" in html
    assert "function setAstroCardsLoading(isLoading){" in html
    assert "['moonBox','sunBox','sunMoon29Card'].forEach((id) => setDashboardCardLoading(id, isLoading));" in html
    assert "const keepExistingAstro = warming && astroData && astroData.ok;" in html
    assert "new URLSearchParams(window.location.search).has('dashboard_return')" in html
    assert "setAstroCardsLoading(warming && !keepExistingAstro);" in html
    assert "if (keepExistingAstro) return;" in html
    assert "if (!warming) { delete astroData.reason; delete astroData.cache_status; }" in html
    assert "if (typeof setAstroCardsLoading === 'function') setAstroCardsLoading(isDashboardWarmingPayload(data));" in html
    assert "target.closest('#moonCalendarBtn')" in html
    assert "target.closest('#moonBox') && !target.closest('[data-moon-view]')" not in html
    assert "target.closest('#sunBox')" in html
    assert "if (!row) return { reason: `sensor:${sid}` };" in html
    assert "openCaelusMoonPhases();" in html
    assert "id='sunMoon29Btn' aria-label='Open 29 Day Sun/Moon Position'" in html
    assert "<span class='bio-open-btn-label'>29 Day Graph</span>" in html
    assert "#sunPathCanvas{display:block;width:204px;height:86.4px;" in html
    assert "#sunBox .astro-card{width:100%;min-width:0;height:100%;" in html
    assert "id='moonCalendarBtn' aria-label='Open Lunar Calendar'" in html
    assert "<span class='bio-open-btn-label'>Lunar Calendar</span>" in html
    assert "id='moonEclipse24h' hidden" in html
    assert "id='moonEclipse24hText'" in html
    assert "renderDashboardEclipse(moon);" in html
    assert "function astronomyLocalDateKey(now)" in html
    assert "astroData.timezone || astroData.tz" in html
    assert "astronomyDateKey !== __lastAstronomyDateKey" in html
    assert "refreshCaelusAstronomy().catch" in html
    assert "id='caelusMoonDialogTitle'>Lunar Calendar</h2>" in html
    assert ".caelus-moon-dialog{position:relative;width:min(1180px,96vw);max-height:92vh;overflow:auto;border:1px solid rgba(126,196,193,.46);border-radius:1rem;" in html
    assert "id='caelusMoonViewLocal' data-moon-view='local'" in html
    assert "id='caelusMoonViewReference' data-moon-view='reference'" in html
    assert "id='caelusMoonClose' aria-label='Close Lunar Calendar'" in html
    assert "id='caelusMoonrise'" in html
    assert "id='caelusMoonset'" in html
    assert "id='caelusNextSunrise'" in html
    assert "id='caelusUpcomingEclipse'" in html
    assert "id='caelusUpcomingEclipseText'" in html
    assert "No visible eclipse in the next 12 months" in html
    assert "renderUpcomingEclipse(moon);" in html
    assert html.index("<div class='caelus-lunar-timeline-row caelus-lunar-timeline-row-moon'>") < html.index(
        "<div class='caelus-lunar-timeline-row caelus-lunar-timeline-row-sun'>"
    )
    assert "function positionCaelusTimelineMarker(markerId, eventAt, startAt, endAt)" in html
    assert "setCaelusMoonText('caelusMoonrise', moon.timeline_moonrise);" in html
    assert "setCaelusMoonText('caelusMoonset', moon.timeline_moonset);" in html
    assert "positionCaelusTimelineMarker('caelusSunsetMarker', moon.timeline_sunset_at" in html
    assert "positionCaelusTimelineMarker('caelusMoonriseMarker', moon.timeline_moonrise_at" in html
    assert "positionCaelusTimelineMarker('caelusMoonsetMarker', moon.timeline_moonset_at" in html
    assert "grid-template-columns:minmax(0,1fr) auto" in html
    assert ".moon-layout{width:100%;max-width:100%;margin:-.18rem auto -.08rem;" in html
    assert ".moon-card-actions{margin-top:auto;}" in html
    assert "openSunMoon29Day();" in html
    assert "id='caelusMoonOverlay'" in html
    assert "align-items:flex-start;justify-content:center;padding:clamp(.75rem,5vh,3rem) 1rem 1rem" in html
    assert "id='caelusCurrentMoonDisk'" in html
    assert "renderCaelusPhaseSide('caelusPreviousPhases', 'Previous phases', moon.previous_phases);" in html
    assert "renderCaelusPhaseSide('caelusUpcomingPhases', 'Upcoming phases', moon.upcoming_phases);" in html
    assert "fetch('/api/weather-forecast-app/astronomy', {cache:'no-store'})" in html
    assert "caelusAstronomyPromise = null;" in html
    assert "/ui_static/weather_forecast/moon.js" in html
    assert "window.localStorage.getItem('sensorius.moonViewMode')" in html
    assert "document.querySelectorAll('[data-moon-view]').forEach" in html
    assert "Reference orientation · lunar north up" in html
    assert "id='sunMoon29Canvas'" in html
    assert "29 Day Sun/Moon Position" in html
    assert "id='sunMoon29Close' aria-label='Close 29 Day Sun/Moon Position'" in html
    assert ".sun-moon-29-close{position:absolute;top:.2rem;right:.35rem;z-index:4;width:1.2rem;height:1.2rem;" in html
    assert ".sun-moon-29-card .dashboard-card-spinner{right:2.85rem;}" in html
    assert "function drawSunMoon29Day(data)" in html
    assert "function makeSmoothSkyYMapper(yBase, topY, bottomY, maxElev, minElev)" in html
    assert "const buildSunCurveKeys = () => {" in html
    assert "const buildMoonRiseSetDisplayPoints = () => {" in html
    assert "const buildMoonDisplayPoints = () => {" in html
    assert "const softenMoonLowerExtrema = (pts) => {" in html
    assert "const riseMin = mr;" in html
    assert "const setMin = ms > riseMin ? ms : ms + 1440;" in html
    assert "if (!Number.isFinite(mr) || !Number.isFinite(ms) || mr === ms) return [];" in html
    rise_set_idx = html.index("const riseSet = buildMoonRiseSetDisplayPoints();")
    sampled_idx = html.index("const sampled = smoothSampledElevationPath(moonPoints, 2);", rise_set_idx)
    assert rise_set_idx < sampled_idx
    assert "if (riseSet.length >= 2) return riseSet;" in html
    assert "if (sampled.length >= 2) return sampled;" in html
    assert "const wave = Math.sin(Math.PI * (minute - riseMin) / visibleMinutes);" in html
    assert "const amplitude = Math.min(abovePx * 0.94, belowPx * 0.9);" in html
    assert "return yBase - (amplitude * wave);" in html
    assert "Math.tanh(blendStrength * wave)" not in html
    assert "built.push({m, y: sunYForMin(m)});" in html
    assert "built.push({m, y: yAt(m)});" in html
    assert "const moonDisplayPoints = buildMoonDisplayPoints();" in html
    assert "const yVals = sorted.map((p) => yForElev(p.e));" in html
    assert "yForMoonElev" not in html
    assert "const yForElev = makeSmoothSkyYMapper(yBase, padY + 2, c.height - padY - 2, maxElev, minElev);" in html
    assert "const yForElev = makeSmoothSkyYMapper(yBase, padT + 2, padT + graphH - 2, maxElev, minElev);" in html
    assert "const drawTinyMoonPhase = (day, cx, cy) => {" in html
    assert "const r = (moonPhaseCardSize * 0.15) / 2;" in html
    assert "ctx.rotate((rotationDeg * Math.PI) / 180);" in html
    assert "const days = Array.isArray(data && data.position_29d)" in html
    assert "window.openSunMoon29Day = openSunMoon29Day;" in html
    assert "window.closeSunMoon29Day = closeSunMoon29Day;" in html
    assert "window.openCaelusMoonPhases = openCaelusMoonPhases;" in html
    assert "window.closeCaelusMoonPhases = closeCaelusMoonPhases;" in html
    assert '"label": "Jun10"' in html
    assert '"moon_visible_angle": 128.5' in html
