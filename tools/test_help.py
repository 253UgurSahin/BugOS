#!/usr/bin/env python3
"""Test van 'Er werkt iets niet' (bugos-help): nakijken en repareren laten het venster nooit vastlopen.
Met nep-controles: er verandert niets aan je computer.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_help.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))
import bugos_ui  # noqa: E402

lader = importlib.machinery.SourceFileLoader("bugos_help", str(ROOT / "system_files" / "usr" / "bin" / "bugos-help"))
spec = importlib.util.spec_from_loader("bugos_help", lader)
bh = importlib.util.module_from_spec(spec)
lader.exec_module(bh)

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


gerepareerd: list = []


def trage_controle():
    time.sleep(1.5)
    return bh.Uitslag("Geluid", bh.PROBLEEM, "Het geluid staat uit.",
                      lambda: (time.sleep(1.5), gerepareerd.append(1)), "Zet aan")


# B003: zonder printer zegt lpstat -p "No destinations added." (exit 1); dat is geen printer.
_echt = (bh.draai, bh.bestaat)
bh.bestaat = lambda naam: True
antwoorden = {("-r",): (0, "scheduler is running\n"), ("-p",): (1, "lpstat: No destinations added.\n"),
              ("-e",): (0, "")}
bh.draai = lambda *cmd, **kw: antwoorden[cmd[1:]]
u = bh.controle_printer()
tekst = u.tekst.lower()
klopt(u.stand == bh.OK and u.repareer is not None and ("nog geen printer" in tekst or "no printer" in tekst),
      "printer: zonder printer 'nog geen printer toegevoegd', met de knop erbij")
antwoorden.update({("-p",): (0, "printer HP is idle.  enabled since Mon\n"), ("-e",): (0, "HP\n")})
u = bh.controle_printer()
klopt(u.stand == bh.OK and u.repareer is None, "printer: met een printer die klaarstaat 'Printer is klaar'")
# U090: "unknown" met een verbinding is geen "Geen verbinding".
antwoorden.update({("-t", "-f", "TYPE", "device"): (0, "wifi\nethernet\n"),
                   ("-t", "-f", "CONNECTIVITY", "general"): (0, "unknown\n"),
                   ("-t", "-f", "STATE", "general"): (0, "connected\n")})
u = bh.controle_internet()
klopt(u.stand == bh.OK, f"U090: internet 'unknown' maar wel verbonden: geen 'Geen verbinding' ({u.tekst})")
antwoorden[("-t", "-f", "STATE", "general")] = (0, "disconnected\n")
klopt(bh.controle_internet().stand == bh.PROBLEEM, "U090: internet 'unknown' en niet verbonden: wel 'Geen verbinding'")
# U174: een pc zonder wifi (aan een kabel): niet 'kies je wifi', wel 'zit de kabel erin?'.
antwoorden[("-t", "-f", "TYPE", "device")] = (0, "ethernet\nloopback\n")
u = bh.controle_internet()
klopt("kabel" in u.tekst or "cable" in u.tekst, f"U174: geen wifi in de computer: vraag naar de netwerkkabel ({u.tekst})")
antwoorden[("-t", "-f", "TYPE", "device")] = (0, "wifi\nethernet\n")
# U091: na 'Opnieuw verbinden' wachten tot er weer internet is, voor Hulp opnieuw kijkt.
_gedaan: list = []
bh.draai = lambda *cmd, **kw: (_gedaan.append(cmd), (0, ""))[1]
bh.herstart_netwerk()
klopt(_gedaan and _gedaan[-1][0] == "nm-online" and int(_gedaan[-1][-1]) <= 10, f"U091: na opnieuw verbinden wachten op het netwerk ({_gedaan[-1:]})")
# U092: Hulp kijkt niet online, dus zegt niet 'alles is bijgewerkt'.
import json as _json  # noqa: E402
for _modus in ("auto", "hand"):
    bh.draai = lambda *cmd, m=_modus, **kw: (0, _json.dumps({"deployments": [{"booted": True, "timestamp": 5}]})) \
        if cmd[0] == "rpm-ostree" else (0, m + "\n")
    u = bh.controle_updates()
    klopt(u.stand == bh.OK and "bijgewerkt" not in u.tekst and "up to date" not in u.tekst
          and ("herstart" in u.tekst or "restart" in u.tekst),
          f"U092: updates ({_modus}): zegt wat Hulp weet, niet 'alles is bijgewerkt' ({u.tekst})")
    if _modus == "hand":
        klopt("Winkel" not in u.tekst and "Store" not in u.tekst and u.repareer is not None,
              f"U100: zelf updaten: Hulp wijst naar 'Nu updaten' in Instellingen, niet naar de Winkel ({u.tekst})")
bh.draai, bh.bestaat = _echt

bh.CONTROLES = [trage_controle]
venster_ = {}
bugos_ui.uitvoeren = lambda app, w: venster_.setdefault("w", w) and 0  # niet blijven wachten: de test bestuurt het
bh.venster()
app = bugos_ui.QApplication.instance()
w = venster_["w"]

# The window's own title bar (design step 10): ≡ and "Help" on the left, minimize and close, no hairline; the page
# scrolls under it and keeps its big sentence.
from PySide6.QtCore import QPoint  # noqa: E402
w.show()
app.processEvents()
_bar = w.titlebar
_knoppen = [k.objectName() for k in _bar.window_buttons.buttons()]
klopt(isinstance(_bar, bugos_ui.TitleBar) and _bar.mapTo(w, QPoint(0, 0)) == QPoint(0, 0) and _bar.width() == w.width()
      and _bar.height() == 38 and not _bar.line, "title bar: on top, full width, 38 px, no hairline")
klopt(_bar.menu_button is w.k_menu and w.k_menu.menu_ is w.menu
      and w.k_menu.mapTo(w, QPoint(0, 0)).toTuple() == (8, 6) and _bar.title.text() in ("Hulp", "Help")
      and _bar.title.mapTo(w, QPoint(0, 0)).x() == 42,
      f"title bar: ≡ at x=8 with the Help menu, 'Help' 6 px after it ({_bar.title.mapTo(w, QPoint(0, 0)).x()})")
klopt(_knoppen == ["titlebar_min", "titlebar_close"], f"title bar: minimize and close, no maximize ({_knoppen})")
klopt(w.scroll.mapTo(w, QPoint(0, 0)).y() == 38 and w.kop.window() is w,
      "the page scrolls under the bar and keeps its own big sentence")
w.hide()   # the checks below run on the window as built, as before


def wacht(tot, seconden: float = 10) -> bool:
    eind = time.monotonic() + seconden
    while time.monotonic() < eind:
        app.processEvents()
        if tot():
            return True
        time.sleep(0.02)
    return False


begin = time.monotonic()
wacht(lambda: w.bezig, 2)
klopt(w.bezig and time.monotonic() - begin < 1.0, "nakijken: gebeurt op de achtergrond, het venster blijft reageren")
klopt(wacht(lambda: not w.bezig and w.laatste), "nakijken: daarna staat de uitslag in het venster")
klopt(w.kop.text().startswith(("1 ding", "1 thing")), "nakijken: '1 ding om naar te kijken'")
# D-13: opnieuw nakijken (zoals na 'Geluid aanzetten'): een rustige bezig-stand, niet het rode uitroepteken van de
# vorige keer met de oude zin eronder.
w.vul()
_chips = [w.chip_plek.itemAt(i).widget() for i in range(w.chip_plek.count())]
_chips = [c for c in _chips if c is not None and not c.isHidden() and c.parent() is not None]
klopt(w.bezig and w.kop.text() in ("Even kijken…", "Let me check…") and "Druk op de knop" not in w.sub.text()
      and "Press the button" not in w.sub.text() and len(_chips) == 1 and _chips[0].neutraal,
      f"D-13: tijdens het nakijken een neutrale bezig-stand ({w.kop.text()} | {w.sub.text()} | {len(_chips)})")
klopt(wacht(lambda: not w.bezig and w.laatste), "D-13: daarna weer de uitslag")

# Keyboard scrolling: PageDown and Down scroll the page, also when nothing in it has the focus (the scroll area takes
# no Tab stop); PageDown also when ≡ in the title bar has it (on a button the arrows move the focus, as in any Qt
# window). Home and End go to the top and the bottom.
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

w.show()
w.resize(620, 200)
app.processEvents()
_sb = w.scroll.verticalScrollBar()
_fw = app.focusWidget()
klopt(not isinstance(_fw, bugos_ui.BarButton),
      f"keyboard: the window does not start with the focus on ≡ ({type(_fw).__name__ if _fw else None})")
_res = []
for _doel in (w, w.k_menu):
    _sb.setValue(0)
    QTest.keyClick(_doel, Qt.Key.Key_Down)
    _na_down = _sb.value()
    _sb.setValue(0)
    QTest.keyClick(_doel, Qt.Key.Key_PageDown)
    _res.append((_na_down, _sb.value()))
QTest.keyClick(w, Qt.Key.Key_End)
_end = _sb.value()
QTest.keyClick(w, Qt.Key.Key_Home)
klopt(_sb.maximum() > 0 and 0 < _res[0][0] <= _res[0][1] and _res[1][1] > 0 and _end == _sb.maximum()
      and _sb.value() == 0,
      f"keyboard: PageDown, Down, End and Home scroll the page ({w.height()} px high: max {_sb.maximum()}, "
      f"{_res}, end {_end})")
w.hide()
knop = next(k for k in w.findChildren(bugos_ui.Knop) if k.text() == "Zet aan")
begin = time.monotonic()
knop.click()
klopt(time.monotonic() - begin < 0.5 and not knop.isEnabled(), "repareren: op de achtergrond, de knop zegt 'Bezig…'")
klopt(wacht(lambda: gerepareerd == [1] and not w.klusjes and not w.bezig, 15), "repareren: daarna opnieuw nagekeken")
w.close()

# U290: bluetooth uitgezet met de vliegtuigstand (geen Controller, wel een rfkill-schakelaar die uit staat):
# Hulp zegt 'staat uit' met een knop, niet 'geen bluetooth'.
import os  # noqa: E402
import tempfile as _tf  # noqa: E402

_sys = Path(_tf.mkdtemp())
(_sys / "class" / "rfkill" / "rfkill0").mkdir(parents=True)
(_sys / "class" / "rfkill" / "rfkill0" / "type").write_text("bluetooth\n")
(_sys / "class" / "rfkill" / "rfkill0" / "soft").write_text("1\n")
(_sys / "class" / "bluetooth").mkdir(parents=True)
_oud_sys = os.environ.get("BUGOS_SYS")
os.environ["BUGOS_SYS"] = str(_sys)
_echt2 = (bh.draai, bh.bestaat)
bh.draai = lambda *cmd, **kw: (1, "No default controller available")
bh.bestaat = lambda _p: True
_u = bh.controle_bluetooth()
bh.draai, bh.bestaat = _echt2
if _oud_sys is None:
    os.environ.pop("BUGOS_SYS", None)
else:
    os.environ["BUGOS_SYS"] = _oud_sys
klopt(_u.stand == bh.LET_OP and _u.repareer is not None,
      f"U290: bluetooth uit door de vliegtuigstand: 'staat uit' met een knop om hem aan te zetten ({_u.stand})")
klopt('start("bugos-settings", "wifi")' in (ROOT / "system_files/usr/bin/bugos-help").read_text()
      and 'start("bugos-settings", "wifi")' in (ROOT / "system_files/usr/bin/bugos-welcome").read_text()
      and 'Kies je wifi' in (ROOT / "system_files/usr/bin/bugos-help").read_text(),
      "U334: 'Wifi kiezen' in Hulp en Welkom opent de eenvoudige wifi-pagina van BugOS")
klopt("from bugos_config import bt_hardware" in (ROOT / "system_files/usr/bin/bugos-help").read_text(),
      "U297: Hulp haalt bt_hardware via bugos_config (anders mist bugos_config daarna de netwerkfuncties)")
klopt('start("bugos-files"' in (ROOT / "system_files/usr/bin/bugos-help").read_text(),
      "U291: 'Laat zien wat ruimte inneemt' opent BugOS Bestanden (niet Dolphin)")

# U237: 'schijf bijna vol' schrijft in het Nederlands een komma (1,5 GB), zoals de rest van BugOS.
from collections import namedtuple as _nt  # noqa: E402

_oud_du, _oud_t = bh.shutil.disk_usage, bh.t
# (GB van 1000 MB, zoals Bestanden: zie D-13.)
bh.shutil.disk_usage = lambda p: _nt("du", "total used free")(500 * 1000**3, 0, int(1.5 * 1000**3))
bh.t = lambda nl, en: nl
_u = bh.controle_opslag()
klopt("1,5 GB" in _u.tekst if hasattr(_u, "tekst") else "1,5 GB" in str(_u),
      f"U237: 'schijf bijna vol' schrijft 1,5 GB met een komma ({_u})")
# D-13: Hulp zei '46 GB vrij' en Bestanden '49 GB vrij' over dezelfde schijf (1024 tegen 1000). Nu net als Bestanden.
import bugos_drives as _bd13  # noqa: E402

_vrij13 = 49_300_000_000   # 49,3 GB = 45,9 GiB
bh.shutil.disk_usage = lambda p: _nt("du", "total used free")(120 * 1000**3, 0, _vrij13)
_u13 = bh.controle_opslag()
bh.shutil.disk_usage = lambda p: _nt("du", "total used free")(120 * 1000**3, 0, 9_540_000_000)
_u13b = bh.controle_opslag()
bh.shutil.disk_usage, bh.t = _oud_du, _oud_t
klopt("49 GB vrij" in _u13.tekst and _bd13.mooie_maat(_vrij13) == "49 GB" and "9,5 GB vrij" in _u13b.tekst,
      f"D-13: Hulp rekent de vrije ruimte zoals Bestanden (49 GB, niet 46; 9,5 GB) ({_u13.tekst} | {_u13b.tekst})")

# Graphics card: default, custom values (with Reset), or reset by the boot guard after a crash (with Open Settings).
import json as _json  # noqa: E402

_gpu_state = Path(_tf.mkdtemp())
os.environ["BUGOS_GPU_STATE"] = str(_gpu_state)
_oud_t2 = bh.t
bh.t = lambda nl, en: en
_g1 = bh.controle_videokaart()
(_gpu_state / "state.json").write_text(_json.dumps({"cards": {"0000:03:00.0": {"power_cap": 280}}}))
_g2 = bh.controle_videokaart()
(_gpu_state / "reset-notice").write_text("x\n")
_g3 = bh.controle_videokaart()
_report = bh.als_tekst([_g3])
bh.t = _oud_t2
os.environ.pop("BUGOS_GPU_STATE")
klopt(_g1.stand == bh.OK and _g1.tekst == "Default settings." and _g1.repareer is None,
      f"graphics card: untuned is 'Default settings.' without a button ({_g1.tekst})")
klopt(_g2.stand == bh.OK and _g2.tekst == "Custom settings." and _g2.repareer is bh.gpu_reset_all
      and _g2.repareer_tekst == "Reset to default", f"graphics card: tuned is 'Custom settings.' with Reset to default ({_g2.tekst})")
klopt(_g3.stand == bh.PROBLEEM and _g3.tekst == "Settings were reset after a crash." and _g3.repareer_tekst == "Open Settings",
      f"graphics card: after the guard reset, a problem with Open Settings ({_g3.tekst})")
klopt("Graphics card tuning: custom" in _report and '0000:03:00.0: {"power_cap": 280}' in _report
      and "reset after an unclean shutdown: yes" in _report and "kernel taint:" in _report,
      "graphics card: the text report has the values, the reset and the kernel taint")
klopt("controle_videokaart]" in (ROOT / "system_files/usr/bin/bugos-help").read_text()
      and bh.ICONEN.get("controle_videokaart") == "lijn:videokaart",
      "graphics card: Help checks it, with its own icon")

# The window: custom tuning is fine (under "things are fine"), but its "Reset to default" is one click away there.
w.show()
w.toon([_g2])
app.processEvents()
_card = w.blokken[-1]
_card.kop.setChecked(True)
app.processEvents()
_reset = [k for k in _card.findChildren(bugos_ui.Knop) if k.text() == "Reset to default"]
klopt(len(w.blokken) == 1 and len(_reset) == 1 and _reset[0].isVisible(),
      f"graphics card: custom settings unfolded show a 'Reset to default' button ({[k.text() for k in _reset]})")
_gedaan_gpu: list = []
bh.CONTROLES = []
w.toon([bh.Uitslag(_g2.naam, bh.OK, _g2.tekst, lambda: _gedaan_gpu.append(1), _g2.repareer_tekst)])
app.processEvents()
w.blokken[-1].kop.setChecked(True)
app.processEvents()
next(k for k in w.blokken[-1].findChildren(bugos_ui.Knop) if k.text() == "Reset to default").click()
klopt(wacht(lambda: _gedaan_gpu == [1] and not w.klusjes, 10), "graphics card: that button runs the reset")
w.close()

print(f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
