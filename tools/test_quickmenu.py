#!/usr/bin/env python3
"""Test of the quick menu (QuickMenu.qml) the Windows 11 way: the sound output list, the added buttons and edit mode.

  - the arrow next to the volume slider (only with more than one output) opens the list of outputs; a click sends
    'output <id>', the current one is marked, 'More volume settings' opens Settings > Sound;
  - the added buttons (airplane mode, mute mic, power mode, keep awake, Snip, hotspot, keyboard layout, Project,
    Accessibility, VPN) are only offered when the status says the computer can; each does its own thing;
  - edit mode: unpin badges, Add (the buttons you can add), drag or Ctrl+arrow keys to move, Done; the order goes to
    bugos-start-data as 'tiles'; no explanation line any more;
  - a failed action shows its short message, also under a list, and the list marks what is really in use again;
  - no name under a round button is cut off (Dutch, and Large text);
  - the keyboard goes along into a list and back, and never stays on a button that is hidden;
  - the hotspot password is one click away, not on screen.

QuickMenu.qml loads in a plain QQuickView with a made-up status (no Plasma needed).
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_quickmenu.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import Q_RETURN_ARG, QEventLoop, QMetaObject, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlExpression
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


def accessible(item: QQuickItem, what: str):
    """An attached Accessible property (name, description) of an item: the attached object is a child of the item."""
    for child in item.children():
        if child.metaObject().className() == "QQuickAccessibleAttached":
            return child.property(what)
    return None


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

    def slider_in(top: QQuickItem) -> QQuickItem | None:
        todo = [top]
        while todo:
            it = todo.pop()
            if it.property("stepSize") == 5:
                return it
            todo.extend(it.childItems())
        return None

    # ---------------------------------------------------------------- sound output
    arrow = item("outputPicker")
    check(arrow is not None and arrow.isVisible(), f"[{style}] output: an arrow next to the volume slider (3 outputs)")
    click(view, arrow)
    check(q.property("page") == "outputs" and item("listPage").isVisible() and not item("volume").isVisible()
          and item("pageTitle").property("text") == "Sound output",
          f"[{style}] output: the arrow turns the menu into the list 'Sound output'")
    rows = [item(f"row-{i}") for i in (51, 58, 77)]
    check(all(r is not None and r.isVisible() for r in rows) and rows[0].property("selected") is True
          and rows[1].property("selected") is False and js(rows[1].property("modelData"))["name"] == "LG ULTRAGEAR",
          f"[{style}] output: every output with its name, the current one marked")
    click(view, rows[1])
    check(sent == [("app_volumes", ""), ("output", "58")], f"[{style}] output: a click makes it the default ({sent})")
    rows = [item(f"row-{i}") for i in (51, 58, 77)]
    check(rows[1].property("selected") is True and rows[0].property("selected") is False,
          f"[{style}] output: the new choice shows at once")
    sent.clear()
    click(view, item("row-58"))
    check(sent == [], f"[{style}] output: clicking the current one again sends nothing ({sent})")
    q.setProperty("status", dict(BASE, outputs=[dict(o, default=o["id"] == 58) for o in OUTPUTS]))
    wait(50)
    check(q.property("pendingChoice") is None and item("row-58").property("selected") is True,
          f"[{style}] output: once the status says the same, it follows the status again")
    # A switch that fails (the device is gone): the answer still has the old default and a short message. The list
    # marks the old default again and shows the message, while it stays open.
    q.setProperty("status", dict(BASE))
    wait(50)
    sent.clear()
    click(view, item("row-77"))
    failed = dict(BASE, error="This sound device is no longer available.")
    q.setProperty("status", failed)
    wait(50)
    for _ in range(3):   # the refreshes every few seconds keep saying the same
        q.setProperty("status", dict(BASE))
        wait(30)
    check(sent == [("output", "77")] and item("row-51").property("selected") is True
          and item("row-77").property("selected") is False and q.property("pendingChoice") is None,
          f"[{style}] output: after a failed switch the list marks the real default again")
    check(q.property("page") == "outputs" and item("errorMessage").isVisible()
          and item("errorMessage").property("text") == "This sound device is no longer available.",
          f"[{style}] output: the message of a failed switch shows under the list")
    q.setProperty("errorText", "")
    more = item("moreSettings")
    check(more.isVisible() and more.property("contentItem").property("text") == "More volume settings",
          f"[{style}] output: 'More volume settings' under the list")
    click(view, more)
    check(opened == ["geluid"], f"[{style}] output: 'More volume settings' opens Settings > Sound ({opened})")
    opened.clear()
    click(view, item("back"))
    check(q.property("page") == "" and item("volume").isVisible(), f"[{style}] output: back to the buttons")
    q.setProperty("status", dict(BASE, outputs=OUTPUTS[:1]))
    wait(50)
    sent.clear()
    click(view, item("outputPicker"))
    check(sent == [("app_volumes", "")] and item("appVolumeEmpty").isVisible(), f"[{style}] app volume: read when the list opens; nothing plays ({sent})")
    q.setProperty("status", dict(BASE, app_volumes=[{"id": 7, "name": "Firefox", "icon": "firefox", "volume": 80},
                                                    {"id": 9, "name": "Music", "icon": "", "volume": 45}]))
    wait(50)
    slider = slider_in(item("app-0"))
    check(item("app-1").isVisible() and slider.property("value") == 80 and accessible(slider, "name") == "Firefox"
          and not item("appVolumeEmpty").isVisible(), f"[{style}] app volume: a slider for each app that plays")
    sent.clear()
    slider.forceActiveFocus()
    QTest.keyClick(view, Qt.Key.Key_Right)
    wait(250)
    check(sent == [("app_volume", "7:85")], f"[{style}] app volume: the slider sets that app ({sent})")
    q.setProperty("page", "")
    sent.clear()
    q.setProperty("status", dict(BASE))
    wait(50)

    sent.clear()
    slider_in(item("volume")).forceActiveFocus()
    QTest.keyClick(view, Qt.Key.Key_Right)
    wait(250)
    check(sent == [("volume", "45")], f"[{style}] volume: an arrow key goes one step from where it is (40), not from 0 ({sent})")

    # ---------------------------------------------------------------- edit mode
    sent.clear()
    check(item("aanpasUitleg") is None
          and not any("Click a button to hide it" in str(c.property("text") or "") for c in q.findChildren(QQuickItem)),
          f"[{style}] edit mode: the line 'Click a button to hide it or bring it back.' is gone")
    click(view, item("aanpassen"))
    check(q.property("bewerken") is True and item("unpin-niet_storen").isVisible()
          and item("unpin-wifi").isVisible() and item("addButton").isVisible() and not item("tandwiel").isVisible()
          and accessible(item("aanpassen"), "name") == "Done editing",
          f"[{style}] edit mode: an unpin badge on every button, Add, and Done")
    check(not item("tegel-airplane").isVisible() and not item("tegel-mic_mute").isVisible(),
          f"[{style}] edit mode: new buttons start hidden")
    add = js(q.property("addable"))
    check(add == ["airplane", "mic_mute", "power_mode", "keep_awake", "snip", "project", "accessibility"],
          f"[{style}] Add: only what this computer can do (no hotspot, keyboard layout, VPN or energy saver) ({add})")
    click(view, item("addButton"))
    check(q.property("page") == "add" and item("pageTitle").property("text") == "Add"
          and item("row-airplane").isVisible() and js(item("row-power_mode").property("modelData"))["name"] == "Power mode",
          f"[{style}] Add: the list of buttons you can add, by their own names")
    click(view, item("row-airplane"))
    check(sent == [("tiles", "wifi,bluetooth,niet_storen,donker,nachtlicht,spel,airplane")]
          and q.property("page") == "" and item("tegel-airplane").isVisible(),
          f"[{style}] Add: a click pins it at the end and returns to the buttons ({sent})")
    sent.clear()
    click(view, item("unpin-donker"))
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
    check(js(q.property("roundShown"))[:2] == ["spel", "niet_storen"]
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

    # ---------------------------------------------------------------- the keyboard
    # A button that hides itself hands the keyboard on. It stayed on the hidden button: nothing showed where you were, and a
    # screen reader said nothing (B211).
    TAB = Qt.FocusReason.TabFocusReason

    def at() -> str:
        """The name of the item that has the keyboard; '(hidden) ...' when you do not see it, '...(ring)' with a ring."""
        it = view.activeFocusItem()
        if it is None or it is view.contentItem():
            return "(nothing)"
        return ("" if it.isVisible() else "(hidden) ") + it.objectName() + (" (ring)" if it.property("visualFocus") else "")

    def press(key, times: int = 1) -> str:
        for _ in range(times):
            QTest.keyClick(view, key)
            wait(40)
        return at()

    QMetaObject.invokeMethod(q, "reset")
    tiles = ["wifi", "bluetooth", "power_mode", "accessibility"]
    q.setProperty("status", dict(BASE, tiles=tiles))
    wait(50)
    item("knop-power_mode").forceActiveFocus(TAB)
    went = [press(Qt.Key.Key_Return)]
    q.setProperty("status", dict(BASE, tiles=tiles, volume=45))   # the refresh every few seconds
    wait(50)
    went += [at(), press(Qt.Key.Key_Tab), press(Qt.Key.Key_Return)]
    q.setProperty("status", dict(BASE, tiles=tiles, power_mode="performance"))
    wait(50)
    went.append(at())
    check(went == ["row-balanced (ring)"] * 2 + ["row-performance (ring)"] * 3,
          f"[{style}] keyboard: Enter on Power mode goes to the mode that is on now, and stays on the row you choose ({went})")
    went = [press(Qt.Key.Key_Backtab, 3), press(Qt.Key.Key_Return)]
    item("knop-power_mode").forceActiveFocus(TAB)
    press(Qt.Key.Key_Return)
    QMetaObject.invokeMethod(q, "back", Q_RETURN_ARG("QVariant"))   # Escape in the shell
    went.append(at())
    check(went == ["back (ring)"] + ["knop-power_mode (ring)"] * 2,
          f"[{style}] keyboard: Back and Escape go to the button you came from ({went})")
    item("knop-accessibility").forceActiveFocus(TAB)
    q.setProperty("status", dict(BASE, tiles=tiles, accessibility=dict(BASE["accessibility"], sticky_keys=True)))
    wait(50)
    went = [press(Qt.Key.Key_Return), press(Qt.Key.Key_Return)]
    check(went == ["row-magnifier (ring)"] * 2,
          f"[{style}] keyboard: a list of switches starts at the first one, and stays there when you switch it ({went})")
    QMetaObject.invokeMethod(q, "reset")   # the menu closes with the list open
    wait(30)
    check(at() == "knop-accessibility (ring)", f"[{style}] keyboard: the next time the menu opens on a button that you see ({at()})")
    item("outputPicker").forceActiveFocus(TAB)
    q.setProperty("status", dict(BASE, tiles=tiles, outputs=[dict(o, default=o["id"] == 58) for o in OUTPUTS]))
    wait(50)
    went = [press(Qt.Key.Key_Return)]
    q.setProperty("status", dict(BASE, tiles=tiles, outputs=[OUTPUTS[0], OUTPUTS[2]]))   # that screen is off
    wait(50)
    went.append(at())
    q.setProperty("status", dict(BASE, tiles=tiles, outputs=OUTPUTS[:1]))   # the other one too: the arrow stays, for the apps
    wait(50)
    QMetaObject.invokeMethod(q, "back", Q_RETURN_ARG("QVariant"))
    went.append(at())
    check(went == ["row-58 (ring)", "row-51 (ring)", "outputPicker (ring)"],
          f"[{style}] keyboard: a sound output that goes away hands it on, and so does the arrow ({went})")
    q.setProperty("status", dict(BASE, tiles=tiles))
    wait(50)
    click(view, item("knop-power_mode"))
    went = [at()]
    click(view, item("back"))
    went.append(at())
    check(went == ["row-balanced", "knop-power_mode"], f"[{style}] with the mouse the same, without a ring in the list ({went})")
    # Edit mode: Add, and the unpin badges.
    item("aanpassen").forceActiveFocus(TAB)
    press(Qt.Key.Key_Return)
    item("addButton").forceActiveFocus(TAB)
    went = [press(Qt.Key.Key_Return), press(Qt.Key.Key_Return)]
    check(went == ["row-niet_storen (ring)", "addButton (ring)"],
          f"[{style}] keyboard: Add goes to the first button you can add, and back to Add ({went})")
    # Pinned now: wifi, bluetooth, power_mode, accessibility, niet_storen. Unpin the last three, from the first of them.
    item("unpin-accessibility").forceActiveFocus(TAB)
    went = [press(Qt.Key.Key_Return) for _ in range(3)]
    check(went == ["unpin-niet_storen (ring)", "unpin-power_mode (ring)", "aanpassen (ring)"],
          f"[{style}] keyboard: after Unpin you are at the next one, or the last, or Done ({went})")
    item("unpin-wifi").forceActiveFocus(TAB)
    QMetaObject.invokeMethod(q, "back", Q_RETURN_ARG("QVariant"))
    check(at() == "aanpassen (ring)" and not q.property("bewerken"),
          f"[{style}] keyboard: Escape out of edit mode goes to the pencil ({at()})")
    everything = ["wifi", "bluetooth", "niet_storen", "donker", "nachtlicht", "spel", "airplane", "mic_mute", "power_mode",
                  "keep_awake", "snip", "project"]
    QMetaObject.invokeMethod(q, "reset")
    q.setProperty("status", dict(BASE, tiles=everything))
    wait(50)
    item("aanpassen").forceActiveFocus(TAB)
    press(Qt.Key.Key_Return)
    item("addButton").forceActiveFocus(TAB)
    went = [press(Qt.Key.Key_Return), press(Qt.Key.Key_Return)]
    check(went == ["row-accessibility (ring)", "aanpassen (ring)"],
          f"[{style}] keyboard: nothing left to add: Done ({went})")
    sent.clear()

    # ---------------------------------------------------------------- the added buttons
    QMetaObject.invokeMethod(q, "reset")   # the menu closed: the next status counts again
    check(q.property("pendingTiles") is None, f"[{style}] closing the menu forgets an unconfirmed order")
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
    check(q.property("page") == "power_mode" and item("row-balanced").property("selected") is True,
          f"[{style}] Power mode: a small chooser with the current mode marked")
    click(view, item("row-performance"))
    check(sent == [("power_mode", "performance")], f"[{style}] Power mode: choose Performance ({sent})")
    # polkit said no: the old mode is marked again, with the message under the list.
    q.setProperty("status", dict(BASE, tiles=js(q.property("pinned")), error="Couldn't change the power mode."))
    wait(50)
    check(item("row-balanced").property("selected") is True and item("row-performance").property("selected") is False
          and item("errorMessage").isVisible(),
          f"[{style}] Power mode: a mode that could not be set is not shown as chosen, and the message shows")
    q.setProperty("errorText", "")
    q.setProperty("page", "")
    sent.clear()
    click(view, item("knop-project"))
    names = [js(item(f"row-{m}").property("modelData"))["name"] for m in ("pc", "duplicate", "extend", "second")]
    check(names == ["PC screen only", "Duplicate", "Extend", "Second screen only"]
          and item("row-extend").property("selected") is True,
          f"[{style}] Project: the four Win+P choices, the current one marked ({names})")
    click(view, item("row-duplicate"))
    check(sent == [("project", "duplicate")], f"[{style}] Project: Duplicate ({sent})")
    q.setProperty("page", "")
    sent.clear()
    click(view, item("knop-accessibility"))
    check(item("row-screen_reader") is None and item("row-large_text").isVisible(),
          f"[{style}] Accessibility: the switches of Easier to see (no screen reader without Orca)")
    click(view, item("row-large_text"))
    click(view, item("row-magnifier"))
    check(sent == [("accessibility", "large_text:aan"), ("accessibility", "magnifier:aan")]
          and item("row-large_text").property("selected") is True,
          f"[{style}] Accessibility: each row switches on or off ({sent})")
    q.setProperty("page", "")
    # KWin's (shortName, displayName, longName), with its own index for setLayout.
    layouts = {"current": 0, "layouts": [
        {"index": 0, "short": "us", "display": "", "name": "English (US, intl., with dead keys)", "label": "US"},
        {"index": 1, "short": "nl", "display": "", "name": "Dutch", "label": "NL"}]}
    vpn = {"connections": [{"id": "2222-bbbb", "name": "Office", "active": False}]}
    q.setProperty("status", dict(BASE, tiles=["keyboard", "vpn", "hotspot"], keyboard=layouts, vpn=vpn, hotspot=True,
                                 hotspot_info={"ssid": "Hotspot-bugos", "password": "secret12"}))
    wait(80)
    check(item("tegel-keyboard").isVisible() and item("tegel-vpn").isVisible()
          and item("tegel-hotspot").property("aan") is True,
          f"[{style}] keyboard layout, VPN and hotspot appear when the computer has them")
    kb = item("knop-keyboard")
    check(item("tegel-keyboard").property("tekst") == "US" and item("name-keyboard").property("truncated") is False
          and accessible(kb, "description") == "English (US, intl., with dead keys)",
          f"[{style}] keyboard layout: the button shows the short code (US), the full name is its description "
          f"({item('tegel-keyboard').property('tekst')!r})")
    q.setProperty("status", dict(q.property("status").toVariant() if hasattr(q.property("status"), "toVariant")
                                 else q.property("status"),
                                 keyboard={"current": 1, "layouts": [{"short": "us", "variant": "", "name": "English (US)"},
                                                                     {"short": "nl", "variant": "", "name": "Dutch"}]}))
    wait(50)
    check(item("tegel-keyboard").property("tekst") == "NL",
          f"[{style}] keyboard layout: from an older status without 'label', the short code in capitals")
    q.setProperty("status", dict(BASE, tiles=["keyboard", "vpn", "hotspot"], keyboard=layouts, vpn=vpn, hotspot=True,
                                 hotspot_info={"ssid": "Hotspot-bugos", "password": "secret12"}))
    wait(50)
    text = lambda: item("hotspotText").property("text")  # noqa: E731
    check(item("hotspotInfo").isVisible() and "Hotspot-bugos" in text() and "secret12" not in text()
          and item("showPassword").isVisible(),
          f"[{style}] hotspot: the network name while it is on, the password not on screen ({text()!r})")
    click(view, item("showPassword"))
    check("secret12" in text(), f"[{style}] hotspot: 'Show password' shows it ({text()!r})")
    QMetaObject.invokeMethod(q, "reset")
    wait(30)
    check("secret12" not in text(), f"[{style}] hotspot: hidden again the next time the menu opens")
    sent.clear()
    click(view, item("knop-keyboard"))
    check(js(item("row-0").property("modelData"))["name"] == "English (US, intl., with dead keys)",
          f"[{style}] keyboard layout: the list has the full names")
    click(view, item("row-1"))
    q.setProperty("page", "")
    click(view, item("knop-vpn"))
    click(view, item("row-2222-bbbb"))
    check(sent == [("keyboard", "1"), ("vpn", "2222-bbbb")], f"[{style}] keyboard layout and VPN from their lists ({sent})")
    # Connecting failed: the VPN is not marked as connected, and the message shows under the list.
    # B628: a '$' in them is just a '$' (in the text that JavaScript's replace() puts in, '$$' means '$' and '$&' what was there)
    q.setProperty("status", dict(BASE, tiles=["hotspot"], hotspot=True, hotspot_info={"ssid": "Jan $$ $&", "password": "Pa$$w0rd $' $&"}))
    seen = []
    for shown in (False, True):
        q.setProperty("showPassword", shown)
        wait(30)
        seen.append(text())
    q.setProperty("showPassword", False)
    check(seen == ["Hotspot: Jan $$ $&", "Password: Pa$$w0rd $' $&"], f"[{style}] B628: the hotspot's name and password as they are ({seen})")
    q.setProperty("status", dict(BASE, tiles=["keyboard", "vpn", "hotspot"], keyboard=layouts, vpn=vpn,
                                 error="Couldn't connect to Office."))
    wait(50)
    check(item("row-2222-bbbb").property("selected") is False and item("errorMessage").isVisible(),
          f"[{style}] VPN: a connection that failed is not shown as connected; the message shows under the list")
    q.setProperty("errorText", "")
    q.setProperty("page", "")
    q.setProperty("status", dict(BASE, error="Couldn't turn on the hotspot with this Wi-Fi adapter."))
    wait(50)
    check(item("errorMessage").isVisible() and "hotspot" in item("errorMessage").property("text"),
          f"[{style}] a short message when something did not work")

    # ---------------------------------------------------------------- the lists of Wi-Fi and Bluetooth
    NETWORKS = [{"id": "Home", "name": "Home", "strength": 90, "secure": True, "known": True, "connected": True},
                {"id": "Office", "name": "Office", "strength": 50, "secure": True, "known": True, "connected": False},
                {"id": "Cafe #2", "name": "Cafe #2", "strength": 20, "secure": True, "known": False, "connected": False},
                {"id": "Open", "name": "Open", "strength": 20, "secure": False, "known": False, "connected": False}]
    DEVICES = [{"id": "AA:01", "name": "Headphones", "icon": "audio-headset", "connected": True, "battery": 80},
               {"id": "AA:02", "name": "Mouse", "icon": "input-mouse", "connected": False, "battery": None}]
    q.setProperty("errorText", "")
    q.setProperty("status", dict(BASE))
    sent.clear()
    opened.clear()
    wait(50)
    click(view, item("pijl-wifi"))
    check(q.property("page") == "wifi" and sent == [("wifi_list", ""), ("wifi_list", "scan")] and not opened
          and "Searching" in item("listEmpty").property("text"),
          f"[{style}] Wi-Fi: the arrow opens the networks in the menu: what is known at once, then a search ({sent})")
    q.setProperty("status", dict(BASE, wifi_list=NETWORKS))
    wait(50)
    q.setProperty("status", dict(BASE))   # the next status has no list: the networks stay
    wait(50)
    lines = [js(item(f"row-{n['id']}").property("modelData")) for n in NETWORKS]
    check([x["detail"] for x in lines] == ["Connected", "Saved", "Secured", "Open network"]
          and [x["icon"].rsplit("-", 1)[1] for x in lines] == ["excellent", "good", "weak", "weak"] and item("row-Home").property("selected"),
          f"[{style}] Wi-Fi: each network with its strength and what a click does ({lines})")
    sent.clear()
    click(view, item("row-Office"))
    check(sent == [("wifi_connect", "Office")] and js(item("row-Office").property("modelData"))["detail"] == "Connecting…",
          f"[{style}] Wi-Fi: a click connects to a saved network, and the row says so ({sent})")
    click(view, item("row-Open"))
    check(len(sent) == 1, f"[{style}] Wi-Fi: one network at a time ({sent})")
    q.setProperty("status", dict(BASE, wifi_list=NETWORKS, error="Couldn't connect to Office."))
    wait(50)
    check(js(item("row-Office").property("modelData"))["detail"] == "Saved" and item("errorMessage").isVisible(),
          f"[{style}] Wi-Fi: it did not connect: the row says 'Saved' again, with the message")
    q.setProperty("errorText", "")
    sent.clear()
    click(view, item("row-Cafe #2"))
    check(opened == ["wifi#network=Cafe #2"] and not sent, f"[{style}] Wi-Fi: a network that needs a password opens Settings, which asks for it ({opened})")
    switch = item("radioSwitch")
    click(view, switch)
    check(sent == [("wifi", "uit")] and accessible(switch, "name") == "Wi-Fi", f"[{style}] Wi-Fi: on or off next to the title ({sent})")
    q.setProperty("status", dict(BASE, wifi=False))
    wait(50)
    check(item("listEmpty").property("text") == "Wi-Fi is off." and item("row-Home") is None, f"[{style}] Wi-Fi: off: no old networks")
    q.setProperty("page", "")
    q.setProperty("status", dict(BASE, bluetooth=True))
    sent.clear()
    wait(50)
    click(view, item("pijl-bluetooth"))
    q.setProperty("status", dict(BASE, bluetooth=True, bluetooth_list=DEVICES))
    wait(50)
    lines = [js(item(f"row-{d['id']}").property("modelData"))["detail"] for d in DEVICES]
    check(sent == [("bluetooth_list", "")] and lines == ["Connected · 80%", "Not connected"],
          f"[{style}] Bluetooth: your devices, with their battery ({sent}, {lines})")
    sent.clear()
    click(view, item("row-AA:01"))
    check(sent == [("bluetooth_disconnect", "AA:01")], f"[{style}] Bluetooth: a click on a connected device disconnects it ({sent})")
    q.setProperty("page", "")

    # An older bugos-start-data (no 'tiles', only 'verborgen'): the standard buttons minus the hidden ones.
    old = {k: v for k, v in BASE.items() if k != "tiles"}
    q.setProperty("status", dict(old, verborgen=["spel"]))
    wait(50)
    check(js(q.property("pinned")) == ["wifi", "bluetooth", "niet_storen", "donker", "nachtlicht"],
          f"[{style}] an older status without 'tiles' still works ({js(q.property('pinned'))})")
    # Escape in the shell goes back one step: back() from a list, then from edit mode.
    q.setProperty("bewerken", True)
    q.setProperty("page", "add")
    wait(30)
    back = [QMetaObject.invokeMethod(q, "back", Q_RETURN_ARG("QVariant")) for _ in range(3)]
    check(back == [True, True, False] and q.property("page") == "" and q.property("bewerken") is False,
          f"[{style}] Escape: first out of the list, then out of edit mode, then the menu closes ({back})")

    # ---------------------------------------------------------------- names under the round buttons
    # Every button pinned, in Dutch (the owner's language) and with Large text (KDE 12 pt: schaal 1.5): no name is
    # cut off ('Vliegtuigsta…'); a long word breaks over two lines instead. The Power mode button in power-saver and
    # the Energy saver button have different names.
    every = ["wifi", "bluetooth", "niet_storen", "donker", "nachtlicht", "spel", "airplane", "mic_mute", "power_mode",
             "energy_saver", "keep_awake", "snip", "hotspot", "keyboard", "project", "accessibility", "vpn"]
    full = dict(BASE, tiles=every, energy_saver=False, hotspot=False, keyboard=layouts, vpn=vpn,
                accessibility=dict(BASE["accessibility"], screen_reader=False))
    for dutch, scale in ((True, 1.0), (False, 1.5), (True, 1.5)):
        for mode in ("power-saver", "performance"):
            q.setProperty("nederlands", dutch)
            q.setProperty("schaal", scale)
            q.setProperty("status", dict(full, power_mode=mode))
            wait(60)
            labels = {w: item(f"name-{w}") for w in every[2:]}
            cut = [f"{w}={lab.property('text')!r}" for w, lab in labels.items()
                   if lab is None or not lab.isVisible() or lab.property("truncated") is not False
                   or lab.property("lineCount") > 2]
            check(not cut, f"[{style}] {'Dutch' if dutch else 'English'}, text x{scale}, {mode}: no name under a round "
                           f"button is cut off ({cut})")
    q.setProperty("nederlands", True)
    q.setProperty("schaal", 1.0)
    q.setProperty("status", dict(full, power_mode="power-saver", energy_saver=True))
    wait(50)
    plain = lambda w: item(f"tegel-{w}").property("tekst")  # noqa: E731
    check(plain("power_mode") != plain("energy_saver") and plain("energy_saver") == "Energiebesparing"
          and accessible(item("knop-airplane"), "name") == "Vliegtuigstand",
          f"[{style}] Dutch: Power mode in power-saver ({plain('power_mode')!r}) is not named like Energy saver; "
          f"the soft hyphens are only on screen")
    q.setProperty("nederlands", False)

    # ---------------------------------------------------------------- names from outside are plain text
    # A web page chooses the title of what plays. Shown as HTML, <img src=http://...> in it told that page when you open
    # the menu (B200). So every name that is not from BugOS is shown as it is, codes and all.
    CODE = "<b>x</b> & y"
    q.setProperty("status", dict(full, wifi_naam=CODE, hotspot=True, hotspot_info={"ssid": CODE, "password": CODE},
                                 media={"naam": "x", "titel": CODE, "artiest": CODE, "app": CODE, "kunst": "", "speelt": True},
                                 outputs=[dict(o, name=CODE, detail=CODE) for o in OUTPUTS],
                                 keyboard={"current": 0, "layouts": [dict(k, name=CODE, label=CODE) for k in layouts["layouts"]]},
                                 vpn={"connections": [{"id": "1", "name": CODE, "active": False}]}))
    seen, formatted = {}, []
    for where, wanted in (("", 5), ("outputs", 6), ("keyboard", 2), ("vpn", 1), ("password", 1)):
        q.setProperty("page", "" if where == "password" else where)
        q.setProperty("showPassword", where == "password")
        q.setProperty("errorText", CODE if where == "" else "")
        wait(50)
        todo = [q]
        while todo:
            it = todo.pop()
            todo.extend(it.childItems())
            if it.isVisible() and it.metaObject().indexOfProperty("textFormat") >= 0 and "<b>x</b>" in it.property("text"):
                seen[where] = seen.get(where, 0) + 1
                if not QQmlExpression(view.rootContext(), it, "textFormat === 0").evaluate()[0]:   # Text.PlainText
                    formatted.append(f"{where or 'menu'}: {it.objectName() or it.parentItem().objectName() or 'a label'}")
    check(not formatted and all(seen.get(w, 0) >= n for w, n in (("", 5), ("outputs", 6), ("keyboard", 2), ("vpn", 1), ("password", 1))),
          f"[{style}] a title or name from outside is shown as it is, never as HTML ({seen}; as HTML: {formatted})")

    # The player also chooses the cover, and a web page does that for a browser. QML reads any kind of picture to the end, however long
    # that takes. The shell looks first what it is: at a file (its own image://photo/) and at an answer from the internet (B638).
    covers = {}
    for photos, art in ((None, "file:///home/a%20b/cover.jpg"), (None, "https://localhost:1/cover.jpg"), ("file://", "file:///home/a%20b/cover.jpg")):
        if photos:   # Plasma has no image://photo/ (main.qml)
            q.setProperty("photos", photos)
        q.setProperty("status", dict(full, media={"naam": "x", "titel": "x", "artiest": "x", "app": "x", "kunst": art, "speelt": True}))
        wait(50)
        covers[photos, art] = item("mediaHoes").property("source").toString(QUrl.ComponentFormattingOption.FullyEncoded)
    check(list(covers.values()) == ["image://photo//home/a%20b/cover.jpg", "https://localhost:1/cover.jpg", "file:///home/a%20b/cover.jpg"],
          f"[{style}] the cover of what is playing is read by the shell itself ({list(covers.values())})")
    view.close()

# The glue: Plasma and the shell reset the menu when it closes, Escape goes back first; Settings says it is possible.
main = (UI / "main.qml").read_text(encoding="utf-8")
shell = (ROOT / "system_files/usr/share/bugos/shell/Shell.qml").read_text(encoding="utf-8")
check("root.fullRepresentationItem.reset()" in main and "snelMenu.reset()" in shell
      and "if (!snelMenu.back()) root.sluitAlles()" in shell,
      "glue: Plasma and the shell reopen the menu on its buttons; Escape in the shell goes back one step first")
# A read of the quick settings from before a change must not undo the change's answer (test_shell runs the shell's
# version); Plasma's glue reads and changes through the same two guarded functions.
check("zetKlaarBijLezen !== root.zetKlaar" in main and 'voerUit("bugos-start-data --snel")' not in main
      and "onZet: (wat, waarde) => root.snelZet(wat, waarde)" in main
      and '"--snel"], "snel")' not in shell and '"--zet"' not in shell.replace('startData(["--zet", wat', ""),
      "glue: Plasma and the shell drop a quick-settings read that started before a change was answered")
_taakbalk = (ROOT / "system_files/usr/lib/bugos/python/bugos_settings_taakbalk.py").read_text(encoding="utf-8")
_dock = _taakbalk[_taakbalk.index('"dock": ('):].split("\n")[0]
check("clock" not in _dock and "klok" not in _dock,
      f"Settings > Taskbar: the Dock caption does not say where the clock is; 'Clock and quick menu' decides ({_dock!r})")

print()
print("All good." if not errors else f"{errors} error(s).")
sys.exit(1 if errors else 0)
