"""BugOS: de portal voor bestanden kiezen (org.freedesktop.impl.portal.FileChooser).

Jip-en-Janneke: apps uit de Winkel (Flatpak: Firefox, LibreOffice, Chrome, ...) mogen niet zelf in je bestanden
kijken. Ze vragen xdg-desktop-portal: "laat de gebruiker een bestand kiezen". Die vraagt het aan ons in plaats van aan
KDE (zie /etc/xdg-desktop-portal/kde-portals.conf), en wij tonen het BugOS-venster (bugos_kiezer). Wat je kiest,
krijgt de app; verder niets.

Hoe het werkt (nagegaan in de VM: Fedora 44, Qt 6.11, PyGObject 3.56, GLib 2.88, xdg-desktop-portal 1.22.1):
  - één proces, één draad. Qt draait de lus (QPAEventDispatcherGlib), en Gio (PyGObject) hangt aan dezelfde
    GLib-hoofdcontext. Elke D-Bus-aanroep komt dus op de Qt-draad binnen, ook terwijl er vensters open staan;
  - xdg-desktop-portal roept OpenFile/SaveFile/SaveFiles aan en wacht op het antwoord (u response, a{sv} results),
    hoe lang je er ook over doet (getest: 30 s, langer dan de gewone 25 s van D-Bus). Wij antwoorden pas als het
    venster dicht is: 0 = gekozen, 1 = Annuleren, 2 = anders afgebroken;
  - op het pad 'handle' zetten we een Request-object neer. Roept de portal daar Close() aan (de app trekt de vraag in),
    dan gaat het venster dicht en antwoorden we 2, zoals xdg-desktop-portal-gtk doet;
  - lukt ons venster niet (een fout na een update), dan geven we die ene vraag door aan KDE's portal: liever KDE dan
    niets. Laadt Qt of de kiezer helemaal niet, dan geven we alles door (alleen Gio, zie main);
  - valt dit proces om, dan krijgt de app 2 (zoals Annuleren) en start D-Bus ons de volgende keer gewoon opnieuw;
  - tien minuten niets gevraagd: stoppen (geheugen terug op een computer met 4 GB). D-Bus start ons vanzelf weer;
  - the name comes first, Qt and the window with the first question (B699): xdg-desktop-portal starts us at every
    sign-in and waits until we have our name, and so does every app that needs xdg-desktop-portal.

Waarom Gio en niet QtDBus: het antwoord moet precies (ua{sv}) zijn met daarin (sa(us)) en a(ss), en de vraag komt met
a(sa(us)) binnen; dat lukt met PySide6 niet netjes (zie de waarschuwing in bugos_settings_netwerk.py).
The same service answers org.freedesktop.impl.portal.AppChooser ('How do you want to open this file?' when a Store
app opens a file or link through OpenURI): the window of bugos_open_with, KDE's as the fallback, like FileChooser.
Gestart wordt het door /usr/libexec/bugos-kiezer-portal (D-Bus: org.freedesktop.impl.portal.desktop.bugos.service).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path

try:
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
except (ImportError, ValueError):   # zonder PyGObject (een kale testcomputer): laden mag, starten niet (zie main)
    Gio = GLib = None

NAAM = "org.freedesktop.impl.portal.desktop.bugos"
PAD = "/org/freedesktop/portal/desktop"
FC = "org.freedesktop.impl.portal.FileChooser"
REQ = "org.freedesktop.impl.portal.Request"
# 'How do you want to open this file?' for apps from the Store (OpenURI asks the AppChooser): bugos_open_with.
AC = "org.freedesktop.impl.portal.AppChooser"
KDE = "org.freedesktop.impl.portal.desktop.kde"
# Wat we aanbieden, in de woorden van /usr/share/dbus-1/interfaces/org.freedesktop.impl.portal.*.xml (xdg-desktop-
# portal 1.22). Hier zelf neergezet: op de testcomputer van GitHub (Ubuntu) staat xdg-desktop-portal er niet op.
_METHODE = ('<method name="{}"><arg type="o" name="handle" direction="in"/><arg type="s" name="app_id" direction="in"/>'
            '<arg type="s" name="parent_window" direction="in"/><arg type="s" name="title" direction="in"/>'
            '<arg type="a{{sv}}" name="options" direction="in"/><arg type="u" name="response" direction="out"/>'
            '<arg type="a{{sv}}" name="results" direction="out"/></method>')
_AC_XML = ('<method name="ChooseApplication"><arg type="o" name="handle" direction="in"/>'
           '<arg type="s" name="app_id" direction="in"/><arg type="s" name="parent_window" direction="in"/>'
           '<arg type="as" name="choices" direction="in"/><arg type="a{sv}" name="options" direction="in"/>'
           '<arg type="u" name="response" direction="out"/><arg type="a{sv}" name="results" direction="out"/></method>'
           '<method name="UpdateChoices"><arg type="o" name="handle" direction="in"/>'
           '<arg type="as" name="choices" direction="in"/></method>')
XML = (f'<node><interface name="{FC}">' + "".join(_METHODE.format(m) for m in ("OpenFile", "SaveFile", "SaveFiles"))
       + f'</interface><interface name="{REQ}"><method name="Close"/></interface>'
       + f'<interface name="{AC}">{_AC_XML}</interface></node>')
_INFO: list = []   # (FileChooser, Request, AppChooser) als Gio-beschrijving; pas gemaakt als het nodig is


def _info() -> tuple:
    if not _INFO:
        knoop = Gio.DBusNodeInfo.new_for_xml(XML)
        _INFO.extend((knoop.lookup_interface(FC), knoop.lookup_interface(REQ), knoop.lookup_interface(AC)))
    return _INFO[0], _INFO[1], _INFO[2]


def proef() -> str:
    """Voor tests (en tools/test_image.sh): 'annuleer' of 'kies:<pad>' doet meteen wat een gebruiker zou doen."""
    return os.environ.get("BUGOS_KIEZER_PROEF", "")


def stil_ms() -> int:
    """Zo lang (ms) niets gevraagd: dan stoppen. Standaard tien minuten; tests zetten het korter."""
    try:
        return max(100, int(os.environ.get("BUGOS_KIEZER_STIL_MS", "")))
    except ValueError:
        return 10 * 60 * 1000


def registreer(verbinding, pad: str, info, roep) -> int:
    """Een object op D-Bus zetten. GLib 2.84+ (Fedora 44: 2.88) heeft register_object_with_closures2; de oude
    register_object geeft daar een DeprecationWarning. Ubuntu 24.04 (GitHub) heeft GLib 2.80: dan de oude."""
    doe = getattr(verbinding, "register_object_with_closures2", None) or verbinding.register_object
    return doe(pad, info, roep, None, None)


# ================================================================ opties lezen, antwoord maken ===
# Los van Qt en van het venster, zodat de test ze precies kan nakijken.

def _waarde(opties, sleutel: str, soort: str):
    """Eén optie, alleen als hij het goede D-Bus-type heeft (anders None: een rare optie negeren we, getest)."""
    return opties.lookup_value(sleutel, GLib.VariantType.new(soort))


def _tekst(b) -> str:
    # PyGObject 3.56 geeft bij 'ay' bytes en bij 'aay' al str (in de VM gezien); allebei goed.
    return os.fsdecode(b) if isinstance(b, (bytes, bytearray)) else str(b)


def _pad(opties, sleutel: str) -> Path | None:
    """current_folder / current_file: bytes met een NUL aan het eind (get_bytestring laat die weg). Alleen een
    volledig pad telt (een app kan niets anders bedoelen; een relatief pad zou vanuit ons proces iets anders zijn)."""
    v = _waarde(opties, sleutel, "ay")
    if v is None:
        return None
    tekst = _tekst(v.get_bytestring())
    return Path(tekst) if tekst.startswith("/") else None


def _alleen_naam(tekst: str) -> str:
    """A name the app suggests is only a name: '~/.config/autostart/x.desktop' -> 'x.desktop'. Otherwise a user who
    just presses Save would write outside the folder shown."""
    naam = Path(tekst).name
    return "" if naam in (".", "..") else naam


def _filter(n: str, pp) -> object:
    from bugos_kiezer import Filter
    return Filter(str(n), tuple((int(s), str(p)) for s, p in pp))


def lees_opdracht(methode: str, app_id: str, titel: str, opties):
    """Van de D-Bus-opties naar een bugos_kiezer.Opdracht (zie de opties in de portal-documentatie)."""
    from bugos_kiezer import Keuze, Opdracht   # pas hier: deze module laadt ook zonder Qt-venster
    o = Opdracht(soort={"OpenFile": "open", "SaveFile": "bewaar", "SaveFiles": "bewaar_meer"}[methode], titel=titel)
    if methode == "OpenFile":
        for sleutel, zet in (("multiple", "meer"), ("directory", "map")):
            v = _waarde(opties, sleutel, "b")
            if v is not None and v.get_boolean():
                if zet == "map":
                    o.soort = "map"          # een map kiezen (bijvoorbeeld de downloadmap van Firefox)
                else:
                    o.meer = True
    v = _waarde(opties, "modal", "b")
    if v is not None:
        o.modaal = v.get_boolean()
    v = _waarde(opties, "accept_label", "s")
    o.knop = v.get_string() if v is not None else ""
    v = _waarde(opties, "current_name", "s")
    o.naam = _alleen_naam(v.get_string()) if v is not None and methode == "SaveFile" else ""
    o.map_ = _pad(opties, "current_folder")
    huidig = _pad(opties, "current_file") if methode == "SaveFile" else None
    if huidig is not None:                    # opslaan van een bestaand bestand: zijn map en zijn naam
        o.map_ = o.map_ or huidig.parent
        o.naam = o.naam or _alleen_naam(huidig.name)
    o.naam_van_app = bool(o.naam)
    o.map_vast = o.map_ is not None           # wat de app zelf vraagt, gaat voor wat wij onthielden
    if methode != "SaveFiles":
        v = _waarde(opties, "filters", "a(sa(us))")
        if v is not None:
            o.filters = [_filter(n, pp) for n, pp in v.unpack()]
        v = _waarde(opties, "current_filter", "(sa(us))")
        if v is not None:
            o.filter_nu = _filter(*v.unpack())
    v = _waarde(opties, "choices", "a(ssa(ss)s)")
    if v is not None:
        o.keuzes = [Keuze(i, tekst, [(a, b) for a, b in lijst], gekozen) for i, tekst, lijst, gekozen in v.unpack()]
    v = _waarde(opties, "files", "aay")
    if v is not None and methode == "SaveFiles":
        o.namen = [_tekst(n) for n in v.get_bytestring_array() if _tekst(n)]
    o.sleutel = app_id or "host"   # 'de laatste map' per app (een app zonder id: alle gewone programma's samen)
    o.extensie = False             # apps via de portal regelen hun extensie zelf
    o.app_naam = app_naam(app_id)
    return o


def app_naam(app_id: str) -> str:
    """'org.mozilla.firefox' -> 'Firefox' (uit het .desktop-bestand), zodat je ziet wie het vraagt."""
    if not app_id:
        return ""
    try:
        info = Gio.DesktopAppInfo.new(app_id + ".desktop")
    except (TypeError, GLib.Error):
        info = None
    return info.get_name() if info is not None else ""


def resultaten(o, uit) -> dict:
    """Van een bugos_kiezer.Uitkomst naar de a{sv} die de portal terugwil (met de precieze D-Bus-types)."""
    from bugos_kiezer import naar_uri
    res = {"uris": GLib.Variant("as", [naar_uri(p) for p in uit.paden])}
    if uit.filter_ is not None and o.soort in ("open", "bewaar"):
        res["current_filter"] = GLib.Variant("(sa(us))", (uit.filter_.naam, [tuple(p) for p in uit.filter_.patronen]))
    if uit.keuzes:
        res["choices"] = GLib.Variant("a(ss)", list(uit.keuzes))
    if o.soort in ("open", "map"):
        # Zonder 'writable' geeft xdg-desktop-portal een Flatpak-app alleen-lezen toegang (de spec: "Default is
        # false"). Dan kon LibreOffice een geopend document niet meer opslaan. GTK en KDE zetten het ook.
        res["writable"] = GLib.Variant("b", True)
    return res


# ================================================================ de dienst ===

@dataclass
class Vraag:
    """Eén lopende vraag van een app (één venster)."""
    handle: str
    methode: str
    inv: object          # Gio.DBusMethodInvocation: het antwoord dat xdg-desktop-portal nog verwacht
    reg: int             # het Request-object op 'handle' (om weer weg te halen)
    opdracht: object
    venster: object = None


def _venster(o):
    from bugos_kiezer import KiesVenster
    return KiesVenster(None, o)


def app_keuze(choices: list[str], opties) -> dict:
    """The AppChooser's question in plain values: the apps (desktop id, name), the last choice, the MIME type and the
    file name (options last_choice, content_type, filename, uri; see org.freedesktop.impl.portal.AppChooser)."""
    import bugos_config as bi
    from bugos_base import TAAL

    def tekst(sleutel: str) -> str:
        v = _waarde(opties, sleutel, "s")
        return v.get_string() if v is not None else ""

    apps = []
    for c in choices:
        desktop = c if c.endswith(".desktop") else c + ".desktop"
        naam = bi.app_naam(desktop, TAAL, ook_verborgen=True)
        if naam and desktop not in dict(apps):
            apps.append((desktop, naam))
    laatste = tekst("last_choice")
    naam = tekst("filename") or os.path.basename(tekst("uri").rstrip("/"))
    return {"apps": apps, "current": (laatste + ".desktop") if laatste and not laatste.endswith(".desktop") else laatste,
            "mime": tekst("content_type"), "file_name": naam}


def _app_venster(vraag: dict):
    import bugos_config as bi
    from bugos_open_with import ChooserDialog
    mime = vraag["mime"]
    return ChooserDialog(None, mime, vraag["apps"], vraag["current"], set(), vraag["file_name"],
                         allow_always=bool(mime) and bi.mag_soort_zetten(mime))


class Dienst:
    """De D-Bus-kant: vragen aannemen, een venster openen, antwoorden als het dicht is.

    stop: wat 'stoppen' is na een stille tijd (app.quit met Qt, lus.quit zonder). alleen_kde: geen eigen venster,
    alles doorgeven aan KDE (als Qt of de kiezer niet laadt). begin: called with the first question when Qt is not
    loaded yet; that question and those after it wait in 'first' for go_on()."""

    def __init__(self, maak_venster=None, stop=None, alleen_kde: bool = False, maak_app_venster=None, begin=None):
        self.verbinding = None
        self.vragen: dict[str, Vraag] = {}
        self.doorgegeven = 0             # vragen die nu bij KDE liggen (dan nog niet stoppen)
        self.maak_venster = maak_venster or _venster
        self.maak_app_venster = maak_app_venster or _app_venster
        self.stop = stop
        self.alleen_kde = alleen_kde
        self.begin = begin
        self.first: list = []
        self._stil_bron = 0
        self.wacht_stil()

    def start(self, verbinding) -> None:
        """De bus is er (bus_acquired): het FileChooser-object neerzetten, nog vóór we de naam krijgen."""
        self.verbinding = verbinding
        registreer(verbinding, PAD, _info()[0], self._roep)
        registreer(verbinding, PAD, _info()[2], self._roep_app)

    # -------------------------------------------------- stil stoppen
    # Een GLib-klok (geen QTimer): die loopt met Qt (Qt draait de GLib-lus) en zonder Qt.
    def wacht_stil(self) -> None:
        self._stop_stil()
        self._stil_bron = GLib.timeout_add(stil_ms(), self._stil)

    def _stop_stil(self) -> None:
        if self._stil_bron:
            GLib.source_remove(self._stil_bron)
            self._stil_bron = 0

    def stil_loopt(self) -> bool:
        return bool(self._stil_bron)

    def _stil(self) -> bool:
        self._stil_bron = 0
        if not self.vragen and not self.doorgegeven and self.stop is not None:
            self.stop()
        return False   # niet herhalen

    def _misschien_stil(self) -> None:
        if not self.vragen and not self.doorgegeven:
            self.wacht_stil()

    # -------------------------------------------------- the first question
    def _later(self, ask, *question) -> bool:
        """Qt is not there yet: this question waits for go_on()."""
        if self.begin is None:
            return False
        self._stop_stil()
        self.first.append((ask, question))
        if len(self.first) == 1:   # only the first one: the next may come when the loop runs again, before go_on()
            self.begin()
        return True

    def go_on(self) -> None:
        """Qt is there, or will not come (alleen_kde): the questions that waited for it."""
        self.begin, first, self.first = None, self.first, []
        for ask, question in first:
            ask(*question)

    # -------------------------------------------------- binnenkomend
    def _roep(self, verbinding, _afzender, _pad, _iface, methode, params, inv) -> None:
        if methode not in ("OpenFile", "SaveFile", "SaveFiles"):
            inv.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", methode)
            return
        if self._later(self._roep, verbinding, _afzender, _pad, _iface, methode, params, inv):
            return
        try:
            handle = params.get_child_value(0).get_string()
            app_id = params.get_child_value(1).get_string()
            ouder = params.get_child_value(2).get_string()
            titel = params.get_child_value(3).get_string()
            opties = params.get_child_value(4)
        except Exception as e:  # noqa: BLE001  een rare vraag mag de dienst niet laten vallen
            inv.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", str(e))
            return
        if handle in self.vragen:
            inv.return_dbus_error("org.freedesktop.DBus.Error.Failed", "handle is al in gebruik")
            return
        self._stop_stil()
        if self.alleen_kde:
            self._via_kde(methode, params, inv, handle)
            return
        try:
            o = lees_opdracht(methode, app_id, titel, opties)
            venster = self.maak_venster(o)
        except Exception:  # noqa: BLE001  ons venster lukt niet (een fout na een update): dan KDE, liever dan niets
            traceback.print_exc()
            self._via_kde(methode, params, inv, handle)
            return
        try:
            reg = registreer(verbinding, handle, _info()[1],
                             lambda _c, _a, _p, _i, _m, _prm, inv_c, h=handle: self._sluit(h, inv_c))
        except Exception:  # noqa: BLE001  (het pad bestaat al op onze verbinding: zonder Close verder)
            traceback.print_exc()
            reg = 0
        vraag = Vraag(handle, methode, inv, reg, o, venster)
        self.vragen[handle] = vraag
        venster.klaar.connect(lambda uit, h=handle: self._klaar(h, uit))
        try:
            venster.show()
            # Zelf naar voren vragen mag (onder X11 helpt het soms); op Wayland beslist KWin, zie plaats_venster.
            venster.raise_()
            venster.activateWindow()
            plaats_venster(venster, app_id, ouder, o.modaal)
        except Exception:  # noqa: BLE001  tonen lukte niet: de app krijgt 2, niet eeuwig wachten
            traceback.print_exc()
            if self.vragen.pop(handle, None) is not None:
                self._antwoord(vraag, 2, {})
            return
        if proef():
            self._proef(venster)

    # -------------------------------------------------- AppChooser
    def _roep_app(self, verbinding, _afzender, _pad, _iface, methode, params, inv) -> None:
        """ChooseApplication: 'How do you want to open this file?' (bugos_open_with). UpdateChoices: a new app came
        while the window is open (it joins the list)."""
        if methode == "UpdateChoices":
            try:
                handle = params.get_child_value(0).get_string()
                choices = list(params.get_child_value(1).unpack())
                vraag = self.vragen.get(handle)
                if vraag is not None and vraag.venster is not None:
                    keuze = app_keuze(choices, GLib.Variant("a{sv}", {}))
                    for desktop, naam in keuze["apps"]:
                        vraag.venster._add(desktop, naam)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            inv.return_value(None)
            return
        if methode != "ChooseApplication":
            inv.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", methode)
            return
        if self._later(self._roep_app, verbinding, _afzender, _pad, _iface, methode, params, inv):
            return
        try:
            handle = params.get_child_value(0).get_string()
            app_id = params.get_child_value(1).get_string()
            choices = list(params.get_child_value(3).unpack())
            opties = params.get_child_value(4)
        except Exception as e:  # noqa: BLE001
            inv.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", str(e))
            return
        if handle in self.vragen:
            inv.return_dbus_error("org.freedesktop.DBus.Error.Failed", "handle is al in gebruik")
            return
        self._stop_stil()
        if self.alleen_kde:
            self._via_kde(methode, params, inv, handle, AC)
            return
        try:
            keuze = app_keuze(choices, opties)
            venster = self.maak_app_venster(keuze)
        except Exception:  # noqa: BLE001  our window fails: KDE's chooser, rather than nothing
            traceback.print_exc()
            self._via_kde(methode, params, inv, handle, AC)
            return
        try:
            reg = registreer(verbinding, handle, _info()[1],
                             lambda _c, _a, _p, _i, _m, _prm, inv_c, h=handle: self._sluit(h, inv_c))
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            reg = 0
        vraag = Vraag(handle, methode, inv, reg, keuze, venster)
        self.vragen[handle] = vraag
        venster.klaar.connect(lambda uit, h=handle: self._app_klaar(h, uit))
        try:
            venster.show()
            venster.raise_()
            venster.activateWindow()
            plaats_venster(venster, app_id, "", True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            if self.vragen.pop(handle, None) is not None:
                self._antwoord(vraag, 2, {})

    def _app_klaar(self, handle: str, uit) -> None:
        """The chooser closed: an app (0, 'choice' without .desktop), the Store or Cancel (1)."""
        vraag = self.vragen.pop(handle, None)
        if vraag is None:
            return
        import bugos_open_with as ow
        mime, naam = vraag.opdracht["mime"], vraag.opdracht["file_name"]
        if not uit or uit[0] != "app":
            if uit and uit[0] == "store":
                ow.open_store(mime, naam)
            self._antwoord(vraag, 1, {})
            return
        _soort, desktop, altijd = uit
        if altijd and mime:
            ow.set_always(mime, desktop)
        if mime:
            ow.remember(mime)
        self._antwoord(vraag, 0, {"choice": GLib.Variant("s", desktop.removesuffix(".desktop"))})

    # -------------------------------------------------- antwoorden
    def _klaar(self, handle: str, uit) -> None:
        """Het venster ging dicht: kiezen (0) of Annuleren (1)."""
        vraag = self.vragen.pop(handle, None)
        if vraag is None:
            return   # al beantwoord (Close)
        if uit is None:
            self._antwoord(vraag, 1, {})
            return
        try:
            res = resultaten(vraag.opdracht, uit)
        except Exception:  # noqa: BLE001  (een pad dat niet als uri kan): dan 2, maar wel een antwoord
            traceback.print_exc()
            self._antwoord(vraag, 2, {})
            return
        self._antwoord(vraag, 0, res)

    def _sluit(self, handle: str, inv) -> None:
        """Request.Close: de app wil niet meer. Venster dicht, de open vraag krijgt 2, en Close zelf een leeg antwoord.
        Eerst de vraag weghalen: dan vindt _klaar (via het signaal 'klaar' bij het sluiten) hem niet meer."""
        vraag = self.vragen.pop(handle, None)
        if vraag is not None:
            try:
                vraag.venster.breek_af()
            except RuntimeError:   # het venster was al weg
                pass
            self._antwoord(vraag, 2, {})
        inv.return_value(None)

    def _antwoord(self, vraag: Vraag, code: int, res: dict) -> None:
        try:
            vraag.inv.return_value(GLib.Variant("(ua{sv})", (code, res)))
        finally:
            if self.verbinding is not None and vraag.reg:
                self.verbinding.unregister_object(vraag.reg)
            if vraag.venster is not None:
                try:
                    vraag.venster.deleteLater()
                except RuntimeError:
                    pass
            self._misschien_stil()

    # -------------------------------------------------- vangnet: KDE
    def _via_kde(self, methode: str, params, inv, handle: str, iface: str = FC) -> None:
        """Doorgeven aan xdg-desktop-portal-kde (staat er altijd, wordt via D-Bus gestart). Ook Close geven we door.
        KDE zet zijn eigen Request-object op 'handle', op zijn eigen verbinding: dat botst niet met het onze."""
        verbinding = self.verbinding
        reg = [0]

        def sluit(_c, _a, _p, _i, _m, _prm, inv_c) -> None:
            verbinding.call(KDE, handle, REQ, "Close", None, None, Gio.DBusCallFlags.NONE, -1, None, None)
            inv_c.return_value(None)

        try:
            reg[0] = registreer(verbinding, handle, _info()[1], sluit)
        except Exception:  # noqa: BLE001
            reg[0] = 0
        self.doorgegeven += 1

        def terug(bron, res) -> None:
            self.doorgegeven -= 1
            if reg[0]:
                verbinding.unregister_object(reg[0])
            try:
                inv.return_value(bron.call_finish(res))
            except GLib.Error as e:
                print("bugos-kiezer-portal: KDE kon het ook niet:", e.message, file=sys.stderr)
                inv.return_value(GLib.Variant("(ua{sv})", (2, {})))
            self._misschien_stil()

        verbinding.call(KDE, PAD, iface, methode, params, GLib.VariantType.new("(ua{sv})"), Gio.DBusCallFlags.NONE,
                        GLib.MAXINT, None, terug)

    def _proef(self, venster) -> None:
        """Alleen voor tests: doe wat een gebruiker zou doen (BUGOS_KIEZER_PROEF)."""
        from PySide6.QtCore import QTimer
        wat = proef()
        if wat == "annuleer":
            QTimer.singleShot(50, venster.reject)
        elif wat.startswith("kies:"):
            def kies() -> None:
                venster.naam.setText(wat[5:])
                venster.kies()
            QTimer.singleShot(50, kies)


# ================================================================ boven de app ===

def plaats_script(pid: int, titel: str, app_id: str, modaal: bool) -> str:
    """KWin-script: zet de kiezer midden boven het venster dat erom vroeg, maak hem actief, en (modaal) houd hem
    erboven.

    Waarom zo: het venster van de app kunnen we niet als 'ouder' zetten. Daarvoor is xdg-foreign nodig (de app geeft
    'wayland:<handle>' mee), en dat kan Qt/PySide6 niet. KWin zelf kan het venster wel verplaatsen en actief maken: een
    proces dat D-Bus startte, heeft geen startbewijs, en zonder dat zou KWin het venster achter de app laten staan
    (focus stelen voorkomen). keepAbove: zolang de app op ons wacht, raak je het venster niet kwijt achter de app.
    De app vinden we via zijn app-id (Flatpak: 'org.mozilla.firefox' is de desktopFileName in KWin), anders het
    venster dat actief was (daar klikte je net op 'Openen'). Ons eigen venster: ons proces (pid) en de titel.
    Always completely on the app's screen and beside the taskbar (room), also for a small app in a corner."""
    return f"""
const pid = {int(pid)}, titel = {json.dumps(titel)}, appId = {json.dumps(app_id)};
let ouder = workspace.activeWindow;
if (appId !== "" && (!ouder || ouder.desktopFileName !== appId)) {{
    const vanApp = workspace.windowList().filter(w => w.normalWindow && w.desktopFileName === appId);
    if (vanApp.length) {{ ouder = vanApp[vanApp.length - 1]; }}
}}
for (const w of workspace.windowList()) {{
    if (w.pid !== pid || !String(w.caption).startsWith(titel)) {{ continue; }}
    if (ouder && ouder !== w && ouder.pid !== pid) {{
        const o = ouder.frameGeometry, g = w.frameGeometry, room = workspace.clientArea(KWin.PlacementArea, ouder);
        const width = Math.min(g.width, room.width), height = Math.min(g.height, room.height);
        const inside = (wish, start, last) => Math.round(Math.max(start, Math.min(wish, last)));
        w.frameGeometry = {{x: inside(o.x + (o.width - width) / 2, room.x, room.x + room.width - width),
                            y: inside(o.y + (o.height - height) / 2, room.y, room.y + room.height - height),
                            width: width, height: height}};
    }}
    w.keepAbove = {"true" if modaal else "false"};
    workspace.activeWindow = w;
}}
"""


def plaats_venster(venster, app_id: str, ouder: str, modaal: bool) -> None:
    """Na het tonen (KWin moet het venster al kennen), op de achtergrond: kwin_script wacht op gdbus."""
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication
    if not QGuiApplication.platformName().startswith(("wayland", "xcb")) or proef():
        return   # zonder echt scherm (tests): geen KWin
    del ouder   # 'wayland:<handle>' / 'x11:<xid>': zonder xdg-foreign niet te gebruiken (zie plaats_script)

    def doe() -> None:
        try:
            titel = venster.windowTitle()
        except RuntimeError:
            return   # het venster is al dicht
        from bugos_base import kwin_script
        threading.Thread(target=kwin_script, args=(plaats_script(os.getpid(), titel, app_id, modaal), "bugos-kiezer"),
                         daemon=True).start()
    QTimer.singleShot(200, doe)


# ================================================================ starten ===

def zorg_voor_glib(app) -> None:
    """Qt moet de GLib-lus draaien, anders komt er nooit een D-Bus-aanroep binnen. Met Qt van Fedora (en de PySide6
    van pip op GitHub) is dat zo: QPAEventDispatcherGlib, nagegaan. Zonder (QT_NO_GLIB=1, of een Qt zonder GLib):
    zelf de GLib-lus aanslingeren, elke 10 ms."""
    from PySide6.QtCore import QAbstractEventDispatcher, QTimer
    soort = QAbstractEventDispatcher.instance().metaObject().className()
    if "Glib" in soort:
        return
    ctx = GLib.MainContext.default()
    pomp = QTimer(app)
    pomp.setInterval(10)
    pomp.timeout.connect(lambda: [ctx.iteration(False) for _ in range(100) if ctx.pending()])
    pomp.start()
    app._bugos_glib_pomp = pomp


def _scherm_er() -> bool:
    """Is er een scherm voor Qt? Zonder scherm stopt Qt het hele proces (dat is niet op te vangen): dan liever alles
    doorgeven aan KDE (die kan dan ook niets, maar de app krijgt tenminste netjes antwoord)."""
    platform = os.environ.get("QT_QPA_PLATFORM", "")
    if platform.startswith(("offscreen", "minimal", "vnc", "eglfs", "linuxfb")):
        return True
    return bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


def _load():
    """Qt, the look of BugOS and the window. None when that does not work (after an update)."""
    try:
        from bugos_ui import maak_app
        import bugos_kiezer  # noqa: F401  (nu al: laadt het niet, dan liever meteen de noodstand)
        # Eigen naam (bugos-kiezer): de taakbalk ziet zo een eigen venster, niet 'Bestanden'.
        app = maak_app("bugos-kiezer", "bugos-kiezer", sys.argv)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return None
    app.setQuitOnLastWindowClosed(False)   # in de VM gezien: anders stopte het proces na elk venster
    zorg_voor_glib(app)
    return app


def main() -> int:
    """The name at once, with nothing but Gio; Qt and the window with the first question (B699). Without a screen, or when
    our window does not load, every question goes to KDE's portal: an app never gets 'nothing' (xdg-desktop-portal
    itself does not try another portal, nagegaan)."""
    if Gio is None:
        print("bugos-kiezer-portal: PyGObject (gi) ontbreekt; kan niet starten.", file=sys.stderr)
        return 1
    lus = GLib.MainLoop()
    dienst = Dienst(stop=lus.quit)
    if _scherm_er():
        dienst.begin = lus.quit
    else:
        print("bugos-kiezer-portal: geen scherm; alles gaat naar KDE.", file=sys.stderr)
        dienst.alleen_kde = True
    # Another program took the name (or the bus is gone): stop, do not stay half alive.
    gone: list = []
    eigenaar = Gio.bus_own_name(Gio.BusType.SESSION, NAAM, Gio.BusNameOwnerFlags.NONE,
                                lambda verbinding, _naam: dienst.start(verbinding), None,
                                lambda *_a: (gone.append(True), dienst.stop()))
    lus.run()
    code = 0
    if dienst.first and not gone:
        app = _load()
        GLib.idle_add(dienst.go_on)
        if app is None:
            dienst.alleen_kde = True
            lus.run()
        else:
            dienst.stop = app.quit
            code = app.exec()
    Gio.bus_unown_name(eigenaar)
    return code
