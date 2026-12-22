"""BugOS Instellingen: makkelijker zien (letters, aanwijzer, vergrootglas, kaccess) en muis en touchpad
(KWin via busctl).

Hoort bij bugos_config (importeer het via daar). draai, VOORBEELD, _VB en de KDE-hulpjes komen via
bugos_config (_c.draai), zodat een test die bi.draai of bi.VOORBEELD vervangt dat ook hier ziet.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import bugos_config as _c
from bugos_base import kde_notice, t


# ======================================================== makkelijker zien ===

GEWONE_LETTERS = 10
GROTE_LETTERS = 12


# The window title in points at normal size: 12.5 px at 96 dpi (bugos_ui.TITLE_BAR title_px; build_files/style.sh).
TITLE_POINTS = 9.375


def letter(familie: str, punten: float, dikte: int = 400) -> str:
    """Een lettertype zoals KDE het opschrijft in kdeglobals."""
    return f"{familie},{punten:g},-1,5,{dikte},0,0,0,0,0,0,0,0,0,0,1"


# What BugOS itself puts in /etc/xdg/kdeglobals (build_files/style.sh), now and in earlier versions: the window
# title was Inter 10 pt before it became 12.5 px (9.375 pt). A snapshot of 'Large text' made before only user values
# were saved can hold these; restoring one would pin an old system default in the user's own kdeglobals.
SYSTEM_FONTS = {
    "General/font": {letter("Inter", 10)},
    "General/menuFont": {letter("Inter", 10)},
    "General/toolBarFont": {letter("Inter", 10)},
    "General/smallestReadableFont": {letter("Inter", 8)},
    "WM/activeFont": {letter("Inter", 10, 500), letter("Inter", TITLE_POINTS, 500)},
}


def own_kde_value(bestand: str, groep: str, sleutel: str) -> str:
    """A KDE setting from the user's own file only (~/.config), without the system defaults in /etc/xdg: kreadconfig6
    with XDG_CONFIG_DIRS pointing at an empty folder (an empty variable would mean /etc/xdg again)."""
    with tempfile.TemporaryDirectory(prefix="bugos-no-xdg-") as leeg:
        return _c.draai("env", f"XDG_CONFIG_DIRS={leeg}", "kreadconfig6", "--file", bestand, "--group", groep,
                        "--key", sleutel, "--default", "", timeout=5)[1].strip()


def reset_kde_value(bestand: str, groep: str, sleutel: str) -> bool:
    """Take a setting out of the user's own file, so the system default in /etc/xdg applies again.

    kwriteconfig6 --delete alone does not do that for a key /etc/xdg also has: it writes 'key[$d]', which hides the
    system value as well (KDE then uses its built-in default: Noto Sans instead of the BugOS title font). With the
    system folders out of sight it removes the line. A value is written first, so an old 'key[$d]' goes too."""
    with tempfile.TemporaryDirectory(prefix="bugos-no-xdg-") as leeg:
        zonder = ("env", f"XDG_CONFIG_DIRS={leeg}", "kwriteconfig6", "--file", bestand, "--group", groep,
                  "--key", sleutel)
        _c.draai(*zonder, "-", timeout=5)
        gelukt = _c.draai(*zonder, "--delete", timeout=5)[0] == 0
    kde_notice(bestand, groep, sleutel, _c.draai)
    return gelukt and _c.kde_saved(bestand, [groep], sleutel, None)


def lees_letter(tekst: str) -> tuple[str, int]:
    """'Inter,10,-1,5,400,...' -> ('Inter', 10)."""
    delen = tekst.split(",")
    try:
        return (delen[0].strip() or "Inter"), int(float(delen[1]))
    except (IndexError, ValueError):
        return "Inter", GEWONE_LETTERS


def grote_tekst() -> bool:
    if _c.VOORBEELD:
        return _c._VB["grote_tekst"]
    return lees_letter(_c.kde_lees("kdeglobals", "General", "font", ""))[1] >= GROTE_LETTERS


def zet_grote_tekst(aan: bool) -> bool:
    """Grotere letters overal: menu's, knoppen, vensters. De lettersoort blijft wat hij was."""
    if _c.VOORBEELD:
        _c._VB["grote_tekst"] = aan
        return True
    saved = []
    # Wat er stond vóór 'Grote letters', zodat 'uit' precies dat terugzet (een eigen grootte of menulettertype),
    # niet altijd 10 punten in één lettersoort (U374).
    sleutels = (("General", "font"), ("General", "menuFont"), ("General", "toolBarFont"),
                ("General", "smallestReadableFont"), ("WM", "activeFont"))
    import json
    from pathlib import Path
    voor = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "bugos" / "grote-letters-voor.json"
    if not aan and voor.exists():
        try:
            oud = json.loads(voor.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            oud = {}
        for groep, sleutel in sleutels:
            waarde = oud.get(f"{groep}/{sleutel}")
            if waarde and waarde not in SYSTEM_FONTS.get(f"{groep}/{sleutel}", ()):
                saved.append(_c.kde_schrijf("kdeglobals", groep, sleutel, waarde))
            else:
                # Not set by the user (or a system default in an older snapshot): follow /etc/xdg, do not pin it.
                saved.append(reset_kde_value("kdeglobals", groep, sleutel))
        if all(saved):
            voor.unlink(missing_ok=True)
    else:
        # Een nieuwe momentopname als 'Grote letters' nu uit staat: een oude (van voor je in KDE iets veranderde)
        # zou anders later je nieuwere lettertypes terugdraaien (U383).
        if aan and (not voor.exists() or not grote_tekst()):
            try:
                voor.parent.mkdir(parents=True, exist_ok=True)
                # Only what the user set themselves: 'off' deletes the other keys, so they follow the system
                # defaults again, also when a BugOS update changes those (the window title font).
                voor.write_text(json.dumps({f"{g}/{k}": own_kde_value("kdeglobals", g, k) for g, k in sleutels}),
                                encoding="utf-8")
            except OSError:
                pass
        familie, _p = lees_letter(_c.kde_lees("kdeglobals", "General", "font", ""))
        punten = GROTE_LETTERS if aan else GEWONE_LETTERS
        for sleutel in ("font", "menuFont", "toolBarFont"):
            saved.append(_c.kde_schrijf("kdeglobals", "General", sleutel, letter(familie, punten)))
        saved.append(_c.kde_schrijf("kdeglobals", "General", "smallestReadableFont", letter(familie, punten - 2)))
        # The window title grows by the same factor as the other letters (12.5 px at normal size, 15 px large).
        saved.append(_c.kde_schrijf("kdeglobals", "WM", "activeFont",
                                    letter(familie, TITLE_POINTS * punten / GEWONE_LETTERS, 500)))
    _c.draai("gdbus", "emit", "--session", "--object-path", "/KDEPlatformTheme", "--signal",
          "org.kde.KDEPlatformTheme.refreshFonts", timeout=5)
    _c.kwin_herlees()
    return all(saved)


GEWONE_AANWIJZER = 24
GROTE_AANWIJZER = 48


def grote_aanwijzer() -> bool:
    if _c.VOORBEELD:
        return _c._VB["grote_aanwijzer"]
    try:
        return int(_c.kde_lees("kcminputrc", "Mouse", "cursorSize", str(GEWONE_AANWIJZER))) >= GROTE_AANWIJZER
    except ValueError:
        return False


def zet_grote_aanwijzer(aan: bool) -> bool:
    if _c.VOORBEELD:
        _c._VB["grote_aanwijzer"] = aan
        return True
    # Altijd zelf schrijven: plasma-apply-cursortheme doet niets (en zegt "gelukt") als het thema al het
    # huidige is, en kijkt in Plasma 6.8 niet meer naar --size (U065). Daarna het signaal dat KDE's eigen
    # instellingenscherm ook stuurt (CursorChanged = 5), zodat KWin en de open programma's het meteen zien.
    # Je eigen grootte (bijv. 32 uit KDE's eigen scherm) bewaren en bij 'uit' terugzetten, niet altijd 24 (U455).
    # Alleen bewaren als hij nu niet al groot is (anders bewaren we 48 als 'jouw' grootte).
    voor = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "grote-aanwijzer-voor"
    if aan:
        nu = _c.kde_lees("kcminputrc", "Mouse", "cursorSize", "")
        if not (nu.isdigit() and int(nu) >= GROTE_AANWIJZER):
            try:
                voor.parent.mkdir(parents=True, exist_ok=True)
                voor.write_text(nu)
            except OSError:
                pass
        saved = _c.kde_schrijf("kcminputrc", "Mouse", "cursorSize", str(GROTE_AANWIJZER))
    else:
        try:
            oud = voor.read_text().strip()
        except OSError:
            oud = str(GEWONE_AANWIJZER)
        # Leeg: je had niets gekozen, dan de sleutel weg (KDE's standaard).
        saved = _c.kde_schrijf("kcminputrc", "Mouse", "cursorSize", oud if oud.isdigit() else None)
        try:
            if saved:
                voor.unlink()
        except OSError:
            pass
    _c.draai("gdbus", "emit", "--session", "--object-path", "/KGlobalSettings", "--signal",
             "org.kde.KGlobalSettings.notifyChange", "5", "0", timeout=5)
    _c.kwin_herlees()
    return saved


def schud_aanwijzer() -> bool:
    """Schud je de muis, dan wordt de aanwijzer even groot zodat je hem terugvindt."""
    if _c.VOORBEELD:
        return _c._VB["schud"]
    return _c.kde_lees("kwinrc", "Plugins", "shakecursorEnabled", "true") == "true"


def zet_schud_aanwijzer(aan: bool) -> bool:
    if _c.VOORBEELD:
        _c._VB["schud"] = aan
        return True
    saved = _c.kde_schrijf("kwinrc", "Plugins", "shakecursorEnabled", "true" if aan else "false")
    _c.kwin_herlees()
    return saved


def vergrootglas(stap: int) -> bool:
    """stap +1 = inzoomen, -1 = uitzoomen, 0 = gewone grootte (het vergrootglas van KWin)."""
    if not _c.VOORBEELD and _c.kde_lees("kwinrc", "Plugins", "zoomEnabled", "true") != "true":
        _c.kde_schrijf("kwinrc", "Plugins", "zoomEnabled", "true")
        _c.kwin_herlees()
    return _c.kwin_sneltoets("view_zoom_in" if stap > 0 else "view_zoom_out" if stap < 0 else "view_actual_size")


# kaccessrc keys. KWin (Wayland) applies the keyboard ones itself (sticky, slow and bounce keys, mouse keys: the
# numeric keypad moves the pointer) and follows kaccessrc when kde_schrijf writes it.
TOETSHULP = {"plaktoetsen": ("Keyboard", "StickyKeys"), "langzame_toetsen": ("Keyboard", "SlowKeys"),
             "stuitertoetsen": ("Keyboard", "BounceKeys"), "muistoetsen": ("Mouse", "MouseKeys"),
             "schermlezer": ("ScreenReader", "Enabled")}


# Sinds Plasma 6.8 start de kded-module "screenreader" Orca (als orca.service), niet kaccess meer; die kijkt
# dan niet meer naar Enabled in kaccessrc. Dus via D-Bus, zoals KDE's eigen instellingenscherm (U066).
_SCHERMLEZER = ("--session", "--dest", "org.kde.kded6", "--object-path", "/modules/screenreader", "--method")


def _schermlezer_dbus(*methode: str) -> tuple[int, str]:
    return _c.draai("gdbus", "call", *_SCHERMLEZER, *methode, timeout=10)


def toetshulp(naam: str) -> bool:
    if _c.VOORBEELD:
        return _c._VB[naam]
    if naam == "schermlezer":
        code, uit = _schermlezer_dbus("org.kde.screenreader.enabled")
        if code == 0 and uit.strip():
            return "true" in uit
    groep, sleutel = TOETSHULP[naam]
    return _c.kde_lees("kaccessrc", groep, sleutel, "false") == "true"


def zet_toetshulp(naam: str, aan: bool) -> bool:
    """Plaktoetsen, langzame toetsen en de schermlezer: kaccess van KDE regelt het verder."""
    if _c.VOORBEELD:
        _c._VB[naam] = aan
        return True
    if naam == "schermlezer" and _schermlezer_dbus("org.kde.screenreader.setEnabled", "true" if aan else "false")[0] == 0:
        return True
    groep, sleutel = TOETSHULP[naam]
    saved = _c.kde_schrijf("kaccessrc", groep, sleutel, "true" if aan else "false")
    if shutil.which("kaccess"):
        try:
            subprocess.Popen(["kaccess"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass
    return saved


def kan_schermlezer() -> bool:
    return _c.VOORBEELD or shutil.which("orca") is not None


# ============================================================ accessibility (Windows 11 level) ===
# Settings > Accessibility (the page key stays 'zien'). Every row has a real KDE/KWin backend; what this image or this
# KWin cannot do is not shown (the page logs why with log_hidden). Test hooks: BUGOS_KWIN_EFFECTS (a folder of KWin
# effect plugins), BUGOS_ICONS (the icon themes folder), BUGOS_APPLICATIONS (.desktop files).

def _bugos_config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos"


# ---- visual effects: animations (kdeglobals [KDE] AnimationDurationFactor; 0 = none; KWin, Plasma and BugOS's own
#      apps all follow it, bugos_ui.animatie_factor). BugOS's default is 0.85 in /etc/xdg (build_files/style.sh).

def animaties() -> bool:
    if _c.VOORBEELD:
        return _c._VB["animaties"]
    try:
        return float(_c.kde_lees("kdeglobals", "KDE", "AnimationDurationFactor", "1") or 1) > 0
    except ValueError:
        return True


def zet_animaties(aan: bool) -> bool:
    """Off: animation speed 0, your own speed kept to put back. On: that speed again, or the system default."""
    if _c.VOORBEELD:
        _c._VB["animaties"] = aan
        return True
    voor = _bugos_config_dir() / "animaties-voor"
    if not aan:
        eigen = own_kde_value("kdeglobals", "KDE", "AnimationDurationFactor")
        try:
            if eigen and eigen not in ("0", "0.0"):
                voor.parent.mkdir(parents=True, exist_ok=True)
                voor.write_text(eigen, encoding="utf-8")
            elif not eigen:
                voor.unlink(missing_ok=True)   # no own speed: 'on' goes back to the system default
        except OSError:
            pass
        saved = _c.kde_schrijf("kdeglobals", "KDE", "AnimationDurationFactor", "0")
    else:
        try:
            oud = voor.read_text(encoding="utf-8").strip()
        except OSError:
            oud = ""
        try:
            ok = bool(oud) and float(oud) > 0
        except ValueError:
            ok = False
        saved = _c.kde_schrijf("kdeglobals", "KDE", "AnimationDurationFactor", oud) if ok else \
            reset_kde_value("kdeglobals", "KDE", "AnimationDurationFactor")
        if saved:
            voor.unlink(missing_ok=True)
    _c.kwin_herlees()
    return saved


# ---- mouse pointer colour: BugOS's own pointer is dark ink with a white outline (/etc/xdg/kcminputrc); White is
#      KDE's Breeze Light pointer, when the image has it.

WIT_AANWIJZER = "Breeze_Light"


def _icons_dir() -> Path:
    return Path(os.environ.get("BUGOS_ICONS", "/usr/share/icons"))


def kan_aanwijzer_kleur() -> bool:
    return _c.VOORBEELD or (_icons_dir() / WIT_AANWIJZER / "cursors").is_dir()


def aanwijzer_kleur() -> str:
    """'zwart' (BugOS's pointer) or 'wit'."""
    if _c.VOORBEELD:
        return _c._VB["aanwijzer_kleur"]
    return "wit" if _c.kde_lees("kcminputrc", "Mouse", "cursorTheme", "") == WIT_AANWIJZER else "zwart"


def zet_aanwijzer_kleur(kleur: str) -> bool:
    if _c.VOORBEELD:
        _c._VB["aanwijzer_kleur"] = kleur
        return True
    if kleur == "wit":
        saved = _c.kde_schrijf("kcminputrc", "Mouse", "cursorTheme", WIT_AANWIJZER)
    else:
        saved = reset_kde_value("kcminputrc", "Mouse", "cursorTheme")   # back to BugOS's pointer from /etc/xdg
    _c.draai("gdbus", "emit", "--session", "--object-path", "/KGlobalSettings", "--signal",
             "org.kde.KGlobalSettings.notifyChange", "5", "0", timeout=5)
    _c.kwin_herlees()
    return saved


# ---- KWin effects (colour filters, invert, the visual bell). KWin 6 has them built in; all there is to find is a file about
#      each of them in builtin-effects (B417). An effect can also be a script (a folder) or a plugin (a .so file).

EFFECT_DIRS = ("/usr/share/kwin/builtin-effects", "/usr/share/kwin/effects", "/usr/lib64/qt6/plugins/kwin/effects/plugins",
               "/usr/lib/qt6/plugins/kwin/effects/plugins", "/usr/lib/x86_64-linux-gnu/qt6/plugins/kwin/effects/plugins")


def kwin_effect(naam: str) -> bool:
    """Does this KWin have the effect (built in, a script or a plugin)?"""
    if _c.VOORBEELD:
        return True
    extra = os.environ.get("BUGOS_KWIN_EFFECTS")
    return any((Path(d) / n).exists() for d in ([extra] if extra else EFFECT_DIRS) for n in (f"{naam}.json", naam, f"{naam}.so"))


def kwin_versie() -> tuple[int, int]:
    """(6, 4) from 'kwin 6.4.5' (kwin_wayland --version); (0, 0) when unknown."""
    if _c.VOORBEELD:
        return 6, 6
    m = re.search(r"(\d+)\.(\d+)", _c.draai("kwin_wayland", "--version", timeout=5)[1])
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _effect_dbus(methode: str, naam: str) -> bool:
    """Ask KWin's effects something. True only when KWin says true: without a graphics card it has no effects, and no answer."""
    code, uit = _c.draai("gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/Effects", "--method",
                         f"org.kde.kwin.Effects.{methode}", naam, timeout=5)
    return code == 0 and uit.strip() == "(true,)"


def _load_effect(naam: str) -> bool:
    """Turn a KWin effect on, now and at every sign-in. False when KWin did not load it, or when it was not saved."""
    saved = _c.kde_schrijf("kwinrc", "Plugins", f"{naam}Enabled", "true")
    _c.kwin_herlees()
    _effect_dbus("loadEffect", naam)   # (KWin also answers false when it was loaded already)
    return _effect_dbus("isEffectLoaded", naam) and saved


# KWin's colour blindness correction effect (Mode in [Effect-colorblindnesscorrection]): 0 protanopia, 1 deuteranopia,
# 2 tritanopia; KWin 6.3 added 3, monochrome (grayscale).
KLEURFILTER_MODE = {"protanopie": 0, "deuteranopie": 1, "tritanopie": 2, "grijs": 3}
KLEURFILTER = "colorblindnesscorrection"


def kleurfilters() -> list[str]:
    """The filters this KWin offers ([] without the effect)."""
    if not kwin_effect(KLEURFILTER):
        return []
    filters = ["protanopie", "deuteranopie", "tritanopie"]
    if kwin_versie() >= (6, 3):
        filters.insert(0, "grijs")
    return filters


def kleurfilter() -> str:
    """'uit' or a key of KLEURFILTER_MODE."""
    if _c.VOORBEELD:
        return _c._VB["kleurfilter"]
    if _c.kde_lees("kwinrc", "Plugins", f"{KLEURFILTER}Enabled", "false") != "true":
        return "uit"
    try:
        mode = int(_c.kde_lees("kwinrc", f"Effect-{KLEURFILTER}", "Mode", "0") or 0)
    except ValueError:
        mode = 0
    return next((k for k, v in KLEURFILTER_MODE.items() if v == mode), "protanopie")


def zet_kleurfilter(filter_: str) -> bool:
    """False when it was not saved, or KWin did not load the filter (no graphics card): then it is off again."""
    if _c.VOORBEELD:
        _c._VB["kleurfilter"] = filter_
        return True
    aan = filter_ in KLEURFILTER_MODE
    if aan:
        saved = _c.kde_schrijf("kwinrc", f"Effect-{KLEURFILTER}", "Mode", str(KLEURFILTER_MODE[filter_]))
        if _load_effect(KLEURFILTER) and saved:
            _effect_dbus("reconfigureEffect", KLEURFILTER)
            return True
    saved = _c.kde_schrijf("kwinrc", "Plugins", f"{KLEURFILTER}Enabled", "false")
    _c.kwin_herlees()
    _effect_dbus("unloadEffect", KLEURFILTER)
    return saved and not aan


def kleuren_omkeren() -> bool:
    """Invert the screen's colours, or back, with the shortcut of KWin's Invert effect (Windows key + Ctrl + I). That shortcut
    only exists when the effect is loaded: /etc/xdg/kwinrc turns it on, because KWin itself does not."""
    if not _c.VOORBEELD and not _effect_dbus("isEffectLoaded", "invert") and not _load_effect("invert"):
        return False
    return _c.kwin_sneltoets("Invert")


# ---- audio: flash the screen for alerts (the visual bell: kaccessrc [Bell] VisibleBell, drawn by KWin's systembell
#      effect on Wayland) and mono audio (WirePlumber's node.features.audio.mono, where this WirePlumber has it).

FLITS_EFFECT = "systembell"


def kan_flits() -> bool:
    return kwin_effect(FLITS_EFFECT)


def flits() -> bool:
    if _c.VOORBEELD:
        return _c._VB["flits"]
    return _c.kde_lees("kaccessrc", "Bell", "VisibleBell", "false") == "true"


def zet_flits(aan: bool) -> bool:
    """False when it was not saved, or KWin did not load the effect that flashes (no graphics card): then it is off again."""
    if _c.VOORBEELD:
        _c._VB["flits"] = aan
        return True
    gelukt = not aan or _load_effect(FLITS_EFFECT)
    saved = _c.kde_schrijf("kaccessrc", "Bell", "VisibleBell", "true" if aan and gelukt else "false")
    _c.kwin_herlees()
    _effect_dbus("reconfigureEffect", FLITS_EFFECT)
    return gelukt and saved


MONO = "node.features.audio.mono"


def kan_mono() -> bool:
    """Does this WirePlumber know the mono setting? ('wpctl settings' lists the settings it has.)"""
    if _c.VOORBEELD:
        return True
    code, uit = _c.draai("wpctl", "settings", timeout=5)
    return code == 0 and MONO in uit


def mono() -> bool:
    if _c.VOORBEELD:
        return _c._VB["mono"]
    code, uit = _c.draai("wpctl", "settings", MONO, timeout=5)
    return code == 0 and "true" in uit.lower()


def zet_mono(aan: bool) -> bool:
    """Saved (--save), so it lasts after signing out; WirePlumber applies it to every output at once."""
    if _c.VOORBEELD:
        _c._VB["mono"] = aan
        return True
    return _c.draai("wpctl", "settings", "--save", MONO, "true" if aan else "false", timeout=10)[0] == 0


# ---- on-screen keyboard: KWin's virtual keyboard with the input method the image ships (Plasma Keyboard or Maliit).

SCHERMTOETSENBORDEN = ("org.kde.plasma.keyboard.desktop", "com.github.maliit.keyboard.desktop")
_VK = ("org.kde.KWin", "/VirtualKeyboard", "org.kde.kwin.VirtualKeyboard")
OSK_MODES = ("never", "touch", "always")   # in the order of KWin's property `mode`: 0, 1 (after a touch or a pen), 2


def schermtoetsenbord_bestand() -> str:
    """The .desktop file of the on-screen keyboard on this image ('' when there is none)."""
    if _c.VOORBEELD:
        return "/usr/share/applications/org.kde.plasma.keyboard.desktop"
    apps = Path(os.environ.get("BUGOS_APPLICATIONS", "/usr/share/applications"))
    return next((str(apps / n) for n in SCHERMTOETSENBORDEN if (apps / n).is_file()), "")


def _vk(name: str):
    """A property of KWin's on-screen keyboard; None when this KWin does not have it. KWin 6.8 has `mode`, an older one only
    `enabled`: never, or after a touch (B416)."""
    return next(iter(_busctl("get-property", *_VK, name)), None)


def schermtoetsenbord_keuzes() -> tuple[str, ...]:
    """The OSK_MODES that do something here. Without a touch screen or a pen 'touch' is the same as 'never'."""
    if _c.VOORBEELD:
        return OSK_MODES
    can = {"never", "always"} if _vk("mode") is not None else {"never"}
    if any(_waarde(p, "touch") or _waarde(p, "tabletTool") for _name, p in _kwin_inputs()):
        can.add("touch")
    return tuple(m for m in OSK_MODES if m in can) if len(can) > 1 and schermtoetsenbord_bestand() else ()


def schermtoetsenbord() -> str:
    """When the on-screen keyboard shows: one of OSK_MODES."""
    if _c.VOORBEELD:
        return _c._VB["schermtoetsenbord"]
    if Path(_c.kde_lees("kwinrc", "Wayland", "InputMethod", "")).name not in SCHERMTOETSENBORDEN:
        return "never"
    mode = _vk("mode")
    if mode is None:
        mode = 1 if _vk("enabled") else 0
    return dict(enumerate(OSK_MODES)).get(mode, "never")


def zet_schermtoetsenbord(keuze: str) -> bool:
    """One of OSK_MODES, now and after the next sign-in. The keyboard itself is KWin's input method."""
    if _c.VOORBEELD:
        _c._VB["schermtoetsenbord"] = keuze
        return True
    bestand, mode = schermtoetsenbord_bestand(), OSK_MODES.index(keuze)
    if mode and not bestand:
        return False
    saved = not mode or _c.kde_schrijf("kwinrc", "Wayland", "InputMethod", bestand)
    key, *new = (("VirtualKeyboardMode", "mode", "i", str(mode)) if _vk("mode") is not None else
                 ("VirtualKeyboardEnabled", "enabled", "b", "true" if mode else "false"))
    saved = _c.kde_schrijf("kwinrc", "Wayland", key, new[-1]) and saved
    _c.kwin_herlees()
    return _c.draai("busctl", "--user", "set-property", *_VK, *new, timeout=5)[0] == 0 and saved


# ---- live captions: the Live Captions app from the Store (Flathub), opened from here once it is installed.

LIVE_CAPTIONS = "net.sapples.LiveCaptions"


def live_captions() -> bool:
    if _c.VOORBEELD:
        return bool(_c._VB.get("live_captions", False))
    return shutil.which("flatpak") is not None and _c.draai("flatpak", "info", LIVE_CAPTIONS, timeout=10)[0] == 0


# ======================================================== muis en touchpad ===

@dataclass
class Aanwijzer:
    """Een muis of touchpad, zoals KWin hem kent."""
    sysnaam: str
    naam: str
    touchpad: bool
    aan: bool
    linkshandig: bool
    natuurlijk: bool    # scrollen 'zoals op een telefoon'
    snelheid: int       # 0-100
    tikken: bool        # tikken om te klikken (touchpad)
    kan: set[str]       # welke dingen dit apparaat kan: aan, linkshandig, natuurlijk, snelheid, tikken
    # Every pointer node of the same physical device (sysName, what it supports), this one first. A USB mouse or
    # keyboard often has several input nodes (a mouse with a keyboard interface for macro keys); a setting goes to all.
    knopen: list = field(default_factory=list)


def lees_busctl(uitvoer: str) -> list:
    """Uit: busctl ... --json=short (één JSON per regel) -> de waarden."""
    waarden = []
    for regel in uitvoer.splitlines():
        regel = regel.strip()
        if not regel.startswith("{"):
            continue
        try:
            d = json.loads(regel)
        except ValueError:
            continue
        waarden.append(d.get("data"))
    return waarden


def _busctl(*args: str) -> list:
    return lees_busctl(_c.draai("busctl", "--user", *args, "--json=short", timeout=5)[1])


def lees_aanwijzer(sysnaam: str, eigenschappen: dict) -> Aanwijzer | None:
    """Uit: de eigenschappen (GetAll) van org.kde.KWin.InputDevice."""
    def w(naam: str, standaard=None):
        v = eigenschappen.get(naam)
        if isinstance(v, dict) and "data" in v:   # busctl schrijft een variant als {"type": "b", "data": true}
            v = v["data"]
        return standaard if v is None else v
    if not w("pointer", False):
        return None
    kan = {naam for naam, sleutel in (("aan", "supportsDisableEvents"), ("linkshandig", "supportsLeftHanded"),
                                      ("natuurlijk", "supportsNaturalScroll"), ("snelheid", "supportsPointerAcceleration"),
                                      ) if w(sleutel, False)}
    # KWin heeft geen 'supportsTapToClick': tikken kan als het touchpad vingers telt (tapFingerCount > 0) (U153).
    try:
        if int(w("tapFingerCount", 0) or 0) > 0:
            kan.add("tikken")
    except (TypeError, ValueError):
        pass
    versnelling = w("pointerAcceleration", 0.0) or 0.0
    return Aanwijzer(sysnaam, str(w("name", sysnaam)), bool(w("touchpad", False)), bool(w("enabled", True)),
                     bool(w("leftHanded", False)), bool(w("naturalScroll", False)),
                     max(0, min(100, round((float(versnelling) + 1) * 50))), bool(w("tapToClick", False)), kan)


def _waarde(eigenschappen: dict, naam: str, standaard=None):
    v = eigenschappen.get(naam)
    if isinstance(v, dict) and "data" in v:
        v = v["data"]
    return standaard if v is None else v


def lees_knoop(sysnaam: str, eigenschappen: dict) -> dict:
    """One KWin input node (GetAll of org.kde.KWin.InputDevice) with what grouping needs: its name, ids, what kind of
    node it is, and the Aanwijzer when it is a pointer."""
    w = lambda naam, standaard=None: _waarde(eigenschappen, naam, standaard)  # noqa: E731
    try:
        vendor, product = int(w("vendor", 0) or 0), int(w("product", 0) or 0)
    except (TypeError, ValueError):
        vendor = product = 0
    return {"sysnaam": sysnaam, "naam": str(w("name", sysnaam)), "vendor": vendor, "product": product,
            "pointer": bool(w("pointer", False)), "touchpad": bool(w("touchpad", False)),
            "keyboard": bool(w("keyboard", False)), "alfanumeriek": bool(w("alphaNumericKeyboard", False)),
            "aanwijzer": lees_aanwijzer(sysnaam, eigenschappen)}


# What the kernel's hid-input adds to the name of each extra input node of one USB device ('Razer Basilisk V3 X
# HyperSpeed Keyboard', '... Consumer Control'). Only cut off when another node of the device has the name without it.
HID_ACHTERVOEGSELS = (" Keyboard", " Mouse", " Consumer Control", " System Control", " Wireless Radio Control")
TOETSENBORD_WOORDEN = ("keyboard", "keypad", "toetsenbord", "kbd")
AANWIJZER_WOORDEN = ("mouse", "muis", "trackball", "trackpad", "touchpad", "trackpoint")


def fysieke_plek(sysnaam: str) -> dict:
    """Where an input node sits in /sys (BUGOS_SYS for the tests): phys ('usb-0000:00:14.0-2/input1'), uniq (a
    Bluetooth address or serial), the bus, and for USB the boot protocol of its interface: (interface number,
    1 = keyboard or 2 = mouse), or None. Empty values when /sys does not say."""
    uit = {"phys": "", "uniq": "", "bus": "", "boot": None}
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", sysnaam or "") or sysnaam.startswith("."):
        return uit
    base = Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "input" / sysnaam / "device"
    for naam in ("phys", "uniq"):
        try:
            uit[naam] = (base / naam).read_text(encoding="utf-8").strip()
        except OSError:
            pass
    try:
        uit["bus"] = BUS_TYPES.get((base / "id" / "bustype").read_text(encoding="utf-8").strip().lower().zfill(4), "")
    except OSError:
        pass
    # input/inputN -> the HID device -> the USB interface (1-2:1.0) with bInterfaceSubClass 1 (boot) and its protocol.
    try:
        map_ = Path(os.path.realpath(base))
    except OSError:
        return uit
    for ouder in list(map_.parents)[:4]:
        if (ouder / "bInterfaceProtocol").is_file():
            try:
                sub, proto, nummer = (int((ouder / n).read_text(encoding="utf-8").strip() or "0", 16)
                                      for n in ("bInterfaceSubClass", "bInterfaceProtocol", "bInterfaceNumber"))
            except (OSError, ValueError):
                break
            if sub == 1 and proto in (1, 2):
                uit["boot"] = (nummer, proto)
            break
    return uit


def apparaat_sleutel(knoop: dict, plek: dict) -> tuple:
    """One key per physical device: the same vendor and product at the same place. USB: phys without '/inputN' (all
    interfaces of one plug); Bluetooth: the device address (phys is the adapter there); else the name."""
    ids = (knoop.get("vendor", 0), knoop.get("product", 0))
    if plek.get("bus") == "bluetooth" and plek.get("uniq"):
        return ids + ("bt", plek["uniq"].lower())
    if plek.get("phys"):
        return ids + ("phys", re.sub(r"/input\d+$", "", plek["phys"]))
    if plek.get("uniq"):
        return ids + ("uniq", plek["uniq"].lower())
    naam = knoop.get("naam", "")
    for achter in HID_ACHTERVOEGSELS:
        if naam.endswith(achter) and len(naam) > len(achter):
            naam = naam[: -len(achter)]
            break
    return ids + ("naam", naam)


def gemeenschappelijke_naam(namen: list[str]) -> str:
    """The device's own name from the names of its nodes: the words they all start with ('Razer Basilisk' for
    'Razer Basilisk' and 'Razer Basilisk Keyboard'), else the shortest name."""
    if len(set(namen)) <= 1:
        return namen[0] if namen else ""
    woorden = [n.split() for n in namen]
    samen = []
    for groep in zip(*woorden):
        if len(set(groep)) != 1:
            break
        samen.append(groep[0])
    if len(samen) >= 2:
        return " ".join(samen)
    return min(namen, key=len)


def nette_naam(naam: str) -> str:
    """The kernel writes '<maker> <product>', and many products already start with the maker: 'Razer Razer Basilisk
    V3 X HyperSpeed' -> 'Razer Basilisk V3 X HyperSpeed', 'Corsair CORSAIR K95 ...' -> 'Corsair K95 ...'."""
    woorden = naam.split()
    if len(woorden) >= 3 and woorden[0].lower() == woorden[1].lower():
        woorden = woorden[:1] + woorden[2:]
    return " ".join(woorden) or naam


def is_toetsenbord(groep: list[dict], naam: str) -> bool:
    """Is this physical device a keyboard (that also has a pointer node, for media keys or macros), not a mouse?
    In this order: a touchpad; the words in its name; the USB boot interface with the lowest number (a mouse's first
    interface is a boot mouse, a keyboard's a boot keyboard); the node with the device's own name; a node that only
    points."""
    if any(k["touchpad"] for k in groep):
        return False
    woorden = re.findall(r"[a-z]+", naam.lower())
    if any(w in TOETSENBORD_WOORDEN for w in woorden):
        return True
    if any(w in AANWIJZER_WOORDEN for w in woorden):
        return False
    boot = sorted(k["plek"]["boot"] for k in groep if (k.get("plek") or {}).get("boot"))
    if boot:
        return boot[0][1] == 1
    eigen = [k for k in groep if k["naam"] == naam]
    if any(k["pointer"] and not k["keyboard"] for k in eigen):
        return False
    if any(k["alfanumeriek"] for k in eigen):
        return True
    return not any(k["pointer"] and not k["keyboard"] for k in groep)


def groepeer(knopen: list[dict]) -> list[Aanwijzer]:
    """KWin's input nodes -> one Aanwijzer per physical mouse, touchpad or trackball. Keyboards with a pointer node
    (media keys, macros) are left out; the doubled maker in the name goes."""
    groepen: dict[tuple, list[dict]] = {}
    for k in knopen:
        k["plek"] = fysieke_plek(k["sysnaam"])
        groepen.setdefault(apparaat_sleutel(k, k["plek"]), []).append(k)
    uit = []
    for groep in groepen.values():
        wijzers = [k for k in groep if k.get("aanwijzer") is not None]
        if not wijzers:
            continue
        naam = gemeenschappelijke_naam([k["naam"] for k in groep])
        if is_toetsenbord(groep, naam):
            continue
        # The node that does the pointing first: the touchpad, a node with the device's own name that only points.
        wijzers.sort(key=lambda k: (not k["touchpad"], k["keyboard"], k["naam"] != naam, k["sysnaam"]))
        hoofd = wijzers[0]["aanwijzer"]
        # A touchpad keeps its own name ('ELAN0001:00 04F3:3140 Touchpad', not what it shares with its ' Mouse' node).
        hoofd.naam = nette_naam(wijzers[0]["naam"] if wijzers[0]["touchpad"] else naam)
        hoofd.knopen = [(k["sysnaam"], set(k["aanwijzer"].kan)) for k in wijzers]
        uit.append(hoofd)
    return sorted(uit, key=lambda a: (a.touchpad, a.naam.lower()))


# The members of each device from the last aanwijzers(), for zet_aanwijzer with only a sysName (the undo log).
_LEDEN: dict[str, list] = {}


def _kwin_inputs() -> list[tuple[str, dict]]:
    """The input devices that KWin knows: (its name in /dev/input, its properties)."""
    names = _busctl("get-property", "org.kde.KWin", "/org/kde/KWin/InputDevice", "org.kde.KWin.InputDeviceManager",
                    "devicesSysNames")
    found = []
    for name in (names[0] if names and isinstance(names[0], list) else []):
        everything = _busctl("call", "org.kde.KWin", f"/org/kde/KWin/InputDevice/{name}", "org.freedesktop.DBus.Properties",
                             "GetAll", "s", "org.kde.KWin.InputDevice")
        if everything and isinstance(everything[0], list) and everything[0] and isinstance(everything[0][0], dict):
            found.append((name, everything[0][0]))
    return found


def aanwijzers() -> list[Aanwijzer]:
    if _c.VOORBEELD:
        if _c._VB["aanwijzers"] is None:
            _c._VB["aanwijzers"] = [
                Aanwijzer("event5", t("Muis van Logitech", "Logitech mouse"), False, True, False, False, 50, False,
                          {"linkshandig", "natuurlijk", "snelheid"}),
                Aanwijzer("event7", "Touchpad", True, True, False, True, 55, True,
                          {"aan", "linkshandig", "natuurlijk", "snelheid", "tikken"})]
        return _c._VB["aanwijzers"]
    lijst = groepeer([lees_knoop(sysnaam, eigenschappen) for sysnaam, eigenschappen in _kwin_inputs()])
    _LEDEN.clear()
    _LEDEN.update({a.sysnaam: a.knopen for a in lijst})
    return lijst


# Linux input bus types (BUS_USB, BUS_BLUETOOTH in input.h).
BUS_TYPES = {"0003": "usb", "0005": "bluetooth"}
# Preview: the sample mouse (event5) is a Logitech G502 X (bugos_gear's sample ratbag device and battery).
SAMPLE_IDS = {"event5": ("usb", "046d", "c08b")}


def vendor_product(sysnaam: str) -> tuple[str, str, str] | None:
    """(bus, vendor, product) of a KWin input device, from /sys/class/input/<sysnaam>/device/id: 'event5' ->
    ('usb', '046d', 'c08b'). Lower-case hex; bus is 'usb', 'bluetooth' or ''. None when /sys does not say."""
    if _c.VOORBEELD:
        return SAMPLE_IDS.get(sysnaam)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", sysnaam or "") or sysnaam.startswith("."):
        return None
    base = Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "input" / sysnaam / "device" / "id"
    try:
        bus, vendor, product = ((base / n).read_text(encoding="utf-8").strip().lower()
                                for n in ("bustype", "vendor", "product"))
    except OSError:
        return None
    if not re.fullmatch(r"[0-9a-f]{1,4}", vendor) or not re.fullmatch(r"[0-9a-f]{1,4}", product) or int(vendor, 16) == 0:
        return None
    return BUS_TYPES.get(bus.zfill(4), ""), vendor.zfill(4), product.zfill(4)


EIGENSCHAP = {"aan": ("enabled", "b"), "linkshandig": ("leftHanded", "b"), "natuurlijk": ("naturalScroll", "b"),
              "snelheid": ("pointerAcceleration", "d"), "tikken": ("tapToClick", "b")}


def zet_aanwijzer(apparaat: "str | Aanwijzer", wat: str, waarde: bool | int) -> bool:
    """Zet iets om op een muis of touchpad; KWin onthoudt het zelf (in kcminputrc). On every pointer node of that
    physical device that supports it (an Aanwijzer, or its first sysName from the last aanwijzers())."""
    sysnaam = apparaat.sysnaam if isinstance(apparaat, Aanwijzer) else apparaat
    if _c.VOORBEELD:
        for a in aanwijzers():
            if a.sysnaam == sysnaam:
                setattr(a, wat, waarde)
        return True
    leden = (apparaat.knopen if isinstance(apparaat, Aanwijzer) else _LEDEN.get(sysnaam)) or [(sysnaam, None)]
    sleutel, soort = EIGENSCHAP[wat]
    tekst = f"{(int(waarde) / 50) - 1:.2f}" if soort == "d" else ("true" if waarde else "false")
    gelukt = True
    for naam, kan in leden:
        if kan is not None and wat not in kan and naam != sysnaam:
            continue
        # "--": a pointer slower than normal is a value below zero, and that is not an option of busctl (B398).
        gelukt &= _c.draai("busctl", "--user", "set-property", "org.kde.KWin", f"/org/kde/KWin/InputDevice/{naam}",
                           "org.kde.KWin.InputDevice", sleutel, soort, "--", tekst, timeout=5)[0] == 0
    return gelukt


def dubbelklik() -> bool:
    """Dubbelklikken om te openen (zoals in Windows); anders opent één klik."""
    if _c.VOORBEELD:
        return _c._VB["dubbelklik"]
    return _c.kde_lees("kdeglobals", "KDE", "SingleClick", "false") != "true"


def zet_dubbelklik(aan: bool) -> bool:
    if _c.VOORBEELD:
        _c._VB["dubbelklik"] = aan
        return True
    return _c.kde_schrijf("kdeglobals", "KDE", "SingleClick", "false" if aan else "true")
