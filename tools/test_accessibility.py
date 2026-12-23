#!/usr/bin/env python3
"""Test of Settings > Accessibility (page key 'zien'): the KDE/KWin backends in bugos_config_zien for the Windows 11
level rows, and the page itself. The commands (kreadconfig6, kwriteconfig6, gdbus, busctl, wpctl, kwin_wayland,
flatpak) are faked inside Python with a small KDE config store, so nothing on the computer changes.

What we check:
  - Animation effects: off writes AnimationDurationFactor=0 and keeps your own speed; on puts it back (or the system
    default), and KWin reconfigures;
  - Pointer colour: White is Breeze Light (only offered when the image has it), Black resets to BugOS's pointer;
  - Colour filters: KWin's colorblindnesscorrection with the right Mode, Grayscale only from KWin 6.3, nothing without
    the effect; Off unloads it; Invert colours runs KWin's Invert shortcut and enables the effect first;
  - Flash the screen for alerts: kaccessrc [Bell] VisibleBell and KWin's systembell effect;
  - Mono audio: WirePlumber's node.features.audio.mono, saved; hidden when this WirePlumber does not have it;
  - Bounce keys and mouse keys: kaccessrc Keyboard/BounceKeys and Mouse/MouseKeys;
  - On-screen keyboard: KWin's input method (Plasma Keyboard, else Maliit) and when it shows (never, with touch, always),
    with the properties that KWin 6.8 really has on D-Bus (B416);
  - Live captions: installed or not (flatpak info);
  - the page: every row, rows hidden (and logged) for what the image cannot do, an empty card hidden with its heading,
    and the screen reader's Windows key + Ctrl + Enter (bugos-panel);
  - messages that appear on their own (toasts, banners, the password window) are said by the screen reader;
  - in a list with hidden rows (the sidebar, a list you have searched) the screen reader hears the row you are on;
  - of a drop-down list it hears what the list is for, and not only its value (B689).

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_accessibility.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
TMP = Path(tempfile.mkdtemp(prefix="bugos-accessibility-test-"))
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
os.environ.update(HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "home/.config"), LANGUAGE="en",
                  LC_ALL="en_US.UTF-8", BUGOS_SETTINGS_LOG=str(TMP / "journal.log"))
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True

failures = 0


def check(ok: bool, text: str) -> None:
    global failures
    print(("OK    " if ok else "FAIL  ") + text)
    if not ok:
        failures += 1


import bugos_config as bi  # noqa: E402
import bugos_config_zien as bz  # noqa: E402

# ----------------------------------------------------------------------------------------- fake commands ---
STORE: dict[tuple[str, str, str], str] = {}     # the user's own KDE files
SYSTEM: dict[tuple[str, str, str], str] = {("kdeglobals", "KDE", "AnimationDurationFactor"): "0.85"}   # /etc/xdg
CALLS: list[tuple[str, ...]] = []
FAKE = {"wpctl": "node.features.audio.mono\nnode.restore-default-targets\n", "mono": "false",
        "kwin": "kwin 6.4.5", "flatpak": 1,
        # KWin's VirtualKeyboard on D-Bus. KWin 6.8 has `mode` (0 never, 1 after a touch or a pen, 2 always), an older one
        # `enabled`. And KWin's input devices: what each of them is.
        "vk": {"mode": 1}, "inputs": {"event3": "keyboard", "event5": "pointer"},
        # KWin's effects: a graphics card (without one KWin 6.8 has no /Effects at all), and the effects that are loaded.
        "gpu": True, "loaded": {"zoom", "systembell"}}


def _arg(cmd: list[str], flag: str) -> str:
    return cmd[cmd.index(flag) + 1]


def fake_draai(*cmd: str, invoer: str | None = None, timeout: int = 15) -> tuple[int, str]:
    CALLS.append(cmd)
    c = list(cmd)
    own_only = False
    if c[0] == "env":
        own_only = True
        c = c[2:]
    if c[0] == "kreadconfig6":
        k = (_arg(c, "--file"), _arg(c, "--group"), _arg(c, "--key"))
        default = _arg(c, "--default")
        return 0, STORE.get(k, default if own_only else SYSTEM.get(k, default)) + "\n"
    if c[0] == "kwriteconfig6":
        k = (_arg(c, "--file"), _arg(c, "--group"), _arg(c, "--key"))
        if "--delete" in c:
            STORE.pop(k, None)
        else:
            STORE[k] = c[-1]
        return 0, ""
    if c[0] == "wpctl":
        if c[1:] == ["settings"]:
            return 0, FAKE["wpctl"]
        if "--save" in c:
            FAKE["mono"] = c[-1]
            return 0, ""
        return 0, f"Value: {FAKE['mono']}\n"
    if c[0] == "kwin_wayland":
        return 0, FAKE["kwin"] + "\n"
    if c[0] == "busctl":
        if "devicesSysNames" in c:
            return 0, json.dumps({"type": "as", "data": list(FAKE["inputs"])}) + "\n"
        if "GetAll" in c:
            kind = FAKE["inputs"][next(x for x in c if x.startswith("/org/")).rsplit("/", 1)[1]]
            return 0, json.dumps({"type": "a{sv}", "data": [{k: {"type": "b", "data": k == kind} for k in (
                "keyboard", "pointer", "touchpad", "touch", "tabletTool", "tabletPad")}]}) + "\n"
        if "org.kde.kwin.VirtualKeyboard" in c:
            name = c[c.index("org.kde.kwin.VirtualKeyboard") + 1]
            if name not in FAKE["vk"]:
                return 1, f"Failed to get property {name} on interface org.kde.kwin.VirtualKeyboard: Unknown object or interface\n"
            if "set-property" in c:
                kind, value = c[c.index(name) + 1:][:2]
                if kind != {bool: "b", int: "i"}[type(FAKE["vk"][name])]:
                    return 1, "Failed to set property: Wrong type\n"
                FAKE["vk"][name] = json.loads(value)
                return 0, ""
            return 0, json.dumps({"type": {bool: "b", int: "i"}[type(FAKE["vk"][name])], "data": FAKE["vk"][name]}) + "\n"
        return 0, ""
    if c[0] == "flatpak":
        return FAKE["flatpak"], ""
    if c[0] == "gdbus" and "--method" in c:
        method, args = c[c.index("--method") + 1], c[c.index("--method") + 2:]
        loaded = FAKE["loaded"] if FAKE["gpu"] else set()
        if method.startswith("org.kde.kwin.Effects."):
            if not FAKE["gpu"]:
                return 1, "Error: GDBus.Error:org.freedesktop.DBus.Error.UnknownObject: No such object path '/Effects'\n"
            what, effect = method.rsplit(".", 1)[1], args[0]
            if what == "isEffectLoaded":
                return 0, "(true,)\n" if effect in loaded else "(false,)\n"
            if what == "loadEffect":     # KWin says true only when it loads the effect now
                new = effect not in loaded
                loaded.add(effect)
                return 0, "(true,)\n" if new else "(false,)\n"
            if what == "unloadEffect":
                loaded.discard(effect)
        if method.endswith(".Component.shortcutNames"):      # an effect that is not loaded has no shortcuts
            return 0, f"""({["Window Close"] + ["Invert"] * ("invert" in loaded) + ["view_zoom_in"] * ("zoom" in loaded)},)\n"""
        return 0, "()\n"       # also the answer to invokeShortcut for a shortcut that does not exist
    return 0, ""


def kde_lees(bestand, groep, sleutel, standaard=""):
    return fake_draai("kreadconfig6", "--file", bestand, "--group", groep, "--key", sleutel, "--default",
                      standaard)[1].strip()


bi.draai = fake_draai
bi.kde_lees = kde_lees
bz.shutil.which = lambda name: f"/usr/bin/{name}"


def calls_of(name: str) -> list[tuple[str, ...]]:
    return [c for c in CALLS if c[0] == name]


def gdbus_methods() -> list[str]:
    return [c[c.index("--method") + 1] + ("(" + c[-1] + ")" if "Effects" in c[c.index("--method") + 1] else "")
            for c in calls_of("gdbus")]


# ------------------------------------------------------------------------------------------ animations ---
STORE[("kdeglobals", "KDE", "AnimationDurationFactor")] = "0.5"
check(bz.animaties(), "Animations: on with a speed of 0.5")
CALLS.clear()
bz.zet_animaties(False)
saved = TMP / "home/.config/bugos/animaties-voor"
check(STORE[("kdeglobals", "KDE", "AnimationDurationFactor")] == "0" and not bz.animaties()
      and saved.read_text() == "0.5" and "org.kde.KWin.reconfigure" in gdbus_methods(),
      "Animations off: AnimationDurationFactor=0, your own 0.5 kept, KWin reconfigures")
bz.zet_animaties(True)
check(STORE[("kdeglobals", "KDE", "AnimationDurationFactor")] == "0.5" and not saved.exists(),
      "Animations on: your own speed back")
STORE.pop(("kdeglobals", "KDE", "AnimationDurationFactor"))
bz.zet_animaties(False)
check(not saved.exists() and STORE[("kdeglobals", "KDE", "AnimationDurationFactor")] == "0",
      "Animations off without an own speed: nothing to keep")
bz.zet_animaties(True)
check(("kdeglobals", "KDE", "AnimationDurationFactor") not in STORE and bz.animaties(),
      "Animations on: back to the system default (BugOS's 0.85 in /etc/xdg)")

# ------------------------------------------------------------------------------------------- the pointer ---
icons = TMP / "icons"
os.environ["BUGOS_ICONS"] = str(icons)
check(not bz.kan_aanwijzer_kleur(), "Pointer colour: not offered without Breeze Light")
(icons / "Breeze_Light/cursors").mkdir(parents=True)
check(bz.kan_aanwijzer_kleur() and bz.aanwijzer_kleur() == "zwart", "Pointer colour: offered with Breeze Light, Black")
CALLS.clear()
bz.zet_aanwijzer_kleur("wit")
check(STORE[("kcminputrc", "Mouse", "cursorTheme")] == "Breeze_Light" and bz.aanwijzer_kleur() == "wit"
      and any("org.kde.KGlobalSettings.notifyChange" in c for c in calls_of("gdbus")),
      "Pointer colour White: Breeze Light, and running apps are told")
bz.zet_aanwijzer_kleur("zwart")
check(("kcminputrc", "Mouse", "cursorTheme") not in STORE and bz.aanwijzer_kleur() == "zwart",
      "Pointer colour Black: back to BugOS's pointer from /etc/xdg")

# ---------------------------------------------------------------------------------------- colour filters ---
effects = TMP / "effects"
effects.mkdir()
os.environ["BUGOS_KWIN_EFFECTS"] = str(effects)
check(bz.kleurfilters() == [] and bz.kleurfilter() == "uit", "Colour filters: none without KWin's effect")
# KWin 6 has its effects built in, with one file about each of them (/usr/share/kwin/builtin-effects/<name>.json). There is
# no plugin file for them: looking for that hid these settings on every BugOS computer (B417).
(effects / "colorblindnesscorrection.json").touch()
check(bz.kleurfilters() == ["grijs", "protanopie", "deuteranopie", "tritanopie"],
      "Colour filters: Grayscale and the three colour blindness modes on KWin 6.4")
FAKE["kwin"] = "kwin 6.2.5"
check(bz.kleurfilters() == ["protanopie", "deuteranopie", "tritanopie"], "Colour filters: no Grayscale before KWin 6.3")
FAKE["kwin"] = "kwin 6.4.5"
for name, mode in (("deuteranopie", "1"), ("grijs", "3"), ("protanopie", "0"), ("tritanopie", "2")):
    CALLS.clear()
    bz.zet_kleurfilter(name)
    check(STORE[("kwinrc", "Plugins", "colorblindnesscorrectionEnabled")] == "true"
          and STORE[("kwinrc", "Effect-colorblindnesscorrection", "Mode")] == mode and bz.kleurfilter() == name
          and "org.kde.kwin.Effects.loadEffect(colorblindnesscorrection)" in gdbus_methods()
          and "org.kde.kwin.Effects.reconfigureEffect(colorblindnesscorrection)" in gdbus_methods(),
          f"Colour filter {name}: the effect on with Mode={mode}, loaded and reconfigured")
CALLS.clear()
bz.zet_kleurfilter("uit")
check(STORE[("kwinrc", "Plugins", "colorblindnesscorrectionEnabled")] == "false" and bz.kleurfilter() == "uit"
      and "org.kde.kwin.Effects.unloadEffect(colorblindnesscorrection)" in gdbus_methods(),
      "Colour filter Off: the effect off and unloaded")

check(not bz.kwin_effect("invert"), "Invert colours: not offered without KWin's invert effect")
(effects / "invert.json").touch()


def invoked(name: str) -> bool:
    return any(c[-1] == name and "invokeShortcut" in " ".join(c) for c in calls_of("gdbus"))


# KWin leaves this effect off. The shortcut belongs to the effect: not loaded, then there is nothing to press (B418).
CALLS.clear()
ok = bz.kleuren_omkeren()
check(ok and STORE.get(("kwinrc", "Plugins", "invertEnabled")) == "true" and "invert" in FAKE["loaded"] and invoked("Invert"),
      "Invert colours: the effect is turned on and loaded first, then KWin's Invert shortcut (Windows key + Ctrl + I)")
CALLS.clear()
ok = bz.kleuren_omkeren()
check(ok and invoked("Invert") and not calls_of("kwriteconfig6"), "Invert colours again: only the shortcut, the effect is there")
check(bz.vergrootglas(1) and invoked("view_zoom_in"), "Magnifier: KWin's own shortcut")

# KWin loads no effects without a graphics card, or when it cannot draw them. Settings may not say that it worked (B418).
CALLS.clear()
FAKE["gpu"] = False
check(bz.kleuren_omkeren() is False and not invoked("Invert"), "no graphics card: Invert colours says that it did not work")
check(bz.vergrootglas(1) is False, "no graphics card: the Magnifier says that it did not work")
check(bz.zet_kleurfilter("grijs") is False and bz.kleurfilter() == "uit",
      f"no graphics card: a colour filter did not work, and it is Off ({bz.kleurfilter()})")
check(bz.zet_flits(True) is False and not bz.flits(), "no graphics card: the flash for alerts did not work, and it is off")
FAKE["gpu"] = True
check(bz.zet_kleurfilter("grijs") is not False and bz.kleurfilter() == "grijs" and bz.zet_kleurfilter("uit") is not False,
      "with a graphics card: a colour filter works, on and off")

(effects / "plugin.so").touch()
(effects / "script").mkdir()
check(bz.kwin_effect("plugin") and bz.kwin_effect("script") and not bz.kwin_effect("other"),
      "effects: a plugin and a script of KWin count as well, and only when they are there")
del os.environ["BUGOS_KWIN_EFFECTS"]
check("/usr/share/kwin/builtin-effects" in bz.EFFECT_DIRS, "effects: BugOS looks where KWin 6 says which effects are built in")
os.environ["BUGOS_KWIN_EFFECTS"] = str(effects)

# -------------------------------------------------------------------------------------- flash and mono ---
check(not bz.kan_flits(), "Flash the screen: not offered without KWin's systembell effect")
(effects / "systembell.json").touch()
CALLS.clear()
bz.zet_flits(True)
check(bz.kan_flits() and bz.flits() and STORE[("kwinrc", "Plugins", "systembellEnabled")] == "true"
      and "org.kde.kwin.Effects.loadEffect(systembell)" in gdbus_methods(),
      "Flash the screen on: kaccessrc VisibleBell, the systembell effect on and loaded")
bz.zet_flits(False)
check(not bz.flits() and STORE[("kaccessrc", "Bell", "VisibleBell")] == "false", "Flash the screen off")

check(bz.kan_mono() and not bz.mono(), "Mono audio: offered when WirePlumber has the setting, off")
check(bz.zet_mono(True) and bz.mono() and any("--save" in c for c in calls_of("wpctl")),
      "Mono audio on: wpctl settings --save node.features.audio.mono true")
FAKE["wpctl"] = "node.restore-default-targets\n"
check(not bz.kan_mono(), "Mono audio: not offered when this WirePlumber does not have the setting")

# ------------------------------------------------------------------------------------- keys and keyboard ---
for name, (group, key) in (("stuitertoetsen", ("Keyboard", "BounceKeys")), ("muistoetsen", ("Mouse", "MouseKeys"))):
    bz.zet_toetshulp(name, True)
    on = STORE.get(("kaccessrc", group, key)) == "true" and bz.toetshulp(name)
    bz.zet_toetshulp(name, False)
    check(on and STORE.get(("kaccessrc", group, key)) == "false" and not bz.toetshulp(name),
          f"{name}: kaccessrc [{group}] {key}")

apps = TMP / "applications"
apps.mkdir()
os.environ["BUGOS_APPLICATIONS"] = str(apps)
check(bz.schermtoetsenbord_bestand() == "" and not bz.schermtoetsenbord_keuzes()
      and bz.zet_schermtoetsenbord("always") is False,
      "On-screen keyboard: not offered (and never turned on) without Plasma Keyboard or Maliit")
(apps / "com.github.maliit.keyboard.desktop").touch()
check(bz.schermtoetsenbord_bestand().endswith("com.github.maliit.keyboard.desktop"), "On-screen keyboard: Maliit")
(apps / "org.kde.plasma.keyboard.desktop").touch()
INPUT_METHOD = ("kwinrc", "Wayland", "InputMethod")
check(bz.schermtoetsenbord() == "never", "On-screen keyboard: 'Never' as long as KWin has no input method to show")
STORE[INPUT_METHOD] = "/usr/share/applications/org.fcitx.Fcitx5.desktop"
check(bz.schermtoetsenbord() == "never", "On-screen keyboard: another input method (Chinese, Japanese) is not a keyboard on "
      "the screen")
for choice, number in (("always", 2), ("touch", 1), ("never", 0)):
    ok = bz.zet_schermtoetsenbord(choice)
    check(ok and FAKE["vk"] == {"mode": number} and STORE.get(("kwinrc", "Wayland", "VirtualKeyboardMode")) == str(number)
          and bz.schermtoetsenbord() == choice,
          f"On-screen keyboard '{choice}': KWin does it now (mode {number}) and after the next sign-in")
check(STORE[INPUT_METHOD].endswith("org.kde.plasma.keyboard.desktop"), "On-screen keyboard: Plasma Keyboard is KWin's input "
      "method")
check(bz.schermtoetsenbord_keuzes() == ("never", "always"),
      "On-screen keyboard: 'With touch' is not offered without a touch screen (it would do the same as 'Never')")
for kind in ("touch", "tabletTool"):
    FAKE["inputs"]["event9"] = kind
    check(bz.schermtoetsenbord_keuzes() == ("never", "touch", "always"), f"On-screen keyboard: 'With touch' is offered ({kind})")
# A KWin before `mode`: on means with touch, and it cannot do always.
FAKE["vk"] = {"enabled": False}
check(bz.schermtoetsenbord_keuzes() == ("never", "touch") and bz.schermtoetsenbord() == "never"
      and bz.zet_schermtoetsenbord("touch") and FAKE["vk"] == {"enabled": True} and bz.schermtoetsenbord() == "touch"
      and STORE.get(("kwinrc", "Wayland", "VirtualKeyboardEnabled")) == "true",
      "On-screen keyboard: with an older KWin the old property still works")
del FAKE["inputs"]["event9"]
check(not bz.schermtoetsenbord_keuzes(), "On-screen keyboard: not offered when only 'Never' is left (an older KWin, no touch "
      "screen)")
FAKE["vk"] = {}
check(bz.zet_schermtoetsenbord("always") is False, "On-screen keyboard: False when KWin does not take it")

check(not bz.live_captions(), "Live captions: not installed (flatpak info fails)")
FAKE["flatpak"] = 0
check(bz.live_captions() and calls_of("flatpak")[-1][-1] == "net.sapples.LiveCaptions",
      "Live captions: installed (flatpak info net.sapples.LiveCaptions)")

# ----------------------------------------------------------------------------- Windows key + Ctrl + Enter ---
panel = (ROOT / "system_files/usr/bin/bugos-panel").read_text(encoding="utf-8")
check('"schermlezer|org.kde.screenreader.desktop|toggleScreenReader|Meta+Alt+S|Meta+Alt+S,Meta+Ctrl+Return"' in panel,
      "Screen reader: bugos-panel adds Windows key + Ctrl + Enter to KDE's Meta+Alt+S")

# ------------------------------------------------------------------------------------------------ the page ---
os.environ["BUGOS_INSTELLINGEN_VOORBEELD"] = "1"
bi.VOORBEELD = True
loader = importlib.machinery.SourceFileLoader("bugos_settings_app", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec_ = importlib.util.spec_from_loader("bugos_settings_app", loader)
mod = importlib.util.module_from_spec(spec_)
sys.modules["bugos_settings_app"] = mod
loader.exec_module(mod)

from PySide6.QtCore import QThreadPool  # noqa: E402

from bugos_ui import Rij  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
win = mod.Instellingen("start")
win.resize(1120, 900)
win.show()


def settle() -> None:
    for _ in range(6):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


win.ga_naar("zien")
settle()
page = win.paginas["zien"]


def shown() -> list[str]:
    return [r.titel.text() for r in page.findChildren(Rij) if r.isVisibleTo(page)]


titles = shown()
want = ["Large text", "Animation effects", "Big mouse pointer", "Pointer colour", "Zoom",
        "Colour filter", "Invert colours", "Mono audio", "Flash the screen for alerts", "Live captions",
        "Sticky keys", "Slow keys", "Bounce keys", "Mouse keys", "On-screen keyboard", "Screen reader"]
check(all(w in titles for w in want), f"page: every row in the preview ({[w for w in want if w not in titles]})")
check(mod.GROEP_VAN["zien"].naam() == "Accessibility" and page.titel_en == "Accessibility",
      "page: Settings > Accessibility (the page key stays 'zien')")
check(page.captions_knop.text() == "Get it in the Store", "Live captions: 'Get it in the Store' when not installed")
page.zet_filter("deuteranopie")
settle()
check(bi._VB["kleurfilter"] == "deuteranopie" and page.filter_knop.text().startswith("Red-green (green weak"),
      "page: choosing a colour filter saves it and shows its name")
check("Windows key + Ctrl + Enter" in page.lezer_rij.uitleg.text(), "page: the screen reader names its shortcut")
bi._VB["kleurfilter"] = "uit"
real_filter, bi.zet_kleurfilter = bi.zet_kleurfilter, lambda _filter: False
page.zet_filter("grijs")
settle()
check(page.melding.isVisibleTo(page.window()) and page.melding.tekst.text() == "That did not work."
      and page.filter_knop.text() == "Off", f"page: a colour filter that did not work says so, and the button says Off "
      f"({page.melding.tekst.text()!r}, {page.filter_knop.text()!r})")
bi.zet_kleurfilter = real_filter


def osk_row() -> tuple[list[str], list[str]]:
    """The choices of On-screen keyboard that you see, and which one is chosen."""
    buttons = [b for b in page.osk.knoppen.values() if b.isVisibleTo(page)]
    return [b.text() for b in buttons], [b.text() for b in buttons if b.isChecked()]


check(osk_row() == (["Never", "With touch", "Always"], ["Never"]), f"page: when the on-screen keyboard shows {osk_row()}")
page.osk.knoppen["always"].click()
settle()
check(bi._VB["schermtoetsenbord"] == "always" and osk_row()[1] == ["Always"], "page: choosing 'Always' saves it")
real_osk, bi.zet_schermtoetsenbord = bi.zet_schermtoetsenbord, lambda _choice: False
page.osk.knoppen["touch"].click()
settle()
check(page.melding.tekst.text() == "That did not work." and osk_row()[1] == ["Always"],
      f"page: a choice KWin does not take says so, and the row shows what it is {osk_row()}")
bi.zet_schermtoetsenbord = real_osk

# What this image cannot do is hidden, and logged; a card with nothing left goes with its heading.
state = (True, False, False, True, False, "zwart", [], "uit", False, False, False, False, False, False, False, False, False, (),
         "never")
page.toon(state)
settle()
titles = shown()
gone = ["Screen reader", "Pointer colour", "Colour filter", "Invert colours", "Mono audio", "Flash the screen for alerts",
        "Live captions", "On-screen keyboard"]
check(not any(g in titles for g in gone) and "Large text" in titles and "Sticky keys" in titles,
      f"page: rows the image cannot do are not shown ({[g for g in gone if g in titles]})")
check(not page.filter_kaart.isVisibleTo(page) and not page.filter_kop.isVisibleTo(page)
      and not page.horen_kaart.isVisibleTo(page) and not page.horen_kop.isVisibleTo(page),
      "page: the Colour filters and Hearing cards go with their headings when nothing is left")
journal = (TMP / "journal.log").read_text(encoding="utf-8") if (TMP / "journal.log").exists() else ""
check(all(f"{g} hidden:" in journal for g in gone) and "Text cursor thickness hidden:" in journal,
      "page: each hidden row is logged to the journal, and why")

page.toon((*state[:-2], ("never", "always"), "touch"))
settle()
check(osk_row() == (["Never", "Always"], ["Never"]),
      f"page: without a touch screen 'With touch' is left out, and shown as 'Never' {osk_row()}")

# --------------------------------------------------------------- what the screen reader says by itself (B405) ---
# Qt on Linux passes an Announcement on to the screen reader, and drops an Alert (checked with Orca in the image).
import bugos_rustig  # noqa: E402
import bugos_wachtwoord_venster as password  # noqa: E402
import bugos_widgets  # noqa: E402
from bugos_ui import Banner  # noqa: E402
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent  # noqa: E402
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget  # noqa: E402

said: list[str] = []


def heard(event) -> None:
    if isinstance(event, QAccessibleAnnouncementEvent):
        said.append(event.message())


real_update, QAccessible.updateAccessibility = QAccessible.updateAccessibility, heard


def says(action, *expected: str) -> tuple[bool, str]:
    said.clear()
    action()
    settle()
    return said == list(expected), f"({said})"


ok, why = says(lambda: page.melding.toon("That did not work.", "fout"), "That did not work.")
check(ok, f"screen reader: says a toast {why}")
ok, why = says(lambda: page.melding.toon("That did not work.", "fout"), "That did not work.")
check(ok, f"screen reader: says the same toast again when it comes again {why}")
box = QStackedWidget()
first, second, edge = QWidget(), QWidget(), QWidget()
for place in (first, second):
    box.addWidget(place)
    QVBoxLayout(place)
QVBoxLayout(edge)
banner, other, framed = Banner(), Banner(), Banner("", "info")
first.layout().addWidget(banner)
second.layout().addWidget(other)
edge.layout().addWidget(framed)
first.layout().addWidget(edge)
edge.hide()
box.resize(600, 300)
box.show()
settle()
ok, why = says(lambda: banner.zet("The disk is full.", "fout"), "The disk is full.")
check(ok, f"screen reader: says a banner {why}")
ok, why = says(lambda: banner.zet("The disk is full.", "fout"))
check(ok, f"screen reader: a page that shows its banner again after a refresh does not repeat it {why}")
ok, why = says(lambda: (banner.zet(""), settle(), banner.zet("The disk is full.", "fout")), "The disk is full.")
check(ok, f"screen reader: a banner that was gone and comes back is said again {why}")
ok, why = says(lambda: [banner.zet(f"Copying… {n} %", "bezig") for n in (1, 2, 3)])
check(ok, f"screen reader: progress is not said {why}")
ok, why = says(lambda: other.zet("Installed.", "goed"))
check(ok, f"screen reader: a banner on a page that is not open is not said {why}")
ok, why = says(lambda: (framed.zet("Saved.", "goed"), edge.show()), "Saved.")
check(ok, f"screen reader: a banner in a frame that is shown after it (Photos, Music, PDF) is said {why}")
ok, why = says(lambda: first.layout().addWidget(Banner("Tested by BugOS.", "info")))
check(ok, f"screen reader: a text that belongs to a page (Store) is not said when the page opens {why}")
toast = bugos_rustig.Toast(box)
ok, why = says(lambda: toast.toon("Copied."), "Copied.")
check(ok, f"screen reader: says the label of the Snipping Tool and Characters {why}")
box.hide()
ask = password.voorbeeld_venster()
ask.show()
settle()
win.ga_naar("tijd")
settle()
clock = win.paginas["tijd"]
ok, why = says(lambda: clock.show_language_notice(True), "Sign out to apply the new language.")
check(ok, f"screen reader: after you choose another language, says that you have to sign out {why}")
ok, why = says(lambda: clock.show_language_notice(True))
check(ok, f"screen reader: and does not repeat it when the page reads again {why}")
ok, why = says(ask.fout_wachtwoord)
check(len(said) == 1 and said[0] == ask.regel.text() != "", f"screen reader: the password window says that the password is wrong {why}")
ask.hide()
from bugos_settings_shortcuts import KeyCaptureDialog  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

keys = KeyCaptureDialog(win, "Lock", [])
keys.show()
settle()
ok, why = says(lambda: QTest.keyClick(keys, Qt.Key.Key_J, Qt.KeyboardModifier.ControlModifier), "Ctrl+J")
check(ok, f"screen reader: 'Change shortcut' says which keys it has recorded {why}")
ok, why = says(lambda: QTest.keyClick(keys, Qt.Key.Key_E), "E needs Ctrl, Alt or Win")
check(ok, f"screen reader: and why it did not take a key {why}")
keys.reject()
QAccessible.updateAccessibility = real_update

# ------------------------------------------------------ the row that the screen reader hears in a list (B406) ---
import screen_reader  # noqa: E402
from bugos_settings_onderdelen import KiesDialoog  # noqa: E402
from bugos_ui import Zijbalk  # noqa: E402

DOWN, UP = Qt.Key.Key_Down, Qt.Key.Key_Up
bar = Zijbalk()
for section, parts in (("System", ("Display", "Sound", "Power")), ("Internet", ("Wi-Fi", "Proxy")),
                       ("Personal", ("Theme", "Taskbar")), ("Apps", ())):
    bar.voeg_toe("lijn:computer", section, section)
    for part in parts:
        bar.voeg_deel(part, part, section)
bar.currentRowChanged.connect(lambda row: bar.zet_open(bar.ouder(bar.sleutel(row)) or bar.sleutel(row)))
bar.resize(260, 500)
bar.show()
bar.setCurrentRow(1)
settle()
wrong = screen_reader.wrong_rows(bar, DOWN, DOWN, DOWN, DOWN, DOWN, DOWN, DOWN, UP, UP, UP)
check(not wrong, f"screen reader: in the sidebar it hears the page you are on, with sections folded above it ({wrong})")
# Folded to its icons (B669) an arrow key goes to the next icon. The row of a sub-page is not on the screen then, and a
# screen reader says nothing about such a row: it hears the section and the page.
bar.setCurrentRow(1)
bar.fold(True)
settle()
steps = []
with screen_reader.heard() as events:
    for key in (DOWN, DOWN, DOWN, DOWN, UP, UP):
        events.clear()
        QTest.keyClick(bar, key)
        settle()
        steps.append((bar.sleutel(bar.currentRow()),
                      [name for kind, name in events if kind in ("Focus", "SelectionAdd", "Announcement")]))
check(steps == [("Wi-Fi", ["Internet, Wi-Fi"]), ("Theme", ["Personal, Theme"]), ("Apps", ["Apps", "Apps"]), ("Apps", []),
                ("Theme", ["Personal, Theme"]), ("Wi-Fi", ["Internet, Wi-Fi"])],
      f"screen reader: in a sidebar with only icons it hears the section and the page that opens, once ({steps})")
bar.hide()
pick = KiesDialoog(win, "Time zone", [(n, n) for n in ("Amsterdam", "Berlin", "Bern", "Cairo", "Dublin", "Lisbon", "Baku")],
                   "Amsterdam", "Search")
pick.show()
settle()
pick.zoekveld.setText("b")
pick.lijst.setCurrentRow(1)
wrong = screen_reader.wrong_rows(pick.lijst, DOWN, DOWN, DOWN, DOWN, UP, UP)
check(not wrong, f"screen reader: in a list you have searched it hears the row you are on ({wrong})")
pick.reject()

# --------------------------------------------- what the screen reader hears that a drop-down list is for (B689) ---
import shiboken6  # noqa: E402
from bugos_ui import DropDown  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

window = QWidget()
lay = QVBoxLayout(window)
beside = QLabel("Paper")
paper, colour, size = lists = DropDown(), DropDown(), DropDown()
size.setEditable(True)
for box, name in zip(lists, ("Paper", "Colour", "Size")):
    box.addItems(["1", "2"])
    box.setAccessibleName(name)
    lay.addWidget(box)
beside.setBuddy(paper)
lay.addWidget(beside)
window.show()
heard = [screen_reader.list_labels(box) for box in lists]
check(heard == [["Paper"], ["Colour"], ["Size"]],
      f"screen reader: a drop-down list says once what it is for, also with a label beside it ({heard})")
check(QAccessible.queryAccessibleInterface(size.lineEdit()).text(QAccessible.Text.Name) == "Size",
      "screen reader: and so does the field of a list in which you can type")
other = QWidget()
QVBoxLayout(other).addWidget(colour)
colour.setAccessibleName("Ink")
other.show()
heard = screen_reader.list_labels(colour)
check(heard == ["Ink"], f"screen reader: also with another name and in another window ({heard})")
check(all(not x.isVisible() for box in lists for x in box.findChildren(QLabel)), "screen reader: you see nothing of that name")
owners = [shiboken6.dump(box).split("parent.")[1].split("PySide6.QtWidgets.")[1].split(" ")[0] for box in lists]
check(owners == ["QLabel", "QWidget", "QWidget"],
      f"screen reader: in Python too such a list belongs to its window, not to the label inside it: PySide would hang ({owners})")
window.close()
other.close()

# ------------------------------------------------- what is on the right of a row follows its title (B410) ---
# (Of which row a button is: tools/test_accessible_names.py looks at that in every window.)
from PySide6.QtWidgets import QHBoxLayout, QWidget  # noqa: E402

from bugos_settings_onderdelen import Regelaar  # noqa: E402
from bugos_ui import Knop, Schuif  # noqa: E402

both = QWidget()
QHBoxLayout(both)
copy, own = Knop("Copy"), Knop("Details")
own.setAccessibleDescription("Of the report")
for button in (copy, own):
    both.layout().addWidget(button)
switch, slider = Schuif(), Regelaar(5)
rows = [Rij("info", "Old title", "", right) for right in (both, switch, slider)]
for row in rows:
    row.zet_titel("New title")
heard = [copy.accessibleDescription(), own.accessibleDescription(), switch.accessibleName(), slider.balk.accessibleName()]
check(heard == ["New title", "Of the report", "New title", "New title"],
      f"screen reader: with another title for a row, its button, switch and slider have that one too ({heard})")

# ------------------------------- "Animation effects" off stops the movement, also in programs that are open (B415) ---
import bugos_ui  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

os.environ["BUGOS_ANIMATIES"] = "1"   # (a test has none otherwise)
moves = {}
for speed in ("1", "0"):
    (TMP / "home/.config/kdeglobals").write_text(f"[KDE]\nAnimationDurationFactor={speed}\n")
    QTest.qWait(600)   # an open program looks 0.3 s after the change
    tried, faded = Schuif(), QWidget()
    tried.click()
    places = {tried.stand}
    for _ in range(20):
        QTest.qWait(10)
        places.add(tried.stand)
    bugos_ui.vervaag_in(faded)
    moves[speed] = any(0 < place < 1 for place in places), faded.graphicsEffect() is not None
    check(tried.stand == 1, f"animations: a switch that you click ends as on (speed {speed}: {tried.stand})")
check(moves["1"] == (True, True), f"animations on: a switch slides and a page fades in ({moves['1']})")
check(moves["0"] == (False, False), f"animations off: a switch does not slide and a page does not fade in ({moves['0']})")
del os.environ["BUGOS_ANIMATIES"]

print()
print("All accessibility checks passed." if not failures else f"{failures} check(s) FAILED.")
sys.exit(1 if failures else 0)
