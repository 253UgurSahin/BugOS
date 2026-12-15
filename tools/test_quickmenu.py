#!/usr/bin/env python3
"""Test of the quick menu (QuickMenu.qml) the Windows 11 way: the sound output list, the added buttons and edit mode.

  - the arrow next to the volume slider (only with more than one output) opens the list of outputs; a click sends
    'output <id>', the current one is marked, 'More volume settings' opens Settings > Sound;
  - the added buttons (airplane mode, mute mic, power mode, keep awake, Snip, hotspot, keyboard layout, Project,
    Accessibility, VPN) are only offered when the status says the computer can; each does its own thing;
  - edit mode: unpin badges, Add (the buttons you can add), drag or Ctrl+arrow keys to move, Done; the order goes to
    bugos-start-data as 'tiles'; no explanation line any more.

QuickMenu.qml loads in a plain QQuickView with a made-up status (no Plasma needed).
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_quickmenu.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QEventLoop, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "system_files/usr/share/plasma/plasmoids/org.bugos.quickmenu/contents/ui"
QML = UI / "QuickMenu.qml"
errors = 0


def check(condition: bool, what: str) -> None:
    global errors
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        errors += 1


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def centre(item: QQuickItem):
    return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()


def click(view: QQuickView, item: QQuickItem, button=Qt.MouseButton.LeftButton) -> None:
    QTest.mouseClick(view, button, Qt.KeyboardModifier.NoModifier, centre(item))
    wait(80)


def js(value) -> list | dict:
    """A QML property (a QJSValue for a JS array) as Python."""
    return value.toVariant() if hasattr(value, "toVariant") else value


OUTPUTS = [
    {"id": 51, "node": "alsa_output.analog", "name": "Speakers", "detail": "Ryzen HD Audio Controller",
     "kind": "speakers", "icon": "audio-speakers", "default": True},
    {"id": 58, "node": "alsa_output.hdmi", "name": "LG ULTRAGEAR", "detail": "HDMI / DisplayPort 1",
     "kind": "screen", "icon": "video-display", "default": False},
    {"id": 77, "node": "bluez_output.x", "name": "WH-1000XM5", "detail": "Bluetooth", "kind": "bluetooth",
     "icon": "audio-headset-bluetooth", "default": False},
]
BASE = {"wifi": True, "bluetooth": False, "spel": False, "donker": False, "nachtlicht": False, "volume": 40,
        "stil": False, "niet_storen": False, "verborgen": [],
        "tiles": ["wifi", "bluetooth", "niet_storen", "donker", "nachtlicht", "spel"],
        "outputs": OUTPUTS, "mic_mute": False, "airplane": False, "power_mode": "balanced", "energy_saver": None,
        "keep_awake": False, "snip": False, "hotspot": None, "keyboard": None,
        "project": {"mode": "extend", "screens": 2},
        "accessibility": {"magnifier": False, "large_text": False, "large_pointer": False, "sticky_keys": False,
                          "screen_reader": None},
        "vpn": None}

app = QGuiApplication(sys.argv)
for style in ("Basic", "Fusion"):
    os.environ["QT_QUICK_CONTROLS_STYLE"] = style
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeViewToRootObject)
    view.setSource(QUrl.fromLocalFile(str(QML)))
    check(not view.errors(), f"[{style}] the quick menu loads without errors {view.errors()[:1]}")
    q = view.rootObject()
    q.setProperty("nederlands", False)
    q.setProperty("status", dict(BASE))
    sent: list = []
    opened: list = []
    closed: list = []
    q.zet.connect(lambda what, value, s=sent: s.append((what, value)))
    q.open.connect(lambda what, o=opened: o.append(what))
    q.klaar.connect(lambda c=closed: c.append(True))
    view.show()
    wait(200)

    def item(name: str) -> QQuickItem:
        """By objectName, also inside Repeaters (their items are only in the visual tree, not the QObject tree)."""
        found = q.findChild(QQuickItem, name)
        if found is not None:
            return found
        todo = list(q.childItems())
        while todo:
            it = todo.pop()
            if it.objectName() == name:
                return it
            todo.extend(it.childItems())
        return None

    # ---------------------------------------------------------------- sound output
    arrow = item("uitgangKiezen")
    check(arrow is not None and arrow.isVisible(), f"[{style}] output: an arrow next to the volume slider (3 outputs)")
    click(view, arrow)
    check(q.property("pagina") == "geluid" and item("lijstPagina").isVisible() and not item("volume").isVisible()
          and item("paginaTitel").property("text") == "Sound output",
          f"[{style}] output: the arrow turns the menu into the list 'Sound output'")
    rows = [item(f"rij-{i}") for i in (51, 58, 77)]
    check(all(r is not None and r.isVisible() for r in rows) and rows[0].property("gekozen") is True
          and rows[1].property("gekozen") is False and rows[1].property("modelData")["naam"] == "LG ULTRAGEAR",
          f"[{style}] output: every output with its name, the current one marked")
    click(view, rows[1])
    check(sent == [("output", "58")], f"[{style}] output: a click makes it the default ({sent})")
    rows = [item(f"rij-{i}") for i in (51, 58, 77)]
    check(rows[1].property("gekozen") is True and rows[0].property("gekozen") is False,
          f"[{style}] output: the new choice shows at once")
    sent.clear()
    click(view, item("rij-58"))
    check(sent == [], f"[{style}] output: clicking the current one again sends nothing ({sent})")
    q.setProperty("status", dict(BASE, outputs=[dict(o, default=o["id"] == 58) for o in OUTPUTS]))
    wait(50)
    check(q.property("keuzeNu") is None and item("rij-58").property("gekozen") is True,
          f"[{style}] output: once the status says the same, it follows the status again")
    more = item("meerInstellingen")
    check(more.isVisible() and more.property("contentItem").property("text") == "More volume settings",
          f"[{style}] output: 'More volume settings' under the list")
    click(view, more)
    check(opened == ["geluid"], f"[{style}] output: 'More volume settings' opens Settings > Sound ({opened})")
    opened.clear()
    click(view, item("terug"))
    check(q.property("pagina") == "" and item("volume").isVisible(), f"[{style}] output: back to the buttons")
    q.setProperty("status", dict(BASE, outputs=OUTPUTS[:1]))
    wait(50)
    check(not item("uitgangKiezen").isVisible(), f"[{style}] output: no arrow with only one output")
    q.setProperty("status", dict(BASE))
    wait(50)

    # ---------------------------------------------------------------- edit mode
    sent.clear()
    check(item("aanpasUitleg") is None
          and not any("Click a button to hide it" in str(c.property("text") or "") for c in q.findChildren(QQuickItem)),
          f"[{style}] edit mode: the line 'Click a button to hide it or bring it back.' is gone")
    click(view, item("aanpassen"))
    check(q.property("bewerken") is True and item("losmaken-niet_storen").isVisible()
          and item("losmaken-wifi").isVisible() and item("toevoegen").isVisible() and not item("tandwiel").isVisible()
          and item("aanpassen").property("Accessible.name") != "",
          f"[{style}] edit mode: an unpin badge on every button, Add, and Done")
    check(not item("tegel-airplane").isVisible() and not item("tegel-mic_mute").isVisible(),
          f"[{style}] edit mode: new buttons start hidden")
    add = js(q.property("toeTeVoegen"))
    check(add == ["airplane", "mic_mute", "power_mode", "keep_awake", "snip", "project", "accessibility"],
          f"[{style}] Add: only what this computer can do (no hotspot, keyboard layout, VPN or energy saver) ({add})")
    click(view, item("toevoegen"))
    check(q.property("pagina") == "toevoegen" and item("paginaTitel").property("text") == "Add"
          and item("rij-airplane").isVisible() and item("rij-power_mode").property("modelData")["naam"] == "Power mode",
          f"[{style}] Add: the list of buttons you can add, by their own names")
    click(view, item("rij-airplane"))
    check(sent == [("tiles", "wifi,bluetooth,niet_storen,donker,nachtlicht,spel,airplane")]
          and q.property("pagina") == "" and item("tegel-airplane").isVisible(),
          f"[{style}] Add: a click pins it at the end and returns to the buttons ({sent})")
    sent.clear()
    click(view, item("losmaken-donker"))
    check(sent == [("tiles", "wifi,bluetooth,niet_storen,nachtlicht,spel,airplane")] and not item("tegel-donker").isVisible(),
          f"[{style}] edit mode: the badge unpins a button ({sent})")
    sent.clear()
    # Drag Game mode onto Do not disturb (the first round button): it takes that place.
    start, target = centre(item("knop-spel")), centre(item("knop-niet_storen"))
    QTest.mousePress(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    for step in range(1, 11):
        QTest.mouseMove(view, start + (target - start) * step / 10)
        wait(15)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, target)
    wait(100)
    check(sent == [("tiles", "wifi,bluetooth,spel,niet_storen,nachtlicht,airplane")],
          f"[{style}] edit mode: drag a button onto another to move it there ({sent})")
    check(js(q.property("rondeZichtbaar"))[:2] == ["spel", "niet_storen"]
          and item("tegel-spel").x() < item("tegel-niet_storen").x(),
          f"[{style}] edit mode: the grid shows the new order at once")
    sent.clear()
    item("knop-spel").forceActiveFocus()
    QTest.keyClick(view, Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier)
    wait(50)
    check(sent == [("tiles", "wifi,bluetooth,niet_storen,spel,nachtlicht,airplane")],
          f"[{style}] edit mode: Ctrl+Right moves the focused button one place ({sent})")
    sent.clear()
    click(view, item("knop-nachtlicht"))
    check(sent == [], f"[{style}] edit mode: a click on a button switches nothing ({sent})")
    click(view, item("aanpassen"))
    check(q.property("bewerken") is False and item("tandwiel").isVisible(), f"[{style}] Done: back to normal")

    # ---------------------------------------------------------------- the added buttons
    from PySide6.QtCore import Q_RETURN_ARG, QMetaObject  # noqa: E402
    QMetaObject.invokeMethod(q, "sluit")   # the menu closed: the next status counts again
    check(q.property("tegelsNu") is None, f"[{style}] closing the menu forgets an unconfirmed order")
    q.setProperty("status", dict(BASE, tiles=["wifi", "bluetooth", "airplane", "mic_mute", "power_mode", "keep_awake",
                                              "snip", "project", "accessibility", "hotspot", "vpn", "keyboard"]))
    wait(80)
    check(item("tegel-airplane").isVisible() and item("tegel-project").isVisible() and not item("tegel-hotspot").isVisible()
          and not item("tegel-vpn").isVisible() and not item("tegel-keyboard").isVisible(),
          f"[{style}] buttons: a pinned button this computer cannot do (hotspot, VPN, one keyboard layout) is not shown")
    sent.clear()
    click(view, item("knop-airplane"))
    click(view, item("knop-mic_mute"))
    click(view, item("knop-keep_awake"))
    check(sent == [("airplane", "aan"), ("mic_mute", "aan"), ("keep_awake", "aan")],
          f"[{style}] buttons: airplane mode, mute mic and keep awake switch on ({sent})")
    sent.clear()
    click(view, item("knop-snip"))
    check(sent == [("snip", "aan")] and closed == [True], f"[{style}] Snip: starts the Snipping Tool and closes the menu")
    opened.clear()
    click(view, item("knop-airplane"), Qt.MouseButton.RightButton)
    click(view, item("knop-power_mode"), Qt.MouseButton.RightButton)
    check(opened == ["wifi", "energie"], f"[{style}] buttons: right-click opens their settings page ({opened})")
    check(item("tegel-power_mode").property("tekst") == "Balanced" and item("tegel-power_mode").property("aan") is False,
          f"[{style}] Power mode: the button says the current mode")
    sent.clear()
    click(view, item("knop-power_mode"))
    check(q.property("pagina") == "power_mode" and item("rij-balanced").property("gekozen") is True,
          f"[{style}] Power mode: a small chooser with the current mode marked")
    click(view, item("rij-performance"))
    check(sent == [("power_mode", "performance")], f"[{style}] Power mode: choose Performance ({sent})")
    q.setProperty("pagina", "")
    sent.clear()
    click(view, item("knop-project"))
    names = [item(f"rij-{m}").property("modelData")["naam"] for m in ("pc", "duplicate", "extend", "second")]
    check(names == ["PC screen only", "Duplicate", "Extend", "Second screen only"]
          and item("rij-extend").property("gekozen") is True,
          f"[{style}] Project: the four Win+P choices, the current one marked ({names})")
    click(view, item("rij-duplicate"))
    check(sent == [("project", "duplicate")], f"[{style}] Project: Duplicate ({sent})")
    q.setProperty("pagina", "")
    sent.clear()
    click(view, item("knop-accessibility"))
    check(item("rij-screen_reader") is None and item("rij-large_text").isVisible(),
          f"[{style}] Accessibility: the switches of Easier to see (no screen reader without Orca)")
    click(view, item("rij-large_text"))
    click(view, item("rij-magnifier"))
    check(sent == [("accessibility", "large_text:aan"), ("accessibility", "magnifier:aan")]
          and item("rij-large_text").property("gekozen") is True,
          f"[{style}] Accessibility: each row switches on or off ({sent})")
    q.setProperty("pagina", "")
    layouts = {"current": 0, "layouts": [{"short": "us", "variant": "", "name": "English (US)"},
                                         {"short": "nl", "variant": "", "name": "Dutch"}]}
    vpn = {"connections": [{"id": "2222-bbbb", "name": "Office", "active": False}]}
    q.setProperty("status", dict(BASE, tiles=["keyboard", "vpn", "hotspot"], keyboard=layouts, vpn=vpn, hotspot=True,
                                 hotspot_info={"ssid": "Hotspot-bugos", "password": "secret12"}))
    wait(80)
    check(item("tegel-keyboard").isVisible() and item("tegel-keyboard").property("tekst") == "English (US)"
          and item("tegel-vpn").isVisible() and item("tegel-hotspot").property("aan") is True,
          f"[{style}] keyboard layout, VPN and hotspot appear when the computer has them")
    check(item("hotspotInfo").isVisible() and "Hotspot-bugos" in item("hotspotInfo").property("text")
          and "secret12" in item("hotspotInfo").property("text"),
          f"[{style}] hotspot: the network name and password while it is on")
    sent.clear()
    click(view, item("knop-keyboard"))
    click(view, item("rij-1"))
    q.setProperty("pagina", "")
    click(view, item("knop-vpn"))
    click(view, item("rij-2222-bbbb"))
    check(sent == [("keyboard", "1"), ("vpn", "2222-bbbb")], f"[{style}] keyboard layout and VPN from their lists ({sent})")
    q.setProperty("pagina", "")
    q.setProperty("status", dict(BASE, fout="Couldn't turn on the hotspot with this Wi-Fi adapter."))
    wait(50)
    check(item("foutMelding").isVisible() and "hotspot" in item("foutMelding").property("text"),
          f"[{style}] a short message when something did not work")

    # An older bugos-start-data (no 'tiles', only 'verborgen'): the standard buttons minus the hidden ones.
    old = {k: v for k, v in BASE.items() if k != "tiles"}
    q.setProperty("status", dict(old, verborgen=["spel"]))
    wait(50)
    check(js(q.property("vastgezet")) == ["wifi", "bluetooth", "niet_storen", "donker", "nachtlicht"],
          f"[{style}] an older status without 'tiles' still works ({js(q.property('vastgezet'))})")
    # Escape in the shell goes back one step: terug() from a list, then from edit mode.
    q.setProperty("bewerken", True)
    q.setProperty("pagina", "toevoegen")
    wait(30)
    back = [QMetaObject.invokeMethod(q, "terug", Q_RETURN_ARG("QVariant")) for _ in range(3)]
    check(back == [True, True, False] and q.property("pagina") == "" and q.property("bewerken") is False,
          f"[{style}] Escape: first out of the list, then out of edit mode, then the menu closes ({back})")
    view.close()

# The glue: Plasma and the shell reset the menu when it closes, Escape goes back first; Settings says it is possible.
main = (UI / "main.qml").read_text(encoding="utf-8")
shell = (ROOT / "system_files/usr/share/bugos/shell/Shell.qml").read_text(encoding="utf-8")
check("root.fullRepresentationItem.sluit()" in main and "snelMenu.sluit()" in shell
      and "if (!snelMenu.terug()) root.sluitAlles()" in shell,
      "glue: Plasma and the shell reopen the menu on its buttons; Escape in the shell goes back one step first")
_taakbalk = (ROOT / "system_files/usr/lib/bugos/python/bugos_settings_taakbalk.py").read_text(encoding="utf-8")
_card = _taakbalk[_taakbalk.index('("snelmenu", ("Snelmenu", "Quick menu"),'):][:400]
check("not possible yet" not in _card and "add, remove or move" in _card,
      f"Settings > Taskbar: the Quick menu card no longer says choosing buttons is not possible ({_card[40:200]!r})")

print()
print("All good." if not errors else f"{errors} error(s).")
sys.exit(1 if errors else 0)
