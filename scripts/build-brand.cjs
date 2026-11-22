#!/usr/bin/env node
// Development-only exporter; no image library is required at app runtime.
const fs = require('node:fs/promises');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
let sharp;
try { sharp = require(process.env.TRAY_SHARP_PATH || 'sharp'); }
catch { console.error('请用 NODE_PATH 或 TRAY_SHARP_PATH 指定 sharp 模块。'); process.exit(1); }
const root = path.resolve(__dirname, '..');
async function main() {
  const brand = path.join(root, 'assets/brand');
  const iconset = path.join(brand, 'Tray.iconset');
  const resources = path.join(root, 'Sources/TrayApp/Resources');
  await fs.mkdir(iconset, {recursive: true});
  await fs.mkdir(resources, {recursive: true});
  const source = await fs.readFile(path.join(brand, 'tray-icon.svg'));
  for (const size of [16, 32, 128, 256, 512]) {
    for (const scale of [1, 2]) {
      await sharp(source).resize(size * scale, size * scale).png().toFile(
        path.join(iconset, `icon_${size}x${size}${scale === 2 ? '@2x' : ''}.png`));
    }
  }
  await sharp(source).png().toFile(path.join(brand, 'tray-icon-1024.png'));
  execFileSync('iconutil', ['-c', 'icns', iconset, '-o', path.join(resources, 'Tray.icns')]);
  const mark = await fs.readFile(path.join(brand, 'tray-mark.svg'), 'utf8');
  await fs.writeFile(path.join(brand, 'tray-mark-light.svg'), mark.replaceAll('#455D6B', '#F7F5EF'));
  const symbol = `<g fill="none">${source.toString().replace(/<svg[^>]*>|<\/svg>|<title>.*?<\/title>/g, '')}</g>`;
  const mono = `<g fill="none">${mark.replace(/<svg[^>]*>|<\/svg>|<title>.*?<\/title>/g, '')}</g>`;
  const board = `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="720" viewBox="0 0 1200 720">
    <rect width="1200" height="720" fill="#F7F5EF"/>
    <rect x="800" width="400" height="720" fill="#152C2E"/>
    <text x="64" y="76" fill="#455D6B" font-family="Helvetica,Arial,sans-serif" font-size="20" letter-spacing="3">TRAY / VISUAL IDENTITY</text>
    <g transform="translate(66 130) scale(5)">${symbol}</g>
    <g transform="translate(431 183) scale(1.15)">${mono}</g>
    <text x="511" y="236" fill="#455D6B" font-family="Helvetica,Arial,sans-serif" font-size="56" font-weight="600">Tray</text>
    <text x="448" y="283" fill="#526B6C" font-family="Helvetica,Arial,sans-serif" font-size="18">A place for your apps.</text>
    <g transform="translate(865 165) scale(1.8)">${mono.replaceAll('#455D6B', '#F7F5EF')}</g>
    <text x="964" y="340" text-anchor="middle" fill="#F7F5EF" font-family="Helvetica,Arial,sans-serif" font-size="48" font-weight="600">Tray</text>
    <text x="64" y="529" fill="#526B6C" font-family="Helvetica,Arial,sans-serif" font-size="14">APP ICON · 16 / 32 / 64 / 128</text>
    ${[16,32,64,128].map((size,i)=>`<svg x="${64+i*150}" y="${564+(128-size)/2}" width="${size}" height="${size}" viewBox="0 0 64 64">${symbol}</svg>`).join('')}
    ${['#4D819F','#CC8865','#7A9A78'].map((color,i)=>`<rect x="${856+i*104}" y="514" width="72" height="72" rx="12" fill="${color}"/><text x="${856+i*104}" y="611" fill="#F7F5EF" font-family="Helvetica,Arial,sans-serif" font-size="12">${color}</text>`).join('')}
  </svg>`;
  await fs.writeFile(path.join(brand, 'preview.svg'), board);
  await sharp(Buffer.from(board)).png().toFile(path.join(brand, 'preview.png'));
  console.log('Tray 标识、完整 macOS iconset、ICNS 和预览已生成。');
}
main().catch(error => { console.error(error.message); process.exit(1); });
