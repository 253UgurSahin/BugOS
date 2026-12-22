"""Web links while nobody chose a default browser (the program bugos-open-link, B428).

Without it KDE took the app for HTML files for them: the Text editor showed the code of the page. It is the last choice
for http and https (/etc/xdg/kde-mimeapps.list), so a browser that somebody chose never comes here. A browser that is
just installed works at once: the link goes on to it. Without a browser there is one question, with the way to the Store.

Its launcher has no MimeType line, because then every list of apps for a web link would offer it."""

from __future__ import annotations

import sys
import syslog
from urllib.parse import urlsplit

import bugos_config as bi
import bugos_open_with
from bugos_base import start, t
from bugos_desktop import lees_bureaublad

NAME = "bugos-open-link"
LAUNCHER = f"{NAME}.desktop"


def host(address: str) -> str:
    """The site of a web address, or "" when it is no address that BugOS opens as a link: only http and https."""
    if any(c < " " or c == "\x7f" for c in address):
        return ""
    try:
        parts = urlsplit(address)
        return (parts.hostname or "") if parts.scheme in ("http", "https") else ""
    except ValueError:
        return ""


def _is_browser(desktop_id: str) -> bool:
    """Not every app that opens web links is a browser: a video downloader says it too."""
    entry = lees_bureaublad(path) if (path := bugos_open_with.desktop_path(desktop_id)) else None
    return entry is not None and "WebBrowser" in entry["Desktop Entry"].get("Categories", "").split(";")


def installed_browser() -> str:
    """The app that gets the links while nobody chose one (its .desktop file): the browser picked in Welcome, else a
    browser, else another app that opens web links. "" when there is none."""
    apps = [app for app, _name in bi.apps_voor("internet")]
    if len(apps) < 2:
        return "".join(apps)
    picked = bi.draai("bugos-browser", "status", timeout=5)[1].strip() + ".desktop"
    return picked if picked in apps else next(filter(_is_browser, apps), apps[0])


def question(address: str):
    """The window when there is no browser: get one, or wait for the one that is being installed."""
    from bugos_shell import VraagDialoog
    coming = bi.draai("bugos-browser", "installing", timeout=5)[1].strip()
    if coming:
        d = VraagDialoog(None, t("{} wordt geïnstalleerd", "{} is being installed").format(coming),
                         t("Open de link opnieuw als dat klaar is.", "Open the link again when that's done."),
                         t("OK", "OK"))
        d.nee.hide()
        return d
    d = VraagDialoog(None, t("Je hebt een browser nodig om deze link te openen",
                             "You need a browser to open this link"), host(address),
                     t("Browser downloaden", "Get a browser"))
    d.accepted.connect(lambda: start("bugos-store", "--zoek", "browser"))

    def another(args: list[str]) -> None:
        if site := host("".join(args[:1])):
            d.uitleg.setText(site)
    d.tweede_start = another   # another link while the question is open (bugos_ui.luister)
    return d


def main(args: list[str]) -> int:
    if len(args) != 1 or not host(args[0]):
        syslog.openlog(NAME, 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING, f"refused: {len(args)} argument(s), not one web address")
        print(f"{NAME}: https://...", file=sys.stderr)
        return 2
    if (app := installed_browser()) and bugos_open_with.launch(app, args[0]):
        return 0
    from bugos_ui import maak_app, uitvoeren
    qapp = maak_app(NAME, NAME, [NAME, *args], een_keer=True)
    d = question(args[0])
    d.finished.connect(qapp.quit)
    return uitvoeren(qapp, d)
