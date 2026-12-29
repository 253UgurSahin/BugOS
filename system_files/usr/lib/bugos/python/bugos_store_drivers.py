"""BugOS Store: the Drivers page (Winkel.pagina_drivers), like Device Manager and driver updates on Windows, but calm.

The owner (2026-12): 'a better view of all drivers, and whether they need updating'. The page shows, from top to
bottom:

  - a summary: are all drivers working, is the firmware up to date, and is there a BugOS update (drivers come with
    BugOS, so a BugOS update is a driver update);
  - Firmware (fwupd): the computer's BIOS/UEFI and devices like an SSD or a dock, their version, and 'Update' when
    the LVFS has newer firmware;
  - every device, in groups like Device Manager (bugos_devices): name, driver, version and a status chip. A row
    opens the details (ids, driver, module version, firmware, where it is in /sys) with 'Copy details'. A device
    without a driver says what that means on Linux and what to try.

The graphics card keeps the advice it had before (bugos_drivers): with an Nvidia card on the normal BugOS, 'Switch'
moves to BugOS for Nvidia (Winkel.driver_overstappen, in bugos-store).

Slow things (fwupd, the BugOS update check) run in the background, once per Store window, and fill in their part
of the page when they are done (DriverBeheer keeps them while the Store rebuilds the page). Reading the devices
themselves is fast (/sys), so that happens every time the page is built.
"""

from __future__ import annotations

import bugos_devices as dv
import bugos_drivers as dr
import bugos_firmware as fw
from bugos_settings_onderdelen import BetaBadge, Doorloop, op_achtergrond
from bugos_ui import Chip, Groep, IcoonChip, Kaart, Knop, Rij, disk_full, label, px, start, t
from PySide6.QtCore import QObject, QProcess, QSize, Qt
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout,
                               QWidget)

GROUP_ICONS = {
    "graphics": "videokaart", "display": "schermen", "network": "kabel", "wifi": "wifi", "bluetooth": "bluetooth",
    "sound": "geluid", "storage": "ssd", "usb_controller": "usb", "usb": "usb", "printer": "printer",
    "input": "toetsenbord", "other": "info", "system": "computer",
}
KIND_ICONS = {
    "keyboard": "toetsenbord", "keyboard_mouse": "toetsenbord", "mouse": "muis", "touchpad": "muis",
    "touchscreen": "laptop", "pen": "potlood", "game_controller": "spel", "headset": "geluid", "webcam": "film",
    "usb_drive": "schijf_extern", "phone": "telefoon", "printer": "printer", "bluetooth": "bluetooth",
    "wifi": "wifi", "network": "kabel", "builtin_screen": "laptop", "screen": "schermen", "disk": "ssd",
}


def variant_name(variant: str) -> str:
    return t("BugOS voor Nvidia", "BugOS for Nvidia") if variant == "nvidia" else t("de gewone BugOS", "the normal BugOS")


def with_name(text: str, variant: str) -> str:
    """The sentence with the name of that BugOS in it, and a capital ('the normal BugOS' can come first)."""
    text = text.format(variant_name(variant))
    return text[0].upper() + text[1:]


def waiting_text(variant: str) -> str:
    """The other BugOS is downloaded and starts after a restart."""
    return with_name(t("{} staat klaar. Start je computer opnieuw op om hem te gebruiken.",
                       "{} is ready. Restart your computer to use it."), variant)


def key_text() -> str:
    """Secure Boot refuses the Nvidia driver (bugos_drivers.key_state 'add')."""
    return t("Secure Boot houdt het stuurprogramma van Nvidia tegen tot je de sleutel ervan toevoegt.",
             "Secure Boot blocks the Nvidia driver until you add its key.")


def key_steps() -> str:
    """The key was asked for: what to do on the blue screen (shim's MOK Manager, always in English)."""
    return t("Na het opnieuw opstarten zie je een blauw scherm (MOK Manager). Druk op een toets, kies Enroll MOK, Continue "
             "en Yes, typ het wachtwoord bugos en kies Reboot.",
             "After the restart you see a blue screen (MOK Manager). Press a key, choose Enroll MOK, Continue and Yes, "
             "type the password bugos and choose Reboot.")


def ask_restart(parent) -> bool:
    """The key was asked for: what to do on the blue screen, and whether to restart now."""
    from bugos_shell import vraag_ja
    return vraag_ja(parent, t("Nog één stap na het opnieuw opstarten", "One more step after the restart"), key_steps(),
                    t("Nu opnieuw opstarten", "Restart now"), t("Later", "Later"))


def switch_error(output: str, internet: bool | None = None) -> tuple[str, str]:
    """Why moving to the other BugOS did not work, from what rpm-ostree said and whether the computer is online (None:
    not known). Gives (message, kind)."""
    if "not allowed for user" in output:   # Cancel in the password window
        return t("Niets gedaan: er was geen toestemming.", "Nothing done: permission was not given."), "info"
    if "Transaction in progress" in output:
        return t("Er loopt al een update. Probeer het over een paar minuten nog eens.",
                 "An update is already running. Try again in a few minutes."), "fout"
    if disk_full(output):
        return t("Overstappen lukte niet: je computer is vol. Maak eerst ruimte (bijv. de prullenbak leegmaken in "
                 "Bestanden) en probeer het dan opnieuw.",
                 "Switching did not work: your computer is full. Make room first (for example empty the trash in "
                 "Files) and try again."), "fout"
    if internet is None:
        return t("Overstappen lukte niet. Is er internet? Probeer het straks nog eens.",
                 "Switching did not work. Is there internet? Try again later."), "fout"
    if not internet:
        return t("Overstappen lukte niet: je computer is niet online. Maak verbinding met internet en probeer het nog "
                 "eens.", "Switching did not work: your computer is not online. Connect to the internet and try "
                 "again."), "fout"
    return t("Overstappen lukte niet. Probeer het later nog eens.",
             "Switching did not work. Try again later."), "fout"


def status_chip(status: str) -> Chip:
    text, kind = {
        "ok": (t("Werkt", "Working"), "goed"),
        "no_driver": (t("Geen stuurprogramma", "No driver"), "let_op"),
        "disabled": (t("Uit", "Turned off"), "grijs"),
        "not_needed": (t("Niet nodig", "Not needed"), "grijs"),
    }.get(status, ("?", "grijs"))
    chip = Chip(text, kind)
    chip.setObjectName("status_" + status)   # found back in tests (the text is different in every language)
    return chip


def disabled_text(reason: str) -> str:
    return {
        "airplane": t("Uitgezet (vliegtuigstand, of uit in het snelmenu)",
                      "Turned off (airplane mode, or off in quick settings)"),
        "switch": t("Uitgezet met een schakelaar of toets op de computer",
                    "Turned off with a switch or key on the computer"),
        "blocked": t("Geblokkeerd: dit USB-apparaat mag niet werken", "Blocked: this USB device is not allowed"),
        "screen_off": t("Aangesloten, maar uitgezet bij Instellingen > Scherm",
                        "Connected, but turned off in Settings > Display"),
    }.get(reason, t("Uitgezet", "Turned off"))


def device_line(d: dv.Device) -> str:
    """The second line of a device row: what it is and which driver works for it."""
    parts = [dv.kind_name(d.kind)] if d.kind and d.kind != "other" and d.group in ("usb", "input", "display",
                                                                                     "storage") else []
    if d.status == "no_driver":
        parts.append(t("Er werkt geen stuurprogramma voor dit apparaat", "No driver is working for this device"))
    elif d.status == "disabled":
        parts.append(disabled_text(d.reason))
    elif d.status == "not_needed":
        parts.append(t("Werkt zonder eigen stuurprogramma", "Works without a driver of its own"))
    elif d.driver:
        driver = t("Stuurprogramma: {}", "Driver: {}").format(d.driver)
        parts.append(f"{driver} {d.module_version}" if d.module_version else driver)
    return " · ".join(parts)


def no_driver_help(d: dv.Device, variant: str) -> str:
    """What a device without a driver means on Linux, and what to try. The 'yellow exclamation mark' of Windows."""
    nvidia = d.group == "graphics" and d.vendor_id.lower() == "0x10de"
    if nvidia and variant != "nvidia" and dr.nvidia_supported(d.device_id):
        return t("Dit is een videokaart van Nvidia. Het stuurprogramma van Nvidia zit in BugOS voor Nvidia: kies "
                 "Overstappen bij de videokaart.",
                 "This is an Nvidia graphics card. The Nvidia driver is in BugOS for Nvidia: choose Switch at the "
                 "graphics card.")
    if nvidia and dr.nvidia_supported(d.device_id) and dr.key_state():
        return key_steps() if dr.key_state() == "confirm" else key_text() + " " + t(
            "Kies Sleutel toevoegen bij de videokaart.", "Choose Add key at the graphics card.")
    if nvidia and variant == "nvidia":
        return t("BugOS voor Nvidia heeft het stuurprogramma van Nvidia, maar het nam deze kaart niet. Oudere kaarten "
                 "(van voor ongeveer 2018) werken alleen met het open stuurprogramma nouveau.",
                 "BugOS for Nvidia has the Nvidia driver, but it did not take this card. Older cards (from before "
                 "about 2018) only work with the open driver nouveau.")
    tekst = t("Op Linux zitten de stuurprogramma's in het systeem zelf: je hoeft niets te downloaden of te "
              "installeren, zoals op Windows. Heeft een apparaat geen stuurprogramma, dan kent Linux het meestal "
              "(nog) niet, of komt het pas met een nieuwere BugOS.",
              "On Linux the drivers are part of the system: there is nothing to download or install, like on "
              "Windows. When a device has no driver, Linux usually does not support it (yet), or support comes "
              "with a newer BugOS.")
    tips = [t("Installeer de update van BugOS als die er is: nieuwe stuurprogramma's komen daarmee mee.",
              "Install the BugOS update if there is one: new drivers come with it."),
            t("Start de computer opnieuw op, of steek het apparaat in een andere aansluiting.",
              "Restart the computer, or plug the device into another port.")]
    if d.ids:
        tips.append(t("Zoek op internet naar ‘Linux {}’ om te zien of Linux dit apparaat kent.",
                      "Search the web for ‘Linux {}’ to see whether Linux supports this device.").format(d.ids))
    return (tekst + "\n\n" + t("Wat je kunt proberen:", "What you can try:") + "\n" + "\n".join("• " + x for x in tips)
            + "\n\n" + t("Sommige apparaten gebruikt een app rechtstreeks, zonder stuurprogramma (vingerafdruklezers, "
                         "scanners, sommige telefoons). Werkt het apparaat, dan is alles goed.",
                         "Some devices are used by an app directly, without a driver (fingerprint readers, "
                         "scanners, some phones). If the device works, all is well."))


def status_help(d: dv.Device, variant: str) -> str:
    if d.status == "no_driver":
        return no_driver_help(d, variant)
    if d.status == "disabled":
        return disabled_text(d.reason) + "."
    if d.status == "not_needed":
        return t("Dit onderdeel werkt zonder eigen stuurprogramma. Dat is gewoon zo, er hoeft niets te gebeuren.",
                 "This part works without a driver of its own. That is normal; nothing needs to be done.")
    return t("Het stuurprogramma werkt. Het wordt bijgewerkt met de updates van BugOS.",
             "The driver is working. It is updated with the BugOS updates.")


def copy_text(lines: list[tuple[str, str]], header: str = "") -> str:
    """The details as text for a message ('Copy details'), with the BugOS and Linux version on top."""
    _raw, version = dv.system_version()
    top = header or "BugOS {} · Linux {}".format(version or "?", dv.kernel_version())
    return top + "\n" + "\n".join(f"{k}: {v}" for k, v in lines)


class DetailsVenster(QDialog):
    """The details of one device or firmware: a heading, a status, a short explanation, every fact as a line you
    can select, and 'Copy details' (to paste in a message when you ask for help). The explanation and the facts
    scroll when they do not fit on the screen; the heading and the buttons stay."""

    def __init__(self, ouder: QWidget | None, titel: str, lines: list[tuple[str, str]], uitleg: str = "",
                 chip: Chip | None = None):
        super().__init__(ouder)
        self.setWindowModality(Qt.WindowModality.WindowModal)   # as open() shows it; said here for KWin's bar
        from bugos_shell import als_dialoog
        als_dialoog(self)
        self.setObjectName("driver_details")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(titel)
        self.setMinimumWidth(min(px(540), 900))
        self.tekst = copy_text(lines)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        self.kop = QHBoxLayout()
        self.kop.setSpacing(10)
        self.kop.addWidget(label(titel, "kop2"), 1)
        if chip is not None:
            self.kop.addWidget(chip, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(self.kop)
        self.inhoud = QWidget()
        ilay = QVBoxLayout(self.inhoud)
        ilay.setContentsMargins(0, 0, 0, 0)
        ilay.setSpacing(12)
        if uitleg:
            ilay.addWidget(label(uitleg, "sub", kopieerbaar=True))
        raster = QGridLayout()
        raster.setHorizontalSpacing(16)
        raster.setVerticalSpacing(6)
        for i, (k, v) in enumerate(lines):
            raster.addWidget(label(k, "klein", wrap=False), i, 0, Qt.AlignmentFlag.AlignTop)
            # A long path has no spaces: let it break after each '/' (only on screen; Copy details has the real one).
            raster.addWidget(label(str(v).replace("/", "/\u200b"), "", kopieerbaar=True), i, 1)
        raster.setColumnStretch(1, 1)
        ilay.addLayout(raster)
        self.vlak = QScrollArea()
        self.vlak.setWidget(self.inhoud)
        self.vlak.setWidgetResizable(True)
        self.vlak.setFrameShape(QFrame.Shape.NoFrame)
        self.vlak.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(self.vlak, 1)
        self.knoppen = QHBoxLayout()
        self.knoppen.addStretch(1)
        self.kopieer = Knop(t("Gegevens kopiëren", "Copy details"), "rand", "lijn:kopieer")
        self.kopieer.setObjectName("details_kopieer")
        self.kopieer.clicked.connect(self.kopieer_tekst)
        dicht = Knop(t("Sluiten", "Close"), "hoofd", "lijn:kruis")
        dicht.clicked.connect(self.accept)
        dicht.setDefault(True)
        self.knoppen.addWidget(self.kopieer)
        self.knoppen.addWidget(dicht)
        lay.addLayout(self.knoppen)

    def sizeHint(self) -> QSize:  # noqa: N802
        """As high as the content at the real width (wrapped text included), at most most of the screen."""
        breed = self.minimumWidth()
        binnen = breed - 48 - 12
        ilay = self.inhoud.layout()
        hoog = ilay.totalHeightForWidth(binnen) if ilay.hasHeightForWidth() else ilay.totalSizeHint().height()
        totaal = 22 + self.kop.sizeHint().height() + 12 + hoog + 12 + self.knoppen.sizeHint().height() + 20 + 8
        scherm = self.screen().availableGeometry().height() if self.screen() is not None else 800
        return QSize(breed, min(totaal, int(scherm * 0.85)))

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.resize(self.sizeHint())

    def kopieer_tekst(self) -> None:
        QApplication.clipboard().setText(self.tekst)
        self.kopieer.setText(t("Gekopieerd", "Copied"))


class DriverBeheer(QObject):
    """What the Drivers page keeps while the Store rebuilds it (toon()): the firmware list from fwupd, the BugOS
    update state, a firmware update that is running, and whether the system devices are open. One per Store."""

    def __init__(self, winkel):
        super().__init__(winkel)
        self.winkel = winkel
        self.firmware: fw.FirmwareState | None = None
        self.fw_bezig = False
        self.os_staat: tuple[str, str] | None = None
        self.os_bezig = False
        self.fw_proces: QProcess | None = None
        self.fw_bijwerken_id = ""
        self.fw_name = ""              # the device whose firmware is being updated
        self.waiting = ""              # the other BugOS that waits for a restart (bugos_drivers.waiting_variant)
        self.systeem_open = False
        self._samenvatting: QWidget | None = None
        self._fw_houder: QWidget | None = None
        self.found: list[dv.Device] = []
        self.advice: dict = {}
        self.variant = "main"

    # ------------------------------------------------------------------------------------- the background ---
    def controleer(self, opnieuw: bool = False) -> None:
        """Start what is not known yet (or everything again, 'Check again'): the firmware (fetches new lists from
        the LVFS first) and the BugOS update check."""
        def waiting_known(variant) -> None:
            if (variant or "") != self.waiting:
                self.waiting = variant or ""
                if self.winkel.lijst.sleutel(self.winkel.lijst.currentRow()) == "_drivers":
                    self.winkel.toon()   # the card's row: 'Restart' instead of 'Switch', or the other way round
        op_achtergrond(self, dr.waiting_variant, waiting_known)
        if (self.firmware is None or opnieuw) and not self.fw_bezig:
            self.firmware_lezen(verversen=True)
        if (self.os_staat is None or opnieuw) and not self.os_bezig:
            self.os_bezig = True

            def os_klaar(staat) -> None:
                self.os_bezig = False
                self.os_staat = staat if isinstance(staat, tuple) else ("unknown", "")
                self.ververs()
            op_achtergrond(self, dv.os_update_state, os_klaar)

    def firmware_lezen(self, verversen: bool) -> None:
        self.fw_bezig = True

        def klaar(staat) -> None:
            self.fw_bezig = False
            self.firmware = staat if isinstance(staat, fw.FirmwareState) else fw.FirmwareState(
                available=bool(fw.program()), error="daemon")
            self.ververs()
        op_achtergrond(self, lambda: fw.check(refresh_first=verversen), klaar)

    def ververs(self) -> None:
        """A result came in: fill in the summary and the firmware part again, without rebuilding the page."""
        for houder, vul in ((self._samenvatting, self.vul_samenvatting), (self._fw_houder, self.vul_firmware)):
            if houder is None:
                continue
            try:
                vul(houder)
            except RuntimeError:   # the page was rebuilt meanwhile: the next build shows it
                pass

    # ------------------------------------------------------------------------------------------- the page ---
    def bouw(self, lay: QVBoxLayout) -> None:
        self.variant = dr.image_variant()
        self.found = dv.devices()
        cards = dr.graphics_cards()
        self.advice = {a.card.slot: a for a in dr.advice(cards, self.variant)}
        # A card that bugos_drivers knows (from /sys/class/drm) but the PCI list does not: add it.
        known = {d.address for d in self.found if d.group == "graphics"}
        extra = [dv.Device("graphics", c.full_name, "ok" if c.driver else "no_driver", c.driver,
                           vendor=dr.VENDOR_NAMES.get(c.vendor, ""), vendor_id=c.vendor_id, device_id=c.device_id,
                           bus="pci", address=c.slot) for c in cards if c.slot not in known]
        self.found = extra + self.found
        self.controleer()

        self._samenvatting = QWidget()
        QVBoxLayout(self._samenvatting).setContentsMargins(0, 0, 0, 0)
        self.vul_samenvatting(self._samenvatting)
        lay.addWidget(self._samenvatting)

        self._fw_houder = QWidget()
        QVBoxLayout(self._fw_houder).setContentsMargins(0, 0, 0, 0)
        self.vul_firmware(self._fw_houder)
        lay.addWidget(self._fw_houder)

        groepen = dv.grouped(self.found)
        if not any(g == "graphics" for g, _d in groepen):
            groepen.insert(0, ("graphics", []))
        systeem: list[QWidget] = []
        for groep, lijst in groepen:
            rijen = [self.apparaat_rij(d) for d in lijst]
            if groep == "graphics" and not rijen:
                rijen.append(Rij("lijn:videokaart", t("Geen videokaart gevonden", "No graphics card found"),
                                 t("BugOS kan hier niet zien welke videokaart er is.",
                                   "BugOS cannot see which graphics card there is.")))
            houder = QWidget()
            hlay = QVBoxLayout(houder)
            hlay.setContentsMargins(0, 0, 0, 0)
            hlay.setSpacing(14)
            self.winkel.lijst_groep(hlay, dv.group_name(groep), rijen)
            if groep == "system":
                systeem.append(houder)
            lay.addWidget(houder)
            if groep == "system":
                houder.setVisible(self.systeem_open)
        if systeem:
            aantal = sum(1 for d in self.found if d.group == "system")
            knop = Knop("", "stil")
            knop.setObjectName("drivers_systeem")

            def zet_tekst() -> None:
                knop.setText(t("Systeemonderdelen verbergen", "Hide system devices") if self.systeem_open else
                             t("Systeemonderdelen tonen ({})", "Show system devices ({})").format(aantal))

            def wissel() -> None:
                self.systeem_open = not self.systeem_open
                for h in systeem:
                    h.setVisible(self.systeem_open)
                zet_tekst()
            zet_tekst()
            knop.clicked.connect(lambda _c=False: wissel())
            # Above the system devices: they are many (bridges, controllers) and rarely interesting.
            lay.insertWidget(lay.indexOf(systeem[0]), knop, 0, Qt.AlignmentFlag.AlignLeft)

    def apparaat_rij(self, d: dv.Device) -> Rij:
        icoon = "lijn:" + KIND_ICONS.get(d.kind, GROUP_ICONS.get(d.group, "info"))
        houder = QWidget()
        rechts = QHBoxLayout(houder)
        rechts.setContentsMargins(0, 0, 0, 0)
        rechts.setSpacing(8)
        regel = device_line(d)
        a = self.advice.get(d.address) if d.group == "graphics" else None
        naam = a.card.full_name if a is not None else d.name
        key = ""
        if a is not None:
            regel = self.advies_tekst(a)
            waits = a.state == "switch" and a.target == self.waiting
            key = dr.key_state() if a.state == "key" or (waits and a.target == "nvidia") else ""
            if key == "add":
                regel = key_text()
                rechts.addWidget(self.kaart_knop(t("Sleutel toevoegen", "Add key"), naam, self.winkel.driver_key))
            elif waits or key:
                regel = waiting_text(a.target) if waits else ""
                if key:
                    klaar = with_name(t("{} staat klaar.", "{} is ready."), a.target) + " " if waits else ""
                    regel = klaar + key_steps()
                rechts.addWidget(self.kaart_knop(t("Opnieuw opstarten", "Restart"), naam, self.restart))
            elif a.state == "switch":
                rechts.addWidget(self.kaart_knop(t("Overstappen", "Switch"), naam,
                                                 lambda doel=a.target: self.winkel.driver_overstappen(doel),
                                                 "hoofd" if a.target == "nvidia" else "rand"))
        rechts.addWidget(status_chip(d.status))
        rij = Rij(icoon, naam, regel, rechts=houder, klikbaar=True)
        if key:   # Beta until the owner has seen the blue screen work on a real computer (docs/TESTING.md)
            rij.add_badge(BetaBadge())
        if not rij._kan_stapelen():
            # Only a chip on the right: Rij does not wrap the title then, and a long name ('Realtek RTL8111/8168/
            # 8211/8411 PCI Express Gigabit Ethernet Controller') made the page scroll sideways in a narrow window.
            rij.titel.setWordWrap(True)
        rij.apparaat = d
        rij.setAccessibleDescription(regel)
        rij.geklikt.connect(lambda dev=d: self.toon_apparaat(dev))
        return rij

    def kaart_knop(self, tekst: str, naam: str, doe, soort: str = "hoofd") -> Knop:
        """The button of a graphics card; 'Working…' while the Store does something for it."""
        bezig = getattr(self.winkel, "_driver_proces", None) is not None
        knop = Knop(t("Bezig…", "Working…") if bezig else tekst, soort, "lijn:download")
        knop.setEnabled(not bezig)
        knop.setAccessibleDescription(naam)
        knop.clicked.connect(lambda _c=False: doe())
        return knop

    def restart(self) -> None:
        from bugos_settings_systeem import herstart
        herstart()

    def advies_tekst(self, a) -> str:
        """The advice for a graphics card (bugos_drivers.advice), the same words as the page had before."""
        c = a.card
        if a.state == "ok" and c.vendor == "nvidia":
            versie = dr.nvidia_version()
            return t(f"Het stuurprogramma van Nvidia {versie} werkt.".replace("  ", " "),
                     f"The Nvidia driver {versie} is working.".replace("  ", " "))
        if a.state == "ok":
            return t(f"Het stuurprogramma zit in BugOS ({c.driver}, open source) en werkt.",
                     f"The driver is part of BugOS ({c.driver}, open source) and is working.")
        if a.state == "switch" and a.target == "nvidia":
            return t("Beter met BugOS voor Nvidia: daarin zit het stuurprogramma van Nvidia zelf, sneller in "
                     "games. Nu werkt de kaart met het open stuurprogramma.",
                     "Better with BugOS for Nvidia: it has Nvidia's own driver, faster in games. Now the card "
                     "works with the open driver.")
        if a.state == "switch":
            return t("Er zit geen Nvidia-kaart in deze computer: de gewone BugOS past beter.",
                     "There is no Nvidia card in this computer: the normal BugOS fits better.")
        if a.state == "old":
            return t("Een oudere Nvidia-kaart: het stuurprogramma van Nvidia werkt alleen met kaarten van "
                     "ongeveer 2018 en nieuwer. Deze werkt met het open stuurprogramma (nouveau).",
                     "An older Nvidia card: the Nvidia driver only works with cards from about 2018 and newer. "
                     "This one works with the open driver (nouveau).")
        if a.state == "key":
            return key_text()
        if c.driver:   # BugOS for Nvidia, a newer card, and yet not Nvidia's driver
            return t("Deze kaart werkt nu met het open stuurprogramma ({}).",
                     "This card now works with the open driver ({}).").format(c.driver)
        return t("Er draait geen stuurprogramma voor deze kaart.", "No driver is running for this card.")

    def toon_apparaat(self, d: dv.Device) -> None:
        DetailsVenster(self.winkel, d.name, dv.details(d), status_help(d, self.variant), status_chip(d.status)).open()

    # ------------------------------------------------------------------------------------------ summary ---
    @staticmethod
    def _leeg(houder: QWidget) -> QVBoxLayout:
        lay = houder.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        return lay

    def vul_samenvatting(self, houder: QWidget) -> None:
        lay = self._leeg(houder)
        tel = dv.counts(self.found)
        updates = len(self.firmware.updates) if self.firmware is not None else 0
        geen = tel["no_driver"]
        if geen:
            kop = (t("1 apparaat heeft geen stuurprogramma", "1 device has no driver") if geen == 1 else
                   t("{} apparaten hebben geen stuurprogramma", "{} devices have no driver").format(geen))
        elif updates:
            kop = (t("1 firmware-update beschikbaar", "1 firmware update available") if updates == 1 else
                   t("{} firmware-updates beschikbaar", "{} firmware updates available").format(updates))
        else:
            kop = t("Alle stuurprogramma's werken", "All drivers are working")
        kaart = Kaart(marge=18, ruimte=10)
        kaart.setObjectName("drivers_samenvatting")
        boven = QHBoxLayout()
        boven.setSpacing(14)
        boven.addWidget(IcoonChip("uitroep" if geen or updates else "vink", "oranje" if geen or updates else "groen",
                                  40), 0, Qt.AlignmentFlag.AlignTop)
        blok = QVBoxLayout()
        blok.setSpacing(4)
        kop_label = label(kop, "kop2")
        kop_label.setObjectName("drivers_kop")
        blok.addWidget(kop_label)
        blok.addWidget(label(t("Stuurprogramma's horen bij BugOS en worden daarmee bijgewerkt.",
                               "Drivers are part of BugOS and are updated with it."), "sub"))
        boven.addLayout(blok, 1)
        kaart.lay.addLayout(boven)
        for regel in (self.regel_stuurprogrammas(tel), self.regel_bugos(), self.regel_firmware()):
            kaart.lay.addWidget(regel)
        kaart.lay.addWidget(label(
            t("Deze computer gebruikt BugOS voor Nvidia." if self.variant == "nvidia" else
              "Deze computer gebruikt de gewone BugOS (voor AMD en Intel).",
              "This computer uses BugOS for Nvidia." if self.variant == "nvidia" else
              "This computer uses the normal BugOS (for AMD and Intel)."), "klein"))
        opnieuw = Knop(t("Bezig met controleren…", "Checking…") if self.fw_bezig or self.os_bezig else
                       t("Opnieuw controleren", "Check again"), "rand", "lijn:verversen")
        opnieuw.setObjectName("drivers_opnieuw")
        opnieuw.setEnabled(not (self.fw_bezig or self.os_bezig))
        opnieuw.clicked.connect(lambda _c=False: self.opnieuw())
        rij = Doorloop(10)
        rij.addWidget(opnieuw)
        kaart.lay.addLayout(rij)
        lay.addWidget(kaart)

    def opnieuw(self) -> None:
        self.controleer(opnieuw=True)
        self.ververs()

    def _status_regel(self, icoon: str, tekst: str, naam: str, knop: Knop | None = None) -> QWidget:
        w = QWidget()
        w.setObjectName(naam)
        rij = QHBoxLayout(w)
        rij.setContentsMargins(0, 0, 0, 0)
        rij.setSpacing(10)
        teken = IcoonChip(icoon, {"vink": "groen", "uitroep": "oranje"}.get(icoon, "neutraal"), 22,
                          vol=icoon in ("vink", "uitroep"))
        rij.addWidget(teken, 0, Qt.AlignmentFlag.AlignTop)
        tekst_label = label(tekst, "")
        tekst_label.setObjectName(naam + "_tekst")
        rij.addWidget(tekst_label, 1)
        if knop is not None:
            rij.addWidget(knop, 0, Qt.AlignmentFlag.AlignVCenter)
        return w

    def regel_stuurprogrammas(self, tel: dict) -> QWidget:
        geen, uit = tel["no_driver"], tel["disabled"]
        if geen:
            tekst = (t("1 apparaat heeft geen stuurprogramma. Kies het hieronder voor uitleg.",
                       "1 device has no driver. Choose it below for an explanation.") if geen == 1 else
                     t("{} apparaten hebben geen stuurprogramma. Kies er een hieronder voor uitleg.",
                       "{} devices have no driver. Choose one below for an explanation.").format(geen))
        else:
            tekst = t("Elk apparaat heeft een werkend stuurprogramma.", "Every device has a working driver.")
        if uit:
            tekst += " " + (t("1 apparaat staat uit.", "1 device is turned off.") if uit == 1 else
                            t("{} apparaten staan uit.", "{} devices are turned off.").format(uit))
        return self._status_regel("uitroep" if geen else "vink", tekst, "drivers_regel_stuur")

    def regel_bugos(self) -> QWidget:
        _raw, versie = dv.system_version()
        naam = f"BugOS {versie}" if versie else "BugOS"
        staat, _nieuw = self.os_staat or (("checking", "") if self.os_bezig else ("unknown", ""))
        knop = None
        if staat == "available":
            tekst = t("{}: er is een update van BugOS. Daarmee komen ook nieuwere stuurprogramma's.",
                      "{}: a BugOS update is available. It also brings newer drivers.").format(naam)
            knop = Knop(t("Naar Updates", "Go to Updates"), "hoofd", "lijn:verversen")
            knop.setObjectName("drivers_updates")
            knop.clicked.connect(lambda _c=False: start("bugos-settings", "updates"))
            icoon = "uitroep"
        elif staat == "ready":
            tekst = t("{}: een nieuwe BugOS staat klaar. Start de computer opnieuw op om hem te gebruiken, met "
                      "nieuwere stuurprogramma's.",
                      "{}: a new BugOS is ready. Restart the computer to use it, with newer drivers.").format(naam)
            icoon = "uitroep"
        elif staat == "up_to_date":
            tekst = t("{} is bij, en daarmee ook de stuurprogramma's.",
                      "{} is up to date, and so are the drivers.").format(naam)
            icoon = "vink"
        elif staat == "checking":
            tekst = t("{}: kijken of er een update is…", "{}: checking for an update…").format(naam)
            icoon = "lijn:verversen"
        elif staat == "offline":
            tekst = t("{}: kijken naar updates lukte niet (geen internet?). Stuurprogramma's komen mee met de updates "
                      "van BugOS.",
                      "{}: could not check for updates (no internet?). Drivers come with the BugOS updates.").format(
                          naam)
            icoon = "lijn:info"
        else:
            tekst = t("{}: stuurprogramma's worden bijgewerkt met de updates van BugOS.",
                      "{}: drivers are updated with the BugOS updates.").format(naam)
            icoon = "lijn:info"
        return self._status_regel(icoon, tekst, "drivers_regel_bugos", knop)

    def regel_firmware(self) -> QWidget:
        f = self.firmware
        if f is None:
            return self._status_regel("lijn:verversen", t("Firmware: kijken of er updates zijn…",
                                                          "Firmware: checking for updates…"), "drivers_regel_fw")
        if not f.available or f.error:
            return self._status_regel("lijn:info", t("Firmware: kan hier niet gecontroleerd worden.",
                                                     "Firmware: cannot be checked here."), "drivers_regel_fw")
        n = len(f.updates)
        if n:
            tekst = (t("Firmware: 1 update beschikbaar (zie Firmware hieronder).",
                       "Firmware: 1 update available (see Firmware below).") if n == 1 else
                     t("Firmware: {} updates beschikbaar (zie Firmware hieronder).",
                       "Firmware: {} updates available (see Firmware below).").format(n))
            return self._status_regel("uitroep", tekst, "drivers_regel_fw")
        if f.checked and f.refreshed is not False:
            return self._status_regel("vink", t("Firmware: alles is bij.", "Firmware: everything is up to date."),
                                      "drivers_regel_fw")
        return self._status_regel("lijn:info", t("Firmware: de nieuwste lijst kon niet worden opgehaald (geen "
                                                 "internet?).",
                                                 "Firmware: the latest list could not be fetched (no internet?)."),
                                  "drivers_regel_fw")

    # ------------------------------------------------------------------------------------------ firmware ---
    def vul_firmware(self, houder: QWidget) -> None:
        lay = self._leeg(houder)
        binnen = QWidget()
        blay = QVBoxLayout(binnen)
        blay.setContentsMargins(0, 0, 0, 0)
        blay.setSpacing(14)
        f = self.firmware
        rijen: list[QWidget] = []
        if f is None:
            rijen.append(Rij("lijn:verversen", t("Firmware controleren…", "Checking the firmware…"),
                             t("BugOS vraagt fwupd welke firmware er is, en of er nieuwere is.",
                               "BugOS asks fwupd which firmware there is, and whether there is newer firmware.")))
        elif f.error == "missing":
            rijen.append(Rij("lijn:info", t("Firmware-updates zijn hier niet beschikbaar",
                                            "Firmware updates are not available here"),
                             t("fwupd, het onderdeel dat firmware bijwerkt, staat niet op deze computer.",
                               "fwupd, the part that updates firmware, is not on this computer.")))
        elif f.error:
            rijen.append(Rij("lijn:info", t("De firmwaredienst antwoordt niet", "The firmware service does not answer"),
                             t("fwupd reageert nu niet. Kies later Opnieuw controleren.",
                               "fwupd does not respond right now. Choose Check again later.")))
        elif not f.devices:
            rijen.append(Rij("lijn:info", t("Geen firmware om bij te werken", "No firmware to update"),
                             t("Geen apparaat in deze computer krijgt firmware-updates via fwupd. Een update voor het "
                               "BIOS vind je dan op de website van de maker van je computer.",
                               "No device in this computer gets firmware updates through fwupd. A BIOS update is then "
                               "on the website of your computer's maker.")))
        else:
            rijen += [self.firmware_rij(d) for d in f.devices]
        blay.addWidget(label(t("Firmware", "Firmware"), "kop3"))
        blay.addWidget(label(t("De software in apparaten, zoals het BIOS, een SSD of een dock. Updates komen van de "
                               "makers, via fwupd.org.",
                               "The software inside devices, such as the BIOS, an SSD or a dock. Updates come from "
                               "their makers, through fwupd.org."), "klein"))
        groep = Groep()
        groep.setObjectName("drivers_firmware")
        groep.lay.setContentsMargins(4, 4, 4, 4)   # like Winkel.lijst_groep
        for r in rijen:
            groep.voeg(r)
        blay.addWidget(groep)
        lay.addWidget(binnen)

    def firmware_rij(self, d: fw.FirmwareDevice) -> Rij:
        houder = QWidget()
        rechts = QHBoxLayout(houder)
        rechts.setContentsMargins(0, 0, 0, 0)
        rechts.setSpacing(8)
        regel = t("Versie {}", "Version {}").format(d.version)
        if d.update is not None:
            regel += " · " + t("nieuw: {}", "new: {}").format(d.update.version)
            bezig = self.fw_bijwerken_id == d.device_id
            knop = Knop(t("Bezig…", "Working…") if bezig else t("Bijwerken", "Update"), "hoofd", "lijn:verversen")
            knop.setObjectName("firmware_bijwerken")
            knop.setEnabled(not self.fw_bijwerken_id)
            knop.setAccessibleDescription(d.name)
            knop.clicked.connect(lambda _c=False, dev=d: self.firmware_bijwerken(dev))
            rechts.addWidget(knop)
            chip = Chip(t("Update beschikbaar", "Update available"), "let_op")
        else:
            chip = Chip(t("Bij", "Up to date"), "goed")
        rechts.addWidget(chip)
        icoon = "lijn:" + ("laptop" if d.is_computer else "ssd" if "drive-harddisk" in d.icons else
                           "usb" if any("usb" in i for i in d.icons) else "info")
        rij = Rij(icoon, d.name, regel, rechts=houder, klikbaar=True)
        if not rij._kan_stapelen():
            rij.titel.setWordWrap(True)   # see apparaat_rij
        rij.firmware = d
        rij.geklikt.connect(lambda dev=d: self.toon_firmware(dev))
        return rij

    def firmware_regels(self, d: fw.FirmwareDevice) -> list[tuple[str, str]]:
        lines = [(t("Naam", "Name"), d.name)]
        if d.vendor:
            lines.append((t("Maker", "Maker"), d.vendor))
        lines.append((t("Versie", "Version"), d.version))
        if d.update is not None:
            lines.append((t("Nieuwe versie", "New version"), d.update.version))
            if d.update.summary:
                lines.append((t("Over de update", "About the update"), d.update.summary))
            if d.update.description:
                lines.append((t("Wat er nieuw is", "What is new"), d.update.description[:600]))
        lines.append((t("Opnieuw opstarten nodig", "Restart needed"), t("ja", "yes") if d.needs_restart else
                      t("nee", "no")))
        if d.plugin:
            lines.append((t("Onderdeel van fwupd", "fwupd plugin"), d.plugin))
        lines.append((t("Apparaat-id (fwupd)", "Device ID (fwupd)"), d.device_id))
        return lines

    def toon_firmware(self, d: fw.FirmwareDevice) -> None:
        uitleg = (t("Er is nieuwere firmware voor dit apparaat. Kies Bijwerken in de lijst om hem te installeren.",
                    "There is newer firmware for this device. Choose Update in the list to install it.")
                  if d.update is not None else
                  t("De firmware van dit apparaat is bij.", "The firmware of this device is up to date."))
        if d.update is not None and d.needs_restart:
            uitleg += " " + t("Hij wordt geïnstalleerd als de computer opnieuw opstart.",
                              "It is installed when the computer restarts.")
        chip = Chip(t("Update beschikbaar", "Update available"), "let_op") if d.update is not None else \
            Chip(t("Bij", "Up to date"), "goed")
        DetailsVenster(self.winkel, d.name, self.firmware_regels(d), uitleg, chip).open()

    def firmware_bijwerken(self, d: fw.FirmwareDevice) -> None:
        """Install newer firmware for one device: ask first, then 'fwupdmgr update <id>' (fwupd asks for the
        password). Firmware for the computer itself is installed at the next restart: then the message says so."""
        import bugos_shell
        if self.fw_proces is not None or d.update is None:
            return
        tekst = t("BugOS downloadt versie {} van fwupd.org en installeert die. Houd de computer aan de oplader en zet "
                  "hem niet uit.",
                  "BugOS downloads version {} from fwupd.org and installs it. Keep the computer on the charger and "
                  "do not turn it off.").format(d.update.version)
        if d.needs_restart:
            tekst += " " + t("Deze update wordt geïnstalleerd als de computer opnieuw opstart: dat opstarten duurt "
                             "dan een paar minuten langer.",
                             "This update is installed when the computer restarts: that start takes a few minutes "
                             "longer.")
        if not bugos_shell.vraag_ja(self.winkel, t("Firmware van {} bijwerken?", "Update the firmware of {}?").format(
                d.name), tekst, t("Bijwerken", "Update")):
            return
        proces = QProcess(self)
        proces.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.fw_proces = proces
        self.fw_bijwerken_id = d.device_id
        self.fw_name = d.name

        def klaar(code: int, _status=None) -> None:
            if self.fw_proces is not proces:   # already handled (a crash gives errorOccurred and finished)
                return
            uit = bytes(proces.readAll()).decode(errors="ignore")
            self.fw_proces = None
            self.fw_bijwerken_id = ""
            if code == 0 and d.needs_restart:
                self.winkel.meld(t("De firmware van {} staat klaar. Start de computer opnieuw op om hem te "
                                   "installeren; zet de computer niet uit terwijl dat gebeurt.",
                                   "The firmware of {} is ready. Restart the computer to install it; do not turn the "
                                   "computer off while that happens.").format(d.name), "goed")
            elif code == 0:
                self.winkel.meld(t("De firmware van {} is bijgewerkt.", "The firmware of {} has been updated.").format(
                    d.name), "goed")
            else:
                fout = fw.update_error(uit)
                self.winkel.meld(fout or t("Er is niets veranderd.", "Nothing has changed."),
                                 "fout" if fout else "info")
            self.firmware_lezen(verversen=False)
            self.ververs()

        proces.finished.connect(klaar)
        # fwupdmgr that does not start at all gives no 'finished'.
        proces.errorOccurred.connect(lambda e: klaar(-1) if e == QProcess.ProcessError.FailedToStart else None)
        self.winkel.meld(self.winkel.driver_busy()[0], "bezig")
        opdracht = fw.update_command(d.device_id)
        proces.start(opdracht[0], opdracht[1:])
        self.ververs()


def beheer(winkel) -> DriverBeheer:
    """The one DriverBeheer of this Store window (made at the first visit of the page)."""
    b = getattr(winkel, "_drivers_beheer", None)
    if b is None:
        b = winkel._drivers_beheer = DriverBeheer(winkel)
    return b


def bouw(winkel, lay: QVBoxLayout) -> None:
    beheer(winkel).bouw(lay)

