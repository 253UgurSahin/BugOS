# Inspect: the BugOS website (http://localhost:8080)

Date: 2026-12-23   Pages: 3   Mode: own app (active checks allowed)
Verdict: healthy (0 critical, 0 high, 0 medium, 1 low)

## Summary

The website is fast, works without scripts, without a mouse and on every width from 320 px, and it loads nothing from other companies.
A visitor finds the download in two clicks, in English and in Dutch, and reads next to the button what happens to Windows and to their
files. One small thing is left, and it waits for the web address of the site: only then can the pages name their own full address for
search engines and for links that people share.

## What was checked

- Pages: /, /nl.html and /404.html, each with headers.py, pagecheck.py, getpage.py and untrusted.py; trackers.py on the folder website/:
  no known third-party service in the code. The page's own Content-Security-Policy lets the browser load from the site itself only, and
  the walk saw no request that it had to refuse.
- Browser walk: download BugOS Switch or an .iso in 2 clicks (Download in the header, then the button); change the language in 1; from
  the page for a wrong address back to the start in 1. Phone width (390 px, and 14 widths from 320 px): no sideways scrolling.
  Keyboard only: every stop is visible, in view and ringed, and Tab goes the same way back. There is no cookie banner, because the
  site sets no cookies; the choice for light or dark stays in the browser.
- Words: read by first-time visitors in both languages; what they stumbled over is B644 to B655 in bugs.md, all repaired.
- Active checks: /.env, /.git/HEAD, /.git/config, /backup.zip and a path outside the folder all give 404. The site has no form, no
  sign-in and no server code, so there is nothing to fill in, to sign in to or to try passwords on.
- untrusted.py marks "Developer mode" three times on / as text that could give an AI orders: it is the name of a page in BugOS's own
  Settings. The other hit is the button "Pick yesterday", hidden until the demo needs it.
- pagecheck.py also asks for things on /404.html that such a page must not have, so they are not findings: it stays out of the search
  results (noindex, medium in the script) and has no picture or text for sharing, because nobody shares a wrong address.

## Findings

### I001 [low] The pages do not name their own full address (canonical link)
where: /, /nl.html (and /404.html, where it is not needed: that page asks search engines to stay away)
why:   copies of a page with something after the question mark compete with it in search results
fix:   fill in the address in tools/website/site.json as soon as the site has one, then run tools/website/build.py: it writes the canonical links, the links between the languages and the full address of the picture for shared links by itself
effort: S

## Not checked

- Lighthouse: not run. It is not installed here, and downloading it needs the owner's yes. Its parts were checked another way:
  accessibility with axe in every state of the page, speed with the budget of the walk, best practices and SEO with the scripts above.
- The real web host: there is none yet. headers.py was run against Python's test server, which sends no security headers and tells its
  version (2 medium, 4 low, all about that server). The headers for the real host stand in website/.htaccess, and the
  Content-Security-Policy is also in the page itself, where F01-N3 checks it.
- /.htaccess can be read on the test server; Apache itself never serves files that begin with .ht.
