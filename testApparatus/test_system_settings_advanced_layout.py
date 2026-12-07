"""Cover the System Settings Advanced pane layout.

Template assertions protect control grouping and navigation order without
requiring an interactive browser session.
"""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_advanced_pane_has_three_collapsible_three_column_sections():
    template = (ROOT / "ui_templates" / "modals" / "system_settings.html").read_text(encoding="utf-8")

    assert template.count('<details class="advanced-section"') == 3
    for section_id, heading in (
        ("adv-section-startup", "Start-up"),
        ("adv-section-database", "Database"),
        ("adv-section-debug", "Debug"),
    ):
        assert f'id="{section_id}" data-runtime-section=' in template
        assert f"<summary>{heading}</summary>" in template
    assert '<details class="advanced-section" id="adv-section-startup" open>' not in template
    assert "grid-template-columns: repeat(3, minmax(220px, 1fr));" in template
    assert "#setupPiModal .advanced-section-grid {" in template


def test_advanced_sections_contain_requested_controls_and_conditional_log_path():
    template = (ROOT / "ui_templates" / "modals" / "system_settings.html").read_text(encoding="utf-8")

    for label in (
        "Auto Start on login",
        "Auto-start scope",
        "Maximum Days of Data (30-365)",
        "Auto-archive",
        "Weekly Archive Destination",
        "Local only",
        "Synced folder",
        "Choose Folder",
        "Test SFTP",
        "Renew Database",
        "Sensorius_File_Log",
        "Log Level",
        "Modules to Debug",
    ):
        assert label in template
    assert 'class="adv-log-path" id="adv-log-path" hidden' in template
    assert 'id="adv-log-path-value"' in template
    assert 'if (pathEl) pathEl.hidden = !enabled;' in template
    assert 'if (ev?.target?.id === "adv-file-log")' in template


def test_collapsible_sections_own_save_actions_without_redundant_dashboard_footers():
    template = (ROOT / "ui_templates" / "modals" / "system_settings.html").read_text(encoding="utf-8")

    advanced = template[template.index('<div class="settings-pane" id="pane-advanced"'):]
    assert advanced.count('class="button blue btn-advanced-save">Save</button>') == 3
    assert 'class="button black btn-back-system">Dashboard</button>' not in advanced
    assert 'class="pane-footer pane-global-footer"' not in advanced
    assert 'classList.contains("btn-advanced-save")' in template

    integrations = template[template.index('<div class="settings-pane" id="pane-integrations"'):template.index('<div class="settings-pane" id="pane-locations"')]
    assert integrations.count('class="pane-footer section-action-footer"') == 3
    assert 'class="button black btn-back-system">Dashboard</button>' not in integrations
    assert 'class="pane-footer pane-global-footer"' not in integrations


def test_automation_editor_actions_are_outside_the_scrollable_form():
    template = (ROOT / "ui_templates" / "modals" / "system_settings.html").read_text(encoding="utf-8")
    editor = template[
        template.index('<div id="automationEditorWrap" hidden>'):
        template.index('<div class="settings-pane" id="pane-integrations"')
    ]

    form_end = editor.index("</form>")
    footer_start = editor.index('<div class="pane-footer pane-footer-actions-right">')
    assert form_end < footer_start
    for button_id in ("btnSavedAutomations", "btnNewAutomation", "btnRemove"):
        assert editor.index(f'id="{button_id}"') > form_end


def test_expandable_sections_use_requested_display_order():
    template = (ROOT / "ui_templates" / "modals" / "system_settings.html").read_text(encoding="utf-8")
    system_pane = template[
        template.index('<div class="settings-pane" id="pane-system">'):
        template.index('<div class="settings-pane" id="pane-automations"')
    ]
    expected_sections = (
        'data-runtime-section="system-astral"',
        'data-runtime-section="system-display"',
        'data-runtime-section="system-general"',
        'data-runtime-section="system-wifi"',
        'data-runtime-section="system-notifications"',
        'data-runtime-section="system-weather-forecast"',
    )

    assert all(section in system_pane for section in expected_sections)
    assert [system_pane.index(section) for section in expected_sections] == sorted(
        system_pane.index(section) for section in expected_sections
    )
    for pane_start, pane_end, expected_order in (
        ('id="pane-add"', 'id="pane-device-management"', ('id="add-nodus-section"', 'id="add-ecowitt-section"', 'id="add-acurite-section"')),
        ('id="pane-device-management"', 'id="pane-advanced"', ('device-update', 'device-halt', 'device-remove')),
        ('id="pane-integrations"', 'id="pane-locations"', ('integrations-farmos', 'integrations-home-assistant', 'integrations-weewx')),
        ('id="pane-advanced"', '<script>', ('id="adv-section-database"', 'id="adv-section-debug"', 'id="adv-section-startup"')),
    ):
        pane = template[template.index(pane_start):template.index(pane_end, template.index(pane_start))]
        assert [pane.index(section) for section in expected_order] == sorted(
            pane.index(section) for section in expected_order
        )
    assert "integrations-weather-forecast" not in template


def test_sensor_and_switch_footers_match_system_footer_spacing_and_divider():
    app_css = (ROOT / "ui_static" / "css" / "app.css").read_text(encoding="utf-8")
    combined_css = (ROOT / "ui_static" / "css" / "combined.css").read_text(encoding="utf-8")

    expected = (
        ".sensor-pane-footer{\n"
        "  flex:0 0 auto;\n"
        "  margin-top:auto;\n"
        "  padding:.75rem .85rem;\n"
        "  position:relative;\n"
        "  border-top:0;\n"
        "  border-bottom:0;\n"
        "  box-sizing:border-box;"
    )
    assert expected in app_css
    assert expected in combined_css
    for css in (app_css, combined_css):
        assert '.sensor-pane-footer::before{\n  content:"";\n  position:absolute;\n  top:0;\n  left:.85rem;\n  right:.85rem;\n  border-top:1px solid #e6ece8;' in css
        assert ".sensor-pane-footer .button{\n  margin-top:0;\n  margin-bottom:0;" in css
    assert 'class="modal-footer sensor-pane-footer"' in (ROOT / "ui_templates" / "modals" / "sensor_settings.html").read_text(encoding="utf-8")
    assert 'class="modal-footer switch-form-footer sensor-pane-footer"' in (ROOT / "ui_templates" / "modals" / "switch_settings.html").read_text(encoding="utf-8")


def test_all_system_accordions_default_closed_and_use_process_scoped_state():
    template = (ROOT / "ui_templates" / "modals" / "system_settings.html").read_text(encoding="utf-8")
    routes = (ROOT / "sensorius" / "saiWebRoutes.py").read_text(encoding="utf-8")

    runtime_sections = [
        line for line in template.splitlines()
        if "<details" in line and "data-runtime-section" in line
    ]
    assert len(runtime_sections) == 26
    assert len(runtime_sections) == template.count("<details")
    assert not any(
        " open>" in line
        for line in template.splitlines()
        if "<details" in line and "data-runtime-section" in line
    )
    assert "window.__sensoriusExpandableSectionState" in template
    assert 'section.addEventListener("toggle"' in template
    assert "runtimeSectionStore.sections[stateKey]" in template
    assert 'syncRuntimeExpandableIdentity(js.runtime_instance_id);' in template
    assert 'if not str(getattr(app.state, "ui_runtime_instance_id", "") or "").strip():' in routes
    assert "app.state.ui_runtime_instance_id = uuid4().hex" in routes
