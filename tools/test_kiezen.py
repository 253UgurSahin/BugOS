#!/usr/bin/env python3
"""Test van Openen en Opslaan als (bugos-kiezen en bugos-portal): de regels (filters, namen, de map waar we
beginnen), het venster zelf (openen, meer tegelijk, een map kiezen, opslaan, vervangen, de soort erachter), en de hele
weg over D-Bus: een app vraagt, ons venster antwoordt; loopt ons venster vast, dan neemt KDE het over.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_kiezen.py

Het D-Bus-deel heeft een python met python3-gi nodig (op de bouwstraat: dezelfde python3). Heeft deze python geen gi,
geef er dan een met BUGOS_GI_PYTHON=/usr/bin/python3.12. Zonder dbus-daemon of gdbus slaat de test dat deel over.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
TMP = Path(tempfile.mkdtemp(prefix="bugos-kiezen-test-"))
THUIS = TMP / "thuis"
os.environ.pop("LC_ALL", None)
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), LANG="nl_NL.UTF-8", LC_CTYPE="C.UTF-8",
                  LANGUAGE="nl", XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(PY), BUGOS_MEERDERE="1",
                  BUGOS_THEMA="licht", BUGOS_LSBLK=str(ROOT / "tools/screenshots/no-drives.json"))
os.environ.pop("BUGOS_KIEZEN", None)
sys.path.insert(0, str(PY))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


for m in ("Documents", "Pictures", "Desktop", "Downloads", "Music", "Videos"):
    (THUIS / m).mkdir(parents=True, exist_ok=True)
DOC = THUIS / "Documents"
(DOC / "Recepten").mkdir()
for n in ("Brief.odt", "Begroting.ods", "Notities.txt", "FOTO.PNG", "Mijn foto.jpg"):
    (DOC / n).write_text("x", encoding="utf-8")

import bugos_kiezen as bk  # noqa: E402


def tt(nl: str, _en: str) -> str:
    return nl


# ------------------------------------------------------------------ 1. de regels
print("== 1. regels")
v = bk.schoon_verzoek({"soort": "raar", "meer": "ja", "filters": [["", [[0, "*.png"]]], ["kapot"], ["Leeg", []]],
                       "filter": 7, "keuzes": [["enc", "Codering", [["utf8", "UTF-8"]], "utf8"], ["x"]],
                       "naam": "a\x00b", "bestanden": ["/etc/passwd", "../Brief.odt"]})
klopt(v["soort"] == "openen", "een onbekende soort wordt 'openen'")
klopt(v["filters"] == [["*.png", [[0, "*.png"]]]], "kapotte filters vallen weg; zonder naam heet een filter naar zijn patroon")
klopt(v["filter"] is None, "een filter-nummer dat niet bestaat telt niet")
klopt(len(v["keuzes"]) == 1 and v["keuzes"][0][0] == "enc", "kapotte keuzes vallen weg")
klopt(v["naam"] == "ab", "een 0-teken in een naam verdwijnt")
klopt(v["meer"] is True, "meer tegelijk mag bij openen")
klopt(bk.schoon_verzoek({"soort": "opslaan", "meer": True})["meer"] is False, "meer tegelijk telt niet bij opslaan")
klopt(bk.schoon_verzoek({"soort": "opslaan_meer", "bestanden": ["/x/a.txt", "b.txt"]})["bestanden"] == ["a.txt", "b.txt"],
      "opslaan_meer: alleen de namen van de bestanden (geen mappen ervoor)")
klopt(bk.schoon_verzoek({"soort": "opslaan_meer"})["soort"] == "opslaan", "opslaan_meer zonder bestanden wordt opslaan")

klopt(bk.soort_tekst(bk.leeg_verzoek("opslaan"), tt) == ("Opslaan als", "Opslaan"), "standaard: 'Opslaan als' / 'Opslaan'")
klopt(bk.soort_tekst({**bk.leeg_verzoek(), "map_kiezen": True}, tt) == ("Map kiezen", "Deze map kiezen"), "map kiezen")
klopt(bk.soort_tekst({**bk.leeg_verzoek(), "titel": "Invoegen", "knop": "_Invoegen"}, tt) == ("Invoegen", "Invoegen"),
      "de titel en knop van de app tellen, zonder het sneltoets-streepje van GTK")
klopt(bk._zonder_sneltoets("&Save && Close") == "Save & Close", "Qt-sneltoets weg, && blijft één &")

png = ["Afbeeldingen", [[0, "*.png"], [1, "image/jpeg"]]]
mime = {"Mijn foto.jpg": ["image/jpeg"], "x.odt": ["application/vnd.oasis.opendocument.text", "application/zip"]}
mime_van = lambda n: mime.get(n, [])  # noqa: E731
klopt(bk.past("FOTO.PNG", png), "*.png past ook bij FOTO.PNG (hoofdletters van een camera)")
klopt(bk.past("Mijn foto.jpg", png, mime_van), "een MIME-regel past (image/jpeg)")
klopt(not bk.past("Mijn foto.jpg", png), "zonder MIME-opzoeker telt de MIME-regel niet mee")
klopt(not bk.past("Brief.odt", png, mime_van), "een .odt past niet bij Afbeeldingen")
klopt(bk.past("Recepten", png, mime_van, is_map=True), "een map past altijd (anders kom je nergens)")
klopt(bk.past("x.odt", ["Zip", [[1, "application/zip"]]], mime_van), "een soort die ervan afstamt past ook")
klopt(bk.past("x.odt", ["Alles", [[1, "application/*"]]], mime_van), "application/* past bij een .odt")
klopt(bk.past("wat dan ook", ["Alles", [[0, "*"]]]), "'*' past bij alles")
klopt(bk.extensie_van(png) == ".png", "de soort van een filter: .png")
klopt(bk.extensie_van(["Foto's", [[1, "image/*"]]]) == "", "image/* geeft geen eenduidige soort")
klopt(bk.met_extensie("Vakantie", png) == "Vakantie.png", "'Vakantie' + PNG = 'Vakantie.png'")
klopt(bk.met_extensie("Vakantie.png", png) == "Vakantie.png", "'Vakantie.png' blijft zo")
klopt(bk.met_extensie("Vakantie.jpg", png) == "Vakantie.jpg", "zelf een soort getypt: die blijft")
klopt(bk.met_extensie("Versie 2.1", png) == "Versie 2.1.png", "'Versie 2.1' is geen soort: .png erachter")
klopt(bk.met_extensie("Brief", None) == "Brief", "zonder filter blijft de naam zo")

klopt(bk.naam_fout("", tt) != "" and bk.naam_fout("a/b", tt) != "" and bk.naam_fout("..", tt) != "",
      "leeg, met / of alleen punten mag niet")
klopt(bk.naam_fout("x" * 256, tt) != "", "te lang mag niet")
klopt(bk.naam_fout("Brief aan oma.odt", tt) == "", "een gewone naam mag")
klopt(bk.getypt_pad("Brief.odt", DOC) is None, "een gewone naam is geen pad")
klopt(bk.getypt_pad("~/Pictures", DOC) == THUIS / "Pictures", "~/Pictures is een pad")
klopt(bk.getypt_pad("../Pictures/x.png", DOC) == THUIS / "Pictures/x.png", "../ telt vanaf de map waar je bent")

klopt(bk.uri_van("/home/bugie/Mijn foto #1.png") == "file:///home/bugie/Mijn%20foto%20%231.png",
      "uri: spaties en # worden %20 en %23")
klopt(bk.pad_van_uri(bk.uri_van("/tmp/één ß.txt")) == "/tmp/één ß.txt", "uri en terug (é, ß)")
klopt(bk.pad_van_uri("https://example.com/x") == "", "een web-adres is geen bestand")
klopt(bk.stam_lengte("Brief.odt") == 5 and bk.stam_lengte("archief.tar.gz") == 7 and bk.stam_lengte(".bashrc") == 7,
      "bij opslaan is alleen de naam gekozen, niet de soort (ook .tar.gz)")

klopt(bk.begin_map(bk.leeg_verzoek(), DOC) == DOC, "zonder iets: Documenten")
klopt(bk.begin_map({**bk.leeg_verzoek(), "map": str(THUIS / "Pictures")}, DOC) == THUIS / "Pictures",
      "de map die de app vraagt")
klopt(bk.begin_map({**bk.leeg_verzoek(), "map": "/bestaat/niet"}, DOC) == DOC, "een map die niet bestaat: Documenten")
klopt(bk.begin_map({**bk.leeg_verzoek("opslaan"), "bestand": str(THUIS / "Music/x.txt")}, DOC) == THUIS / "Music",
      "opnieuw opslaan: de map van het bestand")
bk.bewaar_map("org.voorbeeld.App", THUIS / "Downloads")
klopt(bk.begin_map({**bk.leeg_verzoek(), "app": "org.voorbeeld.App"}, DOC) == THUIS / "Downloads",
      "de vorige keer in deze app: Downloads")
klopt(bk.begin_map({**bk.leeg_verzoek(), "app": "org.ander.App"}, DOC) == DOC, "een andere app: niet die map")
for i in range(bk.MAX_ONTHOUDEN + 5):
    bk.bewaar_map(f"app{i}", DOC)
klopt(len(bk.lees_onthouden()["mappen"]) == bk.MAX_ONTHOUDEN, "we onthouden niet eindeloos veel apps")
(THUIS / ".config/bugos/kiezen.json").write_text("{kapot", encoding="utf-8")
klopt(bk.lees_onthouden() == {} and bk.begin_map(bk.leeg_verzoek(), DOC) == DOC, "een kapot bestand: gewoon verder")

opties = {"multiple": True, "filters": [("Foto's", [(0, "*.png")])], "current_filter": ("Tekst", [(0, "*.txt")]),
          "current_folder": b"/tmp\x00", "choices": [("enc", "Codering", [("a", "A")], "a")], "accept_label": "_Kies"}
v = bk.verzoek_van_portal("OpenFile", "org.app", "Titel", opties)
klopt(v["filters"][-1] == ["Tekst", [[0, "*.txt"]]] and v["filter"] == 1,
      "een huidig filter dat niet in de lijst staat, komt erbij en is gekozen")
klopt(v["map"] == "/tmp" and v["meer"] and v["app"] == "org.app", "de map uit 'ay' (met een 0 erachter)")
v2 = bk.verzoek_van_portal("SaveFiles", "", "", {"files": [b"a.txt\x00", list(b"b.txt\x00")]})
klopt(v2["soort"] == "opslaan_meer" and v2["bestanden"] == ["a.txt", "b.txt"], "SaveFiles: de namen uit 'aay'")
code, res = bk.resultaat_voor_portal({"antwoord": 0, "uris": ["file:///tmp/a", "https://x"], "keuzes": [["enc", "a"]],
                                      "filter": 1}, v)
klopt(code == 0 and res["uris"] == ["file:///tmp/a"] and res["choices"] == [("enc", "a")], "het antwoord: alleen bestanden")
klopt(res["current_filter"] == ("Tekst", [(0, "*.txt")]) and res.get("writable") is True, "het filter terug, en 'schrijfbaar'")
klopt(bk.resultaat_voor_portal({"antwoord": 1}, v) == (1, {}), "geannuleerd blijft geannuleerd")
klopt(bk.resultaat_voor_portal({"antwoord": 0, "uris": []}, v) == (1, {}), "niets gekozen = geannuleerd")
klopt(bk.lees_antwoord("rommel\n" + json.dumps({"antwoord": 0, "uris": []}) + "\n") is not None, "het antwoord lezen")
klopt(bk.lees_antwoord("Traceback ...\n") is None, "een vastgelopen venster: geen antwoord")

# ------------------------------------------------------------------ 2. het venster
print("== 2. het venster")
(THUIS / ".config/bugos/kiezen.json").unlink()
import bugos_ui  # noqa: E402,F401  (eerst laden: zet de app-instellingen klaar)

ld = importlib.machinery.SourceFileLoader("bugos_kiezen_app", str(ROOT / "system_files/usr/bin/bugos-kiezen"))
spec = importlib.util.spec_from_loader("bugos_kiezen_app", ld)
kz = importlib.util.module_from_spec(spec)
ld.exec_module(kz)
app = kz.maak_app("bugos-kiezen-test", "bugos-kiezen", ["x"])
from PySide6.QtCore import QItemSelectionModel, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

vragen: list[str] = []
kz.vraag_ja = lambda _o, titel, *_a, **_k: vragen.append(titel) or antwoord_ja[0]
antwoord_ja = [True]


def wacht(sec: float = 0.6) -> None:
    eind = time.time() + sec
    while time.time() < eind:
        app.processEvents()
        time.sleep(0.02)


def maak(vraag: dict):
    w = kz.Kiezer(vraag)
    w.show()
    wacht()
    return w


def vang(w, doe) -> dict | None:
    oud = sys.stdout
    sys.stdout = io.StringIO()
    try:
        doe()
        wacht(0.1)
        uit = sys.stdout.getvalue()
    finally:
        sys.stdout = oud
    return bk.lees_antwoord(uit)


def kies_bestand(w, *namen: str) -> None:
    sel = w.lijst.selectionModel()
    sel.clearSelection()
    for n in namen:
        idx = w.sorteer.mapFromSource(w.model.index(str(w.huidig / n)))
        sel.select(idx, QItemSelectionModel.SelectionFlag.Select)
    wacht(0.1)


def zichtbaar(w) -> set[str]:
    wortel = w.lijst.rootIndex()
    return {w.sorteer.index(r, 0, wortel).data() for r in range(w.sorteer.rowCount(wortel))}


w = maak({"soort": "openen", "app": "org.test.Open"})
klopt(w.huidig == DOC, "openen begint in Documenten")
klopt(w.windowTitle() == "Openen" and w.hoofdknop.text() == "Openen", "titel en knop: Openen")
klopt(zichtbaar(w) == {"Recepten", "Brief.odt", "Begroting.ods", "Notities.txt", "FOTO.PNG", "Mijn foto.jpg"},
      "alle bestanden en mappen zijn te zien")
klopt(not w.hoofdknop.isEnabled(), "zonder keuze kan Openen niet")
kies_bestand(w, "Recepten")
klopt(w.hoofdknop.isEnabled(), "een map gekozen: Openen gaat de map in")
w.kies()
wacht(0.3)
klopt(w.huidig == DOC / "Recepten", "Openen op een map: je bent in die map")
klopt(w.stapel.currentWidget() is w.leeg and "leeg" in w.leeg.text(), "een lege map zegt dat hij leeg is")
w.terug()
wacht(0.3)
klopt(w.huidig == DOC, "terug: weer in Documenten")
kies_bestand(w, "Brief.odt")
antw = vang(w, w.kies)
klopt(antw is not None and antw["antwoord"] == 0 and antw["uris"] == [bk.uri_van(DOC / "Brief.odt")],
      "een bestand openen: zijn adres komt terug")
klopt(bk.lees_onthouden()["mappen"].get("org.test.Open") == str(DOC), "de map is onthouden voor deze app")

w = maak({"soort": "openen", "meer": True, "filters": [["Afbeeldingen", [[0, "*.png"], [1, "image/jpeg"]]],
                                                        ["Alles", [[0, "*"]]]], "filter": 0})
klopt(zichtbaar(w) == {"Recepten", "FOTO.PNG", "Mijn foto.jpg"}, "het filter Afbeeldingen: alleen foto's (en mappen)")
w.filter_keuze.setCurrentIndex(1)
wacht(0.2)
klopt("Brief.odt" in zichtbaar(w), "filter 'Alles': ook de brief")
w.filter_keuze.setCurrentIndex(0)
wacht(0.2)
kies_bestand(w, "FOTO.PNG", "Mijn foto.jpg")
klopt("2 bestanden" in w.uitleg.text(), "twee gekozen: dat staat onderin")
antw = vang(w, w.kies)
klopt(antw is not None and len(antw["uris"]) == 2 and antw["filter"] == 0, "meer tegelijk: twee adressen, filter 0")

w = maak({"soort": "openen", "map_kiezen": True})
klopt(zichtbaar(w) == {"Recepten"}, "een map kiezen: alleen mappen te zien")
klopt(w.hoofdknop.isEnabled() and w.hoofdknop.text() == "Deze map kiezen", "zonder keuze: deze map kiezen")
antw = vang(w, w.kies)
klopt(antw is not None and antw["uris"] == [bk.uri_van(DOC)], "niets gekozen: de map waar je bent")
w = maak({"soort": "openen", "map_kiezen": True})
kies_bestand(w, "Recepten")
antw = vang(w, w.kies)
klopt(antw is not None and antw["uris"] == [bk.uri_van(DOC / "Recepten")], "een map gekozen: die map")

w = maak({"soort": "opslaan", "naam": "Naamloos 1.odt", "filters": [["ODF", [[0, "*.odt"]]], ["Word", [[0, "*.docx"]]]],
          "filter": 0, "keuzes": [["wachtwoord", "Met wachtwoord", [], "false"],
                                   ["enc", "Codering", [["utf8", "UTF-8"], ["latin1", "Latijn"]], "latin1"]]})
klopt(w.naam.text() == "Naamloos 1.odt" and w.naam.selectedText() == "Naamloos 1", "de naam staat er, zonder soort gekozen")
klopt(zichtbaar(w) == {"Recepten", "Brief.odt"}, "opslaan met filter ODF: alleen .odt-bestanden zichtbaar")
w.filter_keuze.setCurrentIndex(1)
wacht(0.1)
klopt(w.naam.text() == "Naamloos 1.docx", "een andere soort kiezen: de naam krijgt .docx")
w.filter_keuze.setCurrentIndex(0)
w.naam.setText("Brief aan oma")
w.keuze_velden[0][1].setChecked(True)
antw = vang(w, w.kies)
klopt(antw is not None and antw["uris"] == [bk.uri_van(DOC / "Brief aan oma.odt")], "'Brief aan oma' wordt .odt")
klopt(antw is not None and antw["keuzes"] == [["wachtwoord", "true"], ["enc", "latin1"]], "de keuzes komen terug")

w = maak({"soort": "opslaan", "naam": "Brief.odt"})
vragen.clear()
antwoord_ja[0] = False
antw = vang(w, w.kies)
klopt(vragen == ["Bestand vervangen?"] and antw is None and not w.klaar, "bestaat al: eerst vragen; nee = niets")
antwoord_ja[0] = True
antw = vang(w, w.kies)
klopt(antw is not None and antw["uris"] == [bk.uri_van(DOC / "Brief.odt")], "ja = vervangen")

w = maak({"soort": "opslaan", "naam": "x.txt"})
w.naam.setText("Recepten")
w.kies()
wacht(0.3)
klopt(w.huidig == DOC / "Recepten" and w.naam.text() == "", "de naam van een map typen: die map in")
w.naam.setText("~/Pictures/vakantie.txt")
antw = vang(w, w.kies)
klopt(antw is not None and antw["uris"] == [bk.uri_van(THUIS / "Pictures/vakantie.txt")], "een heel pad typen mag")
w = maak({"soort": "opslaan", "naam": "x.txt"})
w.naam.setText("a/b")
w.naam.setText("")
klopt(not w.hoofdknop.isEnabled(), "zonder naam kan Opslaan niet")
w.naam.setText("nergens/x.txt")
antw = vang(w, w.kies)
klopt(antw is None and not w.klaar, "een map die niet bestaat: een melding, het venster blijft")

w = maak({"soort": "opslaan_meer", "bestanden": ["Brief.odt", "Nieuw.txt"], "map": str(DOC)})
vragen.clear()
antwoord_ja[0] = True
antw = vang(w, w.kies)
klopt(vragen == ["Bestanden vervangen?"], "meer opslaan: één vraag als er al een bestaat")
klopt(antw is not None and antw["uris"] == [bk.uri_van(DOC / "Brief.odt"), bk.uri_van(DOC / "Nieuw.txt")],
      "meer opslaan: elk bestand met zijn naam in de map")

w = maak({"soort": "openen"})
antw = vang(w, w.annuleren)
klopt(antw == {"antwoord": 1, "uris": [], "keuzes": [], "filter": None}, "Annuleren: antwoord 1")
w = maak({"soort": "openen"})
antw = vang(w, w.close)
klopt(antw is not None and antw["antwoord"] == 1, "het venster dichtdoen = annuleren")

w = maak({"soort": "openen", "map": str(DOC)})
klopt(w.huidig == DOC, "de map die de app vraagt gaat voor de vorige keer")
(DOC / ".verborgen").write_text("x", encoding="utf-8")
wacht(0.3)
klopt(".verborgen" not in zichtbaar(w), "verborgen bestanden niet te zien")
w.oog_knop.setChecked(True)
wacht(0.5)
klopt(".verborgen" in zichtbaar(w) and bk.lees_onthouden()["verborgen"], "Ctrl+H: wel te zien, en onthouden")
w.oog_knop.setChecked(False)
w.zoek.setText("brief")
wacht(0.3)
klopt(zichtbaar(w) == {"Brief.odt"}, "zoeken in de map")
w.ga_naar(Path("/bestaat/niet"))
klopt(w.huidig == DOC, "een map die niet bestaat: je blijft waar je was")
w.omhoog()
wacht(0.3)
klopt(w.huidig == THUIS, "een map omhoog")
klopt(w.zijbalk.currentItem() is not None and w.zijbalk.currentItem().text() == "Thuis", "de zijbalk volgt: Thuis")
antw = vang(w, lambda: QTest.keyClick(w, Qt.Key.Key_Escape))
klopt(w.klaar and antw is not None and antw["antwoord"] == 1, "Esc = annuleren")

klopt(kz.vraag_uit_argumenten(["--opslaan", "Brief.odt"])["naam"] == "Brief.odt", "proberen: --opslaan Brief.odt")

# ------------------------------------------------------------------ 3. de dienst over D-Bus
print("== 3. bugos-portal over D-Bus")
GI_PY = os.environ.get("BUGOS_GI_PYTHON", sys.executable)
heeft_gi = subprocess.run([GI_PY, "-c", "import gi; gi.require_version('Gio','2.0'); from gi.repository import Gio"],
                          capture_output=True).returncode == 0
if not (heeft_gi and shutil.which("dbus-daemon") and shutil.which("gdbus")):
    print("OVERGESLAGEN: geen python3-gi, dbus-daemon of gdbus (zie de uitleg bovenaan)")
else:
    NEP_VENSTER = TMP / "nep_venster.py"
    NEP_VENSTER.write_text("""
import json, os, sys, time
vraag = json.loads(sys.stdin.readline())
open(os.environ["NEP_LOG"], "a").write(json.dumps(vraag) + "\\n")
stand = open(os.environ["NEP_STAND"]).read().strip()
if stand == "kies":
    print(json.dumps({"antwoord": 0, "uris": ["file:///tmp/gekozen%20bestand.txt"], "keuzes": [], "filter": None}))
elif stand == "annuleer":
    print(json.dumps({"antwoord": 1, "uris": [], "keuzes": [], "filter": None}))
elif stand == "wacht":
    time.sleep(30)
else:
    print("Traceback: kapot", file=sys.stderr); sys.exit(1)
""", encoding="utf-8")
    NEP_KDE = TMP / "nep_kde.py"
    NEP_KDE.write_text("""
import gi; gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
XML = '''<node><interface name="org.freedesktop.impl.portal.FileChooser">
<method name="OpenFile"><arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="u" direction="out"/>
<arg type="a{sv}" direction="out"/></method></interface></node>'''
conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
def m(c, s, p, i, naam, params, inv):
    titel = params.unpack()[3]
    inv.return_value(GLib.Variant("(ua{sv})", (0, {"uris": GLib.Variant("as", ["file:///kde/" + titel])})))
conn.register_object("/org/freedesktop/portal/desktop", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], m, None, None)
Gio.bus_own_name_on_connection(conn, "org.freedesktop.impl.portal.desktop.kde", 0, None, None)
GLib.MainLoop().run()
""", encoding="utf-8")
    stand_bestand, log = TMP / "stand", TMP / "log"
    bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                           text=True)
    adres = bus.stdout.readline().strip()
    env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": adres, "NEP_STAND": str(stand_bestand), "NEP_LOG": str(log),
           "BUGOS_KIEZEN_UI": f"{sys.executable} {NEP_VENSTER}", "PYTHONDONTWRITEBYTECODE": "1"}
    dienst = subprocess.Popen([GI_PY, str(ROOT / "system_files/usr/libexec/bugos-portal")], env=env,
                              stderr=subprocess.PIPE, text=True)
    kde = subprocess.Popen([GI_PY, str(NEP_KDE)], env=env)
    time.sleep(1.5)

    def vraag(methode: str = "OpenFile", titel: str = "Titel", opties: str = "{'multiple': <true>}",
              handle: str = "/org/freedesktop/portal/desktop/request/1_1/a", wacht_niet: bool = False):
        cmd = ["gdbus", "call", "--session", "--dest", "org.freedesktop.impl.portal.desktop.bugos", "--object-path",
               "/org/freedesktop/portal/desktop", "--method", f"org.freedesktop.impl.portal.FileChooser.{methode}",
               handle, "org.app", "", titel, opties]
        if wacht_niet:
            return subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, text=True)
        return subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=40).stdout.strip()

    stand_bestand.write_text("kies")
    uit = vraag(opties="{'multiple': <true>, 'filters': <[('Tekst', [(uint32 0, '*.txt')])]>, "
                       "'current_folder': <b'/tmp'>}")
    klopt(uit.startswith("(uint32 0,") and "file:///tmp/gekozen%20bestand.txt" in uit, f"ons venster kiest: {uit[:70]}")
    gelogd = json.loads(log.read_text().splitlines()[-1])
    klopt(gelogd["meer"] and gelogd["map"] == "/tmp" and gelogd["filters"] == [["Tekst", [[0, "*.txt"]]]],
          "het venster kreeg de vraag goed door (meer, map, filter)")
    stand_bestand.write_text("annuleer")
    uit = vraag("SaveFile", opties="{'current_name': <'Brief.odt'>}")
    klopt(uit.startswith("(uint32 1,"), f"Annuleren komt terug als 1: {uit[:40]}")
    klopt(json.loads(log.read_text().splitlines()[-1])["naam"] == "Brief.odt", "SaveFile: de naam kwam door")
    stand_bestand.write_text("crash")
    uit = vraag(titel="vangnet1")
    klopt("file:///kde/vangnet1" in uit, f"ons venster loopt vast: KDE neemt het over ({uit[:50]})")
    stand_bestand.write_text("kies")
    uit = vraag(titel="weer")
    klopt("gekozen" in uit, "één keer vastgelopen: de volgende keer weer ons venster")
    stand_bestand.write_text("wacht")
    bezig = vraag(titel="dicht", handle="/org/freedesktop/portal/desktop/request/1_1/dicht", wacht_niet=True)
    time.sleep(1.0)
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.impl.portal.desktop.bugos",
                    "--object-path", "/org/freedesktop/portal/desktop/request/1_1/dicht", "--method",
                    "org.freedesktop.impl.portal.Request.Close"], env=env, capture_output=True, timeout=10)
    try:
        uit = bezig.communicate(timeout=10)[0].strip()
    except subprocess.TimeoutExpired:
        bezig.kill()
        uit = "(bleef hangen)"
    klopt(uit.startswith("(uint32 1,"), f"de app stopt de vraag (Request.Close): venster dicht, 1 terug ({uit[:30]})")
    stand_bestand.write_text("crash")
    uit = vraag(titel="vangnet2")
    klopt("file:///kde/vangnet2" in uit, "tweede keer vastgelopen: KDE")
    stand_bestand.write_text("kies")
    uit = vraag(titel="vanaf-nu-kde")
    klopt("file:///kde/vanaf-nu-kde" in uit, "na twee keer vastlopen gaat de rest van de sessie meteen naar KDE")
    dienst.terminate()
    dienst.wait(5)
    dienst = subprocess.Popen([GI_PY, str(ROOT / "system_files/usr/libexec/bugos-portal")], env=env,
                              stderr=subprocess.PIPE, text=True)
    time.sleep(1.2)
    (THUIS / ".config/bugos/kiezen-kde").write_text("")
    uit = vraag(titel="zelf-kde")
    klopt("file:///kde/zelf-kde" in uit, "~/.config/bugos/kiezen-kde: altijd het venster van KDE")
    (THUIS / ".config/bugos/kiezen-kde").unlink()
    uit = vraag(titel="eigen")
    klopt("gekozen" in uit, "dat bestand weg: weer ons venster")
    tweede = subprocess.run([GI_PY, str(ROOT / "system_files/usr/libexec/bugos-portal")], env=env,
                            capture_output=True, text=True, timeout=20)
    klopt(tweede.returncode == 1 and "bezet" in tweede.stderr, "een tweede dienst stopt meteen (naam bezet)")
    for p in (dienst, kde, bus):
        p.terminate()
        p.wait(5)

# ------------------------------------------------------------------ 4. de bestanden eromheen
print("== 4. bestanden in het image")
SF = ROOT / "system_files"
portal = (SF / "usr/share/xdg-desktop-portal/portals/bugos.portal").read_text(encoding="utf-8")
klopt("DBusName=org.freedesktop.impl.portal.desktop.bugos" in portal and
      "Interfaces=org.freedesktop.impl.portal.FileChooser" in portal, "bugos.portal: our name, FileChooser (and Print, see test_print)")
dienst_bestand = (SF / "usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.bugos.service").read_text()
klopt("SystemdService=bugos-portal.service" in dienst_bestand, "D-Bus start de dienst via systemd")
unit = (SF / "usr/lib/systemd/user/bugos-portal.service").read_text(encoding="utf-8")
klopt("BusName=org.freedesktop.impl.portal.desktop.bugos" in unit and "ExecStart=/usr/libexec/bugos-portal" in unit,
      "bugos-portal.service")
style = (ROOT / "build_files/style.sh").read_text(encoding="utf-8")
klopt("org.freedesktop.impl.portal.FileChooser=bugos;kde" in style, "style.sh: FileChooser eerst bugos, dan kde")
env_sh = (SF / "etc/xdg/plasma-workspace/env/bugos-kiezen.sh").read_text(encoding="utf-8")
klopt("PLASMA_INTEGRATION_USE_PORTAL=1" in env_sh and "GTK_USE_PORTAL=1" in env_sh,
      "Qt- en GTK-apps vragen het venster via de portal")
for pad in ("usr/bin/bugos-kiezen", "usr/libexec/bugos-portal"):
    klopt(os.access(SF / pad, os.X_OK), f"{pad} is uitvoerbaar")

print()
print("Alles goed" if fouten == 0 else f"{fouten} fout(en)")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fouten else 0)
