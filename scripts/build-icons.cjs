#!/usr/bin/env node
// Optional asset-generation dependency only; the macOS app remains Swift-only.
const fs = require('node:fs/promises');
const path = require('node:path');
let sharp;
try { sharp = require(process.env.TRAY_SHARP_PATH || 'sharp'); }
catch { console.error('需要可用的 sharp 模块。用 NODE_PATH 或 TRAY_SHARP_PATH 指定位置，详见图标规范。'); process.exit(1); }
const root = path.resolve(__dirname, '..');
const names = ['codex-pool', 'guitar-daily', 'shiguang', 'waylines'];
const labels = ['Codex Pool', 'Guitar Daily', '拾光', '行间'];
const colors = ['#3D5661', '#75654F', '#246B60', '#34584F'];

async function main() {
  const pngDir = path.join(root, 'assets/app-icons/png');
  const resourceDir = path.join(root, 'Sources/TrayCore/Resources/StarterIcons');
  await fs.mkdir(pngDir, {recursive: true});
  await fs.mkdir(resourceDir, {recursive: true});
  const icons = [];
  for (let index = 0; index < names.length; index++) {
    const name = names[index];
    const source = await fs.readFile(path.join(root, 'assets/app-icons/source', `${name}.svg`));
    let widgetPNG;
    for (const size of [16, 32, 64, 128, 192, 512]) {
      const png = await sharp(source, {density: 192}).resize(size, size).png().toBuffer();
      await fs.writeFile(path.join(pngDir, `${name}-${size}.png`), png);
      if (size === 128) widgetPNG = png;
    }
    await fs.writeFile(path.join(resourceDir, `${name}.png`), widgetPNG);
    icons.push(widgetPNG.toString('base64'));
    const file = path.join(root, 'examples', `${name}.tray.json`);
    const manifest = JSON.parse(await fs.readFile(file, 'utf8'));
    manifest.iconPNG = icons[index];
    manifest.tint = colors[index];
    await fs.writeFile(file, JSON.stringify(manifest, null, 2) + '\n');
  }
  const rows = [
    {y: 0, background: '#F5F4F0', text: '#252D2B', size: 88, top: 45, label: true},
    {y: 200, background: '#171B1A', text: '#F0F3EF', size: 44, top: 40, label: true},
    {y: 335, background: '#FFFFFF', text: '#56635D', size: 24, top: 26, label: false}
  ];
  const height = 410, width = 800;
  let content = '';
  for (const [rowIndex, row] of rows.entries()) {
    const rowHeight = rowIndex === 0 ? 200 : rowIndex === 1 ? 135 : 75;
    content += `<rect y="${row.y}" width="800" height="${rowHeight}" fill="${row.background}"/>`;
    icons.forEach((icon, index) => {
      const x = 100 + index * 200;
      content += `<image href="data:image/png;base64,${icon}" x="${x-row.size/2}" y="${row.y+row.top}" width="${row.size}" height="${row.size}"/>`;
      if (row.label) content += `<text x="${x}" y="${row.y+row.top+row.size+30}" text-anchor="middle" fill="${row.text}" font-family="Helvetica,Arial,sans-serif" font-size="14">${labels[index]}</text>`;
    });
  }
  const board = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">${content}</svg>`;
  await fs.writeFile(path.join(root, 'assets/app-icons/preview.svg'), board);
  await sharp(Buffer.from(board)).png().toFile(path.join(root, 'assets/app-icons/preview.png'));
  console.log('四个图标、16–512px PNG、注册示例和明暗预览已更新。');
}
main().catch(error => { console.error(error.message); process.exit(1); });
