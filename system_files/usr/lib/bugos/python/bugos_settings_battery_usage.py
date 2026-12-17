"""Settings > Power > Battery usage: an estimate of which apps used the battery (bugos_battery_usage).

Like Windows' Battery usage: the last 24 hours or the last 7 days, each app with its share of the battery energy used
while the computer ran on battery. It is an estimate (CPU and GPU time weighted by the battery's measured drain), so
the page says "Estimated". Only on a computer with a system battery (BatteryUsagePage.shown); Beta until the owner
confirms it on a real laptop.
"""

from __future__ import annotations

import bugos_battery_usage as bu
from bugos_base import TAAL
from bugos_settings_onderdelen import Blad, Keuzes, op_achtergrond
from bugos_ui import Rij, label, leeg_groep, sectie, t
from PySide6.QtGui import QIcon

PERIODS = (24, 168)   # hours


def app_name_icon(app: str) -> tuple[str, str | QIcon]:
    """The name and icon you know an app by ('org.mozilla.firefox' -> 'Firefox'); System for the rest."""
    if app == bu.SYSTEM:
        return t("Systeem", "System"), "computer"
    try:
        import bugos_crash
        found = bugos_crash.find_desktop(app)
    except Exception:  # noqa: BLE001  a broken .desktop file must not break the page
        found = None
    if found is None:
        return app.rsplit(".", 1)[-1] or app, "apps"
    icon = QIcon.fromTheme(found.icon) if found.icon and "/" not in found.icon else QIcon(found.icon or "")
    return found.name, icon if not icon.isNull() else "apps"


def percent_text(p: float) -> str:
    return t("<1%", "<1%") if p < 1 else f"{round(p)}%"


def total_text(mwh: float) -> str:
    n = f"{mwh / 1000:.1f}"
    return t("Geschat, {n} Wh op de batterij", "Estimated, {n} Wh on battery").format(
        n=n.replace(".", ",") if TAAL == "nl" else n)


class BatteryUsagePage(Blad):
    sleutel, icoon = "battery-usage", "grafiek"
    titel_nl, titel_en = "Batterijgebruik", "Battery usage"
    uitleg_nl, uitleg_en = "Welke apps de batterij gebruikten, geschat.", "Which apps used the battery, estimated."
    zoekwoorden = ("batterijgebruik batterij accu gebruik per app verbruik leeg energie apps welke app trekt "
                   "battery usage battery use per app drain power consumption apps estimated")
    # Only on a laptop: on a desktop the page is not there and 'bugos-settings battery-usage' opens Power.
    instead = "energie"

    @staticmethod
    def shown() -> bool:
        return bu.has_battery()

    def bouw(self) -> None:
        self.hours = PERIODS[0]
        g = self.kaart()
        self.period = Keuzes([(24, t("Laatste 24 uur", "Last 24 hours")), (168, t("Laatste 7 dagen", "Last 7 days"))])
        self.period.zet(self.hours)
        self.period.gekozen.connect(self.set_period)
        g.voeg(Rij("klok", t("Periode", "Period"), "", self.period))
        self.apps_head = sectie(t("Geschat gebruik per app", "Estimated use per app"), wrap=True)
        self.lay.addWidget(self.apps_head)
        self.total = label("", "klein")
        self.lay.addWidget(self.total)
        self.apps = self.kaart()

    def set_period(self, hours: int) -> None:
        self.hours = hours
        self.ververs()

    def ververs(self) -> None:
        hours = self.hours
        op_achtergrond(self, lambda: bu.usage(hours), self.show_usage)

    def show_usage(self, result) -> None:
        rows, total = result if result else ([], 0.0)
        leeg_groep(self.apps)
        if not rows:
            # A state, not a setting: nothing on battery in this period (yet).
            self.total.hide()
            self.apps.voeg(Rij("batterij", t("Geen batterijgebruik in deze periode", "No battery use in this period"),
                               t("Werk zonder lader en het overzicht vult zich",
                                 "Use the computer without the charger and this fills up")))
            return
        self.total.setText(total_text(total))
        self.total.show()
        for u in rows:
            name, icon = app_name_icon(u.app)
            value = label(percent_text(u.percent), "kop3", wrap=False)
            row = Rij(icon, name, "", value)
            row.setObjectName("battery_usage_app")
            row.setProperty("app", u.app)
            self.apps.voeg(row)
