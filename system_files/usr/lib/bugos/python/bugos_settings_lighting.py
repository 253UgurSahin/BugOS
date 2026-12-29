"""Settings > Devices > Lighting: RGB lighting on every device, like Dynamic Lighting in Windows 11 (bugos_lighting).

The switch at the top starts or stops the OpenRGB server (the user's own bugos-openrgb.service). With it on: brightness,
an effect (static colour, breathing, spectrum, off), the colour or the accent colour, and a switch per device that BugOS
should leave alone. Every change is saved and set on the devices at once; bugos-lighting.service sets it again at every
sign-in.

The page is only there when OpenRGB is installed and an RGB device is plugged in (bugos_lighting.present). Settings that
affect each other say so (bugos_settings_dependencies): Lighting off disables the rest, the accent colour and the
spectrum and off effects disable the colour. Beta until the owner confirms it on real hardware.
"""

from __future__ import annotations

import bugos_lighting as bl
import bugos_settings_dependencies as deps
from bugos_settings_onderdelen import Blad, Keuzes, Regelaar, in_order, log_hidden, op_achtergrond, schuifje
from bugos_ui import Knop, Rij, leeg_groep, sectie, t
from PySide6.QtGui import QColor, QIcon, QPixmap

ICONS = {"keyboard": "toetsenbord", "mouse": "muis", "headset": "koptelefoon", "headset_stand": "koptelefoon",
         "graphics": "videokaart", "motherboard": "computer", "memory": "opslag", "microphone": "microfoon",
         "speaker": "geluid", "gamepad": "spel"}


def effect_names() -> list[tuple[str, str]]:
    return [("static", t("Vaste kleur", "Static colour")), ("breathing", t("Ademen", "Breathing")),
            ("spectrum", t("Spectrum", "Spectrum")), ("off", t("Uit", "Off"))]


def swatch(color: str) -> QIcon:
    pm = QPixmap(18, 18)
    pm.fill(QColor(color))
    return QIcon(pm)


class LightingPage(Blad):
    sleutel, icoon = "lighting", "lamp"
    titel_nl, titel_en = "Verlichting", "Lighting"
    uitleg_nl, uitleg_en = "De RGB-verlichting van je apparaten.", "RGB lighting on your devices."
    zoekwoorden = ("verlichting rgb led leds lampjes licht kleur kleuren effect ademen regenboog spectrum helderheid "
                   "toetsenbord muis dynamic lighting dynamische verlichting openrgb lighting colour color brightness "
                   "breathing rainbow accent corsair razer logitech steelseries asus aura mystic light")
    setting_keywords = {"match-my-accent-colour": "accent color accentkleur theme thema",
                        "effect": "mode modus rainbow regenboog breathing static"}
    instead = "bluetooth"

    @staticmethod
    def shown() -> bool:
        return bl.present()

    def bouw(self) -> None:
        self.cfg = bl.load()
        self.devices: list[bl.Controller] | None = None
        self.busy = self.again = False
        self.click = 0   # of the switch at the top
        self.deps = deps.Notes(self)

        g = self.kaart()
        self.master = schuifje(bool(self.cfg["enabled"]), self.set_enabled)
        self.master_row = Rij("lamp", t("Verlichting op mijn apparaten", "Lighting on my devices"),
                              t("Uit: elk apparaat houdt zijn eigen verlichting",
                                "Off: each device keeps its own lighting"), self.master)
        g.voeg(self.master_row)

        g = self.kaart()
        self.brightness = Regelaar(int(self.cfg["brightness"]))
        self.brightness.veranderd.connect(lambda v: self.change(brightness=v))
        self.brightness_row = Rij("zon", t("Helderheid", "Brightness"), "", self.brightness)
        g.voeg(self.brightness_row)
        self.effect = Keuzes(effect_names())
        self.effect.gekozen.connect(lambda e: self.change(effect=e))
        self.effect_row = Rij("palet", t("Effect", "Effect"), "", self.effect)
        g.voeg(self.effect_row)
        self.accent = schuifje(bool(self.cfg["accent"]), lambda on: self.change(accent=bool(on)))
        self.accent_row = Rij("palet", t("Mijn accentkleur gebruiken", "Match my accent colour"),
                              t("Dezelfde kleur als BugOS", "The same colour as BugOS"), self.accent)
        g.voeg(self.accent_row)
        self.color_button = Knop(t("Kiezen", "Choose"), "gewoon", "lijn:vink")
        self.color_button.clicked.connect(self.pick_color)
        self.color_row = Rij("palet", t("Kleur", "Colour"), "", self.color_button)
        g.voeg(self.color_row)

        # Settings that affect each other (bugos_settings_dependencies).
        self.deps.attach("lighting-off", self.brightness_row)
        self.deps.block_also("lighting-off", *self.blocks_of(self.effect_row), *self.blocks_of(self.accent_row),
                             *self.blocks_of(self.color_row))
        self.deps.attach("lighting-colour-accent", self.color_row)
        self.deps.attach("lighting-colour-effect", self.color_row)
        self.deps.block_also("lighting-colour-effect", *self.blocks_of(self.accent_row))

        self.devices_head = sectie(t("Apparaten", "Devices"), wrap=True)
        self.lay.addWidget(self.devices_head)
        self.devices_card = self.kaart()
        self.show_cfg()

    @staticmethod
    def blocks_of(row: Rij) -> list:
        return [w for w in (row.icoon, row.titel, row.uitleg, row.rechts) if w is not None]

    # ------------------------------------------------------------------------------------------- showing ---
    def show_cfg(self) -> None:
        c = self.cfg
        self.master.blockSignals(True)
        self.master.setChecked(bool(c["enabled"]))
        self.master.blockSignals(False)
        self.brightness.zet(int(c["brightness"]))
        self.effect.zet(c["effect"])
        self.accent.blockSignals(True)
        self.accent.setChecked(bool(c["accent"]))
        self.accent.blockSignals(False)
        color = bl.effective_color(c)
        self.color_button.setIcon(swatch(color))
        self.color_row.uitleg.setText(color.upper())
        self.color_row.uitleg.show()
        self.deps.update(lighting_on=bool(c["enabled"]), accent=bool(c["accent"]), effect=c["effect"])
        on = bool(c["enabled"]) and bool(self.devices)
        self.devices_head.setVisible(on)
        self.devices_card.setVisible(on)

    def ververs(self) -> None:
        self.cfg = bl.load()
        self.show_cfg()
        if self.cfg["enabled"]:
            op_achtergrond(self, lambda: bl.devices(wait=2.0), self.show_first)

    def show_first(self, found) -> None:
        """What the server has now; when it only just started, the rest follows."""
        self.show_devices(found)
        if found is not None:
            op_achtergrond(self, lambda: bl.devices(settled=True), self.show_rest)

    def show_rest(self, found) -> None:
        if found is not None and [c.key for c in found] != [c.key for c in self.devices or []]:
            self.show_devices(found)

    def show_devices(self, found) -> None:
        self.devices = found
        leeg_groep(self.devices_card)
        if not found:
            if found is not None:
                log_hidden("Lighting > Devices", "the OpenRGB server found no RGB devices")
            self.show_cfg()
            return
        bl.remember_count(len(found))
        order = list(bl.TYPES.values())
        for c in sorted(found, key=lambda d: (order.index(d.kind) if d.kind in order else 99, d.name)):
            on = self.cfg["devices"].get(c.key, True)
            switch = schuifje(on, lambda v, key=c.key: self.set_device(key, bool(v)))
            row = Rij(ICONS.get(c.kind, "lamp"), c.name, c.vendor, switch)
            row.setObjectName("lighting_device")
            row.setProperty("device_key", c.key)
            self.devices_card.voeg(row)
        self.show_cfg()

    # ------------------------------------------------------------------------------------------- actions ---
    def save(self) -> bool:
        """Save the choice. When that fails, the page says so and shows again what is set."""
        try:
            bl.save(self.cfg)
        except OSError as e:
            bl.log(f"could not save {bl.config_path()}: {e}")
            self.saved(False)
            return False
        return True

    def set_enabled(self, on: bool) -> None:
        self.cfg["enabled"] = bool(on)
        if not self.save():
            return
        self.show_cfg()
        self.click += 1
        click = self.click

        def last() -> bool:
            return click == self.click

        def failed() -> None:
            self.melding.toon(t("Kan de verlichting niet aanzetten.", "Couldn't turn on Lighting.") if on else
                              t("Kan de verlichting niet uitzetten.", "Couldn't turn off Lighting."), "fout")
            if on:
                self.set_enabled(False)   # all of it: systemd would go on starting the server, also at every sign-in
            else:
                self.cfg["enabled"] = True
                self.save()
                self.show_cfg()

        def switched(ok) -> None:
            if not last():
                return
            if not ok:
                failed()
            elif on:
                # bugos-lighting.service sets the saved lighting once the devices are found; here only the list.
                op_achtergrond(self, lambda: bl.devices(wait=20.0, settled=True), listed)
            else:
                self.show_devices(None)

        def listed(found) -> None:
            if last():
                self.show_devices(found) if found is not None else failed()

        # Clicked again while the password is asked: that click waits for this one, and only the last one counts.
        in_order(self, lambda: not last() or bl.set_service(bool(on), last), switched)

    def change(self, **values) -> None:
        self.cfg.update(values)
        if self.save():
            self.show_cfg()
            self.push()

    def set_device(self, key: str, on: bool) -> None:
        if on:
            self.cfg["devices"].pop(key, None)
        else:
            self.cfg["devices"][key] = False
        if self.save():
            self.push()

    def set_color(self, color: str) -> None:
        self.change(color=QColor(color).name().upper(), accent=False)

    def pick_color(self) -> None:
        from PySide6.QtWidgets import QColorDialog
        got = QColorDialog.getColor(QColor(bl.effective_color(self.cfg)), self, t("Kleur", "Colour"))
        if got.isValid():
            self.set_color(got.name())

    def push(self) -> None:
        """Set the choice on the devices now (in the background; a newer change waits for this one)."""
        if not self.cfg["enabled"]:
            return
        if self.busy:
            self.again = True
            return
        self.busy, self.again = True, False
        cfg = dict(self.cfg, devices=dict(self.cfg["devices"]))

        def done(result) -> None:
            self.busy = False
            if self.again:
                self.push()
                return
            if not result or result[1]:
                self.melding.toon(t("Niet elk apparaat nam de verlichting over.",
                                    "Not every device took the lighting."), "fout")

        op_achtergrond(self, lambda: bl.apply(cfg), done)
