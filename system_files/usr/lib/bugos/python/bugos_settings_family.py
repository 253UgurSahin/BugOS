"""Settings > Account and privacy > Family: child accounts, their screen time, and Family-safe DNS.

Like Microsoft Family Safety and macOS Screen Time on one PC: an administrator adds a child (a standard account, through
the same AccountsService backend as Sign-in options), sets a daily limit and allowed hours per weekday, and sees
today's screen time per child (no browsing history). Family-safe DNS sends every lookup of this PC to a family filter
resolver over DNS-over-TLS. The backend is bugos_family; changes go through /usr/libexec/bugos-family-root (polkit
org.bugos.family.*, an administrator's password), diagnostics to the journal (journalctl -t bugos-family).
"""

from __future__ import annotations

import os

import bugos_config as bi
import bugos_console as bc
import bugos_family as fam
import bugos_settings_dependencies as deps
from bugos_settings_account import PersoonDialoog, _foto_icoon, reden_tekst
from bugos_settings_onderdelen import (
    Blad, Follow, KiesDialoog, in_order, log_hidden, menu_bij, meer_knop, op_achtergrond, schuifje, run_dialog)
from bugos_settings_outside import NETWORK, Outside
from bugos_ui import Groep, Knop, Rij, label, leeg_groep, px, schermmaat, t, vraag_ja
from PySide6.QtCore import Qt, QTime, QTimer
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QTimeEdit, QVBoxLayout, QWidget

DAY_NAMES = (("Maandag", "Monday"), ("Dinsdag", "Tuesday"), ("Woensdag", "Wednesday"), ("Donderdag", "Thursday"),
             ("Vrijdag", "Friday"), ("Zaterdag", "Saturday"), ("Zondag", "Sunday"))
LIMITS = (None, 30, 60, 90, 120, 150, 180, 240, 300, 360, 480)   # minutes; None: no limit


def duration(seconds: int) -> str:
    """'45 min', '2 h', '1 h 25 min'."""
    h, m = fam.duration_text(seconds)
    if h and m:
        return t("{h} u {m} min", "{h} h {m} min").format(h=h, m=m)
    if h:
        return t("{h} u", "{h} h").format(h=h)
    return t("{m} min", "{m} min").format(m=m)


def limit_text(limit: int | None) -> str:
    return t("Geen limiet", "No limit") if limit is None else duration(limit * 60)


def clock(minutes: int) -> str:
    return "24:00" if minutes >= fam.FULL_DAY else f"{minutes // 60:02d}:{minutes % 60:02d}"


def hours_text(day: fam.Day) -> str:
    return t("Hele dag", "All day") if day.all_day else f"{clock(day.start)}–{clock(day.end)}"


def today_text(child: fam.Child, seconds: int | None, weekday: int) -> str:
    """'Today 1 h 25 min of 2 h · 07:00–21:00', or just today's screen time when limits are off. 'seconds' is None for an
    account that may not see the screen time (the child itself): 'Limit today: 2 h · 07:00–21:00'."""
    day = child.days[weekday] if child.enabled else fam.Day()
    used = "" if seconds is None else duration(seconds)
    limit = None if day.limit is None else duration(day.limit * 60)
    if used and not child.enabled:
        return t("Vandaag {used} · Geen limieten", "Today {used} · No limits").format(used=used)
    if limit is None:
        text = t("Vandaag {used}", "Today {used}").format(used=used) if used else limit_text(None)
    elif used:
        text = t("Vandaag {used} van {limit}", "Today {used} of {limit}").format(used=used, limit=limit)
    else:
        text = t("Limiet vandaag: {limit}", "Limit today: {limit}").format(limit=limit)
    return text if day.all_day else f"{text} · {hours_text(day)}"


def provider_name(key: str) -> str:
    return t("Uit", "Off") if key == "off" else fam.PROVIDERS[key].name


class ScreenTimeDialog(QDialog):
    """Screen time for one child: limits on or off, and per weekday a daily limit and the allowed hours."""

    def __init__(self, parent: QWidget, name: str, child: fam.Child):
        super().__init__(parent)
        self.setModal(True)   # shown with exec(); KWin draws its title bar (own-title-bar, test_kwin_bugos)
        title = t("Schermtijd van {name}", "Screen time for {name}").format(name=name)
        self.setWindowTitle(title)
        self.setMinimumWidth(schermmaat((px(560), 0))[0][0])
        self.child = fam.Child(child.user, child.enabled, [fam.Day(d.limit, d.start, d.end) for d in child.days])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(title, "kop2"))
        top = Groep()
        top.lay.setContentsMargins(4, 4, 4, 4)
        self.switch = schuifje(self.child.enabled, self.set_enabled)
        top.voeg(Rij("klok", t("Schermtijd beperken", "Limit screen time"),
                     t("Per dag een limiet en de uren waarop inloggen kan", "A daily limit and the hours to sign in"),
                     self.switch))
        lay.addWidget(top)
        self.table = QWidget()
        grid = QGridLayout(self.table)
        grid.setContentsMargins(4, 0, 4, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        for col, (nl, en) in enumerate((("Dag", "Day"), ("Limiet", "Limit"), ("Van", "From"), ("Tot", "To"))):
            grid.addWidget(label(t(nl, en), "klein", wrap=False), 0, col)
        self.limit_buttons: list[Knop] = []
        self.starts: list[QTimeEdit] = []
        self.ends: list[QTimeEdit] = []
        for i, (nl, en) in enumerate(DAY_NAMES):
            day = self.child.days[i]
            grid.addWidget(label(t(nl, en), "rij", wrap=False), i + 1, 0)
            button = Knop(limit_text(day.limit), "gewoon", "lijn:onder")
            button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)   # the arrow on the right
            button.setAccessibleDescription(t(nl, en))
            button.clicked.connect(lambda _c=False, n=i: self.choose_limit(n))
            self.limit_buttons.append(button)
            grid.addWidget(button, i + 1, 1)
            for col, minutes, store in ((2, day.start, self.starts), (3, day.end, self.ends)):
                edit = QTimeEdit(QTime(0, 0) if minutes >= fam.FULL_DAY else QTime(minutes // 60, minutes % 60))
                edit.setDisplayFormat("HH:mm")
                edit.setAccessibleName(f"{t(nl, en)} {t('van', 'from') if col == 2 else t('tot', 'to')}")
                edit.timeChanged.connect(lambda _t: self.check())
                store.append(edit)
                grid.addWidget(edit, i + 1, col)
        grid.setColumnStretch(4, 1)
        lay.addWidget(self.table)
        same = Knop(t("Maandag voor elke dag gebruiken", "Use Monday for every day"), "stil", "lijn:kopieer")
        same.clicked.connect(self.copy_monday)
        lay.addWidget(same, 0, Qt.AlignmentFlag.AlignLeft)
        self.same_button = same
        self.error = label("", "klein")
        lay.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        cancel.clicked.connect(self.reject)
        self.ok = Knop(t("Opslaan", "Save"), "hoofd", "lijn:opslaan")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        lay.addLayout(buttons)
        self.set_enabled(self.child.enabled)

    @staticmethod
    def _minutes(edit: QTimeEdit, end: bool) -> int:
        tm = edit.time()
        minutes = tm.hour() * 60 + tm.minute()
        return fam.FULL_DAY if end and minutes == 0 else minutes   # 'to 00:00' is midnight at the end of the day

    def set_enabled(self, on: bool) -> None:
        self.child.enabled = on
        self.table.setEnabled(on)
        self.same_button.setEnabled(on)
        self.check()

    def choose_limit(self, n: int) -> None:
        menu_bij(self.limit_buttons[n], [("vink" if self.child.days[n].limit == m else "klok", limit_text(m),
                                          lambda m=m, n=n: self.set_limit(n, m)) for m in LIMITS])

    def set_limit(self, n: int, minutes: int | None) -> None:
        self.child.days[n].limit = minutes
        self.limit_buttons[n].setText(limit_text(minutes))

    def copy_monday(self) -> None:
        for n in range(1, len(DAY_NAMES)):
            self.set_limit(n, self.child.days[0].limit)
            self.starts[n].setTime(self.starts[0].time())
            self.ends[n].setTime(self.ends[0].time())

    def result_child(self) -> fam.Child:
        for n, day in enumerate(self.child.days):
            start, end = self._minutes(self.starts[n], False), self._minutes(self.ends[n], True)
            if start < end:     # limits off can be saved with hours that cannot be: that day keeps what it had
                day.start, day.end = start, end
        return self.child

    def check(self) -> None:
        if not hasattr(self, "ok"):   # still building
            return
        bad = [t(*DAY_NAMES[n]) for n in range(len(DAY_NAMES))
               if self._minutes(self.starts[n], False) >= self._minutes(self.ends[n], True)]
        self.error.setText(t("{days}: 'Van' moet voor 'Tot' liggen.", "{days}: 'From' must be before 'To'.").format(
            days=", ".join(bad)) if bad and self.child.enabled else "")
        self.ok.setEnabled(not bad or not self.child.enabled)


class FamilyPage(Blad):
    """A sub-page of Account and privacy, after Sign-in options."""

    sleutel, icoon = "family", "gezin"
    titel_nl, titel_en = "Gezin", "Family"
    uitleg_nl = "Kinderaccounts, schermtijd en gezinsveilige DNS."
    uitleg_en = "Child accounts, screen time and family-safe DNS."
    zoekwoorden = ("gezin kind kinderen ouderlijk toezicht schermtijd tijdslimiet speeltijd bedtijd uren inloggen "
                   "filter webfilter inhoudsfilter dns veilig volwassen blokkeren "
                   "family child children kids parental controls screen time time limit bedtime hours family safety "
                   "content filter web filter safe dns adult block cloudflare adguard cleanbrowsing")
    setting_keywords = {"family-safe-dns": "webfilter web filter content filter inhoudsfilter dns cloudflare adguard"}

    @staticmethod
    def shown() -> bool:
        """Only on an image with the root helper (the backend); never a page that cannot change anything."""
        if bi.VOORBEELD or os.access(fam.HELPER, os.X_OK):
            return True
        log_hidden("Family page", f"{fam.HELPER} is missing")
        return False

    def bouw(self) -> None:
        self.children: dict[str, fam.Child] = {}
        self.people: list[bi.Persoon] = []
        self.admin = True
        self.dns_key = "off"
        self.child_rows: dict[str, Rij] = {}
        self.family_card = self.kaart(t("Je gezin", "Your family"))
        self.fill_family()
        self.dns_card = self.kaart(t("Inhoudsfilter", "Content filter"))
        self.dns_head = self.lay.itemAt(self.lay.indexOf(self.dns_card) - 1).widget()
        self.dns_button = Knop(provider_name("off"), "gewoon", "lijn:onder")
        self.dns_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.dns_button.clicked.connect(self.choose_dns)
        self.dns_row = Rij("wereld", t("Gezinsveilige DNS", "Family-safe DNS"),
                           t("Blokkeert websites voor volwassenen en malware op deze pc",
                             "Blocks adult and malicious websites on this PC"), self.dns_button)
        self.dns_card.voeg(self.dns_row)
        # Settings that affect this (bugos_settings_dependencies): a connection that routes every name to its own DNS, and
        # Console mode, which cannot lock at the limit (under the card: its rows are made again on every read).
        self.deps = deps.Notes(self)
        self.deps.attach("family-dns-connection", self.dns_row)
        self.deps.attach("family-screen-time-console", layout=self.lay, index=self.lay.indexOf(self.family_card) + 1)
        self.admin_note = label(t("Wijzigingen vragen het wachtwoord van een beheerder.",
                                  "Changes need an administrator's password."), "klein")
        self.admin_note.hide()
        self.lay.addWidget(self.admin_note)
        self.connection = Follow(self, lambda: fam.dns_bypass() if fam.dns_available() else "",
                                 lambda name: self.deps.update(dns_bypass=name or ""), wake=Outside(signals=NETWORK))   # a VPN

    # ---- reading
    def ververs(self) -> None:
        self.connection.now()

        def read():
            children = fam.load_policy()
            usage = {u: fam.today_seconds(u) for u in children}
            available = fam.dns_available()
            return (children, usage, bi.mensen(), bi.gebruiker(), available, fam.dns_provider() if available else "off",
                    not bc.availability()[0])
        op_achtergrond(self, read, self.show_state)

    def show_state(self, result) -> None:
        if not result:
            return
        children, usage, people, me, available, dns_key, console_mode = result
        self.people = list(people or [])
        # A removed account, or a child who is an administrator now: bugos-account-cleanup drops it in a moment.
        can_be = {p.naam for p in self.people if not p.beheerder}
        self.children = {u: c for u, c in children.items() if u in can_be}
        self.admin = bool(getattr(me, "beheerder", True))
        self.admin_note.setVisible(not self.admin)
        self.fill_family(usage)
        self.dns_key = dns_key
        self.dns_button.setText(provider_name(dns_key))
        for w in (self.dns_card, self.dns_head):
            w.setVisible(available)
        if not available:
            log_hidden("Family-safe DNS", "systemd-resolved is not this PC's resolver")
        self.deps.update(family_dns=dns_key, console_mode=console_mode)

    def fill_family(self, usage: dict[str, int | None] | None = None) -> None:
        from datetime import datetime
        leeg_groep(self.family_card)
        self.child_rows = {}
        weekday = datetime.now().weekday()
        names = {p.naam: p for p in self.people}
        for user in sorted(self.children, key=lambda u: (names[u].volledige_naam.casefold() if u in names else u)):
            p = names.get(user)
            child = self.children[user]
            title = p.volledige_naam if p else user
            right = QWidget()
            rl = QHBoxLayout(right)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(8)
            button = Knop(t("Schermtijd", "Screen time"), "gewoon", "lijn:klok")
            button.setAccessibleDescription(title)
            button.clicked.connect(lambda _c=False, u=user: self.edit_screen_time(u))
            rl.addWidget(button)
            rl.addWidget(meer_knop(lambda u=user: self.menu_for(u)))
            row = Rij((_foto_icoon(p.foto) if p and p.foto else None) or "persoon", title,
                      today_text(child, (usage or {}).get(user, 0), weekday), right)
            self.family_card.voeg(row)
            self.child_rows[user] = row
        self.add_row = Rij("plus", t("Een kind toevoegen", "Add a child"),
                           t("Een standaardaccount met schermtijd", "A standard account with screen time"),
                           klikbaar=True)
        self.add_row.geklikt.connect(lambda: self.add_child())
        self.family_card.voeg(self.add_row)
        candidates = self.candidates()
        self.existing_row = Rij("persoon", t("Een bestaand account toevoegen", "Add an existing account"),
                                t("Een standaardaccount op deze pc", "A standard account on this PC"), klikbaar=True)
        self.existing_row.geklikt.connect(self.add_existing)
        self.family_card.voeg(self.existing_row)
        self.existing_row.setVisible(bool(candidates))

    def candidates(self) -> list[bi.Persoon]:
        """Standard accounts that are not a child yet (not you, no administrators)."""
        return [p for p in self.people if not p.ik and not p.beheerder and p.naam not in self.children]

    # ---- actions
    def menu_for(self, user: str) -> list:
        return [("klok", t("Schermtijd…", "Screen time…"), lambda: self.edit_screen_time(user)),
                ("kruis", t("Uit gezin halen…", "Remove from family…"), lambda: self.remove(user))]

    def _name(self, user: str) -> str:
        return next((p.volledige_naam for p in self.people if p.naam == user), user)

    def _done(self, ok_text: str):
        def done(result) -> None:
            if result == "ok":
                self.melding.toon(ok_text, "goed")
            elif result != "cancelled":
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            self.ververs()
        return done

    def save_child(self, child: fam.Child, ok_text: str) -> None:
        in_order(self, lambda: fam.set_child(child), self._done(ok_text))

    def edit_screen_time(self, user: str) -> None:
        child = self.children.get(user)
        if child is None:
            return
        name = self._name(user)
        d = ScreenTimeDialog(self.window(), name, child)
        if run_dialog(d) != QDialog.DialogCode.Accepted:
            return
        self.save_child(d.result_child(), t("Schermtijd van {name} opgeslagen.",
                                            "Screen time for {name} saved.").format(name=name))

    def remove(self, user: str) -> None:
        name = self._name(user)
        if not vraag_ja(self, t("{name} uit je gezin halen?", "Remove {name} from your family?").format(name=name),
                        t("De limieten gaan weg. Het account en de bestanden blijven.",
                          "The limits go. The account and its files stay."),
                        t("Uit gezin halen", "Remove"), enter_is_nee=True):
            return
        op_achtergrond(self, lambda: fam.remove_child(user),
                       self._done(t("{name} is uit je gezin gehaald.", "{name} was removed from your family.")
                                  .format(name=name)))

    def add_existing(self) -> None:
        people = self.candidates()
        if not people:
            return
        d = KiesDialoog(self, t("Een bestaand account toevoegen", "Add an existing account"),
                        [(p.naam, p.volledige_naam) for p in people])
        if not run_dialog(d) or d.gekozen is None:
            return
        user = d.gekozen
        self.save_child(fam.Child(user), t("{name} hoort nu bij je gezin.", "{name} is now in your family.")
                        .format(name=self._name(user)))

    def add_child(self, full: str = "", login: str = "") -> None:
        d = PersoonDialoog(self, full, login, child=True)
        if not run_dialog(d):
            return
        full, login, password = d.volledige_naam, d.inlognaam, d.wachtwoord
        d.wis()
        self.melding.toon(t("Even geduld… BugOS vraagt het wachtwoord van een beheerder.",
                            "One moment… BugOS asks for an administrator's password."), seconden=120)

        def work():
            ok, why = bi.maak_persoon(login, full, False, password)
            if not ok and why != "wachtwoord":
                return ok, why, ""
            return ok, why, fam.set_child(fam.Child(login))

        def done(result) -> None:
            ok, why, family = result if isinstance(result, tuple) else (False, "fout", "")
            if ok and family == "ok":
                self.melding.toon(t("{name} kan nu inloggen. Stel de schermtijd in met 'Schermtijd'.",
                                    "{name} can sign in now. Set their screen time with 'Screen time'.")
                                  .format(name=full), "goed")
            elif why == "bestaat":
                self.melding.toon(t("Die gebruikersnaam bestaat al. Kies een andere.",
                                    "That user name already exists. Choose another one."), "fout")
                QTimer.singleShot(0, lambda: self.add_child(full, login))
            elif ok or why == "wachtwoord":
                self.melding.toon(t("{name} is toegevoegd, maar niet aan je gezin. Kies 'Een bestaand account "
                                    "toevoegen'.", "{name} was added, but not to your family. Choose 'Add an "
                                    "existing account'.").format(name=full), "fout", seconden=12)
            else:
                self.melding.toon(reden_tekst(why, full), "fout")
            self.ververs()

        op_achtergrond(self, work, done)

    def choose_dns(self) -> None:
        items = [("off", provider_name("off"))] + [(k, p.name) for k, p in fam.PROVIDERS.items()]
        menu_bij(self.dns_button, [("vink" if key == self.dns_key else "wereld", name,
                                    lambda key=key: self.set_dns(key)) for key, name in items])

    def set_dns(self, key: str) -> None:
        if key == self.dns_key:
            return
        text = (t("Gezinsveilige DNS staat uit.", "Family-safe DNS is off.") if key == "off" else
                t("Gezinsveilige DNS gebruikt nu {name}.", "Family-safe DNS now uses {name}.")
                .format(name=fam.PROVIDERS[key].name))
        in_order(self, lambda: fam.set_dns(key), self._done(text))

