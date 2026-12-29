"""BugOS Settings: Apps and gaming > Graphics card (GraphicsCardPage, key 'graphics-card').

Where AMD Adrenalin and the Nvidia App put it: the card, Upscaling (FSR 4 / DLSS upgrade, bugos_upscaling) and
Performance tuning (power limit, fan, and with Advanced tuning the clock, voltage and memory clock; bugos_gpu). On
Nvidia: power limit, fan and, under Advanced, the GPU and memory clock offsets, with no unlock. The page reads sysfs,
/var/lib/bugos/gpu/state.json and nvml.json, so opening it never asks for a password (an Nvidia card's limits are read
once per driver with 'bugos-gpu-root probe', which polkit allows without one); Apply, Reset and Advanced tuning go
through pkexec /usr/libexec/bugos-gpu-root. Apply asks "Keep these settings?" and reverts after
15 seconds without an answer, like a display change in Windows. Numbers and ids go to the journal, not on the page.
"""

from __future__ import annotations

import json
import subprocess

import bugos_config as bi
import bugos_gpu as gpu
import bugos_settings_dependencies as deps
import bugos_steam_env as steam
import bugos_upscaling as up
from bugos_settings_onderdelen import Blad, Keuzes, log_hidden, op_achtergrond, schuifje, run_dialog
from bugos_ui import Groep, Knop, Rij, kleur, label, lijn_icoon, px, sectie, t, vraag_ja, zet_label_icoon
from PySide6.QtCore import QPointF, QProcess, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QSlider, QVBoxLayout, QWidget


def _num(value: int) -> str:
    """1200 -> '1 200' (a thin space, as Windows writes RPM)."""
    return f"{value:,}".replace(",", " ")


class ValueSlider(QWidget):
    """A slider with its value and unit next to it ('280 W', '−100 MHz')."""

    changed = Signal(int)

    def __init__(self, unit: str, step: int = 1, fmt=None):
        super().__init__()
        self.unit, self.step, self.fmt = unit, step, fmt
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.balk = QSlider(Qt.Orientation.Horizontal)
        self.balk.setMinimumWidth(px(160))
        self.balk.setSingleStep(step)
        self.balk.setPageStep(step * 10)
        self.balk.setCursor(Qt.CursorShape.PointingHandCursor)
        lay.addWidget(self.balk, 1)
        self.getal = label("", "kop3", wrap=False)
        self.getal.setMinimumWidth(px(84))
        self.getal.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.getal)
        self.balk.valueChanged.connect(self._moved)

    def text_for(self, value: int) -> str:
        if self.fmt:
            return self.fmt(value)
        sign = "−" if value < 0 else ""
        return f"{sign}{_num(abs(value))} {self.unit}"

    def _moved(self, value: int) -> None:
        if self.step > 1 and value % self.step and value not in (self.balk.minimum(), self.balk.maximum()):
            self.balk.setValue(round(value / self.step) * self.step)
            return
        self.getal.setText(self.text_for(value))
        self.changed.emit(value)

    def set_step(self, step: int) -> None:
        self.step = step
        self.balk.setSingleStep(step)
        self.balk.setPageStep(step * 10)

    def set_range(self, lo: int, hi: int) -> None:
        self.balk.blockSignals(True)
        self.balk.setRange(lo, hi)
        self.balk.blockSignals(False)

    def zet(self, value: int) -> None:
        self.balk.blockSignals(True)
        self.balk.setValue(value)
        self.balk.blockSignals(False)
        self.getal.setText(self.text_for(self.balk.value()))

    def value(self) -> int:
        return self.balk.value()


class CurveEditor(QWidget):
    """A fan curve: temperature (°C) across, fan speed (%) up. Drag a point; or with the keyboard: 1-5 picks a point,
    the arrows move it (Shift: by 5)."""

    changed = Signal()
    PAD_L, PAD_R, PAD_T, PAD_B = 40, 14, 24, 26

    def __init__(self):
        super().__init__()
        self.points: list[tuple[int, int]] = []
        self.temp_range, self.speed_range = (20, 100), (0, 100)
        self.axis = ""
        self.current = 0
        self.dragging: int | None = None
        self.setMinimumHeight(px(190))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(t("Ventilatorcurve", "Fan curve"))

    def set_curve(self, points, temp_range, speed_range, axis: str) -> None:
        self.points = [(int(a), int(b)) for a, b in points]
        self.temp_range, self.speed_range, self.axis = tuple(temp_range), tuple(speed_range), axis
        self.current = min(self.current, max(0, len(self.points) - 1))
        self._describe()
        self.update()

    def _describe(self) -> None:
        self.setAccessibleDescription(", ".join(f"{a} °C {b} %" for a, b in self.points))

    def _plot(self) -> QRectF:
        return QRectF(self.PAD_L, self.PAD_T, max(10, self.width() - self.PAD_L - self.PAD_R),
                      max(10, self.height() - self.PAD_T - self.PAD_B))

    def _x(self, temp: float) -> float:
        r, (lo, hi) = self._plot(), self.temp_range
        return r.left() + (temp - lo) / max(1, hi - lo) * r.width()

    def _y(self, speed: float) -> float:
        r = self._plot()
        return r.bottom() - speed / 100 * r.height()

    def _value_at(self, pos: QPointF) -> tuple[int, int]:
        r, (lo, hi) = self._plot(), self.temp_range
        temp = lo + (pos.x() - r.left()) / r.width() * (hi - lo)
        speed = (r.bottom() - pos.y()) / r.height() * 100
        return round(temp), round(speed)

    def move_point(self, i: int, temp: int, speed: int) -> None:
        """Move point i, kept inside the ranges and between its neighbours (rising temperature, never falling speed)."""
        if not 0 <= i < len(self.points):
            return
        t_lo = self.points[i - 1][0] + 1 if i > 0 else self.temp_range[0]
        t_hi = self.points[i + 1][0] - 1 if i + 1 < len(self.points) else self.temp_range[1]
        s_lo = self.points[i - 1][1] if i > 0 else self.speed_range[0]
        s_hi = self.points[i + 1][1] if i + 1 < len(self.points) else self.speed_range[1]
        new = (min(max(temp, t_lo), t_hi), min(max(speed, max(s_lo, self.speed_range[0])), min(s_hi, self.speed_range[1])))
        if new != self.points[i]:
            self.points[i] = new
            self._describe()
            self.update()
            self.changed.emit()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        pos = e.position()
        near = [(abs(self._x(a) - pos.x()) + abs(self._y(b) - pos.y()), i) for i, (a, b) in enumerate(self.points)]
        if near:
            dist, i = min(near)
            if dist < px(28):
                self.dragging = self.current = i
                self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self.dragging is not None:
            self.move_point(self.dragging, *self._value_at(e.position()))

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self.dragging = None

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if not self.points:
            return super().keyPressEvent(e)
        key, step = e.key(), 5 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        if Qt.Key.Key_1 <= key <= Qt.Key.Key_9 and key - Qt.Key.Key_1 < len(self.points):
            self.current = key - Qt.Key.Key_1
            self.update()
            return
        a, b = self.points[self.current]
        moves = {Qt.Key.Key_Left: (-step, 0), Qt.Key.Key_Right: (step, 0), Qt.Key.Key_Up: (0, step),
                 Qt.Key.Key_Down: (0, -step)}
        if key in moves:
            da, db = moves[key]
            self.move_point(self.current, a + da, b + db)
            return
        super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._plot()
        small = QFont(self.font())
        small.setPixelSize(px(12))
        p.setFont(small)
        grid = QPen(kleur("rand"), 1)
        text = kleur("tekst3")
        for speed in (0, 25, 50, 75, 100):
            y = self._y(speed)
            p.setPen(grid)
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(text)
            p.drawText(QRectF(0, y - 8, self.PAD_L - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{speed}%")
        lo, hi = self.temp_range
        step = 10 if hi - lo > 40 else 5
        for temp in range((lo + step - 1) // step * step, hi + 1, step):
            x = self._x(temp)
            p.setPen(grid)
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(text)
            p.drawText(QRectF(x - 20, r.bottom() + 4, 40, 16), Qt.AlignmentFlag.AlignCenter, f"{temp}°")
        if self.axis:   # which temperature the curve follows, above the plot
            p.drawText(QRectF(r.left(), 0, r.width(), self.PAD_T - 6),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, self.axis + " °C")
        if not self.points:
            return
        accent = kleur("accent")
        path = QPainterPath(QPointF(r.left(), self._y(self.points[0][1])))
        for a, b in self.points:
            path.lineTo(QPointF(self._x(a), self._y(b)))
        path.lineTo(QPointF(r.right(), self._y(self.points[-1][1])))
        p.setPen(QPen(accent, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        for i, (a, b) in enumerate(self.points):
            chosen = i == self.current and self.hasFocus()
            p.setPen(QPen(accent, 2))
            p.setBrush(accent if chosen or i == self.dragging else kleur("vlak"))
            p.drawEllipse(QPointF(self._x(a), self._y(b)), 6, 6)


class KeepDialog(QDialog):
    """'Keep these settings?' with a countdown, like a display change in Windows. No answer reverts."""

    def __init__(self, parent: QWidget | None, seconds: int = gpu.CONFIRM_SECONDS):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle(t("Deze instellingen houden?", "Keep these settings?"))
        self.left = seconds
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("Deze instellingen houden?", "Keep these settings?"), "kop2"))
        self.count = label("", "sub")
        lay.addWidget(self.count)
        row = QHBoxLayout()
        row.addStretch(1)
        self.revert = Knop(t("Terugzetten", "Revert"), "stil", "lijn:ongedaan")
        self.revert.clicked.connect(self.reject)
        self.keep = Knop(t("Wijzigingen houden", "Keep changes"), "hoofd", "lijn:vink")
        self.keep.clicked.connect(self.accept)
        row.addWidget(self.revert)
        row.addWidget(self.keep)
        lay.addLayout(row)
        self.revert.setDefault(True)   # Enter out of habit: the safe answer
        self.setMinimumWidth(px(420))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self._show_count()

    def _show_count(self) -> None:
        self.count.setText(t("Terugzetten over 1 seconde.", "Reverting in 1 second.") if self.left == 1 else
                           t("Terugzetten over {n} seconden.", "Reverting in {n} seconds.").format(n=self.left))

    def _tick(self) -> None:
        self.left -= 1
        if self.left <= 0:
            self.timer.stop()
            self.reject()
            return
        self._show_count()


class GraphicsCardPage(Blad):
    sleutel, icoon = "graphics-card", "videokaart"
    titel_nl, titel_en = "Videokaart", "Graphics card"
    uitleg_nl, uitleg_en = "Opschalen, vermogen, ventilator en kloksnelheid.", "Upscaling, power, fan and clocks."
    zoekwoorden = ("videokaart grafische kaart gpu graphics card radeon amd overklokken onderklokken undervolt "
                   "ventilator ventilatorcurve fan curve fan speed power limit vermogen tdp afterburner adrenalin "
                   "tuning afstellen clock kloksnelheid voltage spanning overclock fsr fsr4 fidelityfx upscaling "
                   "opschalen dlss super resolution")
    # Extra words for single settings in Settings search (tools/build-settings-index.py), by anchor.
    setting_keywords = {"zero-rpm": "fan stop semi-passive ventilator stil",
                        "power-limit": "tdp power target vermogensdoel",
                        "fan": "fan curve fan speed ventilatorcurve ventilatorsnelheid",
                        "gpu-clock-offset": "overclock underclock overklokken onderklokken",
                        "voltage-offset": "undervolt onderspanning"}

    HELPER = ["pkexec", gpu.HELPER]   # tests run the helper itself here

    def bouw(self) -> None:
        self.cards: list[gpu.Card] = []
        self.card: gpu.Card | None = None
        self.state: dict = {"cards": {}}
        self.overdrive: dict = {"on": False, "asked": None}   # the kernel's switch; what it becomes after a restart
        self.without_tuning = False     # started with bugos.gpu=default
        self.saved: dict = {}           # the kept values that the card has now ...
        self.unused: list[str] = []     # ... and the names of those that it does not have
        self.proc: QProcess | None = None
        self.keep_dialog: KeepDialog | None = None
        self.notice = False
        self.result = ""
        self.loading = False
        self.limits: dict[str, tuple[int, int]] = {}
        self.shown: dict = {}           # what the controls said when the card was shown: the rest is a change
        self.probed: set[str] = set()   # Nvidia cards whose limits were asked for in this visit (asked once)

        self.chooser_box = QWidget()
        QVBoxLayout(self.chooser_box).setContentsMargins(0, 0, 0, 0)
        self.chooser: Keuzes | None = None
        self.lay.addWidget(self.chooser_box)
        self.chooser_box.hide()
        head = self.kaart()
        self.card_row = Rij("videokaart", t("Videokaart", "Graphics card"), "")
        head.voeg(self.card_row)

        # Upscaling (bugos_upscaling): a row per kind this computer can use; the section hides when it is empty.
        self.upscaling_title = sectie(t("Opschalen", "Upscaling"), wrap=True)
        self.lay.addWidget(self.upscaling_title)
        self.upscaling_card = Groep()
        self.upscaling_card.lay.setContentsMargins(4, 4, 4, 4)
        self.lay.addWidget(self.upscaling_card)
        self.upscaling_switches: dict[str, object] = {}
        self.upscaling_rows: dict[str, Rij] = {}
        texts = {"fsr4": (t("FSR 4-upgrade", "FSR 4 upgrade"),
                          t("Gebruik FSR 4 in games met FSR 3.1. Downloadt de eerste keer het FSR 4-bestand van AMD.",
                            "Use FSR 4 in games with FSR 3.1. Downloads AMD's FSR 4 file the first time.")),
                 "dlss": (t("DLSS-upgrade", "DLSS upgrade"),
                          t("Gebruik de nieuwste DLSS in games met DLSS. Downloadt die de eerste keer van Nvidia.",
                            "Use the latest DLSS in games that have DLSS. Downloads it from Nvidia the first time."))}
        for kind in up.KINDS:
            switch = schuifje(False, lambda on, k=kind: self.set_upscaling(k, on))
            row = Rij("spel", texts[kind][0], texts[kind][1], switch)
            self.upscaling_card.voeg(row)
            self.upscaling_switches[kind], self.upscaling_rows[kind] = switch, row

        # Performance tuning (bugos_gpu): only the rows the card has.
        # A card the driver cannot tune (Intel, nouveau): the whole section is hidden, why goes to the journal.
        self.tuning_title = sectie(t("Prestaties afstellen", "Performance tuning"), wrap=True)
        self.lay.addWidget(self.tuning_title)
        g = Groep()
        g.lay.setContentsMargins(4, 4, 4, 4)
        self.lay.addWidget(g)
        self.tuning_card = g
        self.unused_line = label("", "klein")   # the kept tuning is not in use, or only a part of it
        self.unused_line.setContentsMargins(14, 10, 12, 6)   # as the lines of bugos_settings_dependencies
        g.voeg(self.unused_line)
        # Shown as a percentage of the card's default power, like the power target in other GPU tools; the watts
        # (what the driver takes) go in the row's description.
        self.power = ValueSlider("W", fmt=self.power_percent)
        self.power.changed.connect(lambda _v: (self.show_power_watts(), self.edited()))
        self.power_row = Rij("aan", t("Vermogenslimiet", "Power limit"), "", self.power)
        g.voeg(self.power_row)
        self.fan_mode = Keuzes([("auto", t("Automatisch", "Automatic")), ("custom", t("Eigen curve", "Custom curve"))])
        self.fan_mode.gekozen.connect(self.set_fan_mode)
        self.fan_row = Rij("verversen", t("Ventilator", "Fan"), "", self.fan_mode)
        g.voeg(self.fan_row)
        self.curve_box = QWidget()
        box = QVBoxLayout(self.curve_box)
        box.setContentsMargins(px(14), px(4), px(14), px(10))
        box.setSpacing(px(6))
        self.curve = CurveEditor()
        self.curve.changed.connect(self.edited)
        box.addWidget(self.curve)
        self.fan_now = label("", "klein")
        box.addWidget(self.fan_now)
        g.voeg(self.curve_box)
        self.zero_rpm = schuifje(False, lambda _on: self.edited())
        self.zero_rpm_row = Rij("verversen", t("Nul toeren", "Zero RPM"),
                                t("De ventilatoren staan stil als de kaart koel is.",
                                  "Fans stop while the card is cool."), self.zero_rpm)
        g.voeg(self.zero_rpm_row)
        self.advanced_row = Rij("code", t("Geavanceerd", "Advanced"), "", klikbaar=True, pijl=True)
        self.advanced_row.setProperty("uitklapbaar", True)   # an expander: a screen reader hears expanded/collapsed
        self.advanced_row.geklikt.connect(self.toggle_advanced)
        g.voeg(self.advanced_row)
        self.advanced_open = False
        self.clock = ValueSlider("MHz", 5)
        self.clock.changed.connect(lambda _v: self.edited())
        self.clock_row = Rij("grafiek", t("Kloksnelheid-offset GPU", "GPU clock offset"), "", self.clock)
        g.voeg(self.clock_row)
        self.voltage = ValueSlider("mV", 5)
        self.voltage.changed.connect(lambda _v: self.edited())
        self.voltage_row = Rij("batterij", t("Spanningsoffset", "Voltage offset"), "", self.voltage)
        g.voeg(self.voltage_row)
        self.mclk = ValueSlider("MHz", 1)
        self.mclk.changed.connect(lambda _v: self.edited())
        self.mclk_row = Rij("videokaart", t("Max. geheugenklok", "Max memory clock"), "", self.mclk)
        g.voeg(self.mclk_row)
        self.unlock_button = Knop(t("Aanzetten…", "Turn on…"), "gewoon", "lijn:aan")
        self.unlock_button.clicked.connect(self.ask_unlock)
        self.unlock_row = Rij("slot", t("Geavanceerd afstellen", "Advanced tuning"),
                              t("Ontgrendelt de ventilatorcurve, kloksnelheid en spanning. Opnieuw opstarten nodig.",
                                "Unlocks the fan curve, clock and voltage. Restart required."), self.unlock_button)
        g.voeg(self.unlock_row)
        self.lock_button = Knop(t("Uitzetten…", "Turn off…"), "gewoon", "lijn:aan")
        self.lock_button.clicked.connect(self.ask_lock)
        self.lock_row = Rij("slot", t("Geavanceerd afstellen", "Advanced tuning"), "", self.lock_button)
        g.voeg(self.lock_row)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self.reset_button = Knop(t("Standaard", "Reset"), "gewoon", "lijn:ongedaan")
        self.reset_button.clicked.connect(self.ask_reset)
        self.apply_button = Knop(t("Toepassen", "Apply"), "hoofd", "lijn:vink")
        self.apply_button.clicked.connect(self.apply)
        buttons.addWidget(self.reset_button)
        buttons.addWidget(self.apply_button)
        self.buttons = QWidget()
        self.buttons.setLayout(buttons)
        buttons.setContentsMargins(0, 0, 0, 0)
        self.lay.addWidget(self.buttons)

        # Settings that affect each other (bugos_settings_dependencies): Zero RPM over the curve, the power limit over
        # a raised clock, Advanced tuning that is off over what was kept for it.
        self.deps = deps.Notes(self)
        self.deps.attach("gpu-tuning-advanced", layout=g.lay, index=0)
        self.deps.attach("gpu-fan-curve-zero-rpm", self.fan_row)
        self.deps.attach("gpu-clock-power-limit", self.clock_row)

        self.live = QTimer(self)
        self.live.setInterval(2000)
        self.live.timeout.connect(self.show_fan_now)
        # What this card has is known after ververs(); until then no sliders that go away again (B135).
        for w in (self.upscaling_title, self.upscaling_card, self.unused_line, self.curve_box, self.clock_row,
                  self.voltage_row, self.mclk_row, self.lock_row, self.unlock_row, self.tuning_title, self.tuning_card,
                  self.buttons):
            w.hide()

    # ------------------------------------------------------------------------------------------- loading ---

    def ververs(self) -> None:
        if self.loading:
            return
        self.loading = True
        helper, probed = list(self.HELPER), set(self.probed)
        op_achtergrond(self, lambda: self.load(helper, probed), self.show_cards)

    @staticmethod
    def load(helper: list[str] | None = None, probed: set[str] | None = None) -> dict:
        if bi.VOORBEELD:
            on, asked = bool(bi._VB.get("gpu_overdrive", False)), bi._VB.get("gpu_overdrive_requested")
            state = {"cards": dict(bi._VB.get("gpu_tuned", {})), "overdrive_requested": asked}
            overdrive = {"on": on, "asked": None if asked == on else asked}
            notice, without_tuning = bool(bi._VB.get("gpu_reset_notice", False)), False
        else:
            state, notice, without_tuning = gpu.read_state(), gpu.reset_notice(), gpu.started_without_tuning()
            overdrive = {"on": gpu.overdrive_on(), "asked": gpu.overdrive_asked(state)}
        found = gpu.cards(wake=True)
        probing = []
        # An Nvidia card's limits come from NVML through LACT, whose socket is root-only: the helper reads them once
        # per driver (polkit org.bugos.gpu.probe: no password for the active session), then nvml.json has them.
        for card in found:
            if card.needs_probe and helper and card.slot not in (probed or set()):
                probing.append(card.slot)
                try:
                    subprocess.run([*helper, "probe", card.slot], capture_output=True, text=True, timeout=60,
                                   check=False)
                except (OSError, subprocess.SubprocessError):
                    pass
        if probing:
            found = gpu.cards(wake=True)
        return {"cards": found, "state": state, "overdrive": overdrive, "notice": notice,
                "without_tuning": without_tuning, "offers": up.offers(),
                "upscaling": {k: up.status(k) for k in up.KINDS}, "probed": probing}

    def show_cards(self, data) -> None:
        self.loading = False
        data = data or {"cards": [], "state": {"cards": {}}, "overdrive": {"on": False, "asked": None},
                        "notice": False, "offers": [], "upscaling": {}}
        self.probed.update(data.get("probed", []))
        # A card that sleeps and does not wake up can still do what it could: it keeps the values it had here.
        known = {(c.slot, c.pci_id()): c for c in self.cards if not c.asleep}
        self.cards = [known.get((c.slot, c.pci_id()), c) if c.asleep else c for c in data["cards"]]
        self.state, self.overdrive = data["state"], data["overdrive"]
        self.without_tuning = bool(data.get("without_tuning"))
        slot = self.card.slot if self.card and any(c.slot == self.card.slot for c in self.cards) \
            else gpu.default_slot(self.cards)
        self.build_chooser(slot)
        self.show_upscaling(data["offers"], data["upscaling"])
        self.notice = bool(data["notice"])
        self.show_card(slot)
        if self.notice:
            self.melding.toon(t("Instellingen van de videokaart teruggezet. De computer is niet goed afgesloten.",
                                "Graphics card settings reset. The computer did not shut down properly."),
                              "let_op", seconden=0)

    def build_chooser(self, slot: str) -> None:
        lay = self.chooser_box.layout()
        if self.chooser is not None:
            lay.removeWidget(self.chooser)
            self.chooser.deleteLater()
            self.chooser = None
        self.chooser_box.setVisible(len(self.cards) > 1)
        if len(self.cards) > 1:
            self.chooser = Keuzes([(c.slot, c.full_name) for c in self.cards])
            self.chooser.zet(slot)
            self.chooser.gekozen.connect(self.show_card)
            lay.addWidget(self.chooser)

    def show_upscaling(self, offers: list[str], status: dict) -> None:
        for kind in up.KINDS:
            self.upscaling_rows[kind].setVisible(kind in offers)
            self.upscaling_switches[kind].zet_stil(bool(status.get(kind)))
        self.upscaling_title.setVisible(bool(offers))
        self.upscaling_card.setVisible(bool(offers))

    def show_card(self, slot: str) -> None:
        card = next((c for c in self.cards if c.slot == slot), None)
        self.card = card
        if card is None:
            self.card_row.zet_titel(t("Geen videokaart gevonden", "No graphics card found"))
            self.card_row.zet_uitleg("")
        else:
            self.card_row.zet_titel(card.full_name)
            detail = [card.driver or t("geen stuurprogramma", "no driver")]   # 'amdgpu', 'nvidia', 'nouveau'…
            if card.memory:
                detail.append(f"{round(card.memory / 1024 ** 3)} GB")
            self.card_row.zet_uitleg(" · ".join(detail))
        supported = bool(card and card.supported)
        kept = gpu.kept(self.state, card) if supported else {}
        self.saved = gpu.in_use(card, kept, self.without_tuning) if supported else {}
        unused = sorted(kept.keys() - self.saved.keys())
        if unused and unused != self.unused:
            gpu.log(f"{slot}: kept, but the card does not have it: {', '.join(unused)}"
                    + (f" (started with {gpu.ESCAPE_KARG})" if self.without_tuning else ""), warning=True)
        self.unused = unused
        offered = supported and (card.tunable or bool(self.advanced_tuning()))
        self.tuning_title.setVisible(offered)
        self.tuning_card.setVisible(offered)
        self.buttons.setVisible(offered)
        if not offered:
            if card is not None:
                log_hidden(f"Graphics card > Performance tuning ({card.slot})", "the card reports nothing to tune"
                           if supported else f"driver {card.driver or 'none'} has no tuning interface")
            for row in (self.unused_line, self.power_row, self.fan_row, self.curve_box, self.zero_rpm_row,
                        self.advanced_row, self.clock_row, self.voltage_row, self.mclk_row, self.unlock_row,
                        self.lock_row):
                row.hide()
            self.live.stop()
            return
        saved = self.saved      # everything else shows what the card has (Nvidia's driver does not say: its default)
        # Power limit
        self.power_row.setVisible(card.power is not None)
        if card.power:
            self.power.set_range(card.power.minimum, card.power.maximum)
            self.power.zet(saved.get("power_cap") or (card.power.default if card.is_nvidia else card.power.current))
            self.show_power_watts()
        # Fan
        self.fan_row.setVisible(bool(card.fan))
        if card.fan:
            curve = saved.get("fan_curve") or gpu.default_curve(card)
            info = card.fan_curve
            axis = t("Hotspot", "Hotspot") if info and info.sensor == "junction" else t("Temperatuur", "Temperature")
            # Nvidia: the GPU core temperature (what LACT's curve follows), labelled Temperature too
            self.curve.set_curve(curve, info.temp_range if info else (20, 100), info.speed_range if info else (0, 100),
                                 axis)
            self.fan_mode.zet("custom" if saved.get("fan_curve") else "auto")
        self.zero_rpm_row.setVisible(card.zero_rpm is not None)
        self.zero_rpm.zet_stil(bool(saved.get("zero_rpm", card.zero_rpm)))
        # Advanced: clocks and voltage with overdrive, else the unlock row. Nvidia: the two clock offsets, no unlock.
        limits, od = gpu.ranges(card), card.od or gpu.OdTable()
        self.clock.set_step(5)
        self.mclk.set_step(10 if card.is_nvidia else 1)
        if "clock_offset" in limits:
            self.clock_row.zet_titel(t("Kloksnelheid-offset GPU", "GPU clock offset"))
            self.clock.set_range(*limits["clock_offset"])
            self.clock.zet(saved.get("clock_offset") or od.sclk_offset or 0)
        elif "max_core_clock" in limits:
            self.clock_row.zet_titel(t("Max. kloksnelheid GPU", "Max GPU clock"))
            self.clock.set_range(*limits["max_core_clock"])
            self.clock.zet(saved.get("max_core_clock") or (od.sclk[1] if od.sclk else limits["max_core_clock"][1]))
        if "voltage_offset" in limits:
            self.voltage.set_range(*limits["voltage_offset"])
            self.voltage.zet(saved.get("voltage_offset") or od.voltage_offset or 0)
        if "mem_clock_offset" in limits:
            self.mclk_row.zet_titel(t("Geheugenklok-offset", "Memory clock offset"))
            self.mclk.set_range(*limits["mem_clock_offset"])
            self.mclk.zet(saved.get("mem_clock_offset") or 0)
        if "max_memory_clock" in limits:
            self.mclk_row.zet_titel(t("Max. geheugenklok", "Max memory clock"))
            self.mclk.set_range(*limits["max_memory_clock"])
            self.mclk.zet(saved.get("max_memory_clock") or (od.mclk[1] if od.mclk else limits["max_memory_clock"][1]))
        self.limits = limits
        self.show_advanced()
        self.set_fan_mode(self.fan_mode_value(), edit=False)
        self.shown = self.control_values()
        self.show_unused()
        self.edited()

    def tuning_unused(self) -> str:
        """How much of the kept tuning the card does not have now: 'all', 'part' or ''."""
        return ("part" if self.saved else "all") if self.unused else ""

    def advanced_off(self) -> bool:
        """Is that because Advanced tuning is off (again)? Then some of it has no control here."""
        return bool(self.card and self.card.needs_overdrive and not self.without_tuning
                    and any(k not in self.shown for k in self.unused))

    def show_unused(self) -> None:
        """One line when the card does not have the tuning that was kept. bugos_settings_dependencies says it when Advanced
        tuning is off."""
        if self.without_tuning:
            text = t("Je afstelling is niet in gebruik: gestart met {karg}.",
                     "Your tuning is not in use: started with {karg}.").format(karg=gpu.ESCAPE_KARG)
        elif self.tuning_unused() == "all":
            text = t("Je afstelling is niet in gebruik.", "Your tuning is not in use.")
        else:
            text = t("Een deel van je afstelling is niet in gebruik.", "Part of your tuning is not in use.")
        self.unused_line.setText(text)
        self.unused_line.setVisible(bool(self.unused) and not self.advanced_off())

    def fan_mode_value(self) -> str:
        chosen = [k for k, b in self.fan_mode.knoppen.items() if b.isChecked()]
        return chosen[0] if chosen else "auto"

    def advanced_tuning(self) -> str:
        """What the Advanced tuning row says: 'off', 'on', 'turns-on', 'turns-off' (the last two after a restart), or ''
        when it is not there: on Nvidia, and on graphics inside the processor, where it unlocks nothing."""
        card = self.card
        if card is None or not card.supported or card.is_nvidia:
            return ""
        on, asked = self.overdrive["on"], self.overdrive["asked"]
        word = ("turns-on" if asked else "turns-off") if asked is not None else "on" if on else "off"
        if card.integrated:
            # Only as the way back, when BugOS turned it on before and no other card uses it.
            used = any(c.supported and not c.is_nvidia and not c.integrated for c in self.cards)
            if used or word == "off" or (word == "on" and self.state.get("overdrive_requested") is not True):
                log_hidden(f"Graphics card > Advanced tuning ({card.slot})", "graphics inside the processor")
                return ""
        return word

    def show_advanced(self) -> None:
        nvidia = bool(self.card and self.card.is_nvidia)
        unlock = self.advanced_tuning()
        behind = self.limits.keys() - {"power_cap"}
        self.advanced_row.setVisible(bool(behind or unlock))
        if nvidia:   # offsets need no unlock: Advanced holds them only, and hides when NVML offers none
            what = t("GPU- en geheugenklok", "GPU and memory clock")
        elif behind == {"max_core_clock"} and not unlock:
            what = t("Max. kloksnelheid GPU", "Max GPU clock")
        else:
            what = t("Kloksnelheid en spanning", "Clock and voltage")
        self.advanced_row.zet_uitleg("" if self.advanced_open else what)
        show = self.advanced_open and self.advanced_row.isVisibleTo(self)
        self.advanced_row.setProperty("uitgeklapt", show)
        if self.advanced_row.pijl is not None:   # down while open, right while closed, like every expander here
            zet_label_icoon(self.advanced_row.pijl, lijn_icoon("onder" if show else "rechts", "tekst3", 16,
                                                               gekozen=None), 16)
        self.clock_row.setVisible(show and ("clock_offset" in self.limits or "max_core_clock" in self.limits))
        self.voltage_row.setVisible(show and "voltage_offset" in self.limits)
        self.mclk_row.setVisible(show and ("max_memory_clock" in self.limits or "mem_clock_offset" in self.limits))
        self.unlock_row.setVisible(show and unlock == "off")
        self.lock_row.setVisible(show and unlock not in ("", "off"))
        if unlock == "turns-off":
            self.lock_row.zet_uitleg(t("Gaat uit na opnieuw opstarten.", "Turns off after a restart."))
        elif unlock == "turns-on":
            self.lock_row.zet_uitleg(t("Gaat aan na opnieuw opstarten.", "Turns on after a restart."))
        else:
            self.lock_row.zet_uitleg(t("Aan.", "On."))
        self.lock_button.setVisible(unlock != "turns-off")

    def toggle_advanced(self) -> None:
        self.advanced_open = not self.advanced_open
        self.show_advanced()

    def set_fan_mode(self, mode, edit: bool = True) -> None:
        custom = mode == "custom" and self.card is not None and bool(self.card.fan)
        self.curve_box.setVisible(custom)
        if custom:
            self.show_fan_now()
            self.live.start()
        else:
            self.live.stop()
        if edit:
            self.edited()

    def show_fan_now(self) -> None:
        nvidia = bool(self.card and self.card.is_nvidia)   # nvidia-smi: temperature and fan %, no RPM
        if self.card is None or bi.VOORBEELD:
            temp, speed = ((54, 35) if nvidia else (54, 1200)) if self.card is not None else (None, None)
        elif nvidia:
            # nvidia-smi takes from tens of ms up to a second: never on the GUI thread, and one at a time.
            if getattr(self, "fan_now_busy", False):
                return
            self.fan_now_busy = True
            card = self.card
            op_achtergrond(self, lambda: gpu.nvidia_now(card), lambda r, c=card: self.fan_now_read(c, r))
            return
        else:
            temp, speed = gpu.fan_now(self.card)   # sysfs: instant
        self.set_fan_now(temp, speed, nvidia)

    def fan_now_read(self, card, result) -> None:
        self.fan_now_busy = False
        if card is not self.card or not self.live.isActive():
            return
        temp, speed = result if result else (None, None)
        self.set_fan_now(temp, speed, True)

    def set_fan_now(self, temp, speed, nvidia: bool) -> None:
        parts = []
        if temp is not None:
            parts.append(f"{temp} °C")
        if speed is not None:
            parts.append(f"{speed} %" if nvidia else f"{_num(speed)} RPM")
        self.fan_now.setText(t("Nu: {v}", "Now: {v}").format(v=" · ".join(parts)) if parts else "")
        self.fan_now.setVisible(bool(parts))

    def hideEvent(self, e) -> None:  # noqa: N802
        self.live.stop()
        super().hideEvent(e)

    # ------------------------------------------------------------------------------------------- values ---

    def control_values(self) -> dict:
        """What every control of this card says now (fan_curve: None with Automatic)."""
        card = self.card
        if card is None or not card.supported:
            return {}
        values: dict = {}
        if card.power:
            values["power_cap"] = self.power.value()
        if card.fan:
            values["fan_curve"] = [list(p) for p in self.curve.points] if self.fan_mode_value() == "custom" else None
        if card.zero_rpm is not None:
            values["zero_rpm"] = self.zero_rpm.isChecked()
        for key, slider in (("clock_offset", self.clock), ("max_core_clock", self.clock),
                            ("voltage_offset", self.voltage), ("mem_clock_offset", self.mclk),
                            ("max_memory_clock", self.mclk)):
            if key in self.limits:
                values[key] = slider.value()
        return values

    def changed(self) -> dict:
        """The controls that somebody changed since the card was shown."""
        return {k: v for k, v in self.control_values().items() if v != self.shown.get(k)}

    def current_values(self) -> dict:
        """What Apply sends: the kept values that the card has, with only what was changed here on top. A control that
        nobody touched adds nothing, whatever it shows. The driver's own value is left out."""
        values = {k: v for k, v in self.saved.items() if k in self.shown or self.card.asleep}
        for key, value in self.changed().items():
            own = self.card.power.default if key == "power_cap" else 0 if key.endswith("_offset") else None
            values[key] = None if value == own else value
        return gpu.clean(values)

    def power_percent(self, watts: int) -> str:
        """The power limit as a percentage of the card's default (200 W of 200 W -> '100%')."""
        default = self.card.power.default if self.card and self.card.power else 0
        return "{p}%".format(p=round(watts * 100 / default)) if default else "{w} W".format(w=watts)

    def show_power_watts(self) -> None:
        if self.card and self.card.power:
            self.power_row.zet_uitleg(t("{w} W, standaard {d} W", "{w} W, default {d} W").format(
                w=self.power.value(), d=self.card.power.default))

    def edited(self) -> None:
        busy = self.proc is not None
        self.apply_button.setEnabled(not busy and bool(self.changed()))
        # Reset also clears the notice, and kept values that are not in use.
        self.reset_button.setEnabled(not busy and bool(self.saved or self.unused or self.notice))
        self.deps.update(**self.dependency_facts())

    def dependency_facts(self) -> dict:
        """What the controls say now, for the lines about settings that affect each other."""
        card = self.card
        if card is None or not card.supported:
            return {"fan_custom": False, "zero_rpm": False, "zero_rpm_stop": None, "clock_raised": False,
                    "power_below_default": False, "power_percent": None, "tuning_unused": "", "advanced_off": False}
        limits = getattr(self, "limits", {})
        clock = self.clock.value()
        if "clock_offset" in limits:
            raised = clock > 0
        elif "max_core_clock" in limits:
            raised = clock > (gpu.own_clock(self.state, card) or self.shown.get("max_core_clock", clock))
        else:
            raised = False
        power = self.power.value()
        return {"fan_custom": bool(card.fan) and self.fan_mode_value() == "custom",
                "zero_rpm": card.zero_rpm is not None and self.zero_rpm.isChecked(),
                "zero_rpm_stop": card.zero_rpm_stop,
                "clock_raised": raised,
                "power_below_default": bool(card.power) and power < card.power.default,
                "power_percent": self.power_percent(power) if card.power else None,
                "tuning_unused": self.tuning_unused(), "advanced_off": self.advanced_off()}

    # --------------------------------------------------------------------------------------------- apply ---

    def apply(self) -> None:
        if self.card is None or self.proc is not None:
            return
        values = self.current_values()
        if bi.VOORBEELD:
            if run_dialog(KeepDialog(self.window())) == QDialog.DialogCode.Accepted:
                tuned = dict(bi._VB.get("gpu_tuned", {}))
                tuned[self.card.slot] = values
                bi._VB["gpu_tuned"] = {k: v for k, v in tuned.items() if v}
                bi._VB["gpu_reset_notice"] = False
                self.melding.hide()
            else:
                self.melding.toon(t("Teruggezet.", "Reverted."), "let_op")
            self.ververs()
            return
        self.result = ""
        self.proc = QProcess(self)
        self.proc.setProgram(self.HELPER[0])
        self.proc.setArguments([*self.HELPER[1:], "apply", self.card.slot])
        self.proc.readyReadStandardOutput.connect(self._helper_output)
        self.proc.finished.connect(self._helper_done)
        self.apply_button.setEnabled(False)
        self.reset_button.setEnabled(False)
        self.proc.start()
        self.proc.write((json.dumps(values) + "\n").encode())

    def _helper_output(self) -> None:
        proc = self.proc
        if proc is None:
            return
        while proc.canReadLine():
            word = bytes(proc.readLine()).decode(errors="replace").strip()
            if word == "PENDING":
                self.ask_keep(proc)
            elif word in ("KEPT", "REVERTED"):
                self.result = word

    def ask_keep(self, proc: QProcess) -> None:
        """'Keep these settings?' without a nested event loop: the answer goes to the helper when the dialog closes,
        and only while that helper still runs (it reverts on its own after 15 s)."""
        dialog = KeepDialog(self.window())
        self.keep_dialog = dialog

        def answered(result: int) -> None:
            if self.keep_dialog is dialog:
                self.keep_dialog = None
            dialog.deleteLater()
            if self.proc is proc and proc.state() != QProcess.ProcessState.NotRunning:
                proc.write(b"keep\n" if result == QDialog.DialogCode.Accepted else b"revert\n")

        dialog.finished.connect(answered)
        dialog.open()

    def _helper_done(self, code: int, _status=None) -> None:
        proc, self.proc = self.proc, None
        dialog, self.keep_dialog = self.keep_dialog, None
        if dialog is not None:   # the helper already decided (no answer in time): the question is over
            dialog.timer.stop()
            dialog.reject()
        if proc is not None:
            self._helper_output_from(proc)
            proc.deleteLater()
        if self.result == "KEPT":
            self.melding.hide()
        elif self.result == "REVERTED":
            self.melding.toon(t("Teruggezet.", "Reverted."), "let_op")
        elif code not in (126, 127):   # 126/127: the password was not given
            self.melding.toon(t("Kon de instellingen niet toepassen.", "Couldn't apply the settings."), "fout")
        self.ververs()

    def _helper_output_from(self, proc: QProcess) -> None:
        for line in bytes(proc.readAllStandardOutput()).decode(errors="replace").splitlines():
            if line.strip() in ("KEPT", "REVERTED"):
                self.result = line.strip()

    # --------------------------------------------------------------------------------- reset, unlock ---

    def run_helper(self, *args: str) -> int:
        """A short helper run (reset, unlock, lock), in the background."""
        try:
            return subprocess.run([*self.HELPER, *args], capture_output=True, text=True, timeout=900,
                                  check=False).returncode
        except (OSError, subprocess.SubprocessError):
            return 1

    def ask_reset(self) -> None:
        if self.card is None or not vraag_ja(self.window(), t("Instellingen van de videokaart terugzetten?",
                                                              "Reset graphics card settings to default?"), "",
                                             t("Terugzetten", "Reset"), enter_is_nee=True):
            return
        if bi.VOORBEELD:
            bi._VB.setdefault("gpu_tuned", {}).pop(self.card.slot, None)
            bi._VB["gpu_reset_notice"] = False
            self.melding.hide()
            self.ververs()
            return
        slot = self.card.slot
        self.reset_button.setEnabled(False)
        op_achtergrond(self, lambda: self.run_helper("reset", slot), self.after_reset)

    def after_reset(self, code) -> None:
        from bugos_settings_systeem import herstart
        if code == 4:   # Nvidia, and LACT did not do it: the card has its values until a restart
            self.melding.toon(t("De videokaart wordt teruggezet na opnieuw opstarten.",
                                "The graphics card resets after a restart."), "let_op",
                              t("Nu opnieuw opstarten", "Restart now"), herstart, seconden=0)
        elif code not in (0, 126, 127):
            self.melding.toon(t("Kon de instellingen niet terugzetten.", "Couldn't reset the settings."), "fout")
        elif code == 0:
            self.melding.hide()
        self.ververs()

    def ask_unlock(self) -> None:
        if not vraag_ja(self.window(), t("Geavanceerd afstellen aanzetten?", "Turn on advanced tuning?"),
                        t("Kloksnelheid en spanning wijzigen kan de computer instabiel maken. BugOS zet ze terug als "
                          "de computer niet goed afsluit.",
                          "Changing clocks and voltage can make the computer unstable. BugOS resets them if the "
                          "computer does not shut down properly."),
                        t("Aanzetten, later opnieuw opstarten", "Turn on and restart later"), enter_is_nee=True):
            return
        self.run_overdrive("unlock")

    def ask_lock(self) -> None:
        if not vraag_ja(self.window(), t("Geavanceerd afstellen uitzetten?", "Turn off advanced tuning?"), "",
                        t("Uitzetten", "Turn off"), enter_is_nee=True):
            return
        self.run_overdrive("lock")

    def run_overdrive(self, what: str) -> None:
        if bi.VOORBEELD:
            bi._VB["gpu_overdrive_requested"] = what == "unlock"
            self.after_overdrive(what, 0)
            return
        op_achtergrond(self, lambda: self.run_helper(what), lambda code: self.after_overdrive(what, code))

    def after_overdrive(self, what: str, code) -> None:
        from bugos_settings_systeem import herstart
        if code == 0:
            self.melding.toon(t("Geavanceerd afstellen gaat aan na opnieuw opstarten.",
                                "Advanced tuning turns on after a restart.") if what == "unlock" else
                              t("Geavanceerd afstellen gaat uit na opnieuw opstarten.",
                                "Advanced tuning turns off after a restart."), "goed",
                              t("Nu opnieuw opstarten", "Restart now"), herstart, seconden=0)
        elif code not in (126, 127):
            self.melding.toon(t("Kon de instelling niet opslaan.", "Couldn't save the setting."), "fout")
        self.ververs()

    # ------------------------------------------------------------------------------------------ upscaling ---

    def set_upscaling(self, kind: str, on: bool) -> None:
        switch = self.upscaling_switches[kind]
        switch.setEnabled(False)
        op_achtergrond(self, lambda: (up.set_on(kind, on), steam.steam_installed(), steam.steam_running()),
                       lambda r: self.after_upscaling(kind, on, r))

    def after_upscaling(self, kind: str, on: bool, result) -> None:
        switch = self.upscaling_switches[kind]
        switch.setEnabled(True)
        if not result or not result[0]:
            switch.zet_stil(not on)
            self.melding.toon(t("Kon de instelling niet opslaan.", "Couldn't save the setting."), "fout")
            return
        _ok, installed, running = result
        name = self.upscaling_rows[kind].titel.text()
        now = (t("{name} staat aan.", "{name} is on.") if on else t("{name} staat uit.", "{name} is off.")).format(
            name=name)
        if running:
            self.melding.toon(now + " " + t("Start Steam opnieuw, dan geldt het meteen.",
                                            "Restart Steam and it applies at once."), "goed",
                              t("Steam opnieuw starten", "Restart Steam"), lambda: self.restart_steam(kind, on),
                              seconden=0)
        elif installed:
            self.melding.toon(now + " " + t("Het geldt na opnieuw inloggen, of meteen als je Steam hier start.",
                                            "It applies after you sign in again, or at once if you start Steam "
                                            "here."), "goed",
                              t("Steam starten", "Start Steam"), lambda: self.restart_steam(kind, on), seconden=0)
        else:
            self.melding.toon(now, "goed")

    def restart_steam(self, kind: str, on: bool) -> None:
        self.melding.toon(t("Steam wordt gestart…", "Starting Steam…"), seconden=0)
        op_achtergrond(self, lambda: up.restart_steam(kind, on), self.after_steam)

    def after_steam(self, result) -> None:
        if result == "started":
            self.melding.toon(t("Steam start.", "Steam is starting."), "goed")
        elif result == "still_running":
            self.melding.toon(t("Steam sloot niet. Sluit eerst je game.", "Steam didn't close. Close your game first."),
                              "let_op")
        else:
            self.melding.toon(t("Kon Steam niet starten.", "Couldn't start Steam."), "fout")
