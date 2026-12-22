"""Settings > Power: Battery health, Charge limit and the sleep line, with their Details dialogs.

EnergiePagina (bugos_settings_scherm) builds the page and calls PowerRows: read() runs with the page's other reads,
PowerRows.show() fills the rows. The backend is bugos_power (sysfs, UPower) and bugos_sleep (the sleep history the
system-sleep hook writes). The page shows state and actions; the numbers are one click away under Details, the
diagnostics in the journal (journalctl -t bugos-power, journalctl -t bugos-sleep).

Laptop: the rows sit in the Battery card. Desktop (no system battery): no battery rows; the sleep line sits in the
"Screen off and sleep" card.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

import bugos_config as bi
import bugos_power as power
import bugos_sleep as sleep
from bugos_base import TAAL
from bugos_settings_onderdelen import beta_row, log_hidden, op_achtergrond, schuifje, run_dialog
from bugos_ui import Groep, Knop, Rij, label, px, schermmaat, t
from PySide6.QtCore import QDateTime, QLocale, Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

VOORBEELD = bi.VOORBEELD
# Preview (BUGOS_INSTELLINGEN_VOORBEELD=1): a laptop whose battery supports a charge limit. Battery health and the
# sleep history are read for real (BUGOS_SYS, BUGOS_STATE_DIR), so tests and screenshots set those.
PREVIEW = {"charge": power.ChargeLimit(True, False, 75, 80, [power.upower_path("BAT0")])}


@dataclass
class PowerData:
    health: power.Health | None = None
    charge: power.ChargeLimit | None = None
    history: list[dict] = field(default_factory=list)
    state: str | None = None       # s2idle or deep (/sys/power/mem_sleep)


def read() -> PowerData:
    """Everything the rows show (runs in the background with the page's other reads)."""
    if VOORBEELD:
        charge = copy.deepcopy(PREVIEW["charge"])
    else:
        charge = power.charge_limit()
    return PowerData(power.battery_health(), charge, sleep.read_history(), sleep.mem_sleep())


def health_text(h: power.Health) -> str:
    return t("Normaal", "Normal") if h.state == "normal" else t("Onderhoud aanbevolen", "Service recommended")


def charge_text(c: power.ChargeLimit) -> str:
    """The row's line. Only for a battery that supports a charge limit: otherwise the row is hidden. Some laptops choose the
    limit in their firmware (charge_types); UPower then knows no percentage and says 0."""
    if not 1 <= c.end <= 100:
        return t("Beperkt het opladen om de batterij te sparen", "Limits charging to protect the battery")
    return t("Opladen beperken tot {n}%", "Limit charging to {n}%").format(n=c.end)


def sleep_problem_text(kind: str, last: bool, battery: bool) -> str:
    """The one line on the page when one of the last three sleeps went wrong."""
    if kind == "failed":
        return t("Slaapstand werkte de vorige keer niet.", "Sleep didn't work last time.") if last else \
            t("Slaapstand werkte onlangs niet.", "Sleep didn't work recently.")
    if kind == "drain" or battery:
        return t("Batterij liep leeg tijdens slaapstand.", "Battery drained during sleep.")
    return t("Slaapstand bereikte geen laag verbruik.", "Sleep didn't reach low power.")


def result_text(result: str) -> str:
    return {"ok": t("Normaal", "Normal"), "failed": t("Mislukt", "Failed"),
            "shallow": t("Geen laag verbruik", "No low power"),
            "drain": t("Batterij liep leeg", "Battery drained")}.get(result, result)


def state_name(state: str | None) -> str:
    if state == "s2idle":
        return t("Modern Standby (s2idle)", "Modern Standby (s2idle)")
    if state == "deep":
        return t("S3 (deep)", "S3 (deep)")
    return state or ""


def chemistry(tech: str) -> str:
    names = {"Li-ion": t("Lithium-ion", "Lithium-ion"), "Li-poly": t("Lithium-polymeer", "Lithium polymer"),
             "LiFe": t("Lithium-ijzerfosfaat", "Lithium iron phosphate"),
             "NiMH": t("Nikkel-metaalhydride", "Nickel-metal hydride")}
    return ", ".join(names.get(x.strip(), x.strip()) for x in tech.split(","))


def number(value: float, decimals: int = 1) -> str:
    text = f"{value:.{decimals}f}"
    return text.replace(".", ",") if TAAL == "nl" else text


def capacity(value: float, unit: str) -> str:
    return f"{number(value)} Wh" if unit == "Wh" else f"{number(value, 0)} mAh"


def when(epoch: int) -> str:
    return QLocale().toString(QDateTime.fromSecsSinceEpoch(int(epoch)), QLocale.FormatType.ShortFormat)


# ------------------------------------------------------------------------------------------------ dialogs ---

def _value(text: str) -> QWidget:
    lab = label(text, "klein", wrap=False)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lab


class ListDialog(QDialog):
    """A read-only list of values with a title and Close (Battery health, Sleep)."""

    def __init__(self, parent: QWidget, title: str):
        super().__init__(parent)
        self.setModal(True)   # shown with exec(); KWin draws its title bar
        self.setWindowTitle(title)
        self.setMinimumWidth(schermmaat((px(480), 0))[0][0])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(title, "kop2"))
        self.inside = QVBoxLayout()
        self.inside.setContentsMargins(0, 0, 0, 0)
        self.inside.setSpacing(12)
        inner = QWidget()
        inner.setLayout(self.inside)
        area = QScrollArea()
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(inner)
        self.area = area
        lay.addWidget(area, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close = Knop(t("Sluiten", "Close"), "hoofd")
        close.clicked.connect(self.accept)
        close.setDefault(True)
        buttons.addWidget(close)
        lay.addLayout(buttons)

    def group(self, heading: str = "") -> Groep:
        if heading:
            self.inside.addWidget(label(heading, "kop3", wrap=False))
        g = Groep()
        g.lay.setContentsMargins(4, 4, 4, 4)
        self.inside.addWidget(g)
        return g

    def done_building(self) -> None:
        self.inside.addStretch(1)
        self.inside.parentWidget().adjustSize()
        tall = min(px(460), schermmaat((0, 9999))[0][1] - px(220))
        self.area.setMinimumHeight(min(self.inside.parentWidget().sizeHint().height(), tall))


class HealthDialog(ListDialog):
    """Battery health > Details: the numbers behind 'Normal' or 'Service recommended'."""

    def __init__(self, parent: QWidget, h: power.Health):
        super().__init__(parent, t("Batterijconditie", "Battery health"))
        g = self.group()
        self.rows: dict[str, Rij] = {}

        def row(key: str, icon: str, title: str, value: str) -> None:
            if value:
                self.rows[key] = g.voeg(Rij(icon, title, "", _value(value), hoogte=48))

        row("max", "hart", t("Maximale capaciteit", "Maximum capacity"), f"{h.percent}%")
        if h.full is not None and h.design is not None:
            row("full", "batterij", t("Capaciteit bij volledig opladen", "Full charge capacity"),
                capacity(h.full, h.unit))
            row("design", "batterij", t("Ontwerpcapaciteit", "Design capacity"), capacity(h.design, h.unit))
        if h.cycles is not None:
            row("cycles", "herhaal", t("Aantal laadcycli", "Cycle count"), str(h.cycles))
        row("manufacturer", "info", t("Fabrikant", "Manufacturer"), h.manufacturer)
        row("model", "info", t("Model", "Model"), h.model)
        row("chemistry", "info", t("Chemie", "Chemistry"), chemistry(h.technology) if h.technology else "")
        self.done_building()


class SleepDialog(ListDialog):
    """The sleep line > Details: the sleep state and the last ten sleeps."""

    def __init__(self, parent: QWidget, state: str | None, history: list[dict]):
        super().__init__(parent, t("Slaapstand", "Sleep"))
        self.rows: list[Rij] = []
        if state:
            g = self.group()
            g.voeg(Rij("maan", t("Slaaptoestand", "Sleep state"), "", _value(state_name(state)), hoogte=48))
        g = self.group(t("Recent", "Recent"))
        for e in list(reversed(history))[:10]:
            sub = "" if e.get("result") == "failed" or not e.get("duration") else bi.duur_tekst(e["duration"])
            icon = "vink" if e.get("result") == "ok" else "uitroep"
            self.rows.append(g.voeg(Rij(icon, when(e.get("time") or 0), sub, _value(result_text(e.get("result", ""))),
                                        hoogte=48)))
        self.done_building()


# --------------------------------------------------------------------------------------------- the rows ---

class PowerRows:
    """The rows EnergiePagina adds: Battery health, Charge limit and (only when needed) the sleep line."""

    def __init__(self, page, battery_card: Groep, sleep_card: Groep):
        self.page = page
        self.data = PowerData()
        self.health_details = Knop(t("Details", "Details"), "gewoon")
        self.health_details.setAccessibleDescription(t("Batterijconditie", "Battery health"))
        self.health_details.clicked.connect(self.open_health)
        self.health = battery_card.voeg(beta_row(Rij("hart", t("Batterijconditie", "Battery health"), "",
                                                     self.health_details), "energie", "battery-health"))
        self.charge_switch = schuifje(False, self.set_charge)
        self.charge = battery_card.voeg(beta_row(Rij("kabel", t("Laadlimiet", "Charge limit"), "", self.charge_switch),
                                                 "energie", "charge-limit"))
        # The sleep line: in the Battery card on a laptop, in "Screen off and sleep" on a desktop.
        self.sleep_rows = []
        for card in (battery_card, sleep_card):
            details = Knop(t("Details", "Details"), "gewoon")
            details.setAccessibleDescription(t("Slaapstand", "Sleep"))
            details.clicked.connect(self.open_sleep)
            r = card.voeg(Rij("uitroep", "", "", details))
            r.details = details
            self.sleep_rows.append(r)
        for r in (self.health, self.charge, *self.sleep_rows):
            r.hide()

    # ---- state
    def state_text(self, bat, data: PowerData | None) -> str | None:
        """'plugged in, charge limit on' instead of 'plugged in, not charging' while the limit holds the charge."""
        if bat is not None and bat.aan_lader and data is not None and data.charge is not None \
                and data.charge.supported and data.charge.enabled:
            return t("aan de lader, laadlimiet aan", "plugged in, charge limit on")
        return None

    def show(self, bat, data: PowerData | None) -> None:
        if data is None:
            return
        self.data = data
        laptop = bat is not None
        self.health.setVisible(laptop and data.health is not None)
        if data.health is not None:
            self.health.zet_uitleg(health_text(data.health))
        # A battery without a charge threshold: no Charge limit row at all (not a greyed-out 'Not supported').
        supported = data.charge is not None and data.charge.supported
        self.charge.setVisible(laptop and supported)
        if supported:
            self.charge.zet_uitleg(charge_text(data.charge))
            self.charge_switch.zet_stil(data.charge.enabled)
            self.charge_switch.setEnabled(True)
        elif laptop:
            log_hidden("Power > Charge limit", "the battery reports no charge threshold support (UPower)"
                       if data.charge is not None else "the charge limit could not be read")
        if laptop and data.health is None:
            log_hidden("Power > Battery health", "no usable design and full capacity in sysfs")
        found = sleep.problem(data.history)
        here, other = (self.sleep_rows[0], self.sleep_rows[1]) if laptop else (self.sleep_rows[1], self.sleep_rows[0])
        other.hide()
        if found:
            kind, last, entry = found
            text = sleep_problem_text(kind, last, bool(entry.get("battery")))
            here.titel.setText(text)
            here.details.setAccessibleDescription(text)
        here.setVisible(found is not None)

    # ---- actions
    def set_charge(self, on: bool) -> None:
        limit = self.data.charge
        if limit is None:
            return

        def work() -> bool:
            if VOORBEELD:
                PREVIEW["charge"].enabled = on
                return True
            return power.set_charge_limit(limit, on)

        def done(ok) -> None:
            if not ok:
                self.page.melding.toon(t("De laadlimiet kon niet worden gewijzigd.", "Couldn't change the charge limit."),
                                       "fout")
            self.page.ververs()

        op_achtergrond(self.page, work, done)

    def open_health(self) -> None:
        if self.data.health is not None:
            self.dialog = HealthDialog(self.page, self.data.health)
            run_dialog(self.dialog)

    def open_sleep(self) -> None:
        self.dialog = SleepDialog(self.page, self.data.state, self.data.history)
        run_dialog(self.dialog)
