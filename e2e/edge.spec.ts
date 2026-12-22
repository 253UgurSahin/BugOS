// Level-4 edge cases for the BugOS website (website/), from ../forge-check/edge.example.spec.ts.
// The site has no data forms, no accounts and no service worker, so the form helpers of the example
// (empty, long, HTML or SQL input, double submit, expired session) have nothing to run on. What it
// does have: the light/dark switch, the phone menu, the light/dark slider, the "pick yesterday"
// demo and the questions. Those get the level-4 cases: keyboard only (Tab, Shift+Tab, Enter, Space,
// Escape, the arrow keys, a focus ring you can see), a slow network, a 390 px phone and the names a
// screen reader reads. Case IDs: F01 is the website flow, K = keyboard, E = edge, A = accessibility,
// P = PWA. A case that fails leaves forge-work/test/evidence/<case>.png.
//
// Run from e2e/:  FORGE_BASE_URL=http://localhost:8080 npx playwright test edge --project=chromium
// Selectors are roles and labels, never CSS classes.
import { test, expect, type Locator, type Page, type Route } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import * as fs from 'fs';
import * as path from 'path';

const BASE_URL = process.env.FORGE_BASE_URL || 'http://localhost:8080';
test.use({ baseURL: BASE_URL, reducedMotion: 'reduce' }); // no smooth scrolling: focus lands in view at once

// forge-work/ is in the project root: one folder up when this runs from e2e/.
const WORK = process.env.FORGE_WORK
  || [path.resolve('forge-work'), path.resolve('..', 'forge-work')].find((dir) => fs.existsSync(dir))
  || path.resolve('..', 'forge-work');
const EVIDENCE = path.join(WORK, 'test', 'evidence');
const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const PAGES = ['/', '/nl.html', '/404.html'];

// ---- The helpers (from edge.example.spec.ts) ----

// Run one case; when it fails, save a full-page screenshot as evidence and fail as usual.
async function withEvidence(page: Page, caseId: string, steps: () => Promise<void>) {
  try {
    await steps();
  } catch (error) {
    fs.mkdirSync(EVIDENCE, { recursive: true });
    const file = path.join(EVIDENCE, `${caseId.replace(/[^\w-]/g, '-')}.png`);
    await page.screenshot({ path: file, fullPage: true }).catch(() => {});
    throw error;
  }
}

// Every request waits this long first, like a weak phone connection. Returns a function that
// makes the network fast again.
async function slowNetwork(page: Page, delayMs = 1_500) {
  const handler = async (route: Route) => {
    await new Promise((resolve) => setTimeout(resolve, delayMs));
    await route.continue().catch(() => {}); // the page may have moved on
  };
  await page.route('**/*', handler);
  return () => page.unroute('**/*', handler);
}

// A 5xx answer, an uncaught script error or a console error is a crash, whatever the case tests.
function watchForCrashes(page: Page) {
  const crashes: string[] = [];
  page.on('pageerror', (error) => crashes.push(`page error: ${error.message}`));
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.text().startsWith('Failed to load resource')) {
      crashes.push(`console error: ${message.text()}`);
    }
  });
  page.on('response', (response) => {
    if (response.status() >= 500) crashes.push(`${response.status()} on ${response.url().split('?')[0]}`);
  });
  return crashes;
}

// ---- Keyboard helpers ----

type Focused = { tag: string; name: string; ring: boolean; inView: boolean; visible: boolean } | null;

// What has the focus now, and whether the user can see where it is: an outline or a box-shadow on
// the element itself, or, for a control drawn invisibly over a custom look (the slider), on the
// sibling that draws it.
async function focused(page: Page): Promise<Focused> {
  return page.evaluate(() => {
    const element = document.activeElement as HTMLElement | null;
    if (!element || element === document.body) return null;
    const shows = (node: Element) => {
      const style = getComputedStyle(node);
      return (style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0) || style.boxShadow !== 'none';
    };
    const own = getComputedStyle(element);
    const drawnElsewhere = parseFloat(own.opacity) === 0;
    const ring = drawnElsewhere
      ? Array.from(element.parentElement?.children ?? []).some((node) => node !== element && shows(node))
      : shows(element);
    const box = element.getBoundingClientRect();
    return {
      tag: element.tagName.toLowerCase(),
      name: (element.getAttribute('aria-label') || element.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 60),
      ring: ring && element.matches(':focus-visible'),
      inView: box.bottom > 0 && box.top < window.innerHeight && box.right > 0 && box.left < window.innerWidth,
      visible: box.width > 0 && box.height > 0 && own.visibility !== 'hidden',
    };
  });
}

// Press Tab (or Shift+Tab) until the focus is on `target`, at most `max` times. Fails when it never
// gets there: a control the keyboard cannot reach.
async function tabTo(page: Page, target: Locator, max = 120, key = 'Tab') {
  for (let i = 0; i < max; i++) {
    await page.keyboard.press(key);
    if (await target.evaluate((element) => element === document.activeElement)) return i + 1;
  }
  throw new Error(`${key} never reached ${target}`);
}

async function expectFocusRing(page: Page) {
  const now = await focused(page);
  expect(now, 'nothing has the focus').not.toBeNull();
  expect(now!.visible, `${now!.name}: focused but not visible`).toBe(true);
  expect(now!.inView, `${now!.name}: focused but off screen`).toBe(true);
  expect(now!.ring, `${now!.name}: no visible focus ring`).toBe(true);
}

// The accessible name and role of one element, from Playwright's ARIA snapshot.
async function roleAndName(locator: Locator) {
  const first = (await locator.ariaSnapshot()).split('\n')[0];
  const match = first.match(/^- (\w+)(?: "((?:[^"\\]|\\.)*)")?/);
  return { role: match?.[1] ?? '', name: (match?.[2] ?? '').replace(/\\"/g, '"') };
}

const THEME_BUTTON = /^(Dark|Light)$/; // the switch is named by its visible word

let crashes: string[] = [];
test.beforeEach(({ page }) => { crashes = watchForCrashes(page); });
test.afterEach(() => { expect(crashes).toEqual([]); });

test.describe('F01 keyboard only', () => {
  test('F01-K1 the light/dark switch: Tab reaches it, Enter and Space switch it, Shift+Tab goes back', async ({ page }) => {
    await withEvidence(page, 'F01-K1', async () => {
      await page.emulateMedia({ colorScheme: 'light' });
      await page.goto('/');
      const html = page.locator('html');
      const button = page.getByRole('button', { name: THEME_BUTTON });
      const steps = await tabTo(page, button, 15);
      expect(steps, 'the switch is one of the first stops in the header').toBeLessThanOrEqual(12);
      await expectFocusRing(page);
      await expect(button).toHaveAccessibleName('Dark');
      await page.keyboard.press('Enter');
      await expect(html).toHaveAttribute('data-theme', 'dark');
      await expect(button).toHaveAccessibleName('Light'); // it now offers the other one
      await expect(button).toBeFocused();
      await page.keyboard.press('Space');
      await expect(html).toHaveAttribute('data-theme', 'light');
      await expectFocusRing(page);
      // Shift+Tab goes back to the control before it (the language link), not to the page top.
      await page.keyboard.press('Shift+Tab');
      await expect(page.getByRole('banner').getByRole('link', { name: /Nederlands/ })).toBeFocused();
      await expectFocusRing(page);
    });
  });

  test('F01-K2 the light/dark slider: Tab reaches it, the arrow keys, Home and End move it, with a ring', async ({ page }) => {
    await withEvidence(page, 'F01-K2', async () => {
      await page.goto('/');
      const slider = page.getByRole('slider', { name: 'Light or dark' });
      await tabTo(page, slider);
      await expectFocusRing(page);
      await expect(slider).toHaveValue('50');
      await page.keyboard.press('ArrowRight');
      await page.keyboard.press('ArrowRight');
      expect(Number(await slider.inputValue())).toBeGreaterThan(50);
      await page.keyboard.press('Home');
      await expect(slider).toHaveValue('0');
      await page.keyboard.press('End');
      await expect(slider).toHaveValue('100');
      await page.keyboard.press('ArrowLeft');
      expect(Number(await slider.inputValue())).toBeLessThan(100);
      // The picture follows the slider: the split line sits where the value says.
      const position = await slider.evaluate((element) =>
        getComputedStyle(element.parentElement!).getPropertyValue('--pos').trim());
      expect(position).toBe(`${await slider.inputValue()}%`);
      await page.keyboard.press('Shift+Tab');
      expect(await slider.evaluate((element) => element === document.activeElement)).toBe(false);
    });
  });

  test('F01-K3 the "pick yesterday" demo with Enter and Space only: the focus follows, the result is read out', async ({ page }) => {
    await withEvidence(page, 'F01-K3', async () => {
      await page.goto('/');
      const wrong = page.getByRole('button', { name: 'Pretend something goes wrong' });
      const back = page.getByRole('button', { name: 'Pick yesterday' });
      const live = page.locator('[aria-live="polite"]').filter({ hasText: 'Boot menu' });
      await tabTo(page, wrong);
      await expectFocusRing(page);
      await page.keyboard.press('Enter');
      await expect(live).toContainText('Oops! After the update, the printer stopped working.');
      await expect(back).toBeFocused(); // the focus moves to the one thing to do now
      await expectFocusRing(page);
      await page.keyboard.press('Space');
      await expect(live).toContainText('Fixed! Your computer is exactly like it was yesterday.');
      const again = page.getByRole('button', { name: 'One more time' });
      await expect(again).toBeFocused();
      await expectFocusRing(page);
      await expect(back).toBeHidden();
      await page.keyboard.press('Enter');
      await expect(live).toContainText('Everything works.');
      await expect(wrong).toBeFocused();
      // Escape has nothing to close here and must not lose the focus.
      await page.keyboard.press('Escape');
      await expect(wrong).toBeFocused();
    });
  });

  test('F01-K4 the phone menu: Enter opens it, Tab goes into it, Escape closes it and gives the focus back', async ({ page }) => {
    await withEvidence(page, 'F01-K4', async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto('/');
      const menu = page.getByRole('button', { name: 'Menu' });
      const nav = page.getByRole('navigation', { name: 'Main menu' });
      await tabTo(page, menu, 10);
      await expectFocusRing(page);
      await expect(nav.getByRole('link').first()).toBeHidden(); // closed: its links are no tab stops
      await page.keyboard.press('Enter');
      await expect(menu).toHaveAttribute('aria-expanded', 'true');
      await expect(nav.getByRole('link', { name: 'The story' })).toBeVisible();
      // The menu's first link has the focus now, or is the very next Tab stop (it sits before the
      // button in the page, so without help the next stop would be the page below the menu).
      const first = nav.getByRole('link', { name: 'The story' });
      if (!(await first.evaluate((element) => element === document.activeElement))) await page.keyboard.press('Tab');
      await expect(first).toBeFocused();
      await expectFocusRing(page);
      await page.keyboard.press('Tab');
      await expect(nav.getByRole('link', { name: 'Apps' })).toBeFocused();
      await page.keyboard.press('Escape');
      await expect(menu).toHaveAttribute('aria-expanded', 'false');
      await expect(nav.getByRole('link').first()).toBeHidden();
      await expect(menu).toBeFocused();
      // Enter on a menu link goes there and closes the menu.
      await page.keyboard.press('Enter');
      if (!(await first.evaluate((element) => element === document.activeElement))) await page.keyboard.press('Tab');
      await page.keyboard.press('Tab');
      await expect(nav.getByRole('link', { name: 'Apps' })).toBeFocused();
      await page.keyboard.press('Enter');
      await expect(page).toHaveURL(/#apps$/);
      await expect(menu).toHaveAttribute('aria-expanded', 'false');
    });
  });

  test('F01-K5 the questions open with Enter and close with Space, with a ring', async ({ page }) => {
    await withEvidence(page, 'F01-K5', async () => {
      await page.goto('/');
      const question = page.getByText('What if an update goes wrong?', { exact: true });
      await tabTo(page, question);
      await expectFocusRing(page);
      const details = page.locator('details').filter({ has: question });
      await page.keyboard.press('Enter');
      await expect(details).toHaveAttribute('open', '');
      await expect(page.getByText('Then you pick yesterday\'s version when you start up.')).toBeVisible();
      await page.keyboard.press('Space');
      await expect(details).not.toHaveAttribute('open', '');
    });
  });

  for (const width of [1440, 390]) {
    test(`F01-K6 Tab through the whole page at ${width} px: every stop visible, in view and ringed, no trap, Shift+Tab the same way back`, async ({ page }) => {
      await withEvidence(page, `F01-K6-${width}`, async () => {
        await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
        await page.goto('/');
        const forward: string[] = [];
        const problems: string[] = [];
        for (let i = 0; i < 200; i++) {
          await page.keyboard.press('Tab');
          const now = await focused(page);
          if (!now) break; // past the last stop: the focus left the page
          const id = await page.evaluate(() => {
            const element = document.activeElement!;
            return Array.from(document.querySelectorAll('*')).indexOf(element).toString();
          });
          if (forward.includes(id)) { problems.push(`trap: ${now.name} again after ${forward.length} stops`); break; }
          forward.push(id);
          if (!now.visible || !now.inView) problems.push(`${now.tag} "${now.name}" focused but not on screen`);
          if (!now.ring) problems.push(`${now.tag} "${now.name}" has no visible focus ring`);
        }
        expect(problems).toEqual([]);
        expect(forward.length, 'too few tab stops: the walk stopped early').toBeGreaterThan(30);
        // And back: Shift+Tab from past the end visits the same stops in the reverse order.
        const backward: string[] = [];
        for (let i = 0; i < forward.length; i++) {
          await page.keyboard.press('Shift+Tab');
          backward.push(await page.evaluate(() =>
            Array.from(document.querySelectorAll('*')).indexOf(document.activeElement!).toString()));
        }
        expect(backward).toEqual([...forward].reverse());
      });
    });
  }
});

test.describe('F01 network, phone and PWA', () => {
  test('F01-E8 slow network (1.5 s per request): text shows before the fonts, the switch works, nothing jumps', async ({ page }) => {
    await withEvidence(page, 'F01-E8', async () => {
      const fast = await slowNetwork(page, 1_500);
      const started = Date.now();
      await page.goto('/', { waitUntil: 'domcontentloaded', timeout: 30_000 });
      // The heading is readable as soon as the HTML is in (font-display: swap), not after the fonts.
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 2_500 });
      expect(Date.now() - started, 'the first text took too long on a slow line').toBeLessThan(6_000);
      // The switch works before the pictures are in: its script is inline.
      const button = page.getByRole('button', { name: THEME_BUTTON });
      await button.click();
      await expect(page.locator('html')).toHaveAttribute('data-theme', /dark|light/);
      await page.waitForLoadState('load', { timeout: 45_000 });
      // Pictures and fonts that came in late did not make the page jump (every image has a size).
      const shift = await page.evaluate(() => new Promise<number>((resolve) => {
        let total = 0;
        new PerformanceObserver((list) => {
          for (const entry of list.getEntries() as any[]) if (!entry.hadRecentInput) total += entry.value;
        }).observe({ type: 'layout-shift', buffered: true });
        setTimeout(() => resolve(total), 300);
      }));
      expect(shift, 'layout shift on a slow network').toBeLessThanOrEqual(0.1);
      await fast();
    });
  });

  test('F01-P1 not a PWA: no service worker, the manifest opens in the browser (offline is not applicable)', async ({ page }) => {
    await withEvidence(page, 'F01-P1', async () => {
      await page.goto('/');
      await page.waitForLoadState('networkidle');
      const workers = await page.evaluate(async () =>
        ('serviceWorker' in navigator ? (await navigator.serviceWorker.getRegistrations()).length : 0));
      expect(workers, 'a service worker registered: then the offline cases apply').toBe(0);
      const manifest = await (await page.request.get('/site.webmanifest')).json();
      expect(manifest.display).toBe('browser');
      expect(await page.content()).not.toContain('serviceWorker');
    });
  });

  test('F01-E10 phone width (390 px): no sideways scroll, the open menu fits and is not covered, the slider drags', async ({ page }) => {
    await withEvidence(page, 'F01-E10', async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto('/');
      const height = await page.evaluate(() => document.documentElement.scrollHeight);
      for (let y = 0; y <= height; y += 700) await page.evaluate((top) => window.scrollTo(0, top), y);
      await page.waitForLoadState('networkidle');
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
      await page.evaluate(() => window.scrollTo(0, 0));

      await page.getByRole('button', { name: 'Menu' }).click();
      const links = page.getByRole('navigation', { name: 'Main menu' }).getByRole('link');
      expect(await links.count()).toBeGreaterThan(3);
      for (const link of await links.all()) {
        await expect(link).toBeInViewport();
        const box = (await link.boundingBox())!;
        expect(box.height, `${await link.innerText()}: tap target`).toBeGreaterThanOrEqual(24);
        const onTop = await link.evaluate((element) => {
          const r = element.getBoundingClientRect();
          return element.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2));
        });
        expect(onTop, `${await link.innerText()} is covered`).toBe(true);
      }
      await page.getByRole('button', { name: 'Menu' }).click();

      // The slider follows a finger (a drag), not only the keyboard.
      const slider = page.getByRole('slider', { name: 'Light or dark' });
      await slider.scrollIntoViewIfNeeded();
      const box = (await slider.boundingBox())!;
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width * 0.15, box.y + box.height / 2, { steps: 5 });
      await page.mouse.up();
      expect(Number(await slider.inputValue())).toBeLessThan(30);

      // The demo's buttons fit the screen in both states.
      const wrong = page.getByRole('button', { name: 'Pretend something goes wrong' });
      await wrong.scrollIntoViewIfNeeded();
      await wrong.click();
      const back = page.getByRole('button', { name: 'Pick yesterday' });
      await expect(back).toBeInViewport({ ratio: 1 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    });
  });
});

test.describe('F01 screen reader labels', () => {
  for (const target of PAGES) {
    test(`F01-A1 ${target}: every link, button and slider has a name that contains its visible label; axe light and dark`, async ({ page }) => {
      await withEvidence(page, `F01-A1-${target.replace(/\W+/g, '') || 'home'}`, async () => {
        await page.goto(target);
        const problems: string[] = [];
        const controls = [
          ...(await page.getByRole('link').all()), ...(await page.getByRole('button').all()),
          ...(await page.getByRole('slider').all()),
        ];
        expect(controls.length).toBeGreaterThan(0);
        for (const control of controls) {
          const { role, name } = await roleAndName(control);
          // (Without soft hyphens: nobody sees those, and Playwright leaves them out of the name.)
          const shown = (await control.innerText().catch(() => '')).replace(/\u00ad/g, '').trim().replace(/\s+/g, ' ');
          if (!name.trim()) problems.push(`${role} with no name: ${(await control.evaluate((e) => e.outerHTML)).slice(0, 80)}`);
          // WCAG 2.5.3 Label in Name: what you see is part of what a screen reader or voice control hears.
          if (shown && /\p{L}/u.test(shown) && !name.toLowerCase().includes(shown.toLowerCase())) {
            problems.push(`${role} shows "${shown}" but is named "${name}"`);
          }
        }
        // Pictures: every image a screen reader meets has a text, or is hidden from it.
        const unnamedImages = await page.evaluate(() => Array.from(document.images)
          .filter((image) => !image.hasAttribute('alt') && !image.closest('[aria-hidden="true"]'))
          .map((image) => image.getAttribute('src')));
        if (unnamedImages.length) problems.push(`images with no alt: ${unnamedImages.join(', ')}`);
        expect(problems).toEqual([]);

        for (const scheme of ['light', 'dark'] as const) {
          await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
          const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
          expect(axe.violations.map((v) => `${scheme} ${v.id}: ${v.nodes.map((n) => String(n.target)).join(', ')}`)).toEqual([]);
        }
      });
    });
  }

  // B639: the name of the light/dark slider was only there for a screen reader. Plain rule 4: a field has a label that everybody sees.
  for (const target of PAGES) {
    test(`F01-A3 ${target}: every field has a label that you can see, and a screen reader says the same`, async ({ page }) => {
      await withEvidence(page, `F01-A3-${target.replace(/\W+/g, '') || 'home'}`, async () => {
        await page.goto(target);
        const fields = await page.locator('input:not([type=hidden]), select, textarea').all();
        for (const field of fields) {
          const label = page.locator(`label[for="${await field.getAttribute('id')}"]`);
          await label.scrollIntoViewIfNeeded();
          await expect(label).toBeVisible();
          const box = (await label.boundingBox())!;
          expect(box.width * box.height, 'large enough to read').toBeGreaterThan(400);
          await expect(field).toHaveAccessibleName((await label.innerText()).trim(), { ignoreCase: true });
          await label.click();
          await expect(field, 'a click on the label goes to the field').toBeFocused();
        }
        if (target !== '/404.html') expect(fields.length).toBeGreaterThan(0);
      });
    });
  }

  test('F01-A2 the states a click opens pass axe too: the phone menu open, the demo broken, a question open', async ({ page }) => {
    await withEvidence(page, 'F01-A2', async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto('/');
      await page.getByRole('button', { name: 'Menu' }).click();
      let axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
      expect(axe.violations.map((v) => `menu open ${v.id}: ${v.nodes.map((n) => String(n.target)).join(', ')}`)).toEqual([]);
      await page.getByRole('button', { name: 'Menu' }).click();
      const wrong = page.getByRole('button', { name: 'Pretend something goes wrong' });
      await wrong.scrollIntoViewIfNeeded();
      await wrong.click();
      await page.getByText('Is BugOS safe?', { exact: true }).click();
      for (const scheme of ['light', 'dark'] as const) {
        await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
        axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
        expect(axe.violations.map((v) => `${scheme} ${v.id}: ${v.nodes.map((n) => String(n.target)).join(', ')}`)).toEqual([]);
      }
      // The broken state is announced: its message sits in a polite live region.
      await expect(page.locator('[aria-live="polite"]').filter({ hasText: 'the printer stopped working' })).toHaveCount(1);
    });
  });
});
