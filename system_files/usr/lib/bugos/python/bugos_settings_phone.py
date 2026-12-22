"""BugOS Settings: Devices > Mobile devices (Phone Link, key 'telefoon') and Updates and system > Nearby sharing
(key 'nearby'), with the dialog that pairs a phone or a computer.

Where Windows 11 puts them: Bluetooth & devices > Mobile devices, and System > Nearby sharing. The backend is KDE
Connect through bugos_phone_link: the switch and the choice save ~/.config/bugos/phone-link.json and start or stop
kdeconnectd (bugos-phone-link.service) and the firewall rule "Phone Link". Opening a page never starts the daemon.
Both pages are hidden when KDE Connect's daemon is not installed (journal: journalctl -t bugos-settings). Diagnostics
go to journalctl -t bugos-phone-link, never on the page.
"""

from __future__ import annotations

import bugos_phone_link as pl
import bugos_settings_dependencies as deps
from bugos_settings_onderdelen import Blad, Keuzes, beta_row, log_hidden, meer_knop, op_achtergrond, schuifje
from bugos_settings_onderdelen import run_dialog
from bugos_ui import LIJN, Groep, Knop, Rij, label, leeg_groep, sectie, start, t, vraag_ja, vraag_tekst
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

LIJN.setdefault("delen", pl.SHARE_ICON)
REFRESH_MS = 5000          # battery and connection while the page is open
PAIR_POLL_MS = 1500


def _hidden_unless_available(what: str) -> bool:
    if pl.available():
        return True
    log_hidden(what, "KDE Connect's daemon (kdeconnectd) is not installed")
    return False


def _buttons(*widgets: QWidget) -> QWidget:
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    for w in widgets:
        lay.addWidget(w)
    return box


def load_state() -> dict:
    """Everything a page shows, read in the background. The daemon is asked only when it runs already."""
    cfg = pl.load()
    on = pl.running()
    return {"cfg": cfg, "running": on, "devices": pl.devices() if on else [],
            "name": pl.this_name() if on else "", "blocked": pl.wanted(cfg) and pl.firewall_blocks()}


def apply_result_text(result: str, on: bool, what: str) -> str:
    if result == "firewall":
        return (t("{w} staat aan, maar de firewallregel kon niet worden toegevoegd.",
                  "{w} is on, but the firewall rule couldn't be added.") if on
                else t("{w} staat uit, maar de firewallregel kon niet worden verwijderd.",
                       "{w} is off, but the firewall rule couldn't be removed.")).format(w=what)
    return (t("Kan {w} niet aanzetten.", "Couldn't turn on {w}.") if on
            else t("Kan {w} niet uitzetten.", "Couldn't turn off {w}.")).format(w=what)


class PhoneLinkPage(Blad):
    """Devices > Mobile devices."""

    sleutel, icoon = "telefoon", "telefoon"
    titel_nl, titel_en = "Mobiele apparaten", "Mobile devices"
    uitleg_nl, uitleg_en = "Je telefoon gebruiken vanaf deze pc.", "Use your phone from this PC."
    zoekwoorden = ("phone link telefoon telefoonkoppeling mobiel mobile devices android iphone kde connect kdeconnect "
                   "koppelen pair meldingen notifications sms klembord clipboard bestanden files batterij battery "
                   "afstandsbediening remote presenter bellen ring find my phone")
    setting_keywords = {"phone-link": "kde connect your phone je telefoon", "ring-my-phone": "find my phone zoek"}
    # Without KDE Connect's daemon the page is not in the sidebar or search; 'bugos-settings telefoon' opens
    # Bluetooth instead.
    instead = "bluetooth"

    @staticmethod
    def shown() -> bool:
        return _hidden_unless_available("Mobile devices")

    def bouw(self) -> None:
        self.state: dict = {"cfg": pl.load(), "running": False, "devices": [], "name": "", "blocked": False}
        self.busy = False
        top = self.kaart()
        self.switch = schuifje(bool(self.state["cfg"]["phone_link"]), self.set_on)
        self.switch_row = top.voeg(Rij("telefoon", t("Telefoonkoppeling", "Phone Link"),
                                       t("Meldingen, bestanden en meer van je telefoon op deze pc.",
                                         "Your phone's notifications, files and more on this PC."), self.switch))
        self.deps = deps.Notes(self)
        self.deps.attach("phone-link-firewall", self.switch_row)
        self.phones_heading = sectie(t("Je telefoons", "Your phones"), wrap=True)
        self.lay.addWidget(self.phones_heading)
        self.phones = QWidget()
        self.phones_lay = QVBoxLayout(self.phones)
        self.phones_lay.setContentsMargins(0, 0, 0, 0)
        self.phones_lay.setSpacing(14)
        self.lay.addWidget(self.phones)
        self.add_card = self.kaart()
        add = Knop(t("Toevoegen", "Add"), "gewoon")
        add.clicked.connect(self.add_phone)
        self.add_row = self.add_card.voeg(Rij("plus", t("Een telefoon toevoegen", "Add a phone"),
                                              t("Met de app KDE Connect op je telefoon.",
                                                "With the KDE Connect app on your phone."), add))
        self.phone_rows: dict[str, dict[str, QWidget]] = {}
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.ververs)
        self.show_state()

    # ---------------------------------------------------------------------------------------------- reading ---
    def ververs(self) -> None:
        op_achtergrond(self, load_state, self.show_data)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if self.gebouwd:
            self.timer.start()

    def hideEvent(self, e) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(e)

    def show_data(self, state) -> None:
        if not state or self.busy:
            return
        self.state = state
        self.show_state()

    def show_state(self) -> None:
        cfg = self.state["cfg"]
        on = bool(cfg["phone_link"])
        self.switch.zet_stil(on)
        self.switch.setEnabled(not self.busy)
        self.deps.update(phone_link=on, firewall_blocks=bool(self.state["blocked"]))
        phones = [d for d in self.state["devices"] if d.phone and d.paired]
        self.show_phones(phones if on else [])
        self.phones_heading.setVisible(on and bool(phones))
        self.phones.setVisible(on and bool(phones))
        self.add_card.setVisible(on)
        self.add_row.rechts.setEnabled(on and self.state["running"] and not self.busy)

    def show_phones(self, phones: list) -> None:
        while self.phones_lay.count():
            item = self.phones_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.phone_rows = {}
        for d in phones:
            card = Groep()
            card.lay.setContentsMargins(4, 4, 4, 4)
            more = meer_knop(lambda dev=d: [("prullenbak", t("Telefoon verwijderen", "Remove phone"),
                                             lambda: self.remove(dev))])
            more.setAccessibleName(t("Meer voor {n}", "More for {n}").format(n=d.name))
            rows = {"head": card.voeg(Rij(d.icon, d.name, pl.state_text(d), more))}
            features = (
                ("notifications", "bel", t("Meldingen van je telefoon", "Phone notifications"),
                 t("In het meldingencentrum van deze pc.", "In this PC's notification center.")),
                ("clipboard", "kopieer", t("Gedeeld klembord", "Shared clipboard"),
                 t("Kopieer op het ene apparaat, plak op het andere.", "Copy on one device, paste on the other.")),
                ("remote", "muis", t("Gebruiken als afstandsbediening", "Use as a remote"),
                 t("Muis, toetsenbord en presentaties vanaf je telefoon.",
                   "Mouse, keyboard and presentations from your phone.")),
            )
            for key, icon, title, text in features:
                if not d.has(key):
                    log_hidden(f"Mobile devices > {title}", f"{d.kind or 'the phone'} does not support it")
                    continue
                switch = schuifje(d.feature_on(key), lambda on, dev=d, k=key: self.set_feature(dev, k, on))
                row = Rij(icon, title, text, switch)
                if key == "remote":
                    beta_row(row, self.sleutel, "use-as-a-remote")
                rows[key] = card.voeg(row)
            actions = (
                ("send", "download", t("Bestanden versturen", "Send files"), t("Versturen…", "Send…"),
                 self.send_files),
                ("files", "map", t("Bestanden op je telefoon", "Browse phone files"), t("Openen", "Open"),
                 self.browse),
                ("ring", "bel", t("Mijn telefoon laten overgaan", "Ring my phone"), t("Laten overgaan", "Ring"),
                 self.ring),
            )
            for key, icon, title, button_text, act in actions:
                if not d.has(key):
                    log_hidden(f"Mobile devices > {title}", f"{d.kind or 'the phone'} does not support it")
                    continue
                button = Knop(button_text, "gewoon")
                button.setAccessibleDescription(title)
                button.clicked.connect(lambda _c=False, dev=d, f=act: f(dev))
                button.setEnabled(d.reachable and d.feature_on(key))
                rows[key] = card.voeg(Rij(icon, title, "", button))
            self.phones_lay.addWidget(card)
            self.phone_rows[d.id] = rows

    # ---------------------------------------------------------------------------------------------- changing ---
    def set_on(self, on: bool) -> None:
        before = dict(self.state["cfg"])
        cfg = {**before, "phone_link": on}
        self.state["cfg"] = cfg
        self.busy = True
        self.show_state()

        def done(result) -> None:
            self.busy = False
            if result != "ok":
                self.melding.toon(apply_result_text(result or "failed", on, t("Telefoonkoppeling", "Phone Link")),
                                  "fout")
            self.ververs()
        op_achtergrond(self, lambda: pl.apply(cfg, before), done)

    def set_feature(self, d, key: str, on: bool) -> None:
        def done(ok) -> None:
            if not ok:
                self.melding.toon(t("Kan dit niet wijzigen op {n}.", "Couldn't change this on {n}.").format(n=d.name),
                                  "fout")
            self.ververs()
        op_achtergrond(self, lambda: pl.set_feature(d.id, key, on), done)

    def remove(self, d) -> None:
        if not vraag_ja(self, t("{n} verwijderen?", "Remove {n}?").format(n=d.name),
                        t("Om hem weer te gebruiken, koppel je hem opnieuw.", "To use it again, pair it again."),
                        t("Verwijderen", "Remove"), enter_is_nee=True):
            return
        op_achtergrond(self, lambda: pl.unpair(d.id), lambda _ok: self.ververs())

    def add_phone(self) -> None:
        run_dialog(PairDialog(self, phones=True, this_name=self.state.get("name", "")))
        self.ververs()

    def send_files(self, d) -> None:
        import bugos_kiezer
        files = bugos_kiezer.kies_bestanden(self, t("Bestanden versturen naar {n}", "Send files to {n}").format(
            n=d.name), sleutel="bugos-settings/phone-send")
        files = [files] if isinstance(files, str) else list(files or [])
        if files and not start("bugos-nearby-share", "--device", d.id, *files):
            self.melding.toon(t("Kan de bestanden niet versturen.", "Couldn't send the files."), "fout")

    def browse(self, d) -> None:
        self.melding.toon(t("Bestanden op {n} openen…", "Opening files on {n}…").format(n=d.name))

        def done(point) -> None:
            if not point:
                self.melding.toon(t("Kan de bestanden op {n} niet openen. Sta toegang toe op je telefoon.",
                                    "Couldn't open the files on {n}. Allow access on your phone.").format(n=d.name),
                                  "fout")
            elif not start("bugos-files", point):
                self.melding.toon(t("Kan Bestanden niet openen.", "Couldn't open Files."), "fout")
            else:
                self.melding.hide()
        op_achtergrond(self, lambda: pl.browse(d.id), done)

    def ring(self, d) -> None:
        def done(ok) -> None:
            if ok:
                self.melding.toon(t("{n} gaat over.", "{n} is ringing.").format(n=d.name), "goed")
            else:
                self.melding.toon(t("Kan {n} niet laten overgaan.", "Couldn't ring {n}.").format(n=d.name), "fout")
        op_achtergrond(self, lambda: pl.ring(d.id), done)


class NearbySharingPage(Blad):
    """Updates and system > Nearby sharing."""

    sleutel, icoon = "nearby", "delen"
    titel_nl, titel_en = "Dichtbij delen", "Nearby sharing"
    uitleg_nl, uitleg_en = "Bestanden delen met computers in de buurt.", "Share files with computers near you."
    zoekwoorden = ("nearby sharing dichtbij delen in de buurt share airdrop quick share bestanden versturen ontvangen "
                   "send receive files computers pc kde connect kdeconnect zichtbaar discoverable naam")
    setting_keywords = {"save-files-i-receive-to": "downloads map folder ontvangen",
                        "discoverable-as": "rename naam wijzigen"}
    instead = "updates"

    @staticmethod
    def shown() -> bool:
        return _hidden_unless_available("Nearby sharing")

    def bouw(self) -> None:
        self.state: dict = {"cfg": pl.load(), "running": False, "devices": [], "name": "", "blocked": False}
        self.busy = False
        top = self.kaart()
        self.mode = Keuzes([("off", t("Uit", "Off")), ("mine", t("Alleen mijn apparaten", "My devices only")),
                            ("everyone", t("Iedereen in de buurt", "Everyone nearby"))])
        self.mode.gekozen.connect(self.set_mode)
        self.mode_row = top.voeg(Rij("delen", t("Dichtbij delen", "Nearby sharing"), "", self.mode))
        self.mode_row.always_below = True
        self.deps = deps.Notes(self)
        self.deps.attach("nearby-sharing-firewall", self.mode_row)
        open_button = Knop(t("Map openen", "Open folder"), "stil")
        open_button.clicked.connect(self.open_folder)
        change = Knop(t("Wijzigen…", "Change…"), "stil")
        change.clicked.connect(self.change_folder)
        self.folder_row = top.voeg(Rij("map", t("Ontvangen bestanden opslaan in", "Save files I receive to"), "",
                                       _buttons(open_button, change)))
        rename = Knop(t("Wijzigen…", "Rename…"), "stil")
        rename.clicked.connect(self.rename)
        self.name_row = top.voeg(Rij("computer", t("Zichtbaar als", "Discoverable as"), "", rename))
        self.devices_card = self.kaart(t("Mijn apparaten", "My devices"))
        self.devices_heading = self.lay.itemAt(self.lay.indexOf(self.devices_card) - 1).widget()
        self.add_card = self.kaart()
        add = Knop(t("Toevoegen", "Add"), "gewoon")
        add.clicked.connect(self.add_device)
        self.add_row = self.add_card.voeg(Rij("plus", t("Een apparaat toevoegen", "Add a device"),
                                              t("Een andere computer met BugOS of KDE Connect.",
                                                "Another computer with BugOS or KDE Connect."), add))
        self.device_rows: dict[str, Rij] = {}
        self.show_state()

    def ververs(self) -> None:
        op_achtergrond(self, load_state, self.show_data)

    def show_data(self, state) -> None:
        if not state or self.busy:
            return
        self.state = state
        self.show_state()

    @staticmethod
    def mode_text(mode: str) -> str:
        return {"off": t("Je deelt niet met computers in de buurt.", "You don't share with computers nearby."),
                "mine": t("Alleen apparaten die je hebt gekoppeld.", "Only devices you paired."),
                "everyone": t("Computers op je netwerk kunnen vragen om te koppelen.",
                              "Computers on your network can ask to pair.")}[mode]

    def show_state(self) -> None:
        cfg = self.state["cfg"]
        mode = cfg["nearby"]
        self.mode.zet(mode)
        self.mode.setEnabled(not self.busy)
        self.mode_row.zet_uitleg(self.mode_text(mode))
        self.deps.update(nearby_on=mode != "off", firewall_blocks=bool(self.state["blocked"]))
        self.folder_row.zet_uitleg(pl.display_folder(pl.save_folder(cfg)))
        name = self.state.get("name") or ""
        self.name_row.zet_uitleg(name)
        self.name_row.setVisible(bool(name) and pl.wanted(cfg))
        leeg_groep(self.devices_card)
        self.device_rows = {}
        on = mode != "off"
        computers = [d for d in self.state["devices"] if not d.phone and d.paired]
        for d in computers if on else []:
            remove = Knop(t("Verwijderen", "Remove"), "gewoon")
            remove.setAccessibleDescription(d.name)
            remove.clicked.connect(lambda _c=False, dev=d: self.remove(dev))
            self.device_rows[d.id] = self.devices_card.voeg(Rij(d.icon, d.name, pl.state_text(d), remove))
        for w in (self.devices_card, self.devices_heading):
            w.setVisible(on and bool(computers))
        self.add_card.setVisible(on)
        self.add_row.rechts.setEnabled(on and self.state["running"] and not self.busy)

    def set_mode(self, mode: str) -> None:
        before = dict(self.state["cfg"])
        if before["nearby"] == mode:
            return
        cfg = {**before, "nearby": mode}
        self.state["cfg"] = cfg
        self.busy = True
        self.show_state()

        def done(result) -> None:
            self.busy = False
            if result != "ok":
                self.melding.toon(apply_result_text(result or "failed", mode != "off",
                                                    t("Dichtbij delen", "Nearby sharing")), "fout")
            self.ververs()
        op_achtergrond(self, lambda: pl.apply(cfg, before), done)

    def open_folder(self) -> None:
        folder = pl.save_folder(self.state["cfg"])
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            pl.log(f"Settings: cannot create {folder}: {e}", warning=True)
        if not start("bugos-files", str(folder)):
            self.melding.toon(t("Kan de map niet openen.", "Couldn't open the folder."), "fout")

    def change_folder(self) -> None:
        import bugos_kiezer
        chosen = bugos_kiezer.kies_map(self, t("Ontvangen bestanden opslaan in", "Save files I receive to"),
                                       pl.save_folder(self.state["cfg"]), sleutel="bugos-settings/nearby",
                                       knop=t("Deze map kiezen", "Choose this folder"))
        if not chosen:
            return
        before = dict(self.state["cfg"])
        cfg = {**before, "folder": None if chosen == str(pl.downloads_dir()) else chosen}
        self.state["cfg"] = cfg
        self.show_state()
        op_achtergrond(self, lambda: pl.apply(cfg, before), lambda _r: self.ververs())

    def rename(self) -> None:
        name = vraag_tekst(self, t("Naam van deze pc", "This PC's name"),
                           t("Zo zien andere apparaten deze pc.", "Other devices see this PC by this name."),
                           self.state.get("name") or "", t("Opslaan", "Save"))
        if not name or not name.strip():
            return

        def done(ok) -> None:
            if not ok:
                self.melding.toon(t("Kan de naam niet wijzigen.", "Couldn't change the name."), "fout")
            self.ververs()
        op_achtergrond(self, lambda: pl.set_name(name), done)

    def remove(self, d) -> None:
        if not vraag_ja(self, t("{n} verwijderen?", "Remove {n}?").format(n=d.name),
                        t("Om weer te delen, koppel je hem opnieuw.", "To share again, pair it again."),
                        t("Verwijderen", "Remove"), enter_is_nee=True):
            return
        op_achtergrond(self, lambda: pl.unpair(d.id), lambda _ok: self.ververs())

    def add_device(self) -> None:
        run_dialog(PairDialog(self, phones=False, this_name=self.state.get("name", "")))
        self.ververs()


class PairDialog(QDialog):
    """Add a phone (Mobile devices) or a computer (Nearby sharing): the devices KDE Connect finds on the network that
    are not paired yet. Pair asks the other device; a request from the other device shows Accept. Both show the same
    code. While this is open, the agent lets incoming pairing requests through."""

    def __init__(self, parent: QWidget, phones: bool, this_name: str = ""):
        super().__init__(parent)
        self.phones = phones
        self.setModal(True)
        title = t("Een telefoon toevoegen", "Add a phone") if phones else t("Een apparaat toevoegen", "Add a device")
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(title, "kop2"))
        text = (t("Open KDE Connect op je telefoon, op hetzelfde netwerk.",
                  "Open KDE Connect on your phone, on the same network.") if phones else
                t("Open BugOS of KDE Connect op de andere computer, op hetzelfde netwerk.",
                  "Open BugOS or KDE Connect on the other computer, on the same network."))
        if this_name:
            text += " " + t("Deze pc heet {n}.", "This PC shows as {n}.").format(n=this_name)
        self.intro = label(text, "sub")
        lay.addWidget(self.intro)
        self.list = Groep()
        self.list.lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.list)
        if phones:
            get = Groep()
            get.lay.setContentsMargins(4, 4, 4, 4)
            get.voeg(Rij("download", t("KDE Connect op je telefoon", "KDE Connect on your phone"),
                         "Google Play · F-Droid · App Store · kdeconnect.kde.org"))
            lay.addWidget(get)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close = Knop(t("Sluiten", "Close"), "gewoon")
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self.rows: dict[str, Rij] = {}
        self.asked: set[str] = set()
        self.paired: list[str] = []
        pl.open_pairing_window()
        self.timer = QTimer(self)
        self.timer.setInterval(PAIR_POLL_MS)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def wanted(self, d) -> bool:
        return d.phone == self.phones

    def refresh(self) -> None:
        pl.open_pairing_window()   # keep the window open while the dialog is
        op_achtergrond(self, pl.devices, self.show_devices)

    def show_devices(self, found) -> None:
        if found is None:
            return
        found = [d for d in found if self.wanted(d)]
        newly = [d for d in found if d.paired and d.id in self.asked and d.id not in self.paired]
        for d in newly:
            self.paired.append(d.id)
        if newly:
            self.timer.stop()
            self.accept()
            return
        candidates = [d for d in found if not d.paired and (d.reachable or d.pair_state != pl.PAIR_NONE)]
        leeg_groep(self.list)
        self.rows = {}
        for d in candidates:
            if d.pair_state == pl.PAIR_BY_PEER:
                button = Knop(t("Accepteren", "Accept"), "hoofd")
                button.clicked.connect(lambda _c=False, dev=d: self.accept_from(dev))
                text = t("Wil koppelen · code {c}", "Wants to pair · code {c}").format(c=d.verification) \
                    if d.verification else pl.state_text(d)
            elif d.pair_state == pl.PAIR_REQUESTED or d.id in self.asked:
                button = Knop(t("Annuleren", "Cancel"), "gewoon")
                button.clicked.connect(lambda _c=False, dev=d: self.cancel(dev))
                text = (t("Bevestig code {c} op {n}", "Confirm code {c} on {n}").format(c=d.verification, n=d.name)
                        if d.verification else pl.state_text(d))
            else:
                button = Knop(t("Koppelen", "Pair"), "gewoon")
                button.clicked.connect(lambda _c=False, dev=d: self.pair(dev))
                text = pl.kind_name(d)
            button.setAccessibleDescription(d.name)
            self.rows[d.id] = self.list.voeg(Rij(d.icon, d.name, text, button))
        if not candidates:
            self.list.voeg(Rij("zoek", t("Zoeken…", "Looking…"), t("Nog geen apparaten gevonden.",
                                                                     "No devices found yet.")))

    def pair(self, d) -> None:
        self.asked.add(d.id)
        op_achtergrond(self, lambda: pl.request_pairing(d.id), lambda _ok: self.refresh())

    def accept_from(self, d) -> None:
        self.asked.add(d.id)
        op_achtergrond(self, lambda: pl.accept_pairing(d.id), lambda _ok: self.refresh())

    def cancel(self, d) -> None:
        self.asked.discard(d.id)
        op_achtergrond(self, lambda: pl.cancel_pairing(d.id), lambda _ok: self.refresh())

    def done(self, code: int) -> None:  # noqa: A003  (QDialog.done)
        self.timer.stop()
        pl.close_pairing_window()
        super().done(code)

