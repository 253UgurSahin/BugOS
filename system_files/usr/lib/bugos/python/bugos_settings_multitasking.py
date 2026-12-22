"""Settings > Updates and system > Multitasking (MultitaskingPage, key 'multitasking'), where Windows 11 has it
(System > Multitasking > Snap windows).

  Snap windows             KWin's quick tiling by dragging: kwinrc [Windows] ElectricBorderTiling (KWin's default
                           is on). Drag a window to a screen edge for a half, to a corner for a quarter. Meta+arrow
                           keeps working either way (KWin's shortcuts).
  Show snap suggestions    BugOS Snap Assist (Beta): after you snap a window, the free part of the screen shows your
                           other windows to put next to it. The KWin effect bugos_snapassist
                           (/usr/share/kwin-wayland/effects/bugos_snapassist); on and off through kwinrc [Plugins]
                           bugos_snapassistEnabled, and a KWin reconfigure loads or unloads it at once. The effect
                           itself stays away while Snap windows is off (KWin's Options.electricBorderTiling), so the row
                           is disabled then, with a line naming Snap windows (bugos_settings_dependencies).

Both are written to ~/.config/kwinrc (the defaults are in /etc/xdg/kwinrc and KWin itself). Without the effect on
this system the suggestions row is not shown, and why goes to the journal (log_hidden).
"""

from __future__ import annotations

from pathlib import Path

import bugos_config as bi
import bugos_settings_dependencies as deps
from bugos_settings_onderdelen import Blad, beta_row, log_hidden, schuifje
from bugos_ui import LIJN, Rij, t

# A screen split in two (the sidebar and Snap windows), and a half with three small windows next to it (suggestions).
LIJN.setdefault("snappen", '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M12 4.5v15"/>')
LIJN.setdefault("snap-suggestions", '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M11 4.5v15"/>'
                                    '<rect x="13.5" y="7" width="5" height="4" rx="1"/>'
                                    '<rect x="13.5" y="13" width="5" height="4" rx="1"/>')

EFFECT = "bugos_snapassist"
EFFECT_DIRS = (Path("/usr/share/kwin-wayland/effects"), Path("/usr/share/kwin/effects"))


# ---------------------------------------------------------------------------------------------- backend ---

def snap_windows() -> bool:
    """Snap windows by dragging them to a screen edge or corner (KWin's ElectricBorderTiling, on by default)."""
    if bi.VOORBEELD:
        return bi._VB.setdefault("snap_windows", True)
    return bi.kde_lees("kwinrc", "Windows", "ElectricBorderTiling", "true") == "true"


def set_snap_windows(on: bool) -> bool:
    if bi.VOORBEELD:
        bi._VB["snap_windows"] = on
        return True
    saved = bi.kde_schrijf("kwinrc", "Windows", "ElectricBorderTiling", "true" if on else "false")
    bi.kwin_herlees()
    return saved


def snap_assist_installed() -> bool:
    """Is BugOS's Snap Assist effect on this system?"""
    if bi.VOORBEELD:
        return True
    return any((d / EFFECT / "metadata.json").is_file() for d in EFFECT_DIRS)


def snap_assist() -> bool:
    """Show snap suggestions (the effect bugos_snapassist, on by default: /etc/xdg/kwinrc and its metadata)."""
    if bi.VOORBEELD:
        return bi._VB.setdefault("snap_assist", True)
    return bi.kde_lees("kwinrc", "Plugins", f"{EFFECT}Enabled", "true") == "true"


def set_snap_assist(on: bool) -> bool:
    """KWin loads or unloads the effect when it reconfigures (it reads [Plugins] again)."""
    if bi.VOORBEELD:
        bi._VB["snap_assist"] = on
        return True
    saved = bi.kde_schrijf("kwinrc", "Plugins", f"{EFFECT}Enabled", "true" if on else "false")
    bi.kwin_herlees()
    return saved


# ------------------------------------------------------------------------------------------------- page ---

class MultitaskingPage(Blad):
    sleutel, icoon = "multitasking", "snappen"
    titel_nl, titel_en = "Multitasken", "Multitasking"
    uitleg_nl, uitleg_en = "Vensters vastklikken en naast elkaar zetten.", "Snap windows and put them side by side."
    zoekwoorden = ("multitasken multitasking vastklikken snap snappen snap assist snap layouts uitlijnen vensters "
                   "naast elkaar helft kwart scherm splitsen rand hoek tegels tiling quick tile split screen "
                   "side by side half quarter edge corner windows")
    setting_keywords = {"snap-windows": "drag edge corner rand hoek slepen half quarter helft kwart tiling",
                        "show-snap-suggestions": "snap assist suggesties voorstellen naast elkaar other windows"}

    def bouw(self) -> None:
        self.deps = deps.Notes(self)
        g = self.kaart()
        self.snap = schuifje(snap_windows(), self.set_snap)
        self.snap_row = Rij("snappen", t("Vensters vastklikken", "Snap windows"),
                            t("Sleep een venster naar een rand of hoek van het scherm",
                              "Drag a window to a screen edge or corner"), self.snap)
        g.voeg(self.snap_row)

        self.assist = None
        self.assist_row = None
        if snap_assist_installed():
            self.assist = schuifje(snap_assist(), lambda on: self.saved(set_snap_assist(on)))
            self.assist_row = beta_row(Rij("snap-suggestions", t("Suggesties tonen bij vastklikken",
                                                                 "Show snap suggestions"),
                                           t("Als ik een venster vastklik, voorstellen wat ernaast kan",
                                             "When I snap a window, suggest what I can snap next to it"),
                                           self.assist), self.sleutel, "show-snap-suggestions")
            g.voeg(self.assist_row)
            self.deps.attach("multitasking-snap-suggestions-snap-windows", self.assist_row)
        else:
            log_hidden("Multitasking > Show snap suggestions",
                       f"the KWin effect {EFFECT} is not installed ({', '.join(str(d) for d in EFFECT_DIRS)})")
        self.show_state()

    def set_snap(self, on: bool) -> None:
        saved = set_snap_windows(bool(on))
        self.show_state()
        self.saved(saved)

    def show_state(self) -> None:
        on = snap_windows()
        self.snap.blockSignals(True)
        self.snap.setChecked(on)
        self.snap.blockSignals(False)
        if self.assist is not None:
            self.assist.blockSignals(True)
            self.assist.setChecked(snap_assist())
            self.assist.blockSignals(False)
        self.deps.update(snap_windows=on)

    def ververs(self) -> None:
        self.show_state()
