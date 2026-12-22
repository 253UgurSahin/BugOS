"""The KDE settings modules (KCMs) as BugOS shows them: read, sorted into plain groups, and opened.

KDE System Settings is one big app with about seventy modules ("KCMs"). BugOS does not show that app any more. Instead
Settings > Updates and system > Advanced lists every module that is installed, in plain groups, with search. A module
that BugOS already has a page for (display, sound, Wi-Fi...) opens that BugOS page. Any other module opens on its own
with kcmshell6: one small window with just that module, not the whole KDE app.

Where the list comes from (nothing is copied from KDE, only read on the computer):
  * the Qt plugins in <qt6 plugins>/plasma/kcms/systemsettings{,_qwidgets}/*.so. Their JSON metadata (KPlugin: Name,
    Name[nl], Description, Icon; X-KDE-Keywords; X-KDE-System-Settings-Parent-Category) is read with QPluginLoader,
    which reads the metadata without loading the plugin;
  * the kcm_*.desktop files in /usr/share/applications, for modules that have no plugin there.

No widgets here: bugos-settings also uses this (for 'systemsettings kcm_x', see /usr/libexec/bugos-systemsettings)
before it opens a window. Tested by tools/test_settings_advanced.py.
"""

from __future__ import annotations

import fnmatch
import glob
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from bugos_base import start, t, zoeksleutel

# The real KDE app, after build_files/style.sh has put the BugOS wrapper in its place (/usr/bin/systemsettings).
KDE_SYSTEMSETTINGS = os.environ.get("BUGOS_KDE_SYSTEMSETTINGS", "/usr/libexec/kde-systemsettings")
WRAPPER = "/usr/libexec/bugos-systemsettings"

# Plugin folders, in every place a Fedora (lib64) or another distribution (lib, lib/<triplet>) keeps Qt 6 plugins.
PLUGIN_GLOBS = (
    "/usr/lib*/qt6/plugins/plasma/kcms/systemsettings",
    "/usr/lib*/qt6/plugins/plasma/kcms/systemsettings_qwidgets",
    "/usr/lib/*/qt6/plugins/plasma/kcms/systemsettings",
    "/usr/lib/*/qt6/plugins/plasma/kcms/systemsettings_qwidgets",
)
DESKTOP_DIR = "/usr/share/applications"
DISPLAY_MANAGER = "/etc/systemd/system/display-manager.service"


@dataclass
class KdeModule:
    id: str              # 'kcm_kscreen'
    name: str            # in the language of the computer, when KDE has a translation
    comment: str = ""
    icon: str = ""       # a theme icon name
    keywords: str = ""   # extra words to find it by (KDE's own, in both languages when present)
    category: str = ""   # KDE's X-KDE-System-Settings-Parent-Category
    group: str = ""      # a key of GROUPS, see group_of()
    page: str = ""       # the BugOS Settings page that does the same, or ''
    names: str = ""      # the name in English, Dutch and the language of the computer, one per line (search)
    search: str = ""     # names, descriptions and keywords in those languages, as zoeksleutel() text (Settings search)


# ---------------------------------------------------------------- groups ---
# Our own plain groups (not KDE's categories): key, icon, Dutch and English heading. In this order on the page.
GROUPS = (
    ("look", "palet", "Uiterlijk en stijl", "Appearance and style"),
    ("windows", "schermen", "Vensters en bureaublad", "Windows and desktop"),
    ("devices", "muis", "Apparaten en invoer", "Devices and input"),
    ("network", "wereld", "Netwerk en accounts", "Network and accounts"),
    ("language", "vlag", "Taal, tijd en toegankelijkheid", "Language, time and accessibility"),
    ("apps", "apps", "Apps en bestanden", "Apps and files"),
    ("system", "computer", "Systeem", "System"),
    ("other", "meer", "Overig", "Other"),
)
GROUP_KEYS = tuple(g[0] for g in GROUPS)

# Known modules (fnmatch patterns on the id) per group. The first match wins.
KNOWN = (
    ("look", ("kcm_lookandfeel", "kcm_colors", "kcm_style", "kcm_desktoptheme", "kcm_icons", "kcm_cursortheme",
              "kcm_fonts", "kcm_splashscreen", "kcm_kwindecoration", "kcm_wallpaper", "kcm_soundtheme",
              "kcm_gtk*", "kcm_plymouth")),
    ("windows", ("kcm_kwin*", "kcm_workspace", "kcm_activities", "kcm_plasmasearch", "kcm_krunnersettings",
                 "kcm_screenlocker", "kcm_smserver", "kcm_virtualdesktops", "kcm_desktoppaths", "kcm_kwinrules")),
    ("devices", ("kcm_mouse", "kcm_touchpad", "kcm_keyboard", "kcm_keys", "kcm_tablet", "kcm_wacomtablet",
                 "kcm_gamecontroller", "kcm_touchscreen", "kcm_virtualkeyboard", "kcm_kscreen", "kcm_nightlight",
                 "kcm_nighttime", "kcm_kgamma", "kcm_pulseaudio", "kcm_bluetooth", "kcm_printer_manager",
                 "kcm_device_automounter", "kcm_solid_actions", "kcm_thunderbolt", "kcm_kamera", "kcm_powerdevil*",
                 "kcm_mobile_power", "kcm_cddb", "kcm_audiocd")),
    ("network", ("kcm_networkmanagement", "kcm_proxy", "kcm_netpref", "kcm_kaccounts", "kcm_kdeconnect",
                 "kcm_webshortcuts", "kcm_cookies", "kcm_smb", "kcm_bolt")),
    ("language", ("kcm_regionandlang", "kcm_clock", "kcm_spellchecking", "kcm_access")),
    ("apps", ("kcm_componentchooser", "kcm_filetypes", "kcm_autostart", "kcm_flatpak", "kcm_recentFiles",
              "kcm_baloofile", "kcm_trash", "kcm_kwallet*")),
    ("system", ("kcm_users", "kcm_sddm", "kcm_updates", "kcm_firewall", "kcm_kded", "kcm_feedback",
                "kcm_about-distro", "kcm_qtquicksettings", "kcm_disks", "kcm_smart", "kcm_landingpage",
                "kcm_plasma-firewall")),
)

# A KDE category we do not know yet: words in it say where it goes.
CATEGORY_WORDS = (
    ("look", ("appearance", "theme", "style", "color", "colour", "font", "icon", "cursor", "lookandfeel")),
    ("windows", ("window", "desktop", "workspace", "kwin", "search", "session", "activit", "screenlock")),
    ("devices", ("input", "keyboard", "mouse", "display", "monitor", "audio", "sound", "power", "hardware", "device",
                 "printer", "bluetooth", "touch", "removable", "storage")),
    ("network", ("network", "connect", "account", "proxy", "internet")),
    ("language", ("regional", "language", "locale", "accessib", "time", "spell")),
    ("apps", ("application", "file", "default", "personal")),
    ("system", ("system", "admin", "security", "privacy", "users", "login", "boot")),
)

# Modules that BugOS Settings already does itself, in plain words: module id -> BugOS page. These open in BugOS.
COVERED = {
    "kcm_networkmanagement": "wifi",
    "kcm_bluetooth": "bluetooth",
    "kcm_printer_manager": "printers",
    "kcm_pulseaudio": "geluid",
    "kcm_kscreen": "scherm",
    "kcm_nightlight": "scherm",
    "kcm_nighttime": "scherm",
    "kcm_powerdevilprofilesconfig": "energie",
    "kcm_colors": "uiterlijk",
    "kcm_wallpaper": "uiterlijk",
    "kcm_lookandfeel": "uiterlijk",
    "kcm_notifications": "meldingen",
    "kcm_mouse": "muis",
    "kcm_touchpad": "muis",
    "kcm_keyboard": "toetsenbord",
    "kcm_keys": "shortcuts",
    "kcm_access": "zien",
    "kcm_regionandlang": "tijd",
    "kcm_clock": "tijd",
    "kcm_users": "inloggen",
    "kcm_screenlocker": "inloggen",
    "kcm_autostart": "opstarten",
    "kcm_componentchooser": "programmas",
    "kcm_firewall": "firewall",
    "kcm_plasma-firewall": "firewall",
    "kcm_recentFiles": "privacy",
    "kcm_updates": "updates",
    "kcm_about-distro": "over",
}

# Modules that change how all of BugOS looks: the row says so, so nobody is surprised.
CHANGES_LOOK = ("kcm_style", "kcm_desktoptheme", "kcm_icons", "kcm_cursortheme", "kcm_kwindecoration",
                "kcm_splashscreen", "kcm_sddm", "kcm_kwintabbox", "kcm_fonts", "kcm_plymouth")

# For the preview (BUGOS_INSTELLINGEN_VOORBEELD) and the tests: a small, made-up set that looks like a real computer.
SAMPLE = (
    # id, English name, Dutch name, English comment, Dutch comment, icon, KDE category
    ("kcm_kscreen", "Display Configuration", "Beeldscherminstellingen", "Manage and configure monitors and displays",
     "Beeldschermen beheren en instellen", "preferences-desktop-display-randr", "display"),
    ("kcm_pulseaudio", "Sound", "Geluid", "Configure audio devices", "Geluidsapparaten instellen", "audio-volume-high",
     "audio"),
    ("kcm_style", "Application Style", "Toepassingsstijl", "Configure application style and behavior",
     "Stijl en gedrag van toepassingen instellen", "preferences-desktop-theme-applications", "appearanceandstyle"),
    ("kcm_fonts", "Fonts", "Lettertypen", "Configure user interface fonts", "Lettertypen van de schermen instellen",
     "preferences-desktop-font", "appearanceandstyle"),
    ("kcm_icons", "Icons", "Pictogrammen", "Choose icon theme", "Pictogramthema kiezen", "preferences-desktop-icons",
     "appearanceandstyle"),
    ("kcm_kwin_effects", "Desktop Effects", "Bureaubladeffecten", "Configure desktop effects",
     "Bureaubladeffecten instellen", "preferences-desktop-effects", "windowmanagement"),
    ("kcm_kwinrules", "Window Rules", "Vensterregels", "Configure settings specifically for a window",
     "Instellingen voor één bepaald venster", "preferences-system-windows-actions", "windowmanagement"),
    ("kcm_keys", "Shortcuts", "Sneltoetsen", "Configure keyboard shortcuts", "Sneltoetsen instellen",
     "preferences-desktop-keyboard-shortcut", "keyboard"),
    ("kcm_tablet", "Drawing Tablet", "Tekentablet", "Configure drawing tablets", "Tekentablets instellen",
     "preferences-desktop-tablet", "input-devices"),
    ("kcm_proxy", "Proxy", "Proxy", "Configure the proxy servers used", "De gebruikte proxyservers instellen",
     "preferences-system-network-proxy", "networksettings"),
    ("kcm_spellchecking", "Spell Check", "Spellingcontrole", "Configure the spell checker",
     "De spellingcontrole instellen", "tools-check-spelling", "regionalsettings"),
    ("kcm_filetypes", "File Associations", "Bestandskoppelingen", "Configure file associations",
     "Bestandskoppelingen instellen", "preferences-desktop-filetype-association", "applications"),
    ("kcm_kded", "Background Services", "Achtergronddiensten", "Configure background services",
     "Achtergronddiensten instellen", "preferences-system-session-services", "session"),
    ("kcm_futuregadget", "Future Gadget", "Toekomstig apparaatje", "A module BugOS does not know yet",
     "Een onderdeel dat BugOS nog niet kent", "preferences-other", "mystery"),
)


def group_of(module_id: str, category: str = "") -> str:
    """The BugOS group of a module: by its id when we know it, else by the words in KDE's category."""
    for key, patterns in KNOWN:
        if any(fnmatch.fnmatchcase(module_id, p) for p in patterns):
            return key
    cat = category.lower()
    for key, words in CATEGORY_WORDS:
        if any(w in cat for w in words):
            return key
    return "other"


def group_name(key: str) -> str:
    for k, _icon, nl, en in GROUPS:
        if k == key:
            return t(nl, en)
    return t("Overig", "Other")


def group_icon(key: str) -> str:
    return next((icon for k, icon, _nl, _en in GROUPS if k == key), "meer")


def page_for(module_id: str) -> str:
    """The BugOS Settings page that does what this module does, or ''. Also for an id without 'kcm_' ('kscreen')."""
    return COVERED.get(module_id) or COVERED.get("kcm_" + module_id, "")


# ---------------------------------------------------------------- reading ---

def _localized(data: dict, key: str, lang: str) -> str:
    """data['Name[nl]'] when there is one for this language (also 'nl_BE' -> 'nl'), else data['Name']."""
    for k in (f"{key}[{lang}]", f"{key}[{lang.split('_')[0]}]"):
        if data.get(k):
            return str(data[k])
    return str(data.get(key) or "")


def _in_languages(data: dict, key: str, lang: str, sep: str = " ") -> list[str]:
    """data[key], data[key[nl]] and data[key[<lang>]], without doubles: what Settings search matches in. Only these
    languages, not the forty others KDE ships (a Dutch user typing a short word should not hit a Turkish keyword)."""
    short = lang.split("_")[0]
    found = [str(data.get(k) or "") for k in (key, f"{key}[nl]", f"{key}[en]", f"{key}[{lang}]", f"{key}[{short}]")]
    return [v.replace(sep, " ") if sep != " " else v for v in dict.fromkeys(found) if v]


def search_fields(data: dict, names_from: dict, lang: str, keyword_keys: tuple[str, ...],
                  description_key: str, sep: str = ",") -> tuple[str, str]:
    """(names, search) of a module for Settings search; see KdeModule."""
    names = _in_languages(names_from, "Name", lang)
    words = names + _in_languages(names_from, description_key, lang)
    for k in keyword_keys:
        words += _in_languages(data, k, lang, sep)
    return "\n".join(names), zoeksleutel(" ".join(words).replace(";", " ").replace(",", " "))


def for_this_computer(module_id: str, meta: dict, platform: str = "") -> bool:
    """Does this module do anything here? KDE's own System Settings leaves out the first two kinds as well."""
    only = meta.get("X-KDE-OnlyShowOnQtPlatforms")
    if only and platform and platform not in (only if isinstance(only, list) else str(only).split(",")):
        return False   # for example an X11-only module on Wayland
    forms = (meta.get("KPlugin") or {}).get("FormFactors")
    if forms and "desktop" not in forms:
        return False   # made for phones and tablets (Plasma Mobile's Energy, Wi-Fi, Hotspot)
    if module_id == "kcm_plasmalogin":   # BugOS starts SDDM; Plasma Login is only its reserve (bugos-inlogscherm)
        return os.path.basename(os.path.realpath(DISPLAY_MANAGER)) == "plasmalogin.service"
    return True


def module_from_metadata(module_id: str, meta: dict, lang: str, platform: str = "") -> KdeModule | None:
    """A module from the JSON metadata of a KCM plugin (the 'MetaData' object). None when it should not be listed."""
    plugin = meta.get("KPlugin") or {}
    name = _localized(plugin, "Name", lang)
    if not name or not for_this_computer(module_id, meta, platform):
        return None
    keywords = " ".join(str(v) for k, v in meta.items() if k.startswith("X-KDE-Keywords"))
    category = str(meta.get("X-KDE-System-Settings-Parent-Category") or "")
    names, search = search_fields(meta, plugin, lang, ("X-KDE-Keywords",), "Description")
    return KdeModule(module_id, name, _localized(plugin, "Description", lang), str(plugin.get("Icon") or ""),
                     keywords, category, group_of(module_id, category), page_for(module_id), names,
                     zoeksleutel(f"{search} {module_id}"))


def read_desktop_file(path: str | Path) -> dict:
    """The [Desktop Entry] keys of a .desktop file (no escapes, no other groups: enough for a name and an icon)."""
    keys: dict = {}
    group = ""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return keys
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            group = line
        elif group == "[Desktop Entry]" and "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            keys[k.strip()] = v.strip()
    return keys


def module_from_desktop(module_id: str, keys: dict, lang: str) -> KdeModule | None:
    name = _localized(keys, "Name", lang)
    if not name or keys.get("Type", "Application") != "Application":
        return None
    keywords = " ".join(v for k, v in keys.items() if k.startswith(("Keywords", "X-KDE-Keywords")))
    category = keys.get("X-KDE-System-Settings-Parent-Category", "")
    names, search = search_fields(keys, keys, lang, ("Keywords", "X-KDE-Keywords"), "Comment", ";")
    return KdeModule(module_id, name, _localized(keys, "Comment", lang), keys.get("Icon", ""), keywords.replace(";", " "),
                     category, group_of(module_id, category), page_for(module_id), names,
                     zoeksleutel(f"{search} {module_id}"))


def plugin_dirs() -> list[str]:
    extra = os.environ.get("BUGOS_KCM_DIRS")
    if extra:
        return [d for d in extra.split(":") if d]
    seen: list[str] = []
    for pattern in PLUGIN_GLOBS:
        for d in sorted(glob.glob(pattern)):
            real = os.path.realpath(d)
            if os.path.isdir(d) and real not in seen:
                seen.append(real)
    return seen


def plugin_metadata(path: str) -> dict:
    """The 'MetaData' object of a Qt plugin, without loading it (QPluginLoader reads it from the file)."""
    from PySide6.QtCore import QPluginLoader
    loader = QPluginLoader(path)
    data = loader.metaData() or {}
    meta = data.get("MetaData") if isinstance(data, dict) else None
    return meta if isinstance(meta, dict) else {}


def installed_modules(lang: str, platform: str = "", dirs: list[str] | None = None,
                      desktop_dir: str | None = None, metadata=plugin_metadata) -> list[KdeModule]:
    """Every KDE settings module on this computer, sorted by group and then name. Slow-ish (it reads ~70 files):
    call it in the background."""
    found: dict[str, KdeModule] = {}
    left_out: set[str] = set()   # their .desktop file does not say why: it must not bring them back
    for d in plugin_dirs() if dirs is None else dirs:
        for so in sorted(Path(d).glob("*.so")):
            module_id = so.stem
            if module_id in found:
                continue
            try:
                meta = metadata(str(so))
                m = module_from_metadata(module_id, meta, lang, platform)
                if m is None and not for_this_computer(module_id, meta, platform):
                    left_out.add(module_id)
            except (OSError, ValueError, TypeError):
                m = None
            if m is not None:
                found[module_id] = m
    for f in sorted(Path(desktop_dir or os.environ.get("BUGOS_KCM_DESKTOP_DIR", DESKTOP_DIR)).glob("kcm_*.desktop")):
        if f.stem not in found and f.stem not in left_out:
            m = module_from_desktop(f.stem, read_desktop_file(f), lang)
            if m is not None:
                found[f.stem] = m
    return sort_modules(found.values())


# KDE's own keywords of a few sample modules (English, then Dutch), as their metadata has them.
SAMPLE_KEYWORDS = {
    "kcm_spellchecking": ("spell,spellings,grammar check,spell check,autocorrect,dictionary,sonnet",
                          "spelling,grammatica controle,spellingcontrole,automatisch corrigeren,woordenboek"),
    "kcm_kscreen": ("display,monitor,screen,scale,resolution,refresh rate,hdr,vrr",
                    "scherm,monitor,schaal,resolutie,vernieuwingssnelheid,hdr"),
    "kcm_fonts": ("fonts,font size,anti-aliasing,hinting", "lettertypen,lettergrootte,anti-aliasing"),
}


def sample_modules(lang: str) -> list[KdeModule]:
    """The made-up modules of SAMPLE (preview and tests)."""
    out = []
    for module_id, en, nl, comment_en, comment_nl, icon, category in SAMPLE:
        dutch = lang.startswith("nl")
        kw_en, kw_nl = SAMPLE_KEYWORDS.get(module_id, ("", ""))
        out.append(KdeModule(module_id, nl if dutch else en, comment_nl if dutch else comment_en, icon,
                             f"{kw_en},{kw_nl}".strip(","), category, group_of(module_id, category),
                             page_for(module_id), f"{en}\n{nl}" if en != nl else en,
                             zoeksleutel(f"{en} {nl} {comment_en} {comment_nl} {kw_en} {kw_nl} {module_id}"
                                         .replace(",", " "))))
    return sort_modules(out)


def sort_modules(modules) -> list[KdeModule]:
    order = {k: i for i, k in enumerate(GROUP_KEYS)}
    return sorted(modules, key=lambda m: (order.get(m.group, len(order)), m.name.casefold()))


# ---------------------------------------------------------------- opening ---

def _is_wrapper(path: str | None) -> bool:
    return bool(path) and os.path.realpath(path) == os.path.realpath(WRAPPER)


def open_module(module_id: str) -> bool:
    """Open one KDE module on its own (not the whole KDE app). Never through /usr/bin/systemsettings when that is the
    BugOS wrapper: the wrapper sends modules here, so that would go round in circles. False when nothing can open it."""
    if shutil.which("kcmshell6"):
        return start("kcmshell6", module_id)
    if os.access(KDE_SYSTEMSETTINGS, os.X_OK):
        return start(KDE_SYSTEMSETTINGS, module_id)
    real = shutil.which("systemsettings")
    if real and not _is_wrapper(real):
        return start("systemsettings", module_id)
    return False


def module_argument(args: list[str]) -> str:
    """'--kde-module kcm_x' in the arguments of bugos-settings: the module, else ''."""
    for i, a in enumerate(args):
        if a == "--kde-module" and i + 1 < len(args):
            return args[i + 1]
        if a.startswith("--kde-module="):
            return a.split("=", 1)[1]
    return ""
