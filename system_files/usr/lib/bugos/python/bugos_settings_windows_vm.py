"""BugOS Settings: Apps and gaming > Windows apps (WindowsAppsPage, key 'windows-apps'). Beta.

The one place for Windows apps, like Installed apps in Windows. It has two parts:

  - The Windows programs that run with Wine (bugos_settings_wine): install an .exe or .msi, open or uninstall what is
    installed, Microsoft 365 in Start, and under Advanced the Microsoft components, drive C: and starting over.
  - A Windows virtual machine for programs that do not work with Wine or Proton (Office with activation, Adobe, ...),
    whose apps open as their own windows (RemoteApp) from Start:
      - Not set up: one row with Set up. The dialog asks for a Windows disc image the user owns (.iso; BugOS never
        downloads Windows), the Windows account, and the memory, processors and disk for the VM.
      - Setting up: copying the disc, then Windows installs itself (20 to 40 minutes), with a progress bar and Cancel.
      - Ready: Start or Stop, memory, processors and disk, the Windows desktop, Share Home folder, the apps with a
        Start menu entry (Find apps, Add app), and Remove virtual machine.

The virtual machine part is only shown when the processor has hardware virtualization (/dev/kvm) and the image has
libvirt and FreeRDP; why it is hidden goes to the journal (log_hidden). Its backend is bugos_windows_vm (no Qt); its
own diagnostics go to journalctl -t bugos-windows-vm.
"""

from __future__ import annotations

import time
from pathlib import Path

import bugos_config as bi
import bugos_pictures
import bugos_windows_vm as vm
from bugos_settings_onderdelen import Blad, Keuzes, KiesDialoog, log_hidden, meer_knop, op_achtergrond, schuifje
from bugos_settings_onderdelen import run_dialog
from bugos_settings_wine import WineSection
from bugos_ui import LIJN, Knop, Rij, button_text, label, leeg_groep, platte_tip, px, start, t, vraag_ja
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLineEdit, QProgressBar,
                               QScrollArea, QFrame, QVBoxLayout, QWidget)

# A screen with a window on it (the page and its main row).
VM_ICON = "virtueel"
LIJN.setdefault(VM_ICON, '<rect x="2.5" y="3.5" width="19" height="13" rx="2"/><path d="M8 20.5h8M12 16.5v4"/>'
                         '<rect x="6.5" y="6.5" width="11" height="7" rx="1"/><path d="M6.5 9h11"/>')

HIDDEN_WHAT = "Apps and gaming > Windows apps > Virtual machine"


def gb(n_bytes: int) -> str:
    """Bytes as whole GB (10^9, like the disk sizes people know)."""
    return f"{max(0, round(n_bytes / 1000 ** 3))} GB"


def error_text(code: str) -> str:
    """One honest line for a setup that failed (the details are in the journal)."""
    return {
        "iso": t("Dit bestand is geen Windows-schijfkopie.", "This file isn't a Windows disc image."),
        "arm": t("Dit is Windows voor ARM. Gebruik een schijfkopie voor x64.",
                 "This is Windows for ARM. Use a disc image for x64."),
        "space": t("Niet genoeg vrije ruimte op deze pc.", "Not enough free space on this PC."),
        "libvirt": t("Kan de virtualisatieservice niet bereiken.", "Couldn't reach the virtualization service."),
        "copy": t("Kan de schijfkopie niet kopiëren.", "Couldn't copy the disc image."),
        "tools": t("Kan de antwoordschijf niet maken.", "Couldn't make the answer disc."),
        "install": t("Windows Setup stopte voordat het klaar was.", "Windows Setup stopped before it finished."),
        "boot": t("De schijfkopie startte niet.", "The disc image didn't start."),
        "timeout": t("Windows Setup duurt te lang.", "Windows Setup is taking too long."),
        "account": t("Kan het Windows-wachtwoord niet lezen.", "Couldn't read the Windows password."),
        "exists": t("Er bestaat al een virtuele machine met deze naam.",
                    "A virtual machine with this name already exists."),
    }.get(code, t("Windows instellen is mislukt.", "Setting up Windows failed."))


def state_text(st: vm.Status) -> str:
    if st.phase == "copying":
        return t("De schijfkopie kopiëren · {p}%", "Copying the disc image · {p}%").format(p=st.percent)
    if st.phase == "installing":
        return t("Windows installeren. Dit duurt 20 tot 40 minuten.",
                 "Installing Windows. This takes 20 to 40 minutes.")
    if st.phase == "failed":
        return error_text(st.error)
    if st.phase != "ready":
        return t("Niet ingesteld", "Not set up")
    return {"running": t("Actief", "Running"), "stopping": t("Stoppen…", "Stopping…"),
            "paused": t("Gepauzeerd", "Paused")}.get(st.state, t("Gestopt", "Stopped"))


# ------------------------------------------------------------------------------------------------ dialogs ---

class SetupDialog(QDialog):
    """Set up Windows: the disc image, the account and the size of the VM. Checks what it can before it closes."""

    def __init__(self, parent: QWidget | None):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle(t("Windows instellen", "Set up Windows"))
        self.setMinimumWidth(px(540))
        self.iso = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("Windows instellen", "Set up Windows"), "kop2"))
        lay.addWidget(label(t("Gebruik een schijfkopie (.iso) van Windows 10 of 11 Pro die je zelf hebt.",
                              "Use a Windows 10 or 11 Pro disc image (.iso) you own."), "klein"))
        form = QFormLayout()
        form.setSpacing(10)
        iso_row = QWidget()
        h = QHBoxLayout(iso_row)
        h.setContentsMargins(0, 0, 0, 0)
        self.iso_name = label(t("Geen bestand gekozen", "No file chosen"), "klein", wrap=False)
        self.browse = Knop(t("Bladeren…", "Browse…"), "rand", "lijn:map_open")
        self.browse.clicked.connect(self.choose_iso)
        h.addWidget(self.iso_name, 1)
        h.addWidget(self.browse)
        form.addRow(t("Schijfkopie", "Disc image"), iso_row)
        self.user = QLineEdit(vm.suggested_user())
        self.user.setMaxLength(20)
        form.addRow(t("Accountnaam", "Account name"), self.user)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(t("Wachtwoord", "Password"), self.password)
        self.password2 = QLineEdit()
        self.password2.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(t("Nog een keer", "Confirm password"), self.password2)
        self.values = {"memory": vm.default_memory(), "cpus": vm.default_cpus(), "disk": vm.DEFAULT_DISK_GB}
        for key, title, options in (
                ("memory", t("Geheugen", "Memory"), [(g, f"{g} GB") for g in vm.memory_choices()]),
                ("cpus", t("Processors", "Processors"), [(c, str(c)) for c in vm.cpu_choices()]),
                ("disk", t("Schijf", "Disk"), [(d, f"{d} GB") for d in vm.DISK_CHOICES])):
            choice = Keuzes(options)
            choice.zet(self.values[key])
            choice.gekozen.connect(lambda v, k=key: self.values.__setitem__(k, v))
            setattr(self, key, choice)
            form.addRow(title, choice)
        self.key = QLineEdit()
        self.key.setPlaceholderText(t("Optioneel", "Optional"))
        form.addRow(t("Productcode", "Product key"), self.key)
        lay.addLayout(form)
        self.error = label("", "fout")
        self.error.hide()
        lay.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        cancel.clicked.connect(self.reject)
        self.ok = Knop(t("Instellen", "Set up"), "hoofd", "lijn:handig")
        self.ok.clicked.connect(self.check)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        lay.addLayout(buttons)

    def choose_iso(self) -> None:
        import bugos_kiezer as kiezer
        path = kiezer.kies_bestand(self, t("Kies een Windows-schijfkopie", "Choose a Windows disc image"),
                                   str(Path.home() / "Downloads"),
                                   t("Schijfkopieën", "Disc images") + " (*.iso);;" + t("Alle bestanden", "All files")
                                   + " (*)")
        if path:
            self.set_iso(path)

    def set_iso(self, path: str) -> None:
        self.iso = path
        self.iso_name.setText(Path(path).name)

    def problem(self) -> str:
        """The first thing that is not right yet ('' when all is)."""
        if not self.iso:
            return t("Kies een Windows-schijfkopie.", "Choose a Windows disc image.")
        iso = vm.check_iso(self.iso)
        if iso:
            return error_text("arm" if iso == "arm" else "iso")
        if not vm.valid_user(self.user.text()):
            return t("Kies een andere accountnaam.", "Choose another account name.")
        if not self.password.text():
            return t("Kies een wachtwoord.", "Choose a password.")
        if self.password.text() != self.password2.text():
            return t("De twee wachtwoorden zijn niet hetzelfde.", "The two passwords are not the same.")
        if not vm.valid_product_key(self.key.text().strip()):
            return t("Deze productcode klopt niet.", "This product key isn't valid.")
        need = Path(self.iso).stat().st_size + vm.SPACE_NEEDED_GB * 1000 ** 3
        if not bi.VOORBEELD and vm.pool_free_bytes() < need:
            return t("Niet genoeg vrije ruimte: Windows heeft ongeveer {n} nodig.",
                     "Not enough free space: Windows needs about {n}.").format(n=gb(need))
        return ""

    def check(self) -> None:
        why = self.problem()
        self.error.setText(why)
        self.error.setVisible(bool(why))
        if not why:
            self.accept()

    def request(self) -> dict:
        return {"iso": self.iso, "user": self.user.text(), "password": self.password.text(),
                "memory_gib": self.values["memory"], "vcpus": self.values["cpus"], "disk_gb": self.values["disk"],
                "product_key": self.key.text().strip()}


class FoundAppsDialog(QDialog):
    """The apps in Windows' Start menu: tick the ones to add to Start. Apps of Windows itself start unticked."""

    def __init__(self, parent: QWidget | None, found: list[dict]):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle(t("Apps zoeken", "Find apps"))
        self.setMinimumWidth(px(520))
        self.found = found
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("Apps in Windows", "Apps in Windows"), "kop2"))
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        self.boxes: list[QCheckBox] = []
        for a in found:
            box = QCheckBox(button_text(a["name"]))
            box.setToolTip(platte_tip(a["path"]))
            box.setChecked(not vm.is_system_app(a["path"]))
            col.addWidget(box)
            self.boxes.append(box)
        col.addStretch(1)
        area = QScrollArea()
        area.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setWidget(inner)
        area.setMinimumHeight(px(min(360, 32 * len(found) + 16)))
        lay.addWidget(area, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        cancel.clicked.connect(self.reject)
        ok = Knop(t("Toevoegen aan Start", "Add to Start"), "hoofd", "lijn:punaise")
        ok.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        lay.addLayout(buttons)

    def chosen(self) -> list[dict]:
        return [a for a, box in zip(self.found, self.boxes) if box.isChecked()]


class AddAppDialog(QDialog):
    """Add an app by hand: its name and its program in Windows (C:\\...\\app.exe)."""

    def __init__(self, parent: QWidget | None):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle(t("App toevoegen", "Add app"))
        self.setMinimumWidth(px(520))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("App toevoegen", "Add app"), "kop2"))
        form = QFormLayout()
        self.name = QLineEdit()
        form.addRow(t("Naam", "Name"), self.name)
        self.path = QLineEdit()
        self.path.setPlaceholderText("C:\\Program Files\\…\\app.exe")
        form.addRow(t("Programma in Windows", "Program in Windows"), self.path)
        lay.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        cancel.clicked.connect(self.reject)
        self.ok = Knop(t("Toevoegen", "Add"), "hoofd", "lijn:plus")
        self.ok.clicked.connect(self.accept)
        self.ok.setEnabled(False)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        lay.addLayout(buttons)
        for field in (self.name, self.path):
            field.textChanged.connect(self.check)

    def check(self) -> None:
        import re
        self.ok.setEnabled(bool(self.name.text().strip())
                           and re.match(r"^[A-Za-z]:\\.+\.exe$", self.path.text().strip(), re.I) is not None)


# --------------------------------------------------------------------------------------------- the page ---

class WindowsAppsPage(WineSection, Blad):
    sleutel, icoon = "windows-apps", VM_ICON
    titel_nl, titel_en = "Windows-apps", "Windows apps"
    uitleg_nl = "Windows-apps installeren en beheren."
    uitleg_en = "Install and manage Windows apps."
    zoekwoorden = ("windows apps programma's programs wine exe msi install installeren uninstall verwijderen "
                   "visual c++ .net dotnet directx fonts lettertypen c: drive schijf virtual machine virtuele machine vm kvm qemu libvirt winapps winboat remoteapp rdp "
                   "remote desktop office microsoft 365 word excel adobe photoshop autocad iso schijfkopie disc image "
                   "windows 11 windows 10 parallels hyper-v")
    setting_keywords = {
        "install-a-windows-app": "exe msi setup installer programma bestand",
        "microsoft-365-in-start": "office word excel powerpoint outlook onedrive teams",
        "advanced": "components onderdelen visual c++ .net directx winetricks",
        "windows-virtual-machine": "set up start stop instellen starten stoppen iso",
        "share-home-folder": "files bestanden tsclient drive",
        "find-apps": "start menu startmenu scan zoeken",
    }
    POLL_MS = 3000
    STOP_GIVE_UP_S = 120

    @staticmethod
    def vm_supported() -> bool:
        """Can this computer run the virtual machine? Why not goes to the journal."""
        if bi.VOORBEELD:
            return True
        why = vm.unsupported_reason()
        if why:
            log_hidden(HIDDEN_WHAT, why)
        return not why

    def bouw(self) -> None:
        self.status: vm.Status | None = None
        self.reading = False
        self.busy = ""                 # 'start', 'stop', 'scan', 'delete', 'resources' while that runs
        self.stop_asked = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(self.POLL_MS)
        self.timer.timeout.connect(self.read)
        self.build_wine()

        # The VM: its state with one main action, and (when set up) its size and options.
        self.vm_start = self.lay.count()
        self.card = self.kaart(t("Virtuele machine", "Virtual machine"))
        self.action = Knop(t("Instellen", "Set up"), "hoofd", "lijn:handig")
        self.action.clicked.connect(self.do_action)
        self.more = meer_knop(self.more_items)
        right = QWidget()
        rl = QHBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(4)
        rl.addWidget(self.action)
        rl.addWidget(self.more)
        self.vm_row = Rij(VM_ICON, t("Windows virtuele machine", "Windows virtual machine"),
                          t("Niet ingesteld", "Not set up"), right)
        self.vm_row.uitleg.setWordWrap(True)
        self.card.voeg(self.vm_row)
        self.bar = QProgressBar()
        self.bar.setObjectName("dun")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar_row = QWidget()
        bl = QHBoxLayout(self.bar_row)
        bl.setContentsMargins(px(52), 0, px(16), px(10))
        bl.addWidget(self.bar)
        self.card.voeg(self.bar_row)
        self.bar_row.hide()

        self.memory_row = Rij("computer", t("Geheugen", "Memory"), "", klikbaar=True, pijl=True)
        self.memory_row.geklikt.connect(self.choose_memory)
        self.cpu_row = Rij("grafiek", t("Processors", "Processors"), "", klikbaar=True, pijl=True)
        self.cpu_row.geklikt.connect(self.choose_cpus)
        self.disk_row = Rij("opslag", t("Schijf", "Disk"), "")
        self.share = schuifje(True, self.set_share)
        self.share_row = Rij("map", t("Thuismap delen", "Share Home folder"),
                             t("Windows-apps zien je Thuismap", "Windows apps see your Home folder"), self.share)
        self.desktop = Knop(t("Openen", "Open"), "rand", "lijn:openen")
        self.desktop.clicked.connect(lambda _c=False: self.open_desktop())
        self.desktop_row = Rij("schermen", t("Windows-bureaublad", "Windows desktop"),
                               t("Heel Windows in een venster", "All of Windows in a window"), self.desktop)
        self.ready_rows = [self.memory_row, self.cpu_row, self.disk_row, self.share_row, self.desktop_row]
        for row in self.ready_rows:
            self.card.voeg(row)
            row.hide()

        # The apps with a Start menu entry.
        self.apps_heading = self.lay.count()
        self.apps_card = self.kaart(t("Apps in de virtuele machine", "Apps in the virtual machine"))
        self.apps_label = self.lay.itemAt(self.apps_heading).widget()
        self.find = Knop(t("Apps zoeken", "Find apps"), "rand", "lijn:zoek")
        self.find.clicked.connect(lambda _c=False: self.find_apps())
        self.add = Knop(t("App toevoegen", "Add app"), "stil", "lijn:plus")
        self.add.clicked.connect(lambda _c=False: self.add_app())
        self.apps_buttons = QWidget()
        ab = QHBoxLayout(self.apps_buttons)
        ab.setContentsMargins(0, 0, 0, 0)
        ab.setSpacing(8)
        ab.addWidget(self.find)
        ab.addWidget(self.add)
        ab.addStretch(1)
        self.lay.addWidget(self.apps_buttons)

        # Remove the VM (Windows, its disk and its Start entries).
        self.remove_card = self.kaart()
        self.remove = Knop(t("Verwijderen", "Remove"), "stil", "lijn:prullenbak")
        self.remove.clicked.connect(lambda _c=False: self.ask_remove())
        self.remove_card.voeg(Rij("prullenbak", t("Virtuele machine verwijderen", "Remove virtual machine"),
                                  t("Verwijdert Windows, de schijf en de apps uit Start",
                                    "Deletes Windows, its disk and its apps from Start"), self.remove))
        self.ready_parts = [self.apps_label, self.apps_card, self.apps_buttons, self.remove_card]
        for w in self.ready_parts:
            w.hide()
        vm_end = self.lay.count()
        self.has_vm = self.vm_supported()
        if not self.has_vm:
            for i in range(self.vm_start, vm_end):
                if widget := self.lay.itemAt(i).widget():
                    widget.hide()
        self.build_wine_advanced()

    # ---------------------------------------------------------------------------------------------- reading ---

    def ververs(self) -> None:
        self.read_wine()
        if self.has_vm:
            self.read()
            self.timer.start()

    def hideEvent(self, e) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(e)

    def read(self) -> None:
        if self.reading:
            return
        self.reading = True
        op_achtergrond(self, vm.sample_status if bi.VOORBEELD else vm.status, self.show_status)

    def show_status(self, st) -> None:
        self.reading = False
        if st is None:
            return
        self.status = st
        phase, running = st.phase, st.state == "running"
        self.vm_row.zet_uitleg(state_text(st))
        action = {"none": t("Instellen", "Set up"), "copying": t("Annuleren", "Cancel"),
                  "installing": t("Annuleren", "Cancel"), "failed": t("Opnieuw proberen", "Try again")}.get(phase)
        if phase == "ready":
            action = t("Stoppen", "Stop") if st.state in ("running", "stopping", "paused") else t("Starten", "Start")
        self.action.setText(action or "")
        self.action.setProperty("soort", "hoofd" if phase in ("none", "failed") or
                                (phase == "ready" and not running) else "rand")
        self.action.style().unpolish(self.action)
        self.action.style().polish(self.action)
        self.action.setEnabled(not self.busy and st.state != "stopping")
        self.more.setVisible(bool(self.more_items()))
        self.bar_row.setVisible(phase in ("copying", "installing"))
        if phase == "copying":
            self.bar.setRange(0, 100)
            self.bar.setValue(st.percent)
        elif phase == "installing":
            self.bar.setRange(0, 0)   # Windows does not say how far it is
        ready = phase == "ready"
        for row in self.ready_rows:
            row.setVisible(ready)
        for w in self.ready_parts:
            w.setVisible(ready)
        if not ready:
            return
        locked = st.state != "stopped" or bool(self.busy)
        stop_note = t("Stop Windows om dit te veranderen", "Stop Windows to change this")
        self.memory_row.zet_uitleg(f"{st.memory_mib // 1024} GB" + (f" · {stop_note}" if locked else ""))
        self.cpu_row.zet_uitleg(str(st.vcpus) + (f" · {stop_note}" if locked else ""))
        self.memory_row.setEnabled(not locked)
        self.cpu_row.setEnabled(not locked)
        self.disk_row.zet_uitleg(t("{u} gebruikt van {c}", "{u} used of {c}").format(u=gb(st.disk_used),
                                                                                    c=gb(st.disk_capacity)))
        self.share.zet_stil(bool(vm.read_config().get("share_home", True)) if not bi.VOORBEELD else True)
        self.find.setEnabled(not self.busy)
        self.find.setText(t("Zoeken…", "Finding…") if self.busy == "scan" else t("Apps zoeken", "Find apps"))
        self.show_apps(st.apps)
        if self.busy == "stop" and st.state == "stopped":
            self.busy = ""
            self.show_status(st)
        elif self.busy == "stop" and time.monotonic() - self.stop_asked > self.STOP_GIVE_UP_S:
            self.busy = ""
            self.melding.toon(t("Windows is nog actief. Kies Geforceerd stoppen.",
                                "Windows is still running. Choose Force stop."), "info")

    def show_apps(self, items: list[dict]) -> None:
        keys = [a["slug"] for a in items]
        if keys == getattr(self, "_shown_apps", None):
            return
        self._shown_apps = keys
        leeg_groep(self.apps_card)
        if not items:
            self.apps_card.voeg(Rij("apps", t("Nog geen apps", "No apps yet"),
                                    t("Zoek de apps die in Windows staan.", "Find the apps installed in Windows.")))
            return
        for a in items:
            open_ = Knop(t("Openen", "Open"), "rand", "lijn:openen")
            open_.setAccessibleDescription(a["name"])
            open_.clicked.connect(lambda _c=False, s=a["slug"]: self.open_app(s))
            more = meer_knop(lambda s=a["slug"], n=a["name"]: [
                ("prullenbak", t("Uit Start halen", "Remove from Start"), lambda: self.remove_app(s, n))])
            more.setAccessibleDescription(a["name"])
            right = QWidget()
            rl = QHBoxLayout(right)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(4)
            rl.addWidget(open_)
            rl.addWidget(more)
            row = Rij(self.app_icon(a["slug"]), a["name"], "", right)
            row.setToolTip(platte_tip(a.get("path", "")))
            self.apps_card.voeg(row)

    @staticmethod
    def app_icon(slug: str):
        p = vm.icon_path(slug)
        return bugos_pictures.icon(p) if p.is_file() else QIcon.fromTheme("bugos-exe", QIcon.fromTheme(
            "application-x-ms-dos-executable"))

    # --------------------------------------------------------------------------------------------- actions ---

    def more_items(self) -> list:
        st = self.status
        if st is None:
            return []
        items = []
        if st.phase in ("installing", "failed") and st.state in ("running", "paused"):
            items.append(("schermen", t("Scherm tonen", "Show screen"), self.show_screen))
        if st.phase == "failed":
            items.append(("prullenbak", t("Verwijderen", "Remove"), self.ask_remove))
        if st.phase == "ready" and st.state in ("running", "stopping", "paused"):
            items.append(("kruis", t("Geforceerd stoppen", "Force stop"), self.force_stop))
        return items

    def do_action(self) -> None:
        st = self.status
        if st is None or self.busy:
            return
        if st.phase in ("none", "failed"):
            self.set_up(again=st.phase == "failed")
        elif st.phase in ("copying", "installing"):
            self.cancel_setup()
        elif st.state == "stopped":
            self.run("start", vm.start_vm, t("Kan Windows niet starten.", "Couldn't start Windows."))
        else:
            self.stop_asked = time.monotonic()
            self.run("stop", vm.shutdown_vm, t("Kan Windows niet stoppen.", "Couldn't stop Windows."), keep=True)

    def run(self, what: str, work, failed: str, keep: bool = False, done_text: str = "") -> None:
        """Run a backend action in the background; on failure one short line. keep: stay busy until the next
        status read says it is done (Stop)."""
        self.busy = what
        self.action.setEnabled(False)

        def after(ok) -> None:
            if not keep or not ok:
                self.busy = ""
            if not ok:
                self.melding.toon(failed, "fout")
            elif done_text:
                self.melding.toon(done_text, "goed")
            self.read()

        op_achtergrond(self, (lambda: True) if bi.VOORBEELD else work, after)

    def set_up(self, again: bool = False) -> None:
        d = SetupDialog(self.window())
        if run_dialog(d) != QDialog.DialogCode.Accepted:
            return
        if bi.VOORBEELD:
            return
        r = d.request()

        def work() -> bool:
            if again:
                vm.cancel_setup()
            vm.write_setup_request(r["iso"], r["user"], r["password"], r["memory_gib"], r["vcpus"], r["disk_gb"],
                                   r["product_key"])
            return vm.start_setup_worker()

        self.run("setup", work, t("Kan het instellen niet starten.", "Couldn't start the setup."))

    def cancel_setup(self) -> None:
        if not vraag_ja(self, t("Instellen annuleren?", "Cancel setup?"),
                        t("Wat al gekopieerd of geïnstalleerd is, wordt verwijderd.",
                          "What was copied or installed so far is deleted."),
                        t("Instellen annuleren", "Cancel setup"), t("Doorgaan", "Keep going"), enter_is_nee=True):
            return

        def work() -> bool:
            vm.stop_setup_worker()
            vm.cancel_setup()
            return True

        self.run("delete", work, t("Kan het instellen niet annuleren.", "Couldn't cancel the setup."))

    def force_stop(self) -> None:
        if not vraag_ja(self, t("Windows geforceerd stoppen?", "Force stop Windows?"),
                        t("Werk dat niet is opgeslagen in Windows-apps gaat verloren.",
                          "Unsaved work in Windows apps will be lost."),
                        t("Geforceerd stoppen", "Force stop"), enter_is_nee=True):
            return
        self.run("stop", vm.force_stop_vm, t("Kan Windows niet stoppen.", "Couldn't stop Windows."))

    def ask_remove(self) -> None:
        if not vraag_ja(self, t("Virtuele machine verwijderen?", "Remove virtual machine?"),
                        t("Windows, de schijf met alles erop en de apps in Start worden verwijderd.",
                          "Windows, its disk with everything on it and its apps in Start are deleted."),
                        t("Verwijderen", "Remove"), enter_is_nee=True):
            return
        self.run("delete", vm.delete_vm, t("Kan de virtuele machine niet verwijderen.",
                                           "Couldn't remove the virtual machine."),
                 done_text=t("De virtuele machine is verwijderd.", "The virtual machine was removed."))

    def show_screen(self) -> None:
        if not bi.VOORBEELD:
            start("bugos-windows-vm", "screen")

    def open_desktop(self) -> None:
        if not bi.VOORBEELD:
            start("bugos-windows-vm", "desktop")

    def open_app(self, slug: str) -> None:
        if not bi.VOORBEELD:
            start("bugos-windows-vm", "run", slug)

    def set_share(self, on: bool) -> None:
        if not bi.VOORBEELD:
            vm.update_config(share_home=bool(on))

    def choose_memory(self) -> None:
        st = self.status
        if st is None or st.state != "stopped" or self.busy:
            return
        items = [(g, f"{g} GB") for g in vm.memory_choices()]
        d = KiesDialoog(self, t("Geheugen", "Memory"), items, huidig=st.memory_mib // 1024)
        if run_dialog(d) and d.gekozen and d.gekozen != st.memory_mib // 1024:
            self.run("resources", lambda: vm.set_resources(d.gekozen, st.vcpus),
                     t("Kan het geheugen niet veranderen.", "Couldn't change the memory."))

    def choose_cpus(self) -> None:
        st = self.status
        if st is None or st.state != "stopped" or self.busy:
            return
        items = [(c, str(c)) for c in vm.cpu_choices()]
        d = KiesDialoog(self, t("Processors", "Processors"), items, huidig=st.vcpus)
        if run_dialog(d) and d.gekozen and d.gekozen != st.vcpus:
            self.run("resources", lambda: vm.set_resources(st.memory_mib // 1024, d.gekozen),
                     t("Kan de processors niet veranderen.", "Couldn't change the processors."))

    def find_apps(self) -> None:
        if self.busy:
            return
        self.busy = "scan"
        self.find.setEnabled(False)
        self.find.setText(t("Zoeken…", "Finding…"))
        op_achtergrond(self, (lambda: [dict(a, icon="", args="") for a in vm.sample_apps()]) if bi.VOORBEELD
                       else vm.scan, self.found)

    def found(self, items) -> None:
        self.busy = ""
        self.find.setEnabled(True)
        self.find.setText(t("Apps zoeken", "Find apps"))
        if items is None:
            self.melding.toon(t("Kan geen apps zoeken in Windows.", "Couldn't find apps in Windows."), "fout")
            return
        if not bi.VOORBEELD:
            vm.remember_known(items)
        have = {a["path"].lower() for a in (self.status.apps if self.status else [])}
        new = [a for a in items if a["path"].lower() not in have]
        if not new:
            self.melding.toon(t("Geen nieuwe apps gevonden.", "No new apps found."), "info")
            return
        d = FoundAppsDialog(self.window(), new)
        if run_dialog(d) != QDialog.DialogCode.Accepted or bi.VOORBEELD:
            return
        added = vm.add_apps(d.chosen())
        if added:
            self.melding.toon(t("Toegevoegd aan Start: {}.", "Added to Start: {}.").format(
                ", ".join(a["name"] for a in added)), "goed")
        self._shown_apps = None
        self.read()

    def add_app(self) -> None:
        d = AddAppDialog(self.window())
        if run_dialog(d) != QDialog.DialogCode.Accepted or bi.VOORBEELD:
            return
        if vm.add_app_by_path(d.name.text(), d.path.text()) is None:
            self.melding.toon(t("Deze app staat al in Start.", "This app is already in Start."), "info")
        self._shown_apps = None
        self.read()

    def remove_app(self, slug: str, name: str) -> None:
        if not bi.VOORBEELD:
            vm.remove_app(slug)
        self.melding.toon(t("{} is uit Start gehaald.", "{} was removed from Start.").format(name), "goed")
        self._shown_apps = None
        self.read()
