"""Haal alles van je oude pc: de 'bestanden slimmer'-onderdelen (onderdeel E) aan de BugOS-kant.

Wat BugOS Switch op Windows sinds 2026-11-16 ook meeneemt (zie windows-switch/FORMAT.md), en wat BugOS ermee doet:
  - extra mappen die je zelf koos (bijvoorbeeld D:\\Foto's): elk in je Thuismap, onder dezelfde naam;
  - je eigen lettertypen: in ~/.local/share/fonts/Van Windows, zodat elk programma ze kan gebruiken;
  - Thunderbird: je accounts, mappen en adresboek (nooit de wachtwoorden: die vraagt Thunderbird één keer);
  - Outlook-mailbestanden (.pst): in Documenten, met eerlijke uitleg (BugOS kan ze niet zelf openen);
  - bestanden die alleen in OneDrive stonden: BugOS zegt welke, en waar je ze vindt.

Elke stap geeft een Uitslag (goed / niet / zelf doen) en onthoudt in het logboek wat hij neerzette (zie
bugos_overstap_logboek), zodat 'Alles terugdraaien' het weer weg kan halen. Nooit wordt iets overschreven.
"""

from __future__ import annotations

import errno
import filecmp
import functools
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import bugos_config as bi
import bugos_overstap_toepassen as ot
from bugos_base import split_ending, t

GOED, NIET, ZELF = ot.GOED, ot.NIET, ot.ZELF

# Thunderbird als Flatpak (uit de Winkel) en als gewoon programma: waar ze hun profielen bewaren.
# Sinds 2026 brengt Mozilla Thunderbird zelf uit op Flathub als org.mozilla.thunderbird (kleine letters): dat id
# installeert de Winkel. Het oude org.mozilla.Thunderbird staat daar op 'end-of-life'; bij het bijwerken verhuist
# Flathub die installaties (met je mail erbij) naar org.mozilla.thunderbird_esr. Wie nog een van die twee heeft,
# houdt hem: BugOS zet het profiel dan in de map van die Thunderbird, niet in een lege map van een andere.
FLATPAK_THUNDERBIRD = "org.mozilla.thunderbird"
# Op volgorde van voorkeur: staan er twee, dan wint de Thunderbird uit de Winkel van nu.
FLATPAK_THUNDERBIRDS = (FLATPAK_THUNDERBIRD, "org.mozilla.thunderbird_esr", "org.mozilla.Thunderbird")
# Wat er van een Thunderbird-profiel nooit mee gaat, bovenop wat ook bij Firefox thuisblijft (wachtwoorden en
# cookies): ImapMail is een kopie van de mail op de server; die haalt Thunderbird zelf opnieuw op.
THUNDERBIRD_NIET = frozenset({"ImapMail"})


# ============================================================== extra mappen ===

def _home_name(name: str) -> str:
    """The name of an extra folder in your home folder: the one it had on Windows, whatever is in it (a no-break space,
    a family emoji). The stick comes from another computer, so it is never a path, and never a hidden folder: the
    programs here read their settings in .config. A name can be 255 bytes long."""
    name = "".join("_" if c in "/\\" or unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") else c for c in name)
    name = name.lstrip(".").encode()[:255].decode(errors="ignore")
    return name if name.strip() else t("Map", "Folder")


def _extra_folder(bron: Path, entry) -> Path | None:
    """The folder on the stick of one entry in 'extra', or None when it is not there."""
    folder = ot.binnen_stick(bron, ot._dict(entry).get("map"), exact=True)
    try:
        return folder if folder is not None and folder.is_dir() else None
    except (OSError, ValueError):
        return None


def _entries(bron: Path, i: dict) -> list:
    """The extra folders as Windows wrote them down. A copy that was not finished has no list: then the folders in
    Extra, which have the names that the user saw on Windows."""
    if i:
        return ot._lijst(i.get("extra"))
    try:
        return [{"naam": p.name, "map": f"Extra/{p.name}"} for p in sorted((bron / "Extra").iterdir()) if p.is_dir()]
    except OSError:
        return []


def extra_mappen(bron: Path, i: dict) -> list[tuple[str, Path]]:
    """[(name in your home folder, folder on the stick)] of the extra folders that are on the stick."""
    uit = []
    for entry in _entries(bron, i):
        folder = _extra_folder(bron, entry)
        if folder is not None:
            name = ot._dict(entry).get("naam")
            uit.append((_home_name(name if isinstance(name, str) and name else folder.name), folder))
    return uit


def extra_missing(bron: Path, i: dict) -> list[ot.Uitslag]:
    """The extra folders that Windows wrote down and that are not on the stick: say which ones."""
    missing = [ot._dict(e) for e in ot._lijst(i.get("extra")) if _extra_folder(bron, e) is None]
    names = [n for n in (ot._tekst(e.get("naam"), 80) for e in missing) if n]
    if not names:
        return []
    return [ot.Uitslag("extra", NIET, (t("{m} staan niet op de schijf.", "{m} are not on the drive.") if len(names) != 1
                                       else t("{m} staat niet op de schijf.", "{m} is not on the drive.")).format(
                                           m=ot._kort(names)))]


def extra_doel(naam: str) -> Path:
    """Where an extra folder goes: in your home folder, under the same name. When that one is already there, the files
    are added to it (rsync --ignore-existing: what is there is never overwritten; see keep_both for the names). When it
    is a file (or a shortcut to nothing), the folder goes beside it, like in Files: 'Notes (2)'."""
    there, n = Path.home() / naam, 2
    while os.path.lexists(there) and not there.is_dir():
        end = f" ({n})"
        there = Path.home() / (naam.encode()[:255 - len(end)].decode(errors="ignore") + end)
        n += 1
    return there


# rsync leaves a file on the stick when something in your home folder already has its name. That can be another file (a
# cv.txt of your own, or D:\Documents beside C:\Documents). So every folder gets a second step, after rsync: this module
# as a program (see main), which the window can follow, stop and undo just like rsync.

def keep_both_step(source: Path, target: Path, log: Path) -> list[str]:
    """The command for that second step, with the source and the target last, like for rsync."""
    return [sys.executable, str(Path(__file__).resolve()), f"--log-file={log}", f"{source}/", f"{target}/"]


@functools.cache
def _came_earlier() -> dict[str, tuple]:
    """What earlier transfers put in your home folder, from the undo log: {path: (size, time) as it was then}."""
    import bugos_overstap_logboek as lb
    return {str(a.get("pad")): (a.get("grootte"), a.get("tijd")) for a in lb.Logboek().data["acties"]
            if a.get("soort") == "bestand"}


def _same_file(new: Path, there: Path) -> bool:
    """The same file: the same size and exactly the same time (rsync gives its copy the time of the file on the stick),
    or else the same content. Also when it is the one that came along earlier and that you changed since: then you do
    not get the old one beside it."""
    try:
        a, b = new.stat(), there.stat()
        if not stat.S_ISREG(b.st_mode):
            return False
        return ((a.st_size, a.st_mtime_ns) == (b.st_size, b.st_mtime_ns)
                or _came_earlier().get(str(there)) == (a.st_size, a.st_mtime)
                or a.st_size == b.st_size and filecmp.cmp(new, there, shallow=False))
    except OSError:
        return False


def keep_both(source: Path, target: Path, put, handled=lambda: None) -> int:
    """Copy what rsync left on the stick to a free name, like Files does: 'cv (2).txt' when there is another cv.txt.
    The same file does not come twice. A folder of yours that is a link to another place is just that folder.
    put(kind, path): this new file (">f") or folder ("cd") is there now; handled(): one more file looked at. Returns
    how many could not come along; a full disk is an OSError."""
    from bugos_files_acties import is_real_dir, kopieer_een
    left, todo = 0, [(source, target)]
    while todo:
        folder, into = todo.pop()
        try:
            items = sorted(folder.iterdir())
        except OSError:
            left += 1
            continue
        for item in items:
            try:
                is_folder = is_real_dir(item)
                if not is_folder and (item.is_symlink() or not item.is_file()):
                    continue   # (rsync leaves shortcuts and devices as well)
                there, n = into / item.name, 2
                stem, ending = (item.name, "") if is_folder else split_ending(item.name)
                while os.path.lexists(there) and not (there.is_dir() if is_folder else _same_file(item, there)):
                    there = into / f"{stem} ({n}){ending}"
                    n += 1
                if is_folder:
                    if not os.path.lexists(there):
                        there.mkdir()
                        put("cd", there)
                    todo.append((item, there))
                    continue
                if not os.path.lexists(there):
                    new = kopieer_een(item, into, False, stop=lambda: False, name=there.name)
                    if new is None:
                        left += 1
                    else:
                        put(">f", new)
                        # Windows does not say which files are programs: on exFAT every file looks like one.
                        new.chmod(new.stat().st_mode & ~0o111)
                handled()
            except OSError as e:
                if e.errno in (errno.ENOSPC, errno.EDQUOT):
                    raise
                left += 1
    return left


def main(args: list[str]) -> int:
    """--log-file=<log> <folder on the stick>/ <folder in your home folder>/: keep_both, with the output, the log
    lines and the exit codes of rsync (23: some files could not come along, 11: the disk is full)."""
    log, source, target = Path(args[0].removeprefix("--log-file=")), Path(args[1]), Path(args[2])
    total = sum(len(files) for _path, _folders, files in os.walk(source))
    count = 0

    def handled() -> None:
        nonlocal count
        count += 1
        if count * 100 // total != (count - 1) * 100 // total:
            print(f"{count * 100 // total}%", flush=True)

    with open(log, "a", encoding="utf-8", errors="surrogateescape") as lines:
        def put(kind: str, path: Path) -> None:
            print(f"{time.strftime('%Y/%m/%d %H:%M:%S')} [{os.getpid()}] {kind}+++++++++ {path.relative_to(target)}",
                  file=lines, flush=True)

        try:
            return 23 if keep_both(source, target, put, handled) else 0
        except OSError:
            print("No space left on device", file=sys.stderr, flush=True)
            return 11


# ================================================================ lettertypen ===

def lettertypen_map() -> Path:
    basis = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return basis / "fonts" / "Van Windows"


_LETTERTYPE = re.compile(r".+\.(ttf|otf|ttc|otc)$", re.IGNORECASE)


def lettertypen_op_stick(bron: Path, i: dict) -> list[Path]:
    info = ot._dict(i.get("lettertypen"))
    pad = ot.binnen_stick(bron, info.get("map") or "Lettertypen") if info else None
    try:
        if pad is None or not pad.is_dir():
            return []
        return sorted(p for p in pad.iterdir() if p.is_file() and _LETTERTYPE.fullmatch(p.name))
    except OSError:
        return []


def zet_lettertypen(bron: Path, i: dict) -> list[ot.Uitslag]:
    """Je lettertypen in ~/.local/share/fonts/Van Windows. Een lettertype dat er al (precies zo) staat, slaan we over;
    een ander bestand met dezelfde naam krijgt een eigen naam (nooit overschrijven)."""
    import bugos_overstap_logboek as lb
    lijst = lettertypen_op_stick(bron, i)
    if not lijst:
        return []
    doel = lettertypen_map()
    nieuw = 0
    try:
        lb.maak_map(doel)   # ook ~/.local/share/fonts, als die er nog niet was
        for p in lijst:
            plek = doel / p.name
            if plek.exists():
                if plek.stat().st_size == p.stat().st_size:
                    continue   # (vrijwel zeker) hetzelfde lettertype van een vorige keer
                plek = _vrije_naam(plek)
            shutil.copyfile(p, plek)
            lb.bestand_erbij(plek)
            nieuw += 1
    except OSError:
        return [ot.Uitslag("lettertypen", ZELF, t("Lukte niet: is je computer vol, of is de stick eruit? Probeer het "
                                                  "opnieuw.", "Did not work: is your computer full, or was the drive "
                                                  "unplugged? Try again."))]
    # fc-cache: dan kennen alle programma's ze meteen (anders pas na opnieuw inloggen).
    if nieuw and shutil.which("fc-cache"):
        try:
            subprocess.run(["fc-cache", "-f", str(doel)], capture_output=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            pass
    if not nieuw:
        return [ot.Uitslag("lettertypen", GOED, t("Ze stonden er al.", "They were already there."))]
    return [ot.Uitslag("lettertypen", GOED, t("{n} lettertypen staan erin. Een programma dat al open was, ziet ze na "
                                              "opnieuw openen.", "{n} fonts are installed. A program that was already "
                                              "open sees them after you open it again.").format(n=nieuw)
                       if nieuw != 1 else t("1 lettertype staat erin.", "1 font is installed."))]


def _vrije_naam(pad: Path) -> Path:
    n = 2
    while (nieuw := pad.with_name(f"{pad.stem} ({n}){pad.suffix}")).exists():
        n += 1
    return nieuw


# =============================================================== Thunderbird ===

def thunderbird_op_stick(bron: Path, i: dict) -> Path | None:
    """De map van het Thunderbird-profiel op de stick, alleen als het echt een profiel is."""
    pad = ot.binnen_stick(bron, i.get("thunderbird_profiel"))
    try:
        if pad is None or not pad.is_dir() or not ((pad / "prefs.js").is_file() or (pad / "Mail").is_dir()):
            return None
    except OSError:
        return None
    return pad


def thunderbird_flatpak() -> str:
    """Welke Thunderbird-Flatpak er op deze computer staat (een id uit FLATPAK_THUNDERBIRDS), of '' als er geen is.

    Per id één keer 'flatpak info' (dat zegt 0 als die app er is, voor jou of voor de hele computer). Lukt flatpak
    zelf niet (niet te starten, blijft hangen), dan stoppen we meteen: dan lukt het voor de andere ids ook niet,
    en 'geen Thunderbird' is dan het veilige antwoord (het profiel komt in de map van de Winkel-Thunderbird)."""
    if not shutil.which("flatpak"):
        return ""
    for app_id in FLATPAK_THUNDERBIRDS:
        try:
            if subprocess.run(["flatpak", "info", app_id], capture_output=True, timeout=15).returncode == 0:
                return app_id
        except (OSError, subprocess.SubprocessError):
            return ""
    return ""


def thunderbird_soort() -> str:
    """'flatpak' (uit de Winkel), 'rpm' (gewoon programma) of '' (Thunderbird is er (nog) niet)."""
    if shutil.which("thunderbird"):
        return "rpm"
    return "flatpak" if thunderbird_flatpak() else ""


def thunderbird_map(soort: str, flatpak_id: str = "") -> Path:
    """De map met profiles.ini.

    flatpak_id: welke Thunderbird-Flatpak er staat (thunderbird_flatpak()). Elke Flatpak heeft zijn eigen map
    (~/.var/app/<id>), en alle drie bewaren hun profielen daarin in .thunderbird (--persist=.thunderbird: nagekeken
    in het bouwscript van Mozilla voor de nieuwe en de ESR-versie, en in het oude Flathub-manifest, 2026-11-30).
    Zonder (nog geen Thunderbird): de map van de Flatpak die de Winkel installeert, zodat je mail meteen klaarstaat
    zodra je hem installeert."""
    if soort == "rpm":
        return Path.home() / ".thunderbird"
    return Path.home() / ".var" / "app" / (flatpak_id or FLATPAK_THUNDERBIRD) / ".thunderbird"


def thunderbird_draait() -> bool:
    if not shutil.which("pgrep"):
        return False
    for naam in ("thunderbird", "thunderbird-bin"):
        try:
            if subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", naam], capture_output=True,
                              timeout=5).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            pass
    return False


def zet_thunderbird(bron: Path, i: dict) -> list[ot.Uitslag]:
    """Het Thunderbird-profiel van Windows als nieuw profiel 'Van Windows', en dat wordt het standaardprofiel. Een
    profiel dat er al was, blijft (als reserve). Is Thunderbird er nog niet, dan staat alles alvast klaar."""
    import bugos_overstap_firefox as ff
    pad = thunderbird_op_stick(bron, i)
    if pad is None:
        return []
    naam = ff.map_titel(ot._tekst(i.get("computer"), 40))
    if bi.VOORBEELD:
        return [ot.Uitslag("mail", GOED, t("Thunderbird opent met je accounts, mappen en adresboek.",
                                           "Thunderbird opens with your accounts, folders and address book."))]
    if thunderbird_draait():
        return [ot.Uitslag("mail", ZELF, t("Thunderbird stond open. Sluit hem en druk nog eens op Overzetten (alleen "
                                           "'E-mail' aan is genoeg).", "Thunderbird was open. Close it and press "
                                           "Transfer again (only 'E-mail' on is enough)."))]
    soort = thunderbird_soort()
    # Welke Flatpak precies (de nieuwe, de ESR-versie of de oude): het profiel komt in zíjn map. Dat vraagt flatpak
    # nog een keer, maar zo blijven thunderbird_soort() en thunderbird_map() los te gebruiken (en te testen).
    map_ = thunderbird_map(soort, thunderbird_flatpak() if soort == "flatpak" else "")
    ini = ff._ini(map_ / "profiles.ini")
    if any(ini[s].get("Name") == naam for s in ini.sections() if s.startswith("Profile")):
        return [ot.Uitslag("mail", GOED, t("Je Thunderbird van Windows stond er al.",
                                           "Your Thunderbird from Windows was already there."))]
    fout = ff.profiel_erbij(map_, pad, naam, "van-windows", THUNDERBIRD_NIET)
    if fout == "kopie":
        return [ot.Uitslag("mail", ZELF, t("Kopiëren lukte niet (is je computer vol, of is de stick eruit?). Probeer "
                                           "het opnieuw.", "Copying did not work (is your computer full, or was the "
                                           "drive unplugged?). Try again."))]
    if fout == "ini":
        return [ot.Uitslag("mail", ZELF, t("Het profiel staat er, maar kiezen lukte niet. Start Thunderbird met "
                                           "'thunderbird -P' en kies '{n}'.", "The profile is there, but choosing it "
                                           "did not work. Start Thunderbird with 'thunderbird -P' and choose "
                                           "'{n}'.").format(n=naam))]
    tekst = t("Je accounts, mappen en adresboek staan klaar. Je wachtwoord vraagt Thunderbird één keer per account.",
              "Your accounts, folders and address book are ready. Thunderbird asks your password once per account.")
    if not soort:
        # Nog geen Thunderbird: alles staat al klaar in de map van de Flatpak; installeren doe je zelf (de eigenaar:
        # BugOS installeert nooit zelf iets).
        return [ot.Uitslag("mail", ZELF, tekst + " " + t("Installeer nu Thunderbird in de Winkel: dan is alles er "
                                                         "meteen.", "Now install Thunderbird from the Store: then "
                                                         "everything is there right away."))]
    return [ot.Uitslag("mail", GOED, tekst)]


# ================================================================== Outlook ===

def outlook_bestanden(bron: Path, i: dict) -> list[Path]:
    """De .pst-bestanden die op de stick staan (in Outlook/ of in Documents/)."""
    uit = []
    for rel in ot._lijst(ot._dict(i.get("outlook")).get("pst")):
        p = ot.binnen_stick(bron, rel)
        try:
            if p is not None and p.is_file() and p.suffix.lower() == ".pst":
                uit.append(p)
        except OSError:
            continue
    return uit


def zet_outlook(bron: Path, i: dict, documenten: Path) -> list[ot.Uitslag]:
    """De .pst-bestanden uit Outlook/ naar Documenten/Outlook-bestanden (die uit Documents gingen al mee met je
    bestanden), en eerlijk zeggen wat je ermee kunt: BugOS en Thunderbird openen .pst niet zelf."""
    import bugos_overstap_logboek as lb
    lijst = outlook_bestanden(bron, i)
    if not lijst:
        return []
    doel = documenten / "Outlook-bestanden"
    namen = []
    try:
        for p in lijst:
            if "Outlook" not in p.relative_to(bron).parts[:1]:
                namen.append(p.name)   # stond in Documents: is al met je bestanden meegekomen
                continue
            lb.maak_map(doel)
            plek = doel / p.name
            if plek.exists() and plek.stat().st_size == p.stat().st_size:
                namen.append(p.name)
                continue
            if plek.exists():
                plek = _vrije_naam(plek)
            shutil.copyfile(p, plek)
            lb.bestand_erbij(plek)
            namen.append(plek.name)
    except (OSError, ValueError):
        return [ot.Uitslag("outlook", ZELF, t("Je Outlook-bestanden kopiëren lukte niet. Probeer het opnieuw.",
                                              "Copying your Outlook files did not work. Try again."))]
    return [ot.Uitslag("outlook", ZELF, t(
        "Je Outlook-mailbestanden ({b}) staan in Documenten. Staat je mail bij outlook.com, Gmail of je werk, dan staat "
        "hij gewoon online: voeg je account toe in Thunderbird of open hem in Firefox. Een oud archief (.pst) kan "
        "Thunderbird alleen op Windows inlezen: doe dat daar, en neem dan je Thunderbird mee.",
        "Your Outlook mail files ({b}) are in Documents. If your mail is at outlook.com, Gmail or work, it is simply "
        "online: add your account in Thunderbird or open it in Firefox. An old archive (.pst) can only be read by "
        "Thunderbird on Windows: do that there, then bring your Thunderbird along.").format(b=ot._kort(namen, 3)))]


# ======================================================= missed on Windows ===

def windows_deels_uitslag(i: dict) -> list[ot.Uitslag]:
    """What BugOS Switch could not put on the stick on Windows (the field `deels`): say which parts, and where the list
    of files is. Without this, BugOS would report a full restore of a partial copy."""
    namen = [ot.mapnaam(n) for n in (ot._tekst(v, 80) for v in ot._lijst(i.get("deels"))) if n]
    if not namen:
        return []
    log = t(" De namen van die bestanden staan op de stick, in BugOS-Switch/copy-log.txt.",
            " The names of those files are on the stick, in BugOS-Switch/copy-log.txt.") if i.get("log") else ""
    return [ot.Uitslag("bestanden", ZELF, t(
        "Op Windows konden een paar bestanden uit {m} niet op de stick. Die staan nog op je oude computer.{l}",
        "On Windows, a few files from {m} could not go on the stick. They are still on your old computer.{l}").format(
            m=ot._kort(namen, 4), l=log))]


# ================================================================= OneDrive ===

def cloud_uitslag(i: dict) -> list[ot.Uitslag]:
    """Bestanden die alleen in OneDrive stonden en NIET mee zijn gekomen: zeg welke, en waar je ze vindt."""
    c = ot._dict(i.get("cloud"))
    aantal = c.get("aantal")
    if not isinstance(aantal, int) or isinstance(aantal, bool) or aantal <= 0 or c.get("meegenomen") is True:
        return []
    voorbeelden = [n for n in (ot._tekst(v, 80) for v in ot._lijst(c.get("voorbeelden"))) if n]
    tekst = (t("{n} bestanden stonden alleen in OneDrive en zijn niet meegekomen{v}. Ze staan nog in OneDrive: open "
               "ze in Firefox via onedrive.live.com.", "{n} files were only in OneDrive and did not come along{v}. They "
               "are still in OneDrive: open them in Firefox at onedrive.live.com.") if aantal != 1 else
             t("1 bestand stond alleen in OneDrive en is niet meegekomen{v}. Het staat nog in OneDrive: open het in "
               "Firefox via onedrive.live.com.", "1 file was only in OneDrive and did not come along{v}. It is still in "
               "OneDrive: open it in Firefox at onedrive.live.com.")).format(
                  n=aantal, v=(t(" (bijv. {b})", " (e.g. {b})").format(b=ot._kort(voorbeelden, 3)) if voorbeelden else ""))
    return [ot.Uitslag("bestanden", ZELF, tekst)]


if __name__ == "__main__":
    # 'Stop' in the window: end at once, without a half file (kopieer_een removes it).
    signal.signal(signal.SIGTERM, lambda *_args: sys.exit(20))
    sys.exit(main(sys.argv[1:]))
