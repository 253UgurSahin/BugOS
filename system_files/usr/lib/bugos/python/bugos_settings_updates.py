"""BugOS Settings: the parts of Updates that show what an update brings and how far it is, and the Update details page
for advanced users (versions on this computer, last check and install, packages, apps).

The data comes from two modules without Qt: bugos_update_details (changes, versions, packages) and
bugos_update_progress (the progress file that 'bugos-updates nu' keeps). The Updates page itself (UpdatesPagina) is in
bugos_settings_systeem.
"""

from __future__ import annotations

import time

import bugos_config as bi
import bugos_update_details as ud
import bugos_update_progress as up
from bugos_ui import Knop, Rij, Zoekveld, label, platte_tip, px, t, zoeksleutel
from bugos_settings_onderdelen import Blad, op_achtergrond
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHBoxLayout, QHeaderView, QProgressBar, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)


# ======================================================== what is new ===

class ChangesList(QWidget):
    """'What's new' or 'What's in the update': a title and short lines, the first few at once and the rest behind
    'Show all'. Merges, tests and documentation are not listed, only counted ('and 12 smaller changes')."""

    FIRST = 4

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(4)
        self.kop = label("", "kop3")
        lay.addWidget(self.kop)
        self.regels_lay = QVBoxLayout()
        self.regels_lay.setSpacing(3)
        lay.addLayout(self.regels_lay)
        self.klein = label("", "klein")
        lay.addWidget(self.klein)
        self.meer = Knop("", "stil")
        self.meer.clicked.connect(lambda _c=False: self.wissel())
        lay.addWidget(self.meer, 0, Qt.AlignmentFlag.AlignLeft)
        self.regels: list = []
        self.open = False
        self.hide()

    def zet(self, kop: str, notes: dict | None) -> bool:
        """Show these notes under this title. No notes (no file, no label, no network): the part hides. Gives whether
        it shows."""
        for r in self.regels:
            self.regels_lay.removeWidget(r)
            r.deleteLater()
        self.regels = []
        main, minor = ud.split_changes((notes or {}).get("subjects", []))
        more = int((notes or {}).get("more") or 0)
        if notes is None or not (main or minor or more):
            self.hide()
            return False
        self.kop.setText(kop)
        for s in main:
            r = label(f"•  {s}", "klein")
            self.regels.append(r)
            self.regels_lay.addWidget(r)
        bits = []
        if not main:
            bits.append(t("Alleen kleinere verbeteringen achter de schermen.", "Only smaller improvements behind the scenes."))
        elif minor:
            bits.append(t("En 1 kleinere verandering (tests, uitleg).",
                          "And 1 smaller change (tests, documentation).") if minor == 1 else
                        t("En {n} kleinere veranderingen (tests, uitleg).",
                          "And {n} smaller changes (tests, documentation).").format(n=minor))
        if more:
            bits.append(t("Nog 1 verandering staat niet in deze lijst.", "1 more change is not in this list.") if more == 1 else
                        t("Nog {n} veranderingen staan niet in deze lijst.",
                          "{n} more changes are not in this list.").format(n=more))
        self.klein.setText(" ".join(bits))
        self.klein.setVisible(bool(bits))
        self.open = False
        self._toon_regels()
        self.show()
        return True

    def wissel(self) -> None:
        self.open = not self.open
        self._toon_regels()

    def _toon_regels(self) -> None:
        for i, r in enumerate(self.regels):
            r.setVisible(self.open or i < self.FIRST)
        verborgen = len(self.regels) - self.FIRST
        self.meer.setVisible(verborgen > 0)
        self.meer.setText(t("Minder tonen", "Show less") if self.open else
                          t(f"Alles tonen ({len(self.regels)})", f"Show all ({len(self.regels)})"))


# Pictures and tests (no real update server, no real image): believable notes.
VOORBEELD_NOTES = {"version": "2026.12.13", "built": "", "more": 0, "subjects": [
    "Store: only well-known apps; add the Minecraft Launcher",
    "Bluetooth: a headset that refuses pairing gets a useful explanation",
    "Steam's 'Add drive' works out of the box",
    "Files: zoom with Ctrl and the mouse wheel, like Explorer",
    "Settings: the Updates page shows what is new and how far an update is",
    "Tests: wait for bugos-theme with a lock instead of pgrep",
    "Docs: Files zoom and Pin to Start",
]}


def current_notes() -> dict | None:
    return dict(VOORBEELD_NOTES, version="44.20261110") if bi.VOORBEELD else ud.read_changes()


# ============================================================ progress ===

class UpdateProgress(QWidget):
    """How far a running update is: what it does now in plain words, a bar (a busy bar when we cannot tell), how
    much is downloaded, and how long it has been going and probably still takes."""

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(6)
        self.titel = label(up.step_title("prepare"), "rij")
        lay.addWidget(self.titel)
        self.balk = QProgressBar()
        self.balk.setTextVisible(False)
        self.balk.setRange(0, 0)
        self.balk.setMaximumWidth(px(520))
        lay.addWidget(self.balk)
        self.detail = label("", "klein")
        lay.addWidget(self.detail)
        self.tijd = label("", "klein")
        lay.addWidget(self.tijd)
        self.hide()

    def begin(self) -> None:
        self.toon({"title": up.step_title("prepare"), "detail": "", "time": "", "percent": None, "step": ""})

    def toon(self, info: dict) -> None:
        self.titel.setText(info.get("title", ""))
        pct = info.get("percent")
        if pct is None:
            self.balk.setRange(0, 0)   # a busy bar: we cannot tell how far (looking, setting up, apps)
            self.balk.setAccessibleDescription(info.get("title", ""))
        else:
            self.balk.setRange(0, 1000)
            self.balk.setValue(int(pct * 10))
            self.balk.setAccessibleDescription(f"{pct:.0f}%")
        detail = info.get("detail", "")
        if pct is not None:
            detail = f"{pct:.0f}% · {detail}" if detail else f"{pct:.0f}%"
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        tijd = " · ".join(x for x in (info.get("step", ""), info.get("time", "")) if x)
        self.tijd.setText(tijd)
        self.tijd.setVisible(bool(tijd))
        self.show()


# ====================================================== update details ===

class UpdateDetailsPage(Blad):
    """For advanced users (a sub page of Updates): the versions on this computer with their image and build date,
    when BugOS last checked and updated, packages changed on this computer, every package in BugOS, and the apps."""

    sleutel, icoon = "updatedetails", "verversen"
    titel_nl, titel_en = "Updatedetails", "Update details"
    uitleg_nl = ("Voor gevorderden: de versies op deze computer, wanneer BugOS keek en bijwerkte, en alle pakketten. "
                 "Hier hoef je normaal niet te zijn.")
    uitleg_en = ("For advanced users: the versions on this computer, when BugOS checked and updated, and all "
                 "packages. You normally never need to be here.")
    zoekwoorden = ("updatedetails versies pakketten rpm flatpak laatst gezocht laatst bijgewerkt image digest "
                   "update details versions deployments packages rpm flatpak last check last update image digest "
                   "layered overrides rpm-ostree bootc advanced")

    info: dict | None = None

    def bouw(self) -> None:
        self.versies = self.kaart(t("Versies op deze computer", "Versions on this computer"))
        self.geschiedenis = self.kaart(t("Updates", "Updates"))
        self.gezocht = Rij("klok", t("Laatst gezocht naar updates", "Last checked for updates"), "…")
        self.bijgewerkt = Rij("download", t("Laatste update geïnstalleerd", "Last update installed"), "…")
        self.geschiedenis.voeg(self.gezocht)
        self.geschiedenis.voeg(self.bijgewerkt)
        self.veranderd = self.kaart(t("Veranderd op deze computer", "Changed on this computer"))
        self.veranderd_kop = self.lay.itemAt(self.lay.count() - 2).widget()

        self.pakket_kop = self._kop(t("Systeempakketten", "System packages"))
        self.pakket_zoek = Zoekveld(t("Zoek een pakket", "Search for a package"))
        self.pakketten = self._lijst([t("Pakket", "Package"), t("Versie", "Version"), t("Soort", "Arch")])
        self.pakket_zoek.textChanged.connect(lambda tekst: self._filter(self.pakketten, tekst, self.pakket_niets))
        self.pakket_niets = label(t("Niets gevonden. Probeer een ander woord.", "Nothing found. Try another word."), "klein")
        self.pakket_niets.hide()
        for w in (self.pakket_zoek, self.pakketten, self.pakket_niets):
            self.lay.addWidget(w)

        self.apps_kop = self._kop(t("Flatpak-apps", "Flatpak apps"))
        self.apps = self._lijst([t("App", "App"), t("Versie", "Version"), t("Waar", "Where")])
        self.lay.addWidget(self.apps)

        rij = QHBoxLayout()
        self.kopieer = Knop(t("Gegevens kopiëren", "Copy details"), "gewoon", "lijn:kopieer")
        self.kopieer.setToolTip(t("Om te plakken in een bericht als je om hulp vraagt",
                                  "To paste into a message when you ask for help"))
        self.kopieer.clicked.connect(lambda _c=False: self.kopieer_gegevens())
        rij.addWidget(self.kopieer)
        rij.addStretch(1)
        self.lay.addLayout(rij)
        self.laden = label(t("Even kijken…", "One moment…"), "klein")
        self.lay.addWidget(self.laden)
        if bi.VOORBEELD:
            self.vul(VOORBEELD_INFO)

    def _kop(self, tekst: str):
        from bugos_ui import sectie
        kop = sectie(tekst, wrap=True)
        self.lay.addWidget(kop)
        return kop

    def _lijst(self, koppen: list[str]) -> QTreeWidget:
        lijst = QTreeWidget()
        lijst.setHeaderLabels(koppen)
        lijst.setRootIsDecorated(False)
        lijst.setUniformRowHeights(True)
        lijst.setAlternatingRowColors(False)
        lijst.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        lijst.setFixedHeight(px(220))
        lijst.header().setStretchLastSection(False)
        lijst.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for k in range(1, len(koppen)):
            lijst.header().setSectionResizeMode(k, QHeaderView.ResizeMode.ResizeToContents)
        lijst.setAccessibleName(koppen[0])
        return lijst

    @staticmethod
    def _filter(lijst: QTreeWidget, tekst: str, niets) -> None:
        woorden = zoeksleutel(tekst).split()
        gezien = 0
        for i in range(lijst.topLevelItemCount()):
            it = lijst.topLevelItem(i)
            past = all(w in it.data(0, Qt.ItemDataRole.UserRole) for w in woorden)
            it.setHidden(not past)
            gezien += past
        niets.setVisible(bool(woorden) and gezien == 0)

    def ververs(self) -> None:
        if bi.VOORBEELD:
            return
        self.laden.show()
        op_achtergrond(self, ud.gather, self.vul)

    def vul(self, info) -> None:
        if not isinstance(info, dict):
            info = {"deployments": [], "history": {}, "changed": {}, "packages": [], "apps": [], "status_ok": False}
        self.info = info
        self.laden.hide()
        # Versions: one row per version, its role as the title.
        while self.versies.lay.count():
            w = self.versies.lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        deps = info.get("deployments") or []
        if not deps:
            self.versies.voeg(Rij("info", t("Niet te zien", "Not available"),
                                  t("De updatedienst gaf geen antwoord over de versies.",
                                    "The update service did not answer about the versions.")))
        for d in deps:
            bits = [ud.role_name(d["role"])]
            if d.get("timestamp"):
                bits.append(t(f"gebouwd {ud.nice_date(d['timestamp'])}", f"built {ud.nice_date(d['timestamp'])}"))
            if d.get("short"):
                bits.append(t(f"image {d['short']}", f"image {d['short']}"))
            if d.get("pinned"):
                bits.append(t("vastgezet", "pinned"))
            r = Rij("vink" if d["role"] == "current" else "verversen", f"BugOS {ud.nice_version(d['version']) or '?'}",
                    " · ".join(bits))
            r.setToolTip(platte_tip("\n".join(x for x in (d.get("digest"), d.get("image")) if x)))
            r.uitleg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.versies.voeg(r)
        h = info.get("history") or {}
        self.gezocht.zet_uitleg(ud.nice_when(h.get("last_check")) or t("Nog niet bekend", "Not known yet"))
        laatst = ud.nice_when(h.get("last_install"))
        if laatst and h.get("last_install_version"):
            laatst += f" · BugOS {ud.nice_version(h['last_install_version'])}"
        self.bijgewerkt.zet_uitleg(laatst or t("Nog niet bekend", "Not known yet"))
        # Changed packages: only when there are any (normally none: BugOS comes as one whole image).
        while self.veranderd.lay.count():
            w = self.veranderd.lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        changed = info.get("changed") or {}
        # Without an answer from rpm-ostree nothing is known about changed packages: no card, rather than claiming
        # that nothing changed.
        known = info.get("status_ok", True) is not False
        self.veranderd.setVisible(known)
        self.veranderd_kop.setVisible(known)
        for key, (nl, en) in (("added", ("Toegevoegd", "Added")), ("removed", ("Weggehaald", "Removed")),
                              ("replaced", ("Vervangen", "Replaced"))):
            if changed.get(key):
                r = Rij("doos", t(nl, en), ", ".join(changed[key]))
                r.uitleg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                self.veranderd.voeg(r)
        if known and not changed:
            self.veranderd.voeg(Rij("vink", t("Geen pakketten veranderd", "No packages changed"),
                                    t("BugOS is precies zoals hij gebouwd is: niets erbij gezet, weggehaald of vervangen.",
                                      "BugOS is exactly as it was built: nothing added, removed or replaced.")))
        # Packages and apps.
        pk = info.get("packages") or []
        self.pakket_kop.setText(t(f"Systeempakketten ({len(pk)})", f"System packages ({len(pk)})"))
        self.pakketten.clear()
        for name, version, arch in pk:
            it = QTreeWidgetItem([name, version, arch])
            it.setData(0, Qt.ItemDataRole.UserRole, zoeksleutel(f"{name} {version}"))
            self.pakketten.addTopLevelItem(it)
        self._filter(self.pakketten, self.pakket_zoek.text(), self.pakket_niets)
        for w in (self.pakket_kop, self.pakket_zoek, self.pakketten):
            w.setVisible(bool(pk))
        apps = info.get("apps") or []
        self.apps_kop.setText(t(f"Flatpak-apps ({len(apps)})", f"Flatpak apps ({len(apps)})"))
        self.apps.clear()
        for a in apps:
            waar = {"system": t("iedereen", "everyone"), "user": t("alleen jij", "only you")}.get(a["where"], a["where"])
            it = QTreeWidgetItem([a["name"], a["version"] or a["branch"], waar])
            it.setToolTip(0, platte_tip(a["id"]))
            self.apps.addTopLevelItem(it)
        self.apps_kop.setVisible(bool(apps))
        self.apps.setVisible(bool(apps))
        self._hoogte(self.apps)
        self._hoogte(self.pakketten)

    @staticmethod
    def _hoogte(lijst: QTreeWidget) -> None:
        """As high as its rows (a few apps: no empty white block), at most px(320); then it scrolls."""
        rij = lijst.sizeHintForRow(0) if lijst.topLevelItemCount() else px(24)
        hoog = lijst.header().sizeHint().height() + max(rij, px(20)) * max(1, lijst.topLevelItemCount()) + 2 * lijst.frameWidth() + 4
        lijst.setFixedHeight(min(px(320), max(px(90), hoog)))

    def kopieer_gegevens(self) -> None:
        from bugos_settings_systeem import status_van, versie
        if self.info is None:
            return
        auto = status_van("bugos-updates")
        tekst = ud.support_text(self.info, versie(), t("vanzelf", "automatic") if auto else t("zelf", "you choose"))
        QApplication.clipboard().setText(tekst)
        self.melding.toon(t("Gekopieerd. Je kunt het nu plakken in een bericht.",
                            "Copied. You can now paste it into a message."), "goed")


_NU = time.time()
# Midnight today (local time): the sample 'last check' stays 'today' also just after midnight.
_VANDAAG = time.mktime(time.localtime(_NU)[:3] + (0, 0, 0, 0, 0, -1))
VOORBEELD_INFO = {
    "deployments": [
        {"role": "pending", "version": "44.20261209", "timestamp": _NU - 4 * 86400, "short": "4f1c0a8e5d2b",
         "digest": "sha256:4f1c0a8e5d2b7c9a1e3f5b6d8c0a2e4f6b8d0c2a4e6f8b0d2c4a6e8f0b2d4c6a",
         "image": "ghcr.io/253ugursahin/bugos:latest", "pinned": False},
        {"role": "current", "version": "44.20261110", "timestamp": _NU - 33 * 86400, "short": "a1b2c3d4e5f6",
         "digest": "sha256:a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90",
         "image": "ghcr.io/253ugursahin/bugos:latest", "pinned": False},
        {"role": "previous", "version": "44.20261027", "timestamp": _NU - 47 * 86400, "short": "9f8e7d6c5b4a",
         "digest": "sha256:9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c5b4a39281706f5e4d3c2b1a0",
         "image": "ghcr.io/253ugursahin/bugos:latest", "pinned": False},
    ],
    "history": {"last_check": max(_NU - 2 * 3600, _VANDAAG), "last_install": _NU - 26 * 3600, "last_install_version": "44.20261209"},
    "changed": {},
    "packages": [("bash", "5.3.0-2.fc44", "x86_64"), ("firefox-langpacks", "-", "noarch"),
                 ("kernel", "6.17.7-300.fc44", "x86_64"), ("mesa-dri-drivers", "25.2.4-1.fc44", "x86_64"),
                 ("plasma-workspace", "6.5.3-1.fc44", "x86_64"), ("python3-pyside6", "6.10.1-1.fc44", "x86_64"),
                 ("rpm-ostree", "2025.11-1.fc44", "x86_64"), ("skopeo", "1.20.0-1.fc44", "x86_64")],
    "apps": [{"name": "Firefox", "id": "org.mozilla.firefox", "version": "146.0", "branch": "stable", "where": "system"},
             {"name": "LibreOffice", "id": "org.libreoffice.LibreOffice", "version": "25.8.3.2", "branch": "stable",
              "where": "system"},
             {"name": "VLC", "id": "org.videolan.VLC", "version": "3.0.21", "branch": "stable", "where": "system"}],
}
