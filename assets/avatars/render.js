const { chromium } = require('playwright');
const OUT = '/home/user/binamanager/assets/avatars';
const SHIELD = 'M50 4 L92 19 V54 C92 82 73 101 50 112 C27 101 8 82 8 54 V19 Z';
const CHECK = 'M32 58 L45 71 L70 44';
const wrap = (bg, inner) => `<!doctype html><html><head><style>
html,body{margin:0}
.a{width:640px;height:640px;position:relative;overflow:hidden;display:flex;align-items:center;justify-content:center;
   font-family:'Inter Display','Inter',sans-serif;background:${bg}}
</style></head><body><div class="a">${inner}</div></body></html>`;
const variants = {
  // 1. Синий градиент, белый щит с галочкой
  '1-blue': wrap('radial-gradient(circle at 30% 20%, #7C8BFF 0%, #5865F2 45%, #3B44C4 100%)', `
    <svg viewBox="0 0 100 116" width="250" height="290" style="filter:drop-shadow(0 22px 34px rgba(10,15,80,.35))">
      <path d="${SHIELD}" fill="#fff"/>
      <path d="${CHECK}" fill="none" stroke="#5865F2" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`),
  // 2. Тёмный фон, светящийся градиентный щит
  '2-dark-glow': wrap('radial-gradient(circle at 50% 45%, #1E2340 0%, #0D0F1A 70%)', `
    <div style="position:absolute;width:420px;height:420px;border-radius:50%;background:radial-gradient(circle,#5865F2 0%,rgba(88,101,242,0) 65%);opacity:.55"></div>
    <svg viewBox="0 0 100 116" width="250" height="290" style="position:relative">
      <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8EA2FF"/><stop offset="1" stop-color="#6A3DF0"/></linearGradient></defs>
      <path d="${SHIELD}" fill="url(#g)"/>
      <path d="${CHECK}" fill="none" stroke="#fff" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`),
  // 3. Изумрудный
  '3-emerald': wrap('linear-gradient(145deg, #34D399 0%, #059669 60%, #047857 100%)', `
    <svg viewBox="0 0 100 116" width="250" height="290" style="filter:drop-shadow(0 22px 34px rgba(0,60,40,.35))">
      <path d="${SHIELD}" fill="#fff"/>
      <path d="${CHECK}" fill="none" stroke="#059669" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`),
  // 4. Тёплый коралловый
  '4-coral': wrap('linear-gradient(150deg, #FFB86B 0%, #FF6B6B 55%, #E8457C 100%)', `
    <svg viewBox="0 0 100 116" width="250" height="290" style="filter:drop-shadow(0 22px 34px rgba(120,20,40,.3))">
      <path d="${SHIELD}" fill="#fff"/>
      <path d="${CHECK}" fill="none" stroke="#F0566F" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`),
  // 5. Щит с буквой B
  '5-letter-b': wrap('linear-gradient(160deg, #6D7BFF 0%, #4A3AD8 100%)', `
    <svg viewBox="0 0 100 116" width="260" height="302" style="filter:drop-shadow(0 22px 34px rgba(20,10,90,.35))">
      <path d="${SHIELD}" fill="#fff"/>
      <text x="50" y="76" text-anchor="middle" font-family="Inter Display" font-weight="900" font-size="58" fill="#4F4AE6">B</text>
    </svg>`),
  // 6. Светлый: белый фон, синий щит
  '6-light': wrap('linear-gradient(180deg, #FFFFFF 0%, #EEF0FF 100%)', `
    <svg viewBox="0 0 100 116" width="250" height="290" style="filter:drop-shadow(0 20px 30px rgba(88,101,242,.3))">
      <defs><linearGradient id="g6" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6E7BFF"/><stop offset="1" stop-color="#4752E0"/></linearGradient></defs>
      <path d="${SHIELD}" fill="url(#g6)"/>
      <path d="${CHECK}" fill="none" stroke="#fff" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`),
  // 7. Слои щитов (глубина)
  '7-layers': wrap('#111827', `
    <svg viewBox="0 0 100 116" width="330" height="383" style="position:absolute;opacity:.18"><path d="${SHIELD}" fill="#5865F2"/></svg>
    <svg viewBox="0 0 100 116" width="290" height="336" style="position:absolute;opacity:.35"><path d="${SHIELD}" fill="#5865F2"/></svg>
    <svg viewBox="0 0 100 116" width="240" height="278" style="position:relative">
      <path d="${SHIELD}" fill="#5865F2"/>
      <path d="${CHECK}" fill="none" stroke="#fff" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`),
  // 8. Закат: фиолетово-розовый градиент
  '8-sunset': wrap('linear-gradient(135deg, #8B5CF6 0%, #D946EF 55%, #F472B6 100%)', `
    <svg viewBox="0 0 100 116" width="250" height="290" style="filter:drop-shadow(0 22px 34px rgba(70,10,90,.35))">
      <path d="${SHIELD}" fill="#fff"/>
      <path d="${CHECK}" fill="none" stroke="#A855F7" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`),
};
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 640, height: 640 }, deviceScaleFactor: 1 });
  for (const [name, html] of Object.entries(variants)) {
    await page.setContent(html);
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: `${OUT}/${name}.jpg`, type: 'jpeg', quality: 95 });
  }
  // превью: все варианты кругом, как в Telegram
  const files = Object.keys(variants);
  const fs = require('fs');
  const imgs = files.map(n => `<div style="text-align:center;font:500 18px Inter;color:#333">
    <img src="data:image/jpeg;base64,${fs.readFileSync(`${OUT}/${n}.jpg`).toString('base64')}" style="width:200px;height:200px;border-radius:50%;display:block;margin-bottom:10px">${n.split('-')[0]}</div>`).join('');
  await page.setViewportSize({ width: 960, height: 520 });
  await page.setContent(`<body style="margin:0;background:#F2F3F5"><div style="display:grid;grid-template-columns:repeat(4,200px);gap:28px 30px;padding:30px 40px">${imgs}</div></body>`);
  await page.screenshot({ path: `${OUT}/preview.png` });
  await browser.close();
})();
