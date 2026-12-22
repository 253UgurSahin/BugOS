"""BugOS: de apps op deze computer opnoemen en verwijderen, op één plek voor de Winkel en Instellingen > Apps.

Waarom een eigen module: 'Mijn apps' in de BugOS Winkel (bugos-store) en de pagina 'Geïnstalleerde apps' in
Instellingen laten dezelfde apps zien en verwijderen ze op dezelfde manier. Stond dat twee keer in de code, dan
zou de ene na een tijdje iets anders doen dan de andere (een app die je in de Winkel wel kunt verwijderen maar in
Instellingen niet, of een andere foutmelding). Hier staat dus:

  - welke apps er zijn (flatpak_lijst) en welke daarvan in 'Mijn apps' horen (mijn_apps_ids);
  - hoe je er een verwijdert (verwijder_opdracht) en wat je daarna zegt (verwijder_melding);
  - de vraag 'Verwijderen?' met het vinkje voor de bestanden van de app (vraag_verwijderen);
  - het pictogram van een app (app_icoon), ook zonder internet;
  - an app's Advanced options (Settings > Apps > My apps > ... > Advanced options, as in Windows 11): Terminate
    (terminate), Repair (repair_args, run by the Store's queue: bugos-store --reinstall <id>) and Reset (reset).

De afspraak (wens van de eigenaar, 2026-11-16): ALLES wat in 'Mijn apps' staat, kun je ook verwijderen. Daarom
staan daar alleen Flatpak-apps: die zijn los van BugOS zelf en kun je weghalen en later weer installeren. Wat in
BugOS zelf zit (Bestanden, Instellingen, Dolphin...) hoort bij het systeem en staat er niet tussen. Firefox en Steam
zaten vroeger als gewoon programma in BugOS; dat zijn nu ook Flatpaks (zie bugos-first-boot), dus die kun je nu
ook verwijderen.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import syslog
from pathlib import Path

from bugos_desktop import forget_startup
from bugos_ui import bestaat, draai, start, t

# De catalogus van de Winkel: de apps die BugOS uitkoos, met een korte uitleg in het Nederlands en Engels.
CATALOGUS = Path("/usr/share/bugos/store.json")

# Een geldig app-id (org.voorbeeld.App): alleen zo'n id gaat ooit naar flatpak. Nooit met '-' vooraan, want dan zou
# flatpak het als optie lezen ('-rf' of '--delete-data' als app-naam mag nooit iets doen).
APP_ID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")

# Waar de pictogrammen van de apps staan. De eerste map die het pictogram heeft, wint.
ICOON_MAPPEN = [
    Path("/var/lib/flatpak/appstream/flathub/x86_64/active/icons/128x128"),
    Path("/var/lib/flatpak/appstream/flathub/x86_64/active/icons/64x64"),
    Path.home() / ".local/share/flatpak/appstream/flathub/x86_64/active/icons/128x128",
    # Meegeleverd met BugOS (build.sh): ook op een vers systeem en zonder internet een echt pictogram.
    Path("/usr/share/bugos/store-icons"),
]
# Voor screenshots en tests: een eigen map met pictogrammen vooraan.
if os.environ.get("BUGOS_APPICONEN"):
    ICOON_MAPPEN.insert(0, Path(os.environ["BUGOS_APPICONEN"]))
# Apps die (vroeger, of als iemand ze zelf als pakket erbij zette) als gewoon programma op de computer staan: hun
# pictogram heet in het thema anders dan hun Flathub-id.
THEMA_NAMEN = {"org.mozilla.firefox": "firefox", "com.valvesoftware.Steam": "steam"}


def lees_catalogus(pad: Path | None = None) -> dict:
    """De catalogus van de Winkel (store.json) als dict met 'categorieen' en 'apps'.

    Zonder pad: CATALOGUS, op het moment van lezen (niet van het laden van de module), zodat een test hem kan omzetten."""
    return json.loads((pad or CATALOGUS).read_text(encoding="utf-8"))


def flatpak_lijst() -> dict[str, dict] | None:
    """Elke geïnstalleerde Flatpak-app: id -> {'naam': naam, 'bron': waar hij vandaan kwam (meestal 'flathub')}.
    None: flatpak gave an error (a damaged file after a full disk, say), which is not the same as no apps.

    Zo kan 'Mijn apps' ook apps laten zien die niet uit de BugOS-selectie komen. Alleen apps (--app), geen
    onderdelen (runtimes): die verwijder je niet zelf, 'flatpak uninstall --unused' ruimt ze op."""
    if os.environ.get("BUGOS_GEINSTALLEERD") is not None:   # voor screenshots: de naam is het laatste stuk van het id
        return {i: {"naam": i.rsplit(".", 1)[-1], "bron": "flathub"}
                for i in filter(None, os.environ["BUGOS_GEINSTALLEERD"].split(","))}
    if not bestaat("flatpak"):
        return {}
    code, uit = draai("flatpak", "list", "--app", "--columns=application,name,origin", timeout=20)
    if code != 0:
        log(f"flatpak list: exit {code}: {uit.strip()}")
        return None
    lijst = {}
    for regel in uit.splitlines():
        delen = [d.strip() for d in regel.split("\t")]
        # Alleen regels met een echt app-id: een foutmelding van flatpak wordt zo nooit een 'app'.
        if delen and APP_ID.match(delen[0]):
            lijst[delen[0]] = {"naam": delen[1] if len(delen) > 1 and delen[1] else delen[0].rsplit(".", 1)[-1],
                               "bron": delen[2] if len(delen) > 2 else ""}
    return lijst


def mijn_apps_ids(catalogus_apps: list[dict], flatpaks, sleutel=None) -> list[str]:
    """De apps voor 'Mijn apps' (Winkel) en 'Geïnstalleerde apps' (Instellingen), in de volgorde waarin ze staan.

    Eerst de apps uit de BugOS-selectie, in de volgorde van de catalogus (zo staan Firefox en LibreOffice bovenaan,
    zoals in de Winkel), daarna elke andere Flatpak-app op naam (sleutel: id -> waarop gesorteerd wordt; zonder
    sleutel op het id).

    Alleen Flatpak-apps, nooit een programma dat in BugOS zelf zit: zo heeft elke app in deze lijst een werkende
    knop 'Verwijderen' (de afspraak bovenaan deze module). Vroeger stonden Firefox en Steam er als programma van
    BugOS zelf tussen, zonder Verwijderen."""
    flatpaks = {f for f in flatpaks if APP_ID.match(f)}
    gekozen = [a["id"] for a in catalogus_apps if a["id"] in flatpaks]
    # Hoofdletters tellen niet bij het vergelijken (org.videolan.VLC en org.videolan.vlc zijn dezelfde app).
    gezien = {i.lower() for i in gekozen}
    anderen = [f for f in flatpaks if f.lower() not in gezien]
    anderen.sort(key=sleutel or (lambda i: i.lower()))
    return gekozen + anderen


def verwijder_opdracht(app_id: str, met_gegevens: bool) -> list[str]:
    """De argumenten voor flatpak om deze app te verwijderen (zonder 'flatpak' zelf), of [] bij een vreemd id.

    -y: flatpak vraagt dan niets meer in de terminal (er is geen terminal). Geen --noninteractive: dan mag KDE om
    het wachtwoord van een beheerder vragen (een app van het hele systeem verwijderen mag niet iedereen).
    --delete-data alleen als je dat aanvinkte: dan gaan ook je instellingen en bestanden van de app
    (~/.var/app/<id>) weg. Zonder vinkje blijven ze, zodat de app na opnieuw installeren weer is zoals hij was."""
    if not APP_ID.match(app_id or ""):
        return []
    return ["uninstall", "-y", app_id] + (["--delete-data"] if met_gegevens else [])


def removal_steps(args: list[str]) -> list[list[str]]:
    """The calls of flatpak that verwijder_opdracht needs, one after the other: usually just that one.

    An app that is installed more than once (for everyone and for you): 'flatpak uninstall -y ID' asks which one,
    nobody answers, and it fails every time. Then a call for each. First the one for everyone: when that needs a
    password that you do not have, nothing has changed yet. Your files (--delete-data) go with the last."""
    _code, out = flatpak_c("list", "--app", "--columns=ref,installation")
    steps = []
    for line in out.splitlines():
        ref, _, where = (part.strip() for part in line.partition("\t"))
        if ref.split("/")[0] == args[2] and where in ("system", "user"):
            steps.append([*args[:2], f"--{where}", ref])
    if len(steps) < 2:
        return [args]
    steps.sort(key=lambda step: step[2])   # --system, --user
    steps[-1] += args[3:]
    return steps


def verwijder_nu(opdracht: list[str], timeout: int = 900) -> tuple[int, str]:
    """Draai 'flatpak <opdracht>' (uit verwijder_opdracht) en wacht: (code, wat flatpak schreef).

    Voor Instellingen > Apps (op de achtergrond, zie op_achtergrond). De Winkel doet hetzelfde met een QProcess,
    omdat hij tijdens het installeren laat zien hoe ver het is. LC_ALL=C.UTF-8: flatpak schrijft dan Engels, en
    verwijder_melding herkent 'Not authorized' (een geweigerd wachtwoord), wat je taal ook is. timeout: ruim, want
    KDE vraagt misschien eerst het wachtwoord van een beheerder en dan wacht flatpak op jou."""
    if not opdracht:
        return 1, ""
    try:
        for step in removal_steps(opdracht):
            r = subprocess.run(["flatpak", *step], capture_output=True, text=True, timeout=timeout,
                               env={**os.environ, "LC_ALL": "C.UTF-8"})
            if r.returncode != 0:
                break
        else:
            forget_startup(f"{opdracht[2]}.desktop")
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


def verwijder_melding(code: int, uit: str, naam: str) -> tuple[str, str]:
    """Wat je ziet na het verwijderen: (tekst, soort melding: 'goed' of 'fout'), in gewone woorden.

    uit: wat flatpak schreef (in het Engels, LC_ALL=C.UTF-8), om een geweigerd wachtwoord te herkennen."""
    if code == 0:
        return t(f"{naam} is verwijderd.", f"{naam} has been removed."), "goed"
    if any(w in (uit or "").lower() for w in ("not authorized", "not allowed", "authentication", "authoriz")):
        return (t(f"{naam} verwijderen mag alleen met het wachtwoord van een beheerder.",
                  f"Removing {naam} needs an administrator's password."), "fout")
    return t(f"{naam} verwijderen lukte niet. Probeer het nog eens.",
             f"Removing {naam} did not work. Please try again."), "fout"


def vraag_verwijderen(ouder, naam: str) -> bool | None:
    """Eerst vragen (de BugOS-vraag; Enter doet niets, want weg is weg) (U464).

    Geeft None als je op Annuleren drukt, anders of je bestanden van de app (inloggen, instellingen) ook weg
    moeten (het vinkje, standaard uit)."""
    # Pas hier importeren: bugos_shell heeft een venster nodig, en deze module wordt ook zonder venster gebruikt.
    import bugos_shell
    from PySide6.QtWidgets import QCheckBox, QDialog

    vraag = bugos_shell.VraagDialoog(ouder, t("Verwijderen?", "Remove?"),
                                     t("{} van deze computer verwijderen?", "Remove {} from this computer?").format(naam),
                                     t("Verwijderen", "Remove"), enter_is_nee=True)
    vraag.vinkje = QCheckBox(t("Ook de instellingen en bestanden van deze app weggooien",
                               "Also delete this app's settings and files"))
    lay = vraag.layout()
    lay.insertWidget(lay.count() - 2, vraag.vinkje)   # onder de vraag, boven de knoppen
    if vraag.exec() != QDialog.DialogCode.Accepted:
        return None
    return vraag.vinkje.isChecked()


def app_icoon(app_id: str):
    """Het pictogram van een app: uit Flathub's lijst, uit BugOS zelf (store-icons) of uit het thema."""
    from PySide6.QtGui import QIcon, QPixmap

    for map_ in ICOON_MAPPEN:
        for ext in (".png", ".svg"):
            bestand = map_ / f"{app_id}{ext}"
            if bestand.is_file():
                return QIcon(str(bestand)) if ext == ".svg" else QIcon(QPixmap(str(bestand)))
    if QIcon.hasThemeIcon(app_id):
        return QIcon.fromTheme(app_id)
    return QIcon.fromTheme(THEMA_NAMEN.get(app_id, app_id), QIcon.fromTheme("application-x-executable"))


# ---------------------------------------------------------------- Advanced options: Terminate, Repair, Reset
# Where Windows 11 has them (Settings > Apps > Installed apps > ... > Advanced options). Terminate works for every
# kind of app in My apps; Repair and Reset only for Flatpak apps: a Windows program shares one Wine folder with the
# others and an AppImage keeps no data folder of its own, so there is nothing of just that app to reinstall or reset.

def log(message: str) -> None:
    """One line for the journal (journalctl -t bugos-apps); never on screen."""
    try:
        syslog.openlog("bugos-apps", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_INFO, message)
    except OSError:
        pass


def app_data(app_id: str) -> Path:
    """Where a Flatpak app keeps its settings and data for this account."""
    return Path.home() / ".var" / "app" / app_id


def flatpak_c(*args: str, timeout: int = 20) -> tuple[int, str]:
    """flatpak in English (LC_ALL=C, which also overrides LANGUAGE): we read what it says, and in a Dutch session
    'is not running' reads 'draait niet'."""
    return draai("env", "LC_ALL=C", "flatpak", *args, timeout=timeout)


def flatpak_install_info(app_id: str) -> dict | None:
    """{'installation': 'system' or 'user', 'origin': remote} of an installed Flatpak app, or None."""
    if not APP_ID.match(app_id or "") or not bestaat("flatpak"):
        return None
    code, uit = flatpak_c("list", "--app", "--columns=application,installation,origin", timeout=20)
    if code != 0:
        return None
    for regel in uit.splitlines():
        delen = [d.strip() for d in regel.split("\t")]
        if len(delen) >= 3 and delen[0] == app_id and delen[1] in ("system", "user") and delen[2]:
            return {"installation": delen[1], "origin": delen[2]}
    return None


def repair_args(app_id: str, info: dict | None = None) -> list[str]:
    """The flatpak arguments that repair one app: install it again from where it came from, in the same
    installation ('flatpak install --reinstall'). [] when the app is not installed or the id is not valid."""
    info = info if info is not None else flatpak_install_info(app_id)
    if not APP_ID.match(app_id or "") or not info:
        return []
    origin = info.get("origin", "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", origin) or info.get("installation") not in ("system", "user"):
        return []
    return ["install", "--reinstall", f"--{info['installation']}", "-y", origin, app_id]


def repair(app_id: str) -> bool:
    """Repair goes through the Store's queue (one flatpak at a time, with progress, Try again): ask the Store."""
    if not APP_ID.match(app_id or ""):
        return False
    return start("bugos-store", "--reinstall", app_id)


def _own_processes():
    """(pid, argv, environ) of every process of this user."""
    for p in Path(os.environ.get("BUGOS_PROC", "/proc")).iterdir():
        if not p.name.isdigit():
            continue
        try:
            if p.stat().st_uid != os.getuid():
                continue
            argv = (p / "cmdline").read_bytes().split(b"\0")
            try:
                env = (p / "environ").read_bytes().split(b"\0")
            except OSError:
                env = []
        except OSError:
            continue
        yield int(p.name), [a.decode(errors="replace") for a in argv if a], \
            [e.decode(errors="replace") for e in env if e]


def appimage_processes(path: str | Path) -> list[int]:
    """The processes of one AppImage: the AppImage runtime sets APPIMAGE=<its file> for everything it starts."""
    path = str(path)
    uit = []
    for pid, argv, env in _own_processes():
        if pid == os.getpid():
            continue
        if f"APPIMAGE={path}" in env or (argv and argv[0] == path):
            uit.append(pid)
    return uit


def folder_processes(folder: str | Path) -> list[int]:
    """The processes of a program installed from a downloaded archive: their program is inside its folder."""
    root = os.path.realpath(folder) + "/"
    proc = Path(os.environ.get("BUGOS_PROC", "/proc"))
    uit = []
    for pid, argv, _env in _own_processes():
        if pid == os.getpid():
            continue
        try:
            exe = os.path.realpath(os.readlink(proc / str(pid) / "exe"))
        except OSError:
            exe = ""
        if exe.startswith(root) or (argv and os.path.realpath(argv[0]).startswith(root)):
            uit.append(pid)
    return uit


def terminate(app: dict) -> str:
    """Terminate: stop the app and everything it started, now. 'stopped', 'not_running' or 'failed'.

    Flatpak: 'flatpak kill <id>'. AppImage: its processes (SIGTERM). Windows program: every Windows program, since
    they share one Wine folder ('wineserver -k'), as the dialog says."""
    soort = app.get("soort", "flatpak")
    if soort == "flatpak":
        app_id = app.get("id", "")
        if not APP_ID.match(app_id) or not bestaat("flatpak"):
            return "failed"
        code, uit = flatpak_c("kill", app_id, timeout=20)
        if code == 0:
            log(f"terminated {app_id}")
            return "stopped"
        if "not running" in uit.lower():
            return "not_running"
        log(f"flatpak kill {app_id} failed: {uit.strip()[-300:]}")
        return "failed"
    if soort in ("appimage", "download"):
        pad = app.get("pad")
        pids = (appimage_processes(pad) if soort == "appimage" else folder_processes(pad)) if pad else []
        if not pids:
            return "not_running"
        import signal
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        log(f"terminated {soort} {app.get('sleutel', '')}, {len(pids)} processes")
        return "stopped"
    if soort == "windows":
        import bugos_windows
        if not bugos_windows._wine_processen():
            return "not_running"
        if not bestaat("wineserver"):
            return "failed"
        try:
            r = subprocess.run(["wineserver", "-k"], env=bugos_windows.omgeving(), stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return "failed"
        log("terminated all Windows programs")
        return "stopped" if r.returncode in (0, 1) else "failed"
    return "failed"


def reset(app_id: str) -> bool:
    """Reset: stop the app, then move its settings and data for this account (~/.var/app/<id>) to the trash, so it
    starts like the first time. The trash, not gone for good: a mistake can still be undone in Files. True when
    there is nothing left of its data (also when it had none)."""
    if not APP_ID.match(app_id or ""):
        return False
    if bestaat("flatpak"):
        flatpak_c("kill", app_id, timeout=20)   # not running: flatpak says so, and that is fine
    data = app_data(app_id)
    if not data.exists():
        log(f"reset {app_id}: no data")
        return True
    if not bestaat("gio"):
        log(f"reset {app_id}: gio missing")
        return False
    code, uit = draai("gio", "trash", "--", str(data), timeout=120)
    if code != 0 or data.exists():
        log(f"reset {app_id} failed: gio trash exit {code}")
        return False
    log(f"reset {app_id}: data moved to trash")
    return True
