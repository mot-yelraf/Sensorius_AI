/** Generate the Sensorius web and desktop icons from the approved artwork.
 * Apply platform-specific padding and reuse the PNG frames in the icon containers.
 */
import { readFile, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';

const root = new URL('../', import.meta.url);
const artwork = await readFile(new URL('assets/icons/sensorius.png', root));
const nativeScale = 512 / 612;
const macosScale = 512 / 615.071;
const background = '#e1eff8';

function icnsChunk(type, data) {
  const header = Buffer.alloc(8);
  header.write(type, 'ascii');
  header.writeUInt32BE(header.length + data.length, 4);
  return Buffer.concat([header, data]);
}

function windowsIcon(frames) {
  const directory = Buffer.alloc(6 + 16 * frames.length);
  directory.writeUInt16LE(1, 2);
  directory.writeUInt16LE(frames.length, 4);
  let offset = directory.length;
  for (const [index, { size, png }] of frames.entries()) {
    const entry = 6 + 16 * index;
    directory[entry] = directory[entry + 1] = size % 256;
    directory.writeUInt16LE(1, entry + 4);
    directory.writeUInt16LE(32, entry + 6);
    directory.writeUInt32LE(png.length, entry + 8);
    directory.writeUInt32LE(offset, entry + 12);
    offset += png.length;
  }
  return Buffer.concat([directory, ...frames.map(({ png }) => png)]);
}

const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  await page.evaluate(async (source) => {
    const artwork = new Image();
    artwork.src = `data:image/png;base64,${source}`;
    await artwork.decode();
    document.body.append(artwork);
  }, artwork.toString('base64'));

  async function render(size, scale = 1, fill = null) {
    const data = await page.evaluate(({ size, scale, fill }) => {
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = size;
      const ctx = canvas.getContext('2d');
      if (fill) {
        ctx.fillStyle = fill;
        ctx.fillRect(0, 0, size, size);
      }
      ctx.imageSmoothingQuality = 'high';
      const inset = size * (1 - scale) / 2;
      ctx.drawImage(document.images[0], inset, inset, size * scale, size * scale);
      return canvas.toDataURL('image/png').split(',')[1];
    }, { size, scale, fill });
    return Buffer.from(data, 'base64');
  }

  for (const [name, size, scale, fill] of [
    ['icons/sensorius-192', 192, 1],
    ['icons/sensorius-512', 512, 1],
    ['icons/sensorius-maskable-512', 512, 0.66, background],
    ['apple-touch-icon', 180, 0.94, background],
    ['sensorius-icon', 512, nativeScale],
    ['sensorius-macos-icon', 512, macosScale],
  ]) {
    await writeFile(new URL(`ui_static/${name}.png`, root), await render(size, scale, fill));
  }

  const favicon = await render(64);
  await writeFile(new URL('ui_static/favicon.svg', root),
    `<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64" role="img" aria-label="Sensorius">\n` +
    `  <image width="64" height="64" href="data:image/png;base64,${favicon.toString('base64')}"/>\n</svg>\n`);

  const faviconFrames = [];
  for (const size of [16, 32, 48]) {
    faviconFrames.push({ size, png: await render(size) });
  }
  await writeFile(new URL('ui_static/favicon.ico', root), windowsIcon(faviconFrames));

  const windowsFrames = [];
  for (const size of [16, 24, 32, 48, 64, 128, 256]) {
    windowsFrames.push({ size, png: await render(size, nativeScale) });
  }
  await writeFile(new URL('ui_static/sensorius-windows-icon.ico', root), windowsIcon(windowsFrames));

  const macosFrames = [];
  for (const [type, size] of [
    ['icp4', 16], ['icp5', 32], ['icp6', 64], ['ic07', 128],
    ['ic08', 256], ['ic09', 512], ['ic10', 1024],
  ]) {
    macosFrames.push(icnsChunk(type, await render(size, macosScale)));
  }
  await writeFile(new URL('sensorius/resources/Sensorius.icns', root),
    icnsChunk('icns', Buffer.concat(macosFrames)));
} finally {
  await browser.close();
}
