// F01-W: where two visitors of 75 got stuck on the website (the plain walk of December 2026, B644 to B655). They had only
// pictures of the page and three questions: what is this, can my computer do it, and what do I do now?
// Case IDs come from forge-work/test-plan.md. Every case runs on the English and on the Dutch page.
import { test, expect, type Page } from '@playwright/test';
import { existsSync } from 'node:fs';
import { join } from 'node:path';

const BASE_URL = process.env.FORGE_BASE_URL || 'http://localhost:8080';
test.use({ baseURL: BASE_URL, contextOptions: { reducedMotion: 'reduce' } });

const PAGES = [
  {
    lang: 'en', path: '/',
    example: /example/i, buttons: /^(Back|Next)$/, install: /Install BugOS/, removes: /removes Windows/,
    undo: /Undo everything/, undoOnly: /does not bring Windows back/, wayBack: /^Can I go back to Windows/, files: /^What happens to my photos/,
    beta: /still in development/, onlyOne: /Only have this one\?.*USB stick/, intro: /in place of Windows, or next to it/,
    doubleClick: /double-click "([^"]+)"/g, startHere: 'Start here', byHand: /without BugOS Switch/, print: /print window/i, welcome: /BugOS Welcome, step/,
    oldWords: [/Passwords never do\b/, /from your old computer/, /last night/],
  },
  {
    lang: 'nl', path: '/nl.html',
    example: /voorbeeld/i, buttons: /^(Terug|Volgende)$/, install: /BugOS installeren/, removes: /verwijdert Windows/,
    undo: /Alles terugdraaien/, undoOnly: /haalt Windows niet terug/, wayBack: /^Kan ik later terug naar Windows/, files: /^Wat gebeurt er met mijn foto/,
    beta: /nog in ontwikkeling/, onlyOne: /Heb je alleen deze\?.*USB-stick/, intro: /in plaats van Windows, of ernaast/,
    doubleClick: /dubbelklik op "([^"]+)"/g, startHere: 'Begin hier', byHand: /zonder BugOS Switch/, print: /afdrukvenster/i, welcome: /BugOS Welkom, stap/,
    oldWords: [/van je oude computer/, /annacht/],
  },
];

const top = async (page: Page, locator: ReturnType<Page['locator']>) => {
  const box = await locator.boundingBox();
  expect(box).not.toBeNull();
  return box! as { x: number; y: number; width: number; height: number };
};

for (const p of PAGES) {
  test(`F01-W1 the window of BugOS Switch says that it is an example, and has no buttons (${p.lang})`, async ({ page }) => {
    await page.goto(p.path);
    const figure = page.locator('#overstappen').getByRole('figure');
    await expect(figure).toHaveCount(1);
    const caption = figure.locator('figcaption');
    await expect(caption).toBeVisible();
    await expect(caption).toHaveText(p.example);
    // First the word "example", then the window with the green ticks.
    const [words, picture] = [await top(page, caption), await top(page, figure.getByRole('img').first())];
    expect(words.y + words.height).toBeLessThanOrEqual(picture.y);
    await expect(figure.getByText(p.buttons)).toHaveCount(0);
  });

  test(`F01-W2 the steps from Windows go on until BugOS is installed (${p.lang})`, async ({ page }) => {
    await page.goto(p.path);
    const section = page.locator('#overstappen');
    const steps = section.getByRole('list').first().getByRole('listitem');
    await expect(steps).toHaveCount(6);
    await expect(steps.nth(4)).toContainText('F12');
    await expect(steps.last()).toContainText(p.install);
    await expect(section.getByRole('heading', { level: 2 })).not.toContainText(/four|vier/i);
  });

  test(`F01-W3 it says what happens to Windows and to your files, and how to go back (${p.lang})`, async ({ page }) => {
    await page.goto(p.path);
    const section = page.locator('#overstappen');
    await expect(section.getByRole('list').first().getByRole('listitem').last()).toContainText(p.removes);
    await expect(section.getByText(p.undoOnly)).toBeVisible();
    // "Undo everything" is about what came along. It never sounds as if it brings Windows back.
    for (const text of await page.getByText(p.undo).allInnerTexts()) expect(text).not.toMatch(/the way it was|zoals het was/);
    for (const question of [p.wayBack, p.files]) {
      const summary = page.locator('#vragen').getByText(question);
      await expect(summary).toBeVisible();
      await summary.click();
      await expect(summary.locator('..').getByRole('paragraph')).toContainText('Windows');
    }
  });

  test(`F01-W4 the warning stands above the button, with a way out for one computer (${p.lang})`, async ({ page }) => {
    await page.goto(p.path);
    for (const id of ['#overstappen', '#download']) {
      const warning = page.locator(id).getByText(p.beta);
      await expect(warning).toBeVisible();
      await expect(warning).toHaveText(p.onlyOne);
      const button = page.locator(id).getByRole('link', { name: /BugOS Switch/ }).first();
      expect((await top(page, warning)).y).toBeLessThan((await top(page, button)).y);
    }
  });

  test(`F01-W5 the first screen says what BugOS is: in place of Windows, or next to it (${p.lang})`, async ({ page }) => {
    for (const [width, height] of [[390, 844], [1440, 900]]) {
      await page.setViewportSize({ width, height });
      await page.goto(p.path);
      const intro = page.locator('main').getByText(p.intro).first();
      await expect(intro).toBeVisible();
      const box = await top(page, intro);
      expect(box.y + box.height).toBeLessThanOrEqual(height);
    }
  });

  test(`F01-W6 one download says "start here", the .iso files say what they are for (${p.lang})`, async ({ page }) => {
    await page.goto(p.path);
    await expect(page.getByText(p.startHere, { exact: true })).toHaveCount(1);
    const section = page.locator('#download');
    for (const name of [/\(\.iso\)$/]) {
      const links = section.getByRole('link', { name });
      await expect(links).toHaveCount(2);
      for (const link of await links.all()) await expect(link.locator('..')).toContainText(p.byHand);
    }
  });

  test(`F01-W7 a picture that looks like a real window says that it is an example (${p.lang})`, async ({ page }) => {
    await page.goto(p.path);
    for (const name of [p.print, p.welcome]) {
      const figure = page.getByRole('figure').filter({ has: page.getByRole('img', { name }) }).filter({ has: page.locator('figcaption') });
      const caption = figure.locator('figcaption');
      await expect(caption).toBeVisible();
      await expect(caption).toHaveText(p.example);
    }
  });

  test(`F01-W9 small words that the visitors stumbled over (${p.lang})`, async ({ page }) => {
    await page.goto(p.path);
    const text = await page.locator('body').innerText();
    for (const words of p.oldWords) expect(text).not.toMatch(words);
  });

  test(`F01-W10 next to each download of BugOS Switch stands which file to open, by its real name (${p.lang})`, async ({ page }) => {
    await page.goto(p.path);
    for (const part of ['#overstappen .knoppen', '#download .optie']) {
      const place = page.locator(part).filter({ has: page.locator('a.knop[href$="BugOS-Switch.zip"]') });
      await expect(place).toHaveCount(1);
      const names = [...(await place.innerText()).matchAll(p.doubleClick)].map((m) => m[1]);
      expect(names, `no file to double-click in ${part}`).toHaveLength(1);
      // Windows hides the ending. "BugOS-Switch" (.ps1) opens as text in Notepad: only the .bat starts the program.
      expect(existsSync(join(__dirname, '..', 'windows-switch', `${names[0]}.bat`)), `there is no "${names[0]}.bat" in the zip file`).toBe(true);
    }
    const tops = await page.locator('#download .opties a.knop').evaluateAll((all) => all.map((a) => Math.round(a.getBoundingClientRect().top)));
    expect(tops).toHaveLength(3);
    expect(new Set(tops).size, `the three buttons are not on one line: ${tops}`).toBe(1);
  });
}
