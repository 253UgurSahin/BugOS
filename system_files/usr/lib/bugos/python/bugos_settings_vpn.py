"""BugOS Settings: the page VPN (Wi-Fi and internet). What it does is in bugos_vpn."""

from __future__ import annotations

from pathlib import Path

import bugos_kiezer as kiezer
import bugos_vpn as vpns
from bugos_ui import Knop, Rij, leeg_groep, t, vraag_ja, vraag_tekst
from bugos_settings_onderdelen import (Blad, Follow, kaart_zonder_kop, keep_focus, log_hidden, meer_knop, op_achtergrond,
                                       schuifje)
from bugos_settings_outside import NETWORK, Outside
from PySide6.QtWidgets import QHBoxLayout, QWidget


class VpnPage(Blad):
    sleutel, icoon = "vpn", "schild"
    titel_nl, titel_en = "VPN", "VPN"
    uitleg_nl = "Verbind veilig met je werk of via je VPN-dienst."
    uitleg_en = "Connect securely to work or through your VPN provider."
    zoekwoorden = "vpn wireguard openvpn ovpn werk privacy tunnel vpn wireguard openvpn ovpn work privacy tunnel private network"

    def bouw(self) -> None:
        self.add_button = Knop(t("Bestand kiezen…", "Choose file…"), "rand", "lijn:map")
        self.add_button.clicked.connect(lambda _c=False: self.add())
        kaart_zonder_kop(self.lay).voeg(Rij(
            "plus", t("VPN toevoegen", "Add VPN"),
            t("Met het bestand van je werk of VPN-dienst (.conf of .ovpn).",
              "With the file from your work or VPN provider (.conf or .ovpn)."), self.add_button))
        self.list = kaart_zonder_kop(self.lay)
        self.list.hide()
        self.rows: dict[str, Rij] = {}
        self.switches: dict = {}
        self.listed = None
        self.busy: set[str] = set()   # being connected or disconnected now
        self.follow = Follow(self, vpns.connections, self.show_list, wake=Outside(signals=NETWORK))

    def ververs(self) -> None:
        self.follow.now()

    def show_list(self, found: list[vpns.Vpn] | None) -> None:
        if found is None:
            log_hidden("VPN connections", "NetworkManager does not answer")
            return
        self.list.setVisible(bool(found))
        listed = [(v.uuid, v.name) for v in found]
        if listed != self.listed:
            self.listed = listed
            with keep_focus(self.list):
                self.make_rows(found)
        self.now = {v.uuid: v for v in found}
        for v in found:
            if v.uuid not in self.busy:
                self.switches[v.uuid].zet_stil(v.active)
                self.rows[v.uuid].zet_uitleg(self.line(v))

    @staticmethod
    def line(v: vpns.Vpn) -> str:
        state = t("Verbonden", "Connected") if v.active else t("Niet verbonden", "Not connected")
        return " · ".join([state, *([t("verbindt automatisch", "connects automatically")] if v.automatic else [])])

    def make_rows(self, found: list[vpns.Vpn]) -> None:
        leeg_groep(self.list)
        self.rows, self.switches = {}, {}
        for v in found:
            switch = self.switches[v.uuid] = schuifje(v.active, lambda on, key=v.uuid: self.connect_vpn(key, on))
            right = QWidget()
            lay = QHBoxLayout(right)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(10)
            lay.addWidget(switch)
            lay.addWidget(meer_knop(lambda key=v.uuid: self.menu(key)))
            self.rows[v.uuid] = self.list.voeg(Rij("schild", v.name, "", right))
            switch.setAccessibleName(v.name)

    def menu(self, uuid: str) -> list:
        v = self.now[uuid]
        items = []
        if v.kind == "wireguard":   # (NetworkManager does not do this for the other kinds)
            items.append(("vink" if v.automatic else "verversen", t("Automatisch verbinden", "Connect automatically"),
                          lambda: op_achtergrond(self, lambda: vpns.set_automatic(uuid, not v.automatic), self.changed)))
        else:
            items.append(("sleutel", t("Inloggegevens wijzigen…", "Change sign-in…"), lambda: self.sign_in(uuid)))
        return [*items, ("prullenbak", t("Verwijderen", "Remove"), lambda: self.remove(uuid))]

    def changed(self, ok) -> None:
        if not ok:
            self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
        self.follow.now()

    def connect_vpn(self, uuid: str, on: bool) -> None:
        v = self.now[uuid]
        self.busy.add(uuid)
        self.switches[uuid].setEnabled(False)
        self.rows[uuid].zet_uitleg(t("Verbinden…", "Connecting…") if on else t("Verbreken…", "Disconnecting…"))

        def done(wrong) -> None:
            self.busy.discard(uuid)
            if uuid in self.switches:
                self.switches[uuid].setEnabled(True)
            if wrong == "login":
                self.melding.toon(t("De gebruikersnaam of het wachtwoord klopt niet.", "The user name or password is not right."),
                                  "fout", t("Inloggen", "Sign in"), lambda: self.sign_in(uuid, connect=True))
            elif wrong != "":
                self.melding.toon((t("Verbinden met {name} lukte niet.", "Couldn't connect to {name}.") if on else
                                   t("Verbreken lukte niet.", "Disconnecting did not work.")).format(name=v.name), "fout")
            else:
                self.melding.hide()
            self.follow.now()
        op_achtergrond(self, lambda: vpns.connect(v, on), done)

    def add(self, path: str = "") -> None:
        path = path or kiezer.kies_bestand(self, t("VPN toevoegen", "Add VPN"), str(Path.home() / "Downloads"),
                                           t("VPN-bestanden", "VPN files") + " (*.conf *.ovpn);;"
                                           + t("Alle bestanden", "All files") + " (*)")
        if not path:
            return
        self.add_button.setEnabled(False)

        def done(outcome) -> None:
            self.add_button.setEnabled(True)
            uuid, wrong = outcome or ("", "save")
            if wrong:
                self.melding.toon({
                    "file": t("Dit is geen VPN-bestand.", "This is not a VPN file."),
                    "openvpn": t("OpenVPN werkt niet op deze computer.", "OpenVPN does not work on this computer."),
                }.get(wrong, t("De VPN toevoegen lukte niet.", "Couldn't add the VPN.")), "fout")
                return
            self.melding.toon(t("{name} is toegevoegd.", "{name} was added.").format(name=Path(path).stem), "goed")
            self.follow.now()
            if vpns.file_kind(path) == "openvpn" and vpns.needs_login(path):
                self.sign_in(uuid)
        op_achtergrond(self, lambda: vpns.add(path), done)

    def sign_in(self, uuid: str, connect: bool = False) -> None:
        user = vraag_tekst(self, t("Inloggen bij de VPN", "Sign in to the VPN"), t("Gebruikersnaam", "User name"),
                           ok=t("Volgende", "Next"))
        if not user:
            return
        password = vraag_tekst(self, t("Inloggen bij de VPN", "Sign in to the VPN"),
                               t("Wachtwoord van {user}", "Password of {user}").format(user=user), wachtwoord=True)
        if not password:
            return

        def done(ok) -> None:
            if ok and connect and uuid in self.now:
                self.connect_vpn(uuid, True)
            else:
                self.changed(ok)
        op_achtergrond(self, lambda: vpns.login(uuid, user, password), done)

    def remove(self, uuid: str) -> None:
        name = self.now[uuid].name
        if vraag_ja(self, t("VPN verwijderen?", "Remove VPN?"),
                    t("{name} wordt van deze computer verwijderd.", "{name} will be removed from this computer.").format(name=name),
                    t("Verwijderen", "Remove"), enter_is_nee=True):
            op_achtergrond(self, lambda: vpns.remove(uuid), self.changed)
