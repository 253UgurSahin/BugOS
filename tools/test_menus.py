#!/usr/bin/env python3
"""Test van het snelmenu (QML): de schuiven voor volume en helderheid sturen de waarde die je kiest.

Klikken op de balk, snel slepen en de pijltjestoetsen moeten de nieuwe waarde doorgeven (U060). Zonder Plasma:
QuickMenu.qml laadt in een gewone QQuickView, met nep-status.
Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_menus.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parent.parent
QML = ROOT / "system_files" / "usr" / "share" / "plasma" / "plasmoids" / "org.bugos.quickmenu" / "contents" / "ui" / "QuickMenu.qml"
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def wacht(ms: int) -> None:
    lus = QEventLoop()
    QTimer.singleShot(ms, lus.quit)
    lus.exec()


app = QGuiApplication(sys.argv)
for stijl in ("Basic", "Fusion"):
    os.environ["QT_QUICK_CONTROLS_STYLE"] = stijl
    v = QQuickView()
    v.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    v.setSource(QUrl.fromLocalFile(str(QML)))
    klopt(not v.errors(), f"[{stijl}] het snelmenu laadt zonder fouten {v.errors()[:1]}")
    v.resize(420, 600)
    v.show()
    root = v.rootObject()
    root.setProperty("status", {"wifi": True, "bluetooth": False, "spel": False, "donker": False, "volume": 40,
                                "stil": False, "niet_storen": False})
    gestuurd: list = []
    root.zet.connect(lambda wat, waarde, g=gestuurd: g.append((wat, waarde)))
    wacht(200)
    rij = root.findChild(QObject, "volume")
    schuif = next(c for c in rij.findChildren(QQuickItem) if "Slider" in c.metaObject().className())
    klopt(schuif.height() > 0, f"[{stijl}] de volumeschuif is te zien en aan te klikken (hoogte {schuif.height():.0f})")

    def punt(f: float):
        return schuif.mapToScene(QPointF(schuif.width() * f, schuif.height() / 2)).toPoint()

    # klikken op 80%
    QTest.mousePress(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(0.8))
    wacht(60)
    QTest.mouseRelease(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(0.8))
    wacht(400)
    klopt(gestuurd and gestuurd[-1][0] == "volume" and int(gestuurd[-1][1]) >= 70,
          f"[{stijl}] U060: klikken op de balk stuurt de nieuwe waarde ({gestuurd[-1:] })")
    # snel slepen naar 60%
    gestuurd.clear()
    QTest.mousePress(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(0.85))
    for f in (0.8, 0.75, 0.7, 0.65, 0.6):
        QTest.mouseMove(v, punt(f))
        wacht(20)
    QTest.mouseRelease(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(0.6))
    wacht(400)
    klopt(gestuurd and 50 <= int(gestuurd[-1][1]) <= 70, f"[{stijl}] U060: snel slepen stuurt waar je losliet ({gestuurd[-1:]})")
    # pijltje naar rechts
    gestuurd.clear()
    schuif.forceActiveFocus()
    voor = schuif.property("value")
    QTest.keyClick(v, Qt.Key.Key_Right)
    wacht(400)
    klopt(gestuurd and int(gestuurd[-1][1]) > voor, f"[{stijl}] U060: het pijltje stuurt de hogere waarde ({voor} -> {gestuurd[-1:]})")
    # U348: het scrollwieltje op de volumeschuif verandert het volume.
    gestuurd.clear()
    klopt(schuif.property("wheelEnabled") is True, f"[{stijl}] U348: het scrollwieltje werkt op de schuiven van het snelmenu")
    # U084: de lettergrootte volgt 'schaal' meteen (main.qml koppelt hem aan Kirigami.Theme, dat meteen meeverandert).
    _kop = next((c for c in root.findChildren(QQuickItem) if c.property("text") == "Bluetooth"), None)
    _voor = _kop.property("font").pixelSize() if _kop else 0
    root.setProperty("schaal", 1.5)
    wacht(50)
    _na = _kop.property("font").pixelSize() if _kop else 0
    root.setProperty("schaal", 1.0)
    klopt(_kop is not None and _na == round(_voor * 1.5), f"[{stijl}] U084: de letters groeien meteen mee met schaal ({_voor} -> {_na})")
    v.close()

# U064: in het startmenu lichten de recente bestanden ook op als je er met Tab op staat.
_start = (QML.parent.parent.parent.parent / "org.bugos.startmenu" / "contents" / "ui" / "StartMenu.qml").read_text(encoding="utf-8")
klopt("bregel.hovered || bregel.activeFocus" in _start, "U064: startmenu: een recent bestand met de toetsenbordfocus is te zien")

# U098: Enter in het startmenu opent de beste treffer, niet de eerste op het alfabet.
_sv = QQuickView()
_sv.setSource(QUrl.fromLocalFile(str(QML.parent.parent.parent.parent / "org.bugos.startmenu" / "contents" / "ui" / "StartMenu.qml")))
_sm = _sv.rootObject()
_app = lambda i, n, z: {"id": i, "pad": i, "naam": n, "soort": "app", "groep": "x", "uitleg": "", "icoon": "",  # noqa: E731
                        "zoek": f"{n} {z}".lower()}
_sm.setProperty("gegevens", {"apps": [
    _app("systemsettings.desktop", "All settings", "settings system kde"),
    _app("bugos-backup.desktop", "Backup", "files backup usb"),
    _app("org.kde.dolphin.desktop", "Dolphin (advanced)", "files explorer"),
    _app("bugos-files.desktop", "Files", "files explorer folders"),
    _app("bugos-settings.desktop", "Settings", "settings wifi bluetooth"),
    {"id": "instelling-wifi", "pad": "instelling:wifi", "naam": "Wi-Fi and internet", "soort": "instelling",
     "groep": "Settings", "uitleg": "", "icoon": "", "zoek": "wi-fi and internet wifi wlan"}], "favorieten": [], "recent": [], "gebruiker": {"naam": ""}})
_open: list = []
_sm.start.connect(lambda pad: _open.append(pad))
_veld = _sm.findChild(QObject, "zoekveld")
_uit = {}
for _w in ("settings", "files", "explorer", "wifi"):
    _veld.setProperty("text", _w)
    _sm.openEerste()
    _uit[_w] = _open[-1] if _open else None
# U268: Turkse İ en accenten: 'izleyici' vindt 'Sistem İzleyicisi', 'cafe' vindt 'Café'.
_apps = list(_sm.property("gegevens").toVariant()["apps"]) if hasattr(_sm.property("gegevens"), "toVariant") else list(_sm.property("gegevens")["apps"])
_apps += [_app("tr.desktop", "Sistem İzleyicisi", "sistem izleyicisi"), _app("cafe.desktop", "Café Bon", "cafe bon")]
_g = dict(_sm.property("gegevens").toVariant()) if hasattr(_sm.property("gegevens"), "toVariant") else dict(_sm.property("gegevens"))
_g["apps"] = _apps
_sm.setProperty("gegevens", _g)
_tr = {}
for _w in ("izleyici", "IZLEYICI", "İzleyici", "cafe", "café"):
    _veld.setProperty("text", _w)
    _open.clear()
    _sm.openEerste()
    _tr[_w] = _open[-1] if _open else None
klopt(_tr["izleyici"] == _tr["IZLEYICI"] == _tr["İzleyici"] == "tr.desktop" and _tr["cafe"] == _tr["café"] == "cafe.desktop",
      f"U268: zoeken in het startmenu vindt 'İzleyici' met 'izleyici' en 'Café' met 'cafe' ({_tr})")
# U280: de zoeksleutel van het startmenu (QML) is precies die van bugos-start-data (Python): ook ß, ς en kana.
import sys as _sys  # noqa: E402
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject  # noqa: E402

_sys.path.insert(0, str(QML.parents[6] / "lib" / "bugos" / "python"))
import bugos_base as _bb  # noqa: E402

_anders = []
for _w in ("größe", "Straße", "οδηγός", "İstanbul", "がぞう", "Café", "ﬁle", "Ǆ"):
    _qml = QMetaObject.invokeMethod(_sm, "zoeksleutel", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", _w))
    if _qml != _bb.zoeksleutel(_w):
        _anders.append((_w, _qml, _bb.zoeksleutel(_w)))
klopt(not _anders, f"U280: het startmenu en bugos-start-data maken dezelfde zoeksleutel (ß, ς, kana) ({_anders})")
klopt(_uit == {"settings": "bugos-settings.desktop", "files": "bugos-files.desktop", "explorer": "bugos-files.desktop",
               "wifi": "instelling:wifi"}, f"U098: Enter opent de beste treffer ({_uit})")
# B235: an app whose name starts with what you typed comes before any setting ("Chat" before "Chat mix"), and a setting only
# wins when its own name fits better. With the real apps of BugOS, the real pages and the real index of every setting.
import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402

_loader = importlib.machinery.SourceFileLoader("start_data_for_search", str(ROOT / "system_files/usr/bin/bugos-start-data"))
sys.dont_write_bytecode = True
_sd = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(_sd)
_sd.try_exec_ok = lambda program: True   # as with Steam installed: Steam Big Picture and Console mode are in Start too
_sd.hidden_pages = lambda: set()         # and with a headset, lights and a battery: every page of Settings is there
_before = _sm.property("gegevens")
_wrong, _own, _searched = {}, 0, 0
for _lang, _words in (("en", {"chat": "chat.desktop", "firefox": "firefox.desktop", "photos": "bugos-fotos.desktop",
                              "music": "bugos-muziek.desktop", "store": "bugos-store.desktop", "camera": "camera.desktop",
                              "steam": "steam.desktop", "chat mix": "instelling:headset#chat-mix", "wifi": "instelling:wifi",
                              "replay": "instelling:captures#store-the-replay-in", "big m": "instelling:zien#big-mouse-pointer",
                              "mod m": "instelling:privacydetails#mod-managers"}),
                      ("nl", {"chat": "chat.desktop", "firefox": "firefox.desktop", "foto's": "bugos-fotos.desktop",
                              "muziek": "bugos-muziek.desktop", "winkel": "bugos-store.desktop", "camera": "camera.desktop",
                              "steam": "steam.desktop", "chatmix": "instelling:headset#chat-mix", "wifi": "instelling:wifi",
                              "grote m": "instelling:zien#big-mouse-pointer"})):
    _sd.TAAL = _lang
    _bugos = [a for f in sorted((ROOT / "system_files/usr/share/applications").glob("*.desktop")) if (a := _sd.lees_desktop(f))]
    _installed = [_app(i, n, z) for i, n, z in (("chat.desktop", "Chat", "messages"), ("firefox.desktop", "Firefox", "web browser"),
                                                ("camera.desktop", "Camera", "photo video"), ("steam.desktop", "Steam", "games"))]
    _sm.setProperty("gegevens", {"apps": sorted(_bugos + _installed, key=lambda a: a["naam"].lower())
                                 + _sd.instellingen_apps() + _sd.instellingen_los(), "favorieten": [], "recent": [], "gebruiker": {"naam": ""}})
    _own += len(_bugos)
    # And the whole name of each app opens that app.
    for _w, _wanted in {**_words, **{a["naam"].lower(): a["id"] for a in _bugos}}.items():
        _open.clear()
        _veld.setProperty("text", _w)
        _sm.openEerste()
        _searched += 1
        if [p.rsplit("/", 1)[-1] for p in _open] != [_wanted.rsplit("/", 1)[-1]]:
            _wrong[f"{_lang}: {_w}"] = _open[0] if _open else None
_sm.setProperty("gegevens", _before)
klopt(_own > 40 and not _wrong, f"B235: Enter opens the app you type, also when a setting starts with the same word "
                                f"({_searched} words in English and Dutch; wrong: {_wrong})")
# B200: a name that is not from BugOS (an app, its own actions, a file, you) is shown as it is, never as HTML: a file named
# <img src=http://...> would fetch that address when you open Start.
from PySide6.QtQml import QQmlExpression  # noqa: E402

_CODE = "<b>x</b> & y"
_outside = dict(_app("code.desktop", _CODE, "code"), uitleg=_CODE, acties=[{"id": "a", "naam": _CODE}])
_labels: dict = {}


def _names_from_outside(where: str) -> None:
    """Note every label on the screen that has the text with codes, and if it takes them as HTML."""
    todo = [_sv.contentItem()]
    while todo:
        it = todo.pop()
        todo.extend(it.childItems())
        if it.isVisible() and it.metaObject().indexOfProperty("textFormat") >= 0 and "<b>x</b>" in str(it.property("text")):
            _labels.setdefault(where, []).append(QQmlExpression(_sv.rootContext(), it, "textFormat === 0").evaluate()[0])


_sm.setProperty("gegevens", {"apps": [_outside], "favorieten": [_outside], "gebruiker": {"naam": _CODE},
                             "recent": [{"naam": _CODE, "map": _CODE, "pad": "/x/y", "icoon": ""}]})
_sm.setProperty("belowPinned", "all")
_veld.setProperty("text", "")
_sv.show()
wacht(100)
_names_from_outside("the start page")
QMetaObject.invokeMethod(_sm, "toonAppMenu", Q_ARG("QVariant", _outside), Q_ARG("QVariant", _sm), Q_ARG("QVariant", 10),
                         Q_ARG("QVariant", 10), Q_ARG("QVariant", False))
wacht(100)
_names_from_outside("the menu of an app")
QMetaObject.invokeMethod(_sm, "terugNaarBegin")
_veld.setProperty("text", "code")
wacht(100)
_names_from_outside("the results of a search")
_veld.setProperty("text", "")
_sm.setProperty("belowPinned", "recent")
_sm.setProperty("gegevens", _before)
klopt(len(_labels.get("the start page", [])) >= 6 and len(_labels.get("the menu of an app", [])) > len(_labels["the start page"])
      and len(_labels.get("the results of a search", [])) >= 2 and all(all(v) for v in _labels.values()),
      f"B200: names from outside are plain text in Start ({ {k: f'{sum(v)} of {len(v)}' for k, v in _labels.items()} })")
# U205: typen zoekt ook als de focus niet in het zoekveld staat; U204: na 'Alle apps' staat de focus op de lijst.
_sv.show()
_sm.findChild(QObject, "zoekveld").setProperty("text", "")
_sm.setProperty("focus", True)
_sm.forceActiveFocus()
wacht(50)
QTest.keyClick(_sv, Qt.Key.Key_F)
QTest.keyClick(_sv, Qt.Key.Key_I)
wacht(50)
klopt(_sm.findChild(QObject, "zoekveld").property("text") == "fi",
      f"U205: typen in het startmenu zoekt, ook zonder focus in het zoekveld ({_sm.findChild(QObject, 'zoekveld').property('text')!r})")
# U223: een sneltoets (Ctrl+A) met de focus op een tegel is geen zoektekst.
_sm.findChild(QObject, "zoekveld").setProperty("text", "")
_sm.forceActiveFocus()
wacht(50)
QTest.keyClick(_sv, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
wacht(50)
klopt(_sm.findChild(QObject, "zoekveld").property("text") == "",
      f"U223: Ctrl+A in het startmenu typt niets in het zoekveld ({_sm.findChild(QObject, 'zoekveld').property('text')!r})")
# U349: met de pijltjes naar rij 3, dan terug in het zoekveld klikken: Enter opent wat gemarkeerd is (de eerste).
_veld2 = _sm.findChild(QObject, "zoekveld")
_veld2.setProperty("text", "s")
wacht(50)
_zl = _sm.findChild(QObject, "zoekLijst")
if _zl is not None:
    _zl.setProperty("currentIndex", 2)
    _zl.forceActiveFocus()
    wacht(20)
    _veld2.forceActiveFocus()
    wacht(20)
    klopt(_zl.property("currentIndex") == 0, f"U349: terug in het zoekveld staat de markering weer op wat Enter opent ({_zl.property('currentIndex')})")
else:
    klopt('onActiveFocusChanged: if (activeFocus && zoekLijst.count > 0) zoekLijst.currentIndex = 0' in _start,
          "U349: terug in het zoekveld staat de markering weer op wat Enter opent")
_sv.close()
for _m in ("org.bugos.startmenu", "org.bugos.quickmenu"):
    _mt = (QML.parent.parent.parent.parent / _m / "contents" / "ui" / "main.qml").read_text()
    klopt("onPressed: wasOpen = root.expanded" in _mt and "onClicked: root.expanded = !wasOpen" in _mt,
          f"U203: {_m}: nog eens op de knop klikken sluit het menu (gaat niet meteen weer open)")
klopt('snel.tr("Wifi", "Wi-Fi")' in QML.read_text(), "U206: de wifi-tegel heet in het Engels 'Wi-Fi'")

# U099: elk QML-type dat een plasmoid gebruikt, bestaat (een Qt-type, of een .qml-bestand ernaast). Na een hernoeming
# verwees main.qml naar "Snelmenu" (bestaat niet): dan laadt Plasma het hele snelmenu niet, en de tests hierboven
# (die QuickMenu.qml los laden) zagen dat niet.
import re  # noqa: E402

import PySide6  # noqa: E402

from PySide6.QtCore import QLibraryInfo  # noqa: E402

# Waar de QML-modules van Qt staan: in de pip-versie van PySide6 zitten ze in het pakket zelf (PySide6/Qt/qml), in
# BugOS (Fedora) bij de Qt van het systeem (/usr/lib64/qt6/qml). Vraag het Qt zelf, anders vond de test in het
# gebouwde beeld niets en meldde hij elk type (Timer, Rectangle...) als 'bestaat niet'.
_qml_mappen = {Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath)), Path(PySide6.__file__).parent / "Qt" / "qml"}
_qt_types = set()
for _f in (f for _m in _qml_mappen if _m.is_dir() for f in _m.rglob("*.qmltypes")):
    _qt_types.update(re.findall(r'exports: \[[^\]]*?"[\w./]+/(\w+) ', _f.read_text(errors="replace")))
    _qt_types.update(re.findall(r'"[\w./]+/(\w+) \d', _f.read_text(errors="replace")))
_plasma = {"PlasmoidItem"}   # van org.kde.plasma.plasmoid (niet in Qt zelf)
_mist = []
for _qmlbestand in sorted((QML.parent.parent.parent.parent).glob("org.bugos.*/contents/ui/*.qml")):
    _tekst = re.sub(r"//[^\n]*", "", _qmlbestand.read_text(encoding="utf-8"))
    _eigen = {q.stem for q in _qmlbestand.parent.glob("*.qml")} | set(re.findall(r"\bcomponent\s+(\w+)\s*:", _tekst))
    for _type in set(re.findall(r"(?<![\w.])([A-Z]\w*)\s*\{", _tekst)):
        if _type not in _qt_types and _type not in _eigen and _type not in _plasma:
            _mist.append(f"{_qmlbestand.parent.parent.parent.name}/{_qmlbestand.name}: {_type}")
klopt(len(_qt_types) > 100 and not _mist, f"U099: alle QML-types in de plasmoids bestaan ({_mist})")

# U135: in het start- en snelmenu is de toetsenbordfocus goed te zien (een rode rand), en Enter werkt op het tandwiel.
_sm_tekst = (QML.parent.parent.parent.parent / "org.bugos.startmenu" / "contents" / "ui" / "StartMenu.qml").read_text()
_qm_tekst = QML.read_text()
klopt("regel.activeFocus ? 2 : 0" in _sm_tekst and "ListView.view.currentIndex = i" in _sm_tekst,
      "U149: startmenu: de regel met de toetsenbordfocus licht op en is ook de gekozen regel (Enter opent die)")
klopt(_sm_tekst.count("activeFocus ? 2 : 0") >= 4 and "pijl.activeFocus ? 2 : 0" in _qm_tekst
      and "tandwiel.activeFocus ? 2 : 0" in _qm_tekst and _qm_tekst.count("Keys.onReturnPressed") >= 3,
      "U135: startmenu-tegels, -regels, -knoppen en de pijltjes en het tandwiel van het snelmenu tonen de focus")

_ui = QML.parent.parent.parent.parent
for _m in ("org.bugos.startmenu", "org.bugos.quickmenu"):
    _main = (_ui / _m / "contents" / "ui" / "main.qml").read_text(encoding="utf-8")
    klopt("schaal: Kirigami.Theme.defaultFont.pointSize" in _main, f"U084: {_m}: main.qml koppelt de letters aan Kirigami.Theme")

# ---------------------------------------------------------------- VM-test (A-02, A-05, A-06, A-17, B-23) ---
def klik(view: QQuickView, item: QQuickItem) -> None:
    """Echt klikken (muis) midden op een onderdeel, zoals de tester deed: dan telt wat er bovenop ligt."""
    p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
    wacht(80)


for stijl in ("Basic", "Fusion"):
    os.environ["QT_QUICK_CONTROLS_STYLE"] = stijl
    _qv = QQuickView()
    _qv.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    _qv.setSource(QUrl.fromLocalFile(str(QML)))
    _qv.resize(420, 640)
    _qv.show()
    _q = _qv.rootObject()
    # Een pc zoals in de VM: geen wifi-kaart en geen bluetooth (null), niet storen uit.
    _q.setProperty("status", {"wifi": None, "bluetooth": None, "spel": False, "donker": False, "volume": 40,
                              "stil": False, "niet_storen": False})
    _zet: list = []
    _geopend: list = []
    _q.zet.connect(lambda wat, waarde, g=_zet: g.append((wat, waarde)))
    _q.open.connect(lambda wat, g=_geopend: g.append(wat))
    wacht(200)
    # A-02 (step 6: round buttons have no arrow): right-clicking 'Do not disturb' opens Settings > Notifications
    # and does NOT switch it on.
    _nst = _q.findChild(QQuickItem, "knop-niet_storen")
    _p = _nst.mapToScene(QPointF(_nst.width() / 2, _nst.height() / 2)).toPoint()
    QTest.mouseClick(_qv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, _p)
    wacht(80)
    klopt(_geopend == ["meldingen"] and not _zet,
          f"[{stijl}] A-02: right-clicking 'Do not disturb' opens Notifications (open {_geopend}, zet {_zet})")
    # Product standard (2026-12, replaces A-02's grey tiles with a reason): what this computer does not have is not
    # shown at all. No Wi-Fi card and no Bluetooth: no Wi-Fi tile and no Bluetooth tile; the other buttons stay.
    klopt(not _q.findChild(QQuickItem, "tegel-wifi").isVisible()
          and not _q.findChild(QQuickItem, "tegel-bluetooth").isVisible()
          and not _q.findChild(QQuickItem, "largeTiles").isVisible()
          and _q.findChild(QQuickItem, "tegel-donker").isVisible()
          and not _q.findChild(QQuickItem, "waarom-donker").isVisible(),
          f"[{stijl}] no Wi-Fi and no Bluetooth in this computer: those tiles are hidden, not grey with a reason")
    # No Wi-Fi but internet over a cable (the VM, 2026-12-11): the tile says Ethernet, connected, and a click opens
    # the network settings instead of switching anything.
    _q.setProperty("status", {"wifi": None, "bluetooth": None, "spel": False, "donker": False, "volume": 40,
                              "stil": False, "niet_storen": False, "internet": "kabel"})
    wacht(100)
    _tw = _q.findChild(QQuickItem, "tegel-wifi")
    _geopend.clear()
    _zet.clear()
    klik(_qv, _q.findChild(QQuickItem, "knop-wifi"))
    klopt(_tw.property("tekst") == "Ethernet" and _tw.property("aan") is True
          and "internet" in _tw.property("onderTekst").lower() and _geopend == ["wifi"] and not _zet
          and _q.findChild(QQuickItem, "waarom-wifi").property("text") == _tw.property("onderTekst"),
          f"[{stijl}] cable: the tile says Ethernet, connected, and opens the network settings "
          f"({_tw.property('tekst')}, {_tw.property('onderTekst')}, open {_geopend}, zet {_zet})")
    # The icon follows too (it was set once while loading, and stayed the Wi-Fi fan: VM test 2026-12-12).
    _namen = [i.property("naam") for i in _tw.findChildren(QQuickItem) if i.property("naam")]
    klopt("bugos-internet" in _namen and "network-wireless" not in _namen,
          f"[{stijl}] cable: the tile shows the cable icon, not Wi-Fi ({_namen})")
    _q.setProperty("status", {"wifi": None, "bluetooth": None, "spel": False, "donker": False, "volume": 40,
                              "stil": False, "niet_storen": False})
    wacht(100)
    # De tegel zelf werkt nog gewoon (klikken = aan/uit), naast het pijltje.
    _zet.clear()
    klik(_qv, _q.findChild(QQuickItem, "knop-niet_storen"))
    klopt(_zet == [("niet_storen", "aan")], f"[{stijl}] A-02: op de tegel zelf klikken zet niet storen aan ({_zet})")
    _qv.close()

_smpad = QML.parent.parent.parent.parent / "org.bugos.startmenu" / "contents" / "ui" / "StartMenu.qml"
_v2 = QQuickView()
_v2.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
_v2.setSource(QUrl.fromLocalFile(str(_smpad)))
_s2 = _v2.rootObject()
_fav = [_app(f"app{i}.desktop", f"App {i}", "") for i in range(12)]
_s2.setProperty("gegevens", {"apps": [dict(a, groep=f"Groep {i % 5}") for i, a in enumerate(_fav * 3)],
                             "favorieten": _fav, "gebruiker": {"naam": "Test"},
                             "recent": [{"naam": "boodschappen.txt", "pad": "/tmp/b.txt", "map": "Documenten"}]})
# Zoals in Plasma (main.qml): het menu krijgt zijn eigen hoogte, op een scherm van 1280x800 hooguit 680.
_s2.setProperty("maxHoogte", 680)
wacht(100)
_hoog = _s2.property("implicitHeight")
_v2.resize(660, int(_hoog))
_v2.show()
wacht(200)
# A-05: 12 pinned apps and 'Recommended' are in view without scrolling in a menu of 1280x800 (the start page opens at
# the top; All apps follows below them on the same page).
_beg = _s2.findChild(QQuickItem, "begin")
_kopje = _beg.property("headerItem")
klopt(560 <= _hoog <= 680 and _kopje is not None and _kopje.height() <= _beg.height() + 1
      and _beg.property("contentY") == _beg.property("originY"),
      f"A-05: het startmenu is ruim (maar past op 1280x800) en Pinned en Recommended staan in beeld zonder scrollen "
      f"(menu {_hoog}, Pinned + Recommended {_kopje.height() if _kopje else 0:.0f} in {_beg.height():.0f})")
# B662: "All apps ›" is a pill (docs/BRAND.md), with its words in the middle. There was twice as much room on the right.
_pill = _s2.findChild(QQuickItem, "alleAppsKnop")
_words = [i for i in _pill.property("contentItem").childItems() if i.isVisible() and i.property("text")]
_left = _words[0].mapToItem(_pill, QPointF(0, 0)).x()
_right = _pill.width() - _words[-1].mapToItem(_pill, QPointF(_words[-1].width(), 0)).x()
klopt(abs(_left - _right) <= 1 and _pill.property("background").property("radius") == _pill.height() / 2,
      f"B662: 'All apps' is in the middle of its button, and the button is a pill (room {_left:.0f} and {_right:.0f}, corner "
      f"{_pill.property('background').property('radius')} of {_pill.height():.0f})")
# A-05: een keer gescrold? Bij het openen weer bovenaan.
_beg.setProperty("contentY", _beg.property("originY") + 300)
QMetaObject.invokeMethod(_s2, "terugNaarBegin")
wacht(50)
klopt(_beg.property("contentY") == _beg.property("originY"),
      "A-05: bij het openen staat de beginpagina weer bovenaan (geen afgeknipte rij)")
# A-06 and U204: "All apps ›" goes to All apps on the same page: its heading at the top, many rows at once
# (Windows: 8-10; the VM once showed ~3), and the keyboard focus on the list (the first app marked).
klik(_v2, _s2.findChild(QQuickItem, "alleAppsKnop"))
wacht(150)


def _rijen_in_beeld(lijst) -> list:
    """The rows of the start page's list that are (at least half) in view. A row is recognised by its own property
    'huidig' (Qt gives the delegate a generated type name); they are visual children of the contentItem."""
    boven, onder = lijst.property("contentY"), lijst.property("contentY") + lijst.height()
    return [c for c in lijst.property("contentItem").childItems()
            if isinstance(c.property("huidig"), bool) and c.height() > 0 and c.isVisible()
            and c.y() + c.height() / 2 >= boven and c.y() + c.height() / 2 <= onder]


_zichtbaar = _rijen_in_beeld(_beg)
_bk = _kopje.findChild(QQuickItem, "belowKop") if _kopje else None
_kop_y = _bk.mapToItem(_beg.property("contentItem"), QPointF(0, 0)).y() if _bk else 1e9
klopt(_beg.property("count") > 10 and len(_zichtbaar) >= 6 and abs(_kop_y - _beg.property("contentY")) <= 8,
      f"A-06: 'All apps' scrolls to its heading and shows at least 6 rows at once ({len(_zichtbaar)} rows, "
      f"heading at {_kop_y:.0f}, view at {_beg.property('contentY'):.0f})")
klopt(_beg.property("activeFocus") is True and _beg.property("currentIndex") == 0 and _s2.property("listRing") is False,
      "U204: after 'All apps' the keyboard focus is on the list, the first app marked (no red ring after a click)")
QMetaObject.invokeMethod(_s2, "terugNaarBegin")
wacht(50)
# A-17: het gebruikerstegeltje opent Instellingen > Account (de pagina 'inloggen') en sluit het menu.
_gestart: list = []
_dicht: list = []
_s2.start.connect(lambda pad, g=_gestart: g.append(pad))
_s2.sluiten.connect(lambda g=_dicht: g.append(True))
wacht(50)
klik(_v2, _s2.findChild(QQuickItem, "ikKnop"))
klopt(_gestart == ["instelling:inloggen"] and _dicht, f"A-17: klikken op jezelf in het startmenu opent Account ({_gestart})")
_v2.close()

# ---------------------------------------------------------- Start: All apps below Pinned (2026-12) ---
# The owner: "Start is pretty empty; maybe make it more customizable and/or show all apps below?" Below Pinned (and
# Recommended) Start now shows All apps on the same scrolling page, A to Z under letter headers (or as a grid), or the
# apps you used last, or nothing (belowPinned / allAppsView, set in Settings > Appearance > Taskbar).
# Later the owner: "show the last 10/15 used apps in Start instead of all apps": Recently used is the default now.
def _v(x):
    return x.toVariant() if hasattr(x, "toVariant") else x


def _letterkoppen(lijst) -> list:
    """The letter headers the list shows now (section delegates: they have the required property 'section')."""
    return sorted(c.property("text") for c in lijst.property("contentItem").childItems()
                  if c.property("section") is not None and c.isVisible())


def _focus_naam(view) -> str:
    f = view.activeFocusItem()
    return "" if f is None else (f.objectName() or f.metaObject().className())


_namen = ["Firefox", "Écran", "7-Zip", "zoom", "Anki", "Bestanden", "Calc", "Draw", "Edge", "Gimp", "Help", "Krita",
          "Muziek", "Notities", "Opslag", "Steam", "Terminal", "VLC", "Winkel", "Archief"]
_apps3 = [dict(_app(f"/x/a{i}.desktop", n, n.lower()), id=f"a{i}.desktop", acties=[], verwijder=f"org.x.A{i}",
               vastgezet=i < 3, op_taakbalk=False) for i, n in enumerate(_namen)]
_gegevens3 = {"apps": _apps3 + [{"id": "instelling-wifi", "pad": "instelling:wifi", "naam": "Wi-Fi", "soort": "instelling",
                                 "groep": "Settings", "uitleg": "", "icoon": "", "zoek": "wifi"}],
              "favorieten": _apps3[:3], "recent": [], "gebruiker": {"naam": "Test"}, "taakbalk_kan": True}
_v3 = QQuickView()
_v3.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
_v3.setSource(QUrl.fromLocalFile(str(_smpad)))
_s3 = _v3.rootObject()
klopt(_s3.property("belowPinned") == "recent" and _s3.property("shownBelow") == "recent"
      and _s3.property("recentAppsShown") == 2 * _s3.property("columns"),
      f"Start shows Recently used below Pinned by default, up to two rows of apps ({_s3.property('belowPinned')})")
_s3.setProperty("belowPinned", "all")
_s3.setProperty("nederlands", False)
_s3.setProperty("maxHoogte", 680)
_s3.setProperty("gegevens", _gegevens3)
wacht(100)
_v3.resize(660, int(_s3.property("implicitHeight")))
_v3.show()
wacht(200)
_b3 = _s3.findChild(QQuickItem, "begin")
_gestart3: list = []
_dicht3: list = []
_s3.start.connect(lambda pad, g=_gestart3: g.append(pad))
_s3.sluiten.connect(lambda g=_dicht3: g.append(True))
_rijen = _v(_s3.property("belowRows"))
_volgorde = [r["apps"][0]["naam"] for r in _rijen]
_letters = [r["letter"] for r in _rijen]
klopt(_volgorde[:4] == ["7-Zip", "Anki", "Archief", "Bestanden"] and _volgorde[-1] == "zoom"
      and _volgorde.index("Écran") == _volgorde.index("Edge") - 1 and len(_volgorde) == len(_namen),
      f"All apps below Pinned: every app (no Settings pages) from A to Z, digits first, 'Écran' with the E ({_volgorde})")
klopt(_letters[:3] == ["#", "A", "A"] and _letters[_volgorde.index("Écran")] == "E" and _letters[-1] == "Z"
      and {"#", "A", "B"} <= set(_letterkoppen(_b3)),
      f"All apps: letter headers (# for digits, É under E, z under Z) ({_letters})")
klopt(_s3.property("implicitHeight") == 680 and _b3.property("contentY") == _b3.property("originY"),
      f"with All apps the menu takes the height it may have, and opens at the top ({_s3.property('implicitHeight')})")
# The keyboard: Down from the search field to the first pinned app, arrows along Pinned, Down into the list,
# Up back to Pinned and to the search field.
_veld3 = _s3.findChild(QObject, "zoekveld")
QMetaObject.invokeMethod(_s3, "terugNaarBegin")
wacht(50)
QTest.keyClick(_v3, Qt.Key.Key_Down)
wacht(30)
_na_omlaag = _focus_naam(_v3)
QTest.keyClick(_v3, Qt.Key.Key_Right)
QTest.keyClick(_v3, Qt.Key.Key_Right)
wacht(30)
_na_rechts = _focus_naam(_v3)
QTest.keyClick(_v3, Qt.Key.Key_Down)
wacht(30)
klopt(_na_omlaag == "tegel0" and _na_rechts == "tegel2" and _b3.property("activeFocus") is True
      and _b3.property("currentIndex") == 0 and _s3.property("listRing") is True,
      f"keyboard: Down from search to the first pinned app, Right along Pinned, Down into All apps with the red ring "
      f"({_na_omlaag}, {_na_rechts}, row {_b3.property('currentIndex')})")
for _ in range(3):
    QTest.keyClick(_v3, Qt.Key.Key_Down)
wacht(30)
_gemarkeerd = _v(QMetaObject.invokeMethod(_s3, "currentBelowApp", Q_RETURN_ARG("QVariant")))
klopt(_b3.property("currentIndex") == 3 and _gemarkeerd and _gemarkeerd["naam"] == "Bestanden",
      f"keyboard: Down moves the mark through All apps ({_gemarkeerd and _gemarkeerd['naam']})")
# The Menu key on the marked app: its menu (Pin to Start, Pin to taskbar, Uninstall), Esc closes it, the list keeps
# the keyboard.
QTest.keyClick(_v3, Qt.Key.Key_Menu)
wacht(50)
_menu3 = _s3.findChild(QObject, "appMenu")
_regels3 = [r["tekst"] for r in _v(_s3.property("appMenuRegels"))]
klopt(_menu3.property("visible") is True and _v(_s3.property("appMenuApp"))["naam"] == "Bestanden"
      and {"Pin to Start", "Pin to taskbar", "Uninstall"} <= set(_regels3),
      f"keyboard: the Menu key on a row of All apps opens that app's menu ({_regels3})")
QTest.keyClick(_v3, Qt.Key.Key_Escape)
wacht(50)
klopt(_menu3.property("visible") is False and _b3.property("activeFocus") is True and not _dicht3,
      "keyboard: Esc closes the app's menu (not Start), the list keeps the keyboard")
# Typing in the list searches.
QTest.keyClick(_v3, Qt.Key.Key_K)
wacht(30)
klopt(_veld3.property("text") == "k" and _veld3.property("activeFocus") is True,
      f"keyboard: typing while All apps has the keyboard starts the search ({_veld3.property('text')!r})")
_veld3.setProperty("text", "")
# Up from the first row goes back to Pinned, Up again to the search field.
QMetaObject.invokeMethod(_s3, "focusList", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", 1))
wacht(30)
QTest.keyClick(_v3, Qt.Key.Key_Up)
wacht(30)
_terug = _focus_naam(_v3)
QTest.keyClick(_v3, Qt.Key.Key_Up)
wacht(30)
klopt(_terug == "tegel1" and _veld3.property("activeFocus") is True and _b3.property("contentY") == _b3.property("originY"),
      f"keyboard: Up from All apps goes back to Pinned (the same column), Up again to the search field ({_terug})")
# Enter opens the marked app; Escape closes Start.
QMetaObject.invokeMethod(_s3, "focusList", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", 0))
QTest.keyClick(_v3, Qt.Key.Key_Down)
QTest.keyClick(_v3, Qt.Key.Key_Return)
wacht(30)
klopt(_gestart3 == ["/x/a4.desktop"] and _dicht3, f"keyboard: Enter opens the marked app (Anki) and closes Start ({_gestart3})")
_dicht3.clear()
QMetaObject.invokeMethod(_s3, "focusList", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", 0))
QTest.keyClick(_v3, Qt.Key.Key_Escape)
wacht(30)
klopt(bool(_dicht3), "keyboard: Esc in All apps closes Start")
# Right-click a row of All apps: that app's menu (the same as everywhere in Start), the app does not start.
QMetaObject.invokeMethod(_s3, "terugNaarBegin")
_gestart3.clear()
_dicht3.clear()
klik(_v3, _s3.findChild(QQuickItem, "alleAppsKnop"))
wacht(100)
_rij0 = next(c for c in _b3.property("contentItem").childItems() if isinstance(c.property("huidig"), bool)
             and c.property("modelData") is not None and _v(c.property("modelData"))["apps"][0]["naam"] == "Anki")
_p0 = _rij0.mapToScene(QPointF(_rij0.width() / 2, _rij0.height() / 2)).toPoint()
QTest.mouseClick(_v3, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, _p0)
wacht(50)
_regels3 = [r["tekst"] for r in _v(_s3.property("appMenuRegels"))]
klopt(_menu3.property("visible") is True and _v(_s3.property("appMenuApp"))["naam"] == "Anki" and not _gestart3
      and _regels3 == ["Open", "Pin to Start", "Pin to taskbar", "Uninstall"],
      f"right-click on a row of All apps: Open, Pin to Start, Pin to taskbar, Uninstall; nothing starts ({_regels3})")
_vast3: list = []
_s3.vastzetten.connect(lambda i, aan, g=_vast3: g.append((i, aan)))
QMetaObject.invokeMethod(_s3, "kiesAppMenu", Q_ARG("QVariant", 1))
wacht(30)
klopt(_vast3 == [("a4.desktop", True)] and not _dicht3,
      f"right-click > Pin to Start pins it (the same path as the tiles); Start stays open ({_vast3})")
# bugos-start-data answers with the new data (Anki now a tile too): the page stays where you were, in All apps.
_plek = _b3.property("contentY") - _b3.property("originY")
_s3.setProperty("gegevens", dict(_gegevens3, favorieten=_apps3[:3] + [_apps3[4]]))
wacht(100)
klopt(abs(_b3.property("contentY") - _b3.property("originY") - _plek) <= 1 and _plek > 100,
      f"after pinning from All apps the page stays where you were ({_plek:.0f} from the top)")
_s3.setProperty("gegevens", _gegevens3)
wacht(50)
# The grid: rows of six tiles A to Z, no letter headers; the arrows move along the rows.
_s3.setProperty("allAppsView", "grid")
wacht(100)
_rijen = _v(_s3.property("belowRows"))
klopt([len(r["apps"]) for r in _rijen] == [6, 6, 6, 2] and _rijen[0]["apps"][0]["naam"] == "7-Zip"
      and not _letterkoppen(_b3),
      f"grid: All apps as rows of six tiles, A to Z, without letter headers ({[len(r['apps']) for r in _rijen]})")
QMetaObject.invokeMethod(_s3, "focusList", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", 4))
for _k in (Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Down):
    QTest.keyClick(_v3, _k)
wacht(30)
_gemarkeerd = _v(QMetaObject.invokeMethod(_s3, "currentBelowApp", Q_RETURN_ARG("QVariant")))
klopt(_b3.property("currentIndex") == 2 and _s3.property("gridColumn") == 0 and _gemarkeerd["naam"] == "Muziek",
      f"grid: Right past the end of a row goes on to the next row, Down keeps the column ({_gemarkeerd['naam']})")
_tegels = [t for c in _b3.property("contentItem").childItems() if isinstance(c.property("huidig"), bool)
           for t in c.childItems()[0].childItems()[0].childItems() if t.property("gemarkeerd") is True]
klopt(len(_tegels) == 1 and _v(_tegels[0].property("app"))["naam"] == "Muziek" and _tegels[0].property("ring") is True,
      f"grid: exactly the marked tile lights up, with the red ring ({[_v(t.property('app'))['naam'] for t in _tegels]})")
_s3.setProperty("allAppsView", "list")
# Recently used: the apps of recentApps that are installed, newest first, as tiles, at most two rows,
# without the apps that are pinned (those are right above); without any, a short line.
_s3.setProperty("belowPinned", "recent")
_s3.setProperty("recentApps", ["/x/a6.desktop", "/x/weg.desktop", "/x/a1.desktop"])
wacht(100)
_hoofd3 = _b3.property("headerItem")   # keep the wrapper: PySide drops its children's wrappers with it
_kop3 = _hoofd3.findChild(QQuickItem, "belowKop")
_rijen = _v(_s3.property("belowRows"))
klopt([[a["naam"] for a in r["apps"]] for r in _rijen] == [["Calc"]] and _kop3.property("text") == "Recently used"
      and not _letterkoppen(_b3),
      f"Recently used: the apps you opened last, still installed, and not pinned ({[[a['naam'] for a in r['apps']] for r in _rijen]})")
# Two rows: newest first, each app once, no Settings page, no app that is gone.
_veel = ["/x/a19.desktop", "instelling:wifi", "/x/a19.desktop", "/x/weg.desktop"] + [f"/x/a{i}.desktop" for i in range(19)]
_s3.setProperty("recentApps", _veel)
wacht(100)
_rijen = _v(_s3.property("belowRows"))
_namen12 = [a["naam"] for r in _rijen for a in r["apps"]]
klopt([len(r["apps"]) for r in _rijen] == [6, 6] and _namen12 == ["Archief", *_namen[3:14]],
      f"Recently used: two rows, newest first, each once, no Settings page, removed or pinned app ({_namen12})")
# The page opens at the top, with Pinned in view.
QMetaObject.invokeMethod(_s3, "terugNaarBegin")
wacht(100)
klopt(_s3.property("implicitHeight") <= 680 and _b3.property("contentHeight") <= _b3.height()
      and _b3.property("contentY") == _b3.property("originY") and _hoofd3.y() >= _b3.property("originY") - 1,
      f"Recently used with two full rows: Pinned and Recently used are in view at once, without scrolling "
      f"({_s3.property('implicitHeight')}, {_b3.property('contentHeight'):.0f} in {_b3.height():.0f})")
# "Remember the files you opened" off (Settings > Privacy; bugos-start-data: onthoud_recent): no apps either.
_s3.setProperty("gegevens", dict(_gegevens3, onthoud_recent=False))
wacht(100)
_leeg3 = _hoofd3.findChild(QQuickItem, "recentLeeg")
klopt(_b3.property("count") == 0 and _leeg3.isVisible() and "Privacy" in _leeg3.property("text"),
      f"Recently used while remembering is off (Privacy): no apps, a line says why ({_leeg3.property('text')!r})")
_s3.setProperty("gegevens", _gegevens3)
_s3.setProperty("recentApps", [])
wacht(50)
klopt(_b3.property("count") == 0 and _leeg3.isVisible()
      and _leeg3.property("text") == "Apps you open will appear here.",
      f"Recently used, nothing yet (a fresh install): a short line says what comes there ({_leeg3.property('text')!r})")
# The keyboard with nothing below Pinned yet: Down from the last pinned row stays there, Up goes back to search.
QMetaObject.invokeMethod(_s3, "terugNaarBegin")
wacht(50)
QTest.keyClick(_v3, Qt.Key.Key_Down)
wacht(30)
QTest.keyClick(_v3, Qt.Key.Key_Down)
wacht(30)
_na_leeg = _focus_naam(_v3)
QTest.keyClick(_v3, Qt.Key.Key_Up)
wacht(30)
klopt(_na_leeg == "tegel0" and _focus_naam(_v3) == "zoekveld" and _b3.property("currentIndex") == -1 and not _dicht3,
      f"keyboard with an empty Recently used: Down on the last pinned row stays on the tile, Up goes back to search "
      f"({_na_leeg}, {_focus_naam(_v3)})")
# "All apps ›" while Start shows something else: All apps for now; the next time Start opens, the setting again.
klik(_v3, _s3.findChild(QQuickItem, "alleAppsKnop"))
wacht(100)
klopt(_s3.property("shownBelow") == "all" and _b3.property("count") == len(_namen) and _kop3.property("text") == "All apps",
      f"'All apps ›' with Recently used chosen: All apps shows below Pinned ({_s3.property('shownBelow')})")
QMetaObject.invokeMethod(_s3, "terugNaarBegin")
wacht(50)
klopt(_s3.property("shownBelow") == "recent", "the next time Start opens it shows what you chose again (Recently used)")
# Nothing below Pinned: no heading, no list, the menu only as tall as it needs (at least the usual 640).
_s3.setProperty("belowPinned", "none")
wacht(100)
klopt(_b3.property("count") == 0 and not _kop3.isVisible() and _s3.property("implicitHeight") == 640,
      f"nothing below Pinned: no list and no heading, the usual height ({_s3.property('implicitHeight')})")
_s3.setProperty("belowPinned", "all")
# Big text (schaal 1.5): the rows and tiles grow with the letters and never overlap.
_s3.setProperty("schaal", 1.5)
QMetaObject.invokeMethod(_s3, "terugNaarBegin")
wacht(150)
_rijen_nu = sorted((c for c in _b3.property("contentItem").childItems() if isinstance(c.property("huidig"), bool)
                    and c.isVisible()), key=lambda c: c.y())
klopt(_rijen_nu and _rijen_nu[0].height() == 72
      and all(b.y() >= a.y() + a.height() for a, b in zip(_rijen_nu, _rijen_nu[1:])),
      f"big text: the rows of All apps grow (72 px) and do not overlap ({_rijen_nu[0].height() if _rijen_nu else 0})")
_s3.setProperty("schaal", 1.0)
# New data (each time Start opens, or after pinning) keeps the page at the top: Pinned growing does not push it away.
_g3 = dict(_gegevens3, favorieten=_apps3[:9])
_s3.setProperty("gegevens", _g3)
wacht(100)
klopt(_b3.property("contentY") == _b3.property("originY"),
      f"more pinned apps (a second row): the page stays at the top ({_b3.property('contentY')}, {_b3.property('originY')})")
if os.environ.get("BUGOS_MENUS_FOTO"):
    _v3.grabWindow().save(os.path.join(os.environ["BUGOS_MENUS_FOTO"], "start-all-apps.png"))
_v3.close()
# 2026-11 (gebruiker: "het snelmenu ziet er beun uit, maak het cleaner en meer instelbaar"): knoppen zoals Windows 11,
# met het potlood kies je welke je ziet; het luidsprekertje zet het geluid uit; nieuw: Nachtlampje.
for stijl in ("Basic", "Fusion"):
    os.environ["QT_QUICK_CONTROLS_STYLE"] = stijl
    _av = QQuickView()
    _av.setResizeMode(QQuickView.ResizeMode.SizeViewToRootObject)
    _av.setSource(QUrl.fromLocalFile(str(QML)))
    _a = _av.rootObject()
    _a.setProperty("status", {"wifi": True, "bluetooth": False, "spel": False, "donker": False, "nachtlicht": False,
                              "volume": 40, "stil": False, "niet_storen": False, "verborgen": ["spel"]})
    _av.show()
    _zet2: list = []
    _a.zet.connect(lambda wat, waarde, g=_zet2: g.append((wat, waarde)))
    wacht(150)
    klopt(_a.property("implicitWidth") <= 380 and _a.property("implicitHeight") <= 300,
          f"[{stijl}] het snelmenu is compact ({_a.property('implicitWidth'):.0f} x {_a.property('implicitHeight'):.0f})")
    klopt(not _a.findChild(QQuickItem, "tegel-spel").isVisible() and _a.findChild(QQuickItem, "tegel-nachtlicht").isVisible(),
          f"[{stijl}] een verborgen knop (Game-modus) staat er niet; Nachtlampje wel")
    klik(_av, _a.findChild(QQuickItem, "knop-nachtlicht"))
    klopt(_zet2 == [("nachtlicht", "aan")], f"[{stijl}] Nachtlampje aanzetten ({_zet2})")
    _zet2.clear()
    _volume_icoon = next(c for c in _a.findChild(QQuickItem, "volume").childItems()
                         if c.property("knopNaam") is None and c.property("checkable") is not None)
    klik(_av, _volume_icoon)
    klopt(_zet2 == [("stil", "aan")], f"[{stijl}] op het luidsprekertje klikken zet het geluid uit ({_zet2})")
    _zet2.clear()
    # Edit mode (the pencil, like Windows 11): the pinned buttons with an unpin badge; hidden ones wait under Add.
    # tools/test_quickmenu.py tests edit mode in full (Add, drag, order).
    klik(_av, _a.findChild(QQuickItem, "aanpassen"))
    wacht(50)
    klopt(_a.property("bewerken") is True and not _a.findChild(QQuickItem, "tegel-spel").isVisible()
          and _a.findChild(QQuickItem, "unpin-wifi").isVisible() and _a.findChild(QQuickItem, "addButton").isVisible()
          and not _a.findChild(QQuickItem, "volume").isVisible(),
          f"[{stijl}] edit mode: unpin badges and Add; a hidden button waits under Add; no sliders")
    klik(_av, _a.findChild(QQuickItem, "knop-wifi"))
    klik(_av, _a.findChild(QQuickItem, "unpin-wifi"))
    klopt(_zet2 == [("tiles", "bluetooth,niet_storen,donker,nachtlicht")],
          f"[{stijl}] edit mode: a click on a button switches nothing; its badge unpins it ({_zet2})")
    klik(_av, _a.findChild(QQuickItem, "aanpassen"))   # Klaar
    wacht(50)
    klopt(_a.property("bewerken") is False and not _a.findChild(QQuickItem, "tegel-wifi").isVisible()
          and _a.findChild(QQuickItem, "tegel-bluetooth").isVisible(),
          f"[{stijl}] after 'Done': Wi-Fi unpinned, Bluetooth still there")
    _av.close()

# B-23: het tandwiel en 'Instellingen openen' van het snelmenu sturen 'start' mee (dan gaat een open Instellingen
# naar de startpagina; zonder pagina bleef het staan waar het was).
_qmain = (QML.parent / "main.qml").read_text(encoding="utf-8")
klopt('wat === "instellingen" ? "start" : wat' in _qmain and "instelling:start" in _qmain
      and '"bugos-start-data --start instelling:")' not in _qmain,
      "B-23: het snelmenu opent Instellingen op de startpagina ('instelling:start')")

# Dark mode (2026-12, user: "icons black in dark mode is not logical"): in bugos-shell the line icons ask for the
# menu's text colour ('?kleur=', Pictogram in shell/src/main.cpp recolours them), so they are light on dark. The colour
# is in the URL, so switching between light and dark loads them again. App and file icons keep their own colours.
from PySide6.QtGui import QColor, QGuiApplication, QPalette  # noqa: E402

_oud_palet = QGuiApplication.palette()
_donker = QPalette(_oud_palet)
for _rol, _kl in ((QPalette.ColorRole.Window, "#1C1E24"), (QPalette.ColorRole.WindowText, "#EDEEF1"),
                  (QPalette.ColorRole.Base, "#1C1E24"), (QPalette.ColorRole.Text, "#EDEEF1")):
    _donker.setColor(_rol, QColor(_kl))


def _bronnen(pad: Path, eig: str, waarde) -> dict:
    v = QQuickView()
    v.setResizeMode(QQuickView.ResizeMode.SizeViewToRootObject)
    v.setSource(QUrl.fromLocalFile(str(pad)))
    v.rootObject().setProperty(eig, waarde)
    v.show()
    wacht(150)
    uit = {}
    alle, stapel_ = [], [v.rootObject()]
    while stapel_:   # visual children too: Repeater and Loader items are not QObject children
        it = stapel_.pop()
        alle.append(it)
        stapel_ += it.childItems()
    for it in alle:
        bron = it.property("source")
        if it.metaObject().className().startswith("QQuickImage") and bron and "image://icon/" in bron.toString():
            naam = bron.toString().split("image://icon/")[1]
            uit[naam.split("?")[0]] = naam
    v.close()
    return uit


QGuiApplication.setPalette(_donker)
wacht(50)
_qb = _bronnen(QML, "status", {"wifi": True, "bluetooth": False, "donker": True, "niet_storen": False,
                               "nachtlicht": False, "spel": False, "volume": 50, "stil": False, "batterij": 70})
_sb = _bronnen(_smpad, "gegevens", {"apps": [], "favorieten": [dict(_app("a.desktop", "A", "a"), icoon="bugos-files")],
                                    "recent": [], "gebruiker": {"naam": "T"}})
QGuiApplication.setPalette(_oud_palet)
klopt(_qb.get("network-bluetooth", "").endswith("?kleur=edeef1") and _qb.get("network-wireless", "").endswith("?fill=ffffff")
      and _qb.get("configure", "").endswith("?kleur=edeef1"),
      f"dark mode: quick menu line icons are drawn light, the icon on a red tile white ({_qb})")
klopt(_sb.get("system-lock-screen", "").endswith("?kleur=edeef1") and _sb.get("edit-find", "").endswith("?kleur=edeef1")
      and _sb.get("bugos-files", "").endswith("?kleur=edeef1"),
      f"dark mode: start menu line icons and app icons (line drawings without a tile) are drawn light ({_sb})")

# The media card (step 6): only when something plays; the three buttons send the action with the player's bus name;
# play/pause shows the new state at once; a click on the cover or title brings the player forward and closes the menu.
_mv = QQuickView()
_mv.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
_mv.setSource(QUrl.fromLocalFile(str(QML)))
_mv.resize(420, 640)
_mv.show()
_mq = _mv.rootObject()
_basis = {"wifi": True, "bluetooth": False, "spel": False, "donker": False, "volume": 40, "stil": False,
          "niet_storen": False, "media": None}
_mq.setProperty("status", _basis)
_mzet: list = []
_klaar: list = []
_mq.zet.connect(lambda wat, waarde, g=_mzet: g.append((wat, waarde)))
_mq.klaar.connect(lambda g=_klaar: g.append(True))
wacht(150)
_kaart = _mq.findChild(QQuickItem, "mediaKaart")
klopt(_kaart is not None and not _kaart.isVisible(), "media: no card when nothing plays")
_lied = {"naam": "org.mpris.MediaPlayer2.spotify", "app": "Spotify", "icoon": "", "titel": "Liedje",
         "artiest": "A, B", "kunst": "", "speelt": True, "kan": True, "volgende": True, "vorige": False,
         "naar_voren": True}
_mq.setProperty("status", dict(_basis, media=_lied))
wacht(150)
_titel = _mq.findChild(QQuickItem, "mediaTitel")
_sub = _mq.findChild(QQuickItem, "mediaArtiest")
_speel = _mq.findChild(QQuickItem, "mediaSpeel")
klopt(_kaart.isVisible() and _titel.property("text") == "Liedje" and _sub.property("text") == "A, B · Spotify"
      and _speel.property("label") in ("Pauze", "Pause"),
      f"media: the card shows the title, artist and player, and 'Pause' while it plays ({_sub.property('text')})")


def _drawn(item) -> list[str]:
    """The names of the icons in it."""
    own = [item.property("naam")] if isinstance(item.property("naam"), str) else []
    return own + [name for child in item.childItems() for name in _drawn(child)]


klopt("media-playback-pause" in _drawn(_speel), f"media: the button has its icon ({_drawn(_speel)})")
klopt(not _mq.findChild(QQuickItem, "mediaVorige").isEnabled() and _mq.findChild(QQuickItem, "mediaVolgende").isEnabled(),
      "media: 'previous' is grey when the player cannot go back")
klik(_mv, _speel)
klopt(_mzet[-1:] == [("media", "PlayPause:org.mpris.MediaPlayer2.spotify")]
      and _speel.property("label") in ("Afspelen", "Play"),
      f"media: play/pause goes to Spotify and shows 'Play' at once ({_mzet[-1:]})")
_mq.setProperty("status", dict(_basis, media=dict(_lied, speelt=False)))
wacht(80)
klopt(_mq.property("speeltNu") is None and _speel.property("label") in ("Afspelen", "Play"),
      "media: once the status says 'paused' the card follows the status again")
klik(_mv, _mq.findChild(QQuickItem, "mediaVolgende"))
klopt(_mzet[-1:] == [("media", "Next:org.mpris.MediaPlayer2.spotify")], "media: next goes to Spotify")
klik(_mv, _mq.findChild(QQuickItem, "mediaVorige"))
klopt(_mzet[-1:] == [("media", "Next:org.mpris.MediaPlayer2.spotify")], "media: a grey 'previous' does nothing")
klik(_mv, _titel)
klopt(_mzet[-1:] == [("media", "Raise:org.mpris.MediaPlayer2.spotify")] and _klaar == [True],
      "media: a click on the title brings the player forward and closes the menu")
_mq.setProperty("status", dict(_basis, media=dict(_lied, kan=False)))
wacht(80)
klopt(not _speel.isVisible() and _kaart.isVisible(), "media: a player that cannot be controlled: no buttons")
_mq.setProperty("bewerken", True)
wacht(50)
klopt(not _kaart.isVisible(), "media: not while choosing the buttons (pencil)")
_mv.close()
_qmain = (QML.parent / "main.qml").read_text(encoding="utf-8")
_shell = (ROOT / "system_files/usr/share/bugos/shell/Shell.qml").read_text(encoding="utf-8")
klopt("onKlaar: root.expanded = false" in _qmain and "onKlaar: root.sluitAlles()" in _shell,
      "media: Plasma and the shell both close the menu after 'bring forward'")

print(f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
