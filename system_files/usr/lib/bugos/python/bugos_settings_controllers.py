"""Settings > Devices > Controllers (key 'controllers', beta): the game controllers of this PC, a test view for their
buttons and sticks, a vibration test, pairing over Bluetooth, and the controller overlay of the shell.

Like Windows' Bluetooth & devices > Game controllers, the page is there whether or not a controller is connected (an
empty state then), as long as this PC can use one at all (bugos_controllers.stack_available); otherwise it is hidden
and why goes to the journal. What it reads and how: bugos_controllers (no Qt). The overlay itself is the shell's
(ControllerOverlay.qml, shell/src/gamepads.cpp); this page only writes its choice.
"""

from __future__ import annotations

import bugos_config as bi
import bugos_controllers as bco
import bugos_console as bc
from bugos_settings_dependencies import Notes
from bugos_settings_onderdelen import Blad, Keuzes, log_hidden, op_achtergrond, schuifje
from bugos_ui import K, Knop, Rij, label, t
from PySide6.QtCore import QPointF, QRectF, QSocketNotifier, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget


def status_text(c: bco.Controller) -> str:
    """The line under a controller's name: connection and battery."""
    how = {"bluetooth": "Bluetooth", "usb": t("USB", "USB")}.get(c.connection, t("Verbonden", "Connected"))
    if not c.connected:
        return t("Niet verbonden", "Not connected")
    if c.battery is not None:
        bat = (t("laadt op, {n}%", "charging, {n}%") if c.charging else t("batterij {n}%", "battery {n}%")).format(n=c.battery)
    elif c.charging:
        bat = t("laadt op", "charging")
    else:
        bat = {"low": t("batterij bijna leeg", "battery low"), "critical": t("batterij bijna leeg", "battery low"),
               "normal": t("batterij half vol", "battery medium"), "high": t("batterij bijna vol", "battery high"),
               "full": t("batterij vol", "battery full")}.get(c.level)
    return f"{how} · {bat}" if bat else how


# --------------------------------------------------------------------------------------------- test view ---

class ControllerView(QWidget):
    """A drawing of a controller that lights up what you press: the face buttons, bumpers, triggers, D-pad, the
    middle buttons and both sticks (their dot moves, and fills when pressed in)."""

    def __init__(self, state: bco.PadState):
        super().__init__()
        self.state = state
        self.setMinimumSize(460, 260)
        self.setAccessibleName(t("Controllertest", "Controller test"))

    def pressed_names(self) -> list[str]:
        return [bco.BUTTONS[c] for c in sorted(self.state.pressed) if c in bco.BUTTONS]

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        s = min(w / 460, h / 260)
        p.translate((w - 460 * s) / 2, (h - 260 * s) / 2)
        p.scale(s, s)
        line, text, accent = QColor(K["rand_sterk"]), QColor(K["tekst2"]), QColor(K["accent"])
        held = self.state.pressed
        font = QFont(self.font())
        font.setPixelSize(12)
        p.setFont(font)

        def button(rect: QRectF, code: int, name: str, round_: bool = True) -> None:
            on = code in held
            p.setPen(QPen(accent if on else line, 2))
            p.setBrush(accent if on else Qt.BrushStyle.NoBrush)
            if round_:
                p.drawEllipse(rect)
            else:
                p.drawRoundedRect(rect, 6, 6)
            p.setPen(QColor(K["accent_tekst"]) if on else text)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, name)

        # Body outline.
        p.setPen(QPen(line, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(20, 40, 420, 200), 60, 60)
        # Triggers (bars that fill) and bumpers.
        for right, x in ((False, 60), (True, 320)):
            v = self.state.trigger(right)
            p.setPen(QPen(line, 2))
            p.drawRoundedRect(QRectF(x, 4, 80, 14), 5, 5)
            p.fillRect(QRectF(x + 2, 6, 76 * v, 10), accent)
            p.setPen(text)
            p.drawText(QRectF(x, 4, 80, 14), Qt.AlignmentFlag.AlignCenter, "RT" if right else "LT")
            button(QRectF(x, 22, 80, 16), bco.BTN_TR if right else bco.BTN_TL, "RB" if right else "LB", False)
        # Sticks.
        for right, cx, cy, code in ((False, 110, 110, bco.BTN_THUMBL), (True, 290, 180, bco.BTN_THUMBR)):
            x, y = self.state.stick(right)
            p.setPen(QPen(line, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 30, 30)
            p.setBrush(accent if code in held else QColor(K["tekst3"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx + x * 22, cy + y * 22), 10, 10)
        # D-pad.
        for code, dx, dy, name in ((bco.BTN_DPAD_UP, 0, -1, "▲"), (bco.BTN_DPAD_DOWN, 0, 1, "▼"),
                                   (bco.BTN_DPAD_LEFT, -1, 0, "◀"), (bco.BTN_DPAD_RIGHT, 1, 0, "▶")):
            button(QRectF(170 + dx * 22 - 10, 180 + dy * 22 - 10, 20, 20), code, name, False)
        # Face buttons.
        for code, dx, dy in ((bco.BTN_NORTH, 0, -1), (bco.BTN_SOUTH, 0, 1), (bco.BTN_WEST, -1, 0), (bco.BTN_EAST, 1, 0)):
            button(QRectF(350 + dx * 28 - 13, 110 + dy * 28 - 13, 26, 26), code, bco.BUTTONS[code])
        # View, Guide, Menu.
        button(QRectF(180, 100, 30, 18), bco.BTN_SELECT, "", False)
        button(QRectF(212, 70, 36, 36), bco.BTN_MODE, "")
        button(QRectF(250, 100, 30, 18), bco.BTN_START, "", False)
        p.end()


class TestDialog(QDialog):
    """Test a controller: the drawing follows its buttons and sticks; Vibrate where it has force feedback."""

    def __init__(self, parent: QWidget, c: bco.Controller, reader: bco.Reader | None):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle(c.name)
        self.controller, self.reader = c, reader
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(c.name, "kop2"))
        self.hint = label(t("Druk op knoppen en beweeg de sticks.", "Press buttons and move the sticks."), "klein")
        lay.addWidget(self.hint)
        self.view = ControllerView(reader.state if reader else bco.PadState())
        lay.addWidget(self.view, 1)
        buttons = QHBoxLayout()
        self.vibrate = Knop(t("Trillen", "Vibrate"), "gewoon", "lijn:spel")
        self.vibrate.clicked.connect(self.do_vibrate)
        # Only for a controller with force feedback (rumble); otherwise the button is not there (why: the journal).
        if not (c.rumble and (c.device or bi.VOORBEELD)):
            self.vibrate.hide()
        if not c.rumble:
            log_hidden(f"Controllers > {c.name} > Vibrate", "the device reports no FF_RUMBLE")
        buttons.addWidget(self.vibrate)
        buttons.addStretch(1)
        close = Knop(t("Sluiten", "Close"), "hoofd", "lijn:kruis")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self.notifier = None
        if reader is not None:
            self.notifier = QSocketNotifier(reader.fileno(), QSocketNotifier.Type.Read, self)
            self.notifier.activated.connect(self.read)
        self.resize(560, 420)

    def read(self, *_args) -> None:
        try:
            changed = self.reader.read()
        except OSError:
            # Unplugged or switched off while testing: say so in the dialog, stop reading.
            self.notifier.setEnabled(False)
            self.hint.setText(t("De controller is niet meer verbonden.", "The controller is no longer connected."))
            return
        if changed:
            self.view.update()

    def do_vibrate(self) -> None:
        self.vibrate.setEnabled(False)
        op_achtergrond(self, lambda: bco.rumble(self.controller.device) if not bi.VOORBEELD else True,
                       self.after_vibrate)

    def after_vibrate(self, ok) -> None:
        self.vibrate.setEnabled(True)
        if not ok:
            self.hint.setText(t("Trillen lukte niet.", "Couldn't vibrate the controller."))

    def done(self, r: int) -> None:  # noqa: D401
        if self.notifier is not None:
            self.notifier.setEnabled(False)
        if self.reader is not None:
            self.reader.close()
        super().done(r)


# ----------------------------------------------------------------------------------------------- the page ---

class ControllersPage(Blad):
    sleutel, icoon = "controllers", "spel"
    titel_nl, titel_en = "Controllers", "Controllers"
    uitleg_nl, uitleg_en = "Gamecontrollers, testen en de controller-overlay.", "Game controllers, testing and the controller overlay."
    zoekwoorden = ("controller controllers gamepad game controller joystick xbox playstation dualsense dualshock "
                   "switch pro joy-con 8bitdo steam controller testen test knoppen sticks trillen vibration rumble "
                   "force feedback batterij battery overlay guide home knop game bar koppelen pair bluetooth")
    setting_keywords = {"controller-overlay": "game bar guide button xbox button home button ps button menu overlay",
                        "guide-button": "long press hold"}
    instead = "bluetooth"
    REFRESH_MS = 5000      # connected controllers and their battery, while the page is open

    @staticmethod
    def shown() -> bool:
        ok = bco.stack_available()
        if not ok:
            log_hidden("Controllers page", "no input devices or game controller driver on this PC")
        return ok

    def bouw(self) -> None:
        self.found: list[bco.Controller] = []
        self.dialog: TestDialog | None = None
        self.card = self.kaart(t("Je controllers", "Your controllers"))
        self.empty_row = Rij("spel", t("Geen controllers verbonden", "No controllers connected"), "")
        self.card.voeg(self.empty_row)
        self.rows: dict[str, Rij] = {}
        self.pair_row = Rij("bluetooth", t("Een controller koppelen", "Pair a controller"),
                            t("Via Bluetooth", "Over Bluetooth"), klikbaar=True, pijl=True)
        self.pair_row.geklikt.connect(lambda: self.venster.ga_naar("bluetooth"))
        self.card.voeg(self.pair_row)
        self.show_pairing(self.bluetooth_here())

        self.overlay_card = self.kaart(t("In games", "In games"))
        settings = bco.overlay_settings()
        self.overlay_switch = schuifje(settings["on"], self.set_overlay)
        self.overlay_row = Rij("console", t("Controller-overlay", "Controller overlay"),
                               t("Volume, opnamen en game-modus boven een game", "Volume, captures and game mode over a game"),
                               self.overlay_switch)
        self.overlay_card.voeg(self.overlay_row)
        self.guide = Keuzes([(False, t("Indrukken", "Press")), (True, t("Ingedrukt houden", "Hold"))])
        self.guide.zet(settings["hold"])
        self.guide.gekozen.connect(self.set_hold)
        self.guide_row = Rij("spel", t("Guide-knop", "Guide button"),
                             t("De Xbox-, PS- of Home-knop opent de overlay", "The Xbox, PS or Home button opens the overlay"),
                             self.guide)
        self.overlay_card.voeg(self.guide_row)
        self.deps = Notes(self)
        self.deps.attach("controllers-overlay-steam", self.overlay_row)
        self.deps.attach("controllers-guide-overlay-off", self.guide_row)
        self.deps.update(overlay_on=settings["on"], steam_installed=bool(bc.steam_kind()))

        self.timer = QTimer(self)
        self.timer.setInterval(self.REFRESH_MS)
        self.timer.timeout.connect(self.ververs)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.timer.start()

    def hideEvent(self, e) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(e)

    def ververs(self) -> None:
        op_achtergrond(self, lambda: (bco.controllers(), self.bluetooth_here()), self.show_controllers)

    @staticmethod
    def bluetooth_here() -> bool:
        if bi.VOORBEELD:
            return bool(bi._VB.get("bt", True))
        try:
            import bugos_config_netwerk as net
            return net.bt_hardware()
        except Exception:  # noqa: BLE001
            return False

    def show_pairing(self, bluetooth: bool) -> None:
        """Without Bluetooth in this computer: only USB (B134)."""
        self.pair_row.setVisible(bluetooth)
        self.empty_row.zet_uitleg(t("Sluit er een aan met USB of koppel er een via Bluetooth",
                                    "Connect one with USB or pair one over Bluetooth") if bluetooth else
                                  t("Sluit er een aan met USB", "Connect one with USB"))

    def show_controllers(self, result) -> None:
        found, bluetooth = result if isinstance(result, tuple) else ([], False)
        self.found = found
        keys = [c.key for c in found]
        if keys != list(self.rows):
            self.rebuild(found)
        for c in found:
            row = self.rows[c.key]
            row.zet_titel(c.name)
            row.zet_uitleg(status_text(c))
            row.test_button.setVisible(c.connected and (bool(c.event) or bi.VOORBEELD))
        self.empty_row.setVisible(not found)
        self.show_pairing(bluetooth)
        if not bluetooth:
            log_hidden("Controllers > Pair a controller", "this PC has no Bluetooth adapter")

    def rebuild(self, found: list[bco.Controller]) -> None:
        """The list in the order found: a row per controller, the empty state, then pairing."""
        lay = self.card.lay
        old = dict(self.rows)
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None and w.objectName() == "lijn":
                w.deleteLater()
        self.rows = {}
        for c in found:
            row = old.pop(c.key, None)
            if row is None:
                test = Knop(t("Testen", "Test"), "gewoon", "lijn:afspelen")
                test.clicked.connect(lambda _c=False, k=c.key: self.open_test(k))
                row = Rij("spel", c.name, status_text(c), test)
                row.test_button = test
            self.rows[c.key] = row
            self.card.voeg(row)
        for row in old.values():
            row.hide()
            row.deleteLater()
        self.card.voeg(self.empty_row)
        self.card.voeg(self.pair_row)

    def open_test(self, key: str) -> None:
        c = next((x for x in self.found if x.key == key), None)
        if c is None:
            return
        reader = None
        if not bi.VOORBEELD:
            try:
                reader = bco.Reader(c.device, c.letters)
            except OSError as e:
                bco.log(f"test: cannot open {c.device} ({c.name}): {e}", warning=True)
                self.melding.toon(t("Kan de controller niet openen.", "Couldn't open the controller."), "fout")
                return
        self.dialog = TestDialog(self.window(), c, reader)
        self.dialog.open()

    def set_overlay(self, on: bool) -> None:
        if not bco.save_overlay(on=on):
            self.overlay_switch.zet_stil(not on)
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
            return
        self.deps.update(overlay_on=on)

    def set_hold(self, hold: bool) -> None:
        if not bco.save_overlay(hold=hold):
            self.guide.zet(not hold)
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
