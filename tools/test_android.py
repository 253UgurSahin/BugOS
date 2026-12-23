#!/usr/bin/env python3
"""Test van Android-apps (bugos-android, bugos_android.py, bugos_fdroid.py, bugos-android-root en de pagina
Android-apps in de Winkel), met een nagemaakte Waydroid en een nagemaakte appwinkel F-Droid.

De nep-waydroid doet wat de echte van Fedora doet (nagekeken in de broncode van Waydroid 1.6.3 en het RPM
waydroid-1.6.3-1.fc44):
  - 'init' zonder -c en -v schrijft "ERROR: You must provide 'System OTA' and 'Vendor OTA' URLs.", doet niets en stopt
    met code 0 (Fedora haalt de standaardadressen weg). Dat was de fout achter 'ik zette Android klaar en het vraagt
    weer om mijn wachtwoord'; een test die altijd slaagt (zoals de vorige nep-waydroid), zag dat nooit;
  - met -c en -v: de echte voortgangsregels ('\\r[Downloading]  12.00 MB/847.45 MB ...' zonder \\n, 'Validating
    system image', 'Extracting to ...'), dan waydroid.cfg (de [properties] blijven) en rootfs, en waydroid_base.prop
    met de [properties] erin (make_base_props); 'upgrade -o' schrijft die opnieuw;
  - 'app install' en 'app remove' geven altijd code 0, ook als Android weigert; de starters
    (waydroid.<pakket>.desktop) komen en gaan zoals bij Waydroid (de ingebouwde apps verborgen, NoDisplay).
De nep-F-Droid is een echte kleine repo met een eigen sleutel (die maakt de test zelf met openssl): entry.jar
ondertekend zoals bij F-Droid, index-v2.json (ingepakt met gzip als de vraag dat wil), APK's en pictogrammen, via een
webserver op 127.0.0.1. pkexec, id, systemctl, firewall-cmd, busctl en flatpak zijn ook nep.

Wat we nagaan:
  - de stand, en de voortgang (Voortgang) op echte regels van Waydroid, en de meldingen bij een fout;
  - het beheerdersdeel: geeft -c en -v mee, gelooft code 0 niet (NIET-KLAAR), elke app een eigen venster in
    waydroid_base.prop, nog eens klaarzetten downloadt niet opnieuw, een dichte pijp breekt niets af (SIGPIPE),
    één tegelijk (het slot), en verwijderen gooit alleen de map van Waydroid weg;
  - bugos-android klaarzetten: al-klaar en al-bezig zonder pkexec, en anders precies één keer pkexec;
  - F-Droid: de echte entry.jar van F-Droid klopt met de meegeleverde sleutel; een andere sleutel, een veranderd
    bestand, een verkeerde index of APK en een oudere lijst tellen niet; de keuze per app (processor, ondertekenaar,
    Android-versie, geen bèta); de catalogus en de pictogrammen;
  - bugos-android haal en weg (met de echte controle of de app er is of weg is), installeer, fdroid;
  - het venster Android-apps (de standen en knoppen, klaarzetten met voortgang, een .apk, F-Droid, verwijderen);
  - de Winkel, pagina Android-apps: klaarzetten op de pagina zelf met de voortgang, één keer pkexec, daarna de lijst;
    Installeren, Openen, Verwijderen; 'Werkt niet op deze pc'; wachten met sluiten; terugkomen ververst;
  - de starters (Waydroid's eigen starter verborgen) en build.sh.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_android.py
"""

from __future__ import annotations

import base64
import configparser
import fcntl
import gzip
import hashlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
ROOT_HULP = ROOT / "system_files" / "usr" / "libexec" / "bugos-android-root"
ANDROID_DATA = ROOT / "system_files" / "usr" / "share" / "bugos" / "android"
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-android-"))
THUIS = TMP / "thuis"
THUIS.mkdir()
NEP = TMP / "nep"
NEP.mkdir()
DATA = TMP / "var" / "waydroid"
STAAT = TMP / "staat"   # wat de nep-waydroid onthoudt (en hoe hij zich gedraagt: bestanden met een naam)
STAAT.mkdir()
RUN = TMP / "run"       # XDG_RUNTIME_DIR: daar komt het slot van bugos-android klaarzetten
RUN.mkdir(mode=0o700)
LOG = TMP / "log"
ROOT_SLOT = TMP / "root-slot.lock"
os.environ.update({
    "HOME": str(THUIS), "XDG_CACHE_HOME": str(THUIS / ".cache"), "XDG_DATA_HOME": str(THUIS / ".local" / "share"),
    "XDG_CONFIG_HOME": str(THUIS / ".config"), "XDG_RUNTIME_DIR": str(RUN),
    "BUGOS_WAYDROID": str(NEP / "waydroid"), "BUGOS_WAYDROID_DATA": str(DATA), "NEP_STAAT": str(STAAT),
    "NEP_LOG": str(LOG), "NEP_DATA": str(DATA), "NEP_ROOT_HULP": str(ROOT_HULP),
    "BUGOS_ANDROID_ROOT_SLOT": str(ROOT_SLOT), "BUGOS_ANDROID_LOGBOEK": str(TMP / "android.log"),
    # Hoe lang er gekeken wordt of een app er echt is of echt weg is (echt: een minuut; hier kort).
    "BUGOS_ANDROID_WACHT_S": "2",
    "BUGOS_ANDROID_DATA": str(ANDROID_DATA), "BUGOS_MEERDERE": "1", "LC_ALL": "nl_NL.UTF-8",
    "no_proxy": "127.0.0.1,localhost", "NO_PROXY": "127.0.0.1,localhost",
    "PATH": f"{NEP}:{os.environ.get('PATH', '/usr/bin:/bin')}",
})
for _weg in ("LANGUAGE", "BUGOS_FDROID_URL", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD",
             "BUGOS_WINKEL_GEEN_VERVERS", "PYTHONUNBUFFERED", "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
             "PKEXEC_UID"):
    os.environ.pop(_weg, None)

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


def nep(naam: str, inhoud: str, taal: str = "bash") -> None:
    p = NEP / naam
    p.write_text(("#!/usr/bin/bash\n" if taal == "bash" else f"#!{sys.executable}\n") + inhoud)
    p.chmod(0o755)


# ============================================================================================ nep-waydroid ===
# In Python (de echte is ook Python): zo kan hij de configuratie lezen zoals Waydroid (configparser) en de
# voortgang precies zo schrijven (print met end=" " en \r). Wat hij doet, komt in het logboek (NEP_LOG).
nep("waydroid", r'''
import configparser, os, sys, time, zipfile
from pathlib import Path
STAAT = Path(os.environ["NEP_STAAT"]); DATA = Path(os.environ["NEP_DATA"])
APPS = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications"
ICONEN = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "waydroid" / "data" / "icons"
with open(os.environ["NEP_LOG"], "a") as f:
    f.write("waydroid " + " ".join(sys.argv[1:]) + "\n")
    if sys.argv[1:2] == ["init"]:
        # Zette het hulpje PYTHONUNBUFFERED (pkexec haalt het weg)? Dan kwam de voortgang meteen door.
        f.write("PYTHONUNBUFFERED=" + os.environ.get("PYTHONUNBUFFERED", "") + "\n")
args = sys.argv[1:]
aan = (STAAT / "aan").exists()
TRAAG = float((STAAT / "traag").read_text()) if (STAAT / "traag").exists() else 0.0
SYSTEEM = {"com.android.settings": "Instellingen"}   # een ingebouwde app van Android (verborgen in het startmenu)


def log(bericht):
    print(time.strftime("[%H:%M:%S] ") + bericht, file=sys.stderr, flush=True)


def starter(pakket, naam, verborgen=False):
    APPS.mkdir(parents=True, exist_ok=True)
    (APPS / f"waydroid.{pakket}.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=" + naam + "\nExec=waydroid app launch " + pakket + "\n"
        "Icon=" + str(ICONEN / (pakket + ".png")) + "\nCategories=X-WayDroid-App;\nActions=app-settings;\n"
        + ("NoDisplay=true\n" if verborgen else ""))


def eigenschappen():
    """make_base_props: de [properties] uit waydroid.cfg komen in waydroid_base.prop."""
    cfg = configparser.ConfigParser()
    cfg.read(DATA / "waydroid.cfg")
    regels = ["ro.adb.secure=1", "ro.hardware.gralloc=gbm"]
    if cfg.has_section("properties"):
        regels += [k + "=" + v for k, v in cfg.items("properties")]
    (DATA / "waydroid_base.prop").write_text("\n".join(regels) + "\n")


def download(soort, mb):
    log("Downloading https://sourceforge.net/projects/waydroid/files/images/" + soort + "/waydroid_x86_64/"
        "lineage-20.0-20260927-" + ("VANILLA" if soort == "system" else "MAINLINE") + "-waydroid_x86_64-" + soort
        + ".zip/download")
    for i in range(1, 6):
        print("\r[Downloading] " + str(round(mb * i / 5, 2)).rjust(len(str(mb))) + " MB/" + str(mb)
              + " MB       5.21 MB/s(approx.)", end=" ", flush=True)
        time.sleep(TRAAG)


if args[:1] == ["status"]:
    if aan:
        print("Session:\tRUNNING\nContainer:\tRUNNING")
    else:
        print("Session:\tSTOPPED\nVendor type:\tMAINLINE")
elif args[:2] == ["session", "start"]:
    if not (STAAT / "start-niet").exists():
        (STAAT / "aan").touch()
        # Zoals user_manager bij elke start: een starter voor elke app (de ingebouwde verborgen).
        # The real one writes them once Android itself is up: seconds after 'status' says RUNNING (up-after).
        if (STAAT / "up-after").exists():
            session = (STAAT / "aan").stat().st_mtime_ns
            time.sleep(float((STAAT / "up-after").read_text()))
            if not (STAAT / "aan").exists() or (STAAT / "aan").stat().st_mtime_ns != session:
                sys.exit(0)   # stopped in the meantime
        for p, n in SYSTEEM.items():
            starter(p, n, verborgen=True)
        for f in STAAT.glob("app.*"):
            starter(f.name[4:], f.read_text())
elif args[:2] == ["session", "stop"]:
    (STAAT / "aan").unlink(missing_ok=True)
elif args[:2] == ["app", "list"]:
    if not aan:
        log("WayDroid session is stopped")
        sys.exit(0)
    if (STAAT / "up-after").exists():   # nothing answers before Android is halfway
        time.sleep(max(0, (STAAT / "aan").stat().st_mtime + float((STAAT / "up-after").read_text()) / 2 - time.time()))
    for p, n in list(SYSTEEM.items()) + [(f.name[4:], f.read_text()) for f in sorted(STAAT.glob("app.*"))]:
        print("Name: " + n + "\npackageName: " + p + "\ncategories:\n\tandroid.intent.category.LAUNCHER")
elif args[:2] == ["app", "install"]:
    if not aan:
        log("WayDroid session is stopped")
        sys.exit(0)
    if (STAAT / "disk-full").exists():   # it copies the app to Android's folder first, and that fails
        log("ERROR: [Errno 28] No space left on device")
        sys.exit(1)
    naam = Path(args[2]).stem
    pakket = "org.voorbeeld." + naam
    try:   # een APK uit de nep-F-Droid zegt in 'nep-manifest' wie hij is
        with zipfile.ZipFile(args[2]) as z:
            gegevens = dict(r.split("=", 1) for r in z.read("nep-manifest").decode().splitlines() if "=" in r)
            pakket, naam = gegevens["pakket"], gegevens["naam"]
    except (OSError, KeyError, zipfile.BadZipFile):
        pass
    if "kapot" in naam:
        print("Failure [INSTALL_FAILED_NO_MATCHING_ABIS]")
        sys.exit(0)
    if "stil" in naam or (STAAT / ("weiger." + pakket)).exists():
        sys.exit(0)   # Android weigert, en waydroid zegt niets (app_manager.install negeert de uitkomst)
    (STAAT / ("app." + pakket)).write_text(naam)
    starter(pakket, naam)
elif args[:2] == ["app", "remove"]:
    if not aan:
        log("WayDroid session is stopped")
        sys.exit(0)
    if (STAAT / "weiger-weg").exists():
        sys.exit(0)   # niet weg, en toch code 0
    (STAAT / ("app." + args[2])).unlink(missing_ok=True)
    (APPS / ("waydroid." + args[2] + ".desktop")).unlink(missing_ok=True)
elif args[:2] == ["app", "launch"]:
    pass
elif args[:1] == ["init"]:
    kanaal = {"-c": "", "-v": ""}
    for i, a in enumerate(args):
        if a in kanaal and i + 1 < len(args):
            kanaal[a] = args[i + 1]
    if (DATA / "waydroid.cfg").is_file() and (DATA / "rootfs").is_dir():
        log("Already initialized")
    if not kanaal["-c"] or not kanaal["-v"]:
        # Fedora: de standaardadressen zijn leeg. Niets gedaan, en toch code 0.
        log("ERROR: You must provide 'System OTA' and 'Vendor OTA' URLs.")
        sys.exit(0)
    modus = (STAAT / "init").read_text().strip() if (STAAT / "init").exists() else ""
    if modus == "niets":
        sys.exit(0)
    if modus == "net":
        log("ERROR: Failed to get system OTA channel: " + kanaal["-c"] + "/lineage/waydroid_x86_64/VANILLA.json, error: -2")
        log("See also: <https://github.com/waydroid>")
        sys.exit(1)
    cfg = configparser.ConfigParser()
    cfg.read(DATA / "waydroid.cfg")
    if not cfg.has_section("waydroid"):
        cfg.add_section("waydroid")
    cfg.set("waydroid", "arch", "x86_64")
    cfg.set("waydroid", "images_path", "/var/lib/waydroid/images")
    cfg.set("waydroid", "system_ota", kanaal["-c"] + "/lineage/waydroid_x86_64/VANILLA.json")
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / "waydroid.cfg", "w") as f:
        cfg.write(f)
    download("system", 847.45)
    if modus == "hash":
        log("ERROR: Downloaded system image hash doesn't match, expected: 0535527")
        sys.exit(1)
    log("Validating system image")
    log("Extracting to /var/lib/waydroid/images")
    download("vendor", 189.82)
    log("Validating vendor image")
    log("Extracting to /var/lib/waydroid/images")
    (DATA / "rootfs").mkdir(exist_ok=True)
    eigenschappen()
elif args[:2] == ["upgrade", "-o"]:
    eigenschappen()
''', taal="python")
nep("systemctl", 'echo "systemctl $*" >> "$NEP_LOG"\n')
nep("firewall-cmd", 'echo "firewall-cmd $*" >> "$NEP_LOG"\n')
# Mounts that Waydroid left behind (the file 'mounted'), and that will not go either (the file 'busy'). As the real one,
# rm --one-file-system does not go into a mount, says so and ends with code 1.
nep("findmnt", '''echo /
[ -f "$NEP_STAAT/mounted" ] && printf '%s\n' "$NEP_DATA/rootfs" "$NEP_DATA/rootfs/vendor"
echo /home
''')
nep("umount", '''echo "umount $*" >> "$NEP_LOG"
[ -f "$NEP_STAAT/busy" ] || /usr/bin/rm -f "$NEP_STAAT/mounted"
''')
nep("rm", '''if [ -f "$NEP_STAAT/mounted" ] && [ "${2:-}" = --one-file-system ]; then
    find "$3" -mindepth 1 -maxdepth 1 ! -name rootfs -exec /usr/bin/rm -rf {} +
    echo "rm: skipping '$3/rootfs', since it's on a different device" >&2
    exit 1
fi
exec /usr/bin/rm "$@"
''')
nep("id", 'if [ "${1:-}" = -u ]; then echo 0; else /usr/bin/id "$@"; fi\n')
# pkexec: alleen het echte beheerdersdeel, en dan het exemplaar uit deze map. Elke keer staat in het logboek: zo tellen
# we hoe vaak er om je wachtwoord gevraagd zou zijn.
nep("pkexec", '''echo "pkexec $*" >> "$NEP_LOG"
[ -f "$NEP_STAAT/geen-toestemming" ] && exit 126
[ "$1" = /usr/libexec/bugos-android-root ] || exit 127
shift
exec bash "$NEP_ROOT_HULP" "$@"
''')
# De Winkel vraagt NetworkManager of de verbinding per MB kost (niet), en kan flatpak starten (doet hier niets).
nep("busctl", '''case "$*" in
  *Metered*) echo "u 4" ;;
  *Active*) echo "b true" ;;
  *) exit 1 ;;
esac
''')
nep("flatpak", 'exit 0\n')


def log() -> str:
    return LOG.read_text() if LOG.exists() else ""


def pkexecs() -> int:
    return log().count("pkexec ")


def apk(naam: str, groot: int = 2048, echt: bool = True) -> Path:
    p = TMP / naam
    p.write_bytes((b"PK\x03\x04" if echt else b"MZ\x00\x00") + b"\x00" * groot)
    return p


def schoon_android() -> None:
    """Android weer helemaal 'niet klaargezet', zonder apps (tussen de onderdelen van de test)."""
    shutil.rmtree(DATA, ignore_errors=True)
    for f in STAAT.iterdir():
        f.unlink()
    for f in (THUIS / ".local" / "share" / "applications").glob("waydroid.*.desktop"):
        f.unlink()


def staat(naam: str, inhoud: str = "") -> None:
    (STAAT / naam).write_text(inhoud)


sys.path.insert(0, str(PY))
import bugos_android as a  # noqa: E402

# ================================================================================================== de stand ===
os.environ["BUGOS_WAYDROID"] = str(TMP / "bestaat-niet")
a.WAYDROID = os.environ["BUGOS_WAYDROID"]
klopt(a.status() == "geen" and a.status_snel() == "geen", "zonder Waydroid: 'geen'")
os.environ["BUGOS_WAYDROID"] = str(NEP / "waydroid")
a.WAYDROID = os.environ["BUGOS_WAYDROID"]
klopt(a.status() == "niet-klaar" and a.status_snel() == "niet-klaar", "met Waydroid, nog niet klaargezet: 'niet-klaar'")
klopt(a.installeer(str(apk("vroeg.apk")))[1] == "niet-klaar", "installeren vóór het klaarzetten: 'niet-klaar'")

# =========================================================================== de voortgang (Voortgang) ===
# Echte regels zoals Waydroid 1.6.3 ze schrijft (http.py, images.py), met het hulpje eromheen.
ECHT = ("STAP voorbereiden\n"
        "[18:40:01] Downloading https://sourceforge.net/projects/waydroid/files/images/system/lineage/waydroid_x86_64/"
        "lineage-20.0-20260927-VANILLA-waydroid_x86_64-system.zip/download\n"
        "\r[Downloading]   12.0 MB/847.45 MB       5.21 MB/s(approx.) "
        "\r[Downloading] 382.12 MB/847.45 MB       5.21 MB/s(approx.) ")
v = a.Voortgang()
klopt(v.stap == "toestemming" and v.procent == 0 and "wachtwoord" in a.voortgang_tekst(v),
      "voortgang: vóór de eerste regel 'Wachten op je wachtwoord…'")
v.voeg(ECHT[:10])
klopt(v.stap == "toestemming", "voortgang: een halve regel telt nog niet")
v.voeg(ECHT[10:])
_tekst = a.voortgang_tekst(v)
klopt(v.stap == "downloaden" and v.deel == 1 and v.mb == (382.12, 847.45) and 30 <= v.procent <= 36
      and "382 van 847 MB" in _tekst and "deel 1 van 2" in _tekst and "nog ongeveer" in _tekst,
      f"voortgang: downloaden deel 1, 382 van 847 MB, {v.procent}% van het geheel, met hoe lang nog ({_tekst!r})")
_voor = v.procent
v.voeg("\r[Downloading] 847.45 MB/847.45 MB       5.21 MB/s(approx.) [18:45:00] Validating system image\n")
klopt(v.stap == "controleren" and v.deel == 1 and v.procent >= _voor,
      f"voortgang: de logregel direct achter de laatste downloadregel wordt gezien (controleren, {v.procent}%)")
v.voeg("[18:45:10] Extracting to /var/lib/waydroid/images\n"
       "[18:45:30] Downloading https://sourceforge.net/projects/waydroid/files/images/vendor/waydroid_x86_64/"
       "lineage-20.0-20261022-MAINLINE-waydroid_x86_64-vendor.zip/download\n"
       "\r[Downloading]  94.91 MB/189.82 MB      812.5 kB/s(approx.) ")
klopt(v.stap == "downloaden" and v.deel == 2 and 82 <= v.procent <= 90 and "deel 2 van 2" in a.voortgang_tekst(v),
      f"voortgang: deel 2 (vendor), de balk gaat verder en nooit terug ({v.procent}%)")
v.voeg("\r[Downloading] 189.82 MB/189.82 MB  1.0 MB/s(approx.) [18:47:00] Validating vendor image\n"
       "[18:47:05] Extracting to /var/lib/waydroid/images\nSTAP instellen\n")
klopt(v.stap == "instellen" and 97 <= v.procent < 100 and v.bezig, f"voortgang: instellen ({v.procent}%)")
v.voeg("KLAAR\n")
klopt(v.stap == "klaar" and v.procent == 100 and not v.bezig, "voortgang: KLAAR is 100%")
v = a.voortgang("STAP voorbereiden\n[12:00:00] ERROR: Failed to get system OTA channel: https://ota.waydro.id/system/"
                "lineage/waydroid_x86_64/VANILLA.json, error: -2\nNIET-KLAAR Failed to get system OTA channel\n")
_m = a.klaarzet_melding(1, v)
klopt(v.stap == "mislukt" and "OTA channel" in v.fout and "internet" in _m[0] and _m[1] == "fout",
      f"voortgang: geen verbinding: de foutregel wordt bewaard, en de melding vraagt naar internet ({_m[0]!r})")
_m = a.klaarzet_melding(1, a.voortgang("[12:00:00] ERROR: Downloaded system image hash doesn't match, expected: x\n"))
klopt("beschadigd" in _m[0], f"voortgang: een kapotte download: 'beschadigd' ({_m[0]!r})")
klopt(a.klaarzet_melding(126, a.Voortgang())[1] == "let_op" and "wachtwoord" in a.klaarzet_melding(126, a.Voortgang())[0]
      and "Error executing" in a.klaarzet_melding(127, a.voortgang("Error executing command as another user\n"))[0]
      and "Werk BugOS bij" in a.klaarzet_melding(3, a.Voortgang())[0]
      and a.klaarzet_melding(4, a.voortgang("al-bezig\n"))[1] == "info",
      "voortgang: de meldingen bij geen toestemming (126), pkexec stuk (127), hulpje weg (3) en al bezig (4)")

# ===================================================================================== het beheerdersdeel ===
schoon_android()
# Eerst: de nep-waydroid doet echt wat Fedora's waydroid doet zonder -c en -v. Zo zag de oude BugOS het nooit.
r = subprocess.run([str(NEP / "waydroid"), "init", "-s", "VANILLA"], capture_output=True, text=True)
klopt(r.returncode == 0 and "You must provide" in r.stderr and not (DATA / "rootfs").exists(),
      "nep-waydroid zoals Fedora: init zonder -c/-v doet niets, met code 0 (de oude fout)")


def hulp(*args: str, umask: int = -1, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(ROOT_HULP), *args], capture_output=True, text=True,
                          env={**os.environ, **env}, timeout=120, umask=umask)


LOG.write_text("")
r = hulp("klaarzetten")
klopt(r.returncode == 0 and r.stdout.strip().endswith("KLAAR") and a.is_klaar(),
      f"klaarzetten lukt en Android staat er echt ({r.stdout[-60:]!r} {r.stderr[-80:]!r})")
klopt("waydroid init -s VANILLA -c https://ota.waydro.id/system -v https://ota.waydro.id/vendor" in log(),
      "klaarzetten: met de officiële downloadkanalen van Waydroid, zonder Google (init -s VANILLA -c ... -v ...)")
klopt("PYTHONUNBUFFERED=1" in log(), "klaarzetten: Waydroid schrijft zijn voortgang meteen door (PYTHONUNBUFFERED)")
klopt("STAP voorbereiden" in r.stdout and "[Downloading]" in r.stdout and "Validating system image" in r.stdout
      and "STAP instellen" in r.stdout, "klaarzetten: de voortgang en de stappen komen naar buiten (voor de balk)")
cfg = configparser.ConfigParser()
cfg.optionxform = str
cfg.read(DATA / "waydroid.cfg")
_prop = (DATA / "waydroid_base.prop").read_text()
klopt(cfg.get("properties", "persist.waydroid.multi_windows", fallback="") == "true"
      and "persist.waydroid.multi_windows=true" in _prop and cfg.get("waydroid", "arch") == "x86_64",
      "klaarzetten: elke app een eigen venster, en dat staat echt in waydroid_base.prop (vóór init gezet)")
klopt("firewall-cmd --permanent --zone=trusted --add-interface=waydroid0" in log(),
      "klaarzetten: de firewall laat het netwerk van Android door (alleen waydroid0)")
klopt("systemctl enable --now waydroid-container.service" in log(), "klaarzetten: de Android-dienst aan")
klopt(a.status() == "uit", "na het klaarzetten: 'uit' (klaar, Android draait nog niet)")
klopt("Validating system image" in (TMP / "android.log").read_text(), "klaarzetten: het logboek van Waydroid blijft")
# Nog eens klaarzetten: niets opnieuw downloaden, wel alles nalopen. Is de eigenschap weg, dan 'upgrade -o'.
LOG.write_text("")
r = hulp("klaarzetten")
klopt(r.returncode == 0 and "KLAAR" in r.stdout and "waydroid init" not in log() and "upgrade" not in log()
      and "systemctl enable --now waydroid-container.service" in log(),
      "nog eens klaarzetten: geen tweede download, wel de dienst en de firewall")
cfg.remove_option("properties", "persist.waydroid.multi_windows")
with open(DATA / "waydroid.cfg", "w") as _f:
    cfg.write(_f)
(DATA / "waydroid_base.prop").write_text("ro.adb.secure=1\n")
LOG.write_text("")
r = hulp("klaarzetten")
klopt(r.returncode == 0 and "waydroid upgrade -o" in log()
      and "persist.waydroid.multi_windows=true" in (DATA / "waydroid_base.prop").read_text(),
      "nog eens klaarzetten zonder de eigenschap: 'upgrade -o' zet hem alsnog in waydroid_base.prop")
# B148: pkexec keeps the umask of the administrator, and /var/lib/waydroid is gone after Remove Android. A folder that
# only root can enter would hide Android from the window ("Setting up did not work", every time).
schoon_android()
r = hulp("klaarzetten", umask=0o077)
klopt(r.returncode == 0 and DATA.stat().st_mode & 0o777 == 0o755 and (DATA / "waydroid.cfg").stat().st_mode & 0o777 == 0o644,
      f"set-up with umask 077: everybody can see that Android is there ({oct(DATA.stat().st_mode & 0o777)})")
# Waydroid doet niets en zegt code 0 (zoals zonder kanalen op Fedora): dan NIET-KLAAR, en geen waydroid.cfg achterlaten.
schoon_android()
staat("init", "niets")
r = hulp("klaarzetten")
klopt(r.returncode == 1 and "NIET-KLAAR" in r.stdout and "KLAAR\n" not in r.stdout.replace("NIET-KLAAR", "")
      and not (DATA / "waydroid.cfg").exists() and not a.is_klaar(),
      f"waydroid zegt 0 maar deed niets: NIET-KLAAR (code 1), en geen halve waydroid.cfg ({r.stdout[-80:]!r})")
staat("init", "net")
r = hulp("klaarzetten")
klopt(r.returncode == 1 and "NIET-KLAAR Failed to get system OTA channel" in r.stdout,
      f"geen internet: NIET-KLAAR met de reden van Waydroid ({r.stdout.strip().splitlines()[-1][:80]!r})")
(STAAT / "init").unlink()
# Een dichte pijp (het venster dat meelas is dicht): het hulpje werkt toch af (SIGPIPE), de dienst gaat aan.
schoon_android()
staat("traag", "0.1")
LOG.write_text("")
p = subprocess.Popen(["bash", str(ROOT_HULP), "klaarzetten"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
p.stdout.read(10)
p.stdout.close()
p.wait(timeout=120)
klopt(a.is_klaar() and "systemctl enable --now waydroid-container.service" in log(),
      "klaarzetten met een dichte pijp: werkt toch helemaal af (SIGPIPE genegeerd), de dienst gaat aan")
(STAAT / "traag").unlink()
# Eén tegelijk: houdt iets het slot van het hulpje vast, dan 'al-bezig' (code 4), en er gebeurt niets.
schoon_android()
with open(ROOT_SLOT, "w") as _slot:
    fcntl.flock(_slot, fcntl.LOCK_EX)
    LOG.write_text("")
    r = hulp("klaarzetten")
klopt(r.returncode == 4 and r.stdout.strip() == "al-bezig" and "waydroid init" not in log(),
      "het hulpje: loopt er al een klaarzetten (het slot), dan 'al-bezig' (code 4) en verder niets")
klopt(ROOT_SLOT.stat().st_mode & 0o777 == 0o644,
      f"het slot van het hulpje is voor iedereen leesbaar (zodat de Winkel het ziet) ({oct(ROOT_SLOT.stat().st_mode)})")
nep_id = NEP / "id"
nep_id.rename(NEP / "id.uit")
r = hulp("klaarzetten")
(NEP / "id.uit").rename(nep_id)
klopt(os.geteuid() == 0 or r.returncode == 1, "het beheerdersdeel weigert zonder beheerder")
r = hulp("iets")
klopt(r.returncode == 2, "beheerdersdeel: een onbekende opdracht doet niets (code 2)")
r = hulp("verwijderen", BUGOS_WAYDROID_DATA=str(THUIS))
klopt(THUIS.exists() and r.returncode == 0, "verwijderen gooit alleen een map die 'waydroid' heet weg, nooit iets anders")
# B174: the data of the apps is in your home folder, but it belongs to Android's own user numbers, so only the part that runs
# as root can remove it. (getent is a stand-in: the home folder of this test, never the one of who runs it.)
nep("getent", '[ "$1" = passwd ] && echo "you:x:$2:$2::$HOME:/bin/bash"\n')
OWN = THUIS / ".local" / "share"
ELSEWHERE = TMP / "other-drive" / "waydroid"


def app_data(folder: Path) -> Path:
    """The data of an app, as Waydroid keeps it in <folder>."""
    (folder / "data" / "data" / "org.example.bank").mkdir(parents=True)
    (folder / "data" / "data" / "org.example.bank" / "accounts.db").write_text("x")
    return folder


app_data(OWN / "waydroid")
r = hulp("verwijderen", PKEXEC_UID=str(os.getuid() + 1))
klopt((OWN / "waydroid").exists(), "B174: a folder that is not of who asked stays")
r = hulp("verwijderen", PKEXEC_UID=str(os.getuid()))
klopt(r.returncode == 0 and not (OWN / "waydroid").exists() and OWN.is_dir(),
      f"B174: the part that runs as root removes the data of the apps in your home folder ({r.stderr[-80:]!r})")
shutil.rmtree(OWN / "waydroid", ignore_errors=True)
app_data(ELSEWHERE)
(OWN / "waydroid").symlink_to(ELSEWHERE)
r = hulp("verwijderen", PKEXEC_UID=str(os.getuid()))
klopt(r.returncode == 0 and (ELSEWHERE / "data" / "data").is_dir() and (OWN / "waydroid").is_symlink(),
      "B174: it never follows a link")
(OWN / "waydroid").unlink()
# B155: a part of Android that is still mounted goes too, and what cannot go is never called removed.
hulp("klaarzetten")
staat("mounted")
LOG.write_text("")
r = hulp("verwijderen")
klopt(r.returncode == 0 and r.stdout.strip() == "KLAAR" and not DATA.exists()
      and [x for x in log().splitlines() if x.startswith("umount")]
      == [f"umount -l {DATA}/rootfs/vendor", f"umount -l {DATA}/rootfs"],
      f"remove: what Waydroid left mounted is let go of, and nothing else is ({r.returncode}, {DATA.exists()}, {log()!r})")
hulp("klaarzetten")
staat("mounted")
staat("busy")
r = hulp("verwijderen")
klopt(r.returncode == 1 and r.stdout.strip() == "NIET-KLAAR" and (DATA / "rootfs").exists(),
      f"remove: a part that will not go: NIET-KLAAR and code 1, never KLAAR ({r.returncode}, {r.stdout.strip()!r})")
schoon_android()

# ============================================================================ bugos-android (de terminal) ===
# Een kopie die de modules uit deze map haalt (zoals in test_quarantaine.py); het venster en de Winkel starten deze
# kopie ook (de Winkel via 'bugos-android' in PATH).
BA = TMP / "bugos-android"
BA.write_text((BIN / "bugos-android").read_text(encoding="utf-8").replace("/usr/lib/bugos/python", str(PY)),
              encoding="utf-8")
BA.chmod(0o755)
nep("bugos-android", f'exec "{sys.executable}" "{BA}" "$@"\n')


def roep(*args: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(BA), *args], capture_output=True, text=True,
                          env={**os.environ, **env}, timeout=120)


schoon_android()
LOG.write_text("")
r = roep("klaarzetten")
klopt(r.returncode == 0 and a.is_klaar() and pkexecs() == 1 and "KLAAR" in r.stdout,
      f"terminal: klaarzetten vraagt precies één keer om je wachtwoord (pkexec {pkexecs()}x)")
LOG.write_text("")
r = roep("klaarzetten")
klopt(r.returncode == 0 and r.stdout.strip() == "al-klaar" and pkexecs() == 0,
      "terminal: Android staat al klaar: 'al-klaar', zonder pkexec (geen tweede wachtwoord)")
schoon_android()
LOG.write_text("")
with a.Slot() as _gelukt:
    r = roep("klaarzetten")
klopt(_gelukt and r.returncode == 4 and r.stdout.strip() == "al-bezig" and pkexecs() == 0,
      "terminal: loopt er al een klaarzetten (ander venster), dan 'al-bezig' (code 4), zonder pkexec")
with open(ROOT_SLOT, "w") as _slot:
    fcntl.flock(_slot, fcntl.LOCK_EX)
    klopt(a.bezig() and a.root_bezig(), "bezig(): ziet ook het hulpje dat doorloopt (zijn slot)")
    r = roep("klaarzetten")
klopt(r.returncode == 4 and r.stdout.strip() == "al-bezig" and pkexecs() == 0 and not a.bezig(),
      "terminal: loopt het hulpje nog (venster al dicht), dan ook 'al-bezig' zonder pkexec; daarna vrij")
staat("init", "niets")
r = roep("klaarzetten")
klopt(r.returncode == 1 and pkexecs() == 1 and "NIET-KLAAR" in r.stdout,
      "terminal: klaarzetten dat niets deed: code 1 (nooit 0), één pkexec")
(STAAT / "init").unlink()
staat("geen-toestemming")
klopt(roep("klaarzetten").returncode == 126, "terminal: geen toestemming: code 126")
(STAAT / "geen-toestemming").unlink()
r = roep("klaarzetten")
klopt(r.returncode == 0 and a.is_klaar(), "terminal: daarna lukt het wel")
klopt(roep("status").stdout.strip() == "uit", "terminal: status")
staat("mounted")
staat("busy")
_starter = THUIS / ".local/share/applications/waydroid.org.voorbeeld.Klok.desktop"
_starter.parent.mkdir(parents=True, exist_ok=True)
_starter.write_text("[Desktop Entry]\n")
r = roep("verwijderen")
klopt(r.returncode == 1 and not a.is_klaar() and not _starter.exists(),
      f"terminal: remove that leaves a part behind: code 1, and the apps are out of the start menu ({r.returncode})")
schoon_android()
roep("klaarzetten")

# ====================================================================== installeren en verwijderen (echt) ===
klopt(a.is_apk(str(apk("goed.apk"))) and not a.is_apk(str(apk("nep.apk", echt=False)))
      and not a.is_apk(str(apk("goed.zip"))) and not a.is_apk(str(TMP / "weg.apk")),
      "alleen een echt .apk-bestand telt (de naam, en van binnen een zip)")
klopt(a.installeer(str(apk("nep2.apk", echt=False))) == (False, "geen-apk"), "geen echte .apk: niet installeren")
staat("start-niet")
klopt(a.start(wacht_s=0.3, stap_s=0.05) is False, "start Android niet: niet eindeloos wachten")
(STAAT / "start-niet").unlink()
gelukt, naam = a.installeer(str(apk("Rekenmachine.apk")))
klopt(gelukt and naam == "Rekenmachine" and a.status() == "aan",
      f"installeren start Android eerst en geeft de naam van de nieuwe app ({gelukt}, {naam!r})")
klopt(a.apps().get("org.voorbeeld.Rekenmachine") == "Rekenmachine" and a.is_geinstalleerd("org.voorbeeld.Rekenmachine"),
      f"app list wordt gelezen, en de starter is er ({a.apps()})")
klopt(a.installeer(str(apk("kapot.apk"))) == (False, "mislukt"), "een app die niet kan (bijv. alleen ARM): 'mislukt'")
_t0 = time.monotonic()
klopt(a.installeer(str(apk("stil.apk"))) == (False, "mislukt") and time.monotonic() - _t0 < 15,
      "Android weigert zonder iets te zeggen (waydroid: code 0): toch 'mislukt', na even kijken (niet 'gelukt')")
# Al geïnstalleerd en bijgewerkt: telt alleen als Waydroid de starter opnieuw schreef.
_st = a.starter("org.voorbeeld.Rekenmachine")
_oud = _st.stat().st_mtime_ns
time.sleep(0.05)
gelukt, naam = a.installeer(str(apk("Rekenmachine.apk")), pakket="org.voorbeeld.Rekenmachine")
klopt(gelukt and _st.stat().st_mtime_ns != _oud, "een app opnieuw installeren (bijwerken): gelukt als Waydroid hem opnieuw meldt")
# B175: Android is off (as it normally is) and refuses the app. Waydroid writes the starters of all apps again at every start,
# a while after 'waydroid status' says RUNNING, and the first of them counted as the app that was installed.
staat("up-after", "2")
for _running, _what in ((False, "Android off"), (True, "Android started a moment ago")):
    a.stop()
    if _running:
        a.start(stap_s=0.05)
    _r = a.installeer(str(apk("stil.apk")), wacht_s=4)
    klopt(_r == (False, "mislukt"), f"B175: {_what}: an app that Android refuses is not installed ({_r})")
    a.stop()
    if _running:
        a.start(stap_s=0.05)
    _r = a.installeer(str(apk("Notities.apk")), wacht_s=4)
    klopt(_r == (True, "Notities"), f"B175: {_what}: a new app, with its own name ({_r})")
    a.verwijder_app("org.voorbeeld.Notities")
a.stop()
_r = a.installeer(str(apk("Rekenmachine.apk")), wacht_s=4)
klopt(_r == (True, "Rekenmachine"), f"B175: a newer version of an app you have, while Android was off: its own name ({_r})")
(STAAT / "up-after").unlink()
naam_, icoon_, zichtbaar_ = a.starter_info(a.starter("com.android.settings"))
klopt(not zichtbaar_ and a.starter_info(_st)[2] and "com.android.settings" in a.starters(),
      "starters: de ingebouwde apps van Android zijn verborgen (NoDisplay), je eigen apps niet")
staat("weiger-weg")
klopt(a.verwijder_app("org.voorbeeld.Rekenmachine") is False and a.is_geinstalleerd("org.voorbeeld.Rekenmachine"),
      "verwijderen dat niet lukt (waydroid zegt toch 0): 'mislukt', de app blijft")
(STAAT / "weiger-weg").unlink()
klopt(a.verwijder_app("org.voorbeeld.Rekenmachine") and not a.is_geinstalleerd("org.voorbeeld.Rekenmachine"),
      "verwijderen: echt weg (niet meer in app list, de starter weg)")
klopt(a.stop() and a.status() == "uit", "Android stoppen")
klopt(a.open_app("org.voorbeeld.Rekenmachine") and not a.open_app("--help") and not a.open_app("a;rm -rf /"),
      "een app openen: alleen een echte pakketnaam gaat naar waydroid")

# =================================================================================== F-Droid: de echte keten ===
import bugos_fdroid as f  # noqa: E402

ECHTE_SLEUTEL = ANDROID_DATA / "fdroid-repo.pem"
klopt(f.sleutel_klopt(ECHTE_SLEUTEL) and f.VINGERAFDRUK.startswith("43238d51"),
      "F-Droid: de meegeleverde sleutel is echt die van F-Droid (vingerafdruk 43:23:8D:51...)")
# De echte entry.jar van f-droid.org (opgehaald op 30-11-2026, 2,6 KB): hij klopt met de meegeleverde sleutel, via de
# hele keten (handtekening, .SF, MANIFEST.MF, entry.json). Zo weten we dat de controle ook de echte vorm aankan.
ECHTE_JAR = base64.b64decode("".join("""
UEsDBBQAAAAIAEazfF3rE3MGEgMAAJAHAAAKAAAAZW50cnkuanNvbnWV644bRRCFXyXybyBV1XXlH2/AK/Q1GOQF4RBFRPvu1FhZ
r43HY8nSdPXMfN19zqlvh8/H0zx/rqe/Dj9/QAsJQApwwR8+HL7Mv8/HP1+yUiCvHDnVr798mttUzrvjy5hf8+bb4aWettHDx8vQ
j1/op9/P+WDOOf9WSXSrzcAg97C2CtfZdK6C2GH5GM1jKo1wdhvdXBayeneaQm3VMqz1y9uO/27fMVGVwpojL/+cfq39j/ppnrMg
oPGao+O41vlClmsqORUViPWedZv08a6+Q73KmhXXIijWqtJEajCmwkpibMK9Vlgr6bUreHhZwE4daFodRjfUyM6KhR+okcE36o3F
8kXFipcnrNf6DmsJ2vhqoBLOKZPclvUBsRh0BQlAsAhbcsqi2Tq6DhFHEr/b4cR0N6FH1oLljTU80DBnPWG91ndYwUZMn5VnGyEM
q+eZxkY3qxacteNYtZeKvc1V1yRGAB5q2hvyuGUlFWaBR1bi+M7KGFjAMGSf9b2+w5o0uT+1ASMzFe01lhYIiKq5sykNynFMLQwt
ffDspL6g5vYuBMJb1s1jZjv7muZ4Y2XgpCnBT1iv9T3WBBhLNLH6cAAJwhWW4OgFUx/qNlslwG6zS7J3nWNQw6HT6E6voGx0SYL/
s8KVVREwd4KfaOC9vsOqZeSht3Qeps2oDIo8+SiKmlZZY+VKU8uY/krXzZaKrNSrzjmZl8YNaz5UhOIRNXPrDTUEU0Mp/ieo1/oO
aiPixgPaFpFmxdLgo3qT4tQ8l9Bbz9XUlEYL6FKoZRp06E1TNG3dhhcLitgDqpt+JxVMI2iYPwms9/pezDp5NGmCVaZ5XqGtVKu9
e5mUP46BW9IGj9QqGQxlGZ0yG2jcCkAESvrtgdSucSUsZUtigCek1/peBCgu8EohpWZDACFZlmhd62JT3c7ch2G1y18um9g7maTt
ZJDdkJaiBLLbD95IN0mxpHufkF7rO6SWdltTWvG5MkJjZDh65n5b2S5Hn5HNzLMpGI/ShbFjzb7gGt1qdZl3TYAp0+aBlJxfX1//
A1BLAwQUAAAICABGs3xdbKr79LMAAADOAAAAEwAAAE1FVEEtSU5GL0NJQVJBTkcuU0ZdzE0LgjAcgPG74HfYsYipWb5CBzNDKqsx
KOhm+bdmtNG2Sr994bHbw3P4UXblpX5JwAeQigkeo7HlmEYqodRQ4XnXDzRIeCUFq4amQfMEu56PF+wKSuOi5Kz+RYwymnmCKx48
SVjcaSuDsRuR9rwj6VKLY7t5rSaX8yk9gpiZhmlsywfECLiWndUowf/pGJG5kk1jgxPVzvP2ri/h3p60tLFHa88l266gn7XIV0nu
T3vxC1BLAwQUAAAICABGs3xdLchSWCUEAABGBQAAFAAAAE1FVEEtSU5GL0NJQVJBTkcuUlNBM2hidWLj1GrzaPvOy8jOtKCJ1dig
iVWfiZHRkN+Al40zoc2DMZWZhYmRlcGAG6GQcUETc5JBE3OcQROT2wJmJkYmJhYfz7MMIC1QNYysQC2FhtwGnGzMoSxswkyh3oYC
BnwgDocwe2hedl5+eZ6hoAE/SIRdmCM8tSQjtSipEqaIC6EIKsKNEJE0EAeJMAsLOGcmFiXmKbiX5pTkZaZmFxvIifMaGhiYGxkb
mhsaGJlEifMamxsaGVhAuQPhpCZGJeSAAYYlcxMjPwNQnIupiZGRYdqF0ic1jH4VSifmX6uvjFVWsNPqcP5qveTZxv3x+hceqU5u
Sj9/6vnvL/8ik93W7/rCzn974rf8PfeVPRbfVDEI0FD5wSq+MezXBg7OvSeeGe5fuf6K7gTX1fHXLvXOE+H6I8wwsVpy+7Ej9708
fT5+P+2VfIK32Cn1uun6ef6crvFOVcuigsPs2zebndKRvOTyZ/cy8V3ckk/zLnv941a12imnf1uo8OPOx4eVFdTfdiQtFPpQkKfs
88lsovfk2eenzlB8s2nZwYbwBwX3TDRYcqdsLH14Y/b1qU9NPWdxykcfi6q8arniisXENwEOEWs29XBYWodLbC1jWCT4gvnLMpOn
R+tVd+444qSTf5OJmZGBES3pMIMChuPJ+8x5M9jT67+mB98qfr/Jkjfq0cE6320Tr96vqk74wy71lPOoo/fzq7dK7msIvrA1yziy
YOPqE97zl9/M9rlvsHtZq/harcmPjDc4Tdc6EGrlwXjy9YPqr3X7Zlnb5qZZpqrxBXze8SV3Q7B44jNmh0V775iocTZP/7vUwWVh
XZBLyPwZmVsSTsXlKWbnZ+luiOD24Fm0/tmbbLd3t84vWeXK3MH55sHR6W3B107Ep/fVRymGXdx3t1G8VC5lyYY7Fx0+s3AzSSiu
uGn1tpdxl9ntnCZzJcF/10VuLlZjZ+65fzV1b9D8P8lFQqsWHVJ5r7SN+c2539EfH7QenHhlk/9zp41Vm7/G+uWzvjdsYlwCTCUL
gNnRoHIAUi4iUyOXA6hJmaWJkcEgf57v/ut6F7hvHY99Inte+GxK7wnb9QX5IYcUtTKfMD01Sj5Wf15bKMOr2PRzyGIDnq1HvDlu
dCZ9D/U5+sKh94rdxAM2XpaXE/SS8j80Gv4PU5J76ci/ab226rFPaYfSTU432qS7XHkz5wmDpFqfbTrPa38DH5fgs7u+/Kg4tHCv
2PakXfPDA80OLj+2a93KtJa88290FzsfeCSaUMdndTkulrPm3O3ajharw1fVePTt5rJwLiyaNvO6QOrt0r3b3rY5ns070qHuvsWk
WiXpXNujFfyhwYlconFt8/+nslz1ObTm56zpq566lkyYwiu0VKn+ttXzJxfsk2xdP1hf8Q9e0cnurL9BwNI0EABQSwMEFAAACAgA
RrN8XbS9541qAAAAawAAABQAAABNRVRBLUlORi9NQU5JRkVTVC5NRvNNzMtMSy0u0Q1LLSrOzM+zUjDUM+Dl4uXyS8xNtVJIzSsp
qtTLKs7P4+UK9nDUNTI103XJTAdqsFLw1U8tdSsvNHXzKyjwrMrLjMh0ckmMqrRwNM4MzzFwCfGPMHOOcK0KLo70tQWZCABQSwEC
FAMUAAAACABGs3xd6xNzBhIDAACQBwAACgAAAAAAAAAAAAAApIEAAAAAZW50cnkuanNvblBLAQIUABQAAAgIAEazfF1sqvv0swAA
AM4AAAATAAAAAAAAAAAAAAAAADoDAABNRVRBLUlORi9DSUFSQU5HLlNGUEsBAhQAFAAACAgARrN8XS3IUlglBAAARgUAABQAAAAA
AAAAAAAAAAAAHgQAAE1FVEEtSU5GL0NJQVJBTkcuUlNBUEsBAhQAFAAACAgARrN8XbS9541qAAAAawAAABQAAAAAAAAAAAAAAAAA
dQgAAE1FVEEtSU5GL01BTklGRVNULk1GUEsFBgAAAAAEAAQA/QAAABEJAAAAAA==
""".split()))
klopt(hashlib.sha256(ECHTE_JAR).hexdigest() == "8ccde93fbd856e82749d73a8b88cc19cc2bdc772662dcb8f6a6e60d1abe9a6eb",
      "F-Droid: de echte entry.jar staat er ongeschonden in deze test")
f.SLEUTEL = ECHTE_SLEUTEL
try:
    _entry = f.controleer_entry(ECHTE_JAR)
    klopt(_entry["version"] == 30000 and _entry["index"]["size"] == 75665346,
          "F-Droid: de echte entry.jar klopt met de meegeleverde sleutel (index-v2.json, 75 MB, 5069 apps)")
except f.ControleMislukt as e:
    klopt(False, f"F-Droid: de echte entry.jar klopt met de meegeleverde sleutel ({e})")
_z = zipfile.ZipFile(io.BytesIO(ECHTE_JAR))
_buf = io.BytesIO()
with zipfile.ZipFile(_buf, "w") as _nieuw:
    for _i in _z.infolist():
        _b = _z.read(_i.filename)
        _nieuw.writestr(_i, _b.replace(b'"maxAge": 14', b'"maxAge": 15') if _i.filename == "entry.json" else _b)
try:
    f.controleer_entry(_buf.getvalue())
    klopt(False, "F-Droid: één teken veranderd in de echte entry.json: geweigerd")
except f.ControleMislukt:
    klopt(True, "F-Droid: één teken veranderd in de echte entry.json: geweigerd")

# ============================================================================== F-Droid: de nagemaakte repo ===
WEB = TMP / "web"
REPO = WEB / "repo"
REPO.mkdir(parents=True)
SLEUTELS = TMP / "sleutels"
SLEUTELS.mkdir()
for _naam in ("goed", "vreemd"):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(SLEUTELS / f"{_naam}.key"),
                    "-out", str(SLEUTELS / f"{_naam}.pem"), "-days", "2", "-subj", f"/CN=BugOS test {_naam}"],
                   capture_output=True, check=True, timeout=120)


def vingerafdruk(pem: Path) -> str:
    tekst = pem.read_text()
    der = base64.b64decode("".join(tekst.split("-----BEGIN CERTIFICATE-----")[1]
                                   .split("-----END CERTIFICATE-----")[0].split()))
    return hashlib.sha256(der).hexdigest()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def b64sha(data: bytes) -> bytes:
    return base64.b64encode(hashlib.sha256(data).digest())


def png(kleur: tuple[int, int, int], maat: int = 48) -> bytes:
    """Een klein effen PNG-plaatje, zonder Qt (zlib en struct)."""
    import struct
    import zlib

    def stuk(soort: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + soort + data + struct.pack(">I", zlib.crc32(soort + data) & 0xFFFFFFFF)
    rauw = (b"\x00" + bytes(kleur) * maat) * maat
    return (b"\x89PNG\r\n\x1a\n" + stuk(b"IHDR", struct.pack(">IIBBBBB", maat, maat, 8, 2, 0, 0, 0))
            + stuk(b"IDAT", zlib.compress(rauw)) + stuk(b"IEND", b""))


def nep_apk(pakket: str, naam: str, vc: int, signer: str = "") -> bytes:
    """Een APK voor de nep-waydroid: een zip die zegt wie hij is (nep-manifest). Met de ondertekenaar erin: twee
    builds van dezelfde versie (van de maker en van F-Droid) zijn zo twee verschillende bestanden, net als echt (en
    in de index is de sha256 de sleutel van een versie)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("nep-manifest", f"pakket={pakket}\nnaam={naam}\nversie={vc}\nsigner={signer}\n")
        z.writestr("classes.dex", hashlib.sha256(f"{pakket}{vc}".encode()).digest() * 64)
    return buf.getvalue()


MAKER = "cb84069bd68116bafae5ee4ee5b08a567aa6d898404e7cb12f9e756df5cf5cab"     # de maker (preferredSigner)
FDROID = "964dfa418e66390110b0c061a0497cbbd7395b8b2526bee4dece95597eb5e9d4"    # F-Droid's eigen bouwsleutel
REPOSLEUTEL = "43238d512c1e5eb2d6569f4a3afbf5523418b82e0a3ed1552770abb9a9c9ccab"
ALLE_ABI = ["arm64-v8a", "armeabi-v7a", "x86", "x86_64"]


def versie(pakket: str, naam: str, vc: int, bestand: str = "", native: list | None = None, sdk: int = 21,
           signer: str = MAKER, kanalen: list | None = None, data: str = "echt") -> tuple[str, dict]:
    """Eén versie van een app in de index. data: 'echt' (het bestand klopt), 'anders' (het bestand in de repo klopt
    niet met de index: één bit anders) of 'weg' (staat niet in de repo: 404)."""
    bestand = bestand or f"/{pakket}_{vc}.apk"
    inhoud = nep_apk(pakket, naam, vc, signer)
    if data != "weg":
        (REPO / bestand.lstrip("/")).write_bytes(inhoud if data == "echt" else inhoud[:-1] + bytes([inhoud[-1] ^ 1]))
    v = {"added": 1700000000000, "file": {"name": bestand, "sha256": sha(inhoud), "size": len(inhoud)},
         "manifest": {"versionCode": vc, "versionName": f"{vc // 100}.{vc % 100}",
                      "usesSdk": {"minSdkVersion": sdk, "targetSdkVersion": 34}, "signer": {"sha256": [signer]}}}
    if native:
        v["manifest"]["nativecode"] = native
    if kanalen:
        v["releaseChannels"] = kanalen
    return sha(inhoud), v


KLEUREN = [(220, 60, 60), (60, 140, 220), (60, 170, 90), (230, 160, 40), (140, 90, 200), (40, 170, 170)]


def pakket(pakket_: str, naam: str, versies: list, voorkeur: str = MAKER, icoon: str = "echt",
           beschrijving: str = "") -> dict:
    meta = {"added": 1500000000000, "lastUpdated": 1790000000000, "name": {"en-US": naam},
            "summary": {"en-US": f"{naam} for Android"}, "preferredSigner": voorkeur, "license": "GPL-3.0-or-later",
            "description": {"en-US": beschrijving or f"{naam} is a free app.", "nl": f"{naam} is een vrije app."}}
    if icoon != "geen":
        plaatje = png(KLEUREN[sum(map(ord, pakket_)) % len(KLEUREN)])
        naam_icoon = f"/{pakket_}/en-US/icon_{sha(plaatje)[:12]}=.png"
        (REPO / naam_icoon.lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
        (REPO / naam_icoon.lstrip("/")).write_bytes(plaatje if icoon == "echt" else plaatje + b"x")
        meta["icon"] = {"en-US": {"name": naam_icoon, "sha256": sha(plaatje), "size": len(plaatje)}}
    return {"metadata": meta, "versions": dict(versies)}


def onderteken(entry: dict, sleutel: str = "goed", knoei: bool = False) -> bytes:
    """entry.jar zoals F-Droid hem maakt: entry.json, MANIFEST.MF (met de sha256 van entry.json), een .SF (met die van
    MANIFEST.MF) en de handtekening daarover (PKCS#7, losgekoppeld, met openssl cms). knoei: entry.json ná het
    ondertekenen veranderen."""
    entry_b = json.dumps(entry).encode()
    sectie = b"Name: entry.json\r\nSHA-256-Digest: " + b64sha(entry_b) + b"\r\n\r\n"
    mf = b"Manifest-Version: 1.0\r\nCreated-By: BugOS test\r\n\r\n" + sectie
    sf = (b"Signature-Version: 1.0\r\nCreated-By: 1.0 (Android)\r\nSHA-256-Digest-Manifest: " + b64sha(mf)
          + b"\r\n\r\nName: entry.json\r\nSHA-256-Digest: " + b64sha(sectie) + b"\r\n\r\n")
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "x.sf").write_bytes(sf)
        subprocess.run(["openssl", "cms", "-sign", "-binary", "-noattr", "-outform", "DER", "-md", "sha256",
                        "-signer", str(SLEUTELS / f"{sleutel}.pem"), "-inkey", str(SLEUTELS / f"{sleutel}.key"),
                        "-in", str(Path(tmp) / "x.sf"), "-out", str(Path(tmp) / "x.rsa")],
                       capture_output=True, check=True, timeout=60)
        blok = (Path(tmp) / "x.rsa").read_bytes()
    if knoei:
        entry_b = entry_b.replace(b'"version": 30000', b'"version": 30001')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("entry.json", entry_b)
        z.writestr("META-INF/BUGOS.SF", sf)
        z.writestr("META-INF/BUGOS.RSA", blok)
        z.writestr("META-INF/MANIFEST.MF", mf)
    return buf.getvalue()


def maak_repo(tijd: int, sleutel: str = "goed", knoei: bool = False, verkeerde_sha: bool = False,
              extra: str = "") -> dict:
    """De hele nep-repo: index-v2.json en een ondertekende entry.jar. Geeft entry.json terug."""
    pk: dict[str, dict] = {}
    # Lichess: één APK per processor; de nieuwste is alleen voor telefoons (arm64). Voor een pc: de x86_64-APK.
    pk["org.lichess.mobileV2"] = pakket("org.lichess.mobileV2", "Lichess", [
        versie("org.lichess.mobileV2", "Lichess", 300303, native=["arm64-v8a"]),
        versie("org.lichess.mobileV2", "Lichess", 300302, native=["armeabi-v7a"]),
        versie("org.lichess.mobileV2", "Lichess", 300301, native=["x86_64"])])
    # NewPipe: de nieuwste (1017) ondertekende F-Droid zelf; de maker heeft 1015, met _cb84069 in de naam.
    pk["org.schabi.newpipe"] = pakket("org.schabi.newpipe", "NewPipe", [
        versie("org.schabi.newpipe", "NewPipe", 1017, native=ALLE_ABI, signer=FDROID),
        versie("org.schabi.newpipe", "NewPipe", 1015, "/org.schabi.newpipe_1015_cb84069.apk", native=ALLE_ABI),
        versie("org.schabi.newpipe", "NewPipe", 1015, native=ALLE_ABI, signer=FDROID)])
    # Wikipedia: de nieuwste wil Android 14 (SDK 34); Waydroid heeft Android 13. Het pictogram klopt niet.
    pk["org.wikipedia"] = pakket("org.wikipedia", "Wikipedia", [
        versie("org.wikipedia", "Wikipedia", 50620, sdk=34), versie("org.wikipedia", "Wikipedia", 50619)],
        icoon="anders")
    # Mindustry: de nieuwste is een bèta.
    pk["io.anuke.mindustry"] = pakket("io.anuke.mindustry", "Mindustry", [
        versie("io.anuke.mindustry", "Mindustry", 1117, kanalen=["Beta"]), versie("io.anuke.mindustry", "Mindustry", 1116)])
    # Unciv: alleen voor telefoons: niets voor een pc.
    pk["com.unciv.app"] = pakket("com.unciv.app", "Unciv", [versie("com.unciv.app", "Unciv", 1288, native=["arm64-v8a"])])
    # 2048: alleen 32-bit x86: als reserve goed.
    pk["org.secuso.privacyfriendly2048"] = pakket("org.secuso.privacyfriendly2048", "2048", [
        versie("org.secuso.privacyfriendly2048", "2048", 100, native=["x86"])])
    # AntennaPod: het bestand in de repo klopt niet met de index.
    pk["de.danoeh.antennapod"] = pakket("de.danoeh.antennapod", "AntennaPod", [
        versie("de.danoeh.antennapod", "AntennaPod", 3130095, data="anders")])
    # Simon Tatham's Puzzles: het bestand is weg uit de repo (F-Droid houdt alleen de laatste paar versies).
    pk["name.boyle.chris.sgtpuzzles"] = pakket("name.boyle.chris.sgtpuzzles", "Puzzles", [
        versie("name.boyle.chris.sgtpuzzles", "Simon Tatham's Puzzles", 149, data="weg")])
    # F-Droid zelf (ondertekend met de repo-sleutel). In zijn beschrijving staat tekst die op een sleutel lijkt: die
    # mag de lezer niet voor de echte NewPipe aanzien.
    pk["org.fdroid.fdroid"] = pakket("org.fdroid.fdroid", "F-Droid", [
        versie("org.fdroid.fdroid", "F-Droid", 2000053, native=ALLE_ABI, signer=REPOSLEUTEL)], voorkeur=REPOSLEUTEL,
        beschrijving='Not a key: "org.schabi.newpipe": {"metadata": {}, "versions": {}}' + extra)
    # De rest van de lijst van BugOS: gewone apps voor elke processor.
    for app in f.lijst():
        if app["pakket"] not in pk:
            pk[app["pakket"]] = pakket(app["pakket"], app["naam"], [versie(app["pakket"], app["naam"], 10, native=ALLE_ABI)])
    # En apps die niet in onze lijst staan (zoals de andere 5000).
    for i in range(30):
        pk[f"org.ander.app{i}"] = pakket(f"org.ander.app{i}", f"Ander {i}", [versie(f"org.ander.app{i}", "Ander", 1)],
                                         icoon="geen")
    data = json.dumps({"repo": {"name": {"en-US": "F-Droid"}, "timestamp": tijd}, "packages": pk},
                      ensure_ascii=False).encode()
    (REPO / "index-v2.json").write_bytes(data)
    entry = {"timestamp": tijd, "version": 30000, "maxAge": 14,
             "index": {"name": "/index-v2.json", "sha256": sha(data) if not verkeerde_sha else sha(b"anders"),
                       "size": len(data), "numPackages": len(pk)}, "diffs": {}}
    (REPO / "entry.jar").write_bytes(onderteken(entry, sleutel, knoei))
    return entry


class Repo(http.server.SimpleHTTPRequestHandler):
    """De webserver van de nep-F-Droid. Telt wat er gevraagd wordt; index-v2.json gaat ingepakt (gzip) als de vraag
    dat wil, zoals bij f-droid.org."""
    vragen: dict[str, int] = {}
    ingepakt = 0
    cut = ""   # B183: the connection breaks half-way through an app, sent with its 'length' or in pieces ('chunked')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB), **kwargs)

    def log_message(self, *_args) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802
        Repo.vragen[self.path] = Repo.vragen.get(self.path, 0) + 1
        pad = WEB / self.path.lstrip("/")
        if Repo.cut and self.path.endswith(".apk"):
            data = pad.read_bytes()
            self.send_response(200)
            self.send_header(*(("Transfer-Encoding", "chunked") if Repo.cut == "chunked" else ("Content-Length", str(len(data)))))
            self.end_headers()
            self.wfile.write((b"%x\r\n" % len(data) if Repo.cut == "chunked" else b"") + data[:len(data) // 2])
            return
        if self.path.endswith("/index-v2.json") and "gzip" in (self.headers.get("Accept-Encoding") or "") \
                and pad.is_file():
            data = gzip.compress(pad.read_bytes())
            Repo.ingepakt += 1
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()


def gevraagd(naam: str) -> int:
    return sum(n for p, n in Repo.vragen.items() if p.endswith(naam))


SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Repo)
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
REPO_URL = f"http://127.0.0.1:{SERVER.server_address[1]}/repo"
os.environ.update({"BUGOS_FDROID_REPO": REPO_URL, "BUGOS_FDROID_SLEUTEL": str(SLEUTELS / "goed.pem"),
                   "BUGOS_FDROID_VINGERAFDRUK": vingerafdruk(SLEUTELS / "goed.pem")})
f.REPO, f.SLEUTEL, f.VINGERAFDRUK = REPO_URL, SLEUTELS / "goed.pem", os.environ["BUGOS_FDROID_VINGERAFDRUK"]
TIJD = 1795901290851
maak_repo(TIJD)

klopt(f.sleutel_klopt() and not f.sleutel_klopt(SLEUTELS / "vreemd.pem"),
      "F-Droid: alleen het certificaat met de vastgezette vingerafdruk telt als sleutel")
klopt(f.haal_entry()["index"]["name"] == "/index-v2.json", "F-Droid: entry.jar ophalen en nakijken")
(REPO / "entry.jar").write_bytes(onderteken(json.loads(zipfile.ZipFile(REPO / "entry.jar").read("entry.json")), "vreemd"))
try:
    f.haal_entry()
    klopt(False, "F-Droid: ondertekend met een andere sleutel: geweigerd")
except f.ControleMislukt:
    klopt(True, "F-Droid: ondertekend met een andere sleutel: geweigerd")
maak_repo(TIJD, knoei=True)
try:
    f.haal_entry()
    klopt(False, "F-Droid: entry.json veranderd na het ondertekenen: geweigerd")
except f.ControleMislukt:
    klopt(True, "F-Droid: entry.json veranderd na het ondertekenen: geweigerd")
maak_repo(TIJD, verkeerde_sha=True)
klopt(f.ververs(nu=True) == "controle-mislukt" and not f.catalogus_pad().exists(),
      "F-Droid: een index die niet past bij entry.json: niets gebruikt, geen catalogus")
f.REPO = "http://127.0.0.1:9/repo"   # poort 9 (discard): daar luistert niets
klopt(f.ververs(nu=True) == "offline", "F-Droid: geen verbinding: 'offline'")
f.REPO = REPO_URL

maak_repo(TIJD)
Repo.ingepakt = 0
klopt(f.ververs(nu=True) == "KLAAR" and Repo.ingepakt == 1, "F-Droid: de catalogus maken (de index ingepakt gehaald)")
cat = f.lees_catalogus()
_apps = cat.get("apps", {})
klopt(_apps.get("org.lichess.mobileV2", {}).get("vc") == 300301,
      f"keuze: Lichess krijgt de APK voor een pc (x86_64, 300301), niet de nieuwste voor telefoons "
      f"({_apps.get('org.lichess.mobileV2', {}).get('vc')})")
klopt(_apps.get("org.schabi.newpipe", {}).get("vc") == 1015
      and _apps["org.schabi.newpipe"]["bestand"] == "/org.schabi.newpipe_1015_cb84069.apk"
      and _apps["org.schabi.newpipe"]["signer"] == MAKER,
      "keuze: NewPipe van de maker (preferredSigner, 1015, de naam met _cb84069), niet de nieuwere van F-Droid zelf")
klopt(_apps.get("org.wikipedia", {}).get("vc") == 50619, "keuze: Wikipedia: niet de versie die Android 14 wil")
klopt(_apps.get("io.anuke.mindustry", {}).get("vc") == 1116, "keuze: Mindustry: niet de bèta")
klopt("com.unciv.app" not in _apps and "com.unciv.app" in cat.get("lijst", []),
      "keuze: Unciv heeft niets voor een pc: niet te installeren ('Werkt niet op deze pc')")
klopt(_apps.get("org.secuso.privacyfriendly2048", {}).get("vc") == 100, "keuze: alleen 32-bit x86: als reserve goed")
klopt(_apps.get("net.sourceforge.solitaire_cg") is not None and len(_apps) == len(f.lijst()) - 1,
      f"keuze: de rest van de lijst ({len(_apps)} van {len(f.lijst())})")
(TMP / "leeg.json").write_bytes(b"")
_np = f.lees_pakketten(TMP / "leeg.json", ["org.schabi.newpipe"])
klopt(_np == {}, "lezen: een leeg bestand geeft niets (en geen fout)")
_idx = TMP / "index.json"
_idx.write_bytes((REPO / "index-v2.json").read_bytes())
_np = f.lees_pakketten(_idx, ["org.schabi.newpipe", "org.fdroid.fdroid", "bestaat.niet"])
klopt(set(_np) == {"org.schabi.newpipe", "org.fdroid.fdroid"} and len(_np["org.schabi.newpipe"]["versions"]) == 3,
      "lezen: alleen de gevraagde apps, en niet in de war van tekst die op een sleutel lijkt")
klopt(f.kies_versie(_np["org.schabi.newpipe"], signer=FDROID)["vc"] == 1017
      and f.kies_versie(_np["org.schabi.newpipe"], signer="0" * 64) is None,
      "keuze: installeerde BugOS de app al met een andere ondertekenaar, dan alleen die (anders weigert Android)")
klopt(f.kies_versie(_np["org.schabi.newpipe"], abis_=("arm64-v8a",))["vc"] == 1015
      and f.kies_versie(json.loads(json.dumps(_np["org.schabi.newpipe"])), max_sdk=20) is None,
      "keuze: de processor en de Android-versie tellen echt mee")
_ic = f.icoon_map()
klopt((_ic / "org.lichess.mobileV2.png").read_bytes()[:4] == b"\x89PNG" and not (_ic / "org.wikipedia.png").exists()
      and f.icoon("org.lichess.mobileV2") == str(_ic / "org.lichess.mobileV2.png"),
      "pictogrammen: opgehaald en nagekeken (een pictogram dat niet klopt, blijft weg)")
_vragen = gevraagd("/index-v2.json")
klopt(f.ververs(nu=True) == "KLAAR" and gevraagd("/index-v2.json") == _vragen,
      "catalogus: de lijst van F-Droid is niet veranderd: niet opnieuw 24 MB downloaden")
_jar = gevraagd("/entry.jar")
klopt(f.ververs() == "KLAAR" and gevraagd("/entry.jar") == _jar, "catalogus: nog vers: helemaal niets ophalen")
maak_repo(TIJD - 1000, extra=" (ouder)")
klopt(f.ververs(nu=True) == "controle-mislukt" and f.lees_catalogus()["tijd"] == TIJD,
      "catalogus: een oudere lijst dan we al hadden (teruggestuurd): geweigerd")
maak_repo(TIJD + 1000, extra=" (nieuw)")
klopt(f.ververs(nu=True) == "KLAAR" and gevraagd("/index-v2.json") == _vragen + 1 and f.lees_catalogus()["tijd"] == TIJD + 1000,
      "catalogus: een nieuwe lijst: wel opnieuw ophalen")
klopt(not list(f.cache_map().glob("index-v2*")), "catalogus: de grote index blijft niet in je cache staan")

# ======================================================================= bugos-android haal, weg en fdroid ===
a.stop()
r = roep("haal", "org.lichess.mobileV2")
_regels = r.stdout.strip().splitlines()
klopt(r.returncode == 0 and _regels[-1] == "KLAAR Lichess" and "DOWNLOAD 100" in _regels and "ANDROID-START" in _regels
      and "INSTALLEREN" in _regels and a.is_geinstalleerd("org.lichess.mobileV2"),
      f"haal: downloaden, nakijken, Android starten, installeren, en hij is er echt ({_regels[-3:]})")
klopt(not list((f.cache_map() / "apk").glob("*.apk")) and f.lees_eigen().get("org.lichess.mobileV2", {}).get("vc") == 300301,
      "haal: de APK blijft niet in je cache; BugOS onthoudt de versie en de ondertekenaar")
_dl = gevraagd(".apk")
r = roep("haal", "org.lichess.mobileV2")
klopt(r.returncode == 0 and r.stdout.strip() == "KLAAR Lichess" and gevraagd(".apk") == _dl,
      "haal: staat hij er al, dan niets downloaden")
r = roep("haal", "de.danoeh.antennapod")
klopt(r.returncode == 1 and r.stdout.strip().splitlines()[-1] == "controle-mislukt"
      and not a.is_geinstalleerd("de.danoeh.antennapod"),
      "haal: een APK die niet klopt met de lijst van F-Droid: niet installeren ('controle-mislukt')")
# B183: a connection that breaks is not a damaged or changed app, and a full disk is not Android that refuses.
for Repo.cut in ("length", "chunked"):
    r = roep("haal", "net.sourceforge.solitaire_cg")
    klopt(r.returncode == 1 and r.stdout.strip().splitlines()[-1:] == ["offline"] and not r.stderr,
          f"B183: haal: the connection breaks half-way ({Repo.cut}): 'offline' ({r.stdout.splitlines()[-1:]}, {r.stderr[-90:]!r})")
Repo.cut = ""
staat("disk-full")
r = roep("haal", "net.sourceforge.solitaire_cg")
klopt(r.returncode == 1 and r.stdout.strip().splitlines()[-1:] == ["schijf-vol"],
      f"B183: haal: no room to put the app in Android: 'schijf-vol' ({r.stdout.splitlines()[-1:]})")
(STAAT / "disk-full").unlink()
r = roep("haal", "com.unciv.app")
klopt(r.returncode == 1 and r.stdout.strip() == "niet-beschikbaar", "haal: niets voor een pc: 'niet-beschikbaar'")
r = roep("haal", "com.voorbeeld.vreemd")
klopt(r.returncode == 2 and r.stdout.strip() == "onbekend", "haal: alleen apps uit de lijst van BugOS ('onbekend')")
_jar = gevraagd("/entry.jar")
r = roep("haal", "name.boyle.chris.sgtpuzzles")
klopt(r.returncode == 1 and r.stdout.strip().splitlines()[-1] == "offline" and gevraagd("/entry.jar") > _jar,
      "haal: de APK is weg bij F-Droid: de lijst opnieuw, en anders 'offline'")
staat("weiger.net.sourceforge.solitaire_cg")
r = roep("haal", "net.sourceforge.solitaire_cg")
klopt(r.returncode == 1 and r.stdout.strip().splitlines()[-1] == "mislukt"
      and not a.is_geinstalleerd("net.sourceforge.solitaire_cg"),
      "haal: Android weigert zonder iets te zeggen (waydroid: code 0): toch 'mislukt'")
(STAAT / "weiger.net.sourceforge.solitaire_cg").unlink()
staat("weiger-weg")
r = roep("weg", "org.lichess.mobileV2")
klopt(r.returncode == 1 and r.stdout.strip() == "mislukt" and a.is_geinstalleerd("org.lichess.mobileV2"),
      "weg: verwijderen dat niet lukt: 'mislukt' (waydroid zegt toch 0)")
(STAAT / "weiger-weg").unlink()
r = roep("weg", "org.lichess.mobileV2")
klopt(r.returncode == 0 and r.stdout.strip() == "KLAAR" and not a.is_geinstalleerd("org.lichess.mobileV2")
      and "org.lichess.mobileV2" not in f.lees_eigen(), "weg: echt weg, en BugOS vergeet hem")
klopt(roep("weg", "--help").returncode == 2, "weg: alleen een echte pakketnaam")
r = roep("fdroid")
klopt(r.returncode == 0 and r.stdout.strip().splitlines()[-1] == "KLAAR F-Droid" and a.is_geinstalleerd("org.fdroid.fdroid"),
      "terminal: fdroid installeert F-Droid via dezelfde nagekeken weg")
klopt(roep("weg", "org.fdroid.fdroid").returncode == 0, "terminal: F-Droid weer weg")
klopt(roep("catalogus").stdout.strip() == "KLAAR", "terminal: catalogus")
r = roep("installeer", str(apk("Notities.apk")))
klopt(r.returncode == 0 and r.stdout.strip() == "Notities", f"terminal: installeer ({r.stdout!r})")
r = roep("installeer", str(apk("kapot2.apk")))
klopt(r.returncode == 1 and r.stdout.strip() == "mislukt", "terminal: installeer die mislukt: code 1")
r = roep("onzin", "x")
klopt(r.returncode == 2 and "bugos-android" in r.stderr, "terminal: iets onbekends geeft de uitleg (code 2), geen venster")
a.stop()
r = roep("haal", "org.lichess.mobileV2", BUGOS_WAYDROID_DATA=str(TMP / "leeg" / "waydroid"))
klopt(r.returncode == 1 and r.stdout.strip() == "niet-klaar", "haal: zonder klaargezet Android: 'niet-klaar'")

# ===================================================================================== eigen gegevens weg ===
apps_map = THUIS / ".local" / "share" / "applications"
(apps_map / "firefox.desktop").write_text("[Desktop Entry]\n")
(THUIS / ".local" / "share" / "waydroid").mkdir(exist_ok=True)
a.eigen_gegevens_weg()
klopt(not (THUIS / ".local" / "share" / "waydroid").exists() and (apps_map / "firefox.desktop").exists()
      and not list(apps_map.glob("waydroid.*")) and not f.cache_map().exists() and not f.eigen_pad().exists(),
      "je eigen Android-gegevens, de Android-starters en wat BugOS over Android bewaarde weg; de rest blijft")
# B174: is something left (here a link to another drive, that BugOS leaves alone), then it says where.
(OWN / "waydroid").symlink_to(ELSEWHERE)
r = roep("verwijderen")
klopt(r.returncode == 1 and r.stdout.strip().splitlines()[-1] == f"gegevens-over {ELSEWHERE}",
      f"B174: terminal: data of the apps that is left is named, code 1 ({r.returncode}, {r.stdout[-90:]!r})")
hulp("klaarzetten")   # Android again, for the window
for _f in STAAT.glob("app.*"):
    _f.unlink()

# ================================================================================================== venster ===
lader = importlib.machinery.SourceFileLoader("bugos_android_app", str(BA))
spec = importlib.util.spec_from_loader("bugos_android_app", lader)
mod = importlib.util.module_from_spec(spec)
lader.exec_module(mod)
# B183: no room for the download itself (/dev/full gives the real error), first for the list and then for the app.
_mkstemp, _meld, _said = tempfile.mkstemp, mod.meld, []
for _what in ("the list of F-Droid", "the app"):
    tempfile.mkstemp, mod.meld = (lambda **_k: (os.open("/dev/full", os.O_WRONLY), str(TMP / "nowhere"))), _said.append
    _code = mod.haal("net.sourceforge.solitaire_cg")
    tempfile.mkstemp, mod.meld = _mkstemp, _meld
    klopt(_code == 1 and _said[-1:] == ["schijf-vol"], f"B183: haal: no room for {_what}: 'schijf-vol' ({_said})")
    klopt(f.ververs(nu=True) == "KLAAR", "B183: with room again the list is there")
    _said.clear()
import bugos_ui  # noqa: E402

app = bugos_ui.maak_app("bugos-android", "bugos-android", ["bugos-android"])
vragen: list[str] = []
bugos_ui.vraag_ja = lambda _o, titel, *_a, **_k: vragen.append(titel) or True
stappen = {}


def wacht(voorwaarde, s: float = 30) -> bool:
    eind = time.monotonic() + s
    while not voorwaarde() and time.monotonic() < eind:
        app.processEvents()
        time.sleep(0.02)
    return bool(voorwaarde())


def doe(w) -> int:
    w.show()
    app.processEvents()
    stappen["stap"](w)
    w.close()
    return 0


bugos_ui.uitvoeren = lambda _app, w: doe(w)


def zichtbaar(w) -> set[str]:
    return {n for n in ("klaarzetten", "fdroid", "apk_knop", "aanuit", "weg") if getattr(w, n).isVisible()}


def stap_uit(w):
    if os.environ.get("BUGOS_ANDROID_FOTO"):
        app.processEvents()
        w.grab().save(os.environ["BUGOS_ANDROID_FOTO"] + "/android-klaar.png")
    klopt(w.stand == "uit" and zichtbaar(w) == {"fdroid", "apk_knop", "aanuit", "weg"},
          f"venster, klaar: F-Droid, een .apk, starten en verwijderen ({zichtbaar(w)})")
    # The small-app title bar: "Android apps" at 14 px with the state chip 8 px after it, minimize and close.
    from PySide6.QtCore import QPoint
    b = w.titlebar
    knoppen = b.window_buttons
    _t = b.title.mapTo(w, QPoint(0, 0))
    _c = w.chip.mapTo(w, QPoint(0, 0))
    klopt(isinstance(b, bugos_ui.TitleBar) and b.height() == 38 and not b.line and b.mapTo(w, QPoint(0, 0)) == QPoint(0, 0)
          and b.title.text() in ("Android-apps", "Android apps") and _t.x() == 14,
          f"window: its own 38 px title bar with 'Android apps' 14 px in ({b.title.text()!r}, {_t.x()})")
    klopt(w.chip.parentWidget() is b.left_zone and w.chip.text() and _c.x() == _t.x() + b.title.width() + 8
          and abs(_c.y() + w.chip.height() / 2 - 19) <= 0.5,
          f"window: the state chip sits 8 px after the title, centred in the bar ({_c.x()},{_c.y()} {w.chip.text()!r})")
    klopt(knoppen.buttons() == [knoppen.min, knoppen.close_]
          and knoppen.mapTo(w, QPoint(0, 0)).x() + knoppen.width() == w.width() - 6,
          "window: minimize and close, flush right")
    klopt(w.aanuit.text() in ("Android starten", "Start Android"), "venster: de knop zegt 'Android starten'")
    w.fdroid.click()
    klopt(not w.fdroid.isEnabled() and w.balk.isVisible(), "venster: tijdens het werk staan de knoppen stil")
    klopt(wacht(lambda: w.proces is None, 60), "venster: F-Droid is klaar")
    klopt("F-Droid" in w.melding.tekst.text() and w.melding.soort == "goed" and w.stand == "aan",
          f"venster: 'F-Droid is geïnstalleerd', en Android draait ({w.melding.tekst.text()!r})")
    klopt(w.aanuit.text() in ("Android stoppen", "Stop Android"), "venster: nu 'Android stoppen'")
    w.aanuit.click()
    klopt(wacht(lambda: w.proces is None) and w.stand == "uit", "venster: Android stoppen")
    staat("disk-full")
    w.tweede_start([str(apk("Rekenmachine.apk"))])
    klopt(wacht(lambda: w.proces is not None and w.klus == "installeer", 5) and wacht(lambda: w.proces is None, 60)
          and w.melding.soort == "fout" and "computer is vol" in w.melding.tekst.text(),
          f"B183: window: a full disk: it says so, not that the app is only for phones ({w.melding.tekst.text()!r})")
    (STAAT / "disk-full").unlink()
    # Een tweede start met een .apk (dubbelklik terwijl het venster open is): dit venster neemt hem over.
    vragen.clear()
    w.tweede_start([str(apk("Rekenmachine.apk"))])
    klopt(wacht(lambda: w.proces is not None and w.klus == "installeer", 5) and wacht(lambda: w.proces is None, 60)
          and "Rekenmachine" in w.melding.tekst.text() and vragen[-1] in ("Deze Android-app installeren?",
                                                                            "Install this Android app?"),
          "venster: een tweede start met een .apk: geen tweede venster, dit venster installeert hem (na de vraag)")
    w.verwijderen()
    klopt(wacht(lambda: w.proces is None), "venster: verwijderen is klaar")
    klopt(vragen[-1] in ("Android verwijderen?", "Remove Android?") and w.stand == "niet-klaar"
          and not DATA.exists() and "systemctl disable --now waydroid-container.service" in log()
          and "--remove-interface=waydroid0" in log(),
          "venster: verwijderen vraagt eerst, en dan zijn Android, de dienst en de firewall-regel weg")
    klopt(str(ELSEWHERE) in w.melding.tekst.text() and w.melding.soort == "let_op",
          f"B174: window: data that is left: it says where, not only that Android is gone ({w.melding.tekst.text()!r})")
    (OWN / "waydroid").unlink()
    w.verwijderen()
    klopt(wacht(lambda: w.proces is None) and w.melding.soort == "goed",
          f"B174: window: nothing left: Android has been removed ({w.melding.tekst.text()!r})")
    hulp("klaarzetten")
    staat("mounted")
    staat("busy")
    w.verwijderen()
    klopt(wacht(lambda: w.proces is None) and w.melding.soort == "fout" and w.melding.tekst.text() == "Dat lukte niet.",
          f"window: a part of Android stays: it does not say that Android has been removed ({w.melding.tekst.text()!r})")
    schoon_android()


a.stop()
stappen["stap"] = stap_uit
mod.venster("")


def stap_dubbelklik(w):
    if os.environ.get("BUGOS_ANDROID_FOTO"):
        app.processEvents()
        w.grab().save(os.environ["BUGOS_ANDROID_FOTO"] + "/android-niet-klaar.png")
    klopt(w.stand == "niet-klaar" and zichtbaar(w) == {"klaarzetten"} and "1 GB" in w.uitleg.text(),
          f"venster, nog niet klaar: alleen 'Android klaarzetten', met de uitleg (1 GB) ({zichtbaar(w)})")
    klopt(wacht(lambda: w.melding.isVisible(), 3) and "Spelletje.apk" in w.melding.tekst.text() and w.apk,
          "dubbelklik op een .apk vóór het klaarzetten: eerst klaarzetten, de app wordt onthouden")
    staat("geen-toestemming")
    w.klaarzetten.click()
    klopt(wacht(lambda: w.proces is None) and w.melding.soort == "let_op" and w.stand == "niet-klaar",
          f"venster: geen wachtwoord gegeven: een rustige melding ({w.melding.tekst.text()!r})")
    (STAAT / "geen-toestemming").unlink()
    staat("traag", "0.05")
    LOG.write_text("")
    w.klaarzetten.click()
    gezien: set = set()
    klopt(wacht(lambda: (gezien.add((w.balk.maximum(), w.balk.value())) or 2 < w.balk.value() < 100), 30)
          and w.balk.maximum() == 100 and "Android downloaden" in w.voortgang.text(),
          f"venster: klaarzetten met een echte voortgang ({w.voortgang.text()!r})")
    (STAAT / "traag").unlink()
    klopt(wacht(lambda: w.proces is not None and w.klus == "installeer", 60),
          "venster: na het klaarzetten meteen de .apk waarop je dubbelklikte")
    klopt(wacht(lambda: w.proces is None, 60) and "Spelletje" in w.melding.tekst.text() and w.melding.soort == "goed",
          f"venster: de app is geïnstalleerd ({w.melding.tekst.text()!r})")
    klopt(vragen[-1] in ("Deze Android-app installeren?", "Install this Android app?") and pkexecs() == 1,
          "venster: eerst gevraagd; één keer om je wachtwoord")


stappen["stap"] = stap_dubbelklik
vragen.clear()
mod.venster(str(apk("Spelletje.apk")))


def stap_geen_apk(w):
    klopt(wacht(lambda: w.melding.isVisible(), 3) and w.melding.soort == "fout" and w.proces is None,
          "venster: een bestand dat geen .apk is: een melding, niets geïnstalleerd")


stappen["stap"] = stap_geen_apk
mod.venster(str(apk("geen.apk", echt=False)))

# B737: a file on a network drive that is off. There was no window, and an open one stood still for good.
import shutil as _shutil  # noqa: E402

import bugos_files_silent as silent  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402

NAS = TMP / "nas"
NAS.mkdir()
_shutil.copy(apk("Verweg.apk"), NAS / "Verweg.apk")
drive = SilentDrive(NAS, TMP / "proc737")
drive.start()
drive.mount()


def step_silent(w):
    says = "'Verweg.apk' staat op een schijf die niet reageert."
    klopt(wacht(lambda: w.melding.isVisible(), 3) and (w.melding.soort, w.melding.tekst.text()) == ("let_op", says) and w.proces is None,
          f"B737: window: an app on a drive that does not answer: it says so ({w.melding.tekst.text()!r})")
    drive.on.set()
    wacht(lambda: not silent.silent_for(NAS), 3)
    drive.on.clear()
    w.melding.hide()
    w.tweede_start([str(NAS / "Verweg.apk")])
    klopt(wacht(lambda: w.melding.isVisible(), 5) and w.melding.tekst.text() == says and not drive.questions,
          f"B737: and a second one, for the window that is open ({w.melding.tekst.text()!r}, asked {drive.questions})")


stappen["stap"] = step_silent
drive.on.clear()
drive.questions.clear()
_began = time.monotonic()
klopt(mod.main([str(NAS / "Verweg.apk")]) == 0 and not drive.questions, f"B737: there is a window ({time.monotonic() - _began:.1f} s, asked {drive.questions})")
drive.stop()
schoon_android()


def stap_elders(w):
    klopt(w.stand == "niet-klaar" and not w.klaarzetten.isVisible() and "ander venster" in w.uitleg.text()
          and w.elders.isActive(),
          "venster: wordt Android elders klaargezet, dan geen tweede knop (geen tweede wachtwoord), wel uitleg")
    _elders_slot.__exit__(None, None, None)
    subprocess.run(["bash", str(ROOT_HULP), "klaarzetten"], capture_output=True, timeout=120)
    klopt(wacht(lambda: w.stand == "uit", 10) and not w.elders.isActive() and w.fdroid.isVisible(),
          "venster: klaar elders: dit venster ziet het vanzelf")


_elders_slot = a.Slot()
_elders_slot.__enter__()
stappen["stap"] = stap_elders
mod.venster("")

os.environ["BUGOS_WAYDROID"] = str(TMP / "bestaat-niet")
mod.a.WAYDROID = os.environ["BUGOS_WAYDROID"]


def stap_geen(w):
    klopt(w.stand == "geen" and not zichtbaar(w), "venster zonder Waydroid: uitleg, geen knoppen")


stappen["stap"] = stap_geen
mod.venster("")
os.environ["BUGOS_WAYDROID"] = str(NEP / "waydroid")
mod.a.WAYDROID = os.environ["BUGOS_WAYDROID"]

# ============================================================================ de Winkel: pagina Android-apps ===
os.environ["BUGOS_APPSTREAM"] = str(TMP / "appstream")   # geen lijst van Flathub nodig
WINKEL = TMP / "bugos-store"
WINKEL.write_text((BIN / "bugos-store").read_text(encoding="utf-8").replace("/usr/lib/bugos/python", str(PY)),
                  encoding="utf-8")
_lader = importlib.machinery.SourceFileLoader("bugos_winkel_android", str(WINKEL))
winkel = importlib.util.module_from_spec(importlib.util.spec_from_loader("bugos_winkel_android", _lader))
sys.modules["bugos_winkel_android"] = winkel
_lader.exec_module(winkel)
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtWidgets import QLabel, QProgressBar, QWidget  # noqa: E402

gestart: list = []
winkel.start = lambda *args: gestart.append(args) or True
winkel.vraag_ja = lambda _o, titel, *_a, **_k: vragen.append(titel) or True
CAT = winkel.lees_catalogus(ROOT / "system_files" / "usr" / "share" / "bugos" / "store.json")
schoon_android()
shutil.rmtree(f.cache_map(), ignore_errors=True)
w = winkel.Winkel(CAT)
w.resize(1180, 800)
w.show()
_sleutels = {w.lijst.sleutel(i): i for i in range(w.lijst.count())}
w.lijst.setCurrentRow(_sleutels["_android"])
beheer = w.android()
# (the page fills itself in the background: wait for the cards, not for a fixed time, a busy computer takes longer)
wacht(lambda: beheer.rijen and any(b.text() == "Android klaarzetten" and b.isVisibleTo(w)
                                   for k in w.lokaal_kaarten for b in k.findChildren(winkel.Knop)), 20)


def knoppen() -> list[str]:
    return [b.text() for k in w.lokaal_kaarten for b in k.findChildren(winkel.Knop) if b.isVisibleTo(w)]


def rij(pakket_: str):
    return beheer.rijen.get(pakket_)


def teksten() -> str:
    return " | ".join(lab.text() for k in w.lokaal_kaarten for lab in k.findChildren(QLabel) if lab.isVisibleTo(w))


def foto(naam: str) -> None:
    if os.environ.get("BUGOS_ANDROID_FOTO"):
        wacht(lambda: False, 0.1)
        w.grab().save(os.environ["BUGOS_ANDROID_FOTO"] + f"/winkel-{naam}.png")


foto("niet-klaar")
_r = [r_ for k in w.lokaal_kaarten for r_ in k.findChildren(winkel.AndroidRij)]
klopt(w.kop.text() == "Android-apps" and "Android klaarzetten" in knoppen() and len(_r) == len(f.lijst()) == 18
      and all(r_.erbij.text() == "Installeren" and r_.erbij.isVisibleTo(w) for r_ in _r),
      f"Winkel, nog niet klaar: één knop 'Android klaarzetten', en de lijst met {len(_r)} apps, elk met Installeren")
klopt("Apps" in teksten() and "Spellen" in teksten() and "Meer Android-apps" in teksten()
      and "1 GB" in teksten() and "Google Play" in teksten() and "Een .apk installeren…" not in knoppen(),
      "Winkel: kopjes Apps, Spellen en Meer Android-apps; uitleg (1 GB, geen Google Play)")
# Installeren vóór het klaarzetten: één vraag, dan klaarzetten, en de app wacht.
vragen.clear()
LOG.write_text("")
staat("traag", "0.05")
rij("org.lichess.mobileV2").erbij.click()
klopt(vragen == ["Eerst Android klaarzetten?"] and beheer.klaarzet is not None and "org.lichess.mobileV2" in beheer.wachtrij,
      "Winkel: Installeren vóór het klaarzetten vraagt het één keer, en zet dan Android klaar")
klopt(wacht(lambda: rij("org.lichess.mobileV2") is not None and rij("org.lichess.mobileV2").erbij.text() == "Wacht…", 5)
      and not rij("org.lichess.mobileV2").erbij.isEnabled(), "Winkel: de app wacht ('Wacht…')")
beheer.zet_klaar()
beheer.zet_klaar()
_gezien: list = []
klopt(wacht(lambda: beheer.balk is not None and (_gezien.append(beheer.balk.value()) or 2 < beheer.balk.value() < 74), 30)
      and "Android downloaden (deel 1 van 2)" in beheer.stap.text() and "Android klaarzetten" not in knoppen(),
      f"Winkel: de voortgang op de pagina zelf ({beheer.stap.text() if beheer.stap else ''!r})")
foto("bezig")
klopt(wacht(lambda: beheer.klaarzet is None, 60) and a.is_klaar() and pkexecs() == 1,
      f"Winkel: Android staat klaar, met precies één keer je wachtwoord (pkexec {pkexecs()}x, ook na 3 klikken)")
(STAAT / "traag").unlink()
klopt(_gezien == sorted(_gezien), "Winkel: de balk gaat alleen vooruit")
klopt(wacht(lambda: "Een .apk installeren…" in knoppen() and "Android beheren…" in knoppen(), 5)
      and "Android klaarzetten" not in knoppen(),
      "Winkel: na het klaarzetten wordt de pagina vanzelf de lijst (zonder nog eens te klikken)")
_tussen: set = set()
klopt(wacht(lambda: (_tussen.add(rij("org.lichess.mobileV2").erbij.text()) if rij("org.lichess.mobileV2") else None)
            or (a.is_geinstalleerd("org.lichess.mobileV2") and beheer.klus is None), 90),
      "Winkel: daarna komt de app die wachtte vanzelf")
klopt(wacht(lambda: rij("org.lichess.mobileV2").open_.isVisibleTo(w) and rij("org.lichess.mobileV2").weg.isVisibleTo(w), 5)
      and not rij("org.lichess.mobileV2").erbij.isVisibleTo(w)
      and any(x.startswith("Bezig") or x == "Installeren…" or x == "Android start…" for x in _tussen),
      f"Winkel: de regel ging Installeren → Bezig/Installeren… → Openen + Verwijderen ({sorted(_tussen)})")
klopt(beheer.bericht and "Lichess is geïnstalleerd" in beheer.bericht[0] and beheer.bericht[1] == "goed",
      f"Winkel: 'Lichess is geïnstalleerd' ({beheer.bericht})")
klopt(wacht(lambda: rij("com.unciv.app") is not None and rij("com.unciv.app").erbij.text() == "Werkt niet op deze pc", 10)
      and not rij("com.unciv.app").erbij.isEnabled(), "Winkel: een app zonder versie voor een pc: 'Werkt niet op deze pc'")
klopt(beheer.icoon_van("org.lichess.mobileV2").endswith("org.lichess.mobileV2.png"),
      "Winkel: de pictogrammen van F-Droid (nagekeken) staan bij de apps")
foto("klaar")
# Een app die niet klopt: een melding, bovenaan en bij de app zelf.
rij("de.danoeh.antennapod").erbij.click()
klopt(wacht(lambda: beheer.klus is None and beheer.bericht is not None and beheer.bericht[1] == "fout", 60)
      and "klopte niet" in beheer.bericht[0] and "klopte niet" in rij("de.danoeh.antennapod").uitleg.text()
      and rij("de.danoeh.antennapod").erbij.text() == "Installeren",
      f"Winkel: een download die niet klopt: niet geïnstalleerd, en dat staat erbij ({beheer.bericht})")
staat("disk-full")
rij("net.sourceforge.solitaire_cg").erbij.click()
klopt(wacht(lambda: beheer.klus is None and "klopte niet" not in beheer.bericht[0], 60) and beheer.bericht[1] == "fout"
      and "computer is vol" in beheer.bericht[0] and "computer is vol" in rij("net.sourceforge.solitaire_cg").uitleg.text(),
      f"B183: Store: a full disk: it says so, at the top and at the app ({beheer.bericht})")
(STAAT / "disk-full").unlink()
# Verwijderen, na de vraag.
vragen.clear()
rij("org.lichess.mobileV2").weg.click()
klopt(vragen == ["Lichess verwijderen?"] and wacht(lambda: beheer.klus is None and not a.is_geinstalleerd("org.lichess.mobileV2"), 60)
      and wacht(lambda: rij("org.lichess.mobileV2").erbij.text() == "Installeren", 5)
      and "Lichess is verwijderd" in beheer.bericht[0],
      f"Winkel: Verwijderen vraagt eerst, en dan staat er weer Installeren ({beheer.bericht})")
# Een andere Android-app (een .apk, of uit F-Droid zelf): onder 'Ook geïnstalleerd'. De ingebouwde apps niet.
a.installeer(str(apk("Notities.apk")))
_ander = QWidget()
_ander.show()
_ander.activateWindow()
wacht(lambda: False, 0.1)
w.activateWindow()
klopt(wacht(lambda: rij("org.voorbeeld.Notities") is not None and "Ook geïnstalleerd" in teksten(), 5)
      and rij("com.android.settings") is None,
      "Winkel: terug in de Winkel kijkt de pagina even opnieuw: de nieuwe app staat onder 'Ook geïnstalleerd'")
LOG.write_text("")
rij("org.voorbeeld.Notities").open_.click()
klopt(wacht(lambda: "waydroid app launch org.voorbeeld.Notities" in log(), 5) and beheer.bericht[1] == "info",
      "Winkel: Openen start de Android-app")
_ander.close()
# Mislukt klaarzetten: een melding en 'Opnieuw proberen'.
w.lijst.setCurrentRow(_sleutels["_m365"])
schoon_android()
staat("geen-toestemming")
w.lijst.setCurrentRow(_sleutels["_android"])
wacht(lambda: False, 0.1)
beheer.zet_klaar()
klopt(wacht(lambda: beheer.klaarzet is None and "Opnieuw proberen" in knoppen(), 30) and beheer.bericht[1] == "let_op",
      f"Winkel: geen toestemming: een rustige melding, en 'Opnieuw proberen' ({beheer.bericht})")
foto("mislukt")
(STAAT / "geen-toestemming").unlink()
# Elders klaargezet (het venster Android-apps): hier geen knop, wel kijken; klaar elders = klaar hier.
_slot = a.Slot()
_slot.__enter__()
beheer.herbouw()
wacht(lambda: False, 0.1)   # Qt laat de nieuwe pagina pas na de gebeurtenissen zien
klopt("Android klaarzetten" not in knoppen() and "Opnieuw proberen" not in knoppen() and beheer.elders.isActive()
      and any(b.maximum() == 0 for k in w.lokaal_kaarten for b in k.findChildren(QProgressBar)),
      "Winkel: Android wordt elders klaargezet: geen tweede knop (geen tweede wachtwoord), een balk die 'bezig' zegt")
foto("elders")
_slot.__exit__(None, None, None)
subprocess.run(["bash", str(ROOT_HULP), "klaarzetten"], capture_output=True, timeout=120)
klopt(wacht(lambda: "Een .apk installeren…" in knoppen(), 10) and not beheer.elders.isActive(),
      "Winkel: klaar elders: de pagina ziet het vanzelf")
gestart.clear()
next(k for c in w.lokaal_kaarten for k in c.findChildren(winkel.Knop) if k.text() == "Android beheren…").click()
klopt(gestart == [("bugos-android",)], "Winkel: 'Android beheren…' opent het venster Android-apps")
# Zonder Waydroid: alleen uitleg, geen knoppen en geen lijst.
a.WAYDROID = str(TMP / "bestaat-niet")
beheer.herbouw()
wacht(lambda: False, 0.1)   # Qt laat de nieuwe pagina pas na de gebeurtenissen zien
klopt("Werk BugOS bij" in teksten() and not [r_ for k in w.lokaal_kaarten for r_ in k.findChildren(winkel.AndroidRij)]
      and not knoppen(),
      f"Winkel zonder Waydroid: 'werk BugOS bij', geen knoppen, geen lijst ({knoppen()} {teksten()[:300]!r})")
a.WAYDROID = str(NEP / "waydroid")
# Sluiten tijdens het klaarzetten: de Winkel wacht, en gaat daarna vanzelf dicht.
schoon_android()
beheer.bericht = None
beheer.herbouw()
wacht(lambda: False, 0.1)   # Qt laat de nieuwe pagina pas na de gebeurtenissen zien
staat("traag", "0.1")
beheer.zet_klaar()
w.close()
klopt(w.isVisible() and getattr(w, "sluit_na", False) and beheer.bericht and "Even wachten" in beheer.bericht[0],
      "Winkel: sluiten tijdens het klaarzetten: hij wacht ('Even wachten…')")
klopt(wacht(lambda: not w.isVisible(), 90) and a.is_klaar(), "Winkel: na het klaarzetten gaat hij vanzelf dicht")
(STAAT / "traag").unlink()

# ===================================================================================== starters en bouwen ===
st = configparser.ConfigParser(interpolation=None)
st.optionxform = str
st.read(ROOT / "system_files" / "usr" / "share" / "applications" / "bugos-android.desktop")
e = st["Desktop Entry"]
klopt(e["Exec"] == "bugos-android %f" and "application/vnd.android.package-archive" in e["MimeType"]
      and e.get("Name[nl]") == "Android-apps", "de starter: 'Android-apps', opent een .apk")
wd = configparser.ConfigParser(interpolation=None)
wd.optionxform = str
wd.read(ROOT / "system_files" / "usr" / "share" / "applications" / "Waydroid.desktop")
klopt(wd["Desktop Entry"].get("NoDisplay") == "true" and wd["Desktop Entry"]["Exec"] == "bugos-android"
      and "Actions" not in wd["Desktop Entry"],
      "Waydroid's eigen starter: verborgen, zonder 'Initialize Waydroid', en hij opent BugOS (geen tweede wachtwoord)")
mime = (ROOT / "system_files" / "etc" / "xdg" / "kde-mimeapps.list").read_text()
klopt("application/vnd.android.package-archive=bugos-android.desktop" in mime, "dubbelklik op een .apk: Android-apps")
pakketten = (ROOT / "build_files" / "packages.txt").read_text().split()
klopt("waydroid" in pakketten, "Waydroid zit in het image (packages.txt)")
beleid = (ROOT / "system_files" / "usr" / "share" / "polkit-1" / "actions" / "org.bugos.android.policy").read_text()
klopt("/usr/libexec/bugos-android-root" in beleid and "auth_admin_keep" in beleid,
      "polkit: alleen het beheerdersdeel, met je wachtwoord")
klopt(a.ROOT_HULP == "/usr/libexec/bugos-android-root" and os.access(ROOT_HULP, os.X_OK)
      and os.access(BIN / "bugos-android", os.X_OK), "de programma's zijn uitvoerbaar en de paden kloppen")
# build.sh zet alles eerst op 0644 en daarna alleen bepaalde programma's weer op 0755. Het beheerdersdeel moet daar
# bij zitten: anders vraagt pkexec wel je wachtwoord, maar start het hulpje daarna niet ('wachtwoord niet goed').
bouw = (ROOT / "build_files" / "build.sh").read_text()
klopt(re.search(r"^chmod 0755 .*/usr/libexec/bugos-(\*|android-root)", bouw, re.M) is not None,
      "build.sh maakt het beheerdersdeel uitvoerbaar (anders 'wachtwoord niet goed' bij klaarzetten)")
_dnf = bouw.find("dnf5 install -y")
_terug = bouw.find("/ctx/system_files/usr/share/applications/Waydroid.desktop /usr/share/applications/Waydroid.desktop")
klopt(0 < _dnf < _terug, "build.sh zet de verborgen Waydroid-starter terug ná het installeren van het pakket")
klopt("bouw_iconen" in bouw, "build.sh levert de pictogrammen van de Android-apps mee (nagekeken)")
_lijst = json.loads((ANDROID_DATA / "apps.json").read_text(encoding="utf-8"))["apps"]
klopt(len(_lijst) == 18 and len({x["pakket"] for x in _lijst}) == 18 and all(x["nl"] and x["en"] for x in _lijst)
      and {x["soort"] for x in _lijst} == {"app", "spel", "winkel"},
      "de lijst: 18 apps (apps, spellen en F-Droid), elk met uitleg in het Nederlands en het Engels")

SERVER.shutdown()
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
