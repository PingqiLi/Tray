const fs = require('node:fs/promises');
const path = require('node:path');
const sharp = require(process.env.TRAY_SHARP_PATH || 'sharp');
const root = path.resolve(__dirname, '..');
const dir = path.join(root, 'assets/brand/directions');
const concepts = [
  {name:'A', label:'MONOGRAM', description:'A quiet, sculpted T.', art:`
    <defs>
      <linearGradient id="a-bg" x2="0" y2="1"><stop stop-color="#343B3C"/><stop offset="1" stop-color="#202627"/></linearGradient>
      <linearGradient id="a-mark" x2="0" y2="1"><stop stop-color="#DBE8CC"/><stop offset="1" stop-color="#ADC699"/></linearGradient>
    </defs>
    <rect x="6" y="6" width="52" height="52" rx="12" fill="url(#a-bg)"/>
    <rect x="6.5" y="6.5" width="51" height="51" rx="11.5" stroke="#FFF" stroke-opacity=".08"/>
    <path d="M17 21h30v5a5 5 0 0 1-5 5h-5v13a5 5 0 0 1-5 5h-5V31h-5a5 5 0 0 1-5-5Z" fill="#000" opacity=".2" transform="translate(0 1)"/>
    <path d="M17 20h30v5a5 5 0 0 1-5 5h-5v13a5 5 0 0 1-5 5h-5V30h-5a5 5 0 0 1-5-5Z" fill="url(#a-mark)"/>
    <path d="M19 21h26" stroke="#F2F7E9" stroke-opacity=".5" stroke-linecap="round"/>`},
  {name:'B', label:'THE LITTLE TRAY', description:'Your apps, gathered in one place.', art:`
    <defs>
      <linearGradient id="b-bg" x2="0" y2="1"><stop stop-color="#E7ECEE"/><stop offset="1" stop-color="#C6D1D8"/></linearGradient>
      <linearGradient id="b-tray" x2="0" y2="1"><stop stop-color="#FFFFFF"/><stop offset="1" stop-color="#E4E8EB"/></linearGradient>
      <linearGradient id="b-blue" x2="0" y2="1"><stop stop-color="#8FB4C8"/><stop offset="1" stop-color="#4D819F"/></linearGradient>
      <linearGradient id="b-red" x2="0" y2="1"><stop stop-color="#EAB38F"/><stop offset="1" stop-color="#CC8865"/></linearGradient>
      <linearGradient id="b-green" x2="0" y2="1"><stop stop-color="#B4C5AC"/><stop offset="1" stop-color="#7A9A78"/></linearGradient>
      <filter id="b-shadow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="1.2"/></filter>
    </defs>
    <rect x="6" y="6" width="52" height="52" rx="12" fill="url(#b-bg)"/>
    <rect x="6.5" y="6.5" width="51" height="51" rx="11.5" stroke="#FFF" stroke-opacity=".6"/>
    <ellipse cx="32" cy="46.5" rx="17" ry="3" fill="#455D6B" opacity=".24" filter="url(#b-shadow)"/>
    <path d="m16 33 5-5h22l5 5v9a5 5 0 0 1-5 5H21a5 5 0 0 1-5-5Z" fill="#99ABB6"/>
    <path d="m18 33 4-3h20l4 3-3 5H21Z" fill="#687D8B"/>
    <g transform="rotate(-12 24 27)"><rect x="18.5" y="20.5" width="13" height="15" rx="3.5" fill="#445D6B" opacity=".15"/><rect x="18" y="19" width="13" height="15" rx="3.5" fill="url(#b-blue)"/><rect x="18.5" y="19.5" width="12" height="14" rx="3" stroke="#FFF" stroke-opacity=".45"/></g>
    <g transform="rotate(12 41 28)"><rect x="34" y="22" width="12" height="13" rx="3.5" fill="url(#b-green)"/><rect x="34.5" y="22.5" width="11" height="12" rx="3" stroke="#FFF" stroke-opacity=".45"/></g>
    <rect x="26" y="16" width="13" height="17" rx="3.5" fill="#445D6B" opacity=".12"/>
    <rect x="25.5" y="15" width="13" height="17" rx="3.5" fill="url(#b-red)"/>
    <rect x="26" y="15.5" width="12" height="16" rx="3" stroke="#FFF" stroke-opacity=".5"/>
    <path d="M16 33h8l2 4h12l2-4h8v8a5 5 0 0 1-5 5H21a5 5 0 0 1-5-5Z" fill="url(#b-tray)"/>
    <path d="M17 33.5h6.7l2 4h12.6l2-4H47" stroke="#FFF" stroke-width=".8" stroke-linejoin="round"/>
    <path d="M29 42h6" stroke="#AFBBC2" stroke-width="1.5" stroke-linecap="round"/>`},
  {name:'C', label:'APP SHELF', description:'Simple shapes. One familiar home.', art:`
    <rect x="6" y="6" width="52" height="52" rx="12" fill="#EEE8DD"/>
    <rect x="18" y="18" width="11" height="11" rx="3.2" fill="#536C65"/>
    <rect x="34" y="18" width="11" height="11" rx="3.2" fill="#B88768"/>
    <rect x="18" y="33" width="11" height="11" rx="3.2" fill="#879AA3"/>
    <rect x="34" y="33" width="11" height="11" rx="3.2" fill="#C9B88B"/>
    <path d="M15 49h33" stroke="#536C65" stroke-width="2.5" stroke-linecap="round"/>`}
];
(async()=>{
  await fs.mkdir(dir,{recursive:true});
  let columns='';
  for(let i=0;i<concepts.length;i++){
    const c=concepts[i];
    const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 64 64" fill="none"><title>Tray — ${c.name}</title>${c.art}</svg>`;
    await fs.writeFile(path.join(dir,`${c.name.toLowerCase()}.svg`),svg);
    await sharp(Buffer.from(svg)).png().toFile(path.join(dir,`${c.name.toLowerCase()}-1024.png`));
    const x=i*400;
    columns+=`<text x="${x+48}" y="60" fill="#202627" font-family="Helvetica,Arial,sans-serif" font-size="18" font-weight="600">${c.name}</text><text x="${x+48}" y="88" fill="#717675" font-family="Helvetica,Arial,sans-serif" font-size="11" letter-spacing="1.5">${c.label}</text>
      <svg x="${x+52}" y="113" width="296" height="296" viewBox="0 0 64 64" fill="none">${c.art}</svg>
      <text x="${x+48}" y="452" fill="#202627" font-family="Helvetica,Arial,sans-serif" font-size="16">${c.description}</text>
      <rect x="${x+32}" y="488" width="336" height="105" rx="16" fill="#252B2D"/>
      ${[32,64].map((s,j)=>`<svg x="${x+65+j*83}" y="${540-s/2}" width="${s}" height="${s}" viewBox="0 0 64 64" fill="none">${c.art}</svg>`).join('')}
      <text x="${x+248}" y="546" fill="#D5DBDD" font-family="Helvetica,Arial,sans-serif" font-size="21" font-weight="500">Tray</text>`;
  }
  const board=`<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630"><rect width="1200" height="630" fill="#FAF9F6"/><path d="M400 32v566M800 32v566" stroke="#E4E4DF"/>${columns}</svg>`;
  await fs.writeFile(path.join(dir,'preview.svg'),board);
  await sharp(Buffer.from(board)).png().toFile(path.join(dir,'preview.png'));
})();
