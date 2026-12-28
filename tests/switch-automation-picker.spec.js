import { expect, test } from '@playwright/test';

for (const width of [1280, 390]) {
  test(`switch State opens the selected automation settings at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    let socket;
    let manualCommands = 0;
    await page.routeWebSocket('**/ws/switch-updates', ws => { socket = ws; });
    await page.route('**/switch/toggle?*', route => {
      expect(route.request().method()).toBe('POST');
      expect(new URL(route.request().url()).searchParams.get('switch_key')).toBe('S1-pr-check::Fan');
      manualCommands += 1;
      return route.fulfill({ json: { state: true, confirmed: true } });
    });
    const rules = [
      ['fan-on', 'Ventilate greenhouse', true, 'S1-pr-check'],
      ['fan-off', 'Stop ventilation', false, 'S1-pr-check'],
      ['lights', 'Turn lights on', true, 'S2-pr-check'],
    ].map(([rule_id, name, enabled, channel]) => ({
      rule_id, enabled, script_json: JSON.stringify({
        name, conditions: [], actions: [{ switch_key: `switch-pr-check::${channel}`, set: enabled }],
      }),
    }));
    await page.route('**/sensor-directory', route => route.fulfill({ json: [] }));
    await page.route('**/automation-context', route => route.fulfill({ json: {
      actors: [], executor_switch_id: '__system__',
    } }));
    await page.route('**/advanced/automations?*', route => {
      const query = new URL(route.request().url()).searchParams;
      if (query.get('switch_id') === '__all__') return route.fulfill({ json: { items: rules } });
      expect(Object.fromEntries(query)).toEqual({ switch_id: 'switch-pr-check', switch_label: 'Fan' });
      return route.fulfill({ json: { items: rules.slice(0, 2) } });
    });
    await page.goto('/?switches=true');
    const state = page.locator('.switch-state-td');
    const slider = state.locator('.switch-state-slider');
    const picker = page.getByRole('group', { name: 'Automations for Fan' });
    await state.getByRole('switch', { name: 'Fan' }).click();
    await expect(slider).toHaveAttribute('aria-checked', 'true');
    await expect(picker).toBeHidden();
    expect(manualCommands).toBe(1);
    await expect.poll(() => Boolean(socket)).toBe(true);
    socket.send(JSON.stringify({ type: 'automation_toggle', switch_id: 'switch-pr-check', label: 'Fan', enabled: true }));
    await expect(state).toHaveClass(/automation-enabled/);
    const launcher = state.getByRole('button', { name: 'View automations for Fan (On)' });
    await state.getByRole('button', { name: 'Edit timer for Fan' }).click();
    await expect(state.getByRole('spinbutton')).toBeVisible();
    await expect(picker).toBeHidden();
    await state.getByRole('button', { name: 'Cancel' }).click();
    await state.click({ position: { x: 3, y: 3 } });
    await expect(picker.getByRole('button')).toHaveText(['Ventilate greenhouse', 'Stop ventilation (Disabled)']);
    expect(manualCommands).toBe(1);
    await page.keyboard.press('Escape');
    await expect(picker).toBeHidden();
    await launcher.press('Enter');
    await picker.getByRole('button', { name: 'Stop ventilation (Disabled)' }).click();
    const settings = page.locator('#setupPiModal');
    const name = settings.locator('#autoName');
    await expect(name).toBeVisible();
    await expect(name).toHaveValue('Stop ventilation');
    await settings.getByRole('button', { name: 'Close General Settings' }).click();
    await launcher.click();
    await picker.getByRole('button', { name: 'Ventilate greenhouse' }).click();
    await expect(name).toBeVisible();
    await expect(name).toHaveValue('Ventilate greenhouse');
    await settings.getByRole('button', { name: 'Close General Settings' }).click();
    socket.send(JSON.stringify({ type: 'automation_toggle', switch_id: 'switch-pr-check', label: 'Fan', enabled: false }));
    await state.getByRole('switch', { name: 'Fan' }).click();
    await expect.poll(() => manualCommands).toBe(2);
    await expect(picker).toBeHidden();
  });
}
