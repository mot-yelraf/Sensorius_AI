// ui_static/js/advanced_automation.js

// ----- tiny helpers -----
const $ = (s, r = document) => r.querySelector(s);
const create = (t, c) => { const el = document.createElement(t); if (c) el.className = c; return el; };
const { translate: t, date: localeDate, number: localeNumber, region } = window.sensoriusLocale;
const dayPeriodFormat = new Intl.DateTimeFormat(region, { hour: "numeric", hour12: true, timeZone: "UTC" });

function setOptions(select, choices) {
  select.replaceChildren(...choices.map(([value, label]) => new Option(t(label), value)));
}

function dayPeriodLabel(hour, fallback) {
  const date = new Date(Date.UTC(2024, 0, 1, hour));
  return dayPeriodFormat.formatToParts(date).find(part => part.type === "dayPeriod")?.value || fallback;
}

// ----- module state (set per-modal in init) -----
let currentSwitchId = "";
let automations = [];
let automationGroups = ["Indoor", "Outdoor", "Greenhouse", "Other"];
let selectedGroup = null;
let selectedId = null;
let sensorDirectory = [];
let systemStatusDevices = [];
let sensorUnitsReady = false;
let switchLabels = {};
let switchChannelIds = {};
let switchChannels = 1;
let actorDirectory = [];
let emailActorEnabled = false;
let calendarTimezone = "hub timezone";
let astralStatus = { ok: false, message: "" };

// ----- API helpers -----
async function fetchJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${url} ${r.status}`);
  return await r.json();
}

async function fetchSensorDirectory() {
  return await fetchJSON("/sensor-directory");
}

async function fetchSensorMetrics(sensorId) {
  const data = await fetchJSON(`/sensor-metrics?sensor_id=${encodeURIComponent(sensorId)}&input_units=true`);
  return data || {};
}

async function fetchSwitchInfo() {
  return await fetchJSON(`/switch-info?switch_id=${encodeURIComponent(currentSwitchId)}`);
}

async function fetchAdvancedAutomations() {
  const data = await fetchJSON("/advanced/automations?switch_id=__all__");
  return data;
}

async function fetchAutomationContext() {
  return await fetchJSON("/automation-context");
}

async function enableAutomation(ruleId, enabled) {
  const fd = new FormData();
  fd.append("switch_id", currentSwitchId);
  fd.append("rule_id", ruleId);
  fd.append("enabled", enabled ? "true" : "false");
  const resp = await fetch("/advanced/automations/enable", { method: "POST", body: fd });
  if (!resp.ok) {
    const txt = await resp.text().catch(() => "");
    throw new Error(`Enable failed (${resp.status}) ${txt}`.trim());
  }
}

async function deleteAutomation(ruleId) {
  const fd = new FormData();
  fd.append("switch_id", currentSwitchId);
  fd.append("rule_id", ruleId);
  const resp = await fetch("/advanced/automations/delete", { method: "POST", body: fd });
  if (!resp.ok) {
    const txt = await resp.text().catch(() => "");
    throw new Error(`Delete failed (${resp.status}) ${txt}`.trim());
  }
}

// Returns the Switch Settings modal reliably from any descendant/backdrop.
function getModalRoot(fromEl) {
  return (
    (fromEl && fromEl.closest && fromEl.closest("#switchSettingsModal")) ||
    (fromEl && fromEl.closest && fromEl.closest("#setupPiModal")) ||
    (fromEl && fromEl.querySelector && fromEl.querySelector("#switchSettingsModal")) ||
    (fromEl && fromEl.querySelector && fromEl.querySelector("#setupPiModal")) ||
    document.querySelector("#setupPiModal") ||
    document.querySelector("#switchSettingsModal")
  );
}

// Wait until a selector exists under root (polls per animation frame). Returns the element or null on timeout.
async function waitForSelector(root, selector, timeoutMs = 2000) {
  const start = performance.now();
  for (;;) {
    const modal = getModalRoot(root) || root || document;
    const el = modal.querySelector(selector);
    if (el) return el;
    if (performance.now() - start > timeoutMs) {
      console.warn(`[AdvancedAutomation] waitForSelector timeout: ${selector}`);
      return null; // <-- do not throw
    }
    await new Promise(r => requestAnimationFrame(r));
  }
}

// ----- UI helpers (scoped to current modal) -----
function q(root, sel){ return root ? root.querySelector(sel) : null; }

function getEnabledChannelIndexSet(modal) {
  return new Set(
    String(modal?.dataset?.channelIndices || "")
      .split(",")
      .map(s => Number.parseInt(String(s).trim(), 10))
      .filter(n => Number.isFinite(n) && n > 0)
  );
}

function getActionOptionEntries(modal) {
  if (actorDirectory.length) {
    return actorDirectory.map((item, idx) => ({
      idx,
      lab: String(item.display || item.label || item.value || "").trim(),
      value: String(item.value || "").trim(),
    })).filter(item => item.lab && item.value);
  }
  const enabledIndexSet = getEnabledChannelIndexSet(modal);
  return Object.entries(switchLabels || {})
    .map(([idx, rawLabel]) => {
      const lab = String(rawLabel || "").trim();
      const channelId = String((switchChannelIds || {})[idx] || "").trim();
      return {
        idx: Number.parseInt(idx, 10),
        lab,
        channelId,
        value: `${currentSwitchId}::${channelId || lab}`,
      };
    })
    .filter(x => Number.isFinite(x.idx) && x.idx > 0 && x.lab)
    .filter(x => !enabledIndexSet.size || enabledIndexSet.has(x.idx))
    .sort((a, b) => a.idx - b.idx);
}

function hasBdTransitionCondition(modal) {
  return [...(modal?.querySelectorAll?.("#conditionsContainer .cond-group") || [])]
    .some(group => String(group.querySelector("select")?.value || "").trim().toLowerCase() === "calendar");
}

function fillActionSwitchOptions(selectEl, modal, preferredValue = "") {
  if (!selectEl) return;

  const entries = getActionOptionEntries(modal);
  selectEl.innerHTML = "";

  const appendNoneOption = () => {
    const opt = create("option");
    opt.value = "none";
    opt.textContent = t("Alert");
    selectEl.appendChild(opt);
  };

  if (hasBdTransitionCondition(modal)) {
    appendNoneOption();
  }

  for (const { lab, value, channelId } of entries) {
    const opt = create("option");
    opt.value = value || `${currentSwitchId}::${channelId || lab}`;
    opt.textContent = lab;
    selectEl.appendChild(opt);
  }
  if (emailActorEnabled) {
    const opt = create("option");
    opt.value = "notify";
    opt.textContent = t("Notify");
    selectEl.appendChild(opt);
  }
  if (!hasBdTransitionCondition(modal)) {
    appendNoneOption();
  }
  selectEl.append(new Option(t("Announce"), "announce"));

  if (!preferredValue) return;

  if ([...selectEl.options].some(o => o.value === preferredValue)) {
    selectEl.value = preferredValue;
    return;
  }

  const preferredText = String(preferredValue).trim();
  const delimIdx = preferredText.indexOf("::");
  const suffix = delimIdx >= 0 ? preferredText.slice(delimIdx + 2) : preferredText;
  const suffixLower = String(suffix || "").trim().toLowerCase();
  const preferredSwitch = delimIdx >= 0 ? preferredText.slice(0, delimIdx).trim().toLowerCase() : "";

  const aliasOption = [...selectEl.options].find(o => {
    const [optionSwitch, ...channelParts] = o.value.toLowerCase().split("::");
    if (preferredSwitch && preferredSwitch !== optionSwitch) return false;
    const optionSuffix = channelParts.join("::").trim();
    return optionSuffix === suffixLower || String(o.textContent || "").trim().toLowerCase() === suffixLower;
  });
  if (aliasOption) {
    selectEl.value = aliasOption.value;
  } else {
    const label = preferredText === "notify" ? t("Notify") : preferredText;
    selectEl.add(new Option(t("{name} (unavailable)", { name: label }), preferredText));
    selectEl.value = preferredText;
  }
}

function refreshActionActorOptions(modal) {
  modal?.querySelectorAll?.("#actionsContainer select.action-actor").forEach(selectEl => {
    const preferredValue = String(selectEl.value || "").trim();
    fillActionSwitchOptions(selectEl, modal, preferredValue);
    selectEl.dispatchEvent(new Event("change"));
  });
}

function setAutomationView(modal, mode) {
  const chooser = q(modal, "#automationChooser");
  const editor = q(modal, "#automationEditorWrap");
  if (!chooser || !editor) return;
  const showChooser = mode === "chooser";
  chooser.hidden = !showChooser;
  editor.hidden = showChooser;
  chooser.style.display = showChooser ? "flex" : "none";
  editor.style.display = showChooser ? "none" : "flex";
}

function openSavedAutomation(modal, ruleId) {
  selectedId = ruleId;
  renderList(modal);
  loadSelectedIntoForm(modal);
  setAutomationView(modal, "editor");
}

function updateAstralDependencyWarning(modal) {
  const box = q(modal, "#astralDependencyWarning");
  if (!box) return;
  const hasAstral = [...modal.querySelectorAll("#conditionsContainer .cond-group select")]
    .some(sel => {
      const type = sel.value.trim().toLowerCase();
      const kind = sel.closest(".cond-group")?.querySelector(".calendar-kind")?.value;
      return type === "astral" || (type === "calendar" && !["date_time", "date_range", "datetime_range"].includes(kind));
    });
  if (!hasAstral || astralStatus?.ok) {
    box.hidden = true;
    box.textContent = "";
    return;
  }
  box.hidden = false;
  box.textContent = String(
    astralStatus?.message ||
    "Astral location is not currently resolved. Astral automations will evaluate false until location/timezone is available."
  );
}

function updateGroupSelection(modal) {
  const remove = modal.querySelector("#btnRemoveAutomationGroup");
  if (remove) {
    const populated = automations.some(item => item.group === selectedGroup);
    remove.disabled = !automationGroups.includes(selectedGroup) || automationGroups.length <= 1 || populated;
    remove.title = populated ? "Move all automations out of this group before removing it." : automationGroups.length <= 1 ? "Keep at least one automation group." :
      selectedGroup ? `Remove ${selectedGroup}` : "Select a group header first.";
  }
}

async function changeAutomationGroup(modal, group, choice) {
  const status = modal.querySelector("#automationArrangeStatus");
  const controls = modal.querySelectorAll("#automationChooser button");
  controls.forEach(button => { button.disabled = true; });
  if (status) status.textContent = t("Saving…");
  try {
    const fd = new FormData();
    fd.set("group", group);
    fd.set("choice", choice);
    const response = await fetch("/advanced/automations/groups", {method: "POST", body: fd});
    const body = await response.json();
    if (!response.ok || !body.ok) throw new Error(body.error || "Unable to update automation groups.");
    selectedGroup = choice === "Remove" ? null : group;
    await loadAutomationsListInto(modal, {preserveSelection: true, throwOnError: true, keepChooser: true});
    if (status) status.textContent = t("Saved.");
  } catch (error) {
    renderList(modal);
    if (status) status.textContent = error.message || "Unable to update automation groups.";
  } finally {
    modal.querySelector("#btnAddAutomationGroup").disabled = false;
    modal.querySelector("#btnNewFromList").disabled = false;
    modal.querySelector("#btnAutomationLibrary").disabled = false;
    modal.querySelectorAll("#btnExportAutomations, #btnImportAutomations").forEach(button => { button.disabled = false; });
    updateGroupSelection(modal);
  }
}

function renderList(rootLike) {
  const modal = getModalRoot(rootLike);
  if (!modal) { console.warn("[AdvancedAutomation] modal root missing in renderList"); return; }
  const list = modal.querySelector("#automationList");
  if (!list)  { console.warn("[AdvancedAutomation] #automationList not found"); return; }

  const expanded = new Map([...list.querySelectorAll(".automation-group")]
    .map(section => [section.dataset.group, section.open]));
  list.innerHTML = "";
  const groups = automationGroups;
  updateGroupSelection(modal);
  groups.forEach((group, groupIndex) => {
    const section = create("details", "integration-block automation-group" + (group === selectedGroup ? " selected" : ""));
    section.setAttribute("data-mobile-inline", "");
    section.dataset.group = group;
    section.open = expanded.get(group) ?? false;
    const items = automations.filter(a => a.group === group)
      .sort((a, b) => a.position - b.position || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    const heading = create("summary");
    const label = create("span", "automation-group-label");
    const groupName = create("span", "automation-group-name");
    groupName.textContent = `${group} -`;
    const groupCount = create("span", "automation-group-count");
    groupCount.textContent = t("{count} Automations", { count: localeNumber(items.length) });
    label.append(groupName, document.createTextNode(" "), groupCount);
    const groupMenu = create("button", "automation-group-menu");
    groupMenu.type = "button";
    groupMenu.textContent = "☰";
    groupMenu.setAttribute("aria-label", `Organize group ${group}`);
    const groupChoices = create("div", "automation-menu-choices");
    groupChoices.setAttribute("popover", "auto");
    const selectGroup = () => {
      selectedGroup = group;
      list.querySelectorAll(".automation-group").forEach(el => el.classList.toggle("selected", el.dataset.group === group));
      updateGroupSelection(modal);
    };
    heading.addEventListener("click", selectGroup);
    groupMenu.onclick = event => {
      event.preventDefault();
      event.stopPropagation();
      selectGroup();
      groupChoices.togglePopover();
      if (groupChoices.matches(":popover-open")) {
        const anchor = groupMenu.getBoundingClientRect();
        const bounds = groupChoices.getBoundingClientRect();
        groupChoices.style.left = `${Math.max(8, anchor.right - bounds.width)}px`;
        groupChoices.style.top = `${Math.max(8, Math.min(anchor.bottom, window.innerHeight - bounds.height - 8))}px`;
      }
    };
    ["Up", "Down"].forEach(choice => {
      const button = create("button");
      button.type = "button";
      button.textContent = t(choice);
      button.disabled = choice === "Up" ? groupIndex === 0 : groupIndex === groups.length - 1;
      button.onclick = () => changeAutomationGroup(modal, group, choice);
      groupChoices.appendChild(button);
    });
    heading.append(label, groupMenu);
    section.appendChild(heading);
    const content = create("div", "integration-block-content");
    section.append(content, groupChoices);
    content.hidden = !items.length;
    items.forEach((a, index) => {
      const item = create("div", "list-item" + (a.id === selectedId ? " active" : ""));
      const name = create("button", "item-name automation-open");
      name.type = "button";
      name.textContent = a.name || t("(unnamed)");
      name.onclick = () => openSavedAutomation(modal, a.id);
      const controls = create("div", "automation-item-controls");
      const badge = create("div", `item-badge ${a.enabled ? "enabled" : "disabled"}`);
      badge.textContent = t(a.enabled ? "Enabled" : "Disabled");
      const menu = create("details", "automation-menu");
      menu.setAttribute("data-mobile-inline", "");
      const toggle = create("summary");
      toggle.textContent = "☰";
      toggle.setAttribute("aria-label", `Organize ${a.name || "automation"}`);
      menu.appendChild(toggle);
      menu.addEventListener("toggle", () => {
        if (menu.open) {
          list.querySelectorAll(".automation-menu").forEach(other => {
            if (other !== menu) other.open = false;
          });
          choices.showPopover();
          const anchor = toggle.getBoundingClientRect();
          const bounds = choices.getBoundingClientRect();
          choices.style.left = `${Math.max(8, Math.min(anchor.right - bounds.width, window.innerWidth - bounds.width - 8))}px`;
          choices.style.top = `${Math.max(8, Math.min(anchor.bottom, window.innerHeight - bounds.height - 8))}px`;
        } else if (choices.matches(":popover-open")) {
          choices.hidePopover();
        }
      });
      menu.addEventListener("keydown", event => {
        if (event.key === "Escape") { menu.open = false; toggle.focus(); }
      });
      const choices = create("div", "automation-menu-choices");
      choices.setAttribute("popover", "auto");
      choices.addEventListener("toggle", event => {
        if (event.newState === "closed") menu.open = false;
      });
      ["Up", "Down", ...groups].forEach(choice => {
        const button = create("button");
        button.type = "button";
        button.textContent = choice === "Up" || choice === "Down" ? t(choice) : choice;
        button.disabled = (choice === "Up" && index === 0) ||
          (choice === "Down" && index === items.length - 1) || choice === group;
        button.onclick = async () => {
          const status = modal.querySelector("#automationArrangeStatus");
          choices.querySelectorAll("button").forEach(el => { el.disabled = true; });
          if (status) status.textContent = t("Saving…");
          try {
            const fd = new FormData();
            fd.set("switch_id", currentSwitchId);
            fd.set("rule_id", a.id);
            fd.set("choice", choice);
            const response = await fetch("/advanced/automations/arrange", { method: "POST", body: fd });
            const body = await response.json();
            if (!response.ok || !body.ok) throw new Error(body.error || "Unable to organize automation.");
            await loadAutomationsListInto(modal, { preserveSelection: true, throwOnError: true });
            const target = groups.includes(choice) ? choice : group;
            const targetSection = [...list.querySelectorAll(".automation-group")].find(el => el.dataset.group === target);
            if (targetSection) targetSection.open = true;
            const moved = [...list.querySelectorAll(".automation-menu summary")]
              .find(el => el.getAttribute("aria-label") === toggle.getAttribute("aria-label"));
            moved?.focus();
            if (status) status.textContent = t("Saved.");
          } catch (error) {
            renderList(modal);
            if (status) status.textContent = error.message || "Unable to organize automation.";
          }
        };
        choices.appendChild(button);
      });
      menu.appendChild(choices);
      controls.append(badge, menu);
      item.append(name, controls);
      if (a.legacy) {
        const legacyBadge = create("div", "item-badge legacy");
        legacyBadge.textContent = "Legacy — open and Save";
        legacyBadge.title = "Saving or organizing this rule moves it to the system automation path.";
        item.appendChild(legacyBadge);
      }
      content.appendChild(item);
    });
    list.appendChild(section);
  });
}

function _pad2(num) {
  const n = Number.parseInt(String(num ?? ""), 10);
  if (!Number.isFinite(n)) return "00";
  return String(n).padStart(2, "0");
}

function _normalizeTwentyFourHourTime(value) {
  const text = String(value || "").trim();
  const match = text.match(/^(\d{1,2}):(\d{2})$/);
  if (!match) return "00:00";
  const hour = Number.parseInt(match[1], 10);
  const minute = Number.parseInt(match[2], 10);
  if (!Number.isFinite(hour) || !Number.isFinite(minute)) return "00:00";
  if (hour < 0 || hour > 24) return "00:00";
  if (minute < 0 || minute > 59) return "00:00";
  if (hour === 24 && minute !== 0) return "00:00";
  return `${_pad2(hour)}:${_pad2(minute)}`;
}

function _timePartsFromTwentyFourHour(value) {
  const normalized = _normalizeTwentyFourHourTime(value);
  if (normalized === "24:00") {
    return { hour12: "12", minute: "00", period: "24" };
  }
  const [hourText, minuteText] = normalized.split(":");
  const hour24 = Number.parseInt(hourText, 10);
  const minute = _pad2(minuteText);
  const period = hour24 >= 12 ? "PM" : "AM";
  let hour12 = hour24 % 12;
  if (hour12 === 0) hour12 = 12;
  return { hour12: String(hour12), minute, period };
}

function _timePartsToTwentyFourHour(hour12, minute, period) {
  const periodText = String(period || "AM").trim().toUpperCase();
  if (periodText === "24") return "24:00";
  let hour = Number.parseInt(String(hour12 || "12"), 10);
  let mins = Number.parseInt(String(minute || "0"), 10);
  if (!Number.isFinite(hour) || hour < 1 || hour > 12) hour = 12;
  if (!Number.isFinite(mins) || mins < 0 || mins > 59) mins = 0;
  let hour24 = hour % 12;
  if (periodText === "PM") hour24 += 12;
  return `${_pad2(hour24)}:${_pad2(mins)}`;
}

function createAutomationTimePicker(className, value) {
  const parts = _timePartsFromTwentyFourHour(value);
  const picker = create("div", `automation-time-picker ${className}`.trim());

  const hourSel = create("select");
  hourSel.classList.add("time-hour");
  for (let i = 1; i <= 12; i += 1) {
    const opt = create("option");
    opt.value = String(i);
    opt.textContent = String(i);
    hourSel.appendChild(opt);
  }
  hourSel.value = parts.hour12;

  const minuteSel = create("select");
  minuteSel.classList.add("time-minute");
  for (let i = 0; i < 60; i += 1) {
    const opt = create("option");
    opt.value = _pad2(i);
    opt.textContent = _pad2(i);
    minuteSel.appendChild(opt);
  }
  minuteSel.value = parts.minute;

  const periodSel = create("select");
  periodSel.classList.add("time-period");
  periodSel.replaceChildren(
    new Option(dayPeriodLabel(0, "AM"), "AM"),
    new Option(dayPeriodLabel(12, "PM"), "PM"),
    new Option("24:00", "24"),
  );
  periodSel.value = parts.period;

  const syncDisabled = () => {
    const disableClock = periodSel.value === "24";
    hourSel.disabled = disableClock;
    minuteSel.disabled = disableClock;
  };
  periodSel.addEventListener("change", syncDisabled);
  syncDisabled();

  picker.append(hourSel, minuteSel, periodSel);
  return picker;
}

function readAutomationTimePicker(group, className) {
  const picker = group.querySelector(`.automation-time-picker.${className}`);
  if (!picker) return "00:00";
  const hourSel = picker.querySelector(".time-hour");
  const minuteSel = picker.querySelector(".time-minute");
  const periodSel = picker.querySelector(".time-period");
  return _timePartsToTwentyFourHour(hourSel?.value, minuteSel?.value, periodSel?.value);
}

// ----- Conditions builder -----
function addCondition(modal, cond) {
  const container = q(modal, "#conditionsContainer");
  const initialType = cond?.type === "bd_transitions" ? "calendar" : (cond?.type || "sensor");
  const group = create("div", "cond-group");

  // Type
  const typeWrap = create("div");
  const typeLab = create("label");
  typeLab.textContent = t("Type");
  const typeSel = create("select");
  typeSel.setAttribute("aria-label", t("Type"));
  setOptions(typeSel, [
    ["sensor", "Sensor"],
    ["time", "Time of Day"],
    ["timer", "Timer"],
    ["switch_change", "Switch state changes"],
    ["astral", "Astral"],
    ["calendar", "Calendar"],
    ["severe_weather", "Severe Weather"],
    ["system_status", "System Status"],
    ["or", "Or"],
  ]);
  typeSel.value = initialType;
  typeSel.style.width = "8rem";
  typeWrap.append(typeLab, typeSel);

  // Time inputs
  const startWrap = create("div");
  const startLab = create("label");
  startLab.textContent = t("Start Time");
  const startPicker = createAutomationTimePicker("start-time", cond?.start || "00:00");
  startWrap.append(startLab, startPicker);

  const endWrap = create("div");
  const endLab = create("label");
  endLab.textContent = t("Stop Time");
  const endPicker = createAutomationTimePicker("end-time", cond?.end || "00:00");
  endWrap.append(endLab, endPicker);

  // Day-of-week controls for time-of-day
  const dowWrap = create("div");
  dowWrap.style.display = "flex";
  dowWrap.style.flexWrap = "wrap";
  dowWrap.style.alignItems = "center";
  dowWrap.style.gap = "0.5rem";

  const dowLab = create("label");
  dowLab.textContent = t("Days");

  const dowBox = create("div");
  dowBox.className = "dow-box";
  dowBox.style.display = "flex";
  dowBox.style.flexWrap = "wrap";
  dowBox.style.alignItems = "center";
  dowBox.style.gap = "0.5rem";

  const defaultDays = Array.isArray(cond?.days)
    ? cond.days
        .map(d => parseInt(d, 10))
        .filter(n => Number.isFinite(n) && n >= 0 && n <= 6)
    : [0, 1, 2, 3, 4, 5, 6];

  const dowLabels = Array.from({ length: 7 }, (_, idx) =>
    localeDate(new Date(Date.UTC(2024, 0, idx + 1)), { weekday: "short", timeZone: "UTC" }));
  dowLabels.forEach((name, idx) => {
    const cbLabel = create("label", "dow-pill");
    cbLabel.style.display = "inline-flex";
    cbLabel.style.alignItems = "center";

    const cb = create("input");
    cb.type = "checkbox";
    cb.classList.add("dow-checkbox");
    cb.dataset.day = String(idx);
    cb.checked = defaultDays.includes(idx);

    cbLabel.append(cb, document.createTextNode(" " + name));
    dowBox.appendChild(cbLabel);
  });
  dowWrap.append(dowLab, dowBox);

  // Astral controls
  const astralEventWrap = create("div");
  const astralEventLab = create("label");
  astralEventLab.textContent = t("Event");
  const astralEventSel = create("select");
  astralEventSel.classList.add("astral-event");
  setOptions(astralEventSel, [
    ["sunrise_to_sunset", "sunrise to sunset (start & end)"],
    ["sunset_to_sunrise", "sunset to sunrise (start & end)"],
    ["sunrise", "sunrise (start)"],
    ["sunset", "sunset (start)"],
  ]);
  const astralRawEvent = String(cond?.astral_event || cond?.event || "sunrise").trim().toLowerCase();
  const astralKnownEvent = new Set(["sunrise_to_sunset", "sunset_to_sunrise", "sunrise", "sunset"]);
  astralEventSel.value = astralKnownEvent.has(astralRawEvent) ? astralRawEvent : "sunrise";
  astralEventWrap.append(astralEventLab, astralEventSel);

  const astralOffsetWrap = create("div");
  const astralOffsetLab = create("label");
  astralOffsetLab.textContent = t("Offset (minutes)");
  const astralOffsetIn = create("input");
  astralOffsetIn.type = "number";
  astralOffsetIn.min = "-120";
  astralOffsetIn.max = "120";
  astralOffsetIn.step = "1";
  astralOffsetIn.classList.add("astral-offset");
  astralOffsetIn.value = cond?.offset_min ?? cond?.offset_minutes ?? 0;
  astralOffsetWrap.append(astralOffsetLab, astralOffsetIn);

  // Timer controls
  const timerDurWrap = create("div");
  timerDurWrap.style.display = "flex";
  timerDurWrap.style.flexDirection = "column";
  timerDurWrap.style.gap = "0.25rem";

  const timerDurLab  = create("label");
  timerDurLab.textContent = t("Duration");

  const timerDurIn   = create("input");
  timerDurIn.type = "number";
  timerDurIn.setAttribute("aria-label", t("Duration"));
  timerDurIn.min  = "1";
  timerDurIn.step = "1";
  timerDurIn.value = cond?.duration_min ?? 5;
  timerDurIn.classList.add("timer-duration");
  timerDurIn.style.width = "4.5rem";

  timerDurWrap.append(timerDurLab, timerDurIn);

  const timerFreqWrap = create("div");
  timerFreqWrap.style.display = "flex";
  timerFreqWrap.style.flexDirection = "column";
  timerFreqWrap.style.gap = "0.25rem";

  const timerFreqLab  = create("label");
  timerFreqLab.textContent = t("Every");

  const timerFreqSel  = create("select");
  timerFreqSel.classList.add("timer-frequency");
  timerFreqSel.setAttribute("aria-label", t("Every"));
  timerFreqSel.replaceChildren(...[5, 15, 30, 60, 180, 360, 720, 1440].map(minutes => {
    const label = minutes < 60
      ? t("{count} minutes", { count: localeNumber(minutes) })
      : minutes === 60 ? t("1 hour") : t("{hours} hours", { hours: localeNumber(minutes / 60) });
    return new Option(label, String(minutes));
  }));
  const timerPeriodMin = Number.parseInt(String(cond?.period_min ?? ((cond?.freq_hours || 1) * 60)), 10);
  timerFreqSel.value = String(Number.isFinite(timerPeriodMin) && timerPeriodMin > 0 ? timerPeriodMin : 60);
  timerFreqSel.style.width = "7rem";
  const updateTimerDurationMax = () => {
    timerDurIn.max = String(Number.parseInt(timerFreqSel.value, 10) - 1);
  };
  timerFreqSel.addEventListener("change", updateTimerDurationMax);
  updateTimerDurationMax();

  timerFreqWrap.append(timerFreqLab, timerFreqSel);

  // Sensor controls
  const sensorWrap = create("div");
  const sensorLab = create("label");
  sensorLab.textContent = t("Sensor");
  const sensorSel = create("select");
  sensorSel.classList.add("sensor-select");
  sensorSel.innerHTML = "";
  if (sensorDirectory.length === 0) {
    const opt = create("option");
    opt.value = "";
    opt.textContent = t("(no sensors)");
    opt.disabled = true;
    opt.selected = true;
    sensorSel.appendChild(opt);
  } else {
    for (const s of sensorDirectory) {
      const opt = create("option");
      opt.value = s.id;
      opt.textContent = (s.location && s.location !== "Unknown") ? `${s.id} @ ${s.location}` : s.id;
      sensorSel.appendChild(opt);
    }
    sensorSel.value = cond?.sensor || sensorDirectory[0]?.id || "";
  }
  if (cond?.sensor && !Array.from(sensorSel.options).some(option => option.value === cond.sensor)) {
    const opt = create("option");
    opt.value = cond.sensor;
    opt.textContent = t("{name} (unavailable)", { name: cond.sensor });
    sensorSel.appendChild(opt);
    sensorSel.value = cond.sensor;
  }
  sensorWrap.append(sensorLab, sensorSel);

  const metricWrap = create("div");
  const metricLab = create("label");
  metricLab.textContent = t("Metric");
  const metricSel = create("select");
  metricSel.classList.add("metric-select");
  metricWrap.append(metricLab, metricSel);

  function refreshMetricOptions(){
    const sensorId = sensorSel.value;
    const found = sensorDirectory.find(s => s.id === sensorId);
    metricSel.innerHTML = "";
    const metrics = [...(found?.metrics || [])];
    if (cond?.sensor === sensorId && cond?.metric && !metrics.includes(cond.metric)) metrics.push(cond.metric);
    if (metrics.length === 0) {
      const opt = create("option");
      opt.value = "";
      opt.textContent = t("(no metrics)");
      opt.disabled = true;
      opt.selected = true;
      metricSel.appendChild(opt);
      return;
    }
    for (const m of metrics) {
      const opt = create("option");
      opt.value = m;
      opt.textContent = t(m);
      metricSel.appendChild(opt);
    }
    if (cond?.metric && metrics.includes(cond.metric)) metricSel.value = cond.metric;
    updateInputUnits();
  }

  const opWrap = create("div");
  const opLab = create("label");
  opLab.textContent = t("Operator");
  const opSel = create("select");
  opSel.classList.add("op-select");
  opSel.innerHTML = `<option value=">">&gt;</option><option value=">=">&gt;=</option><option value="<">&lt;</option><option value="==">==</option><option value="!=">!=</option>`;
  opSel.value = cond?.op || ">";
  opWrap.append(opLab, opSel);

  const valueWrap = create("div");
  const valueLab = create("label");
  valueLab.textContent = t("Threshold");
  const valueIn = create("input");
  valueIn.type = "number";
  valueIn.disabled = !sensorUnitsReady;
  valueIn.step = "any";
  valueIn.inputMode = "decimal";
  valueIn.value = cond?.value ?? 0;
  valueWrap.append(valueLab, valueIn);

  const hystWrap = create("div");
  const hystLab = create("label");
  hystLab.textContent = t("Hysteresis");
  const hystIn = create("input");
  hystIn.type = "number";
  hystIn.disabled = !sensorUnitsReady;
  hystIn.step = "any";
  hystIn.inputMode = "decimal";
  hystIn.value = cond?.hyst ?? 0;
  hystWrap.append(hystLab, hystIn);
  let inputMetric = null;
  function updateInputUnits() {
    const metric = metricSel.value;
    if (inputMetric === metric) return;
    const initial = inputMetric === null && metric === cond?.metric;
    const meta = sensorDirectory.find(s => s.id === sensorSel.value)?.metricUnits?.[metric] || {};
    const unit = meta.unit || "";
    valueLab.textContent = t("Threshold ({unit})", { unit: unit || t("native units") });
    hystLab.textContent = t("Hysteresis ({unit})", { unit: unit ? "Δ " + unit : t("native units") });
    for (const [input, value, delta] of [[valueIn, initial ? cond.value : 0, false], [hystIn, initial ? (cond.hyst ?? 0) : 0, true]]) {
      const native = Number(value);
      input.value = String(Number((native * (meta.factor ?? 1) + (delta ? 0 : (meta.offset ?? 0))).toPrecision(12)));
      input.dataset.originalDisplay = input.value;
      input.dataset.nativeValue = String(native);
      input.dataset.inputUnit = unit;
    }
    inputMetric = metric;
  }
  metricSel.addEventListener("change", updateInputUnits);

  const rem = create("button","remove");
  rem.type = "button";
  rem.setAttribute("aria-label","Remove condition");
  rem.textContent = "×";
  rem.title = t("Remove condition");
  rem.onclick = () => {
    group.remove();
    updateAstralDependencyWarning(modal);
    refreshActionActorOptions(modal);
  };

  const orChip = create("div","or-chip");
  orChip.textContent = t("OR");

function renderAsTime() {
  group.innerHTML = "";

  // First row: Type + Start + End + Remove
  const row1 = create("div", "cond time");
  row1.append(typeWrap, startWrap, endWrap, rem);

  // Second row: Days (full width)
  const row2 = create("div", "cond time-days");
  row2.style.display = "block";
  row2.style.marginTop = "0.25rem";
  row2.append(dowWrap);

  group.append(row1, row2);
}

  function renderAsAstral() {
    group.innerHTML = "";

    const row = create("div", "cond astral");
    row.append(typeWrap, astralEventWrap, astralOffsetWrap, rem);

    const row2 = create("div", "cond astral-days");
    row2.style.display = "block";
    row2.style.marginTop = "0.25rem";
    row2.append(dowWrap);

    group.append(row, row2);
  }

  function renderAsTimer(){
    group.innerHTML = "";

    const row = create("div", "cond timer");
    row.append(typeWrap, timerDurWrap, timerFreqWrap, rem);
    group.appendChild(row);
  }

  const calendarKindWrap = create("div");
  const calendarKindLabel = create("label");
  calendarKindLabel.textContent = t("Calendar");
  const calendarKind = create("select", "calendar-kind");
  calendarKind.setAttribute("aria-label", t("Calendar event type"));
  setOptions(calendarKind, [
    ["date_time", "Date/Time"],
    ["bd_transitions", "BD Transitions"],
    ["lunar_events", "Lunar Events"],
    ["season", "Season"],
    ["date_range", "Stage Date Range"],
    ["datetime_range", "Stage Date/Time Range"],
  ]);
  calendarKind.value = ["lunar_events", "date_time", "season", "date_range", "datetime_range"].includes(cond?.calendar_kind) ? cond.calendar_kind : "bd_transitions";
  calendarKindWrap.append(calendarKindLabel, calendarKind);
  const calendarEventWrap = create("div");
  const calendarEventLabel = create("label");
  calendarEventLabel.textContent = t("Event");
  const calendarEvent = create("select", "calendar-event");
  calendarEvent.setAttribute("aria-label", t("Calendar event"));
  calendarEventWrap.append(calendarEventLabel, calendarEvent);
  const calendarDateWrap = create("div");
  const calendarDateLabel = create("label");
  calendarDateLabel.textContent = t("Date / Time ({zone})", { zone: t(cond?.calendar_timezone || calendarTimezone) });
  const calendarDate = create("input", "calendar-datetime");
  calendarDate.type = "datetime-local";
  calendarDate.step = "60";
  calendarDate.dataset.timezone = cond?.calendar_timezone || calendarTimezone;
  calendarDate.setAttribute("aria-label", t("Calendar date and time"));
  calendarDate.value = String(cond?.calendar_local || "");
  calendarDateWrap.append(calendarDateLabel, calendarDate);
  const calendarRangeWrap = create("div", "calendar-range");
  for (const [key, label] of [["start", "Stage start"], ["end", "Stage end (exclusive)"]]) {
    const wrapper = create("label");
    wrapper.textContent = t(label);
    const input = create("input", "calendar-range-" + key);
    input.type = "date";
    input.setAttribute("aria-label", t(label));
    input.value = String(cond?.["calendar_" + key] || "");
    input.dataset.timezone = cond?.calendar_timezone || calendarTimezone;
    wrapper.appendChild(input);
    calendarRangeWrap.appendChild(wrapper);
  }
  const calendarDatetimeRangeWrap = create("div", "calendar-range calendar-datetime-range");
  for (const [key, label] of [["start", "Stage start (UTC)"], ["end", "Stage end (UTC, optional)"]]) {
    const wrapper = create("label");
    wrapper.textContent = t(label);
    const input = create("input", "calendar-datetime-range-" + key);
    input.type = "datetime-local";
    input.step = "1";
    input.setAttribute("aria-label", t(label));
    if (cond?.calendar_kind === "datetime_range" && cond["calendar_" + key]) {
      const stored = cond["calendar_" + key];
      const instant = new Date(stored);
      if (Number.isFinite(instant.getTime())) {
        input.value = instant.toISOString().slice(0, 19);
        input.dataset.originalDisplay = input.value;
        input.dataset.originalInstant = stored;
      }
    }
    wrapper.appendChild(input);
    calendarDatetimeRangeWrap.appendChild(wrapper);
  }
  function fillCalendarEvents(preferred = "all") {
    const seasons = [["all", "All"], ["imbolc", "Imbolc"],
      ["spring_equinox", "Spring Equinox / Ostara"], ["spring_equilux", "Spring Equilux"],
      ["beltane", "Beltane"], ["summer_solstice", "Summer Solstice / Litha"],
      ["lughnasadh", "Lughnasadh / Lammas"], ["autumn_equilux", "Autumn Equilux"],
      ["autumn_equinox", "Autumn Equinox / Mabon"], ["samhain", "Samhain"],
      ["winter_solstice", "Winter Solstice / Yule"]];
    const choices = calendarKind.value === "season" ? seasons : calendarKind.value === "lunar_events"
      ? [["all", "All"], ["new_moon", "New Moon"], ["waxing_crescent", "Waxing Crescent"],
         ["first_quarter", "First Quarter"], ["waxing_gibbous", "Waxing Gibbous"],
         ["full_moon", "Full Moon"], ["waning_gibbous", "Waning Gibbous"],
         ["last_quarter", "Last Quarter"], ["waning_crescent", "Waning Crescent"]]
      : [["all", "All"], ["earth", "Earth/Root"], ["water", "Water/Leaf"],
         ["air", "Air/Flower"], ["fire", "Fire/Fruit"]];
    setOptions(calendarEvent, choices);
    calendarEvent.value = choices.some(([value]) => value === preferred) ? preferred : "all";
  }
  fillCalendarEvents(cond?.calendar_event || "all");
  calendarKind.addEventListener("change", () => {
    fillCalendarEvents();
    renderAsCalendar();
    updateAstralDependencyWarning(modal);
  });

  function renderAsCalendar(){
    group.innerHTML = "";
    const row = create("div", "cond calendar");
    const fields = {date_range: calendarRangeWrap, datetime_range: calendarDatetimeRangeWrap, date_time: calendarDateWrap};
    row.append(typeWrap, calendarKindWrap, fields[calendarKind.value] || calendarEventWrap, rem);
    group.appendChild(row);
  }

  function renderAsSevereWeather(){
    group.innerHTML = "";
    const row = create("div", "cond severe-weather");
    row.append(typeWrap, rem);
    group.appendChild(row);
  }

  const switchWrap = create("div");
  const switchLabel = create("label");
  switchLabel.textContent = t("Switch");
  const switchSelect = create("select", "switch-change-channel");
  switchSelect.setAttribute("aria-label", t("Switch"));
  setOptions(switchSelect, [["", "Select a switch"],
    ...getActionOptionEntries(modal).map(actor => [actor.value, actor.lab])]);
  if (cond?.switch_key && ![...switchSelect.options].some(option => option.value === cond.switch_key)) {
    switchSelect.append(new Option(cond.switch_key, cond.switch_key));
  }
  switchSelect.value = cond?.switch_key || "";
  switchWrap.append(switchLabel, switchSelect);

  const directionWrap = create("div");
  const directionLabel = create("label");
  directionLabel.textContent = t("When");
  const directionSelect = create("select", "switch-change-direction");
  directionSelect.setAttribute("aria-label", t("When"));
  setOptions(directionSelect, [["either", "Either change"], ["on", "Turns On"], ["off", "Turns Off"]]);
  directionSelect.value = cond?.direction || "either";
  directionWrap.append(directionLabel, directionSelect);

  function renderAsSwitchChange(){
    const row = create("div", "cond calendar");
    row.append(typeWrap, switchWrap, directionWrap, rem);
    group.replaceChildren(row);
  }

  const statusWrap = create("div");
  const statusLabel = create("label");
  statusLabel.textContent = t("System Status");
  const statusSelect = create("select", "system-status-kind");
  statusSelect.setAttribute("aria-label", t("System status metric"));
  setOptions(statusSelect, [
    ["disk_free", "Low disk space"],
    ["db_write_errors", "Database write errors"],
    ["sensor_offline", "Sensor offline"],
    ["mqtt_disconnected", "MQTT disconnected"],
  ]);
  statusSelect.value = cond?.status || "disk_free";
  statusWrap.append(statusLabel, statusSelect);
  const statusValueWrap = create("div");
  const statusValueLabel = create("label");
  const statusValue = create("input", "system-status-value");
  statusValue.type = "number";
  statusValueWrap.append(statusValueLabel, statusValue);
  const statusDeviceWrap = create("div", "system-status-device-row");
  const statusDeviceLabel = create("label");
  statusDeviceLabel.textContent = t("MQTT device");
  const statusDevice = create("select", "system-status-device");
  statusDevice.setAttribute("aria-label", t("System status device"));
  statusDevice.style.width = "100%";
  statusDeviceWrap.append(statusDeviceLabel, statusDevice);
  function configureSystemStatus(saved = false) {
    const kind = statusSelect.value;
    const isDisk = kind === "disk_free";
    const isWrite = kind === "db_write_errors";
    const defaultValue = isDisk ? 1 : isWrite ? 3 : kind === "sensor_offline" ? 60 : 15;
    statusValueLabel.textContent = t(isDisk ? "Free space below (GiB)" : isWrite ? "Consecutive failures" : "Offline longer than (minutes)");
    statusValue.setAttribute("aria-label", statusValueLabel.textContent);
    statusValue.min = isDisk ? "0.01" : "1";
    statusValue.max = isDisk ? "1048576" : isWrite ? "1000000" : "525600";
    statusValue.step = isDisk ? "0.01" : "1";
    statusValue.value = String(saved ? (isDisk ? cond?.threshold_gib : isWrite ? cond?.failures : cond?.duration_min) ?? defaultValue : defaultValue);
    statusDeviceWrap.hidden = isDisk || isWrite;
    const previous = saved && cond?.device_id ? `${cond.device_type || "sensor"}:${cond.device_id}` : statusDevice.value;
    const choices = systemStatusDevices.filter(device => kind !== "sensor_offline" || device.type === "sensor");
    const allValue = kind === "sensor_offline" ? "sensor:__all__" : "all:__all__";
    statusDevice.replaceChildren(new Option(t("All"), allValue), ...choices.map(device => new Option(`${device.label || device.id} (${device.type})`, `${device.type}:${device.id}`)));
    if (saved && previous && !Array.from(statusDevice.options).some(option => option.value === previous)) {
      statusDevice.add(new Option(t("{name} (unavailable)", { name: cond.device_id }), previous));
    }
    if (Array.from(statusDevice.options).some(option => option.value === previous)) statusDevice.value = previous;
  }
  configureSystemStatus(true);
  statusSelect.addEventListener("change", () => configureSystemStatus());
  function renderAsSystemStatus(){
    group.innerHTML = "";
    const row = create("div", "cond calendar system-status");
    row.append(typeWrap, statusWrap, statusValueWrap, rem);
    group.append(row, statusDeviceWrap);
  }

  function renderAsSensor(){
    group.innerHTML = "";
    const top = create("div", "cond sensor-top");
    top.append(typeWrap, sensorWrap);
    refreshMetricOptions();
    const bottom = create("div", "cond sensor-bottom");
    bottom.append(metricWrap, opWrap, valueWrap, hystWrap, rem);
    group.append(top, bottom);
  }

  function renderAsOr(){
    group.innerHTML = "";
    const row = create("div", "cond or");
    row.append(typeWrap, orChip, rem);
    group.appendChild(row);
  }

  if (initialType === "time")         renderAsTime();
  else if (initialType === "astral")  renderAsAstral();
  else if (initialType === "timer")   renderAsTimer();
  else if (initialType === "switch_change") renderAsSwitchChange();
  else if (initialType === "calendar") renderAsCalendar();
  else if (initialType === "severe_weather") renderAsSevereWeather();
  else if (initialType === "system_status") renderAsSystemStatus();
  else if (initialType === "or")      renderAsOr();
  else                                renderAsSensor();

  sensorSel.addEventListener("change", refreshMetricOptions);
  typeSel.addEventListener("change", () => {
    if (typeSel.value === "time")         renderAsTime();
    else if (typeSel.value === "astral")  renderAsAstral();
    else if (typeSel.value === "timer")   renderAsTimer();
    else if (typeSel.value === "switch_change") renderAsSwitchChange();
    else if (typeSel.value === "calendar") renderAsCalendar();
    else if (typeSel.value === "severe_weather") renderAsSevereWeather();
    else if (typeSel.value === "system_status") renderAsSystemStatus();
    else if (typeSel.value === "or")      renderAsOr();
    else                                  renderAsSensor();
    updateAstralDependencyWarning(modal);
    refreshActionActorOptions(modal);
  });

  container.appendChild(group);
  updateAstralDependencyWarning(modal);
}

// ----- Actions builder -----
const announcementTypes = [
  ["message", "Message"], ["trigger", "Trigger details"], ["sensor", "Sensor reading"],
  ["switch", "Switch state"], ["date_time", "Local date and time"], ["location", "Location"],
  ["sunrise", "Sunrise"], ["sunset", "Sunset"], ["daylight", "Daylight duration"], ["moon", "Moon phase"],
  ["biodynamic", "Biodynamic calendar"], ["lunar_event", "Next lunar event"], ["season", "Next seasonal event"],
  ["forecast_today", "Today's forecast"], ["forecast_hours", "Hourly forecast"],
  ["forecast_days", "Daily forecast"], ["weather_alerts", "Severe weather alerts"],
  ["system_status", "System status"],
];

function announcementEditor(modal, action) {
  const editor = create("fieldset", "announcement-editor");
  const legend = create("legend");
  legend.textContent = t("What to announce");
  const items = create("div");
  const add = create("button", "button neutral");
  add.type = "button";
  add.textContent = t("Add item");
  editor.append(legend, items, add);

  function button(text, label, callback) {
    const control = create("button");
    control.type = "button";
    control.textContent = text;
    control.title = t(label);
    control.setAttribute("aria-label", t(label));
    control.onclick = callback;
    return control;
  }

  function addItem(item = { type: "message" }) {
    if (items.children.length >= 16) return;
    const row = create("div", "announcement-item");
    const type = create("select", "announcement-type");
    type.setAttribute("aria-label", t("Announcement item type"));
    setOptions(type, announcementTypes);
    type.value = item.type;
    const fields = create("div", "announcement-item-fields");
    const controls = create("div", "announcement-item-controls");
    controls.append(
      button("↑", "Move announcement item up", () => {
        if (row.previousElementSibling) items.insertBefore(row, row.previousElementSibling);
      }),
      button("↓", "Move announcement item down", () => {
        if (row.nextElementSibling) items.insertBefore(row.nextElementSibling, row);
      }),
      button("×", "Remove announcement item", () => {
        row.remove();
        add.disabled = false;
      }),
    );
    row.append(type, fields, controls);
    items.append(row);
    add.disabled = items.children.length >= 16;

    function select(label, choices, saved) {
      const input = create("select");
      input.setAttribute("aria-label", t(label));
      setOptions(input, choices);
      if (saved) {
        if (![...input.options].some(option => option.value === saved)) input.append(new Option(saved, saved));
        input.value = saved;
      }
      fields.append(input);
      return input;
    }

    function sync(saved = {}) {
      fields.replaceChildren();
      const kind = type.value;
      row.readAnnouncement = () => ({ type: kind });
      if (kind === "message") {
        const input = create("textarea");
        input.setAttribute("aria-label", t("Message to speak"));
        input.placeholder = t("Message to speak");
        input.maxLength = 600;
        input.rows = 2;
        input.value = saved.text || "";
        fields.append(input);
        row.readAnnouncement = () => {
          if (!input.value.trim()) throw new Error(t("Enter a message to speak."));
          return { type: kind, text: input.value.trim().replace(/\s+/g, " ") };
        };
      } else if (kind === "sensor") {
        const sensor = select("Announcement sensor", [["", "Select a sensor"],
          ...sensorDirectory.map(({ id, label }) => [id, label])], saved.sensor);
        const metric = select("Announcement metric", [], "");
        function syncMetrics(initial) {
          const metrics = sensorDirectory.find(entry => entry.id === sensor.value)?.metrics || [];
          setOptions(metric, [["", "Select a metric"], ...metrics.map(name => [name, name])]);
          if (initial && !metrics.includes(initial)) metric.append(new Option(initial, initial));
          metric.value = initial || "";
        }
        sensor.onchange = () => syncMetrics("");
        syncMetrics(saved.metric);
        row.readAnnouncement = () => {
          if (!sensor.value || !metric.value) throw new Error(t("Select a sensor and metric to announce."));
          return { type: kind, sensor: sensor.value, metric: metric.value };
        };
      } else if (kind === "switch") {
        const input = select("Announcement switch", [["", "Select a switch"],
          ...getActionOptionEntries(modal).map(actor => [actor.value, actor.lab])], saved.switch_key);
        row.readAnnouncement = () => {
          if (!input.value) throw new Error(t("Select a switch channel to announce."));
          return { type: kind, switch_key: input.value };
        };
      } else if (kind === "forecast_hours" || kind === "forecast_days") {
        const max = kind === "forecast_hours" ? 24 : 6;
        const input = create("input");
        input.type = "number";
        input.min = "1";
        input.max = String(max);
        input.value = String(saved.count ?? (kind === "forecast_hours" ? 3 : 1));
        input.setAttribute("aria-label", t(kind === "forecast_hours" ? "Forecast hours" : "Forecast days"));
        fields.append(input);
        row.readAnnouncement = () => {
          if (!input.value || !input.checkValidity()) throw new Error(t("Choose a valid number of forecast periods."));
          return { type: kind, count: Number(input.value) };
        };
      } else if (kind === "system_status") {
        const status = select("Announcement system status", [
          ["disk_free", "Free disk space"], ["db_write_errors", "Database write status"],
          ["sensor_offline", "Sensor availability"], ["mqtt_disconnected", "MQTT liveness"],
        ], saved.status);
        const device = select("Announcement device", [], "");
        function syncDevices(initial) {
          const selectable = systemStatusDevices.filter(item => status.value !== "sensor_offline" || item.type === "sensor");
          setOptions(device, [["", "Select a device"], ...selectable.map(item => [
            item.type + ":" + item.id, item.label || item.id,
          ])]);
          if (initial && ![...device.options].some(option => option.value === initial)) device.append(new Option(initial, initial));
          device.value = initial;
          device.hidden = !["sensor_offline", "mqtt_disconnected"].includes(status.value);
        }
        status.onchange = () => syncDevices("");
        syncDevices(saved.device_id ? saved.device_type + ":" + saved.device_id : "");
        row.readAnnouncement = () => {
          const result = { type: kind, status: status.value };
          if (!device.hidden) {
            if (!device.value) throw new Error(t("Select a device to announce."));
            const separator = device.value.indexOf(":");
            result.device_type = device.value.slice(0, separator);
            result.device_id = device.value.slice(separator + 1);
          }
          return result;
        };
      }
    }
    type.onchange = () => sync();
    sync(item);
  }

  add.onclick = () => addItem();
  (action?.items?.length ? action.items : [{ type: "message" }]).forEach(addItem);
  editor.readAnnouncement = () => {
    if (!items.children.length) throw new Error(t("Add an item to announce."));
    return [...items.children].map(row => row.readAnnouncement());
  };
  return editor;
}

function addAction(modal, action) {
  const container = q(modal, "#actionsContainer");
  if (!container) return;

  const group = create("div", "action-group");

  const actorWrap = create("div");
  const actorLab = create("label");
  actorLab.textContent = t("Actors");
  const actorSel = create("select");
  actorSel.setAttribute("aria-label", t("Actors"));
  actorSel.classList.add("action-switch", "action-actor");
  actorWrap.append(actorLab, actorSel);

  const setWrap = create("div");
  const setLab = create("label");
  setLab.textContent = t("Set State");
  const setSel = create("select");
  setSel.setAttribute("aria-label", t("Set State"));
  setSel.classList.add("action-set");
  setOptions(setSel, [
    ["on", "On"],
    ["off", "Off"],
  ]);
  setSel.value = action?.set ? "on" : "off";
  setWrap.append(setLab, setSel);

  const revertWrap = create("div");
  const revertLab = create("label");
  revertLab.textContent = t("Restore Action");
  const revertSel = create("select");
  revertSel.setAttribute("aria-label", t("Restore Action"));
  revertSel.classList.add("action-revert");
  setOptions(revertSel, [
    ["previous_state", "To previous state"],
    ["do_nothing", "Leave at set state"],
  ]);
  const revertValue = (typeof action?.revert_action === "string" && action.revert_action.trim())
    ? action.revert_action.trim()
    : "previous_state";
  revertSel.value = revertValue === "do_nothing" ? "do_nothing" : "previous_state";
  revertWrap.append(revertLab, revertSel);

  const delayWrap = create("div");
  const delayLab = create("label");
  delayLab.textContent = t("Delay Action (secs)");
  const delayIn = create("input");
  delayIn.type = "number";
  delayIn.setAttribute("aria-label", t("Delay Action (secs)"));
  delayIn.min = "0";
  delayIn.max = "60";
  delayIn.step = "1";
  delayIn.classList.add("action-delay");
  delayIn.title = t("Wait this many seconds after the rule becomes true before applying the action.");
  const actionDelay = parseInt(String(action?.delay_s ?? "0"), 10);
  delayIn.value = String(Number.isFinite(actionDelay) ? Math.max(0, Math.min(60, actionDelay)) : 0);
  delayWrap.append(delayLab, delayIn);

  const toWrap = create("div");
  const toLab = create("label");
  toLab.textContent = t("To");
  const toIn = create("input");
  toIn.type = "email";
  toIn.classList.add("action-notify-to");
  toIn.placeholder = "recipient@example.com";
  toIn.value = String(action?.to || "").trim();
  toWrap.append(toLab, toIn);

  const rem = create("button", "remove");
  rem.type = "button";
  rem.setAttribute("aria-label", t("Remove action"));
  rem.textContent = "×";
  rem.title = t("Remove action");
  rem.onclick = () => {
    const groups = [...container.querySelectorAll(".action-group")];
    if (groups.length <= 1) {
      return;
    }
    group.remove();
  };

  const row = create("div", "action-row");
  row.append(actorWrap, setWrap, revertWrap, delayWrap, toWrap, rem);
  const announcement = announcementEditor(modal, action);
  group.append(row, announcement);
  container.appendChild(group);

  const preferredActor = ["notify", "none", "announce"].includes(action?.type)
    ? action.type : String(action?.switch_key || "").trim();
  fillActionSwitchOptions(actorSel, modal, preferredActor);
  const syncActorFields = () => {
    const isNotify = actorSel.value === "notify";
    const isNone = actorSel.value === "none";
    row.classList.toggle("notify-action", isNotify);
    const isAnnounce = actorSel.value === "announce";
    row.classList.toggle("none-action", isNone || isAnnounce);
    setWrap.hidden = isNotify || isNone || isAnnounce;
    revertWrap.hidden = isNotify || isNone || isAnnounce;
    delayWrap.hidden = isNotify || isNone || isAnnounce;
    toWrap.hidden = !isNotify;
    announcement.hidden = !isAnnounce;
  };
  actorSel.addEventListener("change", syncActorFields);
  syncActorFields();
}

// ----- Form helpers -----
function loadSelectedIntoForm(rootLike, draft){
  const modal = getModalRoot(rootLike);
  if (!modal) { console.warn("[AdvancedAutomation] modal root missing in loadSelectedIntoForm"); return; }

  const a = automations.find(x => x.id === selectedId);
  const auto = draft || a || {
    name: "", enabled:false, conditions: [], actions: []
  };

  const nameEl   = modal.querySelector("#autoName");
  const enEl     = modal.querySelector("#autoEnabled");
  const box      = modal.querySelector("#conditionsContainer");
  const actionsBox = modal.querySelector("#actionsContainer");

  if (!nameEl || !enEl || !box || !actionsBox) {
    console.warn("[AdvancedAutomation] form elements missing; skipping loadSelectedIntoForm");
    return;
  }

  nameEl.value      = auto.name || "";
  enEl.value        = auto.enabled === false ? "false" : "true";
  const duplicateBtn = q(modal, "#btnDuplicateAutomation");
  if (duplicateBtn) duplicateBtn.hidden = !a;
  const removeBtn = q(modal, "#btnRemove");
  if (removeBtn) removeBtn.disabled = !a;
  const statusEl = q(modal, "#automationSaveStatus");
  if (statusEl) statusEl.textContent = "";

  box.innerHTML = "";
  if ((auto.conditions||[]).length === 0) addCondition(modal,{type:"sensor"});
  else auto.conditions.forEach(c => addCondition(modal,c));

  actionsBox.innerHTML = "";
  const normalizedActions = Array.isArray(auto.actions) ? auto.actions : (auto.actions ? [auto.actions] : []);
  if (!normalizedActions.length) addAction(modal, {});
  else normalizedActions.forEach(a => addAction(modal, a));

  updateAstralDependencyWarning(modal);
}

function serializeForm(modal){
  const name = q(modal,"#autoName").value.trim();
  const enabled = q(modal,"#autoEnabled").value !== "false";

  const groups = [...modal.querySelectorAll("#conditionsContainer .cond-group")];
  const conditions = groups.map(group => {
    const typeVal = group.querySelector("select")?.value || "sensor";

    if (typeVal === "time"){
      const start = readAutomationTimePicker(group, "start-time");
      const end   = readAutomationTimePicker(group, "end-time");

      const dayChecks = group.querySelectorAll(".time-days input.dow-checkbox");
      const days = Array.from(dayChecks)
        .filter(cb => cb.checked)
        .map(cb => parseInt(cb.dataset.day || "0", 10))
        .filter(n => Number.isFinite(n) && n >= 0 && n <= 6);

      return { type:"time", start, end, days };
    } else if (typeVal === "astral") {
      const eventSel = group.querySelector(".astral select.astral-event");
      const offsetIn = group.querySelector(".astral input.astral-offset");
      const eventRaw = String(eventSel?.value || "sunrise").trim().toLowerCase();
      const event = ["sunrise_to_sunset", "sunset_to_sunrise", "sunrise", "sunset"].includes(eventRaw)
        ? eventRaw
        : "sunrise";

      let offsetMin = parseInt(offsetIn?.value || "0", 10);
      if (!Number.isFinite(offsetMin)) offsetMin = 0;
      offsetMin = Math.max(-120, Math.min(120, offsetMin));

      const dayChecks = group.querySelectorAll(".dow-checkbox");
      const days = Array.from(dayChecks)
        .filter(cb => cb.checked)
        .map(cb => parseInt(cb.dataset.day || "0", 10))
        .filter(n => Number.isFinite(n) && n >= 0 && n <= 6);

      return { type:"astral", astral_event: event, offset_min: offsetMin, days };
    } else if (typeVal === "timer") {
      const durInput = group.querySelector(".timer-duration");
      const freqSel  = group.querySelector(".timer-frequency");

      let duration = parseInt(durInput?.value || "1", 10);
      if (!Number.isFinite(duration) || duration < 1) duration = 1;

      let periodMin = parseInt(freqSel?.value || "60", 10);
      if (!Number.isFinite(periodMin) || periodMin <= 0) periodMin = 60;
      if (duration >= periodMin) {
        throw new Error(t("Timer duration must be less than Every ({count} minutes).", { count: localeNumber(periodMin) }));
      }

      const condition = { type:"timer", duration_min: duration, period_min: periodMin };
      if (periodMin >= 60 && periodMin % 60 === 0) {
        condition.freq_hours = periodMin / 60;
      }
      return condition;
    } else if (typeVal === "switch_change") {
      const switchKey = group.querySelector(".switch-change-channel").value;
      if (!switchKey) throw new Error(t("Select a switch channel for Switch state changes."));
      return {type: "switch_change", switch_key: switchKey,
        direction: group.querySelector(".switch-change-direction").value};
    } else if (typeVal === "severe_weather") {
      return { type:"severe_weather" };
    } else if (typeVal === "system_status") {
      const status = group.querySelector(".system-status-kind").value;
      const input = group.querySelector(".system-status-value");
      if (!input.value || !input.checkValidity()) throw new Error("Enter a valid System Status threshold.");
      const value = Number(input.value);
      if (status === "disk_free") return {type: "system_status", status, threshold_gib: value};
      if (status === "db_write_errors") return {type: "system_status", status, failures: value};
      const device = group.querySelector(".system-status-device").value;
      if (!device) throw new Error("Select a MQTT device for System Status.");
      const [device_type, device_id] = device.split(":");
      return {type: "system_status", status, device_type, device_id, duration_min: value};
    } else if (typeVal === "calendar") {
      const kind = group.querySelector(".calendar-kind").value;
      if (kind === "date_range") {
        const start = group.querySelector(".calendar-range-start");
        const end = group.querySelector(".calendar-range-end");
        if (!start.value || !end.value || start.value >= end.value) throw new Error("Set an ordered stage date range.");
        return {type: "calendar", calendar_kind: kind, calendar_start: start.value,
          calendar_end: end.value, calendar_timezone: start.dataset.timezone || calendarTimezone};
      }
      if (kind === "datetime_range") {
        const start = group.querySelector(".calendar-datetime-range-start");
        const end = group.querySelector(".calendar-datetime-range-end");
        const instant = input => input.value === input.dataset.originalDisplay
          ? input.dataset.originalInstant
          : input.value ? input.value + "Z" : "";
        const first = instant(start);
        const last = instant(end);
        if (!first || (last && Date.parse(first) >= Date.parse(last))) throw new Error("Set a stage start and a later end time, or leave the end blank.");
        return {type: "calendar", calendar_kind: kind, calendar_start: first, calendar_end: last};
      }
      if (kind === "date_time") {
        const input = group.querySelector(".calendar-datetime");
        if (!input?.value || !input.checkValidity()) throw new Error("Select a valid Calendar date and time.");
        const condition = {type: "calendar", calendar_kind: kind, calendar_local: input.value, executor_switch_id: currentSwitchId};
        const tz = String(input.dataset.timezone || "");
        if (tz && tz !== "hub timezone") condition.calendar_timezone = tz;
        return condition;
      }
      return { type:"calendar", calendar_kind: kind,
        calendar_event: group.querySelector(".calendar-event").value, executor_switch_id: currentSwitchId };
    } else if (typeVal === "or"){
      return { type:"or" };
    } else {
      if (!sensorUnitsReady) throw new Error("Wait for sensor units to load before saving.");
      const sensor = group.querySelector(".sensor-top select.sensor-select")?.value || "";
      const metric = group.querySelector(".sensor-bottom select.metric-select")?.value || "";
      const op     = group.querySelector(".sensor-bottom select.op-select")?.value || ">";
      const nums   = [...group.querySelectorAll(".sensor-bottom input[type='number']")];
      const result = { type:"sensor", sensor, metric, op };
      for (const [index, field] of [[0, "value"], [1, "hyst"]]) {
        const input = nums[index];
        const value = Number(input?.value);
        if (!input || input.value.trim() === "" || !Number.isFinite(value) || (field === "hyst" && value < 0)) throw new Error("Enter a finite threshold and non-negative hysteresis.");
        if (input.value === input.dataset.originalDisplay) {
          result[field] = Number(input.dataset.nativeValue);
        } else {
          result[field] = value;
          if (input.dataset.inputUnit) result[field + "_unit"] = input.dataset.inputUnit;
        }
      }
      return result;
    }
  });

  const actionGroups = [...modal.querySelectorAll("#actionsContainer .action-group")];
  const actions = actionGroups.map(group => {
    const switchKey = String(group.querySelector(".action-actor")?.value || "").trim();
    if (switchKey === "notify") {
      return {
        type: "notify",
        to: String(group.querySelector(".action-notify-to")?.value || "").trim(),
        executor_switch_id: currentSwitchId,
      };
    }
    if (switchKey === "announce") {
      return { type: "announce", items: group.querySelector(".announcement-editor").readAnnouncement() };
    }
    if (switchKey === "none") {
      return {
        type: "none",
        executor_switch_id: currentSwitchId,
      };
    }
    const set = group.querySelector(".action-set")?.value === "on";
    const revertAction = group.querySelector(".action-revert")?.value === "do_nothing"
      ? "do_nothing"
      : "previous_state";
    const delayRaw = parseInt(group.querySelector(".action-delay")?.value || "0", 10);
    const delay_s = Number.isFinite(delayRaw) ? Math.max(0, Math.min(60, delayRaw)) : 0;
    return { type: "switch", switch_key: switchKey, set, revert_action: revertAction, delay_s };
  }).filter(a => {
    if (a.type === "notify") return !!a.to;
    if (a.type === "none" || a.type === "announce") return true;
    return !!a.switch_key;
  });

  if (!actions.length) {
    const fallback = q(modal, "#actionsContainer .action-actor");
    const fallbackKey = String(fallback?.value || "").trim();
    if (fallbackKey === "notify") {
      throw new Error("A To email address is required for the Notify actor.");
    }
    if (fallbackKey) {
      actions.push({ switch_key: fallbackKey, set: true, revert_action: "previous_state", delay_s: 0 });
    }
  }

  if (conditions.some(condition => condition.type === "switch_change")
      && (conditions.length !== 1 || !actions.length || actions.some(action => action.type !== "announce"))) {
    throw new Error(t("Use Switch state changes as the only condition, with Announce actions."));
  }

  return {
    id: selectedId || `auto-${crypto.randomUUID?.() || Math.random().toString(36).slice(2)}`,
    name, enabled, conditions,
    actions
  };
}

// ----- Data loaders -----
async function loadSensors(){
  const entries = await fetchSensorDirectory();
  sensorDirectory = await Promise.all((entries || []).map(async item => {
    const id = String(item?.id || "").trim();
    const location = String(item?.location || "").trim();
    const label = String(item?.label || location || id).trim() || id;
    const metricUnits = await fetchSensorMetrics(id);
    return { id, label, location, metrics: Object.keys(metricUnits), metricUnits };
  }));
}

async function loadSwitchInfoInto(rootLike) {
  const modal = getModalRoot(rootLike);
  if (!modal) { console.warn("[AdvancedAutomation] modal root missing in loadSwitchInfoInto"); return; }

  const context = await fetchAutomationContext().catch(err => {
      console.warn("[AdvancedAutomation] automation context failed:", err);
      return { actors: [], email_enabled: false, executor_switch_id: "" };
    });
  systemStatusDevices = Array.isArray(context.system_status_devices) ? context.system_status_devices : [];
  if (modal.querySelector("[data-automation-scope='system']")) {
    actorDirectory = Array.isArray(context.actors) ? context.actors : [];
    emailActorEnabled = !!context.email_enabled;
    calendarTimezone = String(context.calendar_timezone || "hub timezone");
    currentSwitchId = String(context.executor_switch_id || "").trim();
    if (!currentSwitchId && actorDirectory.length) {
      currentSwitchId = String(actorDirectory[0]?.switch_id || "").trim();
    }
    const info = currentSwitchId
      ? await fetchSwitchInfo().catch(() => ({}))
      : {};
    astralStatus = info.astral_status || { ok: false, message: "" };
    modal.querySelectorAll("#actionsContainer .action-actor").forEach(sel => {
      fillActionSwitchOptions(sel, modal, sel.value);
    });
    updateAstralDependencyWarning(modal);
    return;
  }

  actorDirectory = [];
  emailActorEnabled = false;
  const info = await fetchSwitchInfo().catch(err => {
    console.warn("[AdvancedAutomation] fetchSwitchInfo failed:", err);
    return { labels:{}, channels:1 };
  });

  switchLabels = info.labels || {};
  switchChannelIds = info.channel_ids || {};
  switchChannels = info.channels || 1;
  astralStatus = info.astral_status || { ok: false, message: "" };

  if (!Object.keys(switchLabels).length) {
    const fromForm = {};
    const fields = modal.querySelectorAll("input[name^='SWITCH_'][name$='_LABEL'], input[id^='SWITCH_'][id$='_LABEL']");
    for (const el of fields) {
      const key = (el.name || el.id || "").toUpperCase();
      const m = key.match(/^SWITCH_(\d+)_LABEL$/);
      if (!m) continue;
      const idx = Number.parseInt(m[1], 10);
      const text = String(el.value || "").trim();
      if (Number.isFinite(idx) && idx > 0 && text) fromForm[idx] = text;
    }
    if (Object.keys(fromForm).length) {
      switchLabels = fromForm;
      switchChannelIds = {};
      switchChannels = Math.max(switchChannels || 1, ...Object.keys(fromForm).map(n => Number.parseInt(n, 10)));
    }
  }

  const actionSelectors = [...modal.querySelectorAll("#actionsContainer .action-switch")];
  updateAstralDependencyWarning(modal);
  if (!actionSelectors.length) return;
  actionSelectors.forEach(sel => fillActionSwitchOptions(sel, modal, sel.value));
}

async function loadAutomationsListInto(rootLike, opts = {}) {
  const modal = getModalRoot(rootLike);
  if (!modal) { console.warn("[AdvancedAutomation] modal root missing in loadAutomationsListInto"); return; }
  const prevSelectedId = selectedId;

  const data = await fetchAdvancedAutomations().catch(err => {
    if (opts.throwOnError) throw err;
    console.warn("[AdvancedAutomation] fetchAdvancedAutomations failed:", err);
    return {items: []};
  });
  automationGroups = Array.isArray(data.groups) && data.groups.length
    ? [...new Set(data.groups.filter(group => typeof group === "string" && group.trim()))]
    : ["Indoor", "Outdoor", "Greenhouse", "Other"];

  automations = (data.items || []).map(it => {
    let parsed = {};
    try { parsed = JSON.parse(it.script_json || "{}"); } catch {}
    const parsedActions = Array.isArray(parsed.actions) ? parsed.actions : (parsed.actions ? [parsed.actions] : []);
    return {
      id: it.rule_id,
      name: parsed.name || it.rule_id,
      enabled: !!it.enabled,
      legacy: !!it.legacy,
      group: automationGroups.includes(it.group) ? it.group : "Other",
      position: Number.isSafeInteger(it.position) && it.position >= 0 ? it.position : Number.MAX_SAFE_INTEGER,
      conditions: parsed.conditions || [],
      actions: parsedActions.map(action => ({
        ...action,
        revert_action: (typeof action?.revert_action === "string" && action.revert_action.trim())
          ? action.revert_action.trim()
          : "do_nothing"
      }))
    };
  });

  if (opts.preserveSelection && prevSelectedId && automations.some(a => a.id === prevSelectedId)) {
    selectedId = prevSelectedId;
  } else {
    selectedId = null;
  }

  window.dispatchEvent(new Event('sensorius:announcements-changed'));
  if (opts.ruleId && automations.some(a => a.id === opts.ruleId)) {
    openSavedAutomation(modal, opts.ruleId);
    return;
  }
  renderList(modal);

  if (opts.ruleId) {
    setAutomationView(modal, "chooser");
    modal.querySelector("#automationArrangeStatus").textContent = t("The selected automation could not be loaded.");
    return;
  }

  if (!automations.length && !opts.keepChooser) {
    loadSelectedIntoForm(modal);
    setAutomationView(modal, "editor");
    return;
  }

  if (opts.openEditor && selectedId) {
    loadSelectedIntoForm(modal);
    setAutomationView(modal, "editor");
    return;
  }

  setAutomationView(modal, "chooser");
}

window.refreshAdvancedAutomationModal = async function(rootLike, ruleId) {
  const modal = getModalRoot(rootLike);
  if (!modal) return false;
  await loadSwitchInfoInto(modal);
  await loadAutomationsListInto(modal, {ruleId});
  return true;
};

// ----- Public save/delete wired to backend -----
async function saveCurrent(modal){
  const saveBtn = modal ? modal.querySelector("#btnSetAutomation") : null;
  const statusEl = modal ? modal.querySelector("#automationSaveStatus") : null;
  if (saveBtn) {
    if (!saveBtn.dataset.baseLabel) saveBtn.dataset.baseLabel = saveBtn.textContent || "Save";
    saveBtn.disabled = true;
    saveBtn.textContent = t("Saving...");
  }
  if (statusEl) statusEl.textContent = t("Saving...");
  const doc = serializeForm(modal);
  const payload = {
    switch_id: currentSwitchId,
    rule_id: doc.id,
    enabled: doc.enabled ? "true" : "false",
    script_json: JSON.stringify({
      name: doc.name,
      enabled: doc.enabled,
      conditions: doc.conditions,
      actions: doc.actions
    })
  };
  const res = await fetch("/submit-advanced-trigger", {
    method: "POST",
    headers: {"Content-Type":"application/json"},
    body: JSON.stringify(payload)
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(String(body.error || body.message || "Save failed"));
  }
  const saved = await res.json().catch(() => ({}));
  const savedRuleId = String(saved?.rule_id || doc.id || "").trim() || doc.id;
  // Reload canonical values before rendering; submitted values may use display units.
  selectedId = savedRuleId;
  await loadAutomationsListInto(modal, { preserveSelection: true, openEditor: true });
  if (typeof window.refreshAndApplySwitchStatus === "function") {
    window.setTimeout(() => window.refreshAndApplySwitchStatus().catch?.(() => {}), 0);
  }
  if (typeof window.scheduleSwitchStatusRefreshes === "function") {
    window.scheduleSwitchStatusRefreshes([1500, 6000, 12000]);
  }
  if (statusEl) statusEl.textContent = t("Saved.");
  if (typeof window.showToast === "function") window.showToast(t("Automation saved"), "ok");
  if (saveBtn) {
    saveBtn.disabled = false;
    saveBtn.textContent = saveBtn.dataset.baseLabel || "Save";
  }
}

async function deleteSelected(modal){
  const selected = automations.find(item => item.id === selectedId);
  if (!selected) return;
  const displayName = String(selected?.name || selectedId).trim();
  if (!window.confirm(t("Delete automation “{name}”?", { name: displayName }))) return;
  await deleteAutomation(selectedId);
  selectedId = null;
  await loadAutomationsListInto(modal);
}

// ----- Expose one init entry point -----
window.initAdvancedAutomationModal = async function (modalEl, ruleId) {
  try {
    if (!modalEl) { console.error("initAdvancedAutomationModal: missing modalEl"); return false; }

    // Prefer backdrop as the wider scope; get the inner modal root early
    const scope = modalEl.closest(".modal-backdrop") || modalEl;
    const modalRoot = getModalRoot(modalEl) || modalEl;

    // Switch id from either element
    currentSwitchId =
      modalEl.dataset?.switchId ||
      scope.dataset?.switchId ||
      "";
    sensorDirectory = [];
    systemStatusDevices = [];
    sensorUnitsReady = false;
    const editorWrap = modalRoot.querySelector("#automationEditorWrap");
    if (editorWrap) editorWrap.inert = true;
    const isSystemEditor = !!modalRoot.querySelector("[data-automation-scope='system']");
    if (!currentSwitchId && !isSystemEditor) {
      console.error("initAdvancedAutomationModal: missing data-switch-id");
      return false;
    }

    // Ensure DOM is attached and subtree exists before queries
    await Promise.resolve();
    await new Promise(r => requestAnimationFrame(r));

    // Wait (non-throwing) for the critical elements inside the modal
    const elList   = await waitForSelector(modalRoot, "#automationList",       2000);
    const elActs   = await waitForSelector(modalRoot, "#actionsContainer",     2000);
    const elName   = await waitForSelector(modalRoot, "#autoName",             2000);
    const elConds  = await waitForSelector(modalRoot, "#conditionsContainer",  2000);

    // If essentials are missing, surface but don't throw
    if (!elList || !elActs || !elName || !elConds) {
      console.warn("[AdvancedAutomation] essential nodes missing; modal will still open but UI may be incomplete", {
        hasList: !!elList, hasActions: !!elActs, hasName: !!elName, hasConds: !!elConds
      });
    }

    // ---- wire buttons (use modalRoot; fall back to scope) ----
    const rootForQuery = modalRoot || scope;
    const btnNew  = rootForQuery.querySelector("#btnNewAutomation");
    const btnNewFromList = rootForQuery.querySelector("#btnNewFromList");
    const btnAdd  = rootForQuery.querySelector("#btnAddCondition");
    const btnAddAction = rootForQuery.querySelector("#btnAddAction");
    const btnSave = rootForQuery.querySelector("#btnSetAutomation");
    const btnDel  = rootForQuery.querySelector("#btnRemove");
    const btnSavedAutomations = rootForQuery.querySelector("#btnSavedAutomations");

    const startNewAutomation = (draft) => {
      selectedId = `auto-${(crypto.randomUUID?.() || Math.random().toString(36).slice(2))}`;
      renderList(modalRoot);
      loadSelectedIntoForm(modalRoot, draft);
      setAutomationView(modalRoot, "editor");
    };

    if (btnNew) btnNew.onclick = () => startNewAutomation();
    if (btnNewFromList) btnNewFromList.onclick = () => startNewAutomation();
    const btnLibrary = rootForQuery.querySelector("#btnAutomationLibrary");
    if (btnLibrary) btnLibrary.onclick = async () => {
      btnLibrary.disabled = true;
      try {
        const url = new URL("./automation_library.js", import.meta.url);
        url.search = new URL(import.meta.url).search;
        const library = await import(url.href);
        await library.openAutomationLibrary(modalRoot, async () => {
          await loadAutomationsListInto(modalRoot, {keepChooser: true, throwOnError: true});
        });
      } catch (error) {
        const status = modalRoot.querySelector("#automationArrangeStatus");
        if (status) status.textContent = error.message || "Unable to open the automation library.";
      } finally {
        btnLibrary.disabled = false;
      }
    };
    for (const [id, operation] of [["btnExportAutomations", "export"], ["btnImportAutomations", "import"]]) {
      const button = rootForQuery.querySelector(`#${id}`);
      if (button) button.onclick = async () => {
        try {
          const url = new URL("./automation_transfer.js", import.meta.url);
          url.search = new URL(import.meta.url).search;
          const transfer = await import(url.href);
          await transfer.runAutomationTransfer(modalRoot, operation, async () => {
            await loadAutomationsListInto(modalRoot, {keepChooser: true, throwOnError: true});
          });
          updateGroupSelection(modalRoot);
        } catch (error) {
          const status = modalRoot.querySelector("#automationArrangeStatus");
          if (status) status.textContent = error.message || "Unable to open automation file tools.";
        }
      };
    }
    selectedGroup = null;
    const btnAddGroup = rootForQuery.querySelector("#btnAddAutomationGroup");
    const btnRemoveGroup = rootForQuery.querySelector("#btnRemoveAutomationGroup");
    if (btnAddGroup) btnAddGroup.onclick = () => {
      const name = window.prompt(t("Group name:"));
      if (name !== null) changeAutomationGroup(modalRoot, name.trim(), "Add");
    };
    if (btnRemoveGroup) btnRemoveGroup.onclick = () => {
      if (!automationGroups.includes(selectedGroup) || automationGroups.length <= 1) return;
      if (automations.some(item => item.group === selectedGroup)) return;
      if (window.confirm(t("Remove empty group “{name}”?", { name: selectedGroup }))) {
        changeAutomationGroup(modalRoot, selectedGroup, "Remove");
      }
    };
    const btnDuplicate = rootForQuery.querySelector("#btnDuplicateAutomation");
    if (btnDuplicate) btnDuplicate.onclick = () => {
      const saved = automations.find(item => item.id === selectedId);
      if (!saved) return;
      startNewAutomation({ name: "", enabled: false, conditions: saved.conditions, actions: saved.actions });
      elName?.focus();
    };
    if (btnAdd)  btnAdd.onclick  = () => addCondition(modalRoot, { type:"sensor" });
    if (btnAddAction) btnAddAction.onclick = () => addAction(modalRoot, {});
    if (btnSave) btnSave.onclick = async () => {
      if (btnDuplicate) btnDuplicate.disabled = true;
      try {
        await saveCurrent(modalRoot);
      } catch (e) {
        const statusEl = modalRoot.querySelector("#automationSaveStatus");
        const msg = e && e.message ? e.message : "Save failed";
        if (statusEl) statusEl.textContent = msg;
        if (typeof window.showToast === "function") window.showToast(msg, "error");
        btnSave.disabled = false;
        btnSave.textContent = btnSave.dataset.baseLabel || "Save";
      } finally {
        if (btnDuplicate) btnDuplicate.disabled = false;
      }
    };
    if (btnDel)  btnDel.onclick  = () => deleteSelected(modalRoot);
    if (btnSavedAutomations) btnSavedAutomations.onclick = () => setAutomationView(modalRoot, "chooser");

    // ---- load the critical UI path first (fast): switch info + saved automations ----
    await loadSwitchInfoInto(modalRoot);
    if (!currentSwitchId) {
      const statusEl = modalRoot.querySelector("#automationSaveStatus");
      if (statusEl) statusEl.textContent = t("Add a switch before creating automations.");
    }
    await loadAutomationsListInto(modalRoot, {ruleId});

    // ---- load sensors in background so slow sensor endpoints don't block the list ----
    const unitsStatus = modalRoot.querySelector("#automationSaveStatus");
    if (unitsStatus) unitsStatus.textContent = t("Loading sensor units…");
    Promise.resolve()
      .then(() => loadSensors())
      .then(() => {
        sensorUnitsReady = true;
        if (unitsStatus) unitsStatus.textContent = "";
        // If editor is visible, refresh the form so sensor/metric selectors get populated.
        const chooser = q(modalRoot, "#automationChooser");
        const editorVisible = !!editorWrap && !editorWrap.hidden;
        if (editorVisible) {
          loadSelectedIntoForm(modalRoot);
        }
      })
      .catch(e => {
        console.warn("[AdvancedAutomation] loadSensors failed:", e);
        if (unitsStatus) unitsStatus.textContent = t("Could not load sensor units. Close and reopen settings to retry.");
      })
      .finally(() => {
        if (editorWrap) editorWrap.inert = false;
      });

    // ---- finally show (parent sets display:none initially) ----
    const backdrop = modalRoot.closest?.(".modal-backdrop") || scope.closest?.(".modal-backdrop") || scope;
    backdrop.style.display = "flex";

    return true;
  } catch (err) {
    console.error("initAdvancedAutomationModal failed:", err);
    return false; // never throw to caller
  }
};
