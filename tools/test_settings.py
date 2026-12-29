#!/usr/bin/env python3
"""Test van BugOS Instellingen: lezen we de uitvoer van nmcli, BlueZ, pactl, kscreen-doctor, busctl,
timedatectl, lpstat en de KDE-bestanden goed? En opent het venster met elke pagina (met voorbeeldgegevens,
er verandert niets aan je computer)?

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_settings.py
"""

from __future__ import annotations

import ctypes.util
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))
TMP = Path(tempfile.mkdtemp(prefix="bugos-settings-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="nl_NL.UTF-8", HOME=str(TMP), BUGOS_SYS=str(TMP / "sys"),
                  BUGOS_ACHTERGRONDEN=str(ROOT / "system_files" / "usr" / "share" / "wallpapers" / "bugos" / "contents"))

import bugos_config as bi  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


# 1. wifi (nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY device wifi list)
uit = ("*:Thuis:86:WPA2\n"
       " :Buren:41:WPA1 WPA2\n"
       " :Bibliotheek gratis:35:\n"
       " :Naam\\:met dubbele punt:50:WPA2\n"
       " :Thuis:40:WPA2\n"
       " ::60:WPA2\n")
netten = bi.lees_netwerken(uit)
klopt([n.naam for n in netten] == ["Thuis", "Naam:met dubbele punt", "Buren", "Bibliotheek gratis"],
      "wifi: verbonden netwerk eerst, dan op sterkte; verborgen netwerk (zonder naam) niet")
klopt(netten[0].verbonden and netten[0].sterkte == 86, "wifi: een naam die twee keer voorkomt telt één keer")
klopt(not next(n for n in netten if n.naam == "Bibliotheek gratis").beveiligd, "wifi: open netwerk zonder wachtwoord")
klopt(bi.splits_nmcli("a\\\\b:c") == ["a\\b", "c"], "wifi: een \\ in een naam gaat goed")

# 2. bluetooth
def bluez(on: bool) -> str:
    """BlueZ's own list (busctl --json=short), with one adapter, paired headphones and a mouse nearby."""
    def put(**values):
        return {k: {"type": "x", "data": v} for k, v in values.items()}
    return json.dumps({"data": [{
        "/org/bluez/hci0": {"org.bluez.Adapter1": put(Powered=on)},
        "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01": {
            "org.bluez.Device1": put(Address="AA:BB:CC:DD:EE:01", Alias="Koptelefoon van Bugie", Icon="audio-headset",
                                     Paired=True, Connected=on, Adapter="/org/bluez/hci0"),
            "org.bluez.Battery1": put(Percentage=80)},
        "/org/bluez/hci0/dev_11_22_33_44_55_66": {
            "org.bluez.Device1": put(Address="11:22:33:44:55:66", Alias="Muis", Paired=False, Connected=False,
                                     Adapter="/org/bluez/hci0")}}]})


klopt(bi.lees_bt_objecten(bluez(True)).aan and not bi.lees_bt_objecten(bluez(False)).aan, "bluetooth: aan en uit")
bi.VOORBEELD, _sample = False, bi.VOORBEELD
info = bi.bt_apparaten(bi.lees_bt_objecten(bluez(True)))
bi.VOORBEELD = _sample
klopt(info == [bi.Apparaat("AA:BB:CC:DD:EE:01", "Koptelefoon van Bugie", "audio-headset", True, 80)],
      f"bluetooth: only what is paired, with its name, kind, battery and whether it is connected ({info})")

# 3. geluid (pactl -f json list sinks)
sinks = json.dumps([
    {"index": 1, "name": "alsa_output.pci.analog-stereo", "description": "Ingebouwde luidsprekers", "mute": False,
     "volume": {"front-left": {"value_percent": "45%"}, "front-right": {"value_percent": "47%"}}},
    {"index": 2, "name": "alsa_output.hdmi", "description": "Televisie (HDMI)", "mute": True,
     "volume": {"front-left": {"value_percent": "100%"}}}])
klopt(bi.lees_volume(sinks, "alsa_output.pci.analog-stereo") == (46, False), "geluid: volume (gemiddeld) en niet stil")
klopt(bi.lees_volume(sinks, "alsa_output.hdmi") == (100, True), "geluid: tv staat stil")
uitgangen = bi.lees_uitgangen(sinks, "alsa_output.hdmi")
klopt([u.omschrijving for u in uitgangen] == ["Ingebouwde luidsprekers", "Televisie (HDMI)"] and uitgangen[1].standaard,
      "geluid: uitgangen met gewone namen, en welke in gebruik is")
klopt(bi.lees_volume("geen json", "x") == (0, False) and bi.lees_uitgangen("", "x") == [],
      "geluid: rare uitvoer geeft geen fout")

# 4. scherm (kscreen-doctor -j)
schermen = json.dumps({"outputs": [{"name": "eDP-1", "enabled": True, "connected": True, "scale": 1.25},
                                   {"name": "HDMI-A-1", "enabled": False, "connected": True, "scale": 1}]})
klopt(bi.lees_schalen(schermen) == [("eDP-1", 1.25)], "scherm: alleen schermen die aan staan, met hun grootte")
(TMP / "sys" / "class" / "backlight" / "intel_backlight").mkdir(parents=True)
(TMP / "sys" / "class" / "backlight" / "intel_backlight" / "max_brightness").write_text("1000\n")
klopt(bi.backlight() is not None and bi.backlight().name == "intel_backlight", "scherm: schermverlichting gevonden")

# 5. energie
(TMP / "sys" / "class" / "power_supply" / "BAT0").mkdir(parents=True)
(TMP / "sys" / "class" / "power_supply" / "BAT0" / "capacity").write_text("64\n")
(TMP / "sys" / "class" / "power_supply" / "BAT0" / "status").write_text("Charging\n")
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD")
bi.VOORBEELD = False
bat = bi.batterij()
klopt(bat is not None and bat.procent == 64 and bat.laadt, "energie: batterij 64%, wordt opgeladen")
bi.VOORBEELD = True
os.environ["BUGOS_INSTELLINGEN_VOORBEELD"] = "1"   # back to sample mode: backends imported later read it (Phone Link)
klopt(len(bi.bugos_achtergronden()) == 3 and Path(bi.bugos_achtergronden()[0][1]).is_dir(),
      "uiterlijk: de achtergronden van BugOS (eerst het pakket dat licht/donker volgt, U131)")

# 6. voorbeeldstand: aanzetten en uitzetten werkt zonder iets aan de computer te doen
bi.zet_wifi(False)
klopt(not bi.wifi_aan() and bi.netwerken() == [], "voorbeeld: wifi uit, dan geen netwerken")
bi.zet_wifi(True)
klopt(bi.verbind("Buren", "geheim")[0] and next(n for n in bi.netwerken() if n.verbonden).naam == "Buren",
      "voorbeeld: verbinden met een ander netwerk")

# 6b. de nieuwe onderdelen: lezen wat de computer zegt
klopt(bi.lees_letter("Inter,12,-1,5,400,0,0,0,0,0,0,0,0,0,0,1") == ("Inter", 12) and bi.lees_letter("") == ("Inter", 10),
      "zien: lettergrootte uit kdeglobals lezen")
klopt(bi.letter("Inter", 12, 600).startswith("Inter,12,-1,5,600,"), "zien: lettertype opschrijven zoals KDE dat doet")
busctl = ('{"type":"as","data":["event5","event7"]}\n'
          '{"type":"a{sv}","data":[{"name":{"type":"s","data":"Logitech Muis"},"pointer":{"type":"b","data":true},'
          '"touchpad":{"type":"b","data":false},"enabled":{"type":"b","data":true},"leftHanded":{"type":"b","data":true},'
          '"naturalScroll":{"type":"b","data":false},"pointerAcceleration":{"type":"d","data":0.5},'
          '"supportsLeftHanded":{"type":"b","data":true},"supportsPointerAcceleration":{"type":"b","data":true},'
          '"supportsNaturalScroll":{"type":"b","data":true},"supportsTapToClick":{"type":"b","data":false}}]}\n')
waarden = bi.lees_busctl(busctl)
klopt(waarden[0] == ["event5", "event7"], "muis: de lijst met apparaten uit busctl")
muis = bi.lees_aanwijzer("event5", waarden[1][0])
klopt(muis is not None and muis.naam == "Logitech Muis" and muis.linkshandig and muis.snelheid == 75
      and muis.kan == {"linkshandig", "natuurlijk", "snelheid"}, "muis: naam, linkshandig, snelheid 75%, wat hij kan")
klopt(bi.lees_aanwijzer("event1", {"pointer": {"type": "b", "data": False}, "keyboard": {"type": "b", "data": True}})
      is None, "muis: een toetsenbord is geen muis")
# Met de echte namen van KWin: tikken kan als tapFingerCount > 0 (er bestaat geen supportsTapToClick) (U153).
pad = bi.lees_aanwijzer("event7", {"name": "Touchpad", "pointer": True, "touchpad": True, "tapToClick": True,
                                   "tapFingerCount": {"type": "i", "data": 3}, "supportsDisableEvents": True,
                                   "enabled": False})
klopt(pad is not None and pad.touchpad and pad.tikken and not pad.aan and pad.kan == {"tikken", "aan"},
      "muis: ook als busctl de waarden zonder 'type' en 'data' geeft")
tijd = bi.lees_timedatectl("Timezone=Europe/Amsterdam\nLocalRTC=no\nCanNTP=yes\nNTP=yes\nNTPSynchronized=yes\n")
klopt(tijd.zone == "Europe/Amsterdam" and tijd.auto and tijd.gelijk, "tijd: tijdzone en 'vanzelf gelijkzetten'")
klopt(bi.mooie_zone("Europe/Amsterdam") == "Amsterdam (Europa)"
      and bi.mooie_zone("America/New_York") == "New York (Amerika)"
      and bi.mooie_zone("America/Argentina/Buenos_Aires") == "Argentina / Buenos Aires (Amerika)"
      and bi.mooie_zone("UTC") == "UTC", "tijd: tijdzones in gewone woorden")
klopt(bi.lees_autologin(["[General]\nx=1\n", "[Autologin]\nUser=bugie\nSession=plasma\n"], "bugie")
      and not bi.lees_autologin(["[Autologin]\nUser=sanne\n"], "bugie"), "inloggen: 'zonder wachtwoord' uit sddm lezen")
# B161: the sign-in screen reads its files one after the other, and the last one that has User= counts.
_bob, _ann = "[Autologin]\nUser=bob\nSession=plasma\n", "[Autologin]\nUser=ann\nSession=zz-bugos-console.desktop\n"
_last = [bi.lees_autologin(x, "bob") for x in ([_bob, _ann], [_ann, _bob], [_bob, "[Autologin]\nUser=\n"],
                                               [_bob, "[Autologin]\nRelogin=false\n"])]
klopt(_last == [False, True, False, True] and bi.lees_autologin([_bob, _ann], "ann"),
      f"sign-in: only who the sign-in screen really signs in: the last User= counts ({_last})")
# X022: like passwd on this system does it (yescrypt), not with an older method that is forty times faster to guess.
def _opens(password: str, stored: str) -> bool:
    lib = ctypes.CDLL(ctypes.util.find_library("crypt"))
    lib.crypt.restype, lib.crypt.argtypes = ctypes.c_char_p, [ctypes.c_char_p, ctypes.c_char_p]
    return lib.crypt(password.encode(), stored.encode()) == stored.encode()


hash_ = bi.versleutel("geheim123")
klopt(hash_.startswith("$y$") and _opens("geheim123", hash_) and not _opens("geheim124", hash_)
      and hash_ != bi.versleutel("geheim123"), f"signing in: a new password is kept the way passwd does it ({hash_[:4]}...)")
# De hash mag nooit op een opdrachtregel staan (dan leest elke gebruiker hem in 'ps').
_oud = (bi.VOORBEELD, bi.draai, bi._accounts_dbus)
_opdrachten: list = []
_dbus: list = []
bi.VOORBEELD = False
bi.draai = lambda *cmd, **kw: (_opdrachten.append(cmd), (0, ""))[1]
bi._accounts_dbus = lambda methode, *args, **kw: (_dbus.append((methode, args)), (True, ""))[1]
_goed, _ = bi.zet_wachtwoord("geheim123")
bi.VOORBEELD, bi.draai, bi._accounts_dbus = _oud
klopt(_goed and not _opdrachten and _dbus and _dbus[0][0] == "SetPassword" and _dbus[0][1][0].startswith("$y$"),
      "inloggen: nieuw wachtwoord via D-Bus in het programma, niet via een opdracht")
# B001: Fedora 44 heeft geen powerprofilesctl (tuned-ppd); dan via busctl.
klopt(bi.lees_busctl_tekst('s "performance"\n') == "performance" and bi.lees_busctl_tekst("onzin") == "",
      "energie: het antwoord van busctl lezen")
_oud = (bi.VOORBEELD, bi.draai, bi.shutil.which)
_opdrachten = []
bi.VOORBEELD = False
bi.shutil.which = lambda naam: None if naam == "powerprofilesctl" else "/usr/bin/" + naam
bi.draai = lambda *cmd, **kw: (_opdrachten.append(cmd), (0, 's "balanced"'))[1]
_profiel = bi.energieprofiel()
_gezet = bi.zet_energieprofiel("performance")
bi.VOORBEELD, bi.draai, bi.shutil.which = _oud
klopt(_profiel == "balanced" and _gezet and _opdrachten[-1][:3] == ("busctl", "--system", "set-property")
      and _opdrachten[-1][-2:] == ("s", "performance"),
      "energie: zonder powerprofilesctl lezen en zetten via D-Bus (busctl)")
klopt(bi.lees_tot("2999,12,31,0,0,0") and not bi.lees_tot("2001,1,1,0,0,0") and not bi.lees_tot("")
      and bi.lees_tot("2999-01-01T00:00:00") and not bi.lees_tot("onzin"),
      "meldingen: 'niet storen tot' lezen (lijstje van KDE of ISO-tijd)")
from datetime import datetime as _dt, timedelta as _td, timezone as _tz  # noqa: E402
_straks, _net = _dt.now() + _td(hours=2), _dt.now() - _td(minutes=10)
_kde = lambda d, sec="7.913": f"{d.year},{d.month},{d.day},{d.hour},{d.minute},{sec}"  # noqa: E731
_utc = _dt.now(_tz.utc) + _td(hours=2)
klopt(bi.lees_tot(_kde(_straks)) and not bi.lees_tot(_kde(_net)) and bi.lees_tot(_kde(_utc, "12.345") + ",UTC")
      and not bi.lees_tot(_kde(_dt.now(_tz.utc) - _td(hours=2)) + ",UTC"),
      "U072: 'niet storen tot' zoals KDE het echt schrijft (seconden met komma-deel, tijdzone erachter)")
cache = "[MIME Cache]\napplication/pdf=org.kde.okular.desktop;firefox.desktop;\nimage/png=org.kde.gwenview.desktop;\n"
klopt(bi.lees_mimeinfo(cache)["application/pdf"] == ["org.kde.okular.desktop", "firefox.desktop"],
      "programma's: mimeinfo.cache lezen")
klopt(bi.lees_desktop_naam("[Desktop Entry]\nName=Okular\nName[nl]=Okular (documenten)\n[Desktop Action x]\nName=Anders\n")
      == "Okular (documenten)" and bi.lees_desktop_naam("[Desktop Entry]\nName=Geheim\nNoDisplay=true\n") is None,
      "programma's: naam uit een .desktop-bestand; verborgen programma's niet")
lp = ("printer HP_LaserJet is idle.  enabled since Mon 03 Nov 2026\n\tDescription: HP LaserJet van Bugie\n\tLocation: kamer\n"
      "printer Canon_PIXMA disabled since Sun 02 Nov 2026 -\n\tPaused\n\tDescription: Canon PIXMA\n"
      "printer Brother now printing Brother-12.  enabled since Mon\n")
prs = bi.lees_lpstat(lp, "system default destination: HP_LaserJet\n")
klopt([(p.omschrijving, p.staat, p.standaard) for p in prs]
      == [("HP LaserJet van Bugie", "klaar", True), ("Canon PIXMA", "gestopt", False), ("Brother", "bezig", False)],
      "printers: naam, of hij klaar is, en welke de standaard is")
klopt(bi.lees_lpstat("", "no system default destination\n") == [], "printers: geen printers")
bi.zet_grote_tekst(True)
klopt(bi.grote_tekst(), "voorbeeld: grote letters aan")
bi.zet_aanwijzer("event7", "tikken", False)
klopt(not next(a for a in bi.aanwijzers() if a.touchpad).tikken, "voorbeeld: tikken om te klikken uit")
bi.zet_slot_na(0)
klopt(bi.slot_na() == 0, "voorbeeld: scherm nooit op slot")
bi.zet_standaard_app("pdf", "org.mozilla.firefox.desktop")
klopt(bi.standaard_app("pdf") == "org.mozilla.firefox.desktop", "voorbeeld: een ander programma voor PDF")
bi.zet_standaard_printer("Canon_PIXMA")
klopt([p.standaard for p in bi.printers()] == [False, True], "voorbeeld: een andere standaardprinter")

# 7. het venster, met elke pagina
lader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files" / "usr" / "bin" /
                                                                 "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
lader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
venster = mod.Instellingen("start")
for klasse in mod.PAGINAS:
    venster.ga_naar(klasse.sleutel)
    QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
    klopt(venster.open_blad() is venster.paginas[klasse.sleutel], f"venster: pagina '{klasse.naam()}' opent")
wifi = venster.paginas["wifi"]
klopt(wifi.hoofd.uitleg.text() == "Verbonden met Buren" and wifi.lijst.lay.count() > 3,
      "wifi-pagina: verbonden netwerk en de lijst met netwerken")
venster.zoekveld.setText("koptelefoon")
app.processEvents()
gevonden = [r.titel.text() for r in venster.paginas["start"].zoek_kaart.findChildren(mod.Rij)]
klopt(venster.stapel.currentWidget() is venster.paginas["start"] and "Bluetooth" in gevonden and "Geluid" in gevonden,
      "zoeken: 'koptelefoon' vindt Bluetooth en Geluid")
klopt(mod.Instellingen("schakelaars").stapel.currentWidget().sleutel == "updates", "oude naam 'schakelaars' werkt nog")
_secties = [venster.nav.sleutel(r) for r in range(venster.nav.count()) if not venster.nav.ouder(venster.nav.sleutel(r))]
klopt(len(_secties) <= 10, f"zijbalk: hooguit 10 onderdelen (nu {len(_secties)}), zoals Windows 11")
venster.ga_naar("bluetooth")
app.processEvents()
klopt(venster.huidige() == "bluetooth" and venster.huidige_groep() == "apparaten"
      and venster.nav.sleutel(venster.nav.currentRow()) == "bluetooth",
      "groepen: 'bluetooth' opens Devices > Bluetooth (its row under Devices in the sidebar)")

# 7b. Sub-pages in the sidebar (2026-12): the pages of a section are not tabs at the top of the page any more, but
# rows under the section in the sidebar, shown only while that section is open.
from PySide6.QtCore import Qt as _Qt  # noqa: E402
from PySide6.QtTest import QTest as _QTest  # noqa: E402

_nav = venster.nav


def _rijen() -> list[str]:
    """The rows of the sidebar you see, top to bottom (a sub-page with '  ' in front)."""
    return [("  " if _nav.ouder(_nav.sleutel(r)) else "") + _nav.sleutel(r) for r in range(_nav.count())
            if not _nav.item(r).isHidden()]


klopt(not hasattr(mod, "GroepPagina") and all(isinstance(venster.stapel.widget(i), mod.Blad)
                                              for i in range(venster.stapel.count())),
      "sub-pages: no page with tabs at the top any more; every page is a page of the window")
_segmenten = [x for x in venster.findChildren(sys.modules["bugos_widgets"].Segment)
              if not isinstance(x.parentWidget(), sys.modules["bugos_settings_taakbalk"].OptieKaart)]
klopt(not _segmenten, f"sub-pages: no segmented choice between pages anywhere in Settings ({len(_segmenten)})")
klopt([(g.sleutel, _nav.delen(g.sleutel)) for g in mod.GROEPEN if len(g.paginas) > 1]
      == [("apparaten", ["bluetooth", "telefoon", "printers", "muis", "toetsenbord", "shortcuts", "controllers",
                                   "headset", "lighting"]),
          ("geluid-groep", ["geluid", "meldingen"]),
          ("beeld", ["scherm", "uiterlijk", "taakbalk"]),
          ("energie-groep", ["energie", "battery-usage"]),
          ("account", ["inloggen", "family", "tijd", "privacy", "privacydetails", "app-permissions", "firewall"]),
          ("zien-groep", ["zien", "contrast"]),
          ("apps", ["mijnapps", "programmas", "windows-apps", "spelen", "console-mode", "captures",
                    "graphics-card"]),
          ("systeem", ["updates", "updatedetails", "nearby", "multitasking", "opstarten", "over", "troubleshoot", "geavanceerd"])],
      "sub-pages: every section with several pages has them as sub-pages (Taskbar and Update details too)")
venster.ga_naar("printers")
app.processEvents()
_r = _rijen()
klopt(_r[_r.index("apparaten") + 1:_r.index("apparaten") + 10] == ["  bluetooth", "  telefoon", "  printers",
                                                                   "  muis", "  toetsenbord", "  shortcuts",
                                                                   "  controllers", "  headset", "  lighting"]
      and sum(x.startswith("  ") for x in _r) == 9 and _nav.open_groep == "apparaten",
      f"sub-pages: only the sub-pages of the open section show, right under it ({_r})")
klopt(_nav.sleutel(_nav.currentRow()) == "printers" and _nav.currentItem().isSelected(),
      "sub-pages: the open sub-page is the chosen row of the sidebar")
venster.ga_naar("wifi")
app.processEvents()
klopt(not any(x.startswith("  ") for x in _rijen()) and _nav.open_groep == "",
      f"sub-pages: another page folds the sub-pages away ({_rijen()})")
venster.ga_naar("beeld")
app.processEvents()
klopt(venster.huidige() == "scherm" and _nav.zichtbare_delen() == ["scherm", "uiterlijk", "taakbalk"],
      f"sub-pages: the key of a section opens its first sub-page ({venster.huidige()})")
# A click on a section opens its first sub-page (also when another sub-page of it is open).
venster.show()
venster.ga_naar("toetsenbord")
app.processEvents()


def _klik_rij(sleutel: str) -> None:
    rij = next(r for r in range(_nav.count()) if _nav.sleutel(r) == sleutel)
    _nav.scrollToItem(_nav.item(rij))
    _QTest.mouseClick(_nav.viewport(), _Qt.MouseButton.LeftButton, pos=_nav.visualItemRect(_nav.item(rij)).center())
    app.processEvents()


_klik_rij("account")
klopt(venster.huidige() == "inloggen", f"sub-pages: a click on the section opens its first sub-page ({venster.huidige()})")
_klik_rij("systeem")
klopt(venster.huidige() == "updates" and _nav.zichtbare_delen()[:2] == ["updates", "updatedetails"],
      f"sub-pages: a click on another section opens it, with its sub-pages ({venster.huidige()})")
_klik_rij("over")
klopt(venster.huidige() == "over", f"sub-pages: a click on a sub-page opens it ({venster.huidige()})")
# The arrow keys walk over the pages: a section is never a stop of its own.
venster.ga_naar("wifi")
app.processEvents()
_nav.setFocus()
_stappen = []
for _toets in [_Qt.Key.Key_Down] * 11 + [_Qt.Key.Key_Up] * 2:
    _QTest.keyClick(_nav, _toets)
    app.processEvents()
    _stappen.append(venster.huidige())
klopt(_stappen == ["bluetooth", "telefoon", "printers", "muis", "toetsenbord", "shortcuts", "controllers", "headset",
                   "lighting", "geluid", "meldingen", "geluid", "lighting"],
      f"sub-pages: down and up walk over the sub-pages; up from a first sub-page goes to the last one above ({_stappen})")
for _ in range(9):
    _QTest.keyClick(_nav, _Qt.Key.Key_Up)
app.processEvents()
klopt(venster.huidige() == "wifi" and _nav.zichtbare_delen() == [], f"sub-pages: up from Bluetooth goes to Wi-Fi ({venster.huidige()})")
# B669: too narrow for the sidebar and the page (half of a laptop screen with Large text): only the icons of the sidebar.
# The names stay in the rows (for the screen reader) and are the tooltips; the page keeps the room.
from PySide6.QtCore import QPoint as _QPoint  # noqa: E402

import painted  # noqa: E402

venster.ga_naar("printers")
venster.setMinimumSize(0, 0)
venster.layout().setSizeConstraint(venster.layout().SizeConstraint.SetNoConstraint)
_size = venster.size()
_widths = {}
for _w in (640, 639, 640, 500):
    venster.resize(_w, 700)
    app.processEvents()
    _widths.setdefault(_w, []).append((_nav.folded, venster.zij.width(), _nav.zichtbare_delen()[:3]))
klopt(_widths == {640: [(False, 248, ["bluetooth", "telefoon", "printers"])] * 2, 639: [(True, 64, [])],
                  500: [(True, 64, [])]},
      f"B669: below 640 px the sidebar shows only its icons, and all of it again when there is room ({_widths})")
_names = [(it.text(), it.toolTip()) for it in map(_nav.item, range(_nav.count())) if not it.isHidden()]
klopt(len(_names) == 10 and all(a == b != "" for a, b in _names) and venster.huidige() == "printers",
      f"B669: every icon has its name, also as a tooltip, and the page you were on stays open ({_names})")


def _icon(key: str):
    return _nav.visualItemRect(_nav.item(next(r for r in range(_nav.count()) if _nav.sleutel(r) == key)))


_picture = _nav.viewport().grab().toImage()
_tiles = {k: painted.pixels(_picture, _icon(k).adjusted(4, 4, -4, -4)).most_common(1)[0][0] for k in ("wifi", "apparaten", "account")}
klopt(_tiles["apparaten"] != _tiles["wifi"] == _tiles["account"], f"B669: the section of the page you are on is marked ({_tiles})")
# A section with sub-pages opens a menu with them; the page you are on has the mark. The arrow keys go from icon to icon.


def _menu_of(key: str) -> list:
    _QTest.mouseClick(_nav.viewport(), _Qt.MouseButton.LeftButton, pos=_icon(key).center())
    app.processEvents()
    _menu = app.activePopupWidget()
    return _menu.actions() if _menu is not None else []


_acts = _menu_of("apparaten")
_open = [a.text() for a in _acts if a.isChecked()]
klopt([a.text() for a in _acts] == [venster.paginas[k].naam() for k in _nav.delen("apparaten")]
      and _open == [venster.paginas["printers"].naam()] and venster.huidige() == "printers",
      f"B669: a click on Devices opens a menu with its pages, Printers marked ({[a.text() for a in _acts]}, {_open})")
_acts[4].trigger()
app.activePopupWidget().close()
app.processEvents()
klopt(venster.huidige() == "toetsenbord" and app.activePopupWidget() is None,
      f"B669: a page in that menu opens ({venster.huidige()})")
klopt(_menu_of("wifi") == [] and venster.huidige() == "wifi", f"B669: a page without a section opens at once ({venster.huidige()})")
_nav.setFocus()
_stappen = []
for _toets in [_Qt.Key.Key_Down] * 3 + [_Qt.Key.Key_Up, _Qt.Key.Key_End, _Qt.Key.Key_Down, _Qt.Key.Key_Left, _Qt.Key.Key_Home]:
    _QTest.keyClick(_nav, _toets)
    app.processEvents()
    _stappen.append(venster.huidige())
klopt(_stappen == ["bluetooth", "geluid", "scherm", "geluid", "updates", "updates", "updates", "start"],
      f"B669: the arrow keys, Home and End go from icon to icon ({_stappen})")
_chosen = []
for _toets in (_Qt.Key.Key_Home, _Qt.Key.Key_Down, _Qt.Key.Key_Down):
    _QTest.keyClick(_nav, _toets)
    _chosen.append([_nav.sleutel(i.row()) for i in _nav.selectionModel().selectedIndexes()])
klopt(_chosen == [["start"], ["wifi"], ["bluetooth"]],
      f"B669: and only that page is the chosen row, also one that has no icon of its own ({_chosen})")
venster.ga_naar("meldingen")
_heard = []
for _toets in (_Qt.Key.Key_Return, _Qt.Key.Key_Space, _Qt.Key.Key_Right):
    _QTest.keyClick(_nav, _toets)
    app.processEvents()
    _menu = app.activePopupWidget()
    _heard.append(_menu.activeAction().text() if _menu is not None and _menu.activeAction() is not None else "")
    if _menu is not None:
        _QTest.keyClick(_menu, _Qt.Key.Key_Up if len(_heard) == 3 else _Qt.Key.Key_Escape)
        if len(_heard) == 3:
            _QTest.keyClick(_menu, _Qt.Key.Key_Return)
    app.processEvents()
klopt(_heard == [venster.paginas["meldingen"].naam()] * 3 and venster.huidige() == "geluid",
      f"B669: Enter, Space and the right arrow open that menu on the page you are on; Escape changes nothing, Enter opens a "
      f"page ({_heard}, {venster.huidige()})")
klopt(_nav.voeg_deel("Extra", "extra", "geluid-groep", 0).isHidden(),
      "B669: the page of a device that is plugged in now does not show between the icons")
_nav.takeItem(next(r for r in range(_nav.count()) if _nav.sleutel(r) == "extra"))
_nav._delen["geluid-groep"].remove("extra")
venster.resize(_size)
app.processEvents()
klopt(not _nav.folded and _nav.zichtbare_delen() == ["geluid", "meldingen"] and not any(
    _nav.item(r).toolTip() for r in range(_nav.count())), "B669: wide again: the whole sidebar, without tooltips")
# Back goes to the sub-page you came from.
venster.ga_naar("tijd")
app.processEvents()
venster.ga_naar("over")
app.processEvents()
venster.terug()
app.processEvents()
klopt(venster.huidige() == "tijd" and _nav.sleutel(_nav.currentRow()) == "tijd" and _nav.open_groep == "account",
      f"sub-pages: Back opens the sub-page you came from, under its section ({venster.huidige()})")
# Deep links: 'bugos-settings <page>', a second start, a KDE module and the old names land on the right sub-page.
for _arg, _doel in (("taakbalk", "taakbalk"), ("updatedetails", "updatedetails"), ("privacy", "privacy"),
                    ("meldingen", "meldingen"), ("apparaten", "bluetooth"), ("schakelaars", "updates")):
    _v = mod.Instellingen(mod.begin_pagina(["-qwindowgeometry", "1180x740+0+0", _arg]))
    klopt(_v.huidige() == _doel and _v.nav.sleutel(_v.nav.currentRow()) == _doel
          and _v.nav.open_groep == mod.GROEP_VAN[_doel].sleutel and _v.open_blad() is _v.paginas[_doel],
          f"deep link: 'bugos-settings {_arg}' opens {mod.GROEP_VAN[_doel].en} > {_v.paginas[_doel].naam()} "
          f"({_v.huidige()}, open: {_v.nav.open_groep})")
    _v.close()
    _v.deleteLater()
# A page this computer does not have: 'bugos-settings headset' opens the page it names instead (Bluetooth), in a new
# window and in one that is already open. A new window opened Home, and an open one stayed where it was (B132). Is that
# page not there either, then the first page of the section.
_shown = mod.page_shown
for _gone, _goals in (({"headset", "battery-usage", "console-mode"},
                       {"headset": "bluetooth", "battery-usage": "energie", "console-mode": "spelen"}),
                      ({"headset", "bluetooth"}, {"headset": "telefoon", "bluetooth": "telefoon", "apparaten": "telefoon"})):
    mod.page_shown = lambda klasse, gone=_gone: klasse.sleutel not in gone and _shown(klasse)
    _landed = {}
    for _arg in _goals:
        _v = mod.Instellingen(mod.begin_pagina([_arg]))
        _new_window = _v.huidige()
        _v.ga_naar("over")
        _v.tweede_start([_arg])
        _landed[_arg] = (_new_window, _v.huidige())
        _v.close()
        _v.deleteLater()
    klopt(_landed == {a: (g, g) for a, g in _goals.items()},
          f"B132: without {', '.join(sorted(_gone))}: each word opens the page that comes instead ({_landed})")
# B332: a Bluetooth stick or a headset that is plugged in while Settings is open: its page comes, at its own place, and
# what you have open stays as it is. Asked for from the quick menu it is there at once.
_missing = {"bluetooth", "headset", "console-mode"}
mod.page_shown = lambda klasse: klasse.sleutel not in _missing and _shown(klasse)
_v = mod.Instellingen("muis")
_v.show()
_v.activateWindow()
app.processEvents()
_v.ga_naar("toetsenbord")
_page, _rebuilt, _parts = _v.open_blad(), [], {}
_page.ververs = lambda: _rebuilt.append(1)
_parts["before"] = _v.nav.delen("apparaten") + [k for k in ("console-mode",) if k in _v.nav.delen("apps")]
_missing -= {"headset", "console-mode"}
_end = time.monotonic() + 1.6
while time.monotonic() < _end:
    app.processEvents()
    time.sleep(0.01)
_parts["plugged in"] = _v.nav.delen("apparaten") + [k for k in ("console-mode",) if k in _v.nav.delen("apps")]
_found = {c.page for c in _v.search_candidates() if c.kind == "page"}
_calm = _v.huidige() == "toetsenbord" and _v.open_blad() is _page and not _rebuilt and _v.terug_lijst == ["muis"]
_missing.clear()
_v.tweede_start(["bluetooth"])
_row = _v.nav.item(_v.nav.currentRow())
klopt((_v.huidige(), _row.text(), _row.isHidden()) == ("bluetooth", "Bluetooth", False)
      and _v.nav.delen("apparaten") == venster.nav.delen("apparaten") == _v.nav.zichtbare_delen(),
      f"B332: a page that is asked for as soon as its device is there opens ({_v.huidige()}, "
      f"{_v.nav.delen('apparaten')})")
klopt("headset" not in _parts["before"] and "console-mode" not in _parts["before"]
      and _parts["plugged in"] == [k for k in venster.nav.delen("apparaten") if k != "bluetooth"] + ["console-mode"]
      and {"headset", "console-mode"} <= _found,
      f"B332: the page of a headset that is plugged in comes in its place, and search finds it ({_parts})")
klopt(_calm, f"B332: what is open stays open, and is not read again ({_v.terug_lijst}, {_rebuilt})")
_v.close()
_v.deleteLater()
mod.page_shown = _shown
venster.tweede_start(["updatedetails"])
app.processEvents()
klopt(venster.huidige() == "updatedetails" and _nav.zichtbare_delen()[1] == "updatedetails",
      f"deep link: a second start with 'updatedetails' opens Updates and system > Update details ({venster.huidige()})")
klopt(mod.kde_module_args(["--kde-module", "kcm_kscreen"]) == ["scherm"],
      "deep link: the KDE display module becomes the page 'scherm'")
venster.paginas["updates"].zorg_gebouwd()
venster.ga_naar("updates")
app.processEvents()
venster.ga_naar("updatedetails")   # what the row 'Update details' on Updates does
app.processEvents()
klopt(venster.huidige() == "updatedetails" and _nav.sleutel(_nav.currentRow()) == "updatedetails",
      "Update details: the row on Updates opens it as the sub-page under Updates")
# Search: a word that is only on a sub-page finds that sub-page, and the result opens it in the sidebar.
venster.zoekveld.setText("pakketten")
app.processEvents()
_res = [r for r in venster.paginas["start"].zoek_kaart.findChildren(mod.Rij) if r.isVisibleTo(venster)]
_upd = next((r for r in _res if r.titel.text() == venster.paginas["updatedetails"].naam()), None)
klopt(_upd is not None, f"search: 'pakketten' finds Update details ({[r.titel.text() for r in _res]})")
if _upd is not None:
    _upd.geklikt.emit()
    app.processEvents()
    klopt(venster.huidige() == "updatedetails" and _nav.open_groep == "systeem",
          f"search: the result opens Updates and system > Update details ({venster.huidige()})")
venster.zoekveld.setText("")
app.processEvents()
klopt(mod.begin_pagina(["-qwindowgeometry", "1180x740+0+0", "wifi"]) == "wifi" and mod.begin_pagina([]) == "start",
      "startpagina: het woord 'wifi' wordt gevonden, ook na Qt-opties")
# B-23 (VM-test): Instellingen staat open op Geluid, je klikt op het tandwiel van het snelmenu. Dat stuurt nu
# 'start' mee (bugos-settings start); dan moet het open venster naar de startpagina, niet op Geluid blijven.
venster.ga_naar("geluid")
app.processEvents()
venster.tweede_start(["start"])
app.processEvents()
klopt(venster.huidige() == "start", f"B-23: 'bugos-settings start' terwijl Instellingen open is: naar de startpagina ({venster.huidige()})")
# A-17 (VM-test): het gebruikerstegeltje van het startmenu opent 'inloggen' (Account): dat woord moet een pagina zijn.
venster.tweede_start(["inloggen"])
app.processEvents()
klopt(venster.huidige() == "inloggen", f"A-17: 'bugos-settings inloggen' opent Account > Inloggen en wachtwoord ({venster.huidige()})")
muis_p = venster.paginas["muis"]
klopt(len(muis_p.vak.findChildren(mod.Groep)) == 2 and len(muis_p.vak.findChildren(mod.Regelaar)) == 2,
      "muis-pagina: een kaart voor de muis en een voor het touchpad, elk met een snelheidsschuif")
klopt(venster.paginas["inloggen"].ik.titel.text() == "Bugie" and "bugie" in venster.paginas["inloggen"].ik.uitleg.text(),
      "inloggen-pagina: naam en inlognaam")
klopt(venster.paginas["programmas"].choices["pdf"].currentText() == "Firefox", "programma's-pagina: PDF opent nu met Firefox")
# Geïnstalleerde apps (Apps en gamen): dezelfde lijst als 'Mijn apps' in de Winkel, en elke app heeft Verwijderen.
import bugos_apps  # noqa: E402
import bugos_settings_apps  # noqa: E402
import bugos_shell  # noqa: E402

bugos_apps.CATALOGUS = ROOT / "system_files" / "usr" / "share" / "bugos" / "store.json"
apps_p = venster.paginas["mijnapps"]
venster.ga_naar("mijnapps")
QThreadPool.globalInstance().waitForDone(5000)
app.processEvents()
# De regels van een eerdere keer tekenen (deleteLater) echt weg, anders telt findChildren ze nog mee.
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402

QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
_namen = [r.titel.text() for r in apps_p.lijst.findChildren(mod.Rij)]
klopt(_namen[:3] == ["Firefox", "LibreOffice", "VLC"] and "Spotify" in _namen
      and set(apps_p.knoppen) == set(bugos_settings_apps.VOORBEELD_APPS)
      and all(k.text() == "Verwijderen" for k in apps_p.knoppen.values()),
      f"apps-pagina: de apps in de volgorde van de Winkel, elk met Verwijderen ({_namen})")
klopt(venster.huidige_groep() == "apps" and venster.nav.ouder("mijnapps") == "apps",
      "apps-pagina: staat onder Apps en gamen")
_echt_exec = bugos_shell.VraagDialoog.exec
_vragen: list = []
bugos_shell.VraagDialoog.exec = lambda self: (_vragen.append((self.kop.text(), self.standaard)),
                                              bugos_shell.QDialog.DialogCode.Rejected)[1]
apps_p.knoppen["org.videolan.VLC"].click()
klopt(_vragen == [("Verwijderen?", "Annuleren")] and apps_p.bezig is None and "org.videolan.VLC" in apps_p.knoppen,
      "apps-pagina: eerst de vraag van de Winkel (Enter = Annuleren); Annuleren verwijdert niets")
bugos_shell.VraagDialoog.exec = lambda self: bugos_shell.QDialog.DialogCode.Accepted
apps_p.knoppen["org.videolan.VLC"].click()
QThreadPool.globalInstance().waitForDone(5000)
app.processEvents()
QThreadPool.globalInstance().waitForDone(5000)
app.processEvents()
bugos_shell.VraagDialoog.exec = _echt_exec
klopt("org.videolan.VLC" not in apps_p.knoppen and "VLC is verwijderd." in apps_p.melding.tekst.text(),
      f"apps-pagina: Verwijderen haalt de app weg en zegt dat het gelukt is ({apps_p.melding.tekst.text()!r})")
# A question goes when it is answered: a window that stays open for hours does not keep every question it asked.
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
_questions_before = len(venster.findChildren(bugos_shell.VraagDialoog))
bugos_shell.VraagDialoog.exec = lambda self: bugos_shell.QDialog.DialogCode.Accepted
_answers = [(bugos_shell.vraag_ja(apps_p, "Remove?", "x", "Remove"), bugos_shell.vraag_tekst(apps_p, "Name", "x", "a"))
            for _ in range(20)]
bugos_shell.VraagDialoog.exec = _echt_exec
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
_questions_after = len(venster.findChildren(bugos_shell.VraagDialoog))
klopt(_answers[-1] == (True, "a") and _questions_after == _questions_before,
      f"questions (yes/no, a name) are deleted once answered ({_questions_after - _questions_before} kept after 40)")
# The same for the dialogs of the pages (an app's Permissions and Advanced options here): opened twenty times, none
# of them stays behind in the window.
_QDialog = bugos_shell.QDialog
_echt_dialog_exec = _QDialog.exec
_dialogs_before = len(venster.findChildren(_QDialog))
_QDialog.exec = lambda self: _QDialog.DialogCode.Rejected
for _ in range(10):
    apps_p.permissions_dialog(apps_p.apps[0])
    apps_p.options_dialog(apps_p.apps[0])
_QDialog.exec = _echt_dialog_exec
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
_dialogs_after = len(venster.findChildren(_QDialog))
klopt(_dialogs_after == _dialogs_before,
      f"Settings: a closed dialog does not stay in the window ({_dialogs_after - _dialogs_before} kept after 20)")
printers_p = venster.paginas["printers"]
klopt(len(printers_p.lijst.findChildren(mod.Rij)) == 2 and "wacht" in printers_p.wacht_rij.titel.text(),
      "printers-pagina: twee printers en de wachtrij")
klopt(venster.paginas["tijd"].zone_rij.uitleg.text() == "Amsterdam (Europa)", "tijd-pagina: de tijdzone in gewone woorden")

# Language (2026-12, owner: "the message was easy to miss"): like Windows, a change shows one line above the Language
# card with Sign out now, and it stays until you sign out, also in a Settings opened again. No popup.
import bugos_settings_account as _sa  # noqa: E402


class _KiesTaal:
    keuze = "de"   # the sample computer is set to English, this session runs in Dutch

    def __init__(self, *_a, **_k):
        self.gekozen = _KiesTaal.keuze

    def exec(self) -> bool:
        return True


def _klaar_tijd() -> None:
    for _ in range(3):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


_tp = venster.paginas["tijd"]
venster.ga_naar("tijd")
_klaar_tijd()
klopt(_tp.taal_banner is None or not _tp.taal_banner.isVisibleTo(_tp),
      "language: no notice before a change (also when the saved language differs from the session's)")
_echte_kies, _echt_afmelden = _sa.KiesDialoog, bi.afmelden
_afgemeld: list = []
_sa.KiesDialoog = _KiesTaal
bi.afmelden = lambda: _afgemeld.append(True)
try:
    _tp.kies_taal()
    _klaar_tijd()
    _b = _tp.taal_banner
    klopt(_b is not None and _b.isVisibleTo(_tp) and _b.tekst.text() == "Meld je af om de nieuwe taal te gebruiken."
          and _tp.taal_afmelden.text() == "Nu afmelden" and not _tp.melding.isVisible()
          and _tp.lay.indexOf(_b) == _tp.lay.indexOf(_tp.taal_kaart) - 1,
          "language: after a change, 'Sign out to apply the new language' with Sign out now above the Language card, "
          "no popup")
    _tp.taal_afmelden.click()
    klopt(_afgemeld == [True], "language: Sign out now uses the same sign-out as the Start menu (KDE's LogoutPrompt)")
    _tp.ververs()
    _klaar_tijd()
    klopt(_tp.taal_banner.isVisibleTo(_tp), "language: the notice stays after the page reads again")
    _tp2 = _sa.TijdPagina(venster)   # the page of a Settings opened again in this session
    _tp2.ververs()
    _klaar_tijd()
    klopt(_tp2.taal_banner is not None and _tp2.taal_banner.isVisibleTo(_tp2),
          "language: Settings opened again in the same session still says to sign out")
    _KiesTaal.keuze = "nl"   # back to the language this session runs in: nothing to apply
    _tp.kies_taal()
    _klaar_tijd()
    klopt(not _tp.taal_banner.isVisibleTo(_tp), "language: choosing the current language again removes the notice")
finally:
    _sa.KiesDialoog, bi.afmelden = _echte_kies, _echt_afmelden
    bi._VB["taal"] = "en"
import gc as _gc  # noqa: E402
_gc.collect()   # here, in the window's thread: not later in a background thread (PySide)
energie_p = venster.paginas["energie"]
klopt(energie_p.scherm_uit.knoppen[600].isChecked() and energie_p.slaap.knoppen[1800].isChecked()
      and energie_p.deksel_rij.isVisibleTo(energie_p), "energie-pagina: scherm uit na 10 min, slapen na 30 min, dichtklappen")
# Power mode in Windows 11 wording, in Dutch: the section, the three cards and their one line.
_kaarten = [(energie_p.profielen[p].findChildren(mod.QLabel)[1].text(), energie_p.profielen[p].uitleg_label.text())
            for p in bi.PROFIELEN]
_teksten = [w.text() for w in energie_p.findChildren(mod.QLabel)]
klopt("Energiestand" in _teksten and "Hoe moet je computer werken?" not in _teksten
      and _kaarten == [("Beste energie-efficiëntie", "Langere batterijduur"), ("Gebalanceerd", "Aanbevolen"),
                       ("Beste prestaties", "Gebruikt meer stroom")],
      f"power mode: section 'Energiestand' with the Windows 11 names (Dutch) ({_kaarten})")
d = mod.KiesDialoog(venster, "Test", [(z, bi.mooie_zone(z)) for z in bi.tijdzones()], "Europe/Amsterdam", "zoek")
d.filter("tok")
zichtbaar = [d.lijst.item(i).text() for i in range(d.lijst.count()) if not d.lijst.item(i).isHidden()]
klopt(zichtbaar == ["Tokyo (Azië)"], "kiezen: zoeken in de lijst met tijdzones")
d.accept()
klopt(d.gekozen == "Asia/Tokyo", "kiezen: Enter kiest wat je gevonden hebt")
# B-17: Nederlandse stadsnamen, spaties in aan elkaar geschreven namen, oude bijnamen weg, en zoeken op beide namen.
import bugos_base  # noqa: E402

_dutch17 = [bi.mooie_zone(z) for z in ("Europe/Athens", "Europe/Brussels")]
bugos_base.TAAL = "en"
_english17 = [bi.mooie_zone(z) for z in ("Europe/Athens", "Pacific/Easter", "Chile/EasterIsland")]
bugos_base.TAAL = "nl"
klopt(_dutch17 == ["Athene (Europa)", "Brussel (Europa)"]
      and _english17 == ["Athens (Europe)", "Easter (Pacific)", "Easter Island (Chile)"],
      f"B-17: tijdzones met Nederlandse stadsnamen (Athene, Brussel) en spaties ('Easter Island') ({_dutch17} {_english17})")
import bugos_config_account as _acc17  # noqa: E402

_echt17 = _acc17._c.draai
_acc17._c.draai = lambda *a, **k: (0, "Europe/Athens\nChile/EasterIsland\nUS/Eastern\nPacific/Easter\nEtc/GMT+1\nUTC\n")
_vb17, _acc17._c.VOORBEELD = _acc17._c.VOORBEELD, False
_zones17 = bi.tijdzones()
_acc17._c.VOORBEELD = _vb17
_acc17._c.draai = _echt17
klopt(_zones17 == ["Europe/Athens", "Pacific/Easter"], f"B-17: oude bijnamen (Chile/, US/, Etc/) staan niet in de lijst ({_zones17})")
d = mod.KiesDialoog(venster, "Test", [(z, bi.mooie_zone(z)) for z in ["Europe/Athens", "Europe/Brussels", "Asia/Tokyo"]],
                    "Europe/Brussels", "zoek", zoekwoorden=bi.zone_zoekwoorden)
for _zoek, _verwacht in (("Athene", ["Athene (Europa)"]), ("athens", ["Athene (Europa)"]), ("brussels", ["Brussel (Europa)"])):
    d.filter(_zoek)
    _zicht = [d.lijst.item(i).text() for i in range(d.lijst.count()) if not d.lijst.item(i).isHidden()]
    klopt(_zicht == _verwacht and d.niets.isHidden() and d.ok.isEnabled(),
          f"B-17: zoeken op '{_zoek}' vindt {_verwacht} (Nederlandse en Engelse naam) ({_zicht})")
d.filter("Atlantis")
klopt(not d.niets.isHidden() and not d.ok.isEnabled(), "B-17: niets gevonden: dat staat er, en 'Kiezen' kan niet")
d.filter("")
klopt(d.niets.isHidden() and d.ok.isEnabled(), "B-17: zoekveld weer leeg: alles is er weer")
w = mod.WachtwoordDialoog(venster)
w.een.setText("geheim1")
w.twee.setText("geheim2")
klopt(not w.ok.isEnabled() and w.fout.text(), "wachtwoord: niet hetzelfde, dan kan het niet")
w.twee.setText("geheim1")
klopt(w.ok.isEnabled() and w.wachtwoord == "geheim1", "wachtwoord: twee keer hetzelfde, dan kan het")
venster.zoekveld.setText("wachtwoord")
app.processEvents()
gevonden = [r.titel.text() for r in venster.paginas["start"].zoek_kaart.findChildren(mod.Rij)]
klopt("Inloggen en wachtwoord" in gevonden and "Wifi en internet" in gevonden, "zoeken: 'wachtwoord' vindt Inloggen en Wifi")
QThreadPool.globalInstance().waitForDone(5000)
venster.close()

shutil.rmtree(TMP, ignore_errors=True)
# U229: Engels kiezen in Europa geeft geen Amerikaanse datum en Letter-papier.
import bugos_config_account as _ca  # noqa: E402

_lees, _schrijf, _vb = _ca._c.kde_lees, _ca._c.kde_schrijf, _ca._c.VOORBEELD
_geschreven = {}
_ca._c.VOORBEELD = False
_ca._c.kde_schrijf = lambda bestand, groep, sleutel, waarde: _geschreven.__setitem__(sleutel, waarde) or True
_uit = {}
for _nu, _verwacht in (("nl_NL.UTF-8", "en_IE.UTF-8"), ("en_GB.UTF-8", "en_GB.UTF-8"), ("", "en_US.UTF-8"),
                       ("pl_PL.UTF-8", "en_IE.UTF-8"), ("es_US.UTF-8", "en_US.UTF-8"), ("fr_CA.UTF-8", "en_CA.UTF-8")):
    _geschreven.clear()
    _ca._c.kde_lees = lambda bestand, groep, sleutel, standaard="", _w=_nu: _w if sleutel == "LANG" else standaard
    _oud_env = os.environ.pop("LANG", None)
    _ca.zet_taal("en")
    if _oud_env is not None:
        os.environ["LANG"] = _oud_env
    _uit[_nu] = _geschreven.get("LANG") == _verwacht
    if _nu == "pl_PL.UTF-8":   # U232: Polen krijgt geen euro: het papier, de maten en het geld blijven Pools
        _uit["pl-geld"] = _geschreven.get("LC_MONETARY") == "pl_PL.UTF-8" and _geschreven.get("LC_PAPER") == "pl_PL.UTF-8"
    if _nu == "en_GB.UTF-8":   # al Engels: de eigen LC_-instellingen niet weghalen
        _uit["gb-houden"] = "LC_MONETARY" not in _geschreven
_geschreven.clear()
_ca.zet_taal("nl")
_nl = _geschreven.get("LANG")
_uit["nl-weg"] = "LC_MONETARY" in _geschreven and _geschreven["LC_MONETARY"] is None
_ca._c.kde_lees, _ca._c.kde_schrijf, _ca._c.VOORBEELD = _lees, _schrijf, _vb
klopt(all(_uit.values()) and _nl == "nl_NL.UTF-8",
      f"U229/U232/U242: Engels in Europa geeft dag/maand (en_IE); buiten de eurolanden blijven papier en geld van je land; Nederlands blijft nl_NL ({_uit}, {_nl})")


# A-03 / B-10: een open Instellingen volgt licht/donker meteen, ook als het ergens anders wordt omgezet (snelmenu).
# Zoals bugos-theme het doet: KDE schrijft een nieuw kdeglobals (een nieuw bestand op dezelfde plek). bugos_ui houdt
# dat bestand in de gaten en kleurt het venster om: palet, stijlbladen, de tegel 'Donker' en de lijnicoontjes.
import bugos_ui  # noqa: E402
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402


def _wacht(ms: int) -> None:
    lus = QEventLoop()
    QTimer.singleShot(ms, lus.quit)
    lus.exec()


def _kdeglobals(schema: str) -> None:
    _cfg = Path(os.environ.get("XDG_CONFIG_HOME") or Path(os.environ["HOME"]) / ".config")
    _cfg.mkdir(parents=True, exist_ok=True)
    (_cfg / "kdeglobals.nieuw").write_text(f"[General]\nColorScheme={schema}\n", encoding="utf-8")
    os.replace(_cfg / "kdeglobals.nieuw", _cfg / "kdeglobals")


def _donkerste_lijn(ic) -> int:
    """De lichtheid van de donkerste stip van een lijnicoon (licht thema: donker icoon, donker thema: licht icoon)."""
    beeld = ic.pixmap(20, 20).toImage()
    return min((beeld.pixelColor(x, y).lightness() for x in range(beeld.width()) for y in range(beeld.height())
                if beeld.pixelColor(x, y).alpha() > 200), default=999)


_kdeglobals("BugOSLight")
_wacht(600)
_start = venster.paginas["start"]
_uiterlijk = venster.paginas["uiterlijk"]
_icoon = bugos_ui.lijn_icoon("vink", "tekst", 20)
# A page that rebuilds its rows (every refresh) asks for the same icons again: that must not keep a new painter in
# memory each time, for as long as the window is open.
_painters = len(bugos_ui._LIJN_TEKENAARS)
for _ in range(500):
    _again = bugos_ui.lijn_icoon("vink", "tekst", 20)
    bugos_ui.lijn_icoon("vink", bugos_ui.QColor("#123456"), 18, gekozen=None)
klopt(len(bugos_ui._LIJN_TEKENAARS) - _painters <= 1 and not _again.pixmap(20, 20).isNull(),
      f"line icons: asking for the same icon again keeps no extra painter in memory "
      f"({len(bugos_ui._LIJN_TEKENAARS) - _painters} added for 1000 icons)")
_licht_icoon = _donkerste_lijn(_icoon)
_kdeglobals("BugOSDark")
_wacht(1200)
klopt(bugos_ui.DONKER and app.palette().window().color().name().lower() == bugos_ui.KLEUREN["donker"]["achter"].lower(),
      "A-03: donker ergens anders aangezet: het open venster krijgt meteen de donkere kleuren")
klopt(bugos_ui.KLEUREN["donker"]["vlak"] in venster.styleSheet() and bugos_ui.KLEUREN["licht"]["vlak"] not in venster.styleSheet(),
      "A-03: het eigen stijlblad van Instellingen is opnieuw gemaakt in donker")
klopt(not hasattr(_uiterlijk, "thema") or _uiterlijk.thema[True].isChecked(),
      "A-03: op Uiterlijk is meteen 'Donker' gekozen")
klopt(_licht_icoon < 80 and _donkerste_lijn(_icoon) > 180,
      f"A-03: een lijnicoon kleurt mee (licht: {_licht_icoon}, donker: {_donkerste_lijn(_icoon)})")
# And back, with the Light picture on Appearance (B-10): without waiting for kdeglobals the window turns light.
_uiterlijk.zet_thema(False)
_wacht(800)
klopt(not bugos_ui.DONKER and bugos_ui.KLEUREN["licht"]["vlak"] in venster.styleSheet(),
      "B-10: Appearance > Light: Settings itself turns light at once")
_kdeglobals("BugOSLight")
_wacht(600)
# B283: a file that the desktop cannot show does not become your background, and the page says so.
_set_background, bi.zet_achtergrond = bi.zet_achtergrond, lambda pad: False
_uiterlijk.zet_achtergrond("/tmp/no-picture.jpg")
_wacht(800)
bi.zet_achtergrond = _set_background
klopt(_uiterlijk.melding.tekst.text() == "Deze afbeelding kan niet als achtergrond worden ingesteld."
      and _uiterlijk.melding.property("soort") == "fout",
      f"B283: a picture that can't be your background: the page says so ({_uiterlijk.melding.tekst.text()!r})")


# B284: the picture that is your background is marked, also when you come back; with your own photo none of them is.
from PySide6.QtWidgets import QPushButton  # noqa: E402


def _marked(page) -> list[str]:
    return [b.accessibleName() for b in page.findChildren(QPushButton) if b.objectName() == "plaatje" and b.isChecked()]


_marks = [_marked(_uiterlijk)]
next(b for b in _uiterlijk.findChildren(QPushButton) if b.accessibleName() == "Stip (donker)").click()
_wacht(800)
_marks.append(_marked(_uiterlijk))
_uiterlijk.zet_achtergrond("/home/me/holiday.jpg")
_wacht(800)
_marks.append(_marked(_uiterlijk))
bi.zet_achtergrond(dict(bi.bugos_achtergronden())["Stip (licht)"])   # changed somewhere else, and you come back
_uiterlijk.ververs()
_wacht(800)
_marks.append(_marked(_uiterlijk))
klopt(_marks == [["Stip (licht en donker)"], ["Stip (donker)"], [], ["Stip (licht)"]],
      f"B284: Personalisation marks the background that is in use ({_marks})")
from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtGui import QResizeEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from bugos_ui import px  # noqa: E402

# Step 7: Start shows your account (name, picture, 'BugOS <version>'), four status cards and "For you".
_start.ververs()
_wacht(800)
klopt(_start.ik_naam.text() not in ("", "Hallo!", "Hello!") and "BugOS " in _start.ik_uitleg.text(),
      f"Start: the account card shows your name and the BugOS version ({_start.ik_naam.text()!r}, "
      f"{_start.ik_uitleg.text()!r})")
klopt(_start.ik_foto.pixmap() is not None and not _start.ik_foto.pixmap().isNull(), "Start: a photo or your first letter")
klopt(list(_start.stats) == ["wifi", "batterij", "opslag", "updates"]
      and all(not k.isHidden() and k.waarde.text() not in ("", "…") for k in _start.stats.values()),
      f"Start: four status cards, all filled in ({[k.waarde.text() for k in _start.stats.values()]})")
klopt(_start.stats["updates"].waarde.text() == "1 klaar" and _start.stats["opslag"].waarde.text() == "212 GB vrij",
      "Start: Updates says '1 klaar', Storage the free space")
_voor = [r.titel.text() for r in _start.voor_jou.findChildren(mod.Rij)]
_knoppen = [k.text() for k in _start.voor_jou.findChildren(mod.Knop)]
klopt(_voor == ["Update klaar", "Nog geen back-up deze week"] and _knoppen == ["Herstarten", "Nu maken"],
      f"Start: For you: an update ready (Restart) and no backup this week (Make one now) ({_voor}, {_knoppen})")
klopt(_start.voor_jou.findChildren(mod.Knop)[0].property("soort") == "hoofd", "Start: 'Herstarten' is the red button")
_start.toon({"accu": None, "accu_tijd": (0, 0)})
klopt(_start.stats["batterij"].isHidden(), "Start: a pc without a battery has no Battery card")
# B331: NetworkManager does not answer: that is not 'Off'
_radio, bi.wifi_radio = bi.wifi_radio, lambda: ""
_start.ververs()
QThreadPool.globalInstance().waitForDone(5000)   # (on a busy machine an answer came after the next step)
_wacht(50)
bi.wifi_radio = _radio
klopt(not _start.stats["wifi"].isHidden() and _start.stats["wifi"].waarde.text() == "Reageert niet",
      f"B331: Start: the Wi-Fi card says that there is no answer ({_start.stats['wifi'].waarde.text()!r})")
_start.toon({"wifi": False, "netwerken": [], "heeft_wifi": False, "kabel": ("los", "enp0s3")})
klopt(_start.stats["wifi"].isHidden(), "Start: a pc without Wi-Fi and without a cable has no Wi-Fi card")
_start.toon({"wifi": False, "netwerken": [], "heeft_wifi": False, "kabel": ("verbonden", "enp0s3")})
klopt(not _start.stats["wifi"].isHidden() and _start.stats["wifi"].waarde.text() == "Kabel",
      "Start: on a cable without Wi-Fi the card says Internet: Kabel")
_start.zet_voor_jou(False, 2)
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)   # (the old rows go with deleteLater)
klopt([r.titel.text() for r in _start.voor_jou.findChildren(mod.Rij)] == ["Alles in orde"],
      "Start: nothing to do: For you says all is well")
_start.zet_voor_jou(False, None)
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
klopt([r.titel.text() for r in _start.voor_jou.findChildren(mod.Rij)] == ["Nog geen back-up deze week"],
      "Start: never made a backup: For you asks for one")
# B302: a disk that is almost full needs attention. Home says it with the words of Troubleshoot, and leads there.
_was302 = (shutil.disk_usage, mod.update_klaar, mod.dagen_sinds_backup)
mod.update_klaar, mod.dagen_sinds_backup = lambda: False, lambda: 2
_seen302, _page302 = {}, ""
for _name, _free in (("full", 40 * 10**6), ("low", 85 * 10**8), ("fine", 212 * 10**9)):
    shutil.disk_usage = lambda _p, free=_free: shutil._ntuple_diskusage(250 * 10**9, 250 * 10**9 - free, free)
    bi.VOORBEELD = False
    _start.ververs()
    QThreadPool.globalInstance().waitForDone(5000)
    bi.VOORBEELD = True
    _wacht(50)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    _seen302[_name] = [(r.titel.text(), r.uitleg.text(), [k.text() for k in r.findChildren(mod.Knop)])
                       for r in _start.voor_jou.findChildren(mod.Rij)]
    if _name == "full" and _seen302[_name][0][2]:
        _start.voor_jou.findChildren(mod.Knop)[0].click()
        _page302 = venster.huidige()
        venster.ga_naar("start")
shutil.disk_usage, mod.update_klaar, mod.dagen_sinds_backup = _was302
klopt(_seen302 == {"full": [("Opslag", "Bijna vol: nog 0,0 GB vrij", ["Bekijken"])],
                   "low": [("Opslag", "Weinig ruimte: nog 8,5 GB vrij", ["Bekijken"])],
                   "fine": [("Alles in orde", "Er is niets wat je aandacht nodig heeft.", [])]}
      and _page302 == "troubleshoot", f"B302: Start: a disk that is almost full is for you, not 'All good' ({_seen302})")
# B301: the last backup is the newest of the one to a drive (bugos-backup) and the one to the cloud (bugos_cloud).
import time as _time  # noqa: E402

import bugos_cloud as _cloud  # noqa: E402

_was301 = (bi.VOORBEELD, mod.CONFIG, _cloud.SETTINGS)
bi.VOORBEELD, mod.CONFIG = False, TMP / "backup-days"
mod.CONFIG.mkdir(parents=True)      # the test folder was cleared above; whether something made it again differs per computer
_cloud.SETTINGS = mod.CONFIG / "cloud-backup.json"


def _tried(days: int, ok: bool) -> None:
    """The cloud backup that ran so many days ago."""
    _now, _cloud.time.time = _cloud.time.time, lambda: _today - days * 86400
    try:
        _cloud.save_result(ok, "" if ok else "Your OneDrive is full.")
    finally:
        _cloud.time.time = _now


_today, _days = _time.time(), [mod.dagen_sinds_backup()]
_tried(0, False)
_days.append(mod.dagen_sinds_backup())
_tried(3, True)
_days.append(mod.dagen_sinds_backup())
_tried(1, False)
_days.append(mod.dagen_sinds_backup())
(mod.CONFIG / "backup.json").write_text(json.dumps({"tijd": int(_today - 2 * 86400)}))
_days.append(mod.dagen_sinds_backup())
_tried(0, True)
_days.append(mod.dagen_sinds_backup())
klopt(_days == [None, None, 3, 3, 2, 0],
      f"B301 Start: days since the last backup that worked, to a drive or to the cloud ({_days})")
_cloud.SETTINGS.write_text(json.dumps({"last": {"time": _today - 4 * 86400, "ok": True}}))   # from an older BugOS
(mod.CONFIG / "backup.json").unlink()
_tried(0, False)
klopt(mod.dagen_sinds_backup() == 4, f"B301 Start: also after an update of BugOS ({mod.dagen_sinds_backup()})")
bi.VOORBEELD, mod.CONFIG, _cloud.SETTINGS = _was301
_start.ververs()
_wacht(800)
_start.stats["updates"].geklikt.emit()
_wacht(100)
klopt(venster.huidige() == "updates", f"Start: a click on the Updates card opens Updates ({venster.huidige()})")
venster.ga_naar("start")
_wacht(100)
# (Of het op een half scherm echt past, ziet T-FIT in test_native_layout; hier de regel zelf.)
_start.eventFilter(_start.ik_kaart, QResizeEvent(QSize(px(400), 90), QSize()))
klopt(_start.ik_knop.isHidden(), "Start: op een smal venster geen knop 'Je account' (de hele kaart is de knop)")
_start.eventFilter(_start.ik_kaart, QResizeEvent(QSize(px(700), 90), QSize()))
klopt(not _start.ik_knop.isHidden(), "Start: breed genoeg: de knop 'Je account' staat er weer")
QTest.mouseClick(_start.ik_kaart, Qt.MouseButton.LeftButton)
_wacht(100)
klopt(venster.huidige() == "inloggen", f"Start: klik op de kaart: naar je account ({venster.huidige()})")
venster.ga_naar("start")
_wacht(100)
# A-01: KDE zet na een stijlwissel (StyleChanged) zijn eigen stijl in de app; BugOS-apps zetten Fusion terug.
app.setStyle("Windows")
bugos_ui.zet_thema(bugos_ui.DONKER)
klopt(app.property("bugos_stijl") == bugos_ui._stijl_adres(app),
      "A-01: een stijl van buiten (KDE's StyleChanged) wordt vervangen door de eigen BugOS-stijl")
# Hetzelfde voorschrift als bugos-theme en Instellingen: een ander donker schema telt als donker.
_cfg_dir = Path(os.environ.get("XDG_CONFIG_HOME") or Path(os.environ["HOME"]) / ".config")
(_cfg_dir / "kdeglobals").write_text("[General]\nColorScheme=BreezeDark\n\n[Colors:Window]\nBackgroundNormal=32,35,38\n",
                                     encoding="utf-8")
klopt(bugos_ui.systeem_donker() is True, "A-03: Breeze Dark (ander schema met donkere vensters) telt als donker")
_kdeglobals("BugOSLight")
_wacht(600)
# B424: a page or a dialog asks for work in the background and can go away at any moment, also just when the answer is ready.
# What brings the answer is not a part of it: thrown away while the other thread used it, it took the whole program down.
import io as _io424  # noqa: E402
import threading as _th424  # noqa: E402
from contextlib import redirect_stderr as _err424  # noqa: E402

import bugos_settings_onderdelen as _so424  # noqa: E402
from PySide6.QtCore import QObject as _QObject424  # noqa: E402
from PySide6.QtWidgets import QDialog as _QDialog424  # noqa: E402

_heard424, _parts424 = [], []
for _ask in ("op_achtergrond", "in_order", "in_own_thread"):
    _dialog424, _go424 = _QDialog424(venster), _th424.Event()
    getattr(_so424, _ask)(_dialog424, lambda go=_go424: go.wait(5), lambda _answer, how=_ask: _heard424.append(how))
    _parts424 += [(_ask, type(x).__name__) for x in _dialog424.findChildren(_QObject424)]
    _dialog424.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    _go424.set()
    _wacht(50)
klopt(not _parts424 and not _heard424,
      f"B424: work in the background puts nothing in the dialog that asked for it, and a dialog that is gone hears nothing "
      f"({_parts424}, {_heard424})")


# And when that work goes wrong, the page hears None, and the journal has the page, the function and the error: once.
class _Page424(_QObject424):
    def read(self):
        raise ValueError("no such thing")

    def stop(self):
        raise SystemExit(3)      # (an in_order job after this one has to run)


_page424, _heard424, _log424 = _Page424(), [], _io424.StringIO()
with _err424(_log424):
    for _ in range(3):
        _so424.op_achtergrond(_page424, _page424.read, _heard424.append)
        _wacht(30)
    _change424 = lambda work: _so424.in_order(_page424, lambda: work(), _heard424.append)  # noqa: E731
    for _work in (_page424.stop, lambda: "saved"):
        _change424(_work)
    _wacht(50)
_log424 = _log424.getvalue()
klopt(_heard424 == [None, None, None, None, "saved"] and _log424.count("_Page424.read") == 1 and _log424.count("ValueError: no such thing") == 1
      and "Traceback" in _log424, f"B424: an error in the background: the page goes on, the journal has it ({_heard424}, {_log424!r})")

# B423: this work waits for other programs (an update server, a scan for networks) and needs no processor for that. On a computer
# with two processor threads those two kept every other page empty for as long as they took.
_pool423, _go423, _heard423 = QThreadPool.globalInstance(), _th424.Event(), []
_was423 = _pool423.maxThreadCount()
_pool423.setMaxThreadCount(2)
for _ in range(10):
    _so424.op_achtergrond(venster, lambda: _go423.wait(5), lambda _answer: _heard423.append("slow"))
_so424.op_achtergrond(venster, lambda: None, lambda _answer: _heard423.append("next"))
_so424.in_order(venster, lambda: None, lambda _answer: _heard423.append("saved"))
_wacht(300)
_first423 = sorted(_heard423)
_go423.set()
_wacht(100)
_pool423.setMaxThreadCount(max(_was423, _pool423.maxThreadCount()))
klopt(_first423 == ["next", "saved"] and _heard423.count("slow") == 10,
      f"B423: slow work in the background does not keep the next page waiting, also with two processor threads ({_first423})")

# B-05: het tandwiel op de proefmelding opent niet de technische meldingenpagina van KDE: de melding heeft een eigen
# 'settings'-actie (dan stuurt Plasma die terug), en dan opent Instellingen zijn eigen pagina Meldingen.
_opd05 = bi.proefmelding_opdracht("Hallo", "Tekst", "Meldingen instellen")
klopt("--action=settings=Meldingen instellen" in _opd05 and _opd05[0] == "notify-send",
      f"B-05: de proefmelding heeft een eigen tandwiel-actie 'settings' ({_opd05})")
_gedraaid05: list = []
_oud05 = (bi.VOORBEELD, bi.draai)
bi.VOORBEELD = False
bi.draai = lambda *cmd, **kw: (_gedraaid05.append(cmd), (0, "settings\n"))[1]
_uit05 = bi.proefmelding("Hallo", "Tekst", "Meldingen instellen")
bi.draai = lambda *cmd, **kw: (0, "")
_uit05b = bi.proefmelding("Hallo", "Tekst", "Meldingen instellen")
bi.VOORBEELD, bi.draai = _oud05
klopt(_uit05 == "settings" and _uit05b == "" and any("--action=settings=Meldingen instellen" in c for c in _gedraaid05),
      f"B-05: klik op het tandwiel geeft 'settings', weggeveegd geeft niets ({_uit05!r}, {_uit05b!r})")
klopt(all(c[:3] == ("setpriv", "--pdeathsig", "INT") for c in _gedraaid05),
      "the test notification goes when Settings closes: no button under the bell that nobody hears")
venster.ga_naar("start")
venster.paginas["meldingen"].na_proef("settings")
klopt(venster.huidige() == "meldingen", f"B-05: na het tandwiel staat Instellingen op Meldingen ({venster.huidige()})")
venster.ga_naar("start")
venster.paginas["meldingen"].na_proef("")
klopt(venster.huidige() == "start", "B-05: een melding die je wegveegt, verandert niets in Instellingen")

from PySide6.QtCore import QThreadPool as _Pool  # noqa: E402
from PySide6.QtWidgets import QApplication as _App  # noqa: E402


def _klaar_werk() -> None:
    """Wacht tot het werk op de achtergrond klaar is en verwerk de antwoorden."""
    _Pool.globalInstance().waitForDone(5000)
    for _ in range(5):
        _App.processEvents()


# B-07: de regel 'Kabel' volgt de werkelijkheid vanzelf zolang de pagina open is, en een klik op het onderdeel dat
# al open is, kijkt opnieuw.
venster.show()
venster.ga_naar("wifi")
_klaar_werk()
_wp = venster.paginas["wifi"]
klopt(_wp.follow.timer.isActive() and _wp.follow.timer.interval() <= 5000,
      "B-07: zolang Wifi en internet open is, kijkt de pagina om de paar seconden naar de kabel")
_oud_kabel = bi.kabel
bi.kabel = lambda: ("los", "enp0s3")
_wp.follow.look()
_klaar_werk()
klopt("Niet aangesloten" in _wp.kabel.uitleg.text(), f"B-07: kabel eruit: de regel zegt het vanzelf ({_wp.kabel.uitleg.text()!r})")
bi.kabel = lambda: ("verbonden", "enp0s3")
_wp.follow.look()
_klaar_werk()
klopt("Verbonden" in _wp.kabel.uitleg.text(), "B-07: kabel er weer in: 'Verbonden' komt vanzelf terug")
bi.kabel = _oud_kabel
_ververst07: list = []
_oud_ververs07 = _wp.ververs
_wp.ververs = lambda *a: _ververst07.append(1)
venster.nav.opnieuw_gekozen.emit(venster.nav.currentRow())
_wp.ververs = _oud_ververs07
klopt(_ververst07 == [1], "B-07: klik op het onderdeel dat al open is: de pagina kijkt opnieuw")
venster.ga_naar("start")
_klaar_werk()
klopt(not _wp.follow.timer.isActive(), "B-07: weg van de pagina: niet meer kijken")

# B-20: de regels op Start volgen wat je verandert.
_st = venster.paginas["start"]
_klaar_werk()
klopt(_st.netwerk_uitleg(None, {"kabel": ("verbonden", "enp0s3"), "heeft_wifi": False}) == "Verbonden met een netwerkkabel"
      and "Geen wifi" in _st.netwerk_uitleg(None, {"kabel": ("los", "enp0s3"), "heeft_wifi": False}),
      "B-20: op een pc aan een kabel zegt de regel 'Wifi en internet' dat, niet 'Klik op een netwerk'")

# B-21: geen lege kopjes en geen praat over wat de computer niet heeft.
_wp.toon((True, [], ("verbonden", "enp0s3"), False))
klopt(_wp.buurt_kop.isHidden() and not _wp.kabel.isHidden(), "B-21: zonder wifi geen leeg kopje 'Netwerken in de buurt'")
_bp = venster.paginas["bluetooth"]
_bp.toon((False, [], False, False))
klopt(_bp.apparaten_kop.isHidden(), "B-21: zonder bluetooth geen leeg kopje 'Jouw apparaten'")
_sp21 = venster.paginas["scherm"]
_sp21.show_light(None)
klopt(not _sp21.sub.text().startswith("Helderheid"), f"B-21: zonder helderheid begint de uitleg er niet mee ({_sp21.sub.text()!r})")
_ep = venster.paginas["energie"]
_ep.toon((None, "balanced", 600, 1800, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN))
klopt("batterij" not in _ep.sub.text().lower() and "atterij" not in _ep.profielen["power-saver"].uitleg_label.text(),
      f"B-21: een pc zonder batterij: Energie praat niet over de batterij ({_ep.sub.text()!r}, "
      f"{_ep.profielen['power-saver'].uitleg_label.text()!r})")
_bron21 = (ROOT / "system_files/usr/lib/bugos/python/bugos_settings_meldingen.py").read_text(encoding="utf-8")
klopt("op dezelfde wifi" not in _bron21 and "hetzelfde netwerk" in _bron21, "B-21: de printerteksten vragen naar 'hetzelfde netwerk', niet 'dezelfde wifi'")

# B698: a card whose rows are not there yet (the page has asked, the answer is on its way) was a thin line under its heading.
from bugos_ui import Groep as _Card  # noqa: E402


def _colours(widget) -> int:
    picture = widget.grab().toImage()
    return len({picture.pixel(x, y) for x in range(picture.width()) for y in range(picture.height())})


_card = _Card()
_card.resize(200, 20)
_empty = _colours(_card)
_row = _card.voeg(mod.Rij("info", "Row", ""))
_card.resize(200, 60)
_row.hide()
_hidden = _colours(_card)
_row.show()
klopt(_empty == _hidden == 1 and _colours(_card) > 3,
      f"B698: a card without a row to see paints nothing ({_empty}, {_hidden}), with a row it is there ({_colours(_card)} colours)")

# B-22: in het menu bij een beheerder hetzelfde woord als in de lijst: 'Standaard'.
_inl = venster.paginas["inloggen"]
_beheerder = next((p for p in bi.mensen() if p.beheerder), None)
_menu22 = [tekst for _i, tekst, _f in _inl.menu_voor(_beheerder)] if _beheerder else []
klopt("Standaardgebruiker maken" in _menu22 and not any("ewone" in x for x in _menu22),
      f"B-22: 'Standaardgebruiker maken', niet 'Gewone gebruiker maken' ({_menu22})")
venster.hide()

# P01: Instellingen opent meteen. Eerst bouwde het venster alle 18 pagina's, en vroegen een paar pagina's daarbij
# (terwijl je wachtte) zeven scripts hoe iets stond (bugos-panel, bugos-updates, game-modus, ...): op een oudere laptop
# seconden voor je een venster zag. Nu: geen enkel programma op de GUI-draad bij het openen, een pagina wordt pas
# gebouwd als je hem opent, en hoe iets staat komt daarna op de achtergrond.
import subprocess as _sp  # noqa: E402
import threading as _th  # noqa: E402
import time as _tijd  # noqa: E402
import types  # noqa: E402

import bugos_pages  # noqa: E402
from PySide6.QtWidgets import QLabel, QWidget  # noqa: E402

_nep01 = Path(tempfile.mkdtemp(prefix="bugos-settings-p01-"))
for _naam in ("bugos-panel", "bugos-updates", "bugos-game-mode", "bugos-developer", "bugos-light-mode", "hostname"):
    (_nep01 / _naam).write_text('#!/bin/sh\nsleep 0.2\n[ "$(eval echo \\${$#})" = status ] && echo aan\nexit 0\n')
    (_nep01 / _naam).chmod(0o755)
_oud01 = (os.environ["PATH"], bi.VOORBEELD, _sp.Popen.__init__)
_gui01: list = []


def _popen01(self, args, *a, **k):
    if _th.current_thread() is _th.main_thread():
        _gui01.append(os.path.basename(str(args[0] if isinstance(args, (list, tuple)) else args)))
    return _oud01[2](self, args, *a, **k)


os.environ["PATH"] = f"{_nep01}:{_oud01[0]}"
bi.VOORBEELD = False
_sp.Popen.__init__ = _popen01
try:
    _begin01 = _tijd.perf_counter()
    _v01 = mod.Instellingen("start")
    _duur01 = _tijd.perf_counter() - _begin01
    _ongebouwd = [k for k, p in _v01.paginas.items() if isinstance(p, mod.Blad) and not p.gebouwd]
    klopt(not _gui01, f"P01: bij het openen draait er geen programma terwijl je wacht ({_gui01}, {_duur01:.2f} s)")
    klopt(_v01.paginas["start"].gebouwd and len(_ongebouwd) == len(_v01.paginas) - 1,
          f"P01: alleen Start is gebouwd; de rest pas als je hem opent ({len(_ongebouwd)} van {len(_v01.paginas)} nog niet)")
    _v01.ga_naar("taakbalk")
    _ui01 = _v01.paginas["taakbalk"]
    _schakels01 = list(_ui01.schakels.values())
    _op_slot01 = all(not s.isEnabled() for s in _schakels01)
    for _ in range(50):
        _klaar_werk()
        if all(s.isEnabled() for s in _schakels01):
            break
        _tijd.sleep(0.05)
    klopt(len(_schakels01) == 2 and _ui01.gebouwd and not _gui01 and _op_slot01 and all(s.isEnabled() and s.isChecked() for s in _schakels01),
          f"P01: Taskbar built when opened; its switches locked until the answer is there, then 'on' "
          f"({_gui01}, {len(_schakels01)} switches)")
    _v01.ga_naar("updates")
    _upd01 = _v01.paginas["updates"]
    for _ in range(50):
        _klaar_werk()
        if _upd01.auto.isEnabled():
            break
        _tijd.sleep(0.05)
    klopt(_upd01.auto.isEnabled() and _upd01.auto.isChecked() and not _gui01,
          "P01: 'Updates vanzelf' leest zijn stand op de achtergrond")
    # B286: changed somewhere else (a terminal, another administrator): right again when you come back to the page, but
    # not in the middle of a change of your own.
    _read286 = []
    for _busy, _says in ((True, "uit"), (False, "uit"), (False, "aan")):
        (_nep01 / "bugos-updates").write_text(f"#!/bin/sh\necho {_says}\n")
        _upd01.bezig_keuze = _busy
        _v01.ga_naar("over")
        _v01.ga_naar("updates")
        _klaar_werk()
        _read286.append((_upd01.auto.isChecked(), _upd01.auto.isEnabled()))
    klopt(_read286 == [(True, True), (False, True), (True, True)] and not _gui01,
          f"B286: Updates reads 'Updates vanzelf' again every time you open the page ({_read286})")
    _v01.ga_naar("over")
    klopt(not _gui01 and any(k == "Naam van deze computer" for k, _w in _v01.paginas["over"].info),
          f"P01: Over deze computer: de naam van de computer zonder een programma te starten ({_gui01})")
    # B290: About is right every time you open it, not only the first time; its logo follows light and dark; and memory is
    # what is in the computer (its modules, else the size it is sold with), not what the hardware leaves of it for Linux.
    _about = _v01.paginas["over"]

    def _shown(name: str) -> str:
        row = next(r for r in _about.findChildren(QWidget, "info") if r.findChildren(QLabel)[0].text() == name)
        return row.findChildren(QLabel)[1].text()

    _statvfs, _seen290 = os.statvfs, []
    os.environ.update(BUGOS_PROC=str(_nep01), BUGOS_UDEV_DATA=str(_nep01))
    for _free, _usable, _modules in ((120, 32774732, ()), (20, 12058624, (8, 8)), (5, 16303596, (0,))):
        os.statvfs = lambda _p, _f=_free: types.SimpleNamespace(f_bavail=_f * 1000**2, f_blocks=500 * 1000**2, f_frsize=1000)
        (_nep01 / "meminfo").write_text(f"MemTotal:       {_usable} kB\nMemFree:        1000 kB\n")
        (_nep01 / "+dmi:id").write_text("I:1\nE:MEMORY_ARRAY_NUM_DEVICES=2\n" + "".join(
            f"E:MEMORY_DEVICE_{n}_SIZE={gb * 1024**3}\n" for n, gb in enumerate(_modules)))
        _v01.ga_naar("updates")
        _v01.ga_naar("over")
        _klaar_werk()
        _seen290.append((_shown("Opslag"), _shown("Geheugen")))
    os.statvfs = lambda _p: types.SimpleNamespace(f_bavail=3 * 1000**2, f_blocks=500 * 1000**2, f_frsize=1000)
    _about.kopieer()
    _copied = _App.clipboard().text()
    os.statvfs = _statvfs
    os.environ.pop("BUGOS_PROC")
    os.environ.pop("BUGOS_UDEV_DATA")
    klopt(_seen290 == [("120 GB vrij van 500 GB", "32 GB"), ("20 GB vrij van 500 GB", "16 GB"), ("5 GB vrij van 500 GB", "16 GB")]
          and "3 GB vrij van 500 GB" in _copied,
          f"B290: About shows the free space of now and the memory that is in the computer ({_seen290}, {_copied!r})")
    klopt(any(getattr(x, "_bugos_icoon", (None,))[0] is bugos_pages.logo_icoon for x in _about.findChildren(QLabel)),
          "B290: About: the logo follows light and dark")
    _v01.close()
finally:
    _sp.Popen.__init__ = _oud01[2]
    os.environ["PATH"], bi.VOORBEELD = _oud01[0], _oud01[1]
    _klaar_werk()
    shutil.rmtree(_nep01, ignore_errors=True)
# 2026-11: de taakbalk van het nieuwe bureaublad: grootte en plek van de knoppen (Uiterlijk > Taakbalk).
os.environ["BUGOS_SCHIL"] = "1"
_vb_tb, bi.VOORBEELD = bi.VOORBEELD, False   # (the example mode shows every choice)
try:
    _vtb = mod.Instellingen("taakbalk")
    _ui_tb = _vtb.paginas["taakbalk"]
    _ui_tb.zorg_gebouwd()
    _tbpad = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "taakbalkstijl"
    _tbpad.unlink(missing_ok=True)
    _ui_tb.toon_stand(bi.taakbalkstijl())
    _tbmod = sys.modules["bugos_settings_taakbalk"]
    _g = _ui_tb.kaarten.get("grootte")
    _m = _ui_tb.kaarten.get("uitlijning")
    _alle_tb = sorted([o[0] for o in _tbmod.OPTIES if o[0] != "stijl"] + ["all_apps_view", "below_pinned"])
    klopt(_g is not None and _m is not None and _g.segment.knoppen[0].isChecked() and _m.segment.knoppen[0].isChecked()
          and sorted(_ui_tb.kaarten) == _alle_tb and not getattr(_ui_tb, "schakels", {}),
          f"taskbar (new desktop): a card for every choice, Normal and Centred by default ({sorted(_ui_tb.kaarten)})")
    # Style (2026-12): three pictures, Fixed first and the default; Floating and Dock are options.
    klopt(not _ui_tb.stijl_kaart.isHidden() and list(_ui_tb.stijlen) == ["vast", "zwevend", "dock"]
          and _tbmod.OPTIES[0][0] == "stijl" and _tbmod.VOORBEELD_STAND["stijl"] == "vast"
          and _ui_tb.stijlen["vast"].isChecked() and bi.taakbalkstijl()["stijl"] == "vast",
          f"taskbar style: the pictures Fixed, Floating and Dock are shown, Fixed is the default ({list(_ui_tb.stijlen)})")
    # Every other choice starts at its default (the first value).
    _niet_standaard = [k for k, kaart in _ui_tb.kaarten.items()
                       if k in bi.TAAKBALK_KEUZES and kaart.segment is not None
                       and not kaart.segment.knoppen[0].isChecked()]
    klopt(not _niet_standaard and all(bi.taakbalkstijl()[k] == v[0] for k, v in bi.TAAKBALK_KEUZES.items()),
          f"taskbar: every choice shows and reads its default without a saved file ({_niet_standaard})")
    _plek = _ui_tb.kaarten.get("plek")
    klopt(_plek is not None and _plek.waarden == ["bottom", "top"] and len(_plek.segment.knoppen) == 2,
          f"taskbar place: the new desktop has Bottom and Top, no left-hand bar ({_plek and _plek.waarden})")
    _sch = _ui_tb.kaarten.get("schermen")
    klopt(_sch is not None and _sch.waarden == ["elk", "hoofd"],
          f"taskbar screens: Every screen (default) or Main screen ({_sch and _sch.waarden})")
    # B717: a card is a choice. Cards that only said where to click, or that something is "not a choice here", are gone.
    _een = [k for k, kaart in _ui_tb.kaarten.items() if kaart.segment is None or len(kaart.segment.knoppen) < 2]
    klopt(not _een, f"taskbar: every card has something to choose ({_een})")
    _found = {s["title"]["en"] for s in json.loads((ROOT / "system_files/usr/share/bugos/settings-index.json").read_text())["settings"]
              if s["page"] == "taakbalk"}
    _lost = [o[1][1] for o in _tbmod.OPTIES + _tbmod.START_OPTIONS if o[0] in _ui_tb.kaarten and o[1][1] not in _found]
    klopt("schermen" in _ui_tb.kaarten and not _lost, f"taskbar: Settings search finds every card of the new desktop ({_lost})")
    os.environ["BUGOS_SCHIL"] = "0"
    klopt([o[0] for o in _tbmod.opties_hier("plek", _tbmod.OPTIES[1][3])] == ["bottom", "top", "left"]
          and [o[0] for o in _tbmod.opties_hier("schermen", dict((o[0], o[3]) for o in _tbmod.OPTIES)["schermen"])]
          == ["hoofd"],
          "taskbar on Plasma: left is a place there, a bar on every screen is not")
    # On Plasma the page must not claim a style it does not know: the shell's own file (here: Floating) is not
    # Plasma's bar, and bugos-panel may report no style (an old Plasma, no panel, a timeout).
    _tbpad.parent.mkdir(parents=True, exist_ok=True)
    _tbpad.write_text(json.dumps({"stijl": "zwevend"}), encoding="utf-8")
    _oud_stand = _tbmod.taakbalk_stand
    _tbmod.taakbalk_stand = lambda: {}
    try:
        _vpl = mod.Instellingen("taakbalk")
        _ui_pl = _vpl.paginas["taakbalk"]
        _ui_pl.zorg_gebouwd()
        _klaar_werk()
        _geen = not any(pl.isChecked() for pl in _ui_pl.stijlen.values())
        _een = [k for k, kaart in _ui_pl.kaarten.items() if kaart.segment is None or len(kaart.segment.knoppen) < 2]
        klopt("schermen" not in _ui_pl.kaarten and "plek" in _ui_pl.kaarten and not _een
              and any("Several screens" in line for line in sys.modules["bugos_settings_onderdelen"]._hidden_logged),
              f"taskbar on Plasma: there is one bar there, so no card for Several screens; the journal says why ({_een})")
        _ui_pl.toon_stand({"stijl": "vast"})
        _vast = _ui_pl.stijlen["vast"].isChecked()
        _ui_pl.toon_stand({})
        klopt(_geen and _vast and not any(pl.isChecked() for pl in _ui_pl.stijlen.values()),
              "taskbar on Plasma: no style picture is checked until bugos-panel reports one, and none again when it "
              f"reports none ({_geen}, {_vast})")
        _vpl.close()
    finally:
        _tbmod.taakbalk_stand = _oud_stand
        _tbpad.unlink(missing_ok=True)
        _klaar_werk()
    os.environ["BUGOS_SCHIL"] = "1"
    _klaar_werk()   # (the page read its state when it opened; let that finish first)
    _ui_tb.stijlen["zwevend"].click()
    _klaar_werk()
    _tb = json.loads(_tbpad.read_text(encoding="utf-8")) if _tbpad.exists() else {}
    klopt(_tb.get("stijl") == "zwevend" and bi.taakbalkstijl()["stijl"] == "zwevend"
          and _ui_tb.stijlen["zwevend"].isChecked() and not _ui_tb.stijlen["vast"].isChecked(),
          f"taskbar style: clicking Floating saves it for the shell ({_tb.get('stijl')})")
    _ui_tb.stijlen["dock"].click()
    _klaar_werk()
    klopt(bi.taakbalkstijl()["stijl"] == "dock", f"taskbar style: Dock is saved ({bi.taakbalkstijl()['stijl']})")
    # Every card saves its choice: click the last value of each and read it back.
    _gekozen = {}
    for _k, _kaart in _ui_tb.kaarten.items():
        if _k in bi.TAAKBALK_KEUZES and _kaart.segment is not None and len(_kaart.waarden) > 1:
            _kaart.segment.knoppen[-1].click()
            _klaar_werk()
            _gekozen[_k] = _kaart.waarden[-1]
    _nu = bi.taakbalkstijl()
    _mis = {k: (v, _nu.get(k)) for k, v in _gekozen.items() if _nu.get(k) != v}
    klopt(len(_gekozen) >= 9 and not _mis,
          f"taskbar: every choice is saved for the shell at once ({sorted(_gekozen)}; wrong: {_mis})")
    klopt(_tbmod.taakbalk_stand()["klok"] == "seconden" and _tbmod.taakbalk_stand()["stijl"] == "dock"
          and "below_pinned" in _tbmod.taakbalk_stand(),
          "taskbar: the page reads the choices back from the file of the shell (no bugos-panel)")
    _ui_tb.toon_stand(bi.taakbalkstijl())
    klopt(_ui_tb.stijlen["dock"].isChecked() and _ui_tb.kaarten["verbergen"].segment.knoppen[-1].isChecked(),
          "taskbar: the page shows what was saved (Dock, Always hide)")
    _tbpad.unlink(missing_ok=True)
    if _g is not None and _m is not None:
        _ui_tb.toon_stand(bi.taakbalkstijl())
        _g.segment.knoppen[2].click()
        _klaar_werk()
        _m.segment.knoppen[1].click()
        _klaar_werk()
        _tb = json.loads(_tbpad.read_text(encoding="utf-8")) if _tbpad.exists() else {}
        klopt(_tb.get("grootte") == "groot" and _tb.get("uitlijning") == "links" and bi.taakbalkstijl() == _tb
              and _tb.get("stijl") == "vast",
              f"taakbalk: Groot en Links worden bewaard voor de schil ({_tb})")
    # Start (2026-12): below Pinned Recently used (default: the owner asked for the last 10-15 used apps instead of
    # All apps), All apps or nothing; All apps as a list (default) or a grid. Saved in ~/.config/bugos/start-menu for
    # the shell, which sees it at once.
    from bugos_ui import t as _t_ui  # noqa: PLC0415
    _smpad = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "start-menu"
    _smpad.unlink(missing_ok=True)
    _ui_tb.toon_stand({**bi.taakbalkstijl(), **bi.start_menu_style()})
    _onder, _weerg = _ui_tb.kaarten.get("below_pinned"), _ui_tb.kaarten.get("all_apps_view")
    klopt(bi.start_menu_style() == {"below_pinned": "recent", "all_apps_view": "list"}
          and bi.START_MENU_CHOICES["below_pinned"][0] == "recent",
          f"Start menu: without a saved choice Recently used is the default ({bi.start_menu_style()})")
    klopt(_onder is not None and _weerg is not None and _onder.segment.knoppen[0].isChecked()
          and _weerg.segment.knoppen[0].isChecked() and not _weerg.segment.isEnabled()
          and [k.text() for k in _onder.segment.knoppen] == [_t_ui("Onlangs gebruikt", "Recently used"),
                                                             _t_ui("Alle apps", "All apps"),
                                                             _t_ui("Niets", "Nothing")],
          "Start menu: below Pinned Recently used by default, List/Grid greyed out (the choices Recently used, "
          "All apps, Nothing)")
    if _onder is not None and _weerg is not None:
        _onder.segment.knoppen[1].click()
        _klaar_werk()
        _waarom = _ui_tb.deps.lines["taskbar-all-apps-view"]
        klopt(_weerg.segment.isEnabled() and bi.start_menu_style()["below_pinned"] == "all"
              and _weerg.uitleg.text() == _t_ui(*_tbmod.ALL_APPS_VIEW_TEXT) and not _waarom.isVisibleTo(_ui_tb),
              "Start menu: All apps is saved, and List/Grid can be chosen (no line about Below Pinned)")
        _weerg.segment.knoppen[1].click()
        _klaar_werk()
        _sm = json.loads(_smpad.read_text(encoding="utf-8")) if _smpad.exists() else {}
        klopt(_sm == {"below_pinned": "all", "all_apps_view": "grid"} and bi.start_menu_style() == _sm,
              f"Start menu: All apps and Grid are saved for the shell; a saved All apps stays ({_sm})")
        _onder.segment.knoppen[0].click()
        _klaar_werk()
        _sm = json.loads(_smpad.read_text(encoding="utf-8")) if _smpad.exists() else {}
        klopt(_sm == {"below_pinned": "recent", "all_apps_view": "grid"} and not _weerg.segment.isEnabled()
              and _waarom.isVisibleTo(_ui_tb) and _t_ui("Onder Vastgezet", "Below Pinned") in _waarom.plain,
              f"Start menu: back to Recently used; List/Grid is greyed out without All apps and says it works with "
              f"Below Pinned on All apps ({_sm}, {_waarom.plain!r})")
    _smpad.write_text('{"below_pinned": "everything", "all_apps_view": 3}')
    klopt(bi.start_menu_style() == {"below_pinned": "recent", "all_apps_view": "list"}
          and not bi.set_start_menu_style(below_pinned="everything"),
          "Start menu: a nonsense value counts as the default, and is not saved")
    _smpad.unlink(missing_ok=True)
    _tbpad.write_text('{"grootte": "reus", "uitlijning": 5, "stijl": "plat", "plek": "left"}')
    _std = {k: v[0] for k, v in bi.TAAKBALK_KEUZES.items()}
    klopt(bi.taakbalkstijl() == _std and not bi.zet_taakbalkstijl(grootte="reus")
          and not bi.zet_taakbalkstijl(stijl="plat") and not bi.zet_taakbalkstijl(plek="left")
          and not bi.zet_taakbalkstijl(onzin="ja"),
          "taakbalk: een onzinwaarde telt als de standaard, en wordt niet bewaard")
    _tbpad.unlink(missing_ok=True)
    _vtb.close()
finally:
    os.environ.pop("BUGOS_SCHIL", None)
    bi.VOORBEELD = _vb_tb

# Priority notifications (Notifications page, like Windows' "Set priority notifications"): calls (Discord's too) and
# reminders on by default, and apps you choose, each saved where the shell reads it.
import bugos_settings_meldingen as _sm  # noqa: E402

def _settle_chain() -> None:
    """Background work whose answer starts more background work: wait for all of it."""
    for _ in range(4):
        _klaar_werk()


venster.ga_naar("meldingen")
_settle_chain()
_mp = venster.paginas["meldingen"]
klopt(_mp.calls.isChecked() and _mp.reminders.isChecked() and _mp.calls_row.titel.text() == "Inkomende gesprekken"
      and "Discord" in _mp.calls_row.uitleg.text(),
      "priority: calls (Discord too) and reminders are on by default")
klopt(list(_mp.priority_app_rows) == ["org.telegram.desktop"],
      f"priority: the chosen apps are listed ({list(_mp.priority_app_rows)})")
_mp.calls.click()
_settle_chain()
klopt(bi._VB.get("priority_calls") is False, "priority: calls off is saved")
_mp.calls.click()
_settle_chain()


class _KiesApp:
    def __init__(self, _ouder, _titel, items, *_a, **_k):
        _KiesApp.items = items
        self.gekozen = items[0][0] if items else None

    def exec(self) -> bool:
        return True


_old_choose = _sm.KiesDialoog
_sm.KiesDialoog = _KiesApp
_mp.add_app_button.click()
_settle_chain()
_sm.KiesDialoog = _old_choose
klopt([a for a, _n in _KiesApp.items] == ["firefox", "org.mozilla.thunderbird"]
      and set(_mp.priority_app_rows) == {"org.telegram.desktop", "firefox"},
      "priority: 'Add apps' offers only apps not in the list yet, and adds the chosen one")
_row, _line = _mp.priority_app_rows["firefox"]
_row.rechts.click()
_settle_chain()
klopt(set(_mp.priority_app_rows) == {"org.telegram.desktop"} and bi._VB["priority_apps"] == ["org.telegram.desktop"],
      "priority: 'Remove' takes an app off again")
# Outside the preview: the keys the shell reads (plasmanotifyrc), through kwriteconfig6.
_old_pr = (bi.VOORBEELD, bi.draai, bi.kde_lees_groepen)
_written: list = []
bi.VOORBEELD = False
bi.draai = lambda *cmd, **kw: (_written.append(cmd), (0, ""))[1]
bi.kde_lees_groepen = lambda f, groups, key, default="": \
    "true" if (f, groups[-1], key) == ("plasmanotifyrc", "com.discordapp.Discord", "ShowPopupsInDndMode") else default
try:
    bi.set_priority_calls(False)
    bi.set_priority_reminders(True)
    bi.set_priority_app("com.discordapp.Discord", True)
    _chosen = bi.priority_apps([("com.discordapp.Discord", "Discord", True), ("firefox", "Firefox", True)])
    _refused = bi.set_priority_app("--delete", True)
finally:
    bi.VOORBEELD, bi.draai, bi.kde_lees_groepen = _old_pr
klopt(any(c[-2:] == ("BugOSPriorityCalls", "false") for c in _written)
      and any("BugOSPriorityReminders" in c and "--delete" in c for c in _written)
      and any(c[-2:] == ("ShowPopupsInDndMode", "true") and "com.discordapp.Discord" in c
              for c in _written)
      and _chosen == [("com.discordapp.Discord", "Discord")] and not _refused,
      f"priority: [DoNotDisturb] BugOSPriorityCalls/Reminders and ShowPopupsInDndMode per app ({_written[:3]})")

from bugos_settings_onderdelen import tegelijk as _tegelijk  # noqa: E402

_begin01 = _tijd.perf_counter()
_uit01 = _tegelijk(lambda: (_tijd.sleep(0.3), 1)[1], lambda: (_tijd.sleep(0.3), 2)[1], lambda: 3)
klopt(_uit01 == (1, 2, 3) and _tijd.perf_counter() - _begin01 < 0.55,
      f"P01: tegelijk() doet het tegelijk en houdt de volgorde ({_uit01}, {_tijd.perf_counter() - _begin01:.2f} s)")
try:
    _tegelijk(lambda: 1, lambda: 1 / 0)
    _fout01 = False
except ZeroDivisionError:
    _fout01 = True
klopt(_fout01, "P01: gaat in tegelijk() één ding mis, dan het geheel (zoals eerst, na elkaar)")

# B296: Settings uses the words of an OS: no advice, no tutorial, no chat. Every text of t(), every page title and the
# line under it, in all pages of Settings; and the first lines of the four programs that Settings opens like pages.
import ast  # noqa: E402
import re  # noqa: E402

_BIN, _LIB = ROOT / "system_files/usr/bin", ROOT / "system_files/usr/lib/bugos/python"
_PAGES = [_BIN / "bugos-settings", *sorted(_LIB.glob("bugos_settings*.py"))]
_PROGRAMS = [_BIN / f"bugos-{name}" for name in ("android", "backup", "cloud-backup", "windows")]
_SIGN_IN = re.compile(r"\blog(?:s|ged|ging)?(?: you)?[ -](?:in|out)\b|\blog(?:in|out)\b", re.I)
_CHAT = re.compile(r"\bgood to know|\bplain words|\bhandy\b|\bnote:|\btip:|\bplease\b|\bnormally\b|\bthe fewer\b|"
                   r"^click\b|(?<!double-)\bclick to\b|!", re.I)
_CHAT_NL = re.compile(r"\bgoed om te weten|\bgewone woorden|\bhandig|\blet op:|\btip:|\bhoe minder\b|^klik\b|!", re.I)
# (A label of a choice may say 'my': "Match my accent colour". BugOS itself is never 'I' or 'we'.)
_WE = re.compile(r"\b(?:we|we're|we'll|our|I'm|I cannot|I can't)\b", re.I)


def _said(node) -> str:
    """The text of a string in the source; {} for a value in an f-string."""
    if isinstance(node, ast.JoinedStr):
        return "".join(_said(v) if isinstance(v, ast.Constant) else "{}" for v in node.values)
    if isinstance(node, ast.BinOp):
        return _said(node.left) + _said(node.right)
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def _is_t(node) -> bool:
    return isinstance(node, ast.Call) and getattr(node.func, "id", "") == "t" and len(node.args) >= 2


def wrong_words(file: Path, only_intro: bool = False) -> list[str]:
    out: list[str] = []
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        said, why = "", ""
        if isinstance(node, ast.Assign):   # titel_en, uitleg_en: the title of a page and the line under it
            names = {getattr(x, "id", "") for x in node.targets}
            said = _said(node.value) if names & {"titel_en", "uitleg_en"} else ""
            if "uitleg_en" in names and (said.endswith("?") or re.search(r"[.?!] ", said)):
                why = "a page has one line under its title"
        elif isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("Rij", "SchakelRij"):
            line = next((a for a in node.args[1:3] if _is_t(a) and "?" in _said(a.args[1])), None)
            if line is not None and not only_intro and _said(line.args[1]) != "Ready for anti-cheat?":
                said, why = _said(line.args[1]), "a row asks nothing"
        elif only_intro and isinstance(node, ast.Call) and getattr(node.func, "id", "") == "label" and node.args \
                and _is_t(node.args[0]):
            said = _said(node.args[0].args[1])
            if len(node.args) > 1 and _said(node.args[1]) in ("sub", "klein") and len(said) > 110:
                why = "longer than one line and a half"
        elif _is_t(node) and not only_intro:
            said = _said(node.args[1])
            if any(isinstance(a, ast.JoinedStr) and re.search(r"[A-Za-z]{2}", _said(a)) for a in node.args[:2]):
                why = "f-string in t(): it is not in the list of translations"
            elif _CHAT_NL.search(_said(node.args[0])):
                why = "chat (Dutch)"
        if said and not why:
            why = ("sign in, sign out" if _SIGN_IN.search(said) else "chat" if _CHAT.search(said)
                   else "BugOS is not a person" if _WE.search(said) else "")
        if why:
            out.append(f"{file.name}:{node.lineno}: {why}: {said[:90]!r}")
    return out


_wrong = [w for p in _PAGES for w in wrong_words(p)] + [w for p in _PROGRAMS for w in wrong_words(p, only_intro=True)]
klopt(len(_PAGES) > 25 and not _wrong,
      f"B296: the words of an OS on all pages of Settings: 'sign in', one short line, no advice and no f-string in t() "
      f"({len(_wrong)} are not)" + "".join(f"\n        {w}" for w in _wrong[:40]))

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
