"""BugOS-wachtwoordvenster: het deel dat met polkitd praat (D-Bus), de wachtrij, en per verzoek een venster.

Gestart door /usr/libexec/bugos-wachtwoord (dat weer door plasma-polkit-agent.service, via bugos-wachtwoord-of-kde).

Waarom niet PolkitAgent.Listener, zoals KDE en GNOME: een Python-subklasse daarvan crasht in PyGObject 3.56
(segmentation fault in libpolkit-agent-1, nagegaan in de VM): de C-callback van initiate_authentication komt zonder
zijn user_data in Python aan, en polkit gebruikt dan een NULL. Dus doen we het kleine D-Bus-protocol van een agent
zelf (nagegaan, werkt van begin tot eind):
  1. het object org.freedesktop.PolicyKit1.AuthenticationAgent op de systeembus zetten (Gio), met
     BeginAuthentication en CancelAuthentication;
  2. dat object bij polkitd aanmelden voor deze sessie: Polkit.Authority.register_authentication_agent_with_options;
  3. per verzoek het PAM-gesprek voeren met PolkitAgent.Session (dat werkt wel in Python: request, show-info,
     show-error, completed).

Alles draait in de lus van Qt: PySide6 gebruikt op Fedora de GLib-lus (QEventDispatcherGlib), dus de aanroepen van
polkitd en de signalen van het PAM-gesprek komen gewoon binnen in app.exec(). Zonder GLib-lus (QT_NO_GLIB=1) komt er
niets binnen: dan neemt het venster van KDE het over (GEEN_GLIB, zie draai()).

Voor de tests is alles in te pluggen: de verbinding (bus), polkitd (autoriteit), het PAM-gesprek (sessie_maker), het
venster (venster_maker) en de accounts. tools/test_wachtwoord.py draait hem zo met een eigen D-Bus en een nep-polkitd.
"""

from __future__ import annotations

import os
import sys
import time
import traceback
from dataclasses import dataclass

import bugos_wachtwoord as bw

# Waar ons object op de systeembus staat. polkitd belt dit pad op onze eigen (unieke) busnaam.
PAD = "/org/bugos/Wachtwoordvenster"
POLKIT_NAAM = "org.freedesktop.PolicyKit1"
# Het venster van KDE: het vangnet als het BugOS-venster hier niet kan draaien (zie /usr/libexec/bugos-wachtwoord).
KDE_AGENT = "/usr/libexec/kf6/polkit-kde-authentication-agent-1"
# draai() geeft dit terug als Qt zonder GLib-lus draait: dan start /usr/libexec/bugos-wachtwoord het venster van KDE.
GEEN_GLIB = 75
AGENT_XML = """<node>
  <interface name="org.freedesktop.PolicyKit1.AuthenticationAgent">
    <method name="BeginAuthentication">
      <arg type="s" name="action_id" direction="in"/>
      <arg type="s" name="message" direction="in"/>
      <arg type="s" name="icon_name" direction="in"/>
      <arg type="a{ss}" name="details" direction="in"/>
      <arg type="s" name="cookie" direction="in"/>
      <arg type="a(sa{sv})" name="identities" direction="in"/>
    </method>
    <method name="CancelAuthentication">
      <arg type="s" name="cookie" direction="in"/>
    </method>
  </interface>
</node>"""


def log(tekst: str) -> None:
    """Naar het logboek (stderr -> journal van de gebruiker). Nooit het wachtwoord of de cookie: alleen actie-id's,
    uitkomsten en wat er misging."""
    print(f"bugos-wachtwoord: {tekst}", file=sys.stderr, flush=True)


def gi_laden():
    """PyGObject met de typelibs van polkit (pakket polkit-libs). ImportError of ValueError als ze ontbreken."""
    import gi
    gi.require_version("Polkit", "1.0")
    gi.require_version("PolkitAgent", "1.0")
    from gi.repository import Gio, GLib, Polkit, PolkitAgent
    return Gio, GLib, Polkit, PolkitAgent


def vang_signaal(glib, signum: int, handler) -> None:
    """SIGTERM (einde sessie) via de GLib-lus: dan draait onze opruimcode netjes in de lus, niet midden in iets.
    GLibUnix.signal_add is de nieuwe plek (GLib 2.80+); GLib.unix_signal_add is daar verouderd, maar de enige op een
    oudere GLib."""
    try:
        import gi
        gi.require_version("GLibUnix", "2.0")
        from gi.repository import GLibUnix
        GLibUnix.signal_add(glib.PRIORITY_DEFAULT, signum, handler)
    except (ImportError, ValueError, AttributeError):
        glib.unix_signal_add(glib.PRIORITY_DEFAULT, signum, handler)


def later(functie, ms: int = 0) -> None:
    """Straks, in de lus (niet nu, midden in een signaal van het vorige venster). Qt's timer: die draait in dezelfde
    GLib-lus, en werkt ook in de tests zonder GLib."""
    from PySide6.QtCore import QTimer
    QTimer.singleShot(ms, functie)


class Reader:
    """The fingerprint readers (fprintd on the system bus), held for a moment, so that PAM does not wait for a finger when
    the password is already typed: pam_fprintd goes on at once when a reader is in use (a Claim that fails is
    PAM_AUTHINFO_UNAVAIL; pam_fprintd.c of fprintd 1.94.5).

    fprintd lets whoever sits at the computer claim a reader, without a password (net.reactivated.fprint.device.verify:
    allow_active yes), and takes it back by itself when this process ends. No call here waits: the window goes on."""

    NAME = "net.reactivated.Fprint"
    MANAGER = "/net/reactivated/Fprint/Manager"
    TRIES, PAUSE_MS = 20, 100       # the helper that was just stopped can have the reader for a moment longer
    TIMEOUT_MS = 5000               # opening a reader can take a second

    def __init__(self, Gio, GLib, bus):  # noqa: N803
        self.Gio, self.GLib, self.bus = Gio, GLib, bus
        self.held: list[str] = []
        self.round = 0              # goes up with every claim() and release(): older answers do not count any more

    def _call(self, path: str, method: str, args, done) -> None:
        def answer(bus, result, _data=None) -> None:
            try:
                done(bus.call_finish(result), "")
            except self.GLib.Error as e:
                done(None, self.Gio.DBusError.get_remote_error(e) or e.message or "error")
        interface = f"{self.NAME}.{'Manager' if path == self.MANAGER else 'Device'}"
        self.bus.call(self.NAME, path, interface, method, args, None, self.Gio.DBusCallFlags.NONE, self.TIMEOUT_MS, None,
                      answer, None)

    def _give_back(self, path: str) -> None:
        self._call(path, "Release", None, lambda _reply, _error: None)

    def claim(self, done) -> None:
        """Hold every reader, then done(). Also done() when a reader could not be claimed: PAM waits then, as always."""
        self.round += 1
        this = self.round

        def found(reply, error: str) -> None:
            if error:
                log(f"fingerprint reader: {error}")
            if this == self.round:
                self._claim_next(list(reply.unpack()[0]) if reply is not None else [], self.TRIES, this, done)
        self._call(self.MANAGER, "GetDevices", None, found)

    def _claim_next(self, paths: list[str], tries: int, this: int, done) -> None:
        if this != self.round:
            return
        if not paths:
            done()
            return
        path = paths[0]

        def answer(reply, error: str) -> None:
            in_use = error.endswith(".AlreadyInUse")
            if this != self.round or (error and not in_use):
                self._give_back(path)       # released meanwhile; or no answer in time, and it can still be claimed
            elif reply is not None:
                self.held.append(path)
            elif tries > 1:
                later(lambda: self._claim_next(paths, tries - 1, this, done), self.PAUSE_MS)
                return
            if error:
                log(f"fingerprint reader {path.rsplit('/', 1)[1]}: {error}")
            self._claim_next(paths[1:], tries, this, done)
        self._call(path, "Claim", self.GLib.Variant("(s)", ("",)), answer)

    def release(self) -> None:
        self.round += 1
        for path in self.held:
            self._give_back(path)
        self.held = []


@dataclass(eq=False)
class Item:
    """Eén BeginAuthentication: het verzoek, de aanroep die polkitd een antwoord moet krijgen, en (zodra het venster
    er is) de Afhandeling. eq=False: twee verzoeken zijn nooit 'gelijk', ook niet met dezelfde gegevens."""
    verzoek: bw.Verzoek
    aanroep: object                 # Gio.DBusMethodInvocation (of een nep in de tests)
    beantwoord: bool = False        # precies één antwoord per aanroep: daarna niets meer
    afhandeling: object = None
    venster: object = None


class Agent:
    """Het D-Bus-object voor polkitd, de wachtrij, en per verzoek een venster en een Afhandeling."""

    def __init__(self, Gio, GLib, Polkit, PolkitAgent, *, bus=None, autoriteit=None, subject=None,  # noqa: N803
                 sessie_maker=None, venster_maker=None, accounts=None, reader=None):
        self.Gio, self.GLib, self.Polkit, self.PolkitAgent = Gio, GLib, Polkit, PolkitAgent
        self.bus = bus                     # de systeembus (de gedeelde verbinding, net als Polkit.Authority)
        self.autoriteit = autoriteit       # Polkit.Authority: aanmelden en wie polkitd is
        self.subject = subject             # voor wie we de agent zijn: de sessie (of een proces, in de VM-proef)
        self.sessie_maker = sessie_maker or self._echte_sessie
        self.venster_maker = venster_maker or self._echt_venster
        self.accounts = accounts or bw.accounts
        self.reader = reader               # the fingerprint reader (start() makes the real one, on the same bus)
        self.wachtrij = bw.Wachtrij(self._toon)
        self.lopend: Item | None = None    # het verzoek met het open venster
        self.polkit_eigenaar = ""          # de unieke busnaam van polkitd (':1.12'): alleen die mag ons iets vragen
        self.aangemeld = False
        self.reg_id = 0
        self.code = 0                      # waarmee het programma stopt als start() mislukt

    # ------------------------------------------------------------ starten en stoppen ---

    def start(self) -> bool:
        """Het object op de bus zetten en bij polkitd aanmelden. False: lukte niet (zie self.code)."""
        Gio = self.Gio  # noqa: N806
        try:
            if self.bus is None:
                # De gedeelde verbinding: Polkit.Authority gebruikt dezelfde, en polkitd belt ons op de naam waarmee
                # we ons aanmeldden. Een eigen verbinding zou een andere naam hebben, en dan kwam er nooit iets binnen.
                self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            info = Gio.DBusNodeInfo.new_for_xml(AGENT_XML).interfaces[0]
            # register_object_with_closures2: GLib 2.84+ (daar geeft register_object een DeprecationWarning). Op een
            # oudere GLib (Ubuntu in CI: 2.80) bestaat alleen register_object, met dezelfde aanroep.
            registreer = getattr(self.bus, "register_object_with_closures2", None) or self.bus.register_object
            self.reg_id = registreer(PAD, info, self._methode, None, None)
            if self.autoriteit is None:
                self.autoriteit = self.Polkit.Authority.get_sync(None)
        except self.GLib.Error as e:
            # Geen systeembus of geen polkit: dan kan geen enkel wachtwoordvenster werken. Netjes stoppen (systemd
            # probeert het opnieuw; na drie keer neemt het venster van KDE het over).
            log(f"geen verbinding met de systeembus of polkit: {e.message}")
            self.code = 1
            return False
        if self.reader is None:
            self.reader = Reader(self.Gio, self.GLib, self.bus)
        self.autoriteit.connect("notify::owner", self._polkit_veranderd)
        if self.subject is None:
            # Als systemd-gebruikersdienst zit dit proces in geen enkele sessie; libpolkit neemt dan de 'Display'-
            # sessie van de gebruiker (de grafische), en polkitd doet hetzelfde: nagegaan met systemd-run --user.
            try:
                self.subject = self.Polkit.UnixSession.new_for_process_sync(os.getpid(), None)
            except self.GLib.Error as e:
                log(f"geen sessie gevonden: {e.message}")
                self.subject = None
        if self.subject is None:
            log("geen sessie gevonden voor dit proces")
            self.code = 1       # systemd start opnieuw; na drie keer neemt het venster van KDE het over
            return False
        return self._aanmelden(pogingen=10, bij_start=True)

    def _aanmelden(self, pogingen: int, bij_start: bool = False) -> bool:
        """Bij polkitd aanmelden, in de taal van BugOS (dan komen zijn meldingen ook in die taal)."""
        for poging in range(pogingen):
            try:
                self.autoriteit.register_authentication_agent_with_options_sync(
                    self.subject, bw.polkit_locale(), PAD, None, None)
            except self.GLib.Error as e:
                if "already exists" not in (e.message or ""):
                    log(f"aanmelden bij polkitd lukte niet: {e.message}")
                    self.code = 1   # systemd start opnieuw; na drie keer neemt het venster van KDE het over
                    return False
                # Er is al een agent voor deze sessie. Vaak onze vorige (net gecrasht, polkitd heeft het nog niet
                # gezien): even wachten. Alleen bij het starten: in de lus mag niets een seconde stilstaan.
                if bij_start and poging + 1 < pogingen:
                    time.sleep(1)
                continue
            self.aangemeld = True
            self.polkit_eigenaar = self._eigenaar()
            log(f"aangemeld bij polkitd voor {self._subject_tekst()}")
            return True
        log("er is al een ander wachtwoordvenster voor deze sessie" + ("; dit stopt" if bij_start else ""))
        self.code = 0           # geen fout: dan start systemd ons niet steeds opnieuw
        return False

    def _subject_tekst(self) -> str:
        try:
            return str(self.subject.to_string())
        except Exception:  # noqa: BLE001
            return "?"

    def _eigenaar(self) -> str:
        """De unieke busnaam van polkitd nu. Polkit.Authority weet hem meestal; was polkitd net pas gestart (door
        ons aanmelden), dan nog niet: dan vragen we het de bus zelf (snel, dat is dbus-broker, niet polkitd)."""
        try:
            naam = self.autoriteit.get_owner()
        except Exception:  # noqa: BLE001
            naam = None
        return naam or self._vraag_eigenaar()

    def _vraag_eigenaar(self) -> str:
        if self.bus is None:
            return ""
        GLib = self.GLib  # noqa: N806
        try:
            antwoord = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                          "GetNameOwner", GLib.Variant("(s)", (POLKIT_NAAM,)),
                                          GLib.VariantType("(s)"), self.Gio.DBusCallFlags.NONE, 2000, None)
            return str(antwoord.unpack()[0])
        except Exception:  # noqa: BLE001  (polkitd draait niet: dan is er niemand die ons iets mag vragen)
            return ""

    def stop(self, *_a) -> bool:
        """SIGTERM/SIGINT (einde sessie): wat open staat annuleren, afmelden, stoppen."""
        log("stopt")
        for item in self.wachtrij.alles_weg():
            self._beantwoord(item, "geannuleerd")
        if self.lopend is not None and self.lopend.afhandeling is not None:
            self.lopend.afhandeling.annuleer()
        self.afmelden()
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.quit()
        return False   # GLib.SOURCE_REMOVE: deze signaalbron is klaar

    def afmelden(self) -> None:
        if self.aangemeld:
            self.aangemeld = False
            try:
                self.autoriteit.unregister_authentication_agent_sync(self.subject, PAD, None)
            except Exception:  # noqa: BLE001  (polkitd al weg: dan zijn we ook al afgemeld)
                pass
        if self.reg_id and self.bus is not None:
            try:
                self.bus.unregister_object(self.reg_id)
            except Exception:  # noqa: BLE001
                pass
            self.reg_id = 0

    def _polkit_veranderd(self, *_a) -> None:
        """polkitd weg of opnieuw gestart (notify::owner): al zijn verzoeken en aanmeldingen zijn dan weg. Open
        venster dicht, wachtrij leeg, en bij de nieuwe polkitd opnieuw aanmelden (zoals libpolkit-agent zelf doet)."""
        try:
            nieuw = self.autoriteit.get_owner() or ""
        except Exception:  # noqa: BLE001
            nieuw = ""
        if nieuw == self.polkit_eigenaar:
            return          # bijv. polkitd die net pas startte door ons aanmelden: dezelfde naam, niets aan de hand
        oud, self.polkit_eigenaar = self.polkit_eigenaar, nieuw
        if oud:
            log("polkitd is weg of opnieuw gestart: open verzoeken vervallen")
            self.aangemeld = False
            for item in self.wachtrij.alles_weg():
                self._beantwoord(item, "geannuleerd")
            if self.lopend is not None and self.lopend.afhandeling is not None:
                self.lopend.afhandeling.polkit_annuleert()
        if nieuw and not self.aangemeld:
            later(lambda: self._aanmelden(pogingen=1))

    # ------------------------------------------------------------ de aanroepen van polkitd ---

    def _van_polkitd(self, afzender: str) -> bool:
        """Is de afzender polkitd? Het D-Bus-beleid laat alleen polkitd (en root) dit object aanroepen (nagegaan:
        /usr/share/dbus-1/system.d/org.freedesktop.PolicyKit1.conf); toch kijken we het zelf na, met de naam van nu.
        (Na een herstart van polkitd heeft de nieuwe nog geen aanmelding van ons, dus die kan ons nog niet bellen.)"""
        if not afzender:
            return False
        return afzender == self.polkit_eigenaar or afzender == self._eigenaar()

    def _methode(self, _verbinding, afzender, _pad, _interface, naam, params, aanroep) -> None:
        """BeginAuthentication of CancelAuthentication. Elke aanroep krijgt precies één antwoord, ook bij een fout in
        onze eigen code: anders blijft pkexec (en de app erachter) eeuwig wachten."""
        try:
            if not self._van_polkitd(str(afzender or "")):
                log(f"{naam} van {afzender}: geweigerd, dat is polkitd niet")
                aanroep.return_dbus_error(bw.GEWEIGERD, "Only polkitd may call this agent")
                return
            if naam == "CancelAuthentication":
                (cookie,) = params.unpack()
                self._intrekken(str(cookie))
                aanroep.return_value(None)
                return
            if naam != "BeginAuthentication":
                aanroep.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", "Unknown method")
                return
            verzoek = bw.Verzoek.uit_dbus(params.unpack())
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            try:
                aanroep.return_dbus_error(bw.GEWEIGERD, "Internal error in the BugOS password window")
            except Exception:  # noqa: BLE001
                pass
            return
        item = Item(verzoek, aanroep)
        try:
            if not verzoek.uids:
                log(f"{verzoek.action_id}: niemand mag hier toestemming voor geven")
                self._beantwoord(item, "geweigerd")
            elif not self.wachtrij.voeg_toe(item):
                log(f"{verzoek.action_id}: te veel verzoeken tegelijk")
                self._beantwoord(item, "geannuleerd")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self._beantwoord(item, "geweigerd")

    def _intrekken(self, cookie: str) -> None:
        """polkitd trekt een verzoek in (het programma dat het vroeg, stopte): het open venster dicht, of het
        wachtende verzoek uit de rij. Een cookie die we niet (meer) kennen: niets te doen."""
        if self.lopend is not None and self.lopend.verzoek.cookie == cookie:
            log(f"{self.lopend.verzoek.action_id}: ingetrokken door polkitd")
            if self.lopend.afhandeling is not None:
                self.lopend.afhandeling.polkit_annuleert()
            else:
                self._beantwoord(self.lopend, "geannuleerd")
            return
        item = self.wachtrij.haal_weg(lambda i: i.verzoek.cookie == cookie)
        if item is not None:
            self._beantwoord(item, "geannuleerd")

    def _beantwoord(self, item: Item, soort: str) -> None:
        """Het ene antwoord op een BeginAuthentication: 'ok' (leeg: de helper meldde het gelukte wachtwoord al zelf),
        'geannuleerd' (pkexec: 126, 'je klikte Annuleren') of 'geweigerd'. Daarna komt het volgende verzoek."""
        if item.beantwoord:
            return
        item.beantwoord = True
        try:
            if soort == "ok":
                item.aanroep.return_value(None)
            elif soort == "geannuleerd":
                item.aanroep.return_dbus_error(bw.GEANNULEERD, "Cancelled")
            else:
                item.aanroep.return_dbus_error(bw.GEWEIGERD, "Not possible")
        except Exception:  # noqa: BLE001  (polkitd al weg: het antwoord kan nergens heen, niets aan te doen)
            traceback.print_exc()
        log(f"{item.verzoek.action_id}: {soort}")
        if self.lopend is item:
            self.lopend = None
        if self.wachtrij.bezig is item:
            # Het volgende venster pas straks: nu zitten we nog midden in een signaal van dit venster.
            later(lambda: self.wachtrij.klaar(item))

    # ------------------------------------------------------------ één venster ---

    def _toon(self, item: Item) -> None:
        """Het venster voor dit verzoek, met zijn PAM-gesprek. Gaat er iets mis, dan 'geweigerd' en door."""
        verzoek = item.verzoek
        try:
            mensen = self.accounts(verzoek.uids)
            if not mensen:
                log(f"{verzoek.action_id}: geen bekend account om toestemming te geven")
                self._beantwoord(item, "geweigerd")
                return
            app = bw.app_van_proces(verzoek.pid("polkit.subject-pid"))
            venster = self.venster_maker(verzoek, app, mensen)
            item.venster = venster
            afhandeling = bw.Afhandeling(verzoek, self.sessie_maker, lambda soort: self._beantwoord(item, soort),
                                         venster, mensen[0].uid, self.reader)
            venster.toestaan.connect(afhandeling.geef_wachtwoord)
            venster.annuleren.connect(afhandeling.annuleer)
            venster.account_gekozen.connect(afhandeling.kies_account)
            item.afhandeling = afhandeling
            self.lopend = item
            log(f"{verzoek.action_id}: venster open")
            afhandeling.begin()
            if not item.beantwoord:      # (een account zonder wachtwoord kan meteen klaar zijn)
                venster.toon()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self._beantwoord(item, "geweigerd")
            try:
                if item.afhandeling is not None:
                    # Het PAM-gesprek liep misschien al (de helper wacht op een wachtwoord): stoppen, en het venster
                    # dicht. Het antwoord is al gegeven; annuleer() geeft er geen tweede.
                    item.afhandeling.annuleer()
                elif item.venster is not None:
                    item.venster.sluit()
            except Exception:  # noqa: BLE001
                pass

    def _echte_sessie(self, uid: int, cookie: str):
        """Het echte PAM-gesprek: polkit start daarvoor zijn helper (setuid root), die met PAM praat en het
        resultaat zelf aan polkitd meldt."""
        return self.PolkitAgent.Session.new(self.Polkit.UnixUser.new(uid), cookie)

    @staticmethod
    def _echt_venster(verzoek: bw.Verzoek, app: bw.App, mensen: list[bw.Account]):
        from bugos_wachtwoord_venster import WachtwoordVenster
        # Het programma zichtbaar alleen bij pkexec zonder eigen regel: bij een eigen BugOS-regel ligt het programma
        # al vast in die regel (exec.path), en zegt de kop het al in gewone woorden. In Details staat het altijd.
        opdracht = bw.pkexec_opdracht(verzoek) if verzoek.action_id == bw.PKEXEC_ACTIE else ""
        return WachtwoordVenster(bw.reden(verzoek), bw.uitleg(app.naam, any(a.ik for a in mensen), app.bekend),
                                 mensen, mensen[0].uid, bw.systeem_zin(verzoek), opdracht, bw.details(verzoek, app))


# ------------------------------------------------------------------- de programma-standen ---

def draai(argv: list[str], modules) -> int:
    """De agent zelf: de app (BugOS-stijl, licht/donker live), aanmelden, en wachten op polkitd."""
    from bugos_ui import maak_app
    app = maak_app("bugos-wachtwoord", "bugos-wachtwoord", argv)
    # Het venster sluiten mag de agent niet stoppen: hij wacht op het volgende verzoek.
    app.setQuitOnLastWindowClosed(False)
    lus = app.eventDispatcher().metaObject().className()
    if "Glib" not in lus:
        # Zonder de GLib-lus komen de aanroepen van polkitd nooit binnen (nagegaan: met QT_NO_GLIB=1 vuurt niets).
        log(f"Qt draait zonder GLib-lus ({lus})")
        return GEEN_GLIB
    agent = Agent(*modules)
    if not agent.start():
        return agent.code
    import signal
    glib = modules[1]
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        vang_signaal(glib, sig, agent.stop)
    code = app.exec()
    agent.afmelden()
    return code


def zelftest() -> int:
    """Kan het BugOS-venster hier draaien? PyGObject, de typelibs van polkit, en een Qt met GLib-lus waarin een
    GLib-bron ook echt afgaat. Voor de bouw (build.sh) en de tests: 0 = ja."""
    try:
        _gio, glib, _polkit, _agent = gi_laden()
    except (ImportError, ValueError) as e:
        print(f"zelftest: PyGObject of de polkit-typelib ontbreekt: {e}")
        return 1
    from PySide6.QtCore import QCoreApplication, QTimer
    app = QCoreApplication.instance() or QCoreApplication(["bugos-wachtwoord"])
    lus = app.eventDispatcher().metaObject().className()
    gezien = []

    def glib_bron() -> bool:
        gezien.append(True)
        app.quit()
        return False

    glib.idle_add(glib_bron)
    QTimer.singleShot(3000, app.quit)   # noodrem: zonder GLib-lus komt de bron nooit
    app.exec()
    print(f"zelftest: Qt-lus {lus}; GLib-bron in de Qt-lus: {'ja' if gezien else 'nee'}")
    kde = "ja" if os.access(KDE_AGENT, os.X_OK) else "nee"
    print(f"zelftest: vangnet (het venster van KDE) aanwezig: {kde}")
    return 0 if ("Glib" in lus and gezien) else 1
