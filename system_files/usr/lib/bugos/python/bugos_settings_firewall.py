"""Settings > Account and privacy > Firewall: the sub-page behind the Firewall row of Privacy and security.

Like Windows 11's "Firewall & network protection" with "Allow an app through firewall" and "Restore firewalls to
default": the switch, the zone each network connection uses, what that zone lets in (Default from the shipped zone
file, Added by you or an app, with Remove), the apps that listen for connections and whether the network reaches
them, Restore defaults, and Details for the recent changes. The backend is bugos_firewall; changes go through
/usr/libexec/bugos-firewall-root (polkit org.bugos.firewall.*), diagnostics to the journal (journalctl -t
bugos-firewall), never on the page.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import bugos_config as bi
import bugos_files_silent as silent
import bugos_firewall as fw
import bugos_pictures
from bugos_base import TAAL
from bugos_report import can_read_system_journal
from bugos_settings_onderdelen import Blad, Follow, keep_focus, op_achtergrond, schuifje, run_dialog
from bugos_settings_outside import NETWORK, Outside
from bugos_settings_power import ListDialog, when
from bugos_ui import Chip, Knop, Rij, leeg_groep, t, vraag_ja
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QWidget


def known_process(process: str) -> tuple[str, str] | None:
    """(name, line icon) of a process that often listens for connections; None for others."""
    samba = t("Bestandsdeling (Samba)", "File sharing (Samba)")
    return {
        "steam": ("Steam", "spel"), "steamwebhelper": ("Steam", "spel"),
        "kdeconnectd": (t("Telefoonkoppeling", "Phone Link"), "telefoon"),
        "sshd": (t("SSH-server", "SSH server"), "terminal"),
        "cupsd": (t("Afdrukservice", "Print service"), "printer"),
        "avahi-daemon": (t("Netwerkdetectie", "Network discovery"), "wereld"),
        "systemd-resolve": (t("DNS-resolver", "DNS resolver"), "wereld"),
        "NetworkManager": ("NetworkManager", "wifi"),
        "chronyd": (t("Tijdsynchronisatie", "Time sync"), "klok"),
        "smbd": (samba, "map"), "nmbd": (samba, "map"),
        "krfb": (t("Schermdeling", "Screen sharing"), "schermen"),
        "waydroid": ("Android", "telefoon"),
    }.get(process)


def reach_text(state: str) -> str:
    return {"allowed": t("Toegestaan", "Allowed"), "blocked": t("Geblokkeerd", "Blocked"),
            "local": t("Alleen lokaal", "Local only")}[state]


def kind_of(kind: str) -> tuple[str, str]:
    """(name, line icon) of a NetworkManager connection type."""
    vpn, mobile = (t("VPN", "VPN"), "slot"), (t("Mobiel netwerk", "Mobile network"), "telefoon")
    return {"802-11-wireless": (t("Wifi", "Wi-Fi"), "wifi"), "802-3-ethernet": (t("Ethernet", "Ethernet"), "kabel"),
            "gsm": mobile, "cdma": mobile, "bluetooth": (t("Bluetooth", "Bluetooth"), "bluetooth"),
            "vpn": vpn, "wireguard": vpn, "tun": vpn}.get(kind, (t("Netwerk", "Network"), "wereld"))


ORDER = {"allowed": 0, "blocked": 1, "local": 2}
_APP_UNIT = re.compile(r"^app-(?:flatpak-|gnome-|kde-)?(.+?)(?:@[^.]*\.service|-\d+\.scope|\.service)$")


def _desktop(app_id: str) -> dict[str, str]:
    """Name (in the UI language) and Icon of an app's .desktop file, wherever XDG keeps it ({} when none)."""
    dirs = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")]
    dirs += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    for d in dirs:
        try:
            text = silent.text_of(Path(d) / "applications" / f"{app_id}.desktop")
        except OSError:
            continue
        entry: dict[str, str] = {}
        group = ""
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("["):
                group = line
            elif group == "[Desktop Entry]" and "=" in line:
                k, v = line.split("=", 1)
                entry.setdefault(k.strip(), v.strip())
        name = entry.get(f"Name[{TAAL}]") or entry.get("Name", "")
        return {"name": name, "icon": entry.get("Icon", "")} if name else {}
    return {}


def app_of(x: fw.Listener) -> tuple[str, str | QIcon]:
    """(name, icon) of what listens: the app's own name, a known service, the unit's description, the process, or
    'System service' for a socket whose owner is not visible."""
    m = _APP_UNIT.match(x.unit)
    if m:
        entry = _desktop(m.group(1))
        if entry:
            ic = bugos_pictures.icon(entry["icon"])
            known = known_process(x.process)
            return entry["name"], ic if not ic.isNull() else (known[1] if known else "apps")
    known = known_process(x.process)
    if known:
        return known
    if x.description:
        return x.description, "computer"
    if x.process:
        return x.process, "apps"
    return t("Systeemservice", "System service"), "computer"


def ports_text(ports: list[tuple[int, int, str]]) -> str:
    """'TCP 22', 'TCP and UDP 1714–1764', 'TCP 27036 · UDP 27031–27036'."""
    by_proto: dict[str, list[str]] = {}
    for lo, hi, proto in sorted(set(ports), key=lambda p: (p[2], p[0], p[1])):
        by_proto.setdefault(proto, []).append(str(lo) if lo == hi else f"{lo}–{hi}")
    if set(by_proto) == {"tcp", "udp"} and by_proto["tcp"] == by_proto["udp"]:
        return t("TCP en UDP {p}", "TCP and UDP {p}").format(p=", ".join(by_proto["tcp"]))
    return " · ".join(f"{proto.upper()} {', '.join(p)}" for proto, p in by_proto.items())


def rule_title(r: fw.Rule) -> str:
    if r.kind == "all":
        return t("Alle inkomende verbindingen", "All incoming connections")
    if r.kind == "rich":
        return t("Geavanceerde regels ({n})", "Advanced rules ({n})").format(n=r.value)
    if r.kind == "port":
        lo, hi, proto = r.ports[0]
        if lo == hi:
            return t("Poort {p} ({proto})", "Port {p} ({proto})").format(p=lo, proto=proto.upper())
        text = t("Poorten {lo}–{hi} ({proto})", "Ports {lo}–{hi} ({proto})")
        return text.format(lo=lo, hi=hi, proto=proto.upper())
    if r.kind == "service" and r.value == "bugos-phone-link":
        return t("Telefoonkoppeling", "Phone Link")   # BugOS's own rule (bugos_phone_link), in the UI language
    if r.kind == "service" and r.value == "bugos-steam":
        return t("Steam (lokaal netwerk)", "Steam (local network)")   # BugOS's own default rule (build.sh)
    return r.name or r.value


def _chip(text: str, kind: str) -> Chip:
    chip = Chip(text, kind)
    chip.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return chip


def _row(icon, title: str, text: str, right: QWidget) -> Rij:
    """A row whose title wraps: with a chip on the right it cannot stack, and on a half screen in Dutch a long title
    ('Poorten 1025–65535 (UDP)') next to a chip would otherwise make the page slide sideways."""
    row = Rij(icon, title, text, right)
    row.titel.setWordWrap(True)
    return row


def zone_name(st: fw.Status, zone: str) -> str:
    if zone == "FedoraWorkstation":   # the zone of BugOS for networks you trust; Windows calls that a private network
        return t("Privénetwerk", "Private network")
    z = st.zones.get(zone)
    if z is not None:
        return z.short
    shipped = fw.shipped_zone(zone)
    return shipped["short"] if shipped else zone


def change_text(c: fw.Change) -> str:
    return {
        ("add", True): t("{name} toegevoegd.", "{name} added."),
        ("add", False): t("Kan {name} niet toevoegen.", "Couldn't add {name}."),
        ("remove", True): t("{name} verwijderd.", "{name} removed."),
        ("remove", False): t("Kan {name} niet verwijderen.", "Couldn't remove {name}."),
        ("restore", True): t("Standaardinstellingen hersteld.", "Defaults restored."),
        ("restore", False): t("Kan de standaardinstellingen niet herstellen.", "Couldn't restore defaults."),
        ("on", True): t("Firewall aangezet.", "Firewall turned on."),
        ("on", False): t("Kan de firewall niet aanzetten.", "Couldn't turn on the firewall."),
        ("off", True): t("Firewall uitgezet.", "Firewall turned off."),
        ("off", False): t("Kan de firewall niet uitzetten.", "Couldn't turn off the firewall."),
    }[c.action, c.ok].format(name=rule_title(c.rule) if c.rule else "")


class ActivityDialog(ListDialog):
    """Details: the recent firewall changes."""

    def __init__(self, parent: QWidget, changes: list[fw.Change]):
        super().__init__(parent, t("Firewallactiviteit", "Firewall activity"))
        g = self.group()
        self.rows = [g.voeg(Rij("klok", when(c.time), change_text(c), None, hoogte=48)) for c in changes]
        if not changes:
            g.voeg(Rij("info", t("Geen recente wijzigingen", "No recent changes"), "", hoogte=48))
        self.done_building()


class FirewallPage(Blad):
    """A sub-page of Privacy and security (Account and privacy)."""

    sleutel, icoon = "firewall", "schild"
    titel_nl, titel_en = "Firewall", "Firewall"
    uitleg_nl = "Inkomende verbindingen, toegestane apps en poorten."
    uitleg_en = "Incoming connections, allowed apps and ports."
    zoekwoorden = ("firewall firewalld zone poorten poort inkomend binnenkomend verbindingen toestaan blokkeren "
                   "luisteren standaardinstellingen herstellen regels netwerkprofiel "
                   "firewall firewalld zone ports port incoming connections allow block listening apps restore "
                   "defaults rules network profile allow an app through firewall")
    # Extra words for single settings in Settings search (tools/build-settings-index.py), by anchor.
    setting_keywords = {"restore-defaults": "reset firewall terugzetten"}

    def bouw(self) -> None:
        self.status: fw.Status | None = None
        self.status_card = self.kaart()
        self.switch = schuifje(True, self.set_on)
        self.switch.setEnabled(False)
        self.switch_row = self.status_card.voeg(Rij("schild", t("Firewall", "Firewall"), "", self.switch))
        self.default_row = self.status_card.voeg(_row("huis", t("Standaardzone", "Default zone"),
                                                     t("Voor nieuwe netwerken", "For new networks"),
                                                     _chip("…", "grijs")))
        self.networks_card = self.kaart(t("Netwerkverbindingen", "Network connections"))
        self.networks_head = self._heading(self.networks_card)
        self.allowed_card = self.kaart(t("Toegestaan binnenkomend", "Allowed incoming"))
        self.allowed_head = self._heading(self.allowed_card)
        self.apps_card = self.kaart(t("Apps die luisteren naar verbindingen", "Apps listening for connections"))
        self.rule_rows: dict[tuple[str, str, str], Rij] = {}
        self.app_rows: dict[str, Rij] = {}
        self.network_rows: list[Rij] = []

        buttons = QWidget()
        lay = QHBoxLayout(buttons)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.restore_button = Knop(t("Standaardinstellingen herstellen", "Restore defaults"), "gewoon", "lijn:ongedaan")
        self.restore_button.clicked.connect(self.restore)
        self.details_button = Knop(t("Details", "Details"), "stil", "lijn:info")
        self.details_button.setAccessibleDescription(t("Firewallactiviteit", "Firewall activity"))
        self.details_button.clicked.connect(self.details)
        # The changes are in the system's journal, and a standard account may not read that.
        self.details_button.setVisible(fw.SAMPLE or can_read_system_journal())
        lay.addWidget(self.restore_button)
        lay.addWidget(self.details_button)
        lay.addStretch(1)
        self.lay.addWidget(buttons)
        for w in (self.networks_card, self.networks_head, self.allowed_card, self.allowed_head, self.restore_button):
            w.hide()
        self.follow = Follow(self, fw.status, self.show_status, wake=Outside(signals=NETWORK))   # a VPN, a hotspot, a network

    def _heading(self, card) -> QWidget:
        return self.lay.itemAt(self.lay.indexOf(card) - 1).widget()

    # ---- reading
    def ververs(self) -> None:
        self.follow.now()

    def show_status(self, st: fw.Status | None) -> None:
        if st is None:
            return
        self.status = st
        on = st.on
        self.switch.setVisible(st.state != "missing")
        self.switch.zet_stil(on)
        self.switch.setEnabled(st.state != "missing")
        if st.state == "missing":
            self.switch_row.zet_uitleg(t("Niet beschikbaar op deze computer", "Not available on this computer"))
        elif on:
            self.switch_row.zet_uitleg(t("Aan · houdt inkomende verbindingen tegen waar je niet om vroeg",
                                         "On · blocks incoming connections you did not ask for"))
        else:
            self.switch_row.zet_uitleg(t("Uit · andere apparaten op het netwerk kunnen deze computer bereiken",
                                         "Off · other devices on the network can reach this computer"))
        self.default_row.setVisible(on and bool(st.default_zone))
        chip = self.default_row.findChild(Chip)
        if chip is not None:
            chip.setText(zone_name(st, st.default_zone))
        self.restore_button.setVisible(st.state != "missing")

        leeg_groep(self.networks_card)
        self.network_rows = []
        for c in st.connections if on else []:
            kind, icon = kind_of(c.kind)
            self.network_rows.append(self.networks_card.voeg(_row(icon, c.name, kind,
                                                                 _chip(zone_name(st, c.zone), "grijs"))))
        for w in (self.networks_card, self.networks_head):
            w.setVisible(on and bool(st.connections))

        with keep_focus(self.allowed_card):
            self.show_rules(st)
        self.show_apps(st)

    def show_rules(self, st: fw.Status) -> None:
        leeg_groep(self.allowed_card)
        self.rule_rows = {}
        zones = [st.zones[z] for z in st.used_zones() if z in st.zones] if st.on else []
        for zone in zones:
            # Services as the zone lists them, then ports by number (TCP before UDP), then the rest.
            rules = sorted(zone.rules, key=lambda r: (r.kind != "service", r.kind != "port",
                                                      r.ports[0][::-1] if r.kind == "port" else ()))
            for r in rules:
                title = rule_title(r)
                removable = not r.default and r.kind in ("service", "port")
                parts = [t("Toegevoegd", "Added")] if removable else []
                if zone.name not in st.network_zones():
                    parts.insert(0, t("Alleen vanaf {a}", "Only from {a}").format(a=", ".join(st.sources[zone.name])))
                if len(zones) > 1:
                    parts.insert(0, zone_name(st, zone.name))
                if r.kind in ("service", "rich"):
                    parts.append(ports_text(r.ports))
                if r.ports:
                    users = sorted({app_of(x)[0] for x in fw.users_of(r, st)})
                    parts.append(t("Gebruikt door {apps}", "Used by {apps}").format(apps=", ".join(users)) if users
                                 else t("Niet in gebruik", "Not in use"))
                if removable:
                    right = Knop(t("Verwijderen", "Remove"), "gewoon", "lijn:prullenbak")
                    right.setAccessibleDescription(title)
                    right.clicked.connect(lambda _c=False, z=zone.name, rule=r, n=title: self.remove(z, rule, n))
                else:
                    right = _chip(t("Standaard", "Default") if r.default else t("Toegevoegd", "Added"), "grijs")
                row = _row("vink", title, " · ".join(p for p in parts if p), right)
                self.allowed_card.voeg(row)
                self.rule_rows[(zone.name, r.kind, r.value)] = row
        if zones and not self.rule_rows:
            self.allowed_card.voeg(Rij("schild", t("Niets", "Nothing"),
                                       t("Alleen antwoorden op verbindingen die deze computer maakt",
                                         "Only replies to connections this computer makes")))
        for w in (self.allowed_card, self.allowed_head):
            w.setVisible(bool(zones))

    def show_apps(self, st: fw.Status) -> None:
        leeg_groep(self.apps_card)
        self.app_rows = {}
        groups: dict[str, list[fw.Listener]] = {}
        icons: dict[str, str | QIcon] = {}
        for x in st.listeners:
            name, icon = app_of(x)
            groups.setdefault(name, []).append(x)
            icons.setdefault(name, icon)

        def state_of(items: list[fw.Listener]) -> str:
            return min((fw.reach(x, st) for x in items), key=lambda s: ORDER[s])

        for name in sorted(groups, key=lambda n: (ORDER[state_of(groups[n])], n.lower())):
            items = groups[name]
            state = state_of(items)
            shown = [x for x in items if not x.local] or items
            row = _row(icons[name], name, ports_text([(x.port, x.port, x.proto) for x in shown]),
                      _chip(reach_text(state), "grijs"))
            row.setProperty("reach", state)
            self.apps_card.voeg(row)
            self.app_rows[name] = row
        if not groups:
            self.apps_card.voeg(Rij("apps", t("Geen apps luisteren naar verbindingen",
                                              "No apps are listening for connections"), ""))

    # ---- actions
    def set_on(self, on: bool) -> None:
        if not on and not vraag_ja(
                self, t("Firewall uitzetten?", "Turn off the firewall?"),
                t("Andere apparaten op het netwerk kunnen deze computer dan bereiken.",
                  "Other devices on the network can then reach this computer."),
                t("Uitzetten", "Turn off"), enter_is_nee=True):
            self.switch.zet_stil(True)
            return
        self.switch.setEnabled(False)

        def done(ok) -> None:
            if not ok:
                self.melding.toon(t("De firewall is niet gewijzigd.", "The firewall wasn't changed."), "fout")
            else:
                self.melding.toon(t("De firewall staat aan." if on else "De firewall staat uit.",
                                    "The firewall is on." if on else "The firewall is off."), "goed")
        self.follow.change(lambda: bi.zet_firewall(on), done)

    def remove(self, zone: str, rule: fw.Rule, name: str) -> None:
        if not vraag_ja(self, t("{name} verwijderen?", "Remove {name}?").format(name=name),
                        t("Andere apparaten kunnen er dan geen verbinding meer mee maken.",
                          "Other devices can then no longer connect to it."),
                        t("Verwijderen", "Remove"), enter_is_nee=True):
            return

        def done(result) -> None:
            if result == "ok":
                self.melding.toon(t("{name} verwijderd.", "{name} removed.").format(name=name), "goed")
            elif result != "cancelled":
                self.melding.toon(t("Kan {name} niet verwijderen.", "Couldn't remove {name}.").format(name=name),
                                  "fout")
        self.follow.change(lambda: fw.remove_rule(zone, rule.kind, rule.value), done)

    def restore(self) -> None:
        text = t("Dit verwijdert elke firewallregel die jij of apps hebben toegevoegd.",
                 "This removes every firewall rule you or apps added.")
        if self.status is not None and not self.status.on:
            text = t("Dit zet de firewall aan en verwijdert elke firewallregel die jij of apps hebben toegevoegd.",
                     "This turns the firewall on and removes every firewall rule you or apps added.")
        if not vraag_ja(self, t("Standaardinstellingen herstellen?", "Restore defaults?"), text,
                        t("Herstellen", "Restore"), enter_is_nee=True):
            return
        self.restore_button.setEnabled(False)

        def done(result) -> None:
            self.restore_button.setEnabled(True)
            if result == "ok":
                self.melding.toon(t("Standaardinstellingen hersteld.", "Defaults restored."), "goed")
            elif result != "cancelled":
                self.melding.toon(t("Kan de standaardinstellingen niet herstellen.", "Couldn't restore defaults."),
                                  "fout")
        self.follow.change(fw.restore_defaults, done)

    def details(self) -> None:
        def show(changes) -> None:
            run_dialog(ActivityDialog(self, changes or []))
        op_achtergrond(self, fw.recent_changes, show)
