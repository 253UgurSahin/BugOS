// Level-5 cases for the BugOS website: every page in every state it can be in, hostile values in the
// only places the site reads anything (the address and the browser's storage), two tabs, time zones
// and summer time, slow networks, a connection that goes away halfway, and a browser without scripts.
// Case IDs: F01-X. The helpers are those of f01-website.spec.ts and edge.spec.ts.
//
// Run from e2e/:  FORGE_BASE_URL=http://localhost:8080 npx playwright test level5 --project=chromium
import { test, expect, type Browser, type BrowserContextOptions, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const BASE_URL = process.env.FORGE_BASE_URL || 'http://localhost:8080';
test.use({ baseURL: BASE_URL, reducedMotion: 'reduce' });

const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const THEME_BUTTON = /^(Dark|Light|Donker|Licht)$/;
const WORDS = {
  '/': { wrong: 'Pretend something goes wrong', back: 'Pick yesterday', again: 'One more time', copy: 'Copy',
    slider: 'Slide between light and dark' },
  '/nl.html': { wrong: 'Doe alsof er iets misgaat', back: 'Kies gisteren', again: 'Nog een keer', copy: 'Kopieer',
    slider: 'Schuif tussen licht en donker' },
} as const;
const HOMES = Object.keys(WORDS) as (keyof typeof WORDS)[];

// A script error, a console error or a 5xx is a crash, whatever the case tests.
function watchForCrashes(page: Page) {
  const crashes: string[] = [];
  page.on('pageerror', (error) => crashes.push(`page error: ${error.message}`));
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.text().startsWith('Failed to load resource')) {
      crashes.push(`console error: ${message.text()}`);
    }
  });
  page.on('response', (response) => {
    if (response.status() >= 500) crashes.push(`${response.status()} on ${response.url()}`);
  });
  return crashes;
}

// A page in a browser of its own (another time zone, theme or size), closed again at the end.
async function inContext(browser: Browser, options: BrowserContextOptions, steps: (page: Page) => Promise<void>) {
  const context = await browser.newContext({ baseURL: BASE_URL, reducedMotion: 'reduce', ...options });
  const page = await context.newPage();
  const crashes = watchForCrashes(page);
  try {
    await steps(page);
    expect(crashes).toEqual([]);
  } finally {
    await context.close();
  }
}

async function scrollThrough(page: Page) {
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  for (let y = 0; y <= height; y += 600) {
    await page.evaluate((top) => window.scrollTo({ top, behavior: 'instant' }), y);
    await page.waitForTimeout(40);
  }
  await page.waitForLoadState('networkidle');
}

const tooWide = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

async function violations(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  return result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => String(n.target)).slice(0, 3).join(', ')}`);
}

for (const home of HOMES) {
  for (const [width, scheme] of [[390, 'light'], [390, 'dark'], [1440, 'light'], [1440, 'dark']] as const) {
    test(`F01-X1 ${home} at ${width}px, ${scheme}: every state it can be in is accessible and fits`, async ({ browser }) => {
      test.setTimeout(120_000);
      await inContext(browser, { viewport: { width, height: 900 }, colorScheme: scheme }, async (page) => {
        const words = WORDS[home];
        const problems: string[] = [];
        const look = async (state: string) => {
          problems.push(...(await violations(page)).map((v) => `${state}: ${v}`));
          if (await tooWide(page) > 0) problems.push(`${state}: wider than the screen`);
        };
        await page.goto(home);
        if (width < 900) {
          await page.getByRole('button', { name: 'Menu' }).click();
          await look('menu open');
          await page.keyboard.press('Escape');
        }
        await scrollThrough(page);
        const questions = page.locator('details');
        expect(await questions.count()).toBeGreaterThan(5);
        for (const question of await questions.all()) await question.locator('summary').click();
        await look('all questions open');
        await page.getByRole('button', { name: words.wrong }).click();
        await expect(page.getByRole('button', { name: words.back })).toBeFocused();
        await look('demo: something went wrong');
        await page.getByRole('button', { name: words.back }).click();
        await expect(page.getByRole('button', { name: words.again })).toBeFocused();
        await look('demo: yesterday');
        const slider = page.getByRole('slider', { name: words.slider });
        await slider.focus();
        for (const key of ['Home', 'End']) {
          await page.keyboard.press(key);
          expect(await slider.inputValue()).toBe(key === 'Home' ? await slider.getAttribute('min') : await slider.getAttribute('max'));
          await look(`slider: ${key}`);
        }
        expect(problems).toEqual([]);
      });
    });
  }
}

test('F01-X2 hostile values in the address and in the browser storage are ignored', async ({ browser }) => {
  const HOSTILE = ['', 'DARK', 'dark"', '"><img src=x onerror="window.hacked=1">', '<script>window.hacked=1</script>',
    'javascript:window.hacked=1', "' OR 1=1 --", '\u202Edark', '\u0000\u0007', 'x'.repeat(100_000), 'null', '{"a":1}'];
  await inContext(browser, { colorScheme: 'light' }, async (page) => {
    for (const value of HOSTILE) {
      await page.goto('/');
      await page.evaluate((v) => localStorage.setItem('bugos-theme', v), value);
      await page.reload();
      const name = JSON.stringify(value.slice(0, 40));
      expect(await page.locator('html').getAttribute('data-theme'), `stored ${name}`).toBeNull();
      expect(await page.evaluate(() => (window as any).hacked), `stored ${name}`).toBeUndefined();
      await page.getByRole('button', { name: THEME_BUTTON }).click();
      await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    }
    for (const value of HOSTILE.filter((v) => v.length < 5_000)) {
      await page.evaluate(() => localStorage.clear());
      const encoded = encodeURIComponent(value);
      await page.goto(`/?theme=${encoded}&${encoded}=1#${encoded}`);
      const name = JSON.stringify(value.slice(0, 40));
      expect(await page.locator('html').getAttribute('data-theme'), `address ${name}`).toBeNull();
      expect(await page.evaluate(() => (window as any).hacked), `address ${name}`).toBeUndefined();
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    }
  });
});

test('F01-X3 two tabs: the last choice of light or dark counts, and neither tab breaks', async ({ browser }) => {
  const context = await browser.newContext({ baseURL: BASE_URL, colorScheme: 'light' });
  const [one, two] = [await context.newPage(), await context.newPage()];
  const crashes = [watchForCrashes(one), watchForCrashes(two)];
  await one.goto('/');
  await two.goto('/nl.html');
  await one.getByRole('button', { name: THEME_BUTTON }).click();
  await expect(one.locator('html')).toHaveAttribute('data-theme', 'dark');
  await two.reload();
  await expect(two.locator('html')).toHaveAttribute('data-theme', 'dark');
  await two.getByRole('button', { name: THEME_BUTTON }).click();
  await expect(two.locator('html')).toHaveAttribute('data-theme', 'light');
  await one.reload();
  await expect(one.locator('html')).toHaveAttribute('data-theme', 'light');
  expect(crashes.flat()).toEqual([]);
  await context.close();
});

test('F01-X4 time zones and summer time: the page says the same everywhere, at any moment', async ({ browser }) => {
  test.setTimeout(90_000);
  const seen: Record<string, string> = {};
  for (const timezoneId of ['Pacific/Auckland', 'America/New_York', 'Europe/Amsterdam']) {
    // Just before and after the clock changes in Europe, New Year's midnight, and a computer whose clock is years off.
    for (const now of ['2026-03-29T00:59:59Z', '2026-10-25T01:00:01Z', '2026-12-31T23:59:59Z', '2001-01-01T00:00:00Z']) {
      await inContext(browser, { timezoneId }, async (page) => {
        await page.clock.setFixedTime(new Date(now));
        await page.goto('/');
        seen[`${timezoneId} ${now}`] = await page.locator('body').innerText();
      });
    }
  }
  const texts = new Set(Object.values(seen));
  expect(Object.keys(seen).length).toBe(12);
  expect(texts.size).toBe(1);
  expect([...texts][0].length).toBeGreaterThan(2_000);
});

for (const delay of [0, 400, 2_000]) {
  test(`F01-X5 a network with ${delay} ms per request: everything on the page works before the pictures are in`, async ({ browser }) => {
    test.setTimeout(120_000);
    await inContext(browser, { viewport: { width: 390, height: 844 }, permissions: ['clipboard-write', 'clipboard-read'] }, async (page) => {
      const asked: string[] = [];
      await page.route('**/*', async (route) => {
        asked.push(route.request().url());
        await new Promise((resolve) => setTimeout(resolve, delay));
        await route.continue().catch(() => {});
      });
      await page.goto('/', { waitUntil: 'domcontentloaded', timeout: 30_000 });
      const words = WORDS['/'];
      const menu = page.getByRole('button', { name: 'Menu' });
      await menu.click();
      await expect(menu).toHaveAttribute('aria-expanded', 'true');
      await page.getByRole('navigation', { name: 'Main menu' }).getByRole('link').first().click();
      await expect(menu).toHaveAttribute('aria-expanded', 'false');
      await page.getByRole('button', { name: THEME_BUTTON }).click();
      await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
      await page.locator('details summary').first().click();
      await expect(page.locator('details').first()).toHaveAttribute('open', '');
      await page.getByRole('button', { name: words.wrong }).click();
      await page.getByRole('button', { name: words.back }).click();
      await expect(page.getByRole('button', { name: words.again })).toBeVisible();
      await page.getByRole('button', { name: words.copy, exact: true }).click();
      expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('bootc switch');
      // Clicking the language link takes you to the Dutch page, also while this one is still loading.
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.getByRole('banner').getByRole('link', { name: /^NL\b/ }).click();
      await page.waitForURL(/nl\.html/, { timeout: 30_000 });
      await expect(page.locator('html')).toHaveAttribute('lang', 'nl');
      const pages = asked.filter((url) => /(\/|\.html)$/.test(url));
      expect(pages.length, `each page is asked for once: ${pages.join(' ')}`).toBe(2);
    });
  });
}

test('F01-X6 the connection goes away halfway: what you were looking at stays, and it all still works', async ({ browser }) => {
  const context = await browser.newContext({ baseURL: BASE_URL, colorScheme: 'light', reducedMotion: 'reduce' });
  const page = await context.newPage();
  const crashes = watchForCrashes(page);
  await page.goto('/');
  await scrollThrough(page);
  const pictures = () => page.evaluate(() => [...document.images]
    .filter((img) => img.getClientRects().length && img.getBoundingClientRect().width > 0)
    .filter((img) => img.complete && img.naturalWidth === 0).map((img) => img.currentSrc));
  expect(await pictures()).toEqual([]);
  await context.setOffline(true);
  await page.getByRole('button', { name: THEME_BUTTON }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.waitForTimeout(500);
  expect(await pictures(), 'pictures that are gone because the other version could not be fetched').toEqual([]);
  await page.getByRole('button', { name: WORDS['/'].wrong }).click();
  await page.getByRole('button', { name: WORDS['/'].back }).click();
  await context.setOffline(false);
  const photo = page.locator('.app-beeld picture img[src*="photos-"]');
  await photo.scrollIntoViewIfNeeded();
  await expect.poll(() => photo.evaluate((img: HTMLImageElement) => img.naturalWidth > 0 && img.currentSrc),
    { message: 'back online: the pictures follow the choice' }).toContain('photos-dark');
  await scrollThrough(page);
  expect(await pictures()).toEqual([]);
  expect(crashes).toEqual([]);
  await context.close();
});

for (const scheme of ['light', 'dark'] as const) {
  test(`F01-X7 a browser without scripts, ${scheme}: every text and picture is there, in the right theme`, async ({ browser }) => {
    test.setTimeout(60_000);
    await inContext(browser, { javaScriptEnabled: false, colorScheme: scheme, viewport: { width: 1280, height: 900 } }, async (page) => {
      await page.goto('/');
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      for (const heading of await page.getByRole('heading').all()) {
        await heading.scrollIntoViewIfNeeded();
        await expect(heading).toBeVisible();
        expect(await heading.evaluate((el) => {
          let shown = 1;
          for (let e: Element | null = el; e; e = e.parentElement) shown *= parseFloat(getComputedStyle(e).opacity);
          return shown;
        }), await heading.innerText()).toBeGreaterThan(0.9);
      }
      await page.waitForLoadState('networkidle');
      const shown = await page.evaluate(() => [...document.querySelectorAll<HTMLImageElement>('picture img')].map((img) => img.currentSrc));
      expect(shown.length).toBeGreaterThan(20);
      expect(shown.filter((src) => !src.includes(`-${scheme}`))).toEqual([]);
    });
  });

  test(`F01-X8 a ${scheme} computer only downloads the ${scheme} pictures, and only when you get there`, async ({ browser }) => {
    await inContext(browser, { colorScheme: scheme, viewport: { width: 1440, height: 900 } }, async (page) => {
      const asked = new Set<string>();
      page.on('request', (request) => asked.add(new URL(request.url()).pathname.slice(1)));
      await page.goto('/', { waitUntil: 'networkidle' });
      const sets = await page.evaluate(() => [...document.querySelectorAll('picture')].map((picture) => ({
        light: picture.querySelector('img')!.getAttribute('src')!, dark: picture.querySelector('source')!.getAttribute('srcset')!,
        far: picture.querySelector('img')!.getBoundingClientRect().top > 5 * window.innerHeight })));
      expect(sets.length).toBeGreaterThan(20);
      const far = sets.filter((set) => set.far).map((set) => set[scheme]);
      expect(far.length).toBeGreaterThan(10);
      expect(far.filter((file) => asked.has(file)), 'downloaded before anyone scrolls').toEqual([]);
      await scrollThrough(page);
      expect(sets.map((set) => set[scheme]).filter((file) => !asked.has(file)), 'missing').toEqual([]);
      expect(sets.map((set) => set[scheme === 'dark' ? 'light' : 'dark']).filter((file) => asked.has(file)), 'for nothing').toEqual([]);
    });
  });
}

// Every text and every button that is (partly) outside the screen or outside a box that cuts it off. The page itself never
// scrolls sideways (overflow-x: clip), so a too wide page looks fine to a test that only asks for its width.
const cutOff = (page: Page) => page.evaluate(() => {
  const found = new Set<string>();
  const check = (el: Element, rects: Iterable<DOMRect>, name: string) => {
    // (The word next to the ladybug in the header may go when there is too little room; the link keeps its name.)
    if (el.closest('[aria-hidden="true"], [role="img"], .kop .merk, script, style, noscript') || !el.checkVisibility()) return;
    for (const r of rects) {
      if (r.width < 2 || r.height < 2) continue;
      if (r.left < -1 || r.right > window.innerWidth + 1) found.add(`${name}: ${Math.round(r.left)} to ${Math.round(r.right)}`);
      for (let box: Element | null = el; box && box !== document.body; box = box.parentElement) {
        const { overflowX, clipPath } = getComputedStyle(box);
        if (overflowX === 'auto' || overflowX === 'scroll' || clipPath !== 'none') break;   // scrolls, or only for a screen reader
        const b = box.getBoundingClientRect();
        if (overflowX !== 'visible' && (r.left < b.left - 1 || r.right > b.right + 1 || r.top < b.top - 1 || r.bottom > b.bottom + 1)) {
          found.add(`${name}: cut off by ${box.tagName}.${box.className}`);
        }
      }
    }
  };
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = texts.nextNode(); node; node = texts.nextNode()) {
    const range = document.createRange();
    range.selectNodeContents(node);
    if (node.textContent!.trim()) check(node.parentElement!, range.getClientRects(), node.textContent!.trim().slice(0, 40));
  }
  for (const el of document.querySelectorAll('a, button, input, summary')) {
    check(el, [el.getBoundingClientRect()], `${el.tagName} ${(el.getAttribute('aria-label') || el.textContent!).trim().slice(0, 30)}`);
  }
  return [...found];
});

for (const width of [320, 344, 360, 375, 390, 412, 480, 620, 768, 901, 1015, 1016, 1100, 1280]) {   // 320: also 400% zoom on a laptop; 360: most Android phones
  test(`F01-X9 ${width}px wide, also with wide text spacing: no text and no button falls off the screen`, async ({ browser }) => {
    await inContext(browser, { viewport: { width, height: 800 } }, async (page) => {
      const problems: string[] = [];
      for (const path of [...HOMES, '/404.html']) {
        await page.goto(path);
        const menu = page.locator('#menuknop');
        if (await menu.isVisible()) await menu.click();
        problems.push(...(await cutOff(page)).map((p) => `${path}: ${p}`));
        // WCAG 1.4.12: what a reader with dyslexia sets in the browser.
        await page.evaluate(() => {
          for (const el of document.querySelectorAll<HTMLElement>('body *')) {
            for (const [name, value] of [['line-height', '1.5'], ['letter-spacing', '.12em'], ['word-spacing', '.16em']]) {
              el.style.setProperty(name, value, 'important');
            }
          }
        });
        problems.push(...(await cutOff(page)).map((p) => `${path}, spaced: ${p}`));
        if (await tooWide(page) > 0) problems.push(`${path}: scrolls sideways`);
        const lines = await page.locator('.kop nav a').evaluateAll((links) => links.filter((a) => a.getClientRects().length)
          .map((a) => Math.round(a.getBoundingClientRect().height / parseFloat(getComputedStyle(a).lineHeight))));
        if (lines.some((n) => n > 2)) problems.push(`${path}: a menu item on more than one line (${lines})`);   // (padding is 1)
      }
      expect(problems).toEqual([]);
    });
  });
}

test('F01-X10 forced colours (Windows high contrast): the controls keep their outline and their state', async ({ browser }) => {
  await inContext(browser, { viewport: { width: 1280, height: 900 }, forcedColors: 'active' }, async (page) => {
    await page.goto('/');
    const bare = await page.evaluate(() => [...document.querySelectorAll<HTMLElement>('button, a.knop, summary')]
      .filter((el) => el.getClientRects().length)
      .filter((el) => { const s = getComputedStyle(el); return s.borderStyle === 'none' && s.outlineStyle === 'none' && s.textDecorationLine === 'none'; })
      .map((el) => `${el.tagName} ${el.innerText.slice(0, 40)}`));
    expect(bare.filter((b) => !b.startsWith('SUMMARY')), 'buttons without an edge').toEqual([]);
  });
});
