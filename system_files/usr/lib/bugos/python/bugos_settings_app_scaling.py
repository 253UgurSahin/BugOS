"""BugOS Settings: Display > Make everything bigger or smaller > Advanced scaling (rows on SchermPagina).

Like Windows 11 (Display > Scale > Advanced scaling, 'Fix scaling for apps'): an expander under the scale with
'Fix scaling for apps' (KWin's XwaylandClientsScale) and the text size of Windows programs (Wine LogPixels). The
backend is bugos_app_scaling; a row whose backend is missing is hidden and the reason goes to the journal. Per program
the High DPI override is in Apps > Installed apps > Advanced options (bugos_settings_apps).
"""

from __future__ import annotations

import bugos_app_scaling as scaling
import bugos_config as bi
from bugos_settings_onderdelen import Keuzes, beta_row, log_hidden, op_achtergrond, schuifje
from bugos_ui import Rij, lijn_icoon, t, zet_label_icoon

# What the preview (BUGOS_INSTELLINGEN_VOORBEELD) shows.
SAMPLE = {"fix": True, "wine_dpi": "auto", "kwin": True, "wine": True}


def dpi_label(choice) -> str:
    return t("Automatisch", "Automatic") if choice == "auto" else f"{choice}%"


class AppScaling:
    """The expander and its two rows, added to the Display page's picture card right under the scale."""

    def __init__(self, page, card):
        self.page = page
        self.open = False
        self.available = {"kwin": False, "wine": False}
        self.expander = Rij("code", t("Geavanceerd schalen", "Advanced scaling"), "", klikbaar=True, pijl=True)
        self.expander.setProperty("uitklapbaar", True)   # a screen reader hears expanded/collapsed
        self.expander.setProperty("uitgeklapt", False)
        self.expander.geklikt.connect(self.toggle)
        card.voeg(self.expander)
        self.fix = schuifje(True, self.set_fix)
        self.fix_row = beta_row(Rij("apps", t("Schaal van apps herstellen", "Fix scaling for apps"),
                                    t("Scherp in oudere apps; zet uit als een app te klein is",
                                      "Sharp in older apps; turn off if an app is too small"), self.fix),
                                "scherm", "fix-scaling-for-apps")
        card.voeg(self.fix_row)
        self.wine = Keuzes([(c, dpi_label(c)) for c in scaling.DPI_CHOICES])
        for knop in self.wine.knoppen.values():
            knop.setAccessibleDescription(t("Windows-programma's", "Windows programs"))
        self.wine.gekozen.connect(self.set_wine)
        self.wine_row = beta_row(Rij("computer", t("Windows-programma's", "Windows programs"),
                                     t("Tekstgrootte", "Text size"), self.wine), "scherm", "windows-programs")
        card.voeg(self.wine_row)
        self.visible = True
        self.show_rows()
        op_achtergrond(page, self.read, self.show)

    # ------------------------------------------------------------------------------------------------ state ---

    @staticmethod
    def read() -> dict:
        if bi.VOORBEELD:
            return dict(bi._VB.get("app_scaling", SAMPLE))
        import bugos_windows
        kwin = scaling.kwin_available()
        import shutil
        wine = bugos_windows.is_klaar() or bool(shutil.which(bugos_windows.WINE))
        if not kwin:
            log_hidden("Display > Fix scaling for apps", "kreadconfig6/kwriteconfig6 not found (no KWin config)")
        if not wine:
            log_hidden("Display > Windows programs (text size)", "Wine is not installed")
        return {"fix": scaling.apps_scale_themselves() if kwin else True, "wine_dpi": scaling.load()["wine_dpi"],
                "kwin": kwin, "wine": wine}

    def show(self, state) -> None:
        if not state:
            return
        self.available = {"kwin": bool(state["kwin"]), "wine": bool(state["wine"])}
        self.fix.zet_stil(bool(state["fix"]))
        self.wine.zet(state["wine_dpi"])
        self.show_rows()

    def show_rows(self) -> None:
        anything = any(self.available.values())
        self.expander.setVisible(self.visible and anything)
        self.fix_row.setVisible(self.visible and self.open and self.available["kwin"])
        self.wine_row.setVisible(self.visible and self.open and self.available["wine"])

    def set_visible(self, on: bool) -> None:
        """With the scale row (a screen that is off has no scale)."""
        self.visible = on
        self.show_rows()

    def toggle(self) -> None:
        self.open = not self.open
        self.expander.setProperty("uitgeklapt", self.open)
        if self.expander.pijl is not None:   # down while open, right while closed, like every expander here
            zet_label_icoon(self.expander.pijl, lijn_icoon("onder" if self.open else "rechts", "tekst3", 16,
                                                           gekozen=None), 16)
        self.show_rows()

    def scale_seen(self, scale: float) -> None:
        """The display scale the page shows: Automatic follows it (in the background, never in the preview)."""
        if not bi.VOORBEELD:
            op_achtergrond(self.page, lambda: scaling.remember_scale(scale), lambda _r: None)

    # -------------------------------------------------------------------------------------------- changes ---

    def set_fix(self, on: bool) -> None:
        def work():
            if bi.VOORBEELD:
                bi._VB.setdefault("app_scaling", dict(SAMPLE))["fix"] = on
                return True
            ok = scaling.set_apps_scale_themselves(on)
            if ok:
                scaling.apply_wine(scale_themselves=on)   # Automatic text size follows
            return ok

        def done(ok) -> None:
            if ok:
                self.page.melding.toon(t("Klaar. Open apps die al open staan opnieuw.",
                                         "Done. Reopen apps that are already open."), "goed")
            else:
                self.page.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
                op_achtergrond(self.page, self.read, self.show)
        op_achtergrond(self.page, work, done)

    def set_wine(self, choice) -> None:
        def work():
            if bi.VOORBEELD:
                bi._VB.setdefault("app_scaling", dict(SAMPLE))["wine_dpi"] = choice
                return True
            return scaling.set_wine_dpi(choice)

        def done(ok) -> None:
            if ok:
                self.page.melding.toon(t("Klaar. Werkt de volgende keer dat je een Windows-programma opent.",
                                         "Done. Applies the next time you open a Windows program."), "goed")
            else:
                self.page.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
                op_achtergrond(self.page, self.read, self.show)
        op_achtergrond(self.page, work, done)
