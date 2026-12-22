"""BugOS Settings: Apps and gaming > Captures (CapturesPage, key 'captures').

Where Windows 11 puts it (Settings > Gaming > Captures): where captures go, 'Record what happened' (instant replay:
on/off, in game mode or always, how long), the recorded audio and video, and the two shortcuts (Win+Alt+G, Win+Alt+R).
The page writes ~/.config/bugos/captures.json (bugos_captures) and tells the service (/usr/libexec/bugos-captures,
org.bugos.Captures) to reload when it runs. Opening the page never starts the service: it reads the state file the
service writes. Turning 'Record what happened' on starts the buffer at once, so KDE's screen chooser appears now, in
context, and not later in a game; cancelled or not answered (the service gives up after 90 s), the switch goes back
off with one line. The switch never waits for the service: it shows the setting at once and stays usable, turning it
off while it starts cancels the start, and an answer that arrives after a newer toggle is ignored. Arguments,
encoders and sizes go to the journal (journalctl --user -u bugos-captures), not on the page.
"""

from __future__ import annotations

import subprocess
import threading

import bugos_captures as bc
import bugos_config as bi
import bugos_settings_dependencies as deps
from bugos_settings_onderdelen import Blad, Follow, Keuzes, log_hidden, op_achtergrond, schuifje
from bugos_settings_shortcuts import show_keys
from bugos_ui import LIJN, Groep, Knop, Rij, lijn_icoon, sectie, start, t, zet_label_icoon
from PySide6.QtWidgets import QHBoxLayout, QWidget

# A record button: a ring with a dot (the sidebar icon and the 'Record what happened' row).
LIJN.setdefault("opnemen", '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.5"/>')

SHORTCUT_SAVE, SHORTCUT_RECORD = "Win + Alt + G", "Win + Alt + R"
# StartReplay waits for the screen chooser; the service gives up after 90 s (bugos-captures CHOOSER_SECONDS).
START_TIMEOUT = 120
_UNIT_LOCK = threading.Lock()
CODEC_LABELS = {"auto": ("Automatisch", "Automatic"), "h264": ("H.264", "H.264"), "hevc": ("HEVC", "HEVC"),
                "av1": ("AV1", "AV1")}
# What the preview (BUGOS_INSTELLINGEN_VOORBEELD) shows: the owner's PC, an RX 9070 XT on Wayland.
SAMPLE_INFO = bc.Info(ok=True, version="5.12.3", vendor="amd", display_server="wayland",
                      codecs=["h264", "hevc", "hevc_hdr", "hevc_10bit", "av1", "av1_hdr", "av1_10bit"], portal=True,
                      app_audio=True, monitors=[("DP-1", "5120x2160")])


def gdbus_call(method: str, timeout: int = 300) -> str:
    """One call to the service; its answer ('ok', 'denied', ...) or 'failed' when it cannot be reached."""
    try:
        r = subprocess.run(["gdbus", "call", "--session", "--dest", bc.BUS_NAME, "--object-path", bc.OBJECT_PATH,
                            "--timeout", str(timeout), "--method", f"{bc.INTERFACE}.{method}"],
                           capture_output=True, text=True, timeout=timeout + 5)
    except (OSError, subprocess.SubprocessError) as e:
        bc.log(f"Settings: {method}: {e}", warning=True)
        return "failed"
    if r.returncode != 0:
        bc.log(f"Settings: {method}: {r.stderr.strip()}", warning=True)
        return "failed"
    return r.stdout.strip().strip("(),").strip("'\"") or "ok"


def systemctl(*args: str) -> None:
    try:
        subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as e:
        bc.log(f"Settings: systemctl --user {' '.join(args)}: {e}", warning=True)


def sync_unit() -> None:
    """Enable or disable bugos-captures.service to match the saved setting. Under a lock, and reading the setting
    inside it, so two quick toggles never run 'enable' and 'disable' at once and the last toggle always wins."""
    with _UNIT_LOCK:
        want = bool(bc.load_settings().get("replay"))
        systemctl("enable" if want else "disable", "bugos-captures.service")


def problem_text(code: str) -> str:
    """The one line for an error code of the service (or of a start from this page)."""
    return {
        "unavailable": t("Opnamen zijn niet beschikbaar in deze versie van BugOS.",
                         "Captures aren't available in this version of BugOS."),
        "no-encoder": t("Opnamen hebben een videokaart met video-encoding nodig.",
                        "Captures need a graphics card with video encoding."),
        "unsupported": t("Niet ondersteund op deze videokaart.", "Not supported on this graphics card."),
        "denied": t("Schermopname is niet toegestaan.", "Screen capture was not allowed."),
        "no-space": t("Niet genoeg vrije ruimte voor opnamen.", "Not enough free space for captures."),
        "crashed": t("Opnemen wat er gebeurde is gestopt. Zet het uit en weer aan om het opnieuw te proberen.",
                     "Record what happened stopped. Turn it off and on to try again."),
        "busy": t("Er loopt nog een opname.", "A recording is still running."),
        "timeout": t("Schermopname is niet bevestigd.", "Screen capture wasn't confirmed."),
        "permission": t("Opnemen wat er gebeurde heeft opnieuw toestemming nodig. Zet het uit en weer aan.",
                        "Record what happened needs permission again. Turn it off and on."),
    }.get(code, t("Kan opnemen wat er gebeurde niet starten.", "Couldn't start Record what happened."))


class CapturesPage(Blad):
    sleutel, icoon = "captures", "opnemen"
    titel_nl, titel_en = "Opnamen", "Captures"
    uitleg_nl, uitleg_en = "Clips en opnamen van je games en scherm.", "Clips and recordings of your games and screen."
    zoekwoorden = ("captures capture game clip clips instant replay record what happened background recording "
                   "recording screen recording record screen game bar shadowplay relive opnamen opname opnemen "
                   "schermopname clip bewaren achtergrond video videos gpu-screen-recorder")
    # Extra words for single settings in Settings search (tools/build-settings-index.py), by anchor.
    setting_keywords = {"record-what-happened": "instant replay replay buffer clip direct terugspelen"}

    def bouw(self) -> None:
        self.settings = bc.load_settings()
        self.info: bc.Info | None = None
        self.state: dict = {}
        self.screens = 1
        self.fast_screen = False
        self.busy = False            # Change screen is waiting for the service
        self.starting = False        # Record what happened is being turned on (the screen chooser may be open)
        self.replay_request = 0      # which toggle an answer belongs to: older answers are ignored
        self.save_keys = SHORTCUT_SAVE   # what the shortcut is now ('': it has none)
        self.installed = True
        self.laptop = False

        self.status_card = self.kaart()
        self.status_row = Rij("uitroep", "", "")
        self.status_row.titel.setWordWrap(True)   # one sentence, on a half screen over two lines
        self.status_card.voeg(self.status_row)
        self.status_card.hide()

        top = self.kaart()
        buttons = QWidget()
        lay = QHBoxLayout(buttons)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.open_button = Knop(t("Map openen", "Open folder"), "stil")
        self.open_button.clicked.connect(self.open_folder)
        self.change_button = Knop(t("Wijzigen…", "Change…"), "stil")
        self.change_button.clicked.connect(self.change_folder)
        lay.addWidget(self.open_button)
        lay.addWidget(self.change_button)
        self.folder_row = Rij("map", t("Locatie van opnamen", "Captures location"), "", buttons)
        top.voeg(self.folder_row)

        # Record what happened (instant replay), under Windows 10's name for it.
        replay = self.section(t("Opnemen op de achtergrond", "Background recording"))
        self.replay_section = replay
        self.replay_switch = schuifje(False, self.set_replay)
        self.replay_row = Rij("opnemen", t("Opnemen wat er gebeurde", "Record what happened"), "", self.replay_switch)
        replay.voeg(self.replay_row)
        self.when = Keuzes([("gamemode", t("In game-modus", "In game mode")), ("always", t("Altijd", "Always"))])
        self.when.gekozen.connect(lambda v: self.change(when=v))
        self.when_row = Rij("spel", t("Wanneer", "When"), "", self.when)
        replay.voeg(self.when_row)
        # Why nothing is recorded now: game mode is off, or on battery power (bugos_settings_dependencies).
        self.deps = deps.Notes(self)
        self.deps.attach("captures-when-game-mode", self.when_row)
        self.deps.attach("captures-on-battery", self.replay_row)
        self.length = Keuzes([(s, bc.short_length(s)) for s in bc.SECONDS])
        self.length.gekozen.connect(lambda v: self.change(seconds=v))
        self.length_row = Rij("klok", t("Neem de laatste op", "Record the last"), "", self.length)
        replay.voeg(self.length_row)
        self.battery_switch = schuifje(False, lambda on: self.change(battery=on))
        self.battery_row = Rij("batterij", t("Opnemen op batterij", "Record on battery power"), "",
                               self.battery_switch)
        replay.voeg(self.battery_row)
        self.screen_button = Knop(t("Wijzigen…", "Change…"), "stil")
        self.screen_button.clicked.connect(self.choose_screen)
        self.screen_row = Rij("schermen", t("Scherm", "Screen"), "", self.screen_button)
        replay.voeg(self.screen_row)

        # Audio.
        audio = self.section(t("Opgenomen geluid", "Recorded audio"))
        self.audio_section = audio
        self.audio_switch = schuifje(True, lambda on: self.change(audio=on))
        audio.voeg(Rij("geluid", t("Geluid van games en apps", "Game and app audio"), "", self.audio_switch))
        self.mic_switch = schuifje(False, self.set_microphone)
        self.mic_row = Rij("microfoon", t("Microfoon", "Microphone"), "", self.mic_switch)
        audio.voeg(self.mic_row)
        self.deps.attach("captures-microphone-off", self.mic_row)

        # Video.
        video = self.section(t("Opgenomen video", "Recorded video"))
        self.video_section = video
        self.fps = Keuzes([(f, f"{f} fps") for f in bc.FPS])
        self.fps.gekozen.connect(lambda v: self.change(fps=v))
        video.voeg(Rij("film", t("Framesnelheid", "Frame rate"), "", self.fps))
        self.quality = Keuzes([("standard", t("Standaard", "Standard")), ("high", t("Hoog", "High")),
                               ("very_high", t("Zeer hoog", "Very high"))])
        self.quality.gekozen.connect(lambda v: self.change(quality=v))
        video.voeg(Rij("ster", t("Videokwaliteit", "Video quality"), "", self.quality))
        self.cursor_switch = schuifje(True, lambda on: self.change(cursor=on))
        video.voeg(Rij("muis", t("Muisaanwijzer opnemen", "Capture mouse cursor"), "", self.cursor_switch))
        self.advanced_row = Rij("code", t("Geavanceerd", "Advanced"), self.advanced_summary(),
                                klikbaar=True, pijl=True)
        self.advanced_row.setProperty("uitklapbaar", True)   # an expander: a screen reader hears expanded/collapsed
        self.advanced_row.setProperty("uitgeklapt", False)
        self.advanced_row.geklikt.connect(self.toggle_advanced)
        video.voeg(self.advanced_row)
        self.codec = Keuzes([(c, t(*CODEC_LABELS[c])) for c in bc.CODECS])
        self.codec.gekozen.connect(lambda v: self.change(codec=v))
        self.codec_row = Rij("videokaart", t("Videocodec", "Video codec"), "", self.codec)
        video.voeg(self.codec_row)
        self.codec_row.hide()
        self.storage = Keuzes([("ram", t("Geheugen", "Memory")), ("disk", t("Schijf", "Disk"))])
        self.storage.gekozen.connect(lambda v: self.change(storage=v))
        self.storage_row = Rij("opslag", t("Replay bewaren in", "Store the replay in"), "", self.storage)
        video.voeg(self.storage_row)
        self.deps.attach("captures-storage-size", self.storage_row)
        self.storage_row.hide()

        # Shortcuts: shown, not edited here (as Settings > Keyboard), as they are now (show_keys).
        # The keys as the description (not a chip on the right): on a half screen a long title and a chip never fit.
        # The same names as Settings > Keyboard and the bugos-captures.desktop actions (KDE's shortcut settings).
        keys = self.section(t("Sneltoetsen", "Keyboard shortcuts"))
        self.keys_section = keys
        self.save_key_row = Rij("toetsenbord", t("Clip bewaren", "Save a clip"), SHORTCUT_SAVE)
        keys.voeg(self.save_key_row)
        self.record_key_row = Rij("toetsenbord", t("Opnemen starten of stoppen", "Start or stop recording"),
                                  SHORTCUT_RECORD)
        keys.voeg(self.record_key_row)
        self.controls = [self.open_button, self.change_button, self.replay_switch, self.when, self.length,
                         self.battery_switch, self.screen_button, self.audio_switch, self.mic_switch, self.fps,
                         self.quality, self.cursor_switch, self.codec, self.storage, self.advanced_row]
        self.follow = Follow(self, self.read_state, self.show_state)   # the charger, a recorder that stopped
        self.show_settings()

    @staticmethod
    def advanced_summary() -> str:
        return t("Videocodec, opslag van de replay", "Video codec, replay storage")

    def section(self, title: str) -> Groep:
        heading = sectie(title, wrap=True)
        self.lay.addWidget(heading)
        g = Groep()
        g.lay.setContentsMargins(4, 4, 4, 4)
        g.heading = heading   # hidden together with its card (show_status)
        self.lay.addWidget(g)
        return g

    @staticmethod
    def show_section(g: Groep, shown: bool) -> None:
        g.setVisible(shown)
        g.heading.setVisible(shown)

    # ---------------------------------------------------------------------------------------------- reading ---

    def ververs(self) -> None:
        op_achtergrond(self, self.load, self.show_data)
        show_keys(self, {SHORTCUT_SAVE: self.show_save_keys, SHORTCUT_RECORD: self.show_record_keys})

    def show_save_keys(self, keys: str) -> None:
        self.save_keys = keys
        self.save_key_row.zet_uitleg(keys or t("Geen", "None"))
        self.show_settings()

    def show_record_keys(self, keys: str) -> None:
        self.record_key_row.zet_uitleg(keys or t("Geen", "None"))

    @staticmethod
    def read_state() -> dict:
        state = dict(bi._VB.get("captures_state", {"running": True})) if bi.VOORBEELD else bc.read_state()
        # Off in Sound, or with the key of a laptop. The sound server is only asked while the microphone is recorded.
        state["mic_off"] = bool(bc.load_settings()["mic"]) and bi.microfoon_klaar() == "stil"
        return state

    def show_state(self, state) -> None:
        self.state = state or {}
        self.show_settings()

    @staticmethod
    def load() -> dict:
        state = CapturesPage.read_state()
        info = bc.Info.from_dict(state.get("info")) if state.get("info") else None
        if bi.VOORBEELD and info is None:
            info = SAMPLE_INFO
        screens, fast = 1, False
        try:
            import bugos_config_scherm as cs
            lijst = [s for s in (cs.beeldschermen() or []) if s.aan]
            screens = max(1, len(lijst))
            fast = any((s.stand() and s.stand().hz > 100) for s in lijst)
        except Exception as e:  # noqa: BLE001  (no kscreen: one screen, 30/60 fps)
            bc.log(f"Settings: screens unknown: {e}")
        return {"settings": bc.load_settings(), "state": state, "info": info, "screens": screens, "fast": fast,
                "installed": bi.VOORBEELD or bc.installed(),
                "battery": bool(bi._VB.get("captures_battery", False)) if bi.VOORBEELD else bc.has_battery()}

    def show_data(self, data) -> None:
        if not data:
            return
        self.settings, self.state, self.info = data["settings"], data["state"], data["info"]
        self.screens, self.fast_screen = data["screens"], data["fast"]
        self.installed, self.laptop = data["installed"], data["battery"]
        self.show_settings()

    def show_settings(self) -> None:
        s = self.settings
        folder = bc.captures_folder(s)
        self.folder_row.zet_uitleg(bc.display_folder(folder))
        on = bool(s["replay"])
        self.replay_switch.zet_stil(on)
        self.when.zet(s["when"])
        self.length.zet(s["seconds"])
        self.battery_switch.zet_stil(bool(s["battery"]))
        self.audio_switch.zet_stil(bool(s["audio"]))
        self.mic_switch.zet_stil(bool(s["mic"]))
        self.fps.zet(s["fps"])
        self.fps.knoppen[120].setVisible(self.fast_screen or s["fps"] == 120)
        self.quality.zet(s["quality"])
        self.cursor_switch.zet_stil(bool(s["cursor"]))
        self.codec.zet(s["codec"])
        self.storage.zet(s["storage"])
        info = self.info
        for c, button in self.codec.knoppen.items():
            button.setVisible(c == "auto" or c == s["codec"] or info is None or not info.ok or c in info.codecs)
        for row in (self.when_row, self.length_row):
            row.setVisible(on)
        on_battery = bool(self.state.get("running") and self.state.get("on_battery"))
        self.deps.update(replay=on, replay_when=s["when"], replay_battery=bool(s["battery"]), on_battery=on_battery,
                         replay_storage=s["storage"], replay_on_disk=bc.replay_storage(s, info) == "disk",
                         mic=bool(s["mic"]), mic_off=bool(self.state.get("mic_off")))
        self.battery_row.setVisible(on and (self.laptop or on_battery))   # (on battery without a laptop: a UPS)
        self.screen_row.setVisible(on and self.screens > 1)
        self.show_status()

    def show_status(self) -> None:
        """One line at the top when something went wrong; controls off when Captures cannot work at all. What this
        computer's graphics card cannot encode is not shown (no 'Not supported' line): without a hardware encoder
        there is no Background recording section, without any encoder only the captures folder stays."""
        info, state = self.info, self.state
        code = ""
        usable = True
        record_ok = replay_ok = True
        if not self.installed:
            code, usable = "unavailable", False
        elif info is not None and info.ok and not info.record_supported:
            record_ok = replay_ok = False
            log_hidden("Captures > recording", "no encoder for this graphics card (gpu-screen-recorder --info)")
        elif info is not None and info.ok and not info.replay_supported:
            replay_ok = False
            log_hidden("Captures > Record what happened", "no hardware encoder or no screen capture portal "
                                                          "(gpu-screen-recorder --info)")
        elif self.settings["replay"] and not self.starting and state.get("error") in (
                "crashed", "no-space", "denied", "failed", "unsupported", "timeout", "permission"):
            code = state["error"]
        self.status_card.setVisible(bool(code))
        if code:
            self.status_row.zet_titel(problem_text(code))
        # (Still on from before, e.g. another graphics card: the section stays so you can turn it off.)
        self.show_section(self.replay_section, replay_ok or bool(self.settings["replay"]))
        for g in (self.audio_section, self.video_section, self.keys_section):
            self.show_section(g, record_ok)
        for w in self.controls:
            w.setEnabled(usable and not self.busy)
        self.replay_switch.setEnabled(usable and replay_ok and not self.busy)
        if self.starting:
            self.replay_row.zet_uitleg(t("Starten…", "Starting…"))
        elif self.save_keys:
            self.replay_row.zet_uitleg(
                t("Bewaar de laatste momenten met {k}.", "Save the last moments with {k}.").format(k=self.save_keys))
        else:
            self.replay_row.zet_uitleg(t("Bewaar de laatste momenten.", "Save the last moments."))

    # ---------------------------------------------------------------------------------------------- changing ---

    def save(self, **changes) -> bool:
        self.settings = {**self.settings, **changes}
        try:
            self.settings = bc.save_settings(self.settings)
        except OSError as e:
            bc.log(f"Settings: cannot save captures.json: {e}", warning=True)
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
            return False
        bc.log(f"Settings: captures {', '.join(f'{k}={v}' for k, v in changes.items())}")
        return True

    def change(self, **changes) -> None:
        """A setting other than the replay switch: save it, and let a running service pick it up."""
        if not self.save(**changes):
            return
        self.show_settings()
        if not bi.VOORBEELD and bc.read_state().get("running"):
            op_achtergrond(self, lambda: gdbus_call("Reload", 30), lambda _r: None)

    def set_microphone(self, on: bool) -> None:
        self.change(mic=on)
        self.follow.now()   # is it off in Sound?

    def set_replay(self, on: bool) -> None:
        """Turn instant replay on or off. The switch shows the choice at once and stays usable: the unit follows the
        saved setting in the background (sync_unit), and turning it off while it starts cancels the start."""
        if not self.save(replay=on):
            self.replay_switch.zet_stil(not on)
            return
        self.replay_request += 1
        request = self.replay_request
        self.starting = on and not bi.VOORBEELD
        self.show_settings()
        if bi.VOORBEELD:
            return
        if on:
            op_achtergrond(self, self.turn_on, lambda r, n=request: self.after_start(r, n))
        else:
            op_achtergrond(self, self.turn_off, lambda r, n=request: self.after_stop(r, n))

    @staticmethod
    def turn_on() -> str:
        sync_unit()
        return gdbus_call("StartReplay", START_TIMEOUT)

    @staticmethod
    def turn_off() -> str:
        sync_unit()
        if bc.read_state().get("running"):
            return gdbus_call("StopReplay", 30)
        return "ok"

    def after_start(self, result, request: int | None = None) -> None:
        if request is not None and request != self.replay_request:
            bc.log(f"Settings: StartReplay answered {result!r} after a newer change of the switch; ignored")
            return
        self.starting = False
        if result != "ok":
            bc.log(f"Settings: Record what happened did not start: {result}", warning=True)
            self.save(replay=False)
            self.replay_request += 1
            request = self.replay_request
            self.melding.toon(problem_text(result or "failed"), "fout")
            self.show_settings()
            op_achtergrond(self, self.turn_off, lambda r, n=request: self.after_stop(r, n))
            return
        self.show_settings()

    def after_stop(self, _result, request: int | None = None) -> None:
        if request is not None and request != self.replay_request:
            return
        self.show_settings()
        self.ververs()

    def choose_screen(self) -> None:
        if bi.VOORBEELD:
            return
        self.busy = True
        self.show_status()
        op_achtergrond(self, lambda: gdbus_call("ChooseScreen"), self.after_choose)

    def after_choose(self, result) -> None:
        self.busy = False
        if result != "ok":
            self.melding.toon(problem_text(result or "failed"), "fout")
        self.show_settings()

    def toggle_advanced(self) -> None:
        open_ = not self.codec_row.isVisibleTo(self)
        self.codec_row.setVisible(open_)
        self.storage_row.setVisible(open_)
        self.advanced_row.setProperty("uitgeklapt", open_)
        self.advanced_row.zet_uitleg("" if open_ else self.advanced_summary())
        if self.advanced_row.pijl is not None:   # down while open, right while closed, like every expander here
            zet_label_icoon(self.advanced_row.pijl, lijn_icoon("onder" if open_ else "rechts", "tekst3", 16,
                                                               gekozen=None), 16)

    # ------------------------------------------------------------------------------------------------ folder ---

    def open_folder(self) -> None:
        folder = bc.captures_folder(self.settings)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            bc.log(f"Settings: cannot create {folder}: {e}", warning=True)
        if not start("xdg-open", str(folder)):
            self.melding.toon(t("Kan de map niet openen.", "Couldn't open the folder."), "fout")

    def change_folder(self) -> None:
        import bugos_kiezer
        chosen = bugos_kiezer.kies_map(self, t("Locatie van opnamen", "Captures location"),
                                       bc.captures_folder(self.settings), sleutel="bugos-settings/captures",
                                       knop=t("Deze map kiezen", "Choose this folder"))
        if chosen:
            default = str(bc.default_folder())
            self.change(folder=None if chosen == default else chosen)
