"""Settings > Devices > Headset: a USB or 2.4 GHz gaming headset through HeadsetControl (bugos_headset).

One card for the headset: its name and battery, then only what this headset supports (HeadsetControl's capabilities):
sidetone, the chat-mix dial, turning off by itself, the equalizer preset and the lights. A setting the headset does not
have is not shown; why goes to the journal (log_hidden). The page itself is only there while a supported headset is
plugged in (HeadsetPage.shown). Beta until the owner confirms it on real hardware.
"""

from __future__ import annotations

import bugos_headset as bh
from bugos_settings_onderdelen import Blad, Keuzes, Regelaar, log_hidden, op_achtergrond, schuifje
from bugos_ui import Rij, label, t
from PySide6.QtCore import QTimer


def battery_text(h: bh.Headset) -> str:
    """The line under the headset's name."""
    if h.battery is not None:
        return (t("Laadt op, {n}%", "Charging, {n}%") if h.charging else t("Batterij {n}%", "Battery {n}%")).format(
            n=h.battery)
    if h.charging:
        return t("Laadt op", "Charging")
    if h.battery_off:
        return t("Uit of buiten bereik", "Off or out of range")
    return t("Verbonden", "Connected")


def chatmix_text(value: int) -> str:
    game, chat = bh.chatmix_split(value)
    return t("Spel {g}% · chat {c}%", "Game {g}% · chat {c}%").format(g=game, c=chat)


class HeadsetPage(Blad):
    sleutel, icoon = "headset", "koptelefoon"
    titel_nl, titel_en = "Headset", "Headset"
    uitleg_nl, uitleg_en = "Batterij, meeluisteren, geluid en verlichting.", "Battery, sidetone, sound and lights."
    zoekwoorden = ("headset koptelefoon hoofdtelefoon gaming headset sidetone meeluisteren eigen stem batterij accu "
                   "chatmix chat mix game equalizer eq voorinstelling preset verlichting lampjes leds lights "
                   "automatisch uit auto off slaap headsetcontrol steelseries arctis logitech corsair hyperx razer")
    setting_keywords = {"sidetone": "mic monitoring microfoon terughoren hear yourself",
                        "turn-off-automatically": "inactive time sleep timer auto-off battery saver"}
    # Without a supported headset the page is not in the sidebar or search; 'bugos-settings headset' opens Bluetooth.
    instead = "bluetooth"
    REFRESH_MS = 15000   # battery and the chat-mix dial, while the page is open

    @staticmethod
    def shown() -> bool:
        return bh.present()

    def bouw(self) -> None:
        self.headset: bh.Headset | None = None
        self.card = self.kaart()
        self.name_row = Rij("koptelefoon", "", "")
        self.card.voeg(self.name_row)
        self.sidetone = Regelaar(0)
        self.sidetone.veranderd.connect(lambda p: self.change(bh.SIDETONE, bh.sidetone_level(p)))
        self.sidetone_row = Rij("microfoon", t("Meeluisteren", "Sidetone"),
                                t("Je eigen stem in de headset horen", "Hear your own voice in the headset"), self.sidetone)
        self.chatmix_value = label("", "klein", wrap=False)
        self.chatmix_row = Rij("geluid", t("Chatmix", "Chat mix"),
                               t("De knop op de headset, tussen game en chat", "The dial on the headset, game to chat"),
                               self.chatmix_value)
        self.inactive = Keuzes([(0, t("Nooit", "Never")), (5, t("5 min", "5 min")), (15, t("15 min", "15 min")),
                                (30, t("30 min", "30 min")), (60, t("1 uur", "1 hour")), (90, t("1,5 uur", "1.5 hours"))])
        self.inactive.gekozen.connect(lambda m: self.change(bh.INACTIVE_TIME, m))
        self.inactive_row = Rij("klok", t("Automatisch uit", "Turn off automatically"),
                                t("Als je hem een tijd niet gebruikt", "When you have not used it for a while"),
                                self.inactive)
        self.preset = Keuzes([(0, t("Standaard", "Default")), (1, t("1", "1")), (2, t("2", "2")), (3, t("3", "3"))])
        self.preset.gekozen.connect(lambda p: self.change(bh.EQUALIZER_PRESET, p))
        self.preset_row = Rij("muziek", t("Equalizer", "Equalizer"),
                              t("Een voorinstelling van de headset zelf", "A preset of the headset itself"), self.preset)
        self.lights = schuifje(True, lambda on: self.change(bh.LIGHTS, int(on)))
        self.lights_row = Rij("lamp", t("Verlichting", "Lights"), t("De lampjes op de headset", "The lights on the headset"),
                              self.lights)
        self.rows = {bh.SIDETONE: self.sidetone_row, bh.CHATMIX: self.chatmix_row, bh.INACTIVE_TIME: self.inactive_row,
                     bh.EQUALIZER_PRESET: self.preset_row, bh.LIGHTS: self.lights_row}
        for row in self.rows.values():
            self.card.voeg(row)
            row.hide()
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
        op_achtergrond(self, bh.read, self.toon)

    def toon(self, h: bh.Headset | None) -> None:
        self.headset = h
        if h is None:
            # Unplugged or switched off while the page is open: say so in the card (a state, not a setting).
            self.name_row.titel.setText(t("Geen headset gevonden", "No headset found"))
            self.name_row.uitleg.setText(t("Sluit hem aan of zet hem aan", "Plug it in or switch it on"))
            self.name_row.uitleg.show()
            for row in self.rows.values():
                row.hide()
            return
        self.name_row.titel.setText(h.name)
        self.name_row.uitleg.setText(battery_text(h))
        self.name_row.uitleg.show()
        saved = bh.choices(h.key)
        for cap, row in self.rows.items():
            row.setVisible(h.can(cap))
            if not h.can(cap):
                log_hidden(f"Headset > {row.titel.text()}", f"{h.name} ({h.key}) does not report {cap}")
        if h.can(bh.SIDETONE):
            self.sidetone.zet(bh.sidetone_percent(int(saved.get("sidetone", 0))))
        if h.can(bh.CHATMIX):
            self.chatmix_value.setText(chatmix_text(h.chatmix) if h.chatmix is not None else "")
        if h.can(bh.INACTIVE_TIME) and "inactive_time" in saved:
            self.inactive.zet(int(saved["inactive_time"]))
        if h.can(bh.EQUALIZER_PRESET):
            self.preset.zet(int(saved.get("equalizer_preset", 0)))
        if h.can(bh.LIGHTS):
            self.lights.blockSignals(True)
            self.lights.setChecked(bool(saved.get("lights", 1)))
            self.lights.blockSignals(False)

    def change(self, cap: str, value: int) -> None:
        h = self.headset
        if h is None or not h.can(cap):
            return

        def done(ok) -> None:
            if not ok:
                self.melding.toon(t("Opslaan op de headset lukte niet.", "Couldn't save to the headset."), "fout")
                self.toon(self.headset)   # back to what the headset has

        op_achtergrond(self, lambda: bh.apply(cap, value, h.key), done)

