"""Alle apps op deze computer die geen Flatpak zijn: voor 'Mijn apps' in de Winkel.

Zoals 'Apps' in Windows: alles wat je hebt, op één plek. Wat je kunt verwijderen heeft een knop Verwijderen; wat bij
BugOS zelf hoort (Bestanden, Instellingen, de Terminal, ...) staat er ook, maar zonder die knop.

Soorten (app['soort']):
  appimage  een Linux-programma van een website, geïnstalleerd met bugos-appimage   -> verwijderbaar
  download  a Linux program from a downloaded archive (bugos_download_apps)          -> removable
  windows   een Windows-programma (Wine, bugos-windows)                            -> verwijderbaar (eigen verwijderprogramma)
  android   een Android-app (Waydroid, bugos-android)                               -> verwijderbaar
  m365      Word, Excel, Teams ... van Microsoft 365 in je startmenu (web-apps)     -> verwijderbaar (uit het startmenu)
  web       een website als app, zoals ChatGPT (bugos_webapps, de pagina AI)        -> verwijderbaar (uit het startmenu)
  systeem   hoort bij BugOS (in /usr/share/applications)                            -> niet verwijderbaar

Elke app: {'id', 'naam', 'soort', 'icoon', 'uitleg', 'verwijderbaar', 'pad' (de starter, of ''), 'sleutel'}.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
from pathlib import Path

import bugos_desktop
import bugos_files_silent as silent
import bugos_webapps
from bugos_base import t
from bugos_desktop import lees_bureaublad, vertaald

PAKKET = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
M365_VOORVOEGSEL = "bugos-m365-"
# De starters van websites als app (bugos_webapps): niet 'van BugOS zelf', maar iets wat jij in je startmenu zette.
WEB_VOORVOEGSEL = bugos_webapps.VOORVOEGSEL


def data_map() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def systeem_mappen() -> list[Path]:
    """De mappen met de starters van BugOS zelf (niet die van Flatpak: dat zijn de 'gewone' Mijn apps)."""
    mappen = [Path(p) / "applications" for p in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
              if p and "flatpak" not in p]
    gezien, uit = set(), []
    for m in mappen:
        if m not in gezien:
            gezien.add(m)
            uit.append(m)
    return uit


def _zichtbaar(pad: Path) -> tuple[str, str] | None:
    """(naam, pictogram) van een starter die in het startmenu staat; None voor een verborgen of kapotte."""
    c = lees_bureaublad(pad)
    if c is None:
        return None
    s = c["Desktop Entry"]
    if (s.get("Type", "Application") != "Application" or s.get("NoDisplay", "").lower() == "true"
            or s.get("Hidden", "").lower() == "true" or not s.get("Exec", "").strip()):
        return None
    if s.get("OnlyShowIn") and "KDE" not in s.get("OnlyShowIn", "").split(";"):
        return None
    if "KDE" in s.get("NotShowIn", "").split(";"):
        return None
    return vertaald(s, "Name") or pad.stem, s.get("Icon", "")


# ---- what _zichtbaar() said about each starter, kept between runs ----
# A computer has a few hundred starters in /usr/share/applications (KDE's are 10-25 KB each, with every
# translation), and reading them all with configparser took some 150-300 ms. The Store does that while it opens,
# before its window shows, and then once more in the background. So the answer per starter is kept in
# ~/.cache/bugos/store-starters.json, under a hash of the file's bytes: a starter that changed (an update, your own
# copy) is read again; only the bytes are read for the rest. Not the file's time: in BugOS /usr every file has the
# same time. The key also holds your language (the name is translated) and the code that reads the starters (a
# BugOS update that changes how they are read throws the old answers away).
_STARTERS_LOCK = threading.Lock()


def _starters_cache_pad() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "bugos" / "store-starters.json"


def _starters_cache_sleutel() -> str:
    code = hashlib.blake2b(digest_size=16)
    for bron in (__file__, bugos_desktop.__file__):
        try:
            code.update(Path(bron).read_bytes())
        except OSError:
            pass
    taal = [os.environ.get(k, "") for k in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE")]
    return json.dumps([taal, code.hexdigest()])


def _starters_cache_lezen(sleutel: str) -> dict:
    try:
        cache = json.loads(_starters_cache_pad().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(cache, dict) or cache.get("sleutel") != sleutel or not isinstance(cache.get("starters"), dict):
        return {}
    return cache["starters"]


def _starters_cache_schrijven(sleutel: str, starters: dict) -> None:
    """Quietly (the cache is only a help), through a file of our own: two Store windows may write at once."""
    pad = _starters_cache_pad()
    tijdelijk = pad.with_name(f"{pad.name}.{os.getpid()}.{threading.get_ident()}")
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk.write_text(json.dumps({"sleutel": sleutel, "starters": starters}, ensure_ascii=False,
                                        separators=(",", ":")), encoding="utf-8")
        os.replace(tijdelijk, pad)
    except OSError:
        try:
            tijdelijk.unlink()
        except OSError:
            pass


def _zichtbaar_bewaard(pad: Path, oud: dict, nieuw: dict) -> tuple[str, str] | None:
    """_zichtbaar(pad), from the cache when the file has the same bytes as last time."""
    try:
        kenmerk = hashlib.blake2b(pad.read_bytes(), digest_size=16).hexdigest()
    except OSError:
        return _zichtbaar(pad)
    bewaard = oud.get(str(pad))
    if (isinstance(bewaard, list) and len(bewaard) == 2 and bewaard[0] == kenmerk
            and (bewaard[1] is None or (isinstance(bewaard[1], list) and len(bewaard[1]) == 2))):
        info = tuple(bewaard[1]) if bewaard[1] is not None else None
    else:
        info = _zichtbaar(pad)
    nieuw[str(pad)] = [kenmerk, list(info) if info is not None else None]
    return info


def systeem_apps() -> list[dict]:
    """De apps die bij BugOS horen (in het startmenu). Een starter die je zelf verborg (een eigen kopie met
    NoDisplay in ~/.local/share/applications), telt niet mee."""
    with _STARTERS_LOCK:
        sleutel = _starters_cache_sleutel()
        oud = _starters_cache_lezen(sleutel)
        nieuw: dict[str, list] = {}
        apps = _systeem_apps(oud, nieuw)
        if nieuw != oud:
            _starters_cache_schrijven(sleutel, nieuw)
    return apps


def _systeem_apps(oud: dict, nieuw: dict) -> list[dict]:
    eigen = data_map() / "applications"
    uit: dict[str, dict] = {}
    for map_ in systeem_mappen():
        try:
            bestanden = sorted(map_.glob("*.desktop"))
        except OSError:
            continue
        for pad in bestanden:
            if pad.name in uit or pad.name.startswith((M365_VOORVOEGSEL, WEB_VOORVOEGSEL, "waydroid.")):
                continue
            eigen_kopie = eigen / pad.name
            info = _zichtbaar_bewaard(eigen_kopie if silent.is_file(eigen_kopie) else pad, oud, nieuw)
            if info is None:
                uit[pad.name] = {}
                continue
            naam, icoon = info
            uit[pad.name] = {"id": f"systeem:{pad.stem}", "naam": naam, "soort": "systeem", "icoon": icoon,
                             "uitleg": t("Hoort bij BugOS", "Part of BugOS"), "verwijderbaar": False,
                             "pad": str(pad), "sleutel": pad.stem}
    return sorted((a for a in uit.values() if a), key=lambda a: a["naam"].lower())


def appimage_apps() -> list[dict]:
    try:
        import bugos_appimage
        return [{"id": f"appimage:{a['id']}", "naam": a["naam"], "soort": "appimage", "icoon": a["icoon"],
                 "uitleg": t("Linux-programma van een website (AppImage)", "Linux program from a website (AppImage)"),
                 "verwijderbaar": True, "pad": str(a["starter"]), "sleutel": a["id"]}
                for a in bugos_appimage.lijst()]
    except (ImportError, OSError):
        return []


def downloaded_apps() -> list[dict]:
    """Programs installed from a downloaded archive (bugos-download-app): removing one deletes its folder and its
    starter."""
    try:
        import bugos_download_apps
        return [{"id": f"download:{a['id']}", "naam": a["name"], "soort": "download", "icoon": a["icon"],
                 "uitleg": t("Linux-programma van een website", "Linux program from a website"),
                 "verwijderbaar": True, "pad": str(a["starter"]), "sleutel": a["id"]}
                for a in bugos_download_apps.installed()]
    except (ImportError, OSError):
        return []


def windows_apps() -> list[dict]:
    """De Windows-programma's (wine uninstaller --list). Kan een paar seconden duren: niet in het venster zelf."""
    try:
        import bugos_windows
        uit = []
        for p in bugos_windows.programmas():
            # Its own icon and its starter (to open it like from the start menu), when it has one.
            starter = bugos_windows.starter_voor(p["naam"])
            icoon = ""
            if starter is not None:
                c = lees_bureaublad(starter)
                icoon = c["Desktop Entry"].get("Icon", "").strip() if c is not None else ""
            uit.append({"id": f"windows:{p['sleutel']}", "naam": p["naam"], "soort": "windows",
                        "icoon": icoon or "bugos-exe", "uitleg": t("Windows-programma", "Windows program"),
                        "verwijderbaar": True, "pad": str(starter) if starter is not None else "",
                        "sleutel": p["sleutel"]})
        return uit
    except (ImportError, OSError, ValueError):   # ValueError: also a UnicodeDecodeError, never the whole list gone
        return []


def android_apps() -> list[dict]:
    """De Android-apps: Waydroid zet voor elke app een starter waydroid.<pakket>.desktop in je startmenu. Zo hoeft
    Android niet te draaien om te zien wat je hebt."""
    uit = []
    map_ = data_map() / "applications"
    for pad in sorted(map_.glob("waydroid.*.desktop")) if map_.is_dir() else []:
        pakket = pad.name[len("waydroid."):-len(".desktop")]
        if not PAKKET.match(pakket):
            continue
        c = lees_bureaublad(pad)
        if c is None:
            continue
        s = c["Desktop Entry"]
        # Waydroid zet bij elke start ook ~15 ingebouwde LineageOS-apps neer, met NoDisplay=true. Die horen niet
        # in 'Mijn apps': ze staan niet in je startmenu en Verwijderen kan bij een systeem-app niet.
        if s.get("NoDisplay", "").lower() == "true" or s.get("Hidden", "").lower() == "true":
            continue
        uit.append({"id": f"android:{pakket}", "naam": vertaald(s, "Name") or pakket, "soort": "android",
                    "icoon": s.get("Icon", ""), "uitleg": t("Android-app", "Android app"), "verwijderbaar": True,
                    "pad": str(pad), "sleutel": pakket})
    return sorted(uit, key=lambda a: a["naam"].lower())


def m365_apps() -> list[dict]:
    """De apps van Microsoft 365 in je startmenu (de starters bugos-m365-<sleutel>.desktop, bugos_windows.OFFICE).

    In de volgorde van de pagina Microsoft 365 in de Winkel (Word, Excel, PowerPoint, Outlook ...), niet op
    bestandsnaam: met veertien mogelijke apps kwamen anders de agenda, Clipchamp en Copilot vóór Word. Een starter die
    BugOS niet (meer) kent, komt achteraan, op naam. De naam is die uit de starter, in jouw taal (Name[nl])."""
    map_ = data_map() / "applications"
    try:
        import bugos_windows
        volgorde = {f"{M365_VOORVOEGSEL}{a.sleutel}": i for i, a in enumerate(bugos_windows.OFFICE)}
    except (ImportError, AttributeError):   # zonder bugos_windows: gewoon op naam
        volgorde = {}
    uit = []
    for pad in sorted(map_.glob(f"{M365_VOORVOEGSEL}*.desktop")) if map_.is_dir() else []:
        info = _zichtbaar(pad)
        if info is None:
            continue
        uit.append({"id": f"m365:{pad.stem}", "naam": info[0], "soort": "m365", "icoon": info[1],
                    "uitleg": t("Microsoft 365 (in je browser)", "Microsoft 365 (in your browser)"),
                    "verwijderbaar": True, "pad": str(pad), "sleutel": pad.stem})
    return sorted(uit, key=lambda a: (volgorde.get(a["sleutel"], len(volgorde)), a["naam"].lower()))


def web_apps() -> list[dict]:
    """Websites als app in je startmenu (bugos_webapps: ChatGPT, Copilot ... van de pagina AI in de Winkel), op
    naam. Ook een starter van een website die niet meer in webapps.json staat: die werkt nog, en hier kun je hem
    weghalen. 'sleutel' is de sleutel van bugos_webapps (chatgpt), niet de bestandsnaam: daarmee haalt
    bugos_webapps.uit() hem weg, en die controleert hem eerst."""
    uit = []
    for pad in bugos_webapps.starters():
        info = _zichtbaar(pad)
        if info is None:
            continue
        sleutel = pad.name[len(WEB_VOORVOEGSEL):-len(".desktop")]
        uit.append({"id": f"web:{sleutel}", "naam": info[0], "soort": "web", "icoon": info[1],
                    "uitleg": t("Website (in je browser)", "Website (in your browser)"),
                    "verwijderbaar": True, "pad": str(pad), "sleutel": sleutel})
    return sorted(uit, key=lambda a: a["naam"].lower())


def lokale_apps(met_windows: bool = True) -> list[dict]:
    """Alles behalve de Flatpaks: eerst wat je zelf installeerde (op soort), dan wat bij BugOS hoort."""
    eigen = (m365_apps() + web_apps() + appimage_apps() + downloaded_apps() + (windows_apps() if met_windows else [])
             + android_apps())
    return eigen + systeem_apps()


def open_app(app: dict) -> bool:
    """Openen zoals vanuit het startmenu."""
    from bugos_base import start
    if app["soort"] == "android":
        import bugos_android
        return bugos_android.open_app(app["sleutel"])
    if app["soort"] == "windows" and not app.get("pad"):
        return start("bugos-windows")   # no starter in the start menu: the window with your Windows programs
    if app.get("pad"):
        if shutil.which("kioclient"):
            return start("kioclient", "exec", app["pad"])
        return start("gio", "launch", app["pad"])
    return False


def verwijder(app: dict) -> bool | None:
    """Verwijderen (blokkeert: op de achtergrond aanroepen). Een Windows-programma: the uninstall window of
    bugos-windows, which asks the one question itself (None: you chose Cancel there). Een app van BugOS zelf: nooit."""
    if not app.get("verwijderbaar"):
        return False
    soort, sleutel = app["soort"], app.get("sleutel", "")
    if soort == "appimage":
        import bugos_appimage
        return bugos_appimage.verwijder(sleutel)
    if soort == "download":
        import bugos_download_apps
        return bugos_download_apps.remove(sleutel)
    if soort == "m365":
        if not sleutel.startswith(M365_VOORVOEGSEL) or "/" in sleutel:
            return False
        (data_map() / "applications" / f"{sleutel}.desktop").unlink(missing_ok=True)
        bugos_desktop.forget_startup(f"{sleutel}.desktop")
        return True
    if soort == "web":
        # Alleen de starter: je account bij de website blijft. bugos_webapps.uit() controleert de sleutel zelf
        # (nooit een '/' of '..' in een bestandsnaam).
        return bugos_webapps.uit(sleutel)
    if soort == "windows":
        # The uninstall window (bugos-windows uninstall): one question, its own uninstaller without questions when
        # possible, then its starters and file types are gone. It asks itself, so the caller does not.
        import bugos_windows
        code = bugos_windows.verwijder_in_venster(sleutel)
        return None if code == 2 else code == 0
    if soort == "android":
        # Via bugos_android.verwijder_app: 'waydroid app remove' zegt ook 0 als het mislukt. verwijder_app kijkt de
        # pakketnaam na, start Android als dat nodig is, haalt de app weg en controleert daarna echt dat hij weg is.
        import bugos_android
        return bugos_android.verwijder_app(sleutel)
    return False
