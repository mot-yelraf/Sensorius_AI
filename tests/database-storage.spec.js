import { test, expect } from '@playwright/test';

test('database storage and archive status refresh only while visible', async ({ page }) => {
  await page.clock.install();
  let calls = 0;
  let failed = false;
  await page.route('**/advanced/status', route => route.fulfill({ json: {} }));
  await page.route('**/advanced/database/status', route => {
    calls++;
    return failed
      ? route.fulfill({ status: 503, json: {} })
      : route.fulfill({ json: { database_size: '1.6 GiB', disk_free: '220.6 GiB', archive_path: '/home/test/database_archives/weekly' } });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  await page.locator('#setupPiModal').getByRole('button', { name: 'Advanced', exact: true }).click();
  const section = page.locator('#adv-section-database');
  await section.locator(':scope > summary').click();
  await expect(page.locator('#adv-db-size')).toHaveText('1.6 GiB');
  await expect(page.locator('#adv-disk-free')).toHaveText('220.6 GiB');
  await expect(section).not.toContainText('/home/test/database_archives/weekly');
  await expect(section).not.toContainText('Save daily backups locally');
  const storage = section.locator('.adv-database-storage');
  const typography = await storage.evaluate(el => {
    const style = getComputedStyle(el);
    return {font: parseFloat(style.fontSize), rows: [...el.children].map(row => ({
      height: row.getBoundingClientRect().height, lineHeight: parseFloat(style.lineHeight),
      width: row.clientWidth, contentWidth: row.scrollWidth,
    }))};
  });
  expect(typography.font).toBeLessThan(14);
  for (const row of typography.rows) {
    expect(row.height).toBeLessThanOrEqual(row.lineHeight + 1);
    expect(row.contentWidth).toBeLessThanOrEqual(row.width + 1);
  }
  const retention = await section.locator('#adv-db-retention').boundingBox();
  const storageBox = await storage.boundingBox();
  const renew = await section.getByRole('button', { name: 'Renew Database' }).boundingBox();
  const archive = await section.getByText('Auto-archive', { exact: true }).boundingBox();
  const mode = section.getByLabel('Weekly Archive Destination');
  await expect(mode).toHaveValue('local');
  await expect(section.getByLabel('SFTP destination')).toBeHidden();
  await expect(section.getByLabel('Synced folder path')).toBeHidden();
  await mode.selectOption('sftp');
  const destinationLabel = await section.getByText('Weekly Archive Destination', { exact: true }).boundingBox();
  const destination = await section.getByLabel('SFTP destination').boundingBox();
  const testButton = await section.getByRole('button', { name: 'Test SFTP' }).boundingBox();
  expect(storageBox.x + storageBox.width).toBeLessThan(retention.x);
  expect(retention.x + retention.width).toBeLessThan(renew.x);
  await expect(section.locator('.adv-database-setup')).toHaveCSS('border-top-width', '1px');
  expect(archive.y).toBeGreaterThan(retention.y + retention.height);
  expect(destinationLabel.y).toBe(archive.y);
  expect(destinationLabel.x).toBeGreaterThan(archive.x);
  expect(destinationLabel.x).toBe(destination.x);
  expect(testButton.x).toBeGreaterThan(destination.x + destination.width);
  expect(Math.abs(testButton.y + testButton.height / 2 - destination.y - destination.height / 2)).toBeLessThan(2);
  failed = true;
  await page.clock.fastForward(30000);
  await expect(page.locator('#adv-db-size')).toHaveText('Unavailable');
  await expect(page.locator('#adv-disk-free')).toHaveText('Unavailable');
  await section.locator(':scope > summary').click();
  const closedCalls = calls;
  await page.clock.fastForward(60000);
  expect(calls).toBe(closedCalls);
});

test('tests the proposed SFTP destination and saves the archive options', async ({ page }) => {
  const destination = 'sftp://backup@nas.example/weekly';
  await page.route('**/advanced/status', route => route.fulfill({ json: { db_retention_days: 90, archive_sftp_enabled: true } }));
  await page.route('**/advanced/database/status', route => route.fulfill({ json: {} }));
  await page.route('**/advanced/database/test-sftp', route => {
    expect(route.request().postDataJSON()).toEqual({ destination });
    return route.fulfill({ json: { ok: true, message: 'SFTP upload, read-back, rename, and cleanup succeeded.' } });
  });
  await page.route('**/advanced/save', route => {
    expect(route.request().postDataJSON()).toEqual({
      db_retention_days: 90,
      auto_archive: true,
      archive_destination: 'sftp',
      archive_folder_path: '',
      archive_sftp_url: destination,
    });
    return route.fulfill({ json: { status: 'ok' } });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  await page.locator('#setupPiModal').getByRole('button', { name: 'Advanced', exact: true }).click();
  const section = page.locator('#adv-section-database');
  await section.locator(':scope > summary').click();
  await section.getByLabel('Auto-archive', { exact: true }).check();
  await expect(section.getByLabel('Weekly Archive Destination')).toHaveValue('sftp');
  await section.getByLabel('SFTP destination').fill(destination);
  await section.getByRole('button', { name: 'Test SFTP' }).click();
  await expect(section.locator('#adv-db-sftp-test-status')).toContainText('cleanup succeeded');
  await section.getByRole('button', { name: 'Save' }).click();
  await expect(page.locator('#adv-status')).toHaveText('Saved.');
});


test('database controls stack in order on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route('**/advanced/status', route => route.fulfill({ json: {} }));
  await page.route('**/advanced/database/status', route => route.fulfill({ json: {} }));
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  await page.locator('#setupPiModal').getByRole('button', { name: 'Advanced', exact: true }).click();
  const section = page.locator('#adv-section-database');
  await section.locator(':scope > summary').click();

  await section.getByLabel('Weekly Archive Destination').selectOption('sftp');
  const controls = [
    section.locator('.adv-database-storage'),
    section.locator('#adv-db-retention'),
    section.getByRole('button', { name: 'Renew Database' }),
    section.getByText('Auto-archive', { exact: true }),
    section.getByLabel('Weekly Archive Destination'),
    section.getByLabel('SFTP destination'),
  ];
  const boxes = await Promise.all(controls.map(control => control.boundingBox()));
  for (let index = 1; index < boxes.length; index++) {
    expect(boxes[index].y).toBeGreaterThan(boxes[index - 1].y + boxes[index - 1].height);
  }
  const button = await section.getByRole('button', { name: 'Test SFTP' }).boundingBox();
  expect(button.x).toBeGreaterThan(boxes[5].x + boxes[5].width);
  expect(button.x + button.width).toBeLessThanOrEqual(390);
});

test('chooses a host synced folder and saves it as the weekly destination', async ({ page }) => {
  const folder = '/home/test/Sync/weekly archives';
  await page.route('**/advanced/status', route => route.fulfill({ json: {
    archive_destination: 'local', archive_folder_picker: true,
  } }));
  await page.route('**/advanced/database/status', route => route.fulfill({ json: {} }));
  await page.route('**/advanced/database/choose-folder', route => route.fulfill({ json: { folder } }));
  await page.route('**/advanced/save', route => {
    expect(route.request().postDataJSON()).toMatchObject({
      archive_destination: 'folder',
      archive_folder_path: folder,
    });
    return route.fulfill({ json: { status: 'ok' } });
  });

  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.getByRole('link', { name: 'Open General Settings' }).click();
  await page.locator('#setupPiModal').getByRole('button', { name: 'Advanced', exact: true }).click();
  const section = page.locator('#adv-section-database');
  await section.locator(':scope > summary').click();
  const mode = section.getByLabel('Weekly Archive Destination');
  await mode.selectOption('folder');
  await expect(section.getByRole('button', { name: 'Test SFTP' })).toBeHidden();
  await section.getByRole('button', { name: 'Choose Folder' }).click();
  await expect(section.getByLabel('Synced folder path')).toHaveValue(folder);
  await section.getByRole('button', { name: 'Save' }).click();
  await expect(page.locator('#adv-status')).toHaveText('Saved.');
});
