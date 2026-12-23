#!/usr/bin/env python3
"""Test van de catalogus van de Winkel (store.json), de websites als app (webapps.json, bugos_webapps) en de pagina AI.

Wat we nagaan:
  - store.json: elke app een echt app-id (één keer), een naam en een Nederlandse en Engelse uitleg; elk onderwerp
    bestaat, en heeft een lijnicoon dat er echt is; het onderwerp 'ai' met minstens 6 apps; Aanbevolen met 8 tot 12;
    geen app die op Flathub 'end-of-life' is (ook niet in alternatives.txt en overstap-apps.json); en de apps waar
    andere tests op rekenen (Firefox, VLC bij Aanbevolen en Muziek, Steam bij Gamen, ...);
  - webapps.json: elke regel komt door de controle van bugos_webapps, elk adres werkt met het echte bugos-webapp (met
    een nep-browser), en voor elk pictogram tekent tools/icons/apps.py echt een tegel;
  - bugos_webapps in een tijdelijke thuismap: staat / aan / uit / bijwerken, en rare sleutels, adressen en teksten;
  - Mijn apps (bugos_alle_apps): een website als app staat erbij en is te verwijderen;
  - de pagina AI in de Winkel: bovenaan de websites (Installeren, of Verwijderen en Openen), daaronder de AI-apps;
  - the Google page of the Store: Google's web apps (and Gemini, also on the AI page) as rows with Install, or Remove
    and Open, like Microsoft 365; below them Chrome, Android Studio and Earth Pro as cards; the Store search finds
    web apps ('gmail', 'drive', 'docs', 'youtube');
  - op een scherm van 1280 x 800 bij 75, 100, 125 en 150 %, in het Nederlands en het Engels: geen onderwerp van de
    Winkel (en ook 'Mijn apps' niet) schuift opzij, nergens is tekst afgeknipt of een knop te smal (de regels van
    T-FIT in tools/test_native_layout.py, dat de Winkel alleen bij 'Aanbevolen' in het Engels bekijkt);
  - the same in half of that screen (640 px, the Windows key and the left arrow), also with Large text, and in the narrowest
    window that shows the whole sidebar (B669);
  - every page of the Store says what it is in one line, in both languages (CLAUDE.md, B057);
  - on the cards you can read what an app does and where it comes from, at every size (B700).

Er verandert niets aan je computer: alles gebeurt in een tijdelijke map, zonder internet en zonder flatpak.
Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_store_catalogus.py
"""

from __future__ import annotations

import configparser
import importlib.machinery
import importlib.util
import json
import os
import re
import string
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
DATA = ROOT / "system_files" / "usr" / "share" / "bugos"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SCALES = ("0.75", "1", "1.25", "1.5")
TALEN = ("nl_NL.UTF-8", "en_US.UTF-8")
SCHERM = (1280, 800)
# Zoals tools/test_native_layout.py: de taakbalk (48) en de titelbalk van KWin (30) gaan van de schermhoogte af.
TAAKBALK, TITELBALK = 48, 30

# Ids die op Flathub 'end-of-life' zijn of hernoemd (nagekeken 2026-11-30 met de Flathub-API: /appstream, /eol/rebase
# en /eol/message), plus apps waarvan de runtime 'end-of-life' is. Die mogen nergens meer in BugOS staan: de Winkel
# zou ze nog aanbieden, en ze krijgen geen beveiligingsupdates meer.
EOL = {
    "org.mozilla.Thunderbird": "end-of-life; Mozilla brengt hem nu uit als org.mozilla.thunderbird",
    "com.github.iwalton3.jellyfin-media-player": "end-of-life; nu org.jellyfin.JellyfinDesktop",
    "net.minetest.Minetest": "end-of-life; nu org.luanti.luanti",
    "io.crow_translate.CrowTranslate": "end-of-life; nu org.kde.CrowTranslate",
    "io.github.abb128.LiveCaptions": "bestaat niet meer; nu net.sapples.LiveCaptions",
    "com.skype.Client": "end-of-life: Skype stopte in mei 2025",
    "io.github.eneshecan.WhatsAppForLinux": "van Flathub gehaald; ZapZap is de WhatsApp-app",
    "edu.mit.Scratch": "uit 2020, runtime end-of-life; TurboWarp is de Scratch-app",
    "net.mkiol.SpeechNote": "runtime end-of-life (flatpak waarschuwt bij installeren)",
    # Checked 2026-12-17 with tools/check_store_sources.py (Flathub /eol/message).
    "io.github.shiftey.Desktop": "end-of-life; Flathub points to org.desktop_plus.desktop-plus",
    "com.sublimetext.three": "end-of-life; Sublime HQ publishes com.sublimehq.SublimeText",
}
# Programma's die in BugOS zelf zitten: alternatives.txt mag daarnaar wijzen, ook al staan ze niet in de Winkel.
# BugOS's own apps (bugos-teksteditor, bugos-pdf, bugos-uitpakken, ...) are in the image itself, not in the Store.
INGEBOUWD = {"org.kde.ark", "org.kde.kwrite"} | {
    p.stem for p in (ROOT / "system_files/usr/share/applications").glob("bugos-*.desktop")}

TMP = Path(tempfile.mkdtemp(prefix="bugos-store-catalogus-"))
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


def laad_winkel(naam: str = "bugos_winkel_catalogus"):
    """bugos-store als module. Met de modules uit deze map: de Winkel zet zelf /usr/lib/bugos/python vooraan in het
    zoekpad, en op een computer met BugOS zou de test dan stilletjes de geïnstalleerde (oude) modules gebruiken.
    Daarom een kopie met dit pad (zoals tools/test_programmas.py)."""
    kopie = TMP / "bugos-store"
    if not kopie.exists():
        kopie.write_text((BIN / "bugos-store").read_text(encoding="utf-8").replace("/usr/lib/bugos/python", str(PY)),
                         encoding="utf-8")
    lader = importlib.machinery.SourceFileLoader(naam, str(kopie))
    spec = importlib.util.spec_from_loader(naam, lader)
    m = importlib.util.module_from_spec(spec)
    sys.modules[naam] = m
    lader.exec_module(m)
    return m


def omgeving(thuis: Path, taal: str) -> dict:
    """Wat elk proces met de Winkel nodig heeft (vóór Qt geladen wordt): een eigen thuismap, de voorbeeldstand (geen
    flatpak, geen lijst van Flathub), webapps.json uit deze map, en de taal."""
    (thuis / ".config").mkdir(parents=True, exist_ok=True)
    return {
        "HOME": str(thuis), "XDG_CONFIG_HOME": str(thuis / ".config"), "XDG_DATA_HOME": str(thuis / ".local/share"),
        "XDG_CACHE_HOME": str(thuis / ".cache"), "XDG_DATA_DIRS": str(thuis / "sys-share"),
        "BUGOS_INSTELLINGEN_VOORBEELD": "1", "BUGOS_MEERDERE": "1", "BUGOS_THEMA": "licht",
        "BUGOS_LETTERS": str(ROOT / "system_files/usr/share/fonts/bugos"),
        "BUGOS_WEBAPPS": str(DATA / "webapps.json"),
        # Jan staat er al: dan heeft één AI-kaart 'Geïnstalleerd' met Verwijderen en Openen (de breedste kaart).
        "BUGOS_GEINSTALLEERD": "ai.jan.Jan",
        "LC_ALL": taal, "LANG": taal,
    }


# ===================================================================== schermtest (in een eigen proces) ===

def pas() -> int:
    """(In een eigen proces: QT_SCALE_FACTOR kan maar één keer per proces.) De Winkel op een scherm van 1280 x 800 bij
    de schaal en taal van dit proces. Elk onderwerp uit store.json en 'Mijn apps' langs, met de regels van T-FIT;
    drukt 'PAS <onderwerp> <wat>' af als iets niet past, en 'AI ...' met wat er op de pagina AI staat."""
    import bugos_webapps
    # Twee websites al in het startmenu: dan staan beide soorten knoppen op de pagina (Installeren, en Verwijderen
    # met Openen), en staan ze in Mijn apps.
    for sleutel in ("chatgpt", "claude"):
        bugos_webapps.aan(sleutel)
    winkel = laad_winkel()
    import bugos_ui
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import (
        QAbstractItemView, QAbstractScrollArea, QApplication, QLabel, QPushButton, QWidget,
    )

    if "--large" in sys.argv:
        bugos_ui.letter_schaal = lambda _f: 1.5   # the largest letters that BugOS has
    bugos_ui.maak_app("bugos-store", "bugos-store", ["bugos-store"])
    v = winkel.Winkel(winkel.lees_catalogus(DATA / "store.json"))
    bugos_ui.pas_in_scherm(v)   # zoals bugos_ui.uitvoeren(): het venster past op het scherm, met zijn titelbalk
    v.show()
    widths = [v.width()]
    if "--half" in sys.argv:
        v.setMinimumSize(0, 0)   # KWin does not look at it either when it puts a window in half of the screen
        widths = [SCHERM[0] // 2, bugos_ui.px(248) + bugos_ui.px(getattr(v, "page_least", 505))]

    def wacht(ms: int = 150) -> None:
        lus = QEventLoop()
        QTimer.singleShot(ms, lus.quit)
        lus.exec()
        QApplication.processEvents()

    def kijk(staat: str) -> None:
        """Dezelfde regels als kijk() in tools/test_native_layout.py (T-FIT)."""
        wacht()
        scherm = v.screen() or QApplication.primaryScreen()
        fout = []
        if v.width() > scherm.geometry().width() or v.height() > scherm.geometry().height() - TAAKBALK - TITELBALK:
            fout.append(f"venster {v.width()}x{v.height()}")
        for x in v.findChildren(QWidget):
            if not x.isVisible() or x.visibleRegion().isEmpty():
                continue
            if isinstance(x, QAbstractScrollArea) and not isinstance(x, QAbstractItemView):
                if x.horizontalScrollBar().maximum() > 1:
                    fout.append(f"schuift opzij {x.horizontalScrollBar().maximum()} px ({type(x).__name__})")
            elif isinstance(x, QLabel) and x.text() and x.wordWrap() and (x.pixmap() is None or x.pixmap().isNull()):
                if x.heightForWidth(x.width()) > x.height() + 1:
                    fout.append(f"tekst afgeknipt {x.text()[:40]!r}")
            elif isinstance(x, QPushButton) and x.text() and x.sizeHint().width() > x.width() + 1:
                fout.append(f"knop te smal {x.text()[:40]!r} {x.width()}<{x.sizeHint().width()}")
        for f in fout:
            print(f"PAS {staat} {f}", flush=True)

    def long_texts() -> None:
        """Every page in a window of 1200 px: prints 'LONG <page> <text>' for an explaining text that takes more than
        one line there. The description of an app (a card or a row) and a message are something else."""
        import bugos_android
        import bugos_store_drivers
        bugos_android.is_er, bugos_android.is_klaar = lambda: True, lambda: False   # Android, not set up yet
        bugos_store_drivers.DriverBeheer.controleer = lambda *_a: None   # no fwupdmgr and rpm-ostree of this computer
        other = (winkel.AppKaart, winkel.LokaleKaart, bugos_ui.Rij, winkel.Banner)
        v.resize(1200, v.height())
        for i in range(v.lijst.count()):
            v.lijst.setCurrentRow(i)
            wacht(50)
            for x in v.scroll.widget().findChildren(QLabel):
                if len(x.text()) < 60 or not x.wordWrap() or not x.isVisible():
                    continue
                up = x.parentWidget()
                while up is not None and not isinstance(up, other):
                    up = up.parentWidget()
                if up is None and x.heightForWidth(x.width()) > 1.5 * x.fontMetrics().lineSpacing():
                    print(f"LONG {v.lijst.sleutel(i)} {x.text()}", flush=True)

    rijen = {v.lijst.sleutel(i): i for i in range(v.lijst.count())}
    onderwerpen = [c["id"] for c in v.cat["categorieen"]] + ["_google", "_mijn"]
    cards, cut, origin = 0, [], []   # B700
    for width, sleutel in [(w, s) for w in widths for s in onderwerpen]:
        v.resize(width, v.height())
        if sleutel not in rijen:
            print(f"PAS {sleutel} staat niet in de zijbalk", flush=True)
            continue
        v.lijst.setCurrentRow(rijen[sleutel])
        # Ook onderaan kijken: een kaart die te breed is, valt soms pas op als hij in beeld komt.
        kijk(sleutel)
        for card in v.kaarten:
            what, *where = card.findChildren(winkel.EenRegel)
            cards += 1
            cut += [x.text() for x in [what] if x.text() != x.volle]
            origin += [x.text() for x in where if x.text() != x.volle]
        balk = v.scroll.verticalScrollBar()
        balk.setValue(balk.maximum())
        kijk(sleutel + "@onder")
        if sleutel == "ai" and width == widths[0]:
            web = [r for k in v.lokaal_kaarten for r in k.findChildren(winkel.AppRij)]
            knoppen = ",".join("+".join(b.text() for b in r.acties) for r in web)
            print(f"AI {len(web)} websites, {len(v.kaarten)} kaarten, {v.kolommen} kolommen; knoppen: {knoppen}",
                  flush=True)
        if sleutel == "_google" and width == widths[0]:
            web = [r for k in v.lokaal_kaarten for r in k.findChildren(winkel.AppRij)]
            print(f"GOOGLE {len(web)} websites, {len(v.kaarten)} cards, {v.kolommen} columns", flush=True)
    print("CUT", json.dumps([cards, cut, origin]), flush=True)
    # Search results with web apps above the cards (searching 'google' finds the web apps and Chrome, Earth Pro).
    v.zoek.setText("google")
    wacht(400)
    kijk("search:google")
    print(f"SEARCH {len([r for k in v.lokaal_kaarten for r in k.findChildren(winkel.AppRij)])} websites", flush=True)
    if os.environ.get("QT_SCALE_FACTOR") == "1" and "--half" not in sys.argv:
        long_texts()
    print("KLAAR", flush=True)
    sys.stdout.flush()
    os._exit(0)   # niet wachten op draadjes van de Winkel die nog lopen: die doen er hier niet toe


def kind(schaal: str, taal: str, *extra: str) -> list[str]:
    """Draai pas() in een eigen proces, op een eigen scherm van 1280 x 800 (offscreen met een configfile)."""
    sleutel = f"{schaal}{''.join(extra)}-{taal[:2]}"
    thuis = TMP / f"thuis-{sleutel}"
    conf = TMP / f"scherm-{sleutel}.json"
    conf.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": SCHERM[0], "height": SCHERM[1],
                                             "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    env = dict(os.environ)
    env.pop("LANGUAGE", None)
    env.update(omgeving(thuis, taal))
    env.update(QT_QPA_PLATFORM=f"offscreen:configfile={conf}", QT_SCALE_FACTOR=schaal, PYTHONDONTWRITEBYTECODE="1")
    try:
        p = subprocess.run([sys.executable, __file__, "--pas", *extra], env=env, capture_output=True, text=True,
                           timeout=300, cwd=str(TMP))
        regels = p.stdout.splitlines()
        if p.returncode != 0 or "KLAAR" not in regels:
            regels.append(f"PAS proces stopte met code {p.returncode}: {p.stderr.strip()[-600:]}")
    except subprocess.TimeoutExpired:
        regels = ["PAS proces bleef hangen (300 s)"]
    return regels


if len(sys.argv) > 1 and sys.argv[1] == "--pas":
    sys.exit(pas())

# Dit proces: een eigen thuismap en Nederlands, vóórdat er ook maar één module van BugOS geladen wordt. bugos_base
# kiest de taal (t()) bij het laden; daarna zou de Winkel hier Engels praten en kloppen de knopteksten niet.
THUIS = TMP / "thuis"
os.environ.pop("LANGUAGE", None)
os.environ.update(omgeving(THUIS, "nl_NL.UTF-8"))

# ============================================================================================= store.json ===
CAT = json.loads((DATA / "store.json").read_text(encoding="utf-8"))
APPS = CAT["apps"]
CATS = CAT["categorieen"]
import bugos_apps  # noqa: E402

sys.path.insert(0, str(ROOT / "tools" / "design"))
from tokens import LIJN  # noqa: E402  (de lijnicoontjes uit bugos_ui, gelezen zonder Qt)

_ids = [a["id"] for a in APPS]
_dubbel = sorted({i for i in _ids if _ids.count(i) > 1})
_raar = [i for i in _ids if not bugos_apps.APP_ID.match(i)]
klopt(not _dubbel and not _raar and len(_ids) >= 100,
      f"store.json: {len(_ids)} apps, elk id één keer en een echt app-id (anders installeert de Winkel niets) "
      f"(dubbel: {_dubbel}, raar: {_raar})")
_cat_ids = [c["id"] for c in CATS]
_cat_fout = [c.get("id") for c in CATS
             if not c.get("id") or c["id"].startswith("_") or not c.get("nl") or not c.get("en")
             or not str(c.get("icoon", "")).startswith("lijn:") or c["icoon"][5:] not in LIJN]
klopt(len(set(_cat_ids)) == len(_cat_ids) and not _cat_fout and _cat_ids[0] == "aanbevolen",
      f"store.json: elk onderwerp één keer, met een Nederlandse en Engelse naam en een lijnicoon dat er echt is "
      f"(een onbekend 'lijn:' wordt een leeg vakje); Aanbevolen is het eerste ({_cat_fout})")
klopt("ai" in _cat_ids[:3] and next(c for c in CATS if c["id"] == "ai")["icoon"] == "lijn:ai" and "ai" in LIJN,
      f"store.json: het onderwerp AI staat hoog in de zijbalk, met het eigen lijnicoon 'ai' ({_cat_ids[:3]})")
_app_fout = []
for a in APPS:
    naam, nl, en, cats = a.get("naam", ""), a.get("nl", ""), a.get("en", ""), a.get("cat", [])
    teksten = [naam, nl, en] + ([a["naam_en"]] if "naam_en" in a else [])
    if not (naam and nl and en and cats) or any(t_ != t_.strip() or "\n" in t_ for t_ in teksten):
        _app_fout.append((a["id"], "naam, nl, en en cat moeten er zijn (één regel)"))
    elif len(naam) > 20:
        # Een kaart breekt de naam niet af (AppKaart): een lange naam maakt de kaart en de hele kolom breder.
        _app_fout.append((a["id"], f"naam te lang ({len(naam)})"))
    elif max(len(nl), len(en)) > 90:
        _app_fout.append((a["id"], "uitleg te lang (hoogstens twee regels op een kaart)"))
    elif set(cats) - set(_cat_ids) or len(set(cats)) != len(cats):
        _app_fout.append((a["id"], f"onbekend of dubbel onderwerp {cats}"))
klopt(not _app_fout, f"store.json: elke app een korte naam, een Nederlandse en Engelse uitleg en bestaande "
                     f"onderwerpen ({_app_fout[:5]})")
_per = {c: [a["id"] for a in APPS if c in a["cat"]] for c in _cat_ids}
klopt(all(_per[c] for c in _cat_ids), f"store.json: geen leeg onderwerp ({[c for c in _cat_ids if not _per[c]]})")
klopt(len(_per["ai"]) >= 6, f"store.json: the subject AI has at least 6 apps (only well-known ones; the web apps are on that page too) ({len(_per['ai'])})")
klopt(8 <= len(_per["aanbevolen"]) <= 12,
      f"store.json: Aanbevolen heeft 8 tot 12 apps (de eerste pagina; niet te kort, niet eindeloos) "
      f"({len(_per['aanbevolen'])})")
klopt("org.kde.gwenview" not in _per["aanbevolen"] and "org.kde.okular" not in _per["aanbevolen"],
      "store.json: niet bij Aanbevolen wat BugOS zelf al klaarzet (standaard-apps.txt: Gwenview, Okular)")
_eol = {i: r for i, r in EOL.items() if i in _ids}
klopt(not _eol, f"store.json: geen app die op Flathub 'end-of-life' is ({_eol})")
# Ook de lijsten die naar de Winkel verwijzen: een Windows-installatie (alternatives.txt) of een programma van je oude
# pc (overstap-apps.json) mag nooit uitkomen bij een app die Flathub niet meer bijwerkt.
_alt = [r.split("|")[2].strip() for r in (DATA / "alternatives.txt").read_text(encoding="utf-8").splitlines()
        if r.strip() and not r.startswith("#") and r.count("|") >= 2]
_over = [r["id"] for r in json.loads((DATA / "overstap-apps.json").read_text(encoding="utf-8"))["apps"] if r.get("id")]
_eol_elders = sorted((set(_alt) | set(_over)) & set(EOL))
klopt(not _eol_elders, f"alternatives.txt en overstap-apps.json: geen app die 'end-of-life' is ({_eol_elders})")
_alt_vreemd = sorted(set(_alt) - set(_ids) - INGEBOUWD)
klopt(not _alt_vreemd, f"alternatives.txt: elke app staat in de Winkel of zit in BugOS zelf ({_alt_vreemd})")
# Niet hard: BugOS Switch opent de Winkel op elke app van Flathub. Maar een app uit de selectie heeft een BugOS-uitleg
# en installeert met één klik; dus zeggen we het als er een niet in staat.
_niet_in = sorted(set(_over) - set(_ids))
if _niet_in:
    print(f"LET OP overstap-apps.json noemt apps die niet in store.json staan: {_niet_in}")
klopt("org.mozilla.thunderbird" in _ids and "org.mozilla.thunderbird" in _alt and "org.mozilla.thunderbird" in _over,
      "Thunderbird: overal het id van Mozilla zelf (org.mozilla.thunderbird)")
# De apps waar andere tests op rekenen (tools/test_native_store.py, test_os_apps.py, test_settings.py): hier op één
# plek, met de reden, zodat wie de catalogus verandert het meteen ziet.
_vlc = next((a for a in APPS if a["id"] == "org.videolan.VLC"), {"cat": []})
_plek = {i: _ids.index(i) if i in _ids else -1 for i in ("org.mozilla.firefox", "org.libreoffice.LibreOffice",
                                                         "org.videolan.VLC")}
klopt("org.mozilla.firefox" in _ids and {"muziek", "aanbevolen"} <= set(_vlc["cat"])
      and "com.valvesoftware.Steam" in _per["gamen"] and "com.rtosta.zapzap" in _ids
      and "org.kde.kcalc" not in _ids
      and "io.bassi.Amberol" not in _ids and "org.kde.skanpage" not in _ids
      and 0 <= _plek["org.mozilla.firefox"] < _plek["org.libreoffice.LibreOffice"] < _plek["org.videolan.VLC"],
      "store.json: wat andere tests verwachten (Firefox; VLC bij Muziek en Aanbevolen; Steam bij Gamen; ZapZap; "
      "'Calculator'; Firefox, LibreOffice, VLC in die volgorde; Amberol en Skanpage juist niet: die zijn daar het "
      "voorbeeld van een app van buiten de selectie)")

# ================================================================ real apps instead of web versions ===
# The owner (2026-12): 'real downloads instead of web versions'. A website in a wrapper is only in the Store for a
# service that has no real Linux app, and then its entry says so ('web': true, 'Web app' on its card).
# Web wrappers on Flathub (checked 2026-12-19) -> why they may be in the Store. A wrapper not listed here, or listed
# without 'web': true, fails: say why there is no real app first.
WEB_WRAPPERS = {
    "com.github.IsmaelMartinez.teams_for_linux": "Microsoft Teams: Microsoft stopped Teams for Linux in 2022",
    "com.rtosta.zapzap": "WhatsApp: there is no WhatsApp app for Linux",
    "com.ktechpit.whatsie": "WhatsApp: there is no WhatsApp app for Linux (ZapZap is the one in the Store)",
}
# Wrappers of a service that has a real Linux app: never in the Store, the real app is.
WRAPPER_OF_NATIVE = {
    "io.github.spacingbat3.webcord": "com.discordapp.Discord",
    "com.github.vladimiry.ElectronMail": "me.proton.Mail",
}
# A service word in the name or id of a web entry -> the real Linux app of that service in store.json.
NATIVE_SERVICES = {
    "spotify": "com.spotify.Client", "discord": "com.discordapp.Discord", "slack": "com.slack.Slack",
    "zoom": "us.zoom.Zoom", "telegram": "org.telegram.desktop", "signal": "org.signal.Signal",
    "obsidian": "md.obsidian.Obsidian", "dropbox": "com.dropbox.Client", "proton": "me.proton.Mail",
    "bitwarden": "com.bitwarden.desktop", "steam": "com.valvesoftware.Steam", "viber": "com.viber.Viber",
    "element": "im.riot.Riot", "teamspeak": "com.teamspeak.TeamSpeak", "plex": "tv.plex.PlexDesktop",
    "chatgpt": "com.openai.ChatGPT", "claude": "com.anthropic.Claude", "perplexity": "ai.perplexity.Perplexity",
}
# Web apps (webapps.json) kept next to the real app, with the reason. Nothing else may be.
WEB_KEPT = {
    "chatgpt": "AI on the web is the owner's list of AI services (2026-11); ChatGPT Desktop for Linux is a preview",
    "claude": "AI on the web is the owner's list of AI services (2026-11); Claude Desktop is beta (no Cowork yet)",
    "perplexity": "AI on the web is the owner's list of AI services (2026-11); the desktop app is right below it",
}
_by_id_ = {a["id"]: a for a in APPS}
_web_store = [a for a in APPS if a.get("web")]
_wrap_fout = ([(a["id"], "web, but not a known wrapper of a service without a Linux app") for a in _web_store
               if a["id"] not in WEB_WRAPPERS]
              + [(i, "wrapper without 'web': true") for i in WEB_WRAPPERS if i in _ids and not _by_id_[i].get("web")])
klopt(not _wrap_fout and {a["id"] for a in _web_store} == {"com.github.IsmaelMartinez.teams_for_linux",
                                                          "com.rtosta.zapzap"}
      and all(a.get("web") is True for a in _web_store),
      f"store.json: a web wrapper only for a service without a real Linux app (Teams, WhatsApp), marked 'web' "
      f"({_wrap_fout})")
_native_fout = [(i, n) for i, n in WRAPPER_OF_NATIVE.items() if i in _ids or n not in _ids]
_ruw_web = json.loads((DATA / "webapps.json").read_text(encoding="utf-8"))["apps"]
for _naam, _sleutel, _eigen in ([(a["naam"], a["id"], a["id"]) for a in _web_store]
                                + [(w["naam"], w["sleutel"], None) for w in _ruw_web]):
    _woorden = set(re.findall(r"[a-z0-9]+", f"{_naam} {_sleutel}".lower()))
    for _woord, _echt in NATIVE_SERVICES.items():
        if _woord in _woorden and _echt in _ids and _echt != _eigen and _sleutel not in WEB_KEPT:
            _native_fout.append((_sleutel, _echt))
klopt(not _native_fout and set(WEB_KEPT) <= {w["sleutel"] for w in _ruw_web}
      and all(NATIVE_SERVICES[k] in _ids for k in WEB_KEPT),
      f"store.json and webapps.json: no web version of a service whose real Linux app is in the Store (only the "
      f"AI websites the owner listed) ({_native_fout})")
_namen = [a["naam"].casefold() for a in APPS]
_dubbel_naam = sorted({n for n in _namen if _namen.count(n) > 1})
_dubbel_kl = sorted({i for i in _ids if [x.lower() for x in _ids].count(i.lower()) > 1})
klopt(not _dubbel_naam and not _dubbel_kl,
      f"store.json: no two apps with the same name, and no id twice in other letter case ({_dubbel_naam}, "
      f"{_dubbel_kl})")
# Apps people know from Windows (the owner, 2026-12): the big names are in the Store, each in its own topic.
_WINDOWS_FAVOURITES = {
    "com.spotify.Client": "muziek", "com.discordapp.Discord": "praten", "com.valvesoftware.Steam": "gamen",
    "org.telegram.desktop": "praten", "us.zoom.Zoom": "praten", "com.slack.Slack": "praten",
    "com.visualstudio.code": "programmeren", "com.obsproject.Studio": "foto", "org.videolan.VLC": "muziek",
    "org.gimp.GIMP": "foto", "org.blender.Blender": "foto", "fr.handbrake.ghb": "foto",
    "org.libreoffice.LibreOffice": "kantoor", "org.mozilla.thunderbird": "internet",
    "com.bitwarden.desktop": "handig", "org.qbittorrent.qBittorrent": "internet", "io.github.peazip.PeaZip": "handig",
    "com.google.Chrome": "internet", "com.microsoft.Edge": "internet", "com.heroicgameslauncher.hgl": "gamen",
    "info.mumble.Mumble": "praten", "com.teamspeak.TeamSpeak": "praten", "org.flameshot.Flameshot": "foto",
    "com.ultimaker.cura": "handig", "com.google.AndroidStudio": "programmeren", "com.unity.UnityHub": "programmeren",
}
_fav_fout = [(i, c) for i, c in _WINDOWS_FAVOURITES.items() if i not in _ids or c not in _by_id_[i]["cat"]]
klopt(not _fav_fout, f"store.json: the apps people know from Windows are there, in their topic ({_fav_fout})")

# ======================================================================= Mods and Discord (wave 2) ===
import bugos_store_direct  # noqa: E402

_by_id = {a["id"]: a for a in APPS}
_mods_topic = next((c for c in CATS if c["id"] == "mods"), {})
klopt(_mods_topic == {"id": "mods", "nl": "Mods", "en": "Mods", "icoon": "lijn:vormen"}
      and _cat_ids.index("mods") == _cat_ids.index("gamen") + 1,
      f"store.json: a topic 'Mods' right after Gaming, with an existing line icon ({_mods_topic})")
_mods = _per.get("mods", [])
_MODS_WANTED = ["io.github.limo_app.limo", "moe.nomm.Nomm", "com.github.ebkr.r2modman", "com.curseforge.CurseForge",
                "com.modrinth.ModrinthApp", "net.technicpack.Launcher"]
klopt(set(_mods) == set(_MODS_WANTED) and all("gamen" in _by_id[i]["cat"] for i in _mods)
      and not set(_mods) & set(_per["aanbevolen"]),
      f"store.json: Mods has Limo, NOMM, r2modman, CurseForge, Modrinth App and Technic; every mod manager is also "
      f"under Gaming, none under Recommended ({_mods})")
klopt(not [i for i in _ids if "gale" in i.lower() or "vortex" in i.lower()]
      and "com.github.Matoking.protontricks" not in _mods and "org.prismlauncher.PrismLauncher" not in _mods,
      "store.json: no Gale (only after the Flatpak Steam check) and no Vortex (no Linux build); Protontricks and "
      "Prism Launcher stay plain Gaming apps")
_r2 = _by_id.get("com.github.ebkr.r2modman", {})
_r2r = _r2.get("direct", {}).get("resolver", {})
klopt(bugos_store_direct.is_direct(_r2) and not bugos_store_direct.problems(_r2)
      and not bugos_store_direct.fallback_only(_r2) and _r2["direct"]["format"] == "appimage"
      and _r2r == {"type": "github", "repo": "ebkr/r2modmanPlus", "asset": "^r2modman-[0-9.]+\\.AppImage$"}
      and _r2["direct"]["page"] == "https://github.com/ebkr/r2modmanPlus/releases/latest",
      f"store.json: r2modman is a direct app, the AppImage from its GitHub releases (sha256 digest checked) "
      f"({bugos_store_direct.problems(_r2) if _r2 else 'missing'})")
klopt(all(bugos_apps.APP_ID.match(i) for i in _MODS_WANTED)
      and {"io.github.limo_app.limo", "moe.nomm.Nomm"} <= set(_ids) - set(EOL)
      and not bugos_store_direct.is_direct(_by_id.get("io.github.limo_app.limo", {}))
      and not bugos_store_direct.is_direct(_by_id.get("moe.nomm.Nomm", {})),
      "store.json: Limo and NOMM come from Flathub (verified ids), not end-of-life")
_ves = _by_id.get("dev.vencord.Vesktop", {})
_dc = _by_id.get("com.discordapp.Discord", {})
klopt("aanbevolen" in _dc.get("cat", []) and _ids.index("dev.vencord.Vesktop") == _ids.index("com.discordapp.Discord") + 1
      and _ves.get("cat") == ["praten", "gamen"] and "aanbevolen" not in _ves.get("cat", [])
      and _ves.get("en") == "Discord app with per-app audio in screen sharing. Not made by Discord."
      and _ves.get("nl", "").endswith("Niet van Discord zelf.") and not bugos_store_direct.is_direct(_ves),
      f"store.json: Vesktop next to Discord, in Chat and calls and Gaming, never in Recommended; Discord stays the "
      f"default ({_ves.get('cat')}, {_ves.get('en')!r})")

# =========================================================================================== webapps.json ===
import bugos_webapps  # noqa: E402

bugos_webapps.WEBAPPS = DATA / "webapps.json"
_ruw = json.loads((DATA / "webapps.json").read_text(encoding="utf-8"))["apps"]
WEB = bugos_webapps.lees()
WEB_AI = bugos_webapps.lees("ai")
klopt(len(WEB) == len(_ruw) and [a["sleutel"] for a in WEB] == [r["sleutel"] for r in _ruw],
      f"webapps.json: elke regel komt door de controle van bugos_webapps (anders valt hij stil weg) "
      f"({len(WEB)} van {len(_ruw)})")
klopt(len(WEB_AI) >= 5 and {"chatgpt", "copilot", "gemini"} <= {a["sleutel"] for a in WEB_AI},
      f"webapps.json: minstens vijf websites op de pagina AI, met ChatGPT, Copilot en Gemini ({len(WEB_AI)})")
klopt(all(a["adres"].startswith("https://") and a["icoon"].startswith(bugos_webapps.VOORVOEGSEL) for a in WEB),
      "webapps.json: alleen https, en elk pictogram een eigen BugOS-tegel (bugos-web-...)")
# The Google page (the owner, 2026-12): Google's own web apps (groep 'google'), then Gemini, whose own page is AI
# and which is on the Google page too through 'ook'.
WEB_GOOGLE = bugos_webapps.lees("google")
GOOGLE_SLEUTELS = ["gmail", "google-drive", "google-docs", "google-sheets", "google-slides", "google-calendar",
                   "google-meet", "google-maps", "google-photos", "google-keep", "google-translate", "youtube",
                   "youtube-music"]
klopt([a["sleutel"] for a in WEB_GOOGLE] == GOOGLE_SLEUTELS + ["gemini"]
      and next(a for a in WEB if a["sleutel"] == "gemini")["groep"] == "ai",
      f"webapps.json: the Google page has Gmail, Drive, Docs ... YouTube Music, and then Gemini (its own page "
      f"stays AI) ({[a['sleutel'] for a in WEB_GOOGLE]})")
_hosts = {a["adres"].split("/")[2] for a in WEB_GOOGLE}
klopt(all(h == "google.com" or h.endswith((".google.com", ".youtube.com")) for h in _hosts)
      and len({a["adres"] for a in WEB}) == len(WEB),
      f"webapps.json: every Google web app opens a Google or YouTube address, and no two web apps the same one "
      f"({sorted(_hosts)})")
# 'ook' only names pages that exist (a page that nobody shows would hide the website without anyone noticing), and
# never the website's own page again.
_paginas = {a["groep"] for a in WEB}
_ook_fout = [(a["sleutel"], a["ook"]) for a in WEB if set(a["ook"]) - _paginas or a["groep"] in a["ook"]]
klopt({"ai", "google"} == _paginas and not _ook_fout and len(_ruw) == len(WEB),
      f"webapps.json: two pages (ai, google); 'ook' only names another page that exists ({_paginas}, {_ook_fout})")
_zoek_mist = [(w, s_) for w, s_ in (("gmail", "gmail"), ("mail", "gmail"), ("drive", "google-drive"),
                                    ("docs", "google-docs"), ("youtube", "youtube"), ("muziek", "youtube-music"),
                                    ("agenda", "google-calendar"), ("vertalen", "google-translate"))
              if w not in next(a for a in WEB if a["sleutel"] == s_)["woorden"] + [s_]]
klopt(not _zoek_mist, f"webapps.json: search words for the start menu (gmail, mail, drive, docs, youtube ...) "
                      f"({_zoek_mist})")
# Microsoft's app names are no search words of Google's apps: "word" or "excel" in the Store or the start menu must not
# lead to Google Docs or Sheets alone (the Microsoft 365 page has the real ones).
_ms_woorden = [(a["sleutel"], w) for a in WEB for w in a["woorden"]
               if a["groep"] == "google" and w in {"word", "excel", "powerpoint", "outlook", "office", "teams"}]
klopt(not _ms_woorden, f"webapps.json: Google's web apps carry no Microsoft app names as search words ({_ms_woorden})")

# Elk adres werkt met het echte bugos-webapp. Een nep-browser: geen gekozen browser en geen Flatpak-browser, dus
# bugos-webapp komt bij 'xdg-open <adres>' uit (en dat schrijven we op). Een adres dat het patroon van bugos-webapp
# niet doorkomt, komt daar nooit: dan zegt het 'Gebruik: ...' en stopt het.
NEP = TMP / "nep-bin"
NEP.mkdir()
NEP_LOG = TMP / "webapp.log"


def nep(naam: str, inhoud: str) -> None:
    (NEP / naam).write_text("#!/usr/bin/bash\n" + inhoud)
    (NEP / naam).chmod(0o755)


nep("bugos-browser", "exit 0\n")
nep("flatpak", "exit 1\n")
nep("xdg-open", 'echo "xdg-open $*" >>"$NEP_LOG"\n')


def webapp(adres: str) -> bool:
    """Opent het echte bugos-webapp dit adres (dan staat 'xdg-open <adres>' in het logboek)?"""
    NEP_LOG.write_text("")
    subprocess.run(["bash", str(BIN / "bugos-webapp"), adres], capture_output=True, text=True, timeout=30,
                   env={**os.environ, "PATH": f"{NEP}:/usr/bin:/bin", "NEP_LOG": str(NEP_LOG)})
    return NEP_LOG.read_text().strip() == f"xdg-open {adres}"


_niet_open = [a["adres"] for a in WEB if not webapp(a["adres"])]
klopt(not _niet_open, f"webapps.json: elk adres komt door het patroon van bugos-webapp en opent ({_niet_open})")
# Wat bugos_webapps doorlaat, is altijd een deelverzameling van wat bugos-webapp doorlaat: elk teken dat in een pad
# mag, in één adres achter elkaar.
_tekens = "".join(c for c in string.printable if bugos_webapps.ADRES.fullmatch(f"https://x.nl/{c}"))
klopt(webapp(f"https://x.nl/{_tekens}") and not webapp("http://x.nl/") and not webapp("https://x.nl/$(id)"),
      f"bugos_webapps is strenger dan bugos-webapp: elk teken dat het toestaat ({_tekens!r}) werkt ook daar")
_slecht = ["http://chatgpt.com/", "https://chatgpt.com/a b", "https://chatgpt.com/%u", "https://chatgpt.com/?q=1",
           "https://chatgpt.com/#x", "https://chatgpt.com/\nExec=rm -rf ~", "https://x.nl/$(id)", "https://x.nl/a'b",
           "https://x.nl/a\"b", "https://x.nl/a;b", "https://x.nl/a&b", "javascript:alert(1)", "file:///etc/passwd",
           "https://x.nl/~jan", " https://x.nl/", "https://x.nl/\\x"]
_door = [a for a in _slecht if bugos_webapps.ADRES.fullmatch(a)]
klopt(not _door, f"bugos_webapps: geen http, spaties, %, ?, #, ;, &, ~, aanhalingstekens of nieuwe regels ({_door})")

# Elk pictogram uit webapps.json tekent tools/icons/apps.py echt (met de echte Bouwer, in een tijdelijke map): de
# tegels zijn eigen tekeningen, nooit een logo. (Het thema in system_files maakt de integrator met make.py.)
sys.path.insert(0, str(ROOT / "tools" / "icons"))
import apps as icoon_apps  # noqa: E402
import base as icoon_basis  # noqa: E402

_bouwer = icoon_basis.Bouwer(uit=TMP / "iconen")
icoon_apps.maak(_bouwer)
_geschreven = {naam for (_map, naam) in _bouwer.namen}
_mist = sorted({a["icoon"] for a in WEB} - _geschreven)
klopt(not _mist and all((TMP / "iconen" / "apps/scalable" / f"{a['icoon']}.svg").is_file() for a in WEB),
      f"pictogrammen: voor elke website schrijft tools/icons/apps.py een eigen tegel ({_mist})")
# Every web app its own tile (no two alike: another colour or other letters), and the theme in system_files is
# up to date with apps.py (python3 tools/icons/make.py --alleen apps), so the Store and start menu show the tile.
_tegels = [icoon_apps.WEB.get(a["icoon"]) for a in WEB]
_thema = ROOT / "system_files/usr/share/icons/BugOS/apps/scalable"
_oud_thema = [a["icoon"] for a in WEB if not (_thema / f"{a['icoon']}.svg").is_file()
              or (_thema / f"{a['icoon']}.svg").read_text(encoding="utf-8") != icoon_apps.WEB[a["icoon"]]]
klopt(len({a["icoon"] for a in WEB}) == len(WEB) and None not in _tegels and len(set(_tegels)) == len(_tegels)
      and not _oud_thema,
      f"icons: every web app has its own, different tile, and the BugOS theme in system_files has it ({_oud_thema})")

# ============================================================================== bugos_webapps: aan, uit, bij ===
APPMAP = THUIS / ".local" / "share" / "applications"
klopt(not bugos_webapps.staat("chatgpt") and bugos_webapps.starters() == [],
      "bugos_webapps: in een lege thuismap staat er nog niets")
_pad = bugos_webapps.aan("chatgpt")
_ini = configparser.ConfigParser(interpolation=None)
_ini.optionxform = str   # hoofdletters bewaren: Exec, Comment[nl]
if _pad is not None:
    _ini.read(_pad, encoding="utf-8")
_de = _ini["Desktop Entry"] if _ini.has_section("Desktop Entry") else {}
klopt(_pad == APPMAP / "bugos-web-chatgpt.desktop" and bugos_webapps.staat("chatgpt")
      and _de.get("Exec") == "bugos-webapp https://chatgpt.com/" and _de.get("Icon") == "bugos-web-chatgpt"
      and _de.get("Name") == "ChatGPT" and _de.get("Comment[nl]") and _de.get("Categories") == "Network;"
      and "chatgpt;" in _de.get("Keywords", "") and not list(APPMAP.glob("*.nieuw")),
      f"bugos_webapps.aan: een starter in je startmenu die bugos-webapp met het adres opent ({dict(_de)})")
klopt(bugos_webapps.aan("bestaat-niet") is None and bugos_webapps.aan("../../x") is None
      and bugos_webapps.starter("../x") is None and bugos_webapps.starter("-x") is None
      and bugos_webapps.uit("../../.bashrc") is False
      and sorted(p.name for p in APPMAP.iterdir()) == ["bugos-web-chatgpt.desktop"],
      "bugos_webapps: een onbekende of rare sleutel wordt nooit een starter of een bestandsnaam")
# bijwerken: een starter van een oudere BugOS (een ander adres) wordt zoals nu; een tweede keer verandert er niets;
# een website die je niet had (of weghaalde), komt niet vanzelf; een starter van een sleutel die er niet meer is,
# blijft zoals hij is.
_pad.write_text(_pad.read_text(encoding="utf-8").replace("https://chatgpt.com/", "https://chat.openai.com/"),
                encoding="utf-8")
_oud = APPMAP / "bugos-web-oud.desktop"
_oud.write_text("[Desktop Entry]\nType=Application\nName=Oud\nExec=bugos-webapp https://oud.example/\n",
                encoding="utf-8")
_eerste, _tweede = bugos_webapps.bijwerken(), bugos_webapps.bijwerken()
klopt(_eerste and not _tweede and "Exec=bugos-webapp https://chatgpt.com/" in _pad.read_text(encoding="utf-8")
      and not bugos_webapps.staat("gemini") and "https://oud.example/" in _oud.read_text(encoding="utf-8"),
      "bugos_webapps.bijwerken: alleen bestaande starters, naar het adres van nu; weggehaalde komen niet terug")
klopt([p.name for p in bugos_webapps.starters()] == ["bugos-web-chatgpt.desktop", "bugos-web-oud.desktop"],
      "bugos_webapps.starters: ook een starter van een website die niet meer in de lijst staat (om weg te halen)")
klopt(bugos_webapps.uit("chatgpt") and not _pad.exists() and bugos_webapps.uit("chatgpt"),
      "bugos_webapps.uit: de starter is weg (en nog eens weghalen is ook goed)")
# Een kapot of half bestand: de Winkel opent gewoon, en een regel met één fout veld telt helemaal niet mee.
_lijst = TMP / "webapps-proef.json"
_goed = {"sleutel": "goed", "naam": "Goed", "adres": "https://goed.example/", "icoon": "bugos-web-goed", "groep": "ai",
         "nl": "Goed.", "en": "Good."}
_lijst.write_text(json.dumps({"apps": [
    _goed, dict(_goed),                                     # dezelfde sleutel twee keer: de eerste telt
    dict(_goed, sleutel="http", adres="http://goed.example/"),
    dict(_goed, sleutel="regel", naam="Twee\nExec=rm -rf ~"),
    dict(_goed, sleutel="schuin", nl="Een \\n in de tekst"),
    dict(_goed, sleutel="icoon", icoon="../../etc/x"),
    dict(_goed, sleutel="Hoofd"),
    dict(_goed, sleutel="leeg", en=""),
    dict(_goed, sleutel="ander", groep="iets-anders"),
    dict(_goed, sleutel="woord", woorden=["ok", "niet;goed", 3]),
    dict(_goed, sleutel="ook", groep="iets-anders", ook=["ai", "niet goed", 3]),
    dict(_goed, sleutel="ook-raar", groep="iets-anders", ook="ai"),
    "geen dict",
]}), encoding="utf-8")
_proef = bugos_webapps.lees(bestand=_lijst)
klopt([a["sleutel"] for a in _proef] == ["goed", "ander", "woord", "ook", "ook-raar"]
      and [a["sleutel"] for a in bugos_webapps.lees("ai", bestand=_lijst)] == ["goed", "woord", "ook"]
      and _proef[2]["woorden"] == ["ok"] and _proef[3]["ook"] == ["ai"] and _proef[4]["ook"] == []
      and [a["sleutel"] for a in bugos_webapps.lees("iets-anders", bestand=_lijst)] == ["ander", "ook", "ook-raar"],
      f"bugos_webapps.lees: rare regels tellen niet mee, dubbele sleutels één keer, per groep, and 'ook' puts a "
      f"website on an extra page after that page's own ones (an odd 'ook' only drops out) ({_proef})")
_lijst.write_text("{kapot", encoding="utf-8")
klopt(bugos_webapps.lees(bestand=_lijst) == [] and bugos_webapps.lees(bestand=TMP / "bestaat-niet.json") == [],
      "bugos_webapps.lees: een kapot of ontbrekend bestand is een lege lijst (geen fout)")
_oud.unlink()

# ================================================================================ Mijn apps (bugos_alle_apps) ===
import bugos_alle_apps as alle  # noqa: E402

(THUIS / "sys-share" / "applications").mkdir(parents=True)
# Een starter met dezelfde naam in een map van het systeem: die hoort niet bij 'Hoort bij BugOS'.
(THUIS / "sys-share" / "applications" / "bugos-web-chatgpt.desktop").write_text(
    "[Desktop Entry]\nType=Application\nName=ChatGPT\nExec=x\n", encoding="utf-8")
(THUIS / "sys-share" / "applications" / "org.kde.konsole.desktop").write_text(
    "[Desktop Entry]\nType=Application\nName=Konsole\nExec=konsole\n", encoding="utf-8")
bugos_webapps.aan("claude")
_lok = alle.lokale_apps(met_windows=False)
_web = [a for a in _lok if a["soort"] == "web"]
klopt([a["naam"] for a in _web] == ["Claude"] and _web[0]["verwijderbaar"] and _web[0]["sleutel"] == "claude"
      and _web[0]["icoon"] == "bugos-web-claude" and [a["naam"] for a in _lok if a["soort"] == "systeem"] == ["Konsole"]
      and _lok.index(_web[0]) < next(i for i, a in enumerate(_lok) if a["soort"] == "systeem"),
      f"Mijn apps: een website als app staat erbij (te verwijderen), vóór wat bij BugOS hoort "
      f"({[(a['soort'], a['naam']) for a in _lok]})")
klopt(alle.verwijder(_web[0]) and not bugos_webapps.staat("claude")
      and not alle.verwijder({**_web[0], "sleutel": "../../.bashrc"}),
      "Mijn apps: Verwijderen haalt alleen de starter weg (en een rare sleutel doet niets)")

# =========================================================================================== de pagina AI ===
winkel = laad_winkel()
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
gestart: list = []
winkel.start = lambda *a: gestart.append(a) or True   # de Winkel roept de module-naam start() aan


def wacht(voorwaarde, ms: int = 5000) -> bool:
    klok = QElapsedTimer()
    klok.start()
    while not voorwaarde() and klok.elapsed() < ms:
        app.processEvents()
    return bool(voorwaarde())


def even(ms: int = 50) -> None:
    wacht(lambda: False, ms)


w = winkel.Winkel(winkel.lees_catalogus(DATA / "store.json"))
w.resize(1180, 760)
w.show()
w.activateWindow()
QTest.qWaitForWindowActive(w, 2000)
_rijen = {w.lijst.sleutel(i): i for i in range(w.lijst.count())}
# Step 10 design: the sidebar is Explore, Games, Windows programs, Android apps, AI apps, Microsoft 365, My apps.
# Drivers (2026-12) comes after Microsoft 365; Google (2026-12) right after Microsoft 365; Developer tools (2026-12)
# after Google.
klopt([w.lijst.sleutel(i) for i in range(w.lijst.count()) if not w.lijst.item(i).isHidden()]
      == ["aanbevolen", "gamen", "_windows", "_android", "ai", "_m365", "_google", "programmeren", "_drivers", "_mijn"]
      and w.lijst.item(_rijen["ai"]).text() == "AI-apps"
      and w.lijst.item(_rijen["programmeren"]).text() == "Ontwikkelaarstools"
      and [w.lijst.sleutel(i) for i in range(w.lijst.count())].count("programmeren") == 1,
      "Store: the sidebar follows the step 10 design, with 'AI-apps', 'Google' right after Microsoft 365, and the "
      "'Ontwikkelaarstools' tab after Google (one row, also reached from its tile on Explore)")


def web_rijen() -> list:
    return [r for k in w.lokaal_kaarten for r in k.findChildren(winkel.AppRij)]


def rij(sleutel: str):
    naam = next(a["naam"] for a in WEB_AI if a["sleutel"] == sleutel)
    return next(r for r in web_rijen() if r.titel.text() == naam)


w.lijst.setCurrentRow(_rijen["ai"])
even()
_ai_ids = [a["id"] for a in APPS if "ai" in a["cat"]]
_houder = w.lokaal_kaarten[0] if w.lokaal_kaarten else None
# Waar staan de houder (rij, kolom, rijen, kolommen) en de eerste kaart in het raster?
_plek_houder = w.raster.getItemPosition(w.raster.indexOf(_houder)) if _houder is not None else None
_eerste = w.raster.getItemPosition(w.raster.indexOf(w.kaarten[0])) if w.kaarten else None
_koppen = [lab.text() for lab in (_houder.findChildren(QLabel) if _houder is not None else [])
           if lab.property("rol") == "kop3"]
klopt(w.kop.text() == "AI-apps" and [r.titel.text() for r in web_rijen()] == [a["naam"] for a in WEB_AI]
      and all([b.text() for b in r.acties] == ["Installeren"] for r in web_rijen())
      and _koppen == ["AI op het web", "AI-apps voor op je computer"],
      f"pagina AI: bovenaan 'AI op het web', elke website als regel met Installeren ({_koppen})")
klopt([k.app["id"] for k in w.kaarten] == _ai_ids and all(type(k) is winkel.AppKaart for k in w.kaarten)
      and len(w.lokaal_kaarten) == 1 and _plek_houder == (0, 0, 1, w.kolommen) and _eerste is not None
      and _eerste[0] == 1,
      f"pagina AI: daaronder de AI-apps als gewone kaarten, vanaf de rij onder de websites ({_plek_houder}, {_eerste})")
_copilot = next(a for a in WEB_AI if a["sleutel"] == "copilot")
rij("copilot").acties[0].click()
even()
_r = rij("copilot")
klopt(bugos_webapps.staat("copilot") and [b.text() for b in _r.acties] == ["Verwijderen", "Openen"]
      and w.melding.soort == "goed" and "startmenu" in w.melding.tekst.text()
      and any(a["soort"] == "web" and a["sleutel"] == "copilot" for a in w.lokaal),
      f"pagina AI: Installeren zet de website in je startmenu; dan Verwijderen en Openen ({w.melding.tekst.text()!r})")
# (focusWidget van het venster zelf, zoals tools/test_native_store.py: offscreen is een venster niet altijd 'actief'.)
klopt(w.focusWidget() is _r.acties[-1],
      f"pagina AI: na Installeren staat de focus op Openen van dezelfde regel (met het toetsenbord niet kwijt) "
      f"({w.focusWidget()!r})")
gestart.clear()
_r.acties[1].click()
klopt(gestart == [("bugos-webapp", _copilot["adres"])],
      f"pagina AI: Openen start de website met bugos-webapp ({gestart})")
# In Mijn apps: de website staat onder 'Ook op deze computer' (één kopje), met Verwijderen.
w.lijst.setCurrentRow(_rijen["_mijn"])
even()
_lk = [k for k in w.lokaal_kaarten if isinstance(k, winkel.LokaleKaart)]
_mijn_koppen = [k.text() for k in w.lokaal_kaarten if type(k) is winkel.QLabel]
klopt(any(k.app["naam"] == _copilot["naam"] and k.weg.isVisibleTo(w) for k in _lk)
      and _mijn_koppen.count("Ook op deze computer") == 1,
      f"Mijn apps: de website staat erbij, met Verwijderen, onder één kopje ({_mijn_koppen})")
w.lijst.setCurrentRow(_rijen["ai"])
even()
rij("copilot").acties[0].click()
even()
klopt(not bugos_webapps.staat("copilot") and [b.text() for b in rij("copilot").acties] == ["Installeren"]
      and "uit je startmenu" in w.melding.tekst.text() and not any(a["soort"] == "web" for a in w.lokaal),
      "pagina AI: Verwijderen haalt hem uit je startmenu (zonder vraag: Installeren zet hem terug)")
# Lukt schrijven niet (schijf vol): een foutmelding, geen half werk en geen crash.
_echt_aan = bugos_webapps.aan
bugos_webapps.aan = lambda s: (_ for _ in ()).throw(OSError(28, "No space left on device"))
rij("gemini").acties[0].click()
even()
bugos_webapps.aan = _echt_aan
klopt(w.melding.soort == "fout" and "lukte niet" in w.melding.tekst.text() and not bugos_webapps.staat("gemini"),
      f"pagina AI: lukt het niet (schijf vol), dan zegt de Winkel dat ({w.melding.tekst.text()!r})")
# Verwijderen vanuit Mijn apps: na de vraag van BugOS (hier: ja) is de starter weg.
bugos_webapps.aan("perplexity")
w.lokaal = alle.lokale_apps(met_windows=False)
winkel.vraag_ja = lambda *a, **k: True
w.lijst.setCurrentRow(_rijen["_mijn"])
even()
_pp = next((k for k in w.lokaal_kaarten if isinstance(k, winkel.LokaleKaart) and k.app["naam"] == "Perplexity"),
           None)
if _pp is not None:
    _pp.weg.click()
# Verwijderen gaat op de achtergrond (op_achtergrond): wachten tot de Winkel klaar is (lokaal_bezig weer leeg).
wacht(lambda: w.lokaal_bezig is None and not bugos_webapps.staat("perplexity"))
klopt(_pp is not None and not bugos_webapps.staat("perplexity")
      and not any(a["sleutel"] == "perplexity" for a in w.lokaal),
      "Mijn apps: een website verwijderen haalt hem uit je startmenu")
# Zonder webapps.json (een kapot systeem): de pagina AI opent gewoon, met alleen de apps.
bugos_webapps.WEBAPPS = TMP / "bestaat-niet.json"
w.lijst.setCurrentRow(_rijen["ai"])
even()
klopt(not web_rijen() and [k.app["id"] for k in w.kaarten] == _ai_ids,
      "pagina AI: zonder webapps.json alleen de AI-apps (de Winkel opent gewoon)")
bugos_webapps.WEBAPPS = DATA / "webapps.json"
# Zoeken op 'chatgpt' vindt Jan (de uitleg zegt 'zoals ChatGPT'), uit de BugOS-selectie.
w.zoek.setText("chatgpt")
even()
klopt("ai.jan.Jan" in [k.app["id"] for k in w.kaarten], "zoeken: 'chatgpt' vindt Jan, de AI-assistent op je eigen pc")
w.zoek.setText("")

# ======================================================================================== the Google page ===
klopt(w.lijst.item(_rijen["_google"]).text() == "Google"
      and w.lijst.item(_rijen["_google"]).data(winkel.Qt.ItemDataRole.UserRole) == "_google",
      "Google page: an entry 'Google' in the sidebar")


def google_rij(sleutel: str):
    return w._web_rijen.get(sleutel)


w.lijst.setCurrentRow(_rijen["_google"])
even()
_google_ids = [a["id"] for a in APPS if a["id"].startswith("com.google.")]
_houder = w.lokaal_kaarten[0] if w.lokaal_kaarten else None
_plek_houder = w.raster.getItemPosition(w.raster.indexOf(_houder)) if _houder is not None else None
_eerste = w.raster.getItemPosition(w.raster.indexOf(w.kaarten[0])) if w.kaarten else None
_koppen = [lab.text() for lab in (_houder.findChildren(QLabel) if _houder is not None else [])
           if lab.property("rol") == "kop3"]
klopt(w.kop.text() == "Google" and [r.titel.text() for r in web_rijen()] == [a["naam"] for a in WEB_GOOGLE]
      and list(w._web_rijen) == [a["sleutel"] for a in WEB_GOOGLE]
      and all([b.text() for b in r.acties] == ["Installeren"] for r in web_rijen())
      and _koppen == ["Apps van Google op het web", "Apps van Google voor op je computer"],
      f"Google page: Google's web apps (and Gemini) as rows with Install, under a heading ({_koppen})")
klopt(sorted(_google_ids) == ["com.google.AndroidStudio", "com.google.Chrome", "com.google.EarthPro"]
      and [k.app["id"] for k in w.kaarten] == _google_ids and all(type(k) is winkel.AppKaart for k in w.kaarten)
      and len(w.lokaal_kaarten) == 1 and _plek_houder == (0, 0, 1, w.kolommen) and _eerste is not None
      and _eerste[0] == 1,
      f"Google page: below the web apps Chrome, Android Studio and Earth Pro as normal cards, from the row under them "
      f"({[k.app['id'] for k in w.kaarten]}, {_plek_houder}, {_eerste})")
_gmail = next(a for a in WEB_GOOGLE if a["sleutel"] == "gmail")
google_rij("gmail").acties[0].click()
even()
_r = google_rij("gmail")
_starter = APPMAP / "bugos-web-gmail.desktop"
klopt(bugos_webapps.staat("gmail") and [b.text() for b in _r.acties] == ["Verwijderen", "Openen"]
      and w.kop.text() == "Google" and w.melding.soort == "goed" and "Gmail" in w.melding.tekst.text()
      and "Exec=bugos-webapp https://mail.google.com/\n" in _starter.read_text(encoding="utf-8")
      and "Icon=bugos-web-gmail\n" in _starter.read_text(encoding="utf-8")
      and "mail;" in _starter.read_text(encoding="utf-8")
      and any(a["soort"] == "web" and a["sleutel"] == "gmail" for a in w.lokaal),
      f"Google page: Install puts Gmail in your start menu (its own tile, search word 'mail'); then Remove and "
      f"Open ({w.melding.tekst.text()!r})")
klopt(w.focusWidget() is _r.acties[-1],
      f"Google page: after Install the focus is on Open of the same row ({w.focusWidget()!r})")
gestart.clear()
_r.acties[1].click()
klopt(gestart == [("bugos-webapp", _gmail["adres"])], f"Google page: Open starts Gmail with bugos-webapp ({gestart})")
google_rij("gmail").acties[0].click()
even()
klopt(not bugos_webapps.staat("gmail") and [b.text() for b in google_rij("gmail").acties] == ["Installeren"]
      and "uit je startmenu" in w.melding.tekst.text() and not any(a["soort"] == "web" for a in w.lokaal),
      "Google page: Remove takes Gmail out of your start menu (no question: Install puts it back)")
# Gemini is on both pages: one starter, so installed on the Google page it is installed on the AI page too.
google_rij("gemini").acties[0].click()
even()
w.lijst.setCurrentRow(_rijen["ai"])
even()
klopt(bugos_webapps.staat("gemini") and [b.text() for b in rij("gemini").acties] == ["Verwijderen", "Openen"],
      "Google page: Gemini installed there is installed on the AI page too (the same starter)")
rij("gemini").acties[0].click()
even()
klopt(not bugos_webapps.staat("gemini"), "AI page: removing Gemini there works as before")


# The Store search finds web apps: as rows above the cards, with the same buttons.
def zoek_web(zoek: str) -> list[str]:
    w.zoek.setText(zoek)
    even()
    return list(w._web_rijen)


_gevonden = {z: zoek_web(z) for z in ("gmail", "drive", "docs", "youtube", "agenda", "chatgpt")}
klopt(_gevonden["gmail"] == ["gmail"] and _gevonden["drive"] == ["google-drive"]
      and _gevonden["docs"] == ["google-docs"] and _gevonden["youtube"] == ["youtube", "youtube-music"]
      and _gevonden["agenda"] == ["google-calendar"] and _gevonden["chatgpt"] == ["chatgpt"],
      f"search: 'gmail', 'drive', 'docs', 'youtube', 'agenda' and 'chatgpt' find their web apps ({_gevonden})")
zoek_web("google")
_houder = w.lokaal_kaarten[0] if w.lokaal_kaarten else None
_plek_houder = w.raster.getItemPosition(w.raster.indexOf(_houder)) if _houder is not None else None
_kaart_rijen = {w.raster.getItemPosition(w.raster.indexOf(k))[0] for k in w.kaarten}
klopt(set(GOOGLE_SLEUTELS + ["gemini"]) <= set(w._web_rijen) and _plek_houder == (0, 0, 1, w.kolommen)
      and {"com.google.Chrome", "com.google.EarthPro"} <= {k.app["id"] for k in w.kaarten}
      and min(_kaart_rijen, default=0) == 1,
      f"search 'google': the web apps on top, the apps (Chrome, Earth Pro) as cards below them ({_plek_houder}, "
      f"{sorted(_kaart_rijen)})")
zoek_web("gmail")
w._web_rijen["gmail"].acties[0].click()
even()
klopt(bugos_webapps.staat("gmail") and w.zoek.text() == "gmail"
      and [b.text() for b in w._web_rijen["gmail"].acties] == ["Verwijderen", "Openen"]
      and w.focusWidget() is w._web_rijen["gmail"].acties[-1],
      "search: Install on a web app in the results works there, and you stay in the results")
# 'drive': only the web app Google Drive matches (no app in store.json). With the list of Flathub here but nothing
# in it either: the Store found Google Drive itself, so no 'Nothing found'.
zoek_web("drive")
_echt_flathub, _echt_zoek_flathub = w.flathub, winkel.zoek_flathub
w.flathub = {"apps": [{"id": "org.example.Iets"}]}
winkel.zoek_flathub = lambda *a, **k: []
w.melding.zet("")
w.meer_timer.stop()
w.zoek_meer()
w.flathub, winkel.zoek_flathub = _echt_flathub, _echt_zoek_flathub
klopt(not w.kaarten and list(w._web_rijen) == ["google-drive"] and "Niets gevonden" not in w.melding.tekst.text()
      and w._niets_voor != "drive",
      f"search: a search that only finds a web app never says 'Nothing found' ({w.melding.tekst.text()!r})")
bugos_webapps.uit("gmail")
klopt(zoek_web("qqqgeenapp") == [] and not [k for k in w.lokaal_kaarten if k.findChildren(winkel.AppRij)],
      "search: no web app matches, no web apps block")
w.zoek.setText("")
w.close()

# ======================================================== past alles op 1280 x 800, 75-150 %, Nederlands en Engels ===

def readable(lines: list[str], what: str) -> None:
    """B700: with three cards next to each other nearly every description was cut after a few words ("Email and calen…")."""
    cards, cut, origin = json.loads(next((r[4:] for r in lines if r.startswith("CUT ")), "[0, [], []]"))
    klopt(cards > 100 and not cut and not origin,
          f"B700: {what}: what an app does and where it comes from can be read on its card ({len(cut)} of {cards} "
          f"descriptions cut) {cut[:3]} {origin[:2]}")


for _taal in TALEN:
    for _schaal in SCALES:
        _regels = kind(_schaal, _taal)
        _pas = [r for r in _regels if r.startswith("PAS ")]
        _ai = next((r for r in _regels if r.startswith("AI ")), "")
        # Op de pagina AI: alle websites (ChatGPT en Claude met Verwijderen+Openen, de rest Installeren) en alle apps.
        _verwacht = f"AI {len(WEB_AI)} websites, {len(_ai_ids)} kaarten"
        _google = next((r for r in _regels if r.startswith("GOOGLE ")), "")
        _zoek = next((r for r in _regels if r.startswith("SEARCH ")), "")
        klopt(_google.startswith(f"GOOGLE {len(WEB_GOOGLE)} websites, 3 cards")
              and _zoek == f"SEARCH {len([a for a in WEB if winkel.past_web(a, 'google')])} websites",
              f"{int(float(_schaal) * 100)} %, {_taal[:2]}: the Google page is complete, and search shows web apps "
              f"({_google[7:] or '-'}; {_zoek[7:] or '-'})")
        klopt(not _pas and _ai.startswith(_verwacht) and "KLAAR" in _regels,
              f"{int(float(_schaal) * 100)} %, {_taal[:2]}: elk onderwerp en Mijn apps past op 1280 x 800 (niets "
              f"schuift opzij of is afgeknipt), en de pagina AI is compleet ({_ai[3:] or '-'}) {_pas[:4]}")
        readable(_regels, f"{int(float(_schaal) * 100)} %, {_taal[:2]}")
        if _schaal == "1":
            _long = {r.split(" ", 2)[2]: r.split(" ", 2)[1] for r in _regels if r.startswith("LONG ")}   # text: page
            klopt(not _long, f"{_taal[:2]}: every page says what it is in one line ({len(_long)} texts take more: "
                             f"{[f'{page}: {text}' for text, page in _long.items()]})")
    for _extra in (("--half",), ("--half", "--large")):
        _regels = kind("1", _taal, *_extra)
        _pas = [r for r in _regels if r.startswith("PAS ")]
        klopt(not _pas and "KLAAR" in _regels,
              f"B669: {_taal[:2]}: every topic and My apps fit in half of the screen{' with Large text' if len(_extra) > 1 else ''} "
              f"and in the narrowest window with the whole sidebar ({len(_pas)}) {_pas[:4]}")
        readable(_regels, f"{_taal[:2]}, half of the screen{' with Large text' if len(_extra) > 1 else ''}")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
