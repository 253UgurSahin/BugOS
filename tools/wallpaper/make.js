// Maak de BugOS-achtergrond "Stip" (licht en donker) op volle grootte.
// Also the true-black version (zwart: dark with true black, Settings > Appearance) for contents/images_black.
// Gebruik: node tools/wallpaper/make.js <uitvoermap>
// The PNGs become the JPEGs in system_files/usr/share/wallpapers/bugos/contents. Save those as baseline JPEG, not
// progressive: a baseline 3840x2160 decodes about twice as fast at full size and four times as fast scaled down
// (desktop, login screen, lock screen, Welcome). To turn a progressive one into baseline without changing a pixel:
//   jpegtran -copy all -optimize in.jpg > out.jpg
// From PNG to a baseline JPEG like the others (quality 90, no chroma subsampling, so the black stays exactly 0,0,0):
//   convert in.png -strip -quality 90 -sampling-factor 1x1 -interlace none out.jpg
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');
(async () => {
  const uit = process.argv[2] || 'achtergronden';
  const html = 'file://' + path.resolve(__dirname, 'dot.html');
  const maten = [[3840, 2160], [3840, 2400]];
  const browser = await chromium.launch();
  for (const thema of ['licht', 'donker', 'zwart']) {
    for (const [w, h] of maten) {
      const page = await browser.newPage({ viewport: { width: w, height: h } });
      await page.goto(`${html}?w=${w}&h=${h}&t=${thema}&v=a`);
      await page.waitForFunction(() => document.title === 'klaar', null, { timeout: 300000 });
      const doel = path.join(uit, thema, `${w}x${h}.png`);
      fs.mkdirSync(path.dirname(doel), { recursive: true });
      await (await page.$('canvas')).screenshot({ path: doel });
      console.log(doel);
      await page.close();
    }
  }
  await browser.close();
})();
