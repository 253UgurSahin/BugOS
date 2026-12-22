"""Het BugOS-wachtwoordvenster (polkit): het venster zelf. De logica (wat, wie, het PAM-gesprek) staat in
bugos_wachtwoord, zonder Qt; het D-Bus-deel in bugos_wachtwoord_agent.

Wat je ziet, van boven naar beneden (zoals Gebruikersaccountbeheer in Windows, maar in de BugOS-stijl):
  - een rood slotje en in gewone woorden wat er gevraagd wordt ('Android-apps klaarzetten of verwijderen');
  - wie het vraagt en waarom er een wachtwoord nodig is ('Android-apps vraagt dit. Het geldt voor de hele computer');
  - bij pkexec precies welk programma als beheerder start (daar moet je op letten);
  - wie toestemming geeft (jij, of een keuze uit de beheerders);
  - het wachtwoordveld met een oogje (laten zien) en één regel voor meldingen (Caps Lock, fout wachtwoord);
  - Details (dicht), Annuleren en Toestaan.

Het venster geeft het wachtwoord alleen door (signaal toestaan) en bewaart het nergens: niet in een attribuut, niet
in een label, tip, titel of naam voor de schermlezer, niet in het logboek.
"""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
    QWidget,
)

# Eerst bugos_ui: die laadt onderaan zelf bugos_shell (anders een kringetje bij het laden).
from bugos_ui import TITELBALK, K, IcoonChip, Knop, label, lijn_icoon, px, schermmaat, vrije_ruimte
from bugos_base import kwin_script, t
from bugos_shell import als_dialoog
from bugos_wachtwoord import Account, caps_lock_aan, is_wachtwoordvraag

# De breedte van het venster (bij gewone letters). Smaller dan 1280 x 800 bij 150 % (853 px vrij), en breed genoeg
# dat een lange kop ('Opnieuw opstarten, ook al houdt een programma dat nu tegen') op twee regels past.
BREEDTE = 500


def boven_en_midden_script(pid: int) -> str:
    """KWin-script: ons venster in het midden, boven alles en actief.

    Op Wayland mag een programma dat zelf niet: polkit start ons niet vanuit een klik, dus er is geen startbewijs
    (XDG_ACTIVATION_TOKEN), en een venster mag zichzelf niet plaatsen. KWin mag het wel. Zoals
    bugos_base.naar_voren_script, maar ook voor een dialoog (dat is soms geen normalWindow)."""
    return ("for (const w of workspace.windowList()) {\n"
            "    if (w.pid === %d && (w.dialog || w.normalWindow)) {\n"
            "        const vak = workspace.clientArea(KWin.PlacementArea, w);\n"
            "        const g = w.frameGeometry;\n"
            "        w.frameGeometry = {x: Math.round(vak.x + (vak.width - g.width) / 2),\n"
            "                           y: Math.round(vak.y + (vak.height - g.height) / 2),\n"
            "                           width: g.width, height: g.height};\n"
            "        w.keepAbove = true;\n"
            "        w.minimized = false;\n"
            "        workspace.activeWindow = w;\n"
            "    }\n"
            "}\n") % int(pid)


def naam_van(account: Account) -> str:
    """Hoe een account in het venster heet: de volle naam, en '(jij)' als jij het bent."""
    if account.ik:
        return t("{naam} (jij)", "{naam} (you)").format(naam=account.volle_naam)
    return account.volle_naam


class Gezicht(QWidget):
    """De foto van een account (rond), of de eerste letter van de naam op een rondje, zoals op het inlogscherm.
    Tekent met de kleuren van nu (K), dus licht/donker gaat vanzelf mee."""

    # Een foto van AccountsService is klein; een reusachtig bestand laden we niet (dat zou het venster ophouden).
    MAX_FOTO = 4 * 1024 * 1024

    def __init__(self, maat: int):
        super().__init__()
        self.maat = maat
        self.setFixedSize(maat, maat)
        self.letter = "?"
        self.beeld = QImage()

    def zet(self, account: Account | None) -> None:
        self.letter = (account.volle_naam[:1] if account and account.volle_naam else "?").upper()
        self.beeld = QImage()
        if account and account.foto:
            try:
                past = os.path.getsize(account.foto) <= self.MAX_FOTO
            except OSError:
                past = False
            beeld = QImage(account.foto) if past else QImage()
            if not beeld.isNull():
                # Vierkant uit het midden, dan rond tekenen (zoals de foto's in Instellingen > Account).
                zijde = min(beeld.width(), beeld.height())
                self.beeld = beeld.copy((beeld.width() - zijde) // 2, (beeld.height() - zijde) // 2, zijde, zijde)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        rond = QPainterPath()
        rond.addEllipse(r)
        if not self.beeld.isNull():
            p.setClipPath(rond)
            p.drawImage(r, self.beeld)
        else:
            p.fillPath(rond, QColor(K["accent_zacht"]))
            p.setPen(QColor(K["accent_gekozen"]))
            f = self.font()
            f.setPixelSize(max(8, int(self.maat * 0.45)))
            f.setBold(True)
            p.setFont(f)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.letter)
        p.end()


class Keuzelijst(QComboBox):
    """Een keuzelijstje met een pijltje (een BugOS-lijnicoon). Het stijlblad van BugOS geeft QComboBox::drop-down
    een eigen maat, en dan tekent Qt zelf geen pijltje meer: zonder pijltje zag het lijstje eruit als een gewoon
    vakje en wist je niet dat je kon kiezen."""

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        p = QPainter(self)
        m = px(16)
        lijn_icoon("onder", "tekst2", gekozen=None).paint(p, self.width() - m - 12, (self.height() - m) // 2, m, m)
        p.end()


class AccountKeuze(QWidget):
    """Wie geeft toestemming: één account (alleen tonen), of meer beheerders (kiezen in een lijstje).
    Alleen de accounts die polkitd noemde; je kunt hier nooit zelf een naam typen."""

    gekozen = Signal(int)

    def __init__(self, accounts: list[Account], gekozen: int):
        super().__init__()
        self.accounts = accounts
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.gezicht = Gezicht(px(32))
        lay.addWidget(self.gezicht, 0, Qt.AlignmentFlag.AlignVCenter)
        self.combo: QComboBox | None = None
        self.naam = None
        huidig = next((a for a in accounts if a.uid == gekozen), accounts[0] if accounts else None)
        if len(accounts) == 1:
            self.naam = label(naam_van(accounts[0]), "rij")
            lay.addWidget(self.naam, 1)
        else:
            self.combo = Keuzelijst()
            self.combo.setAccessibleName(t("Wie geeft toestemming", "Who gives permission"))
            self.combo.setMinimumHeight(px(36))
            self.combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            for a in accounts:
                self.combo.addItem(naam_van(a), a.uid)
            if huidig is not None:
                self.combo.setCurrentIndex(accounts.index(huidig))
            self.combo.currentIndexChanged.connect(self._gekozen)
            lay.addWidget(self.combo, 1)
        self.gezicht.zet(huidig)

    def _gekozen(self, index: int) -> None:
        if 0 <= index < len(self.accounts):
            self.gezicht.zet(self.accounts[index])
            self.gekozen.emit(self.accounts[index].uid)


class WachtwoordVeld(QLineEdit):
    """Het wachtwoordveld met een oogje rechts erin (zoals in Windows 11). Het oogje is met Tab te bereiken en heeft
    een naam voor de schermlezer.

    Meldt na elke toets een gok voor Caps Lock (signaal caps: 1 aan, 0 uit, -1 weet niet), zonder de letter zelf
    door te geven: de letters van je wachtwoord gaan nergens anders heen dan het veld."""

    caps = Signal(int)

    def __init__(self):
        super().__init__()
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.setMinimumHeight(px(36))
        self.setAccessibleName(t("Wachtwoord", "Password"))
        self.setPlaceholderText(t("Wachtwoord", "Password"))
        self.oog = QToolButton(self)
        self.oog.setCheckable(True)
        self.oog.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.oog.setCursor(Qt.CursorShape.PointingHandCursor)
        self.oog.setIcon(lijn_icoon("oog", "tekst2", gekozen=None))
        self.oog.toggled.connect(self._zichtbaar)
        self.thema_veranderd()
        self._zichtbaar(False)
        self.setTextMargins(0, 0, px(30), 0)

    def thema_veranderd(self) -> None:
        """Kleuren van het oogje (bij het maken en bij een wissel van licht/donker, zie bugos_ui.zet_thema)."""
        self.oog.setStyleSheet(
            f"QToolButton {{ border: none; background: transparent; border-radius: 8px; padding: 0; }}"
            f"QToolButton:hover {{ background: {K['knop']}; }}"
            f"QToolButton:checked {{ background: {K['knop_hover']}; }}"
            f"QToolButton[ring=\"true\"] {{ border: 2px solid {K['accent']}; }}")

    def _zichtbaar(self, aan: bool) -> None:
        self.setEchoMode(QLineEdit.EchoMode.Normal if aan else QLineEdit.EchoMode.Password)
        tip = t("Wachtwoord verbergen", "Hide password") if aan else t("Wachtwoord laten zien", "Show password")
        self.oog.setToolTip(tip)
        self.oog.setAccessibleName(tip)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        m = px(28)
        self.oog.setGeometry(self.width() - m - 5, (self.height() - m) // 2, m, m)

    def _gok(self, e) -> int:
        """Een hoofdletter zonder Shift (of een kleine met Shift) betekent: Caps Lock staat aan. Geen letter: -1."""
        tekst = e.text()
        if len(tekst) != 1 or not tekst.isalpha() or tekst.isupper() == tekst.islower():
            return -1
        shift = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        return int(tekst.isupper() != shift)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        gok = self._gok(e)
        super().keyPressEvent(e)
        self.caps.emit(gok)

    def keyReleaseEvent(self, e) -> None:  # noqa: N802
        super().keyReleaseEvent(e)
        if e.key() == Qt.Key.Key_CapsLock:
            self.caps.emit(-1)   # het lampje is net om: opnieuw kijken

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        self.caps.emit(-1)       # bij binnenkomen meteen Caps Lock nakijken

    def leeg(self) -> None:
        """Bolletjes weg en het oogje dicht. (Qt overschrijft het oude geheugen niet en Python kan een str niet wissen;
        daarom gaat het hele venster na het verzoek weg, en mag niemand meekijken: zie hard_maken in de agent.)"""
        self.oog.setChecked(False)
        self.clear()


class DetailsVak(QScrollArea):
    """Het vak met Details: even hoog als de tekst, zonder rand of balk. Alleen als het venster anders niet op het
    scherm past, maakt het venster het lager (max_hoogte), en schuift de tekst omhoog en omlaag (nooit opzij: de
    tekst breekt af). Zo blijven Annuleren en Toestaan altijd in beeld, ook met grote letters op 150 %."""

    ONBEPERKT = 1 << 20

    def __init__(self, tekst: QLabel):
        super().__init__()
        self.tekst = tekst
        self.max_hoogte = self.ONBEPERKT
        self.setWidget(tekst)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.viewport().setAutoFillBackground(False)
        beleid = self.sizePolicy()
        beleid.setHeightForWidth(True)
        self.setSizePolicy(beleid)

    def zet_max(self, hoogte: int) -> None:
        """Een nieuwe grens. updateGeometry(): de layout van Qt onthoudt de hoogte per breedte, en vergeet die
        alleen dan (anders bleef het vak even hoog als eerst)."""
        if hoogte != self.max_hoogte:
            self.max_hoogte = hoogte
            self.updateGeometry()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, breed: int) -> int:  # noqa: N802
        return min(self.tekst.heightForWidth(breed), self.max_hoogte)

    def sizeHint(self) -> QSize:  # noqa: N802
        breed = self.width() if self.width() > 0 else self.tekst.sizeHint().width()
        return QSize(self.tekst.sizeHint().width(), self.heightForWidth(breed))


class WachtwoordVenster(QDialog):
    """Zegt in gewone woorden wat er gevraagd wordt en door wie, en vraagt het wachtwoord van een beheerder.

    Signalen: toestaan(wachtwoord) bij Toestaan of Enter, annuleren() bij Annuleren, Esc of het kruisje (precies één
    keer), account_gekozen(uid) als je een andere beheerder kiest. De Afhandeling (bugos_wachtwoord) roept terug:
    toon_vraag, toon_info, toon_fout, fout_wachtwoord, bezig, kan_niet en sluit."""

    toestaan = Signal(str)
    annuleren = Signal()
    account_gekozen = Signal(int)
    ERROR_MS = 5000               # an error stays this long, or until you type; PAM's 'place your finger' comes after it

    def __init__(self, kop: str, sub: str, accounts: list[Account], gekozen: int, systeem_zin: str = "",
                 opdracht: str = "", details: list[tuple[str, str]] | None = None):
        super().__init__(None)
        als_dialoog(self)                                              # alleen een kruisje in de titelbalk (C-07)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)   # X11; op Wayland het KWin-script (toon)
        self.setWindowTitle(t("Toestemming nodig", "Permission needed"))
        self.setAccessibleDescription(kop)
        self._weg = False             # True: het venster is klaar (dan geen 'annuleren' meer sturen)
        self._caps = False            # staat Caps Lock aan (lampje of gok)
        self._melding = ("", "")      # (tekst, soort) voor de regel onder het veld: info, fout of bezig
        self._info = ""               # what PAM said last that is no error, for when an error was there long enough
        self._error_timer = QTimer(self)
        self._error_timer.setSingleShot(True)
        self._error_timer.timeout.connect(self._show_info)
        # When can you type? One rule (_knoppen_bijwerken): from the start, unless a password is being checked (_bezig)
        # or PAM does not work (_kan_niet). Not only after PAM's question: with a finger set up PAM waits for that
        # first, and the password is just as good (Afhandeling.geef_wachtwoord). Allow also needs something typed.
        self._bezig = False           # het wachtwoord wordt gecontroleerd (±2 s bij een fout wachtwoord)
        self._kan_niet = False        # PAM of de helper werkt niet: alleen Annuleren
        breed = schermmaat((px(BREEDTE), 0))[0][0]   # op een smal scherm (150 %) niet breder dan het scherm
        self.setMinimumWidth(breed)
        self.setMaximumWidth(breed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(18)
        # Links het slotje, rechts alles wat je moet lezen en invullen (één kolom: je ogen gaan recht naar beneden).
        midden = QHBoxLayout()
        midden.setSpacing(16)
        midden.addWidget(IcoonChip("lijn:slot", "rood", px(44)), 0, Qt.AlignmentFlag.AlignTop)
        kolom = QVBoxLayout()
        kolom.setSpacing(12)
        # 1. Wat er gevraagd wordt en wie het vraagt. label() is PlainText: tekst van buiten wordt nooit opmaak.
        teksten = QVBoxLayout()
        teksten.setSpacing(4)
        self.kop = label(kop, "kop2")
        teksten.addWidget(self.kop)
        self.sub = label(sub, "sub")
        teksten.addWidget(self.sub)
        self.systeem = label(systeem_zin, "klein", kopieerbaar=True)
        if not systeem_zin:
            self.systeem.hide()
        teksten.addWidget(self.systeem)
        kolom.addLayout(teksten)
        # 2. Bij pkexec: precies welk programma als beheerder start. Zichtbaar (niet in Details) en in een kader,
        #    want hier moet je op letten: 'sh -c ...' of een programma uit /tmp hoort op te vallen.
        self.opdracht = label(t("Programma: {opdracht}", "Program: {opdracht}").format(opdracht=opdracht),
                              "klein", kopieerbaar=True)
        if not opdracht:
            self.opdracht.hide()
        kolom.addWidget(self.opdracht)
        # 3. Wie geeft toestemming (één account: alleen tonen; meer beheerders: kiezen).
        self.wie = AccountKeuze(accounts, gekozen)
        self.wie.gekozen.connect(self._account_gekozen)
        kolom.addWidget(self.wie)
        # 4. Het wachtwoord.
        veld_en_regel = QVBoxLayout()
        veld_en_regel.setSpacing(6)
        self.veld = WachtwoordVeld()
        self.veld.textChanged.connect(lambda _tekst: self._knoppen_bijwerken())
        self.veld.textEdited.connect(lambda _text: self._show_info())
        self.veld.caps.connect(self._caps_bijwerken)
        veld_en_regel.addWidget(self.veld)
        # 5. Eén regel voor meldingen: Caps Lock, fout wachtwoord, een vraag van PAM, 'Even controleren...'.
        self.regel = label("", "klein")
        self.regel.setAccessibleName(t("Melding", "Message"))
        self.regel.setVisible(False)
        veld_en_regel.addWidget(self.regel)
        kolom.addLayout(veld_en_regel)
        # 6. Details (dicht): voor wie meekijkt of helpt. Selecteerbaar, om over te nemen. In een vak dat alleen
        #    schuift als het venster anders niet op het scherm past (zie DetailsVak).
        self.details = label("\n".join("{k}: {w}".format(k=k, w=w) for k, w in (details or [])), "klein",
                             kopieerbaar=True)
        self.details_vak = DetailsVak(self.details)
        self.details_vak.setVisible(False)
        kolom.addWidget(self.details_vak)
        midden.addLayout(kolom, 1)
        lay.addLayout(midden)

        # 7. Onderaan: Details links, Annuleren (stil) en Toestaan (rood, Enter) rechts.
        knoppen = QHBoxLayout()
        knoppen.setSpacing(8)
        self.details_knop = Knop(t("Details", "Details"), "stil", "lijn:rechts")
        self.details_knop.setCheckable(True)
        # Een aan/uit-knopje zoals het oogje: spatie klapt open, Enter blijft 'Toestaan' (zoals VraagDialoog).
        self.details_knop.setAutoDefault(False)
        self.details_knop.toggled.connect(self._details)
        if not details:
            self.details_knop.hide()
        knoppen.addWidget(self.details_knop)
        knoppen.addStretch(1)
        self.nee = Knop(t("Annuleren", "Cancel"), "stil")
        self.nee.clicked.connect(self.reject)
        self.ja = Knop(t("Toestaan", "Allow"), "hoofd")
        self.ja.setDefault(True)
        self.ja.setEnabled(False)
        self.ja.clicked.connect(self._geef)
        knoppen.addWidget(self.nee)
        knoppen.addWidget(self.ja)
        lay.addLayout(knoppen)

        # Tab: account -> veld -> oogje -> Details -> Annuleren -> Toestaan.
        volgorde = ([self.wie.combo] if self.wie.combo is not None else []) + \
            [self.veld, self.veld.oog, self.details_knop, self.nee, self.ja]
        for a, b in zip(volgorde, volgorde[1:]):
            QWidget.setTabOrder(a, b)

        # Caps Lock: het lampje elke seconde nakijken zolang het venster open is (je kunt het ook in een ander
        # venster omzetten). Eén klein bestand lezen; geen lampje: dan alleen de gok bij het typen.
        self._caps_timer = QTimer(self)
        self._caps_timer.setInterval(1000)
        self._caps_timer.timeout.connect(lambda: self._caps_bijwerken(-1))
        self.thema_veranderd()

    # ------------------------------------------------ van de Afhandeling (PAM) ---

    def toon_vraag(self, vraag: str, echo: bool) -> None:
        """PAM vraagt iets: meestal 'Password: ' (dan ons eigen 'Wachtwoord'), soms iets anders (een code). What you are
        typing stays, and so does the focus: with a finger set up this comes half a minute later."""
        closed = not self.veld.isEnabled()
        self._bezig = False
        if self._melding[1] == "bezig":
            self._zet_melding("", "")
        wachtwoord = is_wachtwoordvraag(vraag)
        vraag_tekst = t("Wachtwoord", "Password") if wachtwoord else " ".join(vraag.split())[:80]
        self.veld.setPlaceholderText(vraag_tekst)
        self.veld.setAccessibleName(vraag_tekst)
        if echo or not wachtwoord:
            self.veld.clear()      # what is there was typed as the password: never shown, never sent as something else
        # echo: PAM wil dat je ziet wat je typt (geen geheim, bijv. een gebruikersnaam): dan ook geen oogje.
        self.veld.oog.setVisible(not echo)
        self.veld.setEchoMode(QLineEdit.EchoMode.Normal if echo or self.veld.oog.isChecked()
                              else QLineEdit.EchoMode.Password)
        self._knoppen_bijwerken()
        if closed:
            self.veld.setFocus()

    def toon_info(self, tekst: str) -> None:
        """Een mededeling van PAM, zoals 'Leg je vinger op de lezer'. After an error that was only just there: later."""
        self._info = " ".join(tekst.split())
        if not self._error_timer.isActive():
            self._show_info()

    def _show_info(self) -> None:
        if self._info:
            self._zet_melding(self._info, "info")

    def toon_fout(self, tekst: str) -> None:
        """Een foutmelding van PAM, zoals 'Je account is verlopen'."""
        self._zet_melding(" ".join(tekst.split()), "fout")

    def fout_wachtwoord(self, pam_fout: str = "") -> None:
        """Het wachtwoord klopte niet: veld leeg, melding, en meteen opnieuw kunnen typen (de Afhandeling begint
        al een nieuw gesprek). Had PAM zelf een reden gegeven, dan die (zoals GNOME)."""
        self.veld.leeg()
        self._bezig = False
        tekst = " ".join(pam_fout.split()) or t("Dat wachtwoord klopt niet. Probeer het nog eens.",
                                                "That password is not right. Please try again.")
        self._zet_melding(tekst, "fout")
        self._knoppen_bijwerken()
        self.veld.setFocus()

    def bezig(self, aan: bool) -> None:
        """Het wachtwoord wordt gecontroleerd. Bij een fout wachtwoord duurt dat ±2 s (pam_faildelay, nagegaan):
        zonder melding lijkt het venster dan vast te zitten."""
        self._bezig = aan
        self._info = ""
        if aan:
            self._zet_melding(t("Even controleren…", "Checking…"), "bezig")
        elif self._melding[1] == "bezig":
            self._zet_melding("", "")
        self._knoppen_bijwerken()

    def kan_niet(self) -> None:
        """PAM of de helper van polkit werkt nu niet (het gesprek stopte steeds zonder vraag). Dan geen veld meer,
        alleen Annuleren: eindeloos opnieuw proberen helpt niet."""
        self._kan_niet = True
        self._bezig = False
        self._info = ""
        self.veld.leeg()
        self._zet_melding(t("Je wachtwoord kan nu niet worden gecontroleerd. Probeer het later nog eens.",
                            "Your password cannot be checked right now. Please try again later."), "fout")
        self._knoppen_bijwerken()
        self.nee.setFocus()

    def sluit(self) -> None:
        """Het verzoek is klaar (toegestaan, geannuleerd of door polkitd ingetrokken): veld leeg en het venster weg.
        Een nieuw verzoek krijgt een nieuw venster."""
        self._weg = True
        self._caps_timer.stop()
        self.veld.leeg()
        self.hide()
        self.deleteLater()

    # ------------------------------------------------------------ de gebruiker ---

    def _knoppen_bijwerken(self) -> None:
        """De ene regel: typen kan als we niet aan het controleren zijn en PAM werkt. Toestaan kan dan pas met iets in
        het veld (Enter met een leeg veld doet dus niets)."""
        typen = not self._bezig and not self._kan_niet
        if self.veld.isEnabled() != typen:
            if not typen and self.veld.hasFocus():
                # Een veld dat uit gaat, geeft zijn focus aan het volgende onderdeel: dat was 'Details' (met een
                # rode rand, en Enter of spatie deed dan iets anders). Het venster zelf houdt de focus vast: Esc
                # blijft Annuleren, Enter doet niets tot je weer kunt typen.
                self.setFocus(Qt.FocusReason.OtherFocusReason)
            self.veld.setEnabled(typen)
        self.ja.setEnabled(typen and bool(self.veld.text()))

    def _geef(self) -> None:
        """Toestaan of Enter: het wachtwoord rechtstreeks door (signaal), en meteen uit het veld."""
        if not self.ja.isEnabled() or not self.veld.text():
            return
        wachtwoord = self.veld.text()
        self.veld.leeg()
        self.bezig(True)
        self.toestaan.emit(wachtwoord)
        del wachtwoord

    def _account_gekozen(self, uid: int) -> None:
        """Een andere beheerder gekozen: nieuw gesprek (de Afhandeling) en het veld leeg."""
        self.veld.leeg()
        self._bezig = False
        self._kan_niet = False
        self._info = ""
        self._zet_melding("", "")
        self._knoppen_bijwerken()
        self.account_gekozen.emit(uid)

    def reject(self) -> None:
        """Esc, Annuleren en het kruisje (QDialog stuurt alle drie hierheen): één keer 'annuleren'."""
        if not self._weg:
            self._weg = True
            self.annuleren.emit()
        super().reject()

    def toon(self) -> None:
        """Laten zien, boven alles, in het midden en actief (zodat je meteen kunt typen)."""
        self.show()
        self.raise_()
        self.activateWindow()
        if QGuiApplication.platformName().startswith(("wayland", "xcb")):
            # Even wachten tot KWin het venster kent; twee keer, want een trage computer kan het eerste missen.
            for ms in (150, 900):
                QTimer.singleShot(ms, self._naar_voren)

    def _naar_voren(self) -> None:
        if self._weg:
            return
        threading.Thread(target=kwin_script, args=(boven_en_midden_script(os.getpid()), "bugos-wachtwoord"),
                         daemon=True).start()

    # ------------------------------------------------------------ maat en kleur ---

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        # De eerste focus: het veld als je kunt typen. Anders (we controleren, of PAM werkt niet) het venster zelf: Qt
        # gaf hem anders aan 'Details' (een rode rand, en spatie klapte Details open).
        if self.veld.isEnabled():
            self.veld.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._pas_maat()
        self._caps_bijwerken(-1)
        if caps_lock_aan() is not None:
            self._caps_timer.start()

    def hideEvent(self, e) -> None:  # noqa: N802
        self._caps_timer.stop()
        super().hideEvent(e)

    def _pas_maat(self) -> None:
        """Precies de inhoud (zoals VraagDialoog): dan geeft KWin geen knop 'maximaliseren' (C-07), en groeit het
        venster mee als er een melding of Details bij komt. Past het met Details open niet op het scherm (grote
        letters op 150 %: 482 px hoog bij 455 px vrij), dan wordt alleen het vak Details lager en schuift het: de
        knoppen Annuleren en Toestaan mogen nooit onder de rand verdwijnen."""
        lay, breed = self.layout(), self.minimumWidth()
        if lay is None:
            return
        self.details_vak.zet_max(DetailsVak.ONBEPERKT)
        hoog = self._hoogte(lay, breed)
        vrij = vrije_ruimte(self.screen())
        if vrij is not None and self.details_vak.isVisibleTo(self):
            past = max(200, vrij.height() - TITELBALK)    # zoals schermmaat: met de titelbalk van KWin erbij
            if hoog > past:
                heel = self.details_vak.heightForWidth(max(1, self.details_vak.width()))
                self.details_vak.zet_max(max(px(54), heel - (hoog - past)))   # minstens drie regels
                hoog = self._hoogte(lay, breed)
        self.setFixedSize(breed, hoog)

    @staticmethod
    def _hoogte(lay, breed: int) -> int:
        """De hoogte die de inhoud nodig heeft bij deze breedte (afgebroken tekst telt mee)."""
        lay.invalidate()
        lay.activate()
        hoog = lay.totalHeightForWidth(breed) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
        return max(hoog, lay.totalMinimumSize().height())

    def _details(self, aan: bool) -> None:
        self.details_vak.setVisible(aan)
        self.details_knop.setIcon(lijn_icoon("onder" if aan else "rechts", "tekst", 18, gekozen=None))
        self._pas_maat()

    def _caps_bijwerken(self, gok: int = -1) -> None:
        aan = caps_lock_aan()
        if aan is None and gok >= 0:
            aan = bool(gok)        # geen lampje: de gok van het veld
        if aan is not None and aan != self._caps:
            self._caps = aan
            self._melding_tonen()

    def _zet_melding(self, tekst: str, soort: str) -> None:
        self._melding = (tekst, soort)
        self._melding_tonen()
        self._error_timer.stop()
        if tekst and soort == "fout":
            self._error_timer.start(self.ERROR_MS)
            # De schermlezer zegt het ook ('Dat wachtwoord klopt niet'), zoals Banner.zet (U482).
            try:
                from PySide6.QtGui import QAccessible, QAccessibleEvent
                QAccessible.updateAccessibility(QAccessibleEvent(self.regel, QAccessible.Event.Alert))
            except (ImportError, AttributeError, RuntimeError):
                pass

    def _melding_tonen(self) -> None:
        tekst, soort = self._melding
        caps = t("Hoofdletters staan aan (Caps Lock).", "Caps Lock is on.") if self._caps else ""
        delen = [x for x in (tekst, caps) if x]
        self.regel.setText("\n".join(delen))
        if soort == "fout" and tekst:
            kleur = K["fout"]
        elif caps and not tekst:
            kleur = K["let_op"]
        else:
            kleur = K["tekst2"]
        self.regel.setStyleSheet(f"color: {kleur};")
        # Zonder tekst neemt de regel geen ruimte in; met tekst groeit het venster mee (een melding van twee regels
        # mag nooit half verdwijnen onder de knoppen).
        self.regel.setVisible(bool(delen))
        if self.isVisible():
            self._pas_maat()

    def thema_veranderd(self) -> None:
        """Licht/donker live (bugos_ui.zet_thema): de kaders en de meldingsregel hebben eigen kleuren uit K."""
        kader = (f"background: {K['knop']}; border-radius: 10px; padding: 7px 10px; color: {K['tekst']};")
        self.opdracht.setStyleSheet(kader)
        self.details.setStyleSheet(kader.replace(f"color: {K['tekst']};", f"color: {K['tekst2']};"))
        self._melding_tonen()


# ------------------------------------------------------------------- voorbeeld (foto's, opmaaktest) ---

STANDEN = ("begin", "fout", "details", "kiezen", "pkexec", "caps", "controleren")


def voorbeeld_venster(staat: str = "begin") -> WachtwoordVenster:
    """Het venster met voorbeeldgegevens, in een van de STANDEN (bugos-wachtwoord --voorbeeld <staat>). Zonder
    polkit, zonder PAM en zonder echte accounts: voor de opmaaktest (past het op 1280 x 800 van 75 tot 150 %?) en
    voor foto's. Het veld staat open, zoals na de vraag van PAM."""
    from bugos_wachtwoord import voorbeeld
    gegevens = voorbeeld(staat)
    venster = WachtwoordVenster(gegevens["kop"], gegevens["sub"], gegevens["accounts"], gegevens["gekozen"],
                                gegevens["systeem_zin"], gegevens["opdracht"], gegevens["details"])
    venster.toon_vraag("Password: ", False)
    if staat == "fout":
        venster.fout_wachtwoord()
    elif staat == "details":
        venster.details_knop.setChecked(True)
    elif staat == "caps":
        venster._caps = True
        venster._melding_tonen()
    elif staat == "controleren":
        venster.bezig(True)
    return venster
