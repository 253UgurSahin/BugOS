#!/usr/bin/env python3
"""Randgevallen en de fixes van de laatste verbeterronde (forge-work/test-plan.md).

- Bestanden, Back-up en Overstap met rare namen: accenten, emoji en een heel lange naam.
- Elk app-pictogram uit de .desktop-bestanden bestaat echt in het BugOS-thema (A036).
- bugos-exe vindt de Wine-kleuren (A036).
- Elk BugOS-programma en elk gedeeld onderdeel laadt (A034: na het opsplitsen mist er niets).
- De ISO-bouw weigert een rare bouwnaam (A035), en build.yml bouwt elke week en draait elke test (A031).

Alles gebeurt in tijdelijke mappen; je echte bestanden worden niet aangeraakt.
Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_edges.py   (rsync moet er zijn)
"""

from __future__ import annotations

import configparser
import contextlib
import importlib
import ast
import datetime
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from html import unescape as _html_teken
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
PYTHON = SYSTEM / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PYTHON))

TMP = Path(tempfile.mkdtemp(prefix="bugos-edges-test-"))
THUIS = TMP / "thuis"
os.environ.update(HOME=str(THUIS), XDG_DATA_HOME=str(THUIS / ".local" / "share"),
                  XDG_CONFIG_HOME=str(THUIS / ".config"), BUGOS_LSBLK="", LC_ALL="nl_NL.UTF-8",
                  PATH="/usr/bin:/bin")  # geen xdg-user-dir: dan de standaardnamen
(THUIS / ".config").mkdir(parents=True)

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def laad(naam: str, pad: Path):
    lader = importlib.machinery.SourceFileLoader(naam, str(pad))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(naam, lader))
    sys.modules[naam] = mod  # nodig voor @dataclass
    lader.exec_module(mod)
    return mod


def schrijf(pad: Path, inhoud: bytes) -> None:
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_bytes(inhoud)


RAAR = ["Zoë's verjaardag 🎂.odt", "Ça va — één.txt",
        "Een heel erg lange naam voor een brief aan de gemeente over het afval.txt"]  # 75 tekens

# F05-E1..E3: Bestanden, prullenbak en terug, kopiëren en verplaatsen met rare namen
b = laad("bestanden", SYSTEM / "usr" / "bin" / "bugos-files")
docs = THUIS / "Documenten"
docs.mkdir()
doel = THUIS / "Doel"
doel.mkdir()
for naam in RAAR:
    (docs / naam).write_text("inhoud " + naam, encoding="utf-8")
    bestand, info = b.naar_prullenbak(docs / naam)
    terug = b.terugzetten(bestand, info)
    klopt(terug == docs / naam and terug.read_text(encoding="utf-8") == "inhoud " + naam,
          f"bestanden: prullenbak en terug met de naam '{naam}'")
    kopie = b.kopieer_een(docs / naam, doel, False)
    klopt(kopie == doel / naam and (docs / naam).exists(), f"bestanden: kopiëren met de naam '{naam}'")
    tweede = b.kopieer_een(docs / naam, doel, False)
    klopt(tweede is not None and tweede != kopie and kopie.read_text(encoding="utf-8") == "inhoud " + naam,
          f"bestanden: tweede kopie overschrijft niets ('{tweede.name if tweede else '-'}')")
klopt(b.vrije_naam(docs / RAAR[0]).name == "Zoë's verjaardag 🎂 (2).odt",
      "bestanden: vrije naam houdt accent en emoji: 'Zoë's verjaardag 🎂 (2).odt'")
klopt(b.toon_naam(RAAR[0], False) == "Zoë's verjaardag 🎂", "bestanden: naam zonder extensie houdt accent en emoji")

# F04-E1: Back-up en terugzetten met rare namen (rsync)
bb = laad("bugos_backup", SYSTEM / "usr" / "bin" / "bugos-backup")
bb.gebruikersmap = lambda xdg, standaard: THUIS / standaard
SCHIJF = TMP / "stick"
SCHIJF.mkdir()
for naam in RAAR:
    schrijf(THUIS / "Documents" / naam, naam.encode())
klopt(bb.zonder_venster(SCHIJF) == 0, "back-up: lukt met accenten, emoji en een lange naam")
bdoel = bb.backup_doel(SCHIJF)
klopt(all((bdoel / "Documents" / n).read_bytes() == n.encode() for n in RAAR),
      "back-up: elk bestand staat met zijn eigen naam op de schijf")
NIEUW = TMP / "nieuwe-computer"  # de thuismap op de andere computer (bestaat altijd)
NIEUW.mkdir()
bb.gebruikersmap = lambda xdg, standaard: NIEUW / standaard  # terugzetten op een andere computer
for cmd in bb.terug_opdrachten(bdoel, NIEUW):
    subprocess.run(cmd, check=False, capture_output=True)
klopt(all((NIEUW / "Documents" / n).read_bytes() == n.encode() for n in RAAR),
      "terugzetten: elk bestand komt terug met zijn eigen naam")

# F03-E1/E2: Overstap van Windows met rare namen; bladwijzers met HTML in hun naam
bo = laad("bugos_overstap", SYSTEM / "usr" / "bin" / "bugos-switch")
bo.gebruikersmap = lambda xdg, standaard: THUIS / "van-windows" / standaard
(THUIS / "van-windows").mkdir()  # staat voor de thuismap, die er altijd is
WIN = TMP / "windows-stick" / "BugOS-Switch"
schrijf(WIN / "bugos-switch.json", json.dumps({"computer": "PC-VAN-ZOË"}).encode())
for naam in RAAR:
    schrijf(WIN / "Pictures" / naam, b"p")
klopt(bo.zonder_venster(WIN) == 0 and all((THUIS / "van-windows" / "Pictures" / n).exists() for n in RAAR),
      "overstap: bestanden met accenten, emoji en een lange naam komen over")
klopt(bo.info(WIN).get("computer") == "PC-VAN-ZOË", "overstap: de info met een accent wordt gelezen")
schrijf(WIN / "Bladwijzers" / "Edge.json", json.dumps({"roots": {"bar": {"name": "Balk & co", "children": [
    {"type": "url", "name": "<script>alert(1)</script>", "url": "https://example.org/?a=1&b=\"2\""}]}}}).encode())
html = bo.chrome_naar_html({"Edge": WIN / "Bladwijzers" / "Edge.json"})
klopt("<script>" not in html and "&lt;script&gt;" in html and 'a=1&amp;b=&quot;2&quot;' in html,
      "overstap: een bladwijzer met HTML in naam of adres wordt veilig in het bestand gezet")

# F03-E4 (B006): een stick met de nieuwe én de oude map (beide versies gebruikt) staat er één keer
BEIDE = TMP / "stick-beide"
schrijf(BEIDE / "BugOS-Switch" / "bugos-switch.json", json.dumps({"computer": "NIEUW"}).encode())
schrijf(BEIDE / "BugOS-Overstap" / "bugos-overstap.json", json.dumps({"computer": "OUD"}).encode())
os.environ["BUGOS_SCHIJVEN"] = str(BEIDE)
gevonden = bo.zoek_overstap()
klopt([m.name for m in gevonden] == ["BugOS-Switch"],
      f"overstap: een stick met beide mappen staat er één keer, met de nieuwe map ({[m.name for m in gevonden]})")
del os.environ["BUGOS_SCHIJVEN"]

# F06-E2 (B007): in de voorbeeldstand (screenshots) is wifi verbonden met een netwerk uit de lijst
import bugos_config as bi  # noqa: E402
bi.VOORBEELD = True
verbonden = [n.naam for n in bi.netwerken() if n.verbonden]
klopt(verbonden == [bi._VB["verbonden"]] and bi.bekend_netwerk(bi._VB["verbonden"]),
      f"instellingen (voorbeeld): wifi is verbonden met '{bi._VB['verbonden']}' uit de lijst ({verbonden})")
bi.VOORBEELD = False

# F12-H1 (A036): elk Icon= uit een BugOS-.desktop-bestand bestaat in het BugOS-pictogramthema
THEMA = SYSTEM / "usr" / "share" / "icons" / "BugOS"
# Wat de bouw zelf als pictogram neerlegt (zoals bugos-logo in hicolor), telt ook.
BOUW = "".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "build_files").glob("*.sh")))
desktops = sorted((SYSTEM / "usr" / "share" / "applications").glob("*.desktop")) + \
    sorted((ROOT / "iso_live" / "src").glob("*.desktop"))
ontbreekt = []
for d in desktops:
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.read(d, encoding="utf-8")
    icoon = ini.get("Desktop Entry", "Icon", fallback="")
    # The same rule as tools/test_image.sh 5: also the icon of our own launchers that has another name (B428); an app that
    # only shows once its Flatpak is there brings its own.
    own = icoon.startswith("bugos") or (d.name.startswith("bugos-") and not ini.get(
        "Desktop Entry", "TryExec", fallback="").startswith("/var/lib/flatpak/exports/bin/"))
    if own and not list(THEMA.glob(f"*/*/{icoon}.svg")) \
            and f"/usr/share/icons/hicolor/scalable/apps/{icoon}.svg" not in BOUW:
        ontbreekt.append(f"{d.name}: {icoon}")
klopt(not ontbreekt, f"pictogrammen: elk BugOS-app-pictogram bestaat ({len(desktops)} .desktop-bestanden)"
      + (f"; mist: {ontbreekt}" if ontbreekt else ""))

# F13-H1 (A036): bugos-exe leest wine/<licht|donker>.reg; die moeten er allebei zijn
exe = (SYSTEM / "usr" / "bin" / "bugos-exe").read_text(encoding="utf-8")
klopt('KLEUREN="/usr/share/bugos/wine/$THEMA.reg"' in exe
      and all((SYSTEM / "usr" / "share" / "bugos" / "wine" / f"{t}.reg").is_file() for t in ("licht", "donker")),
      "wine-kleuren: licht.reg en donker.reg, de namen die bugos-exe zoekt, staan klaar")

# F14-H1 (A034): elk Python-programma en elk gedeeld onderdeel laadt, zonder dat er iets mist
import bugos_ui  # noqa: E402,F401  (eerst de ouders: de onderdelen laden via hen)
import bugos_base  # noqa: E402
import bugos_config  # noqa: E402,F401
import bugos_tasks  # noqa: E402,F401
for pad in sorted(PYTHON.glob("*.py")):
    try:
        importlib.import_module(pad.stem)
        gelukt = True
    except Exception as e:  # noqa: BLE001  (elke fout telt)
        # Qt's web view is in the image, not in PySide6 from pip: there tools/test_network_sign_in.py --web opens it.
        gelukt = (pad.name == "bugos_webview.py" and getattr(e, "name", "") == "PySide6.QtWebEngineCore"
                  and bool(compile(pad.read_text(encoding="utf-8"), pad.name, "exec")))
        print("      ", type(e).__name__, e)
    klopt(gelukt, f"onderdelen: {pad.name} laadt")
programmas = [p for p in sorted((SYSTEM / "usr" / "bin").glob("bugos-*"))
              if p.read_text(encoding="utf-8", errors="replace").startswith("#!/usr/bin/python3")]
for pad in programmas:
    try:
        laad("prog_" + pad.name.replace("-", "_"), pad)
        gelukt = True
    except SystemExit:
        gelukt = True  # een programma dat bij het laden al stopt (geen venster nodig): laadt wel
    except Exception as e:  # noqa: BLE001
        gelukt = False
        print("      ", type(e).__name__, e)
    klopt(gelukt, f"programma's: {pad.name} laadt")

# A name that is used but made nowhere (a forgotten import) only shows when that line runs: a window that never opens, on somebody's
# computer. Python itself knows which names a piece of code does not make, so that is asked for every program and library.
import builtins  # noqa: E402
import symtable  # noqa: E402
import warnings  # noqa: E402

# Python 3.14, that of the image, uses __conditional_annotations__ of its own for a variable with a type under an 'if' or in a loop.
_given = set(dir(builtins)) | {"__file__", "__path__", "__conditional_annotations__"}


def _scopes(scope) -> list:
    return [scope] + [s for child in scope.get_children() for s in _scopes(child)]


def _nameless(text: str, name: str) -> list[str]:
    """The names that this code uses, but that neither the code nor Python makes."""
    scopes = _scopes(symtable.symtable(text, name, "exec"))
    made = {s.get_name() for s in scopes[0].get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
    made |= {s.get_name() for scope in scopes for s in scope.get_symbols() if s.is_declared_global() and s.is_assigned()}
    # A function with the name 'top' looks like the whole file to symtable, so ask is_local() too.
    asked = {s.get_name() for scope in scopes for s in scope.get_symbols()
             if s.is_referenced() and (scope is scopes[0] or s.is_global() and not s.is_local())}
    return sorted(asked - made - _given)


klopt(_nameless("import os\ndef f(top):\n    return Qt.x + os.x + top\ndef top(x):\n    y = x\n    return y\n", "x") == ["Qt"],
      "every name is made somewhere: the check sees a forgotten import, and nothing else")
_lost, _warned, _read = {}, [], 0
for _base in ("system_files", "tools", "build_files"):
    for _p in sorted((ROOT / _base).rglob("*")):
        if _p.is_symlink() or not _p.is_file() or _p.suffix not in ("", ".py"):
            continue
        if not _p.suffix and not re.match(rb"#!.*python", _p.read_bytes()[:64]):
            continue
        _text, _read = _p.read_text(encoding="utf-8"), _read + 1
        with warnings.catch_warnings(record=True) as _w:
            warnings.simplefilter("always")
            compile(_text, str(_p), "exec")
            _warned += [f"{_p.name}:{x.lineno}: {x.message}" for x in _w]
        if _names := _nameless(_text, str(_p)):
            _lost[_p.name] = _names
klopt(_read > 400 and not _lost, f"every name in the Python code is made somewhere ({_read} files)" + (f"; not: {_lost}" if _lost else ""))
klopt(not _warned, "Python has nothing to say about the code itself" + (f": {_warned}" if _warned else ""))

# The live stick signs in by itself with SDDM too (livesys-kde only writes Plasma Login's config when that is there).
_live = (ROOT / "iso_live" / "src" / "build.sh").read_text(encoding="utf-8")
klopt("/etc/sddm.conf.d/zz-bugos-live.conf" in _live and "User=liveuser" in _live and "Session=plasma.desktop" in _live,
      "live stick: autologin for SDDM as well, so 'Try first' does not stop at the sign-in screen")
klopt("Autolock=false" in _live and "LockOnResume=false" in _live and "/etc/xdg/kscreenlockerrc" in _live,
      "live stick: no lock screen after a few idle minutes")

# F15-N1 (A035): de ISO-bouw weigert een bouwnaam die een opdracht zou kunnen zijn
iso = (ROOT / ".github" / "workflows" / "iso.yml").read_text(encoding="utf-8")
patronen = re.findall(r'\[\[ "\$TAG" =~ (\S+) \]\]', iso)
klopt(len(patronen) == 2 and "${{ inputs.tag }}" not in "".join(
    regel for regel in iso.splitlines() if not regel.strip().startswith(("TAG:", "name:"))),
      "iso.yml: beide stappen lezen de bouwnaam via env en controleren hem")
if patronen:
    p = re.compile(patronen[0])
    klopt(all(p.fullmatch(t) for t in ("latest", "claude-fix-x", "2026.11.07"))
          and not any(p.fullmatch(t) for t in ("x;id", "$(id)", "a b", "`id`", "", "-x")),
          "iso.yml: 'latest' en branchnamen mogen, ';', '$( )', spaties en backticks niet")

# F10-H1 (A031): build.yml bouwt vanzelf (elke week) en draait elke test uit tools/
bouw = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
aan = bouw.split("\njobs:")[0]
klopt(re.search(r"^  schedule:\n    - cron: \"[^\"]+\"", aan, re.M) is not None and "workflow_dispatch:" in aan,
      "build.yml: bouwt vanzelf volgens een schema, en met de hand")
klopt(re.search(r"^    needs: (controle|\[controle(, [a-z_-]+)*\])$", bouw, re.M) is not None,
      "build.yml: bouwen gebeurt pas na de controle")
tests = sorted(p.name for p in (ROOT / "tools").glob("test_*") if p.suffix in (".py", ".sh"))
mist = [t for t in tests if f"tools/{t}" not in bouw]
klopt(not mist, f"build.yml: draait elke test uit tools/ ({len(tests)})" + (f"; mist: {mist}" if mist else ""))

# Shell tests put fake commands in "$TMP/bin": if mktemp fails (a full disk) and TMP is "", they would write to and
# delete from /bin. Every one must stop right there.
_tmp_tests = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "tools").glob("test_*.sh"))}
_tmp_tests = {n: s for n, s in _tmp_tests.items() if re.search(r'^TMP="\$\(mktemp -d\)"', s, re.M)}
_unguarded = [n for n, s in _tmp_tests.items()
              if not re.search(r'^TMP="\$\(mktemp -d\)" && \[ -d "\$TMP" \] \|\| \{ [^}]*exit 1; \}$', s, re.M)]
klopt(len(_tmp_tests) >= 10 and not _unguarded,
      f"shell tests: stop when mktemp fails ({len(_tmp_tests)})" + (f"; unguarded: {_unguarded}" if _unguarded else ""))
if "test_game_mode.sh" in _tmp_tests and "test_game_mode.sh" not in _unguarded:   # never run an unguarded one this way
    _r = subprocess.run(["bash", str(ROOT / "tools" / "test_game_mode.sh")], capture_output=True, text=True,
                        timeout=60, check=False, env={**os.environ, "TMPDIR": str(ROOT / "tools" / "no-such-dir")})
    klopt(_r.returncode == 1 and _r.stdout.strip() == "FAIL  mktemp failed, nothing run",
          f"shell tests: with no temporary folder, test_game_mode.sh stops before it runs anything ({_r.stdout[-200:]!r})")

# B394: checks that run in a shell of their own are counted there, so the test has to stop on the exit code of that shell. After
# the first block of test_shell_dbus.sh it did not: 29 checks could fail and the test still ended as if all was well. Here the
# first block fails (a stand-in for dbus-run-session): nothing may run after it. The other blocks are read.
with tempfile.TemporaryDirectory() as _d:
    _stand_in = Path(_d) / "dbus-run-session"
    _stand_in.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    _stand_in.chmod(0o755)
    _r = subprocess.run(["bash", str(ROOT / "tools" / "test_shell_dbus.sh"), "/bin/true"], capture_output=True, text=True,
                        timeout=60, check=False, env={**os.environ, "PATH": f"{_d}:{os.environ['PATH']}"})
    klopt(_r.returncode == 1 and not _r.stdout,
          f"B394: test_shell_dbus.sh stops when its first block fails (exit {_r.returncode}, {_r.stdout[:120]!r})")
_dbus_test = (ROOT / "tools" / "test_shell_dbus.sh").read_text(encoding="utf-8")
_on_own_bus = re.findall(r"^ *(?:\w+=\w+ )*dbus-run-session -- (?:bash -c '\n(?:.*\n)*? *'|[^\n']*?)( \|\| exit 1)?\n(.*)",
                         _dbus_test, re.M)
# (a block in the background, "& NAME=$!", is asked for its result further on, with 'wait "$NAME"; result=$?')
_asked = {n for n, r in re.findall(r'wait "\$(\w+)"; (\w+)=\$\?', _dbus_test) if f'"${r}" -eq 0 ] || exit 1' in _dbus_test}
_background = [m[1] if m else "" for m in (re.search(r"& (\w+)=\$!$", b) for b in
               re.findall(r"^ *(?:\w+=\w+ )*dbus-run-session -- .*$", _dbus_test, re.M))]
_result_lost = [n for n, ((stops, after), name) in enumerate(zip(_on_own_bus, _background), 1)
                if not stops and name not in _asked and after.strip() != '[ "${PIPESTATUS[0]}" -eq 0 ] || exit 1']
klopt(len(_on_own_bus) == len(re.findall(r"^[^#\n]*dbus-run-session -- ", _dbus_test, re.M)) >= 6 and not _result_lost,
      f"B394: test_shell_dbus.sh stops at a failure in each of its {len(_on_own_bus)} blocks on a bus of their own"
      + (f"; not in block {_result_lost}" if _result_lost else ""))
# And a list that Python makes for test_image.sh has Python's own error in it: an empty list means that nothing is wrong.
_silent = re.findall(r"""^(\w+)="\$\(python3 - <<'EOF'$""", (ROOT / "tools" / "test_image.sh").read_text(encoding="utf-8"), re.M)
klopt(not _silent, "B394: test_image.sh: a check of which the Python part stops with an error, fails"
      + (f"; not for {_silent}" if _silent else ""))

# U022: app-namen volgen de taal die je in KDE kiest (LANGUAGE), ook als LANG Engels is
import configparser as _cp  # noqa: E402
import bugos_desktop  # noqa: E402
_ini = _cp.ConfigParser(interpolation=None)
_ini.optionxform = str
_ini.read_string("[Desktop Entry]\nName=Files\nName[nl]=Bestanden\n")
_oud = {k: os.environ.get(k) for k in ("LANGUAGE", "LANG", "LC_ALL", "LC_MESSAGES")}
for k in ("LC_ALL", "LC_MESSAGES"):
    os.environ.pop(k, None)
os.environ.update(LANG="en_US.UTF-8", LANGUAGE="nl:en_US")
klopt(bugos_desktop.vertaald(_ini["Desktop Entry"], "Name") == "Bestanden",
      "app-namen: LANGUAGE=nl wint van LANG=en_US ('Bestanden')")
os.environ.update(LANG="C", LANGUAGE="nl")
klopt(bugos_desktop.vertaald(_ini["Desktop Entry"], "Name") == "Files", "app-namen: bij taal C blijft het Engels")
for k, v in _oud.items():
    if v is None:
        os.environ.pop(k, None)
    else:
        os.environ[k] = v

# U042: het vertaalsjabloon is bij: elke tekst die de apps tonen, staat erin (anders kan niemand hem vertalen).
_vt = importlib.machinery.SourceFileLoader("vertalingen", str(ROOT / "tools" / "collect-translations.py"))
_vm = importlib.util.module_from_spec(importlib.util.spec_from_loader("vertalingen", _vt))
_vt.exec_module(_vm)
_nu, _unclear = _vm.all_texts()
# B625: also when t() gets its texts from somewhere else, the tool knows them: a text that it misses stays English in every other
# language, and nobody notices. Not clear? Then write the call simpler, or name the file with the texts in FROM_FILES.
klopt(not _unclear, f"translations: of every t() the tool knows which texts it shows; not clear: {_unclear}")
_sjabloon = set(json.loads((_vm.DOEL / "template.json").read_text(encoding="utf-8")))
_mist = sorted(_nu - _sjabloon)
# The taskbar is centred by default (Settings > Taskbar can move it left), so Start is not 'at the bottom left' (B030).
_links = [x for x in _sjabloon if "ladybug" in x.lower() and "left" in x.lower()]
klopt(not _links, f"texts: Start is on the taskbar, which is centred: no text sends you to the bottom left ({_links})")
klopt(not _mist, "vertalingen: template.json is bij (draai anders: python3 tools/collect-translations.py)"
      + (f"; mist {len(_mist)}: {_mist[:2]}" if _mist else ""))

# B642: the names of startup apps, keyboards and time zones are such texts too, and a program shows what a volunteer made of
# them. For a keyboard that BugOS has no name for, the keyboard list of the system (xkb) has names in the same language.
_autostart = Path(tempfile.mkdtemp(prefix="bugos-names-", dir=TMP)) / "autostart"
_autostart.mkdir()
(_autostart / "org.kde.kdeconnect.daemon.desktop").write_text("[Desktop Entry]\nType=Application\nExec=sh\n")
_german_names = {"KDE Connect (link your phone)": "KDE Connect (dein Handy)", "Belgian (AZERTY)": "Belgisch (AZERTY)",
                 "Athens": "Athen", "Europe": "Europa"}
_shown = subprocess.run([sys.executable, "-c", """
import gettext, json, types
import bugos_base
bugos_base.TAAL, bugos_base._CATALOGUS = "de", json.loads(NAMES)
gettext.translation = lambda domain, languages, fallback: types.SimpleNamespace(gettext=lambda text: f"{text} {languages[0]}")
import bugos_config as bi, bugos_desktop
print(json.dumps([bugos_desktop.opstart_lijst()[0].naam, bi.toetsenbord_naam(bi.Indeling("be")),
                  bi.toetsenbord_naam(bi.Indeling("xx"), "Odd"), bi.mooie_zone("Europe/Athens")]))
""".replace("NAMES", repr(json.dumps(_german_names)))], capture_output=True, text=True, timeout=60, check=False, env={
    **os.environ, "PYTHONPATH": str(PYTHON), "XDG_CONFIG_DIRS": str(_autostart.parent)})
klopt(_german_names.keys() <= _nu and _shown.stdout.strip() == json.dumps(
    ["KDE Connect (dein Handy)", "Belgisch (AZERTY)", "Odd de", "Athen (Europa)"]),
      "translations: startup apps, keyboards and time zones have their names in every language (not in the list: "
      f"{sorted(_german_names.keys() - _nu)}; shown: {_shown.stdout or _shown.stderr[-300:]})")
# B409: what a volunteer translated is never thrown away, a bash text is in the list as the script asks for it, and the ones
# with a variable in them are counted: those are different every time. The tool works on its own small copy of BugOS here.
_small = TMP / "translations-tool"
(_small / "usr").mkdir(parents=True)
(_small / "usr/app.py").write_text('t("Instellingen", "Settings")\nt("Zoeken", "Search")\n', encoding="utf-8")
_line = r't "Zeg \"hallo\" voor \$5\nen dag" "Say \"hello\" for \$5\nand bye"'
(_small / "usr/script.sh").write_text(r'''#!/usr/bin/bash
LINE
t "$n is klaar" "$n is ready"
t \
    "Open de map $(basename -- "$map")" "Open the folder $(basename -- "$map")"
sort -t "," "$file"   # not a text
'''.replace("LINE", _line), encoding="utf-8")
_asked = subprocess.run(["bash", "-c", "t() { printf %s \"$2\"; }\n" + _line], capture_output=True, text=True).stdout
_places = _vm.BRONNEN, _vm.DOEL, _vm.ROOT, sys.argv
_vm.BRONNEN, _vm.DOEL, _vm.ROOT = _small / "usr", _small / "translations", _small


def _collect(*args: str) -> tuple[int, str]:
    sys.argv = ["collect-translations.py", *args]
    with contextlib.redirect_stdout(io.StringIO()) as said:
        code = _vm.main()
    return code, said.getvalue()


_collect("de")
_german = _small / "translations/de.json"
_has = json.loads(_german.read_text(encoding="utf-8"))
klopt(set(_has) == {"Settings", "Search", _asked} and _asked == r'Say "hello" for $5\nand bye',
      f"translations: a text of a bash script is in the list as the script asks for it ({list(_has)})")
_german.write_text(json.dumps({"Settings": "Einstellungen", "A text of last year": "Ein alter Text", "Never translated": ""}))
_code, _said = _collect("de")
_after = json.loads(_german.read_text(encoding="utf-8"))
klopt(_code == 0 and _after == {"Settings": "Einstellungen", "Search": "", _asked: "", "A text of last year": "Ein alter Text"}
      and "A text of last year" in _said,
      f"translations: a translation of a text that is gone stays, and the tool says so ({_after}, {_said!r})")
klopt("2 in bash" in _said, f"translations: the tool says how many bash texts have a variable in them ({_said!r})")
_there = sorted(x.name for x in _german.parent.iterdir())
_answers = [_collect("--help"), _collect("de", "fr"), _collect("German")]
klopt([c for c, _x in _answers] == [0, 2, 2] and all("collect-translations.py" in x for _c, x in _answers)
      and sorted(x.name for x in _german.parent.iterdir()) == _there,
      f"translations: --help is not a language ({[c for c, _x in _answers]}, {sorted(x.name for x in _german.parent.iterdir())})")
# B625: the ways in which a text reaches t() under a name, and two that cannot be followed.
(_small / "usr/tables.py").write_text('''
SHORT = {"off": ("Uit", "Off")}
def of_a_disk(n): return "schijf", f"disk {n}"
''')
(_small / "usr/names.py").write_text('''
import json
from dataclasses import dataclass
from tables import SHORT, of_a_disk
from bugos_base import t
STATES = {"on": ("Aan", "On"), **SHORT}
STATES["busy"] = ("Bezig", "Busy")
ROWS = [(1, "Een", "One"), (2, "Twee", "Two")]
ROWS.append((3, "Drie", "Three"))
PLACE = "Overal", "Everywhere"
class Page:
    title_nl = title_en = ""
    def show(self): return t(self.title_nl, self.title_en)
class Sound(Page):
    title_nl, title_en = "Geluid", "Sound"
@dataclass
class Key:
    code: str
    nl: str
    en: str = "Some key"
def row(nl, en="A row"): return label(t(nl, en))
def clicked(nl, en): return t(nl, en)
def show(state, keys=(Key("Up", "Omhoog", en="Up"), Key("X", "Een toets"))):
    for n, nl, en in ROWS:
        if n > 9:
            nl, en = PLACE
        row(t(nl, en))
    row("Rij", "Row")
    row("Een rij")
    connect(clicked)
    return [t(key.nl, key.en) for key in keys], t(*STATES.get(state, (state, state))), t(*of_a_disk(state))
def read(path): return t(*json.loads(path))
def rest(chosen): return [t(nl, en) for nl, en in sorted(OTHER.values())], t(*(chosen or ("Geen", "None")))
OTHER = {1: ("Ander", "Other")}
rest(None)
''')
(_small / "usr/classes.py").write_text('''
from bugos_base import t as text
class Row:
    def __init__(self, nl, en): self.text = text(nl, en)
class Big(Row): pass
class Small(Row):
    def __init__(self): super().__init__("Klein", "Small")
Big("Groot", "Big")
STATE = "Niets", "Nothing"
def begin():
    global STATE
    STATE = "Begonnen", "Started"
def state(): return text(*STATE)
''')
_code, _said = _collect()
_by_name = {*json.loads((_small / "translations/template.json").read_text(encoding="utf-8"))} - {"Settings", "Search", _asked}
_expected = {"On", "Off", "Busy", "One", "Two", "Three", "Everywhere", "Sound", "Some key", "Up", "A row", "Row", "Other", "None",
             "Big", "Small", "Nothing", "Started"}
klopt(_by_name == _expected, f"translations: a text from a table, a class or an argument is in the list (missing "
      f"{sorted(_expected - _by_name)}, too many {sorted(_by_name - _expected)})")
klopt("names.py:22 t(nl, en)" in _said and "names.py:32 t(*json.loads(path))" in _said and _said.count("names.py") == 2
      and "1 in Python" in _said, f"translations: the tool names the calls whose text it cannot find ({_said!r})")
# B414: one typing mistake in what a volunteer sends in, '{Link}' for '{link}', and the page with that text did not open. BugOS
# leaves such a translation out and writes in the journal which one, the tool names it too, and BugOS comes with none.
_typed = {"Only with the {link} theme.": "Nur mit dem Design {Link}.", "{} files": "Dateien", "Delete {name}?": "{name löschen?",
          "%s is ready": "fertig"}
_right = {"{n} of {total}": "{total}, davon {n}", "Settings": "Einstellungen"}
_german.write_text(json.dumps(_typed | _right), encoding="utf-8")
_folder, bugos_base.VERTALINGEN = bugos_base.VERTALINGEN, _german.parent
with contextlib.redirect_stderr(io.StringIO()) as _journal:
    _used = bugos_base._catalogus("de")
bugos_base.VERTALINGEN = _folder
klopt(_used == _right, f"translations: one with other parts in {{}} than the text is not used ({sorted(_used)})")
_log = _journal.getvalue().splitlines()
klopt(len(_log) == 1 and "de.json" in _log[0] and all(x in _log[0] for x in _typed) and "Settings" not in _log[0],
      f"translations: the journal says which ones are not used, in one line ({_log})")
_code, _said = _collect("de")
_named = _said.partition("{}")[2]
klopt(all(x in _named for x in _typed) and "davon" not in _named and _typed.items() <= json.loads(_german.read_text()).items(),
      f"translations: the tool names those, and leaves them in the file ({_said!r})")
_vm.BRONNEN, _vm.DOEL, _vm.ROOT, sys.argv = _places
_shipped = {p.name: _vm.other_parts(json.loads(p.read_text(encoding="utf-8")))
            for p in _vm.DOEL.glob("*.json") if p.name != "template.json"} if hasattr(_vm, "other_parts") else None
klopt(_shipped is not None and not any(_shipped.values()), f"translations: BugOS comes with none of those ({_shipped})")

# B033: a text with a count also has words for one: '1 file', not '1 files'. Every t("..", "..") whose English text puts
# a number before one of these plurals sits next to a comparison with 1 (n == 1, n > 1, ...).
_COUNTED = ("albums|apps|attempts|bytes|changes|characters|cores|days|devices|differences|documents|files|folders|fonts|"
            "games|hours|items|lines|minutes|months|networks|packages|pages|parts|people|photos|pictures|printers|"
            "problems|processes|programs|reports|results|seconds|shortcuts|songs|things|threads|times|updates|videos|weeks")
# These numbers are never 1, with the reason.
_NEVER_ONE = {
    ("bugos_captures.py", "seconds"): "the shortest choice is 15 seconds",
    ("bugos_files_move.py", "hours"): "max(2, ...)",
    ("bugos_files_move.py", "seconds"): "rounded to tens",
    ("bugos_nearby_share.py", "files"): "one file shows its own name",
    ("bugos-settings", "days"): "only after 7 days",
    ("bugos-task-manager", "processes"): "Task Manager itself and its Python child are always there",
    ("bugos_tasks_views.py", "services"): "a running system has many",
}


def _without_one(pad: Path) -> list[str]:
    bron = pad.read_text(encoding="utf-8")
    boom = ast.parse(bron)
    ouder = {k: n for n in ast.walk(boom) for k in ast.iter_child_nodes(n)}

    def met_een(n) -> bool:
        """Does this piece of code compare something with 1 (or with 2: n < 2, n >= 2)?"""
        return any(isinstance(c, ast.Compare) and any(isinstance(x, ast.Constant) and x.value in (1, 2)
                                                      for x in [c.left, *c.comparators]) for c in ast.walk(n))
    uit = []
    for n in ast.walk(boom):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "t" and len(n.args) == 2):
            continue
        engels = "".join(x.value if isinstance(x, ast.Constant) else "{}" for x in ast.walk(n.args[1])
                         if (isinstance(x, ast.Constant) and isinstance(x.value, str) and
                             not isinstance(ouder.get(x), ast.FormattedValue)) or isinstance(x, ast.FormattedValue))
        m = re.search(rf"(?<!at most )(?<!At most )(?<!at least )(?<!At least )\{{[^}}]*\}} (?:more |smaller |changed |other |firmware )*"
                      rf"({_COUNTED})\b", engels)
        if not m or (pad.name, m.group(1)) in _NEVER_ONE or met_een(n.args[1]):
            continue
        # The statement it is in, the 'if's around it, and an 'if' before it in the same block that returns.
        goed, k = False, n
        while k in ouder and not goed:
            p = ouder[k]
            if isinstance(p, (ast.IfExp, ast.If)):
                goed = met_een(p.test)
            for blok in ("body", "orelse"):
                rij = getattr(p, blok, None)
                if isinstance(rij, list) and k in rij:
                    goed = goed or any(isinstance(v, ast.If) and met_een(v.test) and isinstance(v.body[-1], ast.Return)
                                       for v in rij[:rij.index(k)])
            if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                break
            k = p
        if not goed:
            uit.append(f"{pad.name}:{n.lineno} {engels[:60]!r}")
    return uit


_een = []
for _p in sorted(_vm.BRONNEN.rglob("*")):
    if _p.is_file() and "__pycache__" not in _p.parts and (
            _p.suffix == ".py" or _p.read_bytes()[:40].startswith(b"#!/usr/bin/python3")):
        _een += _without_one(_p)
# The same in QML: tr(nl, en) with a number (%1, or n + " ...") before a plural has a '=== 1' just before it.
for _p in sorted(_vm.BRONNEN.rglob("*.qml")):
    _qml = _p.read_text(encoding="utf-8")
    for _m in re.finditer(rf'\btr\([^\n]*?(?:%\d|\+ ") ?(?:new |more |other )*({_COUNTED}|notifications|windows)\b', _qml):
        if not re.search(r"=== 1\b|> 1\b", _qml[max(0, _m.start() - 160):_m.start()]):
            _een.append(f"{_p.name}:{_qml[:_m.start()].count(chr(10)) + 1} {_m.group(0)[-50:]!r}")
klopt(not _een, f"texts: every text with a count has words for one ('1 file', not '1 files') "
                f"({len(_een)} without: {'; '.join(_een)})")

# B606: BugOS speaks like an operating system, not like a person ("I cannot find this file", "Sadly, that did not work"):
# no "I", no exclamation, "sign in" and "sign out" (never "log in"), and one "…" in place of three dots.
_CHATTY = re.compile(r"\b(?:sadly|unfortunately|oops|whoops|hooray|yay|no worries|don't worry|see you)\b|\bplease try\b|"
                     r"(?:^|[.!?]\s)tip:|\b(?:done|ready|great|nice)!|\.\.\.|\b(?<!\.)(?:log(?:ged|ging|s)?[ -](?:in|out|on|off)|login)\b|"
                     r"\b(?-i:I) (?:can|cannot|can't|do|don't|did|didn't|found|could|couldn't|am|will|won't|see|know)\b", re.I)
_QML_TR = re.compile(r'\btr\(\s*(?:"(?:[^"\\]|\\.)*"[\s+]*)+,\s*((?:"(?:[^"\\]|\\.)*"[\s+]*)+)')


def _english_texts(pad: Path) -> list[tuple[int, str]]:
    """Every English text of t() and tr() in this file, with its line (a changing piece of it is {})."""
    bron = pad.read_text(encoding="utf-8", errors="ignore")
    if pad.suffix in (".qml", ".js"):
        return [(bron[:m.start()].count("\n") + 1, "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', m[1])))
                for m in _QML_TR.finditer(bron)]
    if pad.suffix == ".sh" or bron.startswith("#!/usr/bin/bash"):
        return [(bron[:m.start()].count("\n") + 1, m[2]) for m in _vm.BASH_T.finditer(bron)]
    if not (pad.suffix == ".py" or bron.startswith("#!/usr/bin/python3")):
        return []
    return [(n.lineno, "".join(x.value if isinstance(x, ast.Constant) else "{}" for x in
                               (n.args[1].values if isinstance(n.args[1], ast.JoinedStr) else [n.args[1]])
                               if not isinstance(x, ast.Constant) or isinstance(x.value, str)))
            for n in ast.walk(ast.parse(bron))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "t" and len(n.args) == 2]


_texts = [(f"{_p.name}:{_line}", _t) for _p in sorted(_vm.BRONNEN.rglob("*"))
          if _p.is_file() and not _p.is_symlink() and "__pycache__" not in _p.parts
          and (_p.suffix in (".py", ".qml", ".js", ".sh") or not _p.suffix) for _line, _t in _english_texts(_p)]
_chatty = [f"{_w} {_t[:70]!r}" for _w, _t in _texts if _CHATTY.search(_t)]
klopt(len(_texts) > 5000 and not _chatty, "texts: short and businesslike, 'sign in' and '…' "
      f"({len(_texts)} texts; {len(_chatty)} are not: {'; '.join(_chatty)})")
_try = ["I cannot find this file.", "Sadly, that did not work.", "Please try again.", "Done! You can close this.", "Looking...",
        "Tip: hold Shift.", "Log out", "Login screen", "You are logged in.", "See you tomorrow!"]
klopt(all(_CHATTY.search(x) for x in _try) and not any(_CHATTY.search(x) for x in (
      "What it said is in output.log in the folder.", "Signed in", "Done", "Try again", "Looking…", "Wi-Fi can be slow",
      "I choose when", "I'm going to play games", "Sign-in options", "Use a log file")),
      "texts: that check knows chatty words from ordinary ones")

# B601: in the image (PySide6 6.11) an error that leaves QThread.run() freezes the whole program for good; this PC goes on.
# So run() of every thread has @thread_run (bugos_base): the error goes to the journal and the thread ends as usual.
def _open_runs(sources: dict[str, str]) -> tuple[int, list[str]]:
    """(how many, which ones are without it): run() of a QThread or QRunnable, also through a class of our own."""
    def name(node) -> str:
        node = node.func if isinstance(node, ast.Call) else node
        return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""
    classes = [(where, c) for where, text in sources.items() for c in ast.walk(ast.parse(text)) if isinstance(c, ast.ClassDef)]
    threads, before = {"QThread", "QRunnable"}, 0
    while len(threads) > before:
        before = len(threads)
        threads |= {c.name for _where, c in classes if any(name(b) in threads for b in c.bases)}
    runs = [(where, c.name, f) for where, c in classes if any(name(b) in threads for b in c.bases)
            for f in c.body if isinstance(f, ast.FunctionDef) and f.name == "run"]
    return len(runs), [f"{where}:{f.lineno} {cls}.run" for where, cls, f in runs
                       if not any(name(d) == "thread_run" for d in f.decorator_list)]


klopt(_open_runs({"a": "class A(QtCore.QThread):\n def run(self): pass",
                  "b": "class B(A):\n def run(self): pass\nclass C(B):\n @base.thread_run\n def run(self): pass\n"
                       "class D(QRunnable):\n @thread_run(failed=x)\n def run(self): pass\nclass E:\n def run(self): pass"})
      == (4, ["a:2 A.run", "b:2 B.run"]), "threads: this check finds a run() without @thread_run")
_programs = {}
for _p in sorted([*SYSTEM.rglob("*"), *(ROOT / "iso_live").rglob("*")]):
    if _p.is_file() and not _p.is_symlink() and "__pycache__" not in _p.parts and (
            _p.suffix == ".py" or re.match(rb"#!.*python", _p.read_bytes()[:60])):
        _programs[_p.name] = _p.read_text(encoding="utf-8")
_count, _open = _open_runs(_programs)
klopt(_count >= 19 and not _open, f"B601: an error in a thread never freezes a program: every run() has @thread_run "
                                  f"({_count} in {len(_programs)} files; without: {_open})")


# B424: a thread does not use a signal of a dialog, a page or a tab: that can go at the same moment, and then the whole program
# is gone. in_own_thread and op_achtergrond (bugos_settings_onderdelen) bring the answer.
def _signals_of_windows(name: str, text: str) -> set[str]:
    out = set()
    for f in (x for x in ast.walk(ast.parse(text)) if isinstance(x, ast.FunctionDef)):
        started = {k.value.id for c in ast.walk(f) if isinstance(c, ast.Call) and ast.unparse(c.func).endswith("Thread")
                   for k in c.keywords if k.arg == "target" and isinstance(k.value, ast.Name)}
        for work in (x for x in ast.walk(f) if isinstance(x, ast.FunctionDef) and x is not f and x.name in started):
            own = {a.arg for a in work.args.args}   # (what it gets with it, stays as long as it runs)
            out |= {f"{name}.{f.name}" for c in ast.walk(work) if isinstance(c, ast.Call)
                    and re.match(r"(\w+)\..*\bemit$", ast.unparse(c.func)) and ast.unparse(c.func).split(".")[0] not in own}
    return out


_MAIN = {"bugos-fotos.als_achtergrond", "bugos_disks_venster.lees_gezondheid", "bugos_reader.ask"}   # goes when the program ends
klopt(_signals_of_windows("x", "def a(self):\n def w():\n  self.done.emit(1)\n threading.Thread(target=w).start()\n"
                               "def b(self):\n def w(to=self.to):\n  to.done.emit(1)\n threading.Thread(target=w).start()") == {"x.a"},
      "threads: this check finds a thread that uses a signal of its window")
_loose = set().union(*(_signals_of_windows(Path(n).stem, x) for n, x in _programs.items()))
klopt(_loose == _MAIN, f"B424: a thread does not use a signal of a window that can go (these do: {sorted(_loose - _MAIN)}; "
                       f"gone from this test: {sorted(_MAIN - _loose)})")
# B672, B688: bugos_base has the one way to write a number with decimals (number) and the size of a file (size_text). Memory counts in
# units of 1024 (bugos_tasks.memory_size); what a log says stays as it is.
_own_ways = {
    "a decimal sign": r"""replace\(["']\.["'], ?(?:["'],|t\()""",
    "a row of units": r"""["'][kK]B["'],? ?["']MB["']|["']MB["'],? ?["'][GT]B["']|["']MB["'], \d+\)""",
    "a language as text": r"""\bt\("nl", "en"\) == "nl\"""",
}
_found = {what: sorted(name for name, text in _programs.items() if re.search(way, text)) for what, way in _own_ways.items()}
klopt(_found == {"a decimal sign": ["bugos_base.py"], "a row of units": ["bugos_base.py", "bugos_tasks.py"], "a language as text": []},
      f"B672/B688: one way to write numbers and sizes ({_found})")
_points = {name for name, text in _programs.items() if re.search(r"\{[^{}]*:\.[1-9]f\}", text)}
_not_shown = {"bugos_memory.py", "bugos_power.py", "bugos_sleep.py", "bugos_troubleshoot.py",       # for the journal
              "bugos-start-data", "bugos_config_zien.py", "bugos_overstap_toepassen.py", "bugos_network_sign_in.py", "bugos_pdf_edit.py",
              "bugos_tasks_perf.py"}      # for another program, a file or a style sheet
klopt(_points == _not_shown, f"B672: every number with decimals that you see goes through number() (these too: {sorted(_points - _not_shown)}; "
                             f"gone from this test: {sorted(_not_shown - _points)})")
_r = subprocess.run([sys.executable, "-c", """
import sys
from PySide6.QtCore import QCoreApplication, QThread, QTimer, Signal
from bugos_base import thread_run
app = QCoreApplication([])
class Job(QThread):
    done = Signal(str)
    @thread_run(failed=lambda self: self.done.emit("told"))
    def run(self):
        raise ValueError("first")
class Plain(QThread):
    @thread_run
    def run(self):
        sys.exit("second")
class Good(QThread):
    @thread_run
    def run(self):
        got.append("good")
got = []
jobs = [Job(), Plain(), Good()]
jobs[0].done.connect(got.append)
for job in jobs:
    job.finished.connect(lambda: got.append("finished"))
    job.finished.connect(lambda: got.count("finished") == 3 and app.quit())
    job.start()
QTimer.singleShot(20000, app.quit)
app.exec()
print(sorted(got))
"""], capture_output=True, text=True, timeout=60, env={**os.environ, "PYTHONPATH": str(PYTHON), "QT_QPA_PLATFORM": "offscreen"})
klopt(_r.stdout.strip() == "['finished', 'finished', 'finished', 'good', 'told']" and "ValueError: first" in _r.stderr
      and "SystemExit: second" in _r.stderr,
      f"B601: after an error 'finished' still comes, the window is told, and the error is in the log "
      f"({_r.stdout.strip() or _r.stderr[-200:]})")


# B478, B564: a text that is not BugOS's own (the name of a file, a radio station or a window, a song, a command line) is
# shown as it is. In a tooltip, a message box, a label and a Text in QML, Qt looks itself whether it is HTML, and reads what
# it points to: a radio station with <img src="/dev/zero"> in its name filled the memory, and Music was gone. So a tooltip
# or a message box gets such a text through platte_tip(), the text of a notification goes through note_text(), and a label
# or a Text has a text format. Only a text that stands in the call itself can do without.
def _name_of(n) -> str:
    """setToolTip for self.list.setToolTip."""
    return getattr(n, "attr", "") or getattr(n, "id", "")


def _own_words(n) -> bool:
    """Does this text stand in the program itself, or is it made safe?"""
    if isinstance(n, ast.Call):
        return _name_of(n.func) in ("platte_tip", "toolTip") or _name_of(n.func) == "t" and all(map(_own_words, n.args))
    if isinstance(n, ast.IfExp):
        return _own_words(n.body) and _own_words(n.orelse)
    if isinstance(n, ast.BoolOp):
        return all(map(_own_words, n.values))
    if isinstance(n, ast.BinOp):
        return _own_words(n.left) and _own_words(n.right)
    if isinstance(n, ast.Subscript):
        return isinstance(n.value, ast.Dict) and all(map(_own_words, n.value.values))
    return isinstance(n, ast.Constant)


def _guessed(name: str, source: str) -> list[str]:
    """The places in a Python program where a text from outside can be taken for HTML."""
    nodes = [*ast.walk(ast.parse(source))]
    parent = {k: n for n in nodes for k in ast.iter_child_nodes(n)}
    texts = []

    def around(n, *kinds):
        while n in parent and not isinstance(n := parent[n], kinds):
            pass
        return n

    def calls(n):
        return [c for c in ast.walk(n) if isinstance(c, ast.Call)]

    for n in nodes:
        what = _name_of(getattr(n, "func", n))
        if isinstance(n, ast.Call) and what in ("setToolTip", "setTabToolTip", "setStatusTip", "setWhatsThis"):
            texts.append(n.args[-1])
        elif isinstance(n, ast.Call) and what == "showText" and _name_of(n.func.value) == "QToolTip":
            texts.append(n.args[1])
        elif isinstance(n, ast.Call) and _name_of(getattr(n.func, "value", None)) in ("QMessageBox", "QInputDialog"):
            texts.append(n.args[2])                                     # QMessageBox.question(window, title, text)
        elif isinstance(n, ast.Call) and what == "setLabelText":
            texts.append(n.args[0])
        elif isinstance(n, ast.Call) and what in ("QLabel", "QMessageBox"):
            made = parent[n].targets[0] if isinstance(parent[n], ast.Assign) else getattr(parent[n], "target", None)
            inside = around(n, ast.ClassDef if isinstance(made, ast.Attribute) else ast.FunctionDef)
            later = [c for c in calls(inside) if isinstance(c.func, ast.Attribute) and made is not None
                     and ast.unparse(c.func.value) == ast.unparse(made)]
            if "setTextFormat" not in [c.func.attr for c in later]:
                texts += (n.args[:1] if what == "QLabel" else n.args[2:3]) + [   # QMessageBox(icon, title, text)
                    c.args[0] for c in later if c.func.attr in ("setText", "setInformativeText")]
        elif isinstance(n, ast.ClassDef) and "QLabel" in map(_name_of, n.bases):
            if "setTextFormat" not in [_name_of(c.func) for c in calls(n)]:
                texts += [c.args[0] for c in calls(n) if c.args and _name_of(c.func) in ("setText", "__init__")]
        elif what == "ToolTipRole":
            use = around(n, ast.Call, ast.If)
            if isinstance(use, ast.Call):                               # item.setData(0, ToolTipRole, text); data() reads it
                after = use.args.index(n) + 1 if n in use.args else 0
                texts += [] if _name_of(use.func) == "data" else [use.args[after if after < len(use.args) else -2]] if after else [use]
            else:                                                       # in data(): if role == ToolTipRole: return text
                texts += [r.value for x in use.body for r in ast.walk(x) if isinstance(r, ast.Return) and r.value is not None]
                texts += [] if isinstance(parent[n], ast.Compare) and isinstance(parent[n].ops[0], ast.Eq) else [n]
        elif what == "Notify" or isinstance(n, ast.Constant) and n.value in ("notify-send", "Notify"):
            if "note_text" not in [_name_of(c.func) for c in calls(around(n, ast.FunctionDef))]:
                sent = parent[n]
                last = (getattr(sent, "elts", None) or getattr(sent, "args", None) or [n])[-1]    # for notify-send: the text
                last = last.elts[-1] if isinstance(last, ast.List) else last
                options = str(getattr(last, "value", "")).startswith("-")
                texts.append(last if getattr(n, "value", "") == "notify-send" and not options else sent)
    return [f"{name}:{x.lineno} {' '.join(ast.unparse(x).split())[:70]}" for x in texts if not _own_words(x)]


def _qml_elements(source: str) -> list[tuple[str, int, dict[str, str]]]:
    """The elements of a QML file: type, line, and what its own properties are set to. Strings come back as "___", and
    comments, children and pieces of JavaScript are left out."""
    def blank(m: re.Match) -> str:
        x = m.group()
        return re.sub(r"[^\n]", " ", x) if x[:2] in ("//", "/*") else x[0] + re.sub(r"[^\n]", "_", x[1:-1]) + x[-1]

    text = re.sub(r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`"""
                  r"""|(?<=[=(,:;!&|?\[])\s*/(?![*/])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/""", blank, source)
    chars, stack, out = [*text], [], []
    for m in re.finditer(r"[{}]", text):
        if m.group() == "{":
            stack.append((re.search(r"((?:\w+\.)*[A-Z]\w*)?\s*$", text[max(0, m.start() - 200):m.start()]).group(1), m.end()))
            continue
        kind, start = stack.pop()
        body = "".join(chars[start:m.start()])
        chars[start:m.start()] = [""] * (m.start() - start)              # what stands in it is not of its parent
        marks = [*re.finditer(r"(?:^|[;\n])[ \t]*(?:readonly +|required +)*(?:property +(?!color)[\w.<>]+ +)?([a-z][\w.]*|[A-Z]\w*\.\w+)[ \t]*:",
                              body)] if kind else []
        props = {}
        for x, y in zip(marks, [*marks[1:], None]):
            value = re.split(r";|\n\s*(?=(?:\w+\.)*[A-Z]\w*\s*\{|(?:function|signal|property|component)\b)",
                             body[x.end():y.start() if y else len(body)])[0]
            props[x.group(1)] = " ".join(value.split())
        out += [(kind, source.count("\n", 0, start) + 1, props)] if kind else []
    return out


def _qml_guessed(name: str, source: str) -> list[str]:
    """The same for a QML file: a Text or a Label has a textFormat or its text stands there, and a tooltip only has the latter."""
    def own(x: str | None) -> bool:
        x = re.sub(r'(?:\w+\.)*tr\("_*", "_*"\)|Math\.round\(\w+\) \+ "_*"', '""', x or "?")
        while x != (x := re.sub(r'[^?:()]+\? *"_*" *: *("_*")(?=$|\))', r"\1", re.sub(r'\(("_*")\)', r"\1", x))):
            pass
        return re.fullmatch(r'"_*"', x) is not None

    elements, out = _qml_elements(source), []
    for kind, line, props in elements:
        if kind.split(".")[-1] in ("Text", "Label") and "textFormat" not in props and not own(props.get("text")):
            out.append(f"{name}:{line} {kind} {props.get('text', '(set elsewhere)')[:60]}")
        for tip in ("ToolTip.text", *(["toolTipMainText", "toolTipSubText"] if "toolTipTextFormat" not in props else [])):
            x = props.get(tip, '""')
            other = [p[x.split(".")[-1]] for _k, _r, p in elements if x.split(".")[-1] in p]     # tip.name: what 'name' is set to
            if not own(x) and not own(props.get(x)) and not (re.fullmatch(r"[\w.]+", x) and other and all(map(own, other))):
                out.append(f"{name}:{line} {tip} {x[:60]}")
    return out


_seen = [len(_guessed("", x)) for x in (
    "w.setToolTip(p.name)", "w.setToolTip(platte_tip(p.name))", "w.setToolTip(t('Weg', 'Gone') if gone else '')",
    "w.setToolTip(t(f'Weg: {x}', f'Gone: {x}'))", "tabs.setTabToolTip(0, str(path))", "QToolTip.showText(pos, name, w)",
    "item.setData(0, Qt.ToolTipRole, name)", "put(item, name, Qt.ToolTipRole)", "item.setData(Qt.ToolTipRole, platte_tip(name))",
    "def data(self, i, role):\n if role == Qt.ToolTipRole:\n  return self.name",
    "QMessageBox.warning(self, 'Copy', name)", "QMessageBox(QMessageBox.Icon.Warning, 'Copy', name)",
    "def f():\n x = QLabel(name)", "def f():\n x = QLabel()\n x.setText(name)", "def f():\n x = QLabel(name)\n x.setTextFormat(PLAIN)",
    "def f():\n run(['notify-send', '-i', 'x', title, name])", "def f():\n run(['notify-send', '-i', 'x', title, note_text(name)])")]
klopt(_seen == [1, 0, 0, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 0, 1, 0], f"texts: this check finds a name that Qt can take for HTML ({_seen})")
_seen = [len(_qml_guessed("", x)) for x in (
    "Text { text: model.name }", "Text { text: model.name; textFormat: Text.PlainText }", 'Text { text: root.tr("Weg", "Gone") }',
    "Item { ToolTip.text: model.name }", 'Item { ToolTip.text: open ? root.tr("Dicht", "Close") : root.tr("Open", "Open") }')]
klopt(_seen == [1, 0, 0, 1, 0], f"texts: and the same in QML ({_seen})")
# B420: a menu that a function makes for one time, for a right click or a "…" button, goes away when it closes: for_once. A QMenu
# with a parent stays in memory for as long as that is there: 31 kB for each right click in Files.
_KEPT = {"bugos-knip.__init__", "bugos-rekenmachine._maak_menu",        # one menu for the whole window
         "bugos-teksteditor._submenu", "bugos-muziek._playlist_menu",   # a part of another menu
         "bugos_webview.menu"}                                          # contextMenuEvent throws it away, also when it is empty


def _menus_left(name: str, source: str) -> set[str]:
    calls = [(f, c) for f in ast.walk(ast.parse(source)) if isinstance(f, ast.FunctionDef)
             and not re.search("WA_DeleteOnClose|deleteLater", ast.unparse(f)) for a in ast.walk(f)
             if isinstance(a, ast.Assign) and isinstance(a.targets[0], ast.Name) for c in ast.walk(a.value) if isinstance(c, ast.Call)]
    once = {id(c.args[0]) for _f, c in calls if _name_of(c.func) == "for_once"}
    return {f"{name}.{f.name}" for f, c in calls if _name_of(c.func) == "QMenu" and id(c) not in once}


# B676: BugOS's style sheet gives the arrow of a drop-down list a place of its own size, and there Qt draws none. So every such list
# is a DropDown (bugos_widgets), which draws the arrow.
def _without_arrow(name: str, source: str) -> list[str]:
    own = ("QComboBox", "QFontComboBox")
    return [f"{name}:{n.lineno}" for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.Call) and _name_of(n.func) in own
            or isinstance(n, ast.ClassDef) and n.name != "DropDown" and any(_name_of(b) in own for b in n.bases)]


def _without_name(name: str, source: str) -> list[str]:
    """B689: a drop-down list that no setAccessibleName names, in the function that makes it (self.x: anywhere). What it is for is not
    in the list itself, and a screen reader would read only its value."""
    tree = ast.parse(source)
    around = {}
    for f in ast.walk(tree):     # (from the outside to the inside, so the function closest to the call stays)
        if isinstance(f, ast.FunctionDef):
            around.update({id(n): f for n in ast.walk(f)})
    into = {id(n.value): ast.unparse(n.targets[0]) for n in ast.walk(tree) if isinstance(n, ast.Assign)}
    found = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and _name_of(n.func) in ("DropDown", "Keuzelijst"):
            var = into.get(id(n), "")
            named = {ast.unparse(c.func.value) for c in ast.walk(tree if "." in var else around.get(id(n), tree))
                     if isinstance(c, ast.Call) and _name_of(c.func) == "setAccessibleName" and isinstance(c.func, ast.Attribute)}
            found += [f"{name}:{n.lineno}"] if var not in named else []
    return found


_left = set()
_html = []
_lists = []
_unnamed = []
for _p in sorted(_vm.BRONNEN.rglob("*")):
    if not _p.is_file() or "__pycache__" in _p.parts:
        continue
    _kop = _p.read_bytes()[:40]
    if _p.suffix == ".py" or _kop.startswith(b"#!/usr/bin/python3"):
        _html += _guessed(_p.name, _p.read_text(encoding="utf-8"))
        _left |= _menus_left(_p.stem, _p.read_text(encoding="utf-8"))
        _lists += _without_arrow(_p.name, _p.read_text(encoding="utf-8"))
        _unnamed += _without_name(_p.name, _p.read_text(encoding="utf-8"))
    elif _p.suffix == ".qml":
        _html += _qml_guessed(_p.name, _p.read_text(encoding="utf-8"))
    elif _p.suffix == ".sh" or _kop.startswith(b"#!/usr/bin/bash"):     # notify-send with a variable, and no note_text
        _html += [f"{_p.name}: {' '.join(x.split())[:90]}" for x in re.findall(
            r"^[^#\n]*\bnotify-send -(?:\\\n|[^\n])*", _p.read_text(encoding="utf-8"), re.M)
            if re.search(r"(?<!=\")(?<!\\)\$[\w{]", x) and "note_text" not in x]
klopt(not _html, f"texts: Qt and the notifications take no name from outside for HTML ({len(_html)} may: {'; '.join(_html)})")
klopt(_left == _KEPT, f"menus: one that a function makes goes away when it closes, with for_once (not: {sorted(_left - _KEPT)}; "
      f"gone from this test: {sorted(_KEPT - _left)})")
klopt(not _lists, f"drop-down lists: each is a DropDown, which draws its arrow (not: {', '.join(_lists) or '-'})")
klopt(not _unnamed, f"drop-down lists: each gets a name for the screen reader (not: {', '.join(_unnamed) or '-'})")

from bugos_base import note_text  # noqa: E402
_text = '<b>Song</b> & <a href="https://example.org">more</a>\n&lt; \u202e'
_same = {note_text(_text), subprocess.run(["bash", "-c", '. "$1"; note_text "$2"', "x", str(SYSTEM / "usr/share/bugos/lib.sh"), _text],
                                          capture_output=True, text=True, encoding="utf-8").stdout}
klopt(_same == {'&lt;b&gt;Song&lt;/b&gt; &amp; &lt;a href="https://example.org"&gt;more&lt;/a&gt;\n&amp;lt; \ufffd'},
      f"texts: note_text (Python and lib.sh) gives a notification that shows the text as it is ({_same})")

# B060: a button or program the website names in quotes really has that name in BugOS, the installer or BugOS Switch.
_site = (ROOT / "tools" / "website" / "page.html").read_text(encoding="utf-8")
_zichtbaar = _html_teken(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b[\s\S]*?</\1>", " ", _site)))
_elders = (ROOT / "windows-switch" / "BugOS-Switch.ps1").read_text(encoding="utf-8-sig") + "".join(
    p.read_text(encoding="utf-8", errors="ignore") for p in sorted((ROOT / "iso_live" / "src").iterdir()) if p.is_file())
_namen = re.findall(r'"([^"\n]{3,60})"', _zichtbaar)
_onbekend = [n for n in _namen if n not in _sjabloon and n not in _elders]
klopt(len(_namen) >= 5 and not _onbekend,
      f"website: the buttons it names exist ({len(_namen)} names" + (f"; not in BugOS: {_onbekend})" if _onbekend else ")"))
_pakketten = (ROOT / "build_files" / "packages.txt").read_text(encoding="utf-8").split()
klopt("steam" in _pakketten or not re.search(r"Steam[^.]{0,30}built in", _zichtbaar),
      "website: it does not say that Steam is built in (it comes from the Store)")

# B636: a player of Qt stops its sound in a thread of its own, and PySide needs Python there the first time. When the window
# waited for Qt at that moment, both waited for good (see bugos_speler.audio_output). So that is the only place that makes one.
def _made_elsewhere(sources: dict[str, str], made: str, maker: str) -> list[str]:
    """Every other place than `maker` (a function or a class) that makes a `made`, or a class of it."""
    def own(node, inside: bool, found: list) -> list:
        for n in ast.iter_child_nodes(node):
            makes = [n.func] if isinstance(n, ast.Call) else n.bases if isinstance(n, ast.ClassDef) else []
            if not inside and any(isinstance(m, (ast.Name, ast.Attribute))
                                  and made == (m.id if isinstance(m, ast.Name) else m.attr) for m in makes):
                found.append(n.lineno)
            own(n, inside or (isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == maker), found)
        return found
    return [f"{where}:{line}" for where, text in sources.items() for line in own(ast.parse(text), False, [])]


klopt(_made_elsewhere({"a": "x = QAudioOutput(self)\nclass Y(QtMultimedia.QAudioOutput): pass\n"
                            "def audio_output(w):\n return QAudioOutput(w)\ndef f():\n return M.QAudioOutput()\n"},
                      "QAudioOutput", "audio_output")
      == ["a:1", "a:2", "a:6"], "sound: this check finds a QAudioOutput that is not made by audio_output()")
_loose = _made_elsewhere(_programs, "QAudioOutput", "audio_output")
klopt("def audio_output(" in _programs["bugos_speler.py"] and not _loose,
      f"B636: Music and Videos cannot freeze when a sound stops: every QAudioOutput comes from bugos_speler.audio_output "
      f"(others: {_loose})")

# B667: a QMediaPlayer waits for a drive that has stopped answering, for good, and the window with it. bugos_speler.Player does
# not, so that is the only one that makes a QMediaPlayer.
_loose = _made_elsewhere(_programs, "QMediaPlayer", "Player")
klopt(_made_elsewhere({"a": "class Player(Q):\n def f(s):\n  s.p = QMediaPlayer(s)\nx = QMediaPlayer(self)\n"}, "QMediaPlayer", "Player")
      == ["a:4"] and "class Player(" in _programs["bugos_speler.py"] and not _loose,
      f"B667: Music and Videos do not wait for a drive that stops while something plays from it: every QMediaPlayer is in a "
      f"bugos_speler.Player (others: {_loose})")

# B658: with Large text every size is 1.2 times as large, and each is rounded by itself. A circle of px(36) with a corner of
# px(18) became 43 and 22: more than half, and then Qt draws no round corners at all. So half of a size is px(36) // 2.
def _squares(sources: dict[str, str]) -> list[str]:
    """Corners in a style sheet that are half of a size (a circle, a button with round ends), and with Large text more."""
    def called(node) -> str:
        return ast.unparse(node.func).split(".")[-1] if isinstance(node, ast.Call) else ""

    def number(node, names: dict, scale: float):
        """What this is with letters of this size, or None when it is not made of numbers and px()."""
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.Name):
            return number(names.get(node.id), {}, scale)
        if called(node) == "px" and node.args:
            n = number(node.args[0], names, scale)
            return None if n is None else round(n * scale)
        if isinstance(node, ast.BinOp):
            a, b = number(node.left, names, scale), number(node.right, names, scale)
            if a is not None and b:
                return {ast.Add: a + b, ast.Sub: a - b, ast.Mult: a * b, ast.FloorDiv: a // b}.get(type(node.op))
        return None

    def sizes(nodes: list, names: dict, scale: float) -> list:
        """The smallest side of everything with a size of its own."""
        out = []
        for n in nodes:
            if called(n) in ("setFixedSize", "setFixedHeight", "setMinimumHeight") and n.args:
                sides = n.args[0].args if called(n.args[0]) == "QSize" else n.args
                out.append(min((x for x in (number(a, names, scale) for a in sides) if x is not None), default=0))
        return out

    def rules(sheet: ast.JoinedStr, names: dict, scale: float) -> list[tuple[int, list[int]]]:
        """(its corner, its own heights) of each rule in a style sheet."""
        text = "".join(str(x.value) if isinstance(x, ast.Constant) else str(number(x.value, names, scale)) for x in sheet.values)
        return [tuple([int(n) for n in re.findall(rf"(?<![\w-]){what}: *(\d+)px", rule)]
                      for what in ("border-radius", "(?:min-|max-)?height")) for rule in re.findall(r"\{([^{}]*)\}", text)]

    out = []
    for where, text in sources.items():
        nodes = list(ast.walk(ast.parse(text)))
        given = [(n.targets[0].id, n.value) for n in nodes if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)]
        once = [name for name, _v in given]
        names = {name: v for name, v in given if once.count(name) == 1}
        fixed, larger = (sizes(nodes, names, scale) for scale in (1, 1.2))
        for sheet in (n for n in nodes if isinstance(n, ast.JoinedStr)):
            for (corner, own), (big, own_big) in zip(rules(sheet, names, 1), rules(sheet, names, 1.2)):
                for size, large in {*zip(fixed + own, larger + own_big)} if corner else ():
                    if size == 2 * corner[0] and large < 2 * big[0]:
                        out.append(f"{where}: {corner[0]} of {size} px is {big[0]} of {large}")
    return out


klopt([x.split(":")[0] for x in _squares({
    "circle": "b.setFixedSize(QSize(px(36), px(36)))\nf'#b {{ border-radius: {px(18)}px }}'",
    "a name": "d = ui.px(96)\nb.setFixedSize(d, d)\nf'#b {{ border-radius: {ui.px(48)}px }}'",
    "a sum": "b.setMinimumHeight(px(28) + 8)\nf'#a {{ color: {x} }} #b {{ border-radius: {px(18)}px }}'",
    "in the sheet": "f'#b {{ border-radius: {px(8)}px; min-height: {px(16)}px }}'",
    "half": "b.setFixedSize(px(36), px(36))\nf'#b {{ border-radius: {px(36) // 2}px }}'",
    "right": "b.setFixedHeight(px(30))\nf'#b {{ border-radius: {px(15)}px }}'",
    "others": "b.setFixedSize(1, 36)\nf'#b {{ border-radius: {px(18)}px }} #c {{ min-height: {px(36)}px }}'",
})] == ["circle", "a name", "a sum", "in the sheet"], "style: this check finds a circle that is a square with Large text")
_found = _squares(_programs)
klopt(not _found, f"B658: what is round is round with Large text too (squares: {_found})")

# X002: every action, GitHub's own (actions/*) included, is pinned to a full commit (a tag like @v4 can move)
los = []
for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
    for nr, regel in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
        m = re.search(r"uses:\s*([^@\s]+)@(\S+)", regel)
        if m and not re.fullmatch(r"[0-9a-f]{40}", m.group(2)):
            los.append(f"{wf.name}:{nr} {m.group(1)}@{m.group(2)}")
klopt(not los, "workflows: every action is pinned to a full commit SHA" + (f"; by tag: {los}" if los else ""))

# 2026-11-17: in build.yml stond een stapnaam met "versie 2: instellingen" zonder aanhalingstekens. Dan is het hele
# bestand ongeldige YAML: GitHub weigerde de bouw (ook met de hand), en elke push gaf een 'mislukte' ronde zonder jobs.
# Altijd: een '- name:' of 'description:' met nog een ': ' erin moet tussen aanhalingstekens. En als PyYAML er is
# (op GitHub wel), het hele bestand echt inlezen.
_ongeldig = []
for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
    for nr, regel in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
        m = re.match(r"^\s*(?:- )?(?:name|description):\s+(.*)$", regel)
        if m and not m.group(1).startswith(("'", '"', "|", ">", "${{")) and ": " in m.group(1).split(" #")[0]:
            _ongeldig.append(f"{wf.name}:{nr}")
    try:
        import yaml  # noqa: PLC0415
    except ImportError:
        continue
    try:
        yaml.safe_load(wf.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        _ongeldig.append(f"{wf.name}: {str(e).splitlines()[0]}")
klopt(not _ongeldig, "workflows: elk bestand is geldige YAML (geen ': ' in een naam zonder aanhalingstekens)"
      + (f"; fout: {_ongeldig}" if _ongeldig else ""))

# U359-U364: wat BugOS belooft, klopt met wat het doet (de Windows-plaatjes, de verborgen opstartlijst, CI-uitleg).
_ws = (ROOT / ".github/workflows/windows-switch.yml").read_text(encoding="utf-8")
_test = (ROOT / "docs/TESTING.md").read_text(encoding="utf-8")
_welkom = (ROOT / "system_files/usr/bin/bugos-welcome").read_text(encoding="utf-8")
klopt("docs\\images\\switch" in _ws and "docs\\beelden" not in _ws and "switch-1.png" not in _ws,
      "U359: de Windows-workflow zet zijn plaatjes in docs/images/switch (waar README ze laat zien)")
klopt("Shift" in _welkom and "Esc" in _welkom and "Shift" in (ROOT / "README.md").read_text(encoding="utf-8"),
      "U360: 'kies de vorige versie' zegt ook hoe je het (verborgen) opstartmenu ziet: Shift of Esc")
klopt("Every time something changes, GitHub builds" not in _test and "iso-lokaal" not in (ROOT / "docs/ONDERTEKENEN.md").read_text(encoding="utf-8"),
      "U363: TESTING.md en ONDERTEKENEN.md kloppen met de workflows en bestandsnamen")

# U248/U249: geen invoer rechtstreeks in een opdracht (alleen via env), en build.yml leest standaard alleen.
_geplakt = []
for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
    for nr, regel in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
        r = regel.strip().removeprefix("- ")
        if re.match(r"(if|name|description|default|[A-Z_][A-Z0-9_]*):", r) or r.startswith("#"):
            continue   # een voorwaarde, een naam of een env-regel: daar mag het
        if re.search(r"\$\{\{\s*(inputs\.|github\.(ref_name|head_ref|event\.))", r):
            _geplakt.append(f"{wf.name}:{nr}")
klopt(not _geplakt, "workflows: invoer gaat via env, niet rechtstreeks in een opdracht" + (f"; los: {_geplakt}" if _geplakt else ""))
klopt('--annotation org.opencontainers.image.created=' in bouw,
      "build.yml: every BugOS image gets its own build time (not the base's): 'go back' compares versions by it")
klopt(re.search(r"^permissions:\n  contents: read$", bouw, re.M) is not None,
      "build.yml: standaard alleen leesrechten voor elke job")

# B171: computers with BugOS only accept a signed update. build.yml moved 'latest' first and signed after that, so a signing
# service that is down for a moment, or a secret that is gone, left every computer with an update it has to refuse. Here the
# real steps of build.yml run in order, as GitHub does (bash -e -o pipefail), with stand-ins for sudo, podman, skopeo and
# cosign: 'the registry' is a folder with a file per tag (its digest), and a file per signature.
try:
    import yaml  # noqa: PLC0415
except ImportError:
    yaml = None
    print("(no PyYAML here: the steps that publish are not run)")


def _pem(key: str) -> str:
    return f"-----BEGIN PUBLIC KEY-----\n{key}\n-----END PUBLIC KEY-----\n"


def _publish(secret: str, cosign: bool = True, owner: str = "253UgurSahin", tags: str = "latest 2026.12.22", left: str = "",
             accepted: tuple = ("key",)):
    """(did the job succeed, the tags in the registry, the signed digests) of the steps from 'Uploaden' on. accepted: the public
    keys in the BugOS that is 'latest' now (first bugos.pub, then bugos-spare.pub); the secret signs with the key of its name."""
    tmp = Path(tempfile.mkdtemp(dir=TMP))
    (tmp / "tags").mkdir()
    (tmp / "signed").mkdir()
    (tmp / "bin").mkdir()
    (tmp / "tags" / "latest").write_text("sha256:old")
    (tmp / "keys").mkdir()
    for name, key in zip(("bugos.pub", "bugos-spare.pub"), accepted):
        (tmp / "keys" / name).write_text(_pem(key))
    for name, text in {
        "sudo": 'exec "$@"',
        "podman": f'''[ "$1" != run ] || {{ echo "{left}"; exit 0; }}
            [ "$1" = push ] || {{ cat >/dev/null; exit 0; }}
            while [ $# -gt 0 ]; do [ "$1" = --digestfile ] && f=$2; to=$1; shift; done
            printf sha256:new | tee "$f" >"{tmp}/tags/${{to##*:}}"''',
        "git": f'''[ "$1" = show ] && cat "{tmp}/keys/${{2#abc123:system_files/etc/pki/containers/}}"''',
        "skopeo": f'''[ "$1" != inspect ] || {{ echo abc123; exit 0; }}
            [ "$1" = copy ] || exit 1
            for a; do from=$to; to=$a; done
            printf %s "${{from##*@}}" >"{tmp}/tags/${{to##*:}}"''',
        "cosign": f'''[ "$1" != public-key ] || {{ printf '%s' "{_pem(secret)}"; exit 0; }}
            [ "$1" = sign ] || {{ cat >/dev/null; exit 0; }}
            {"" if cosign else 'echo "Error: 503 Service Unavailable" >&2; exit 1'}
            for a; do last=$a; done; [ "$(cat "{tmp}/tags/latest")" = sha256:old ] || touch "{tmp}/too-early"
            touch "{tmp}/signed/${{last##*@}}"'''}.items():
        (tmp / "bin" / name).write_text("#!/usr/bin/env bash\n" + text + "\n")
        (tmp / "bin" / name).chmod(0o755)
    key = "ja" if secret else "nee"
    env = {"PATH": f"{tmp}/bin:/usr/bin:/bin", "GITHUB_ENV": str(tmp / "env"), "GITHUB_REPOSITORY_OWNER": owner,
           "HEEFT_SLEUTEL": key, "REGISTRY": f"ghcr.io/{owner.lower()}", "TAGS": tags, "COSIGN_PRIVATE_KEY": secret,
           "COSIGN_PASSWORD": ""}
    steps = yaml.safe_load(bouw)["jobs"]["bouwen"]["steps"]
    first = next(i for i, step in enumerate(steps) if step.get("name", "").startswith("Uploaden"))
    good = True
    for step in steps[first:]:
        known = {"github.event_name": "schedule", "env.HEEFT_SLEUTEL": key}
        wanted = [re.fullmatch(r"([\w.]+) (==|!=) '([^']*)'", x.strip()).groups() for x in step.get("if", "").split("&&") if x.strip()]
        if "run" not in step or not all((known[a] == c) == (op == "==") for a, op, c in wanted):
            continue
        missing = [x for x in re.findall(r"\$\{?([A-Z_]+)", step["run"]) if x not in {**step.get("env", {}), **os.environ} and
                   not x.startswith(("GITHUB_", "DIGEST"))]
        run = step["run"].replace("/tmp/digest", f"{tmp}/digest").replace("${{ matrix.image }}", "bugos")
        run = re.sub(r"\$\{\{[^}]*\}\}", "x", run)
        more = dict(x.split("=", 1) for x in (tmp / "env").read_text().splitlines()) if (tmp / "env").exists() else {}
        r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", run], env={**env, **more}, capture_output=True, text=True)
        good = r.returncode == 0 and not missing
        if not good:
            break
    return (good, {t.name: t.read_text() for t in (tmp / "tags").iterdir()}, sorted(x.name for x in (tmp / "signed").iterdir()),
            (tmp / "too-early").exists())


if yaml is not None:
    _r = _publish("key")
    klopt(_r == (True, {"latest": "sha256:new", "2026.12.22": "sha256:new"}, ["sha256:new"], False),
          f"B171: publishing: first the version, then the signature, and only then 'latest', the same image ({_r})")
    _r = _publish("key", cosign=False)
    klopt(not _r[0] and _r[1]["latest"] == "sha256:old",
          f"B171: signing does not work: the job fails and 'latest' stays the BugOS that computers accept ({_r})")
    _r = _publish("")
    klopt(_r == (False, {"latest": "sha256:old"}, [], False),
          f"B171: the secret is gone in BugOS' own repository: the job fails, nothing is published ({_r})")
    _r = _publish("", owner="somebody")
    klopt(_r == (True, {"latest": "sha256:old"}, [], False),
          f"B171: a fork without the secret builds and publishes nothing ({_r})")
    _r = _publish("key", left="FEDORA-2026-1 security Important openssl-libs-3.5.6")
    klopt(_r == (False, {"latest": "sha256:new", "2026.12.22": "sha256:new"}, ["sha256:new"], False),
          f"X021: a security update that did not get in: computers get the others, and the job fails ({_r})")
    _r = _publish("key", tags="claude-test")
    klopt(_r == (True, {"latest": "sha256:old", "claude-test": "sha256:new"}, ["sha256:new"], False),
          f"B171: another branch gets its own signed tag, and leaves 'latest' alone ({_r})")
    # X024: computers only accept the keys that they have. Another SIGNING_SECRET (the first one leaked, or was lost) would shut them
    # all out, for good: they refuse this update and every one after it.
    _r = [_publish("new"), _publish("spare", accepted=("key", "spare")), _publish("first", accepted=())]
    klopt((_r[0][0], _r[0][1]["latest"]) == (False, "sha256:old") and (_r[1][0], _r[1][1]["latest"]) == (True, "sha256:new"),
          f"X024: signed with a key that computers do not have: never 'latest'; with the spare key that they have: it is ({_r[:2]})")
    klopt((_r[2][0], _r[2][1]["latest"]) == (True, "sha256:new"), f"X024: nothing known about the keys of 'latest': no obstacle ({_r[2]})")


# X024: which signature a computer accepts. The real lines of system.sh run here, with folders of their own.
def _policy(*keys: str) -> tuple:
    tmp = Path(tempfile.mkdtemp(dir=TMP))
    (tmp / "bin").mkdir()
    (tmp / "policy.json").write_text('{"default": [{"type": "reject"}], "transports": {"docker": {"ghcr.io/ublue-os": [{"type": "x"}]}}}')
    for key in keys:
        (tmp / key).write_text(_pem(key))
    (tmp / "bin" / "systemctl").write_text("#!/bin/sh\n")
    (tmp / "bin" / "systemctl").chmod(0o755)
    text = (ROOT / "build_files" / "system.sh").read_text(encoding="utf-8")
    text = text[text.index("SLEUTEL=/etc/pki/containers/bugos.pub"):text.index("# Wat ujust en de andere")]
    text = text.replace("/etc/pki/containers", str(tmp)).replace("/etc/containers", str(tmp)).replace("/tmp/policy.json", f"{tmp}/new.json")
    r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", text], capture_output=True, text=True,
                       env={"PATH": f"{tmp}/bin:{os.environ['PATH']}", "BEELD_ID": "bugos"})
    docker = json.loads((tmp / "policy.json").read_text())["transports"]["docker"]
    rule = docker.get("ghcr.io/253ugursahin", [{}])[0]
    return (r.returncode, docker["ghcr.io/ublue-os"], rule.get("type"), rule.get("signedIdentity"),
            [Path(x).name for x in rule.get("keyPaths", [rule.get("keyPath", "")])], "keyPath" in rule, "keyPaths" in rule)


_ours = (0, [{"type": "x"}], "sigstoreSigned", {"type": "matchRepository"})
_r = [_policy("bugos.pub"), _policy("bugos.pub", "bugos-spare.pub")]
klopt(_r == [(*_ours, ["bugos.pub"], True, False), (*_ours, ["bugos.pub", "bugos-spare.pub"], False, True)],
      f"X024: a computer accepts BugOS' key, and the spare key when there is one ({_r})")

# B184: the whole ISO goes to the web host under a temporary name. An upload that was cut leaves a part of that day's ISO there,
# and 'put -c' went on in that part with the next ISO. The real step runs here, with a stand-in for lftp that does what lftp 4.9
# does (src/FileCopy.cc): with -c it starts at the size of the file on the host, and does not look at what is in it.
LFTP = '''#!/usr/bin/env python3
import os, sys
from pathlib import Path
here = Path(os.environ["WEB_HOST"])
for cmd in sys.argv[sys.argv.index("-e") + 1].split(";"):
    a = cmd.split()
    if a[:1] == ["cd"]:
        here /= a[1]
    elif a[:1] == ["mkdir"]:
        (here / a[-1]).mkdir(parents=True, exist_ok=True)
    elif a[:1] == ["rm"]:
        (here / a[-1]).unlink(missing_ok=True)
    elif a[:1] == ["mv"]:
        (here / a[1]).rename(here / a[2])
    elif a[:1] == ["put"]:
        names = [x for x in a[1:] if x not in ("-c", "-o")]
        data, to = Path(names[0]).read_bytes(), here / names[-1]
        start = to.stat().st_size if "-c" in a and to.exists() else 0
        with to.open("ab" if start else "wb") as f:
            f.write(data[start:])
'''


def _upload(left: bytes):
    """What a visitor finds on the web host after the upload of a new ISO, with 'left' there from an earlier run."""
    tmp = Path(tempfile.mkdtemp(dir=TMP))
    for d in ("bin", "uit", "web/download"):
        (tmp / d).mkdir(parents=True)
    for name, text in {"sudo": "#!/bin/sh\n", "lftp": LFTP}.items():
        (tmp / "bin" / name).write_text(text)
        (tmp / "bin" / name).chmod(0o755)
    (tmp / "uit" / "BugOS-live-new.iso").write_bytes(b"new ISO " * 100)
    (tmp / "web" / "download" / "BugOS.iso").write_bytes(b"the ISO of last month")
    if left:
        (tmp / "web" / "download" / "BugOS.iso.deel").write_bytes(left)
    step = next(x for job in yaml.safe_load(iso)["jobs"].values() for x in job["steps"] if x.get("name", "").startswith("Naar je webhost"))
    env = {**os.environ, "PATH": f"{tmp}/bin:{os.environ['PATH']}", "WEB_HOST": str(tmp / "web"), "SERVER": "host", "GEBRUIKER": "me",
           "LFTP_PASSWORD": "x", "PROTOCOL": "ftps", "ISO_MAP": "download/", "SOORT": "live", "NAAM": "BugOS-live-new.iso",
           "DATUM": "20261222", "DIGEST": "sha256:new", "GITHUB_STEP_SUMMARY": str(tmp / "summary")}
    r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step["run"]], env=env, cwd=tmp, capture_output=True, text=True)
    ok = subprocess.run(["sha256sum", "-c", "BugOS.iso.sha256"], cwd=tmp / "web" / "download", capture_output=True).returncode == 0
    return r.returncode, ok, sorted(x.name for x in (tmp / "web" / "download").iterdir())


if yaml is not None:
    for _what, _left in (("nothing left", b""), ("a part of an older ISO", b"old ISO " * 60), ("a bigger older ISO", b"old ISO " * 200)):
        _r = _upload(_left)
        klopt(_r == (0, True, ["BugOS.iso", "BugOS.iso.sha256", "BugOS.txt"]),
              f"B184: {_what} on the web host: the download is the new ISO, and its checksum is right ({_r})")

# X020: with FTP_PROTOCOL=sftp both uploads took every server that answered, and gave it the password. The stand-in does what lftp 4.9 with
# OpenSSH 10.2 does (tried with the real ones): the key of the server has to be in known_hosts, unless 'sftp:auto-confirm yes' says that
# every key is fine.
SFTP = '''#!/usr/bin/env python3
import os, sys
from pathlib import Path
known = Path.home() / ".ssh/known_hosts"
if "sftp:auto-confirm yes" not in sys.argv[-1] and os.environ["SERVER_KEY"] not in (known.read_text().splitlines() if known.exists() else []):
    sys.exit("Fatal error: Host key verification failed.")
Path("../sent" if Path("../uit").exists() else "sent").write_text(os.environ["LFTP_PASSWORD"])
'''


def _sftp(workflow: str, name: str, known: str) -> tuple[bool, bool, str]:
    """(did it say that it worked, did the server get the password, what the run said) with 'known' as SFTP_HOST_KEY."""
    tmp = Path(tempfile.mkdtemp(dir=TMP))
    for d in ("bin", "uit"):
        (tmp / d).mkdir()
    for prog, text in {"sudo": "#!/bin/sh\n", "lftp": SFTP}.items():
        (tmp / "bin" / prog).write_text(text)
        (tmp / "bin" / prog).chmod(0o755)
    (tmp / "uit" / "BugOS-live-new.iso").write_bytes(b"new ISO")
    step = next(x for job in yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())["jobs"].values()
                for x in job["steps"] if x.get("name", "").startswith(name))
    env = {**os.environ, "PATH": f"{tmp}/bin:{os.environ['PATH']}", "HOME": str(tmp), "SERVER": "host", "GEBRUIKER": "me",
           "LFTP_PASSWORD": "x", "PROTOCOL": "sftp", "HOST_KEY": known, "SERVER_KEY": "host ssh-ed25519 AAAAright", "MAP": "www/",
           "ISO_MAP": "download/", "SOORT": "live", "NAAM": "BugOS-live-new.iso", "DATUM": "20261222", "DIGEST": "sha256:new",
           "GITHUB_STEP_SUMMARY": str(tmp / "summary")}
    r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step["run"]], env=env, cwd=tmp, capture_output=True, text=True)
    return r.returncode == 0, (tmp / "sent").exists(), (r.stdout + r.stderr)[-300:]


if yaml is not None:
    for _file, _name in (("iso.yml", "Naar je webhost"), ("website-host.yml", "Uploaden naar de host")):
        _r = _sftp(_file, _name, "")
        klopt(_r[:2] == (False, False) and "SFTP_HOST_KEY" in _r[2],
              f"X020: {_file}: sftp without the key of the server sends nothing and says what is missing ({_r})")
        _r = _sftp(_file, _name, "host ssh-ed25519 AAAAother")
        klopt(_r[:2] == (False, False), f"X020: {_file}: another server than the known one does not get the password ({_r})")
        _r = _sftp(_file, _name, "host ssh-ed25519 AAAAright")
        klopt(_r[:2] == (True, True), f"X020: {_file}: the server that you know gets the files ({_r})")

# X021: the base image is as old as the day it was made (Universal Blue makes its image for Fedora 44 less and less), and BugOS
# shipped that Fedora: 22 security updates were missing. Now the first stage of the build brings them, and every other stage starts
# from it: the shell, the title bar and the recorder are built against the same Qt and ffmpeg that BugOS runs them with.
_recipe = (ROOT / "Containerfile").read_text(encoding="utf-8")
_stages = {m[2] or "final": m[1] for m in re.finditer(r"^FROM (\S+)(?: AS (\S+))?$", _recipe, re.M)}
_first = _recipe.partition(" AS basis\n")[2].partition("\nFROM ")[0]
def _built_on(image):
    """The stage that 'image' goes back to: a stage can also start from the finished image ('winefix')."""
    while image != "basis" and image in _stages:
        image = _stages[image]
    return image


klopt(_stages.pop("ctx", "") == "scratch" and _stages.get("basis", "") == "${BASE_IMAGE}"
      and _stages.pop("drivers", "") == "${DRIVERS_IMAGE}" and len(_stages) >= 5
      and {_built_on(v) for k, v in _stages.items() if k != "basis"} == {"basis"} and "/ctx/updates.sh" in _first,
      f"X021: Containerfile: Fedora's updates come first, and everything is built on that ({_stages})")


_RULES, _STORE = (f"/{x}/selinux/targeted/active/modules/100" for x in ("var/lib", "etc"))
_SUBS = "/etc/selinux/targeted/contexts/files/file_contexts.subs_dist"
# The list of places that SELinux treats alike, as rpm-ostree makes it for the base image from the one of Fedora's package.
_SUBS_BASE = """/run/lock /var/lock
# https://github.com/projectatomic/rpm-ostree/pull/1754
# /var/home            /home
/sbin /usr/bin
# https://github.com/projectatomic/rpm-ostree/pull/1754
/home /var/home
# https://github.com/coreos/rpm-ostree/pull/1795
/usr/lib/opt /opt
"""


def _updates(installed: str, left: str = "", upgrade: int = 0, repos: tuple = ("fedora", "fedora-multimedia", "fedora-cisco-openh264"),
             base: dict | None = None, brings: dict | None = None, seen: dict | None = None, drivers: str = "", fits: bool = True):
    """(how it ended, what dnf5 upgrade was asked, what did not get in, was the boot loader's list made again, what is left in /boot
    and of the initramfs) of build_files/updates.sh, with stand-ins for rpm, dnf5 and bootupctl. 'installed': a line 'name version'
    per package. base: the files of packages that the base image changed; brings: what the update puts there: a path and its text, or a
    Path that it is a link to, or None: not there. seen: gets what is there afterwards. drivers: the kernel in the image with the
    Nvidia driver ("": there is no such image); fits: is the driver in there made for that kernel."""
    code = (ROOT / "build_files" / "updates.sh").read_text(encoding="utf-8")
    tmp = Path(tempfile.mkdtemp(dir=TMP))
    base, brings = {_SUBS: _SUBS_BASE, **(base or {})}, brings or {}
    places = {"/boot": "boot", "/usr/share/bugos": "share", "/usr/share/bugos/security-updates-left": "share/security-updates-left",
              "/usr/lib/modules/*/initramfs.img": "modules/*/initramfs.img", "/usr/lib/modules/*/vmlinuz": "modules/*/vmlinuz",
              "/usr/lib/modules/": "modules/", "/etc/yum.repos.d/_copr_ublue-os-staging.repo": "repos/staging.repo", **{f"/nvidia/{x}": f"nvidia/{x}" for x in (
                  "rpms", "rpms/kmods/nvidia-vars", "kernel-rpms/", "rpms/ublue-os/nvidia-install.sh")},
              "/etc/yum.repos.d/*.repo": "repos/*.repo", "/usr/share/dnf5/repos.d/*.repo": "usr-repos/*.repo",
              **{x: x[1:] for x in ("/var/lib/selinux", _RULES, _STORE, f"{_SUBS[:-10]}.pre", "/usr/libexec/selinux/varrun-convert.sh",
                                    "/usr/libexec/selinux/binsbin-convert.sh")}}
    path = re.compile(r"(?<![\w.}:/])/[\w./*-]+")   # (not the ones in an address of a server)
    paths = set(path.findall(re.sub(r"^\s*#.*", "", code, flags=re.M))) - {"/dev/null", "/rpm-ostree/", "/var/home", "/var/home/someone"}
    if not paths <= {*places}:   # it deletes: never run it here when it names a place that is not in the list
        return -1, [], f"other paths than this test knows: {sorted(paths - {*places})}", False, []
    for d in ("boot/loader/entries", "modules/7.3.10", "bin", "repos", "usr-repos", "new", _STORE[1:], "usr/libexec/selinux"):
        (tmp / d).mkdir(parents=True)

    def put(where: Path, files: dict) -> None:
        for file, what in files.items():
            f = where / file[1:]
            f.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(what, Path):
                f.symlink_to(what)
            elif what is not None:
                f.write_text(what)

    put(tmp, base)
    put(tmp / "new", brings)
    (tmp / "changed").write_text("".join(f"{'missing  ' if what is None else 'S.5......'}    {tmp}{file}\n" for file, what in base.items())
                                 + f"missing     /var/lib/dbus\nS.5......    {tmp}/usr/lib64/a.pyc\n")
    dropped = " ".join(f"'{tmp}{file}'" for file, what in brings.items() if what is None)
    for repo in repos:
        # As in Fedora 45: Fedora's own repositories in /usr, the others in /etc.
        (tmp / ("repos" if repo == "fedora-multimedia" else "usr-repos") / f"{repo}.repo").write_text(f"[{repo}]\nname=x\nenabled=1\n")
    for f in ("boot/symvers.xz", "modules/7.3.10/initramfs.img", "modules/7.3.10/vmlinuz"):
        (tmp / f).touch()
    if drivers:
        for d in ("nvidia/rpms/kmods", "nvidia/rpms/ublue-os", "nvidia/kernel-rpms"):
            (tmp / d).mkdir(parents=True)
        (tmp / "nvidia/rpms/kmods/nvidia-vars").write_text(f"RELEASE=x\nKERNEL_VERSION={drivers}\nKMOD_REPO=nvidia\n")
        for x in ("", "-core", "-modules", "-modules-core", "-modules-extra", "-devel", "-uki-virt"):
            (tmp / f"nvidia/kernel-rpms/kernel{x}-{drivers}.rpm").touch()
    (tmp / "installed").write_text(installed)
    (tmp / "left").write_text(left)
    for name, text in {
        "rpm": f"""case "$*" in
            "--erase --nodeps kernel "*) echo "$*" >>"{tmp}/driver"; rm -rf "{tmp}"/modules/* ;;
            "-qa --qf %{{NAME}},") cut -d" " -f1 "{tmp}/installed" | tr "\\n" "," ;;
            "-Va "*) cat "{tmp}/changed"; exit 1 ;;
            *) echo "rpm: $*" >&2; exit 9 ;; esac""",
        "dnf5": f"""case "$1" in
            install) shift 2; echo "install ${{*##*/}}" >>"{tmp}/driver"; ls "$@" >/dev/null || exit 1
                mkdir -p "{tmp}/modules/{drivers}"; touch "{tmp}/modules/{drivers}/vmlinuz" ;;
            upgrade) printf "%s\\n" "$@" >"{tmp}/upgrade"; rm -f {dropped}; echo upgrade >"{tmp}/driver"
                cp -a --remove-destination "{tmp}/new/." "{tmp}/"; exit {upgrade} ;;
            -q) printf "%s\\n" "$@" >"{tmp}/list"; cat "{tmp}/left" ;; esac""",
            "semodule": f'echo "semodule $*" >>"{tmp}/rules"',
        "matchpathcon": f"""if grep -qx "/home /var/home" "{tmp}{_SUBS}" && ! grep -q "^/var/home" "{tmp}{_SUBS}"; then
            echo unconfined_u:object_r:user_home_dir_t:s0; else echo system_u:object_r:default_t:s0; fi""",
        "../usr/libexec/selinux/varrun-convert.sh": f'echo "varrun $*" >>"{tmp}/rules"; exit 1',   # nothing to do
        "../usr/libexec/selinux/binsbin-convert.sh": f'echo "binsbin $*" >>"{tmp}/rules"',
        "modinfo": f'[ "$*" = "-k {drivers} nvidia" ] && [ -e "{tmp}/modules/$2/nvidia.ko" ]',
        **({"../nvidia/rpms/ublue-os/nvidia-install.sh": f'grep -qx "\\[copr:copr.fedorainfracloud.org:ublue-os:staging\\]" "{tmp}/repos/staging.repo" || exit 1\n'
            f'echo "driver $IMAGE_NAME ${{AKMODNV_PATH#{tmp}}}" >>"{tmp}/driver"\n'
            + (f'touch "{tmp}/modules/{drivers}/nvidia.ko"' if fits else "")} if drivers else {}),
        "bootupctl": f'echo "$*" >"{tmp}/bootupctl"'}.items():
        (tmp / "bin" / name).write_text(f"#!/usr/bin/env bash\n{text}\n")
        (tmp / "bin" / name).chmod(0o755)
    code = path.sub(lambda m: f"{tmp}/{places[m[0]]}" if m[0] in places else m[0], code)
    r = subprocess.run(["bash", "-c", code], capture_output=True, text=True, env={**os.environ, "PATH": f"{tmp}/bin:{os.environ['PATH']}"})
    asked, listed = ([x for x in (tmp / f).read_text().splitlines() if x.startswith("--exclude") or x.startswith("--setopt")]
                     if (tmp / f).exists() else None for f in ("upgrade", "list"))
    kernel = [x for x in asked or [] if x.startswith("--exclude")]   # a safer kernel that did not get in has to be said
    if r.returncode == 0 and [x for x in asked if x not in kernel] != listed:
        return -1, asked, f"the list of what is left was asked with something else: {listed}", False, []
    if seen is not None:
        for f in (f for d in ("etc", "usr", "var") for f in (tmp / d).rglob("*") if f.is_symlink() or f.is_file()):
            seen[f"/{f.relative_to(tmp)}"] = f.readlink() if f.is_symlink() else f.read_text()
        seen["rules"] = (tmp / "rules").read_text() if (tmp / "rules").exists() else ""
        seen["said"] = r.stderr
        seen["repos"] = "".join(x.read_text() for x in (tmp / "repos").iterdir())
        seen["driver"] = (tmp / "driver").read_text().splitlines() if (tmp / "driver").exists() else []
    said, boot = tmp / "share/security-updates-left", tmp / "bootupctl"
    return (r.returncode, asked, said.read_text() if said.exists() else None,
            boot.exists() and boot.read_text() == "backend generate-update-metadata\n",
            [x.name for x in (*(tmp / "boot").iterdir(), *(tmp / "modules").glob("*/initramfs.img"))])


if (ROOT / "build_files" / "updates.sh").exists():
    _plain = "kernel 7.3.6\nqt6-qtbase 6.11.2\nffmpeg-libs 8.1\n"
    _r = _updates(_plain)
    klopt(_r == (0, [f"--setopt={x}.includepkgs=kernel,qt6-qtbase,ffmpeg-libs," for x in ("fedora-multimedia", "fedora-cisco-openh264")],
                 "", True, []),
          f"X021: everything goes up, the kernel too; the boot loader's list follows, and nothing stays that BugOS does not use ({_r})")
    _names = ["kernel", "kernel-core", "kernel-modules", "kernel-modules-core", "kernel-modules-extra"]
    _r = _updates(_plain, seen=(_seen := {}), drivers="7.3.11-200.fc44.x86_64")
    klopt(_r[0] == 0 and _r[1][:1] == [f"--exclude={','.join(_names)}"] and _r[3:] == (True, []) and _seen["driver"] == [
        "upgrade", f"--erase --nodeps {' '.join(_names)}", "install " + " ".join(f"{x}-7.3.11-200.fc44.x86_64.rpm" for x in _names),
        "driver kinoite /nvidia/rpms"] and "ublue-os:staging" not in _seen["repos"],
          f"X021: BugOS for Nvidia: the driver comes with the kernel it is made for, not with the one of Fedora ({_r}, {_seen['driver']})")
    _r = _updates(_plain, seen=(_seen := {}), drivers="7.3.11-200.fc44.x86_64", fits=False)
    klopt(_r[0] == 1 and "The Nvidia driver does not fit the kernel" in _seen["said"],
          f"X021: a driver that does not fit the kernel: the build stops and says so ({_r}, {_seen['said'][-200:]!r})")
    _r = _updates(_plain, repos=("fedora", "updates"))
    klopt(_r[0] == 0 and _r[1] == [], f"X021: a base image without those two places works too ({_r})")
    _missing = "FEDORA-2026-1 security Important openssl-libs-3.5.6\n"
    _r = _updates(_plain, left=_missing)
    klopt(_r[0] == 0 and _r[2] == _missing, f"X021: a security update that another package keeps back is written down ({_r})")
    _r = _updates(_plain, upgrade=1)
    klopt(_r[0] == 1, f"X021: Fedora's servers do not answer: the build stops ({_r})")
    # B743: the base image changes files of Fedora's packages, so that they fit a system that comes as one image. An update of such a
    # package put its own file back, and SELinux knew no home folder any more: signing in to a new account could not write there.
    _seen: dict = {}
    _r = _updates(_plain, seen=_seen, base={
        "/usr/lib/kernel/install.conf": "layout=ostree\n", "/usr/lib/systemd/system/a.service": Path("/dev/null"),
        "/etc/sudoers": "of the base\n", "/usr/lib/old.conf": "of the base\n", "/usr/bin/chsh": None}, brings={
        _SUBS: "/run/lock /var/lock\n/var/home            /home\n/sbin /usr/bin\n/new/place /usr/bin\n", "/usr/lib/old.conf": None,
        "/usr/lib/kernel/install.conf": "layout=bls\n", "/usr/lib/systemd/system/a.service": "[Service]\n", "/usr/bin/chsh": "x",
        "/usr/bin/other": "of the package", f"{_RULES}/base/cil": "new rules"})
    klopt(_r[0] == 0 and _seen[_SUBS] == """/run/lock /var/lock
# /var/home            /home
/sbin /usr/bin
/new/place /usr/bin
# https://github.com/projectatomic/rpm-ostree/pull/1754
# /var/home            /home
# https://github.com/projectatomic/rpm-ostree/pull/1754
/home /var/home
# https://github.com/coreos/rpm-ostree/pull/1795
/usr/lib/opt /opt
""", f"B743: SELinux's list of places is the new one of the package, with what the base image changed in it ({_r}, {_seen.get(_SUBS)!r})")
    klopt([_seen.get(x) for x in ("/usr/lib/kernel/install.conf", "/usr/lib/systemd/system/a.service", "/etc/sudoers", "/usr/bin/other")]
          == ["layout=ostree\n", Path("/dev/null"), "of the base\n", "of the package"],
          "B743: the other files that the base image changed are changed again after the update, and only those")
    klopt(_r[0] == 0 and not {"/usr/bin/chsh", "/usr/lib/old.conf"} & {*_seen},
          "B743: what the base image left out of a package stays out, and what the package does not have any more too")
    klopt(_seen.get(f"{_STORE}/base/cil") == "new rules" and not [x for x in _seen if x.startswith("/var/lib/selinux")]
          and _seen["rules"].splitlines() == ["semodule -B -n -s targeted", "varrun targeted", "binsbin targeted"],
          f"B743: SELinux's new rules come where the image has them, and are used ({_seen['rules']!r})")
    _r = _updates(_plain, seen=(_seen := {}))
    klopt(_r[0] == 0 and _seen[_SUBS] == _SUBS_BASE and _seen["rules"] == "", "B743: no update of SELinux's rules: nothing changes there")
    _r = _updates(_plain, seen=(_seen := {}), base={_SUBS: "/sbin /usr/bin\n"}, brings={_SUBS: "/var/home /home\n"})
    klopt(_r[0] == 1 and any(x.startswith("SELinux does not know what a home folder is") for x in _seen["said"].splitlines()),
          f"B743: when SELinux does not know the home folders, the build stops and says so ({_r}, {_seen['said'][-200:]!r})")
else:
    klopt(False, "X021: build_files/updates.sh is there")


def _age(made: str, drivers: str = "scratch") -> str:
    """What the step about the age of the base image says, with a base that was made on that moment."""
    tmp = Path(tempfile.mkdtemp(dir=TMP))
    (tmp / "skopeo").write_text(f"#!/bin/sh\necho '{made}'\n")
    (tmp / "skopeo").chmod(0o755)
    step = next(x for x in yaml.safe_load(bouw)["jobs"]["bouwen"]["steps"] if x.get("name") == "Say how old the base image is")
    r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step["run"]], capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}", "BASE": "ghcr.io/ublue-os/kinoite-main:45",
                            "DRIVERS": drivers})
    return r.stdout + r.stderr if r.returncode == 0 else f"exit {r.returncode}: {r.stderr}"


if yaml is not None and "Say how old the base image is" in bouw:
    _now = datetime.datetime.now(datetime.timezone.utc)
    _r = [_age(f"{_now - datetime.timedelta(days=d):%Y-%m-%d %H:%M:%S.5} +0000 UTC") for d in (45, 3)]
    klopt("::warning::" in _r[0] and "45 days" in _r[0] and "::warning::" not in _r[1] and "3 days old" in _r[1],
          f"X021: a base image that nobody makes any more is seen ({_r})")
    _r = _age(f"{_now - datetime.timedelta(days=45):%Y-%m-%d %H:%M:%S.5} +0000 UTC", "ghcr.io/ublue-os/akmods-nvidia-open:main-45")
    klopt(_r.count("::warning::") == 2 and "::warning::ghcr.io/ublue-os/akmods-nvidia-open:main-45" in _r,
          f"X021: so is an image with the Nvidia driver that nobody makes any more ({_r})")
else:
    klopt(yaml is None, "X021: build.yml says how old the base image is")

# X023: the build took whatever the registry sent as the base of BugOS, and the ISO whatever was there as BugOS: nothing looked at
# the signature that Universal Blue and BugOS put on it. Podman does that itself while it fetches, when /etc/containers says so. The
# real step of both workflows runs here with a folder of its own as /etc/containers. (That podman, skopeo and cosign then really
# refuse an image without the right signature was tried with the versions of GitHub's build computer.)
def _signed(workflow: str, owner: str) -> list[str]:
    """What is wrong with what podman accepts in this workflow."""
    text = (ROOT / ".github/workflows" / workflow).read_text(encoding="utf-8")
    for job in yaml.safe_load(text)["jobs"].values():
        steps = job.get("steps", [])
        names = [x.get("name", "") for x in steps]
        fetches = [i for i, x in enumerate(steps) if re.search(r"podman (build|pull)|skopeo copy", x.get("run", ""))]
        if not fetches:
            continue
        if "Accept only signed images" not in names[:fetches[0]]:
            return [f"'{names[fetches[0]]}' comes before 'Accept only signed images'"]
        tmp = Path(tempfile.mkdtemp(dir=TMP))
        for d in ("etc", "bin"):
            (tmp / d).mkdir()
        (tmp / "etc" / "policy.json").write_text('{"default": [{"type": "insecureAcceptAnything"}]}')   # Ubuntu's own
        (tmp / "bin" / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
        (tmp / "bin" / "sudo").chmod(0o755)
        run = steps[names.index("Accept only signed images")]["run"].replace("/etc/containers", f"{tmp}/etc")
        subprocess.run(["bash", "-e", "-o", "pipefail", "-c", run], cwd=ROOT, check=True,
                       env={**os.environ, "PATH": f"{tmp}/bin:{os.environ['PATH']}", "GITHUB_REPOSITORY_OWNER": owner})
        policy = json.loads((tmp / "etc" / "policy.json").read_text())
        wrong = [] if policy["default"] == [{"type": "reject"}] else ["an image that is not named is accepted"]
        attached = yaml.safe_load((tmp / "etc" / "registries.d" / "signed.yaml").read_text())["docker"]
        keys = {"ghcr.io/ublue-os": ".github/containers/ublue-os.pub", f"ghcr.io/{owner.lower()}": "system_files/etc/pki/containers/bugos.pub"}
        matrix = job.get("strategy", {}).get("matrix", {}).get("include", [])
        for image in [x["base"] for x in matrix] + [x["drivers"] for x in matrix if x["drivers"] != "scratch"] + [f"ghcr.io/{owner.lower()}/bugos:latest"]:
            place = image.rpartition("/")[0]
            rule = policy["transports"]["docker"].get(place, [{}])
            key = tmp / "etc" / Path(rule[0].get("keyPath", "none")).name
            if [x.get("type") for x in rule] != ["sigstoreSigned"] or rule[0]["signedIdentity"] != {"type": "matchRepository"} \
                    or not key.is_file() or key.read_bytes() != (ROOT / keys[place]).read_bytes() \
                    or rule[0]["keyPath"] != f"/etc/containers/{key.name}" or attached.get(place) != {"use-sigstore-attachments": True}:
                wrong.append(f"{image} is not checked with {keys[place]}")
        return wrong
    return ["no step that fetches an image"]


if yaml is not None:
    for _file, _owner in (("build.yml", "253UgurSahin"), ("iso.yml", "253UgurSahin"), ("build.yml", "Somebody")):
        _r = _signed(_file, _owner)
        klopt(not _r, f"X023: {_file} ({_owner}): only images with the right signature, checked by podman itself" + (f": {_r}" if _r else ""))

# On 2026-12-28 an upload stood still for more than three hours, without an error, and the whole build had to be done again. The real
# step runs here with a podman that does so too; '10m' is made one second.
if yaml is not None:
    _steps = yaml.safe_load((ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8"))["jobs"]
    _steps = [x for j in _steps.values() for x in j.get("steps", [])]
    _push = [x["run"] for x in _steps if "podman push" in x.get("run", "")]
    _bare = [x["name"] for x in _steps if re.search(r"(?<!retry\.sh 10m )(podman push|skopeo copy)", x.get("run", ""))]
    klopt(len(_push) == 1 and not _bare, f"build.yml: every upload is stopped and tried again when it stands still ({_bare})")

    def _upload(podman: str) -> tuple[int, int, str]:
        """Exit code of the step, how often podman pushed, and the digest that will be signed."""
        tmp = Path(tempfile.mkdtemp(dir=TMP))
        for name, body in (("sudo", 'exec "$@"'), ("podman", f'[ "$1" = push ] || exit 0\necho x >> {tmp}/pushes\n'
                                                             f'n=$(wc -l < {tmp}/pushes)\n{podman}\necho sha256:good > "$3"')):
            (tmp / name).write_text(f"#!/bin/bash\n{body}\n")
            (tmp / name).chmod(0o755)
        run = re.sub(r"\$\{\{.*?\}\}", "x", _push[0]).replace("10m", "1s").replace("/tmp/digest", f"{tmp}/digest")
        r = subprocess.run(["bash", "-e", "-c", run], cwd=ROOT, capture_output=True, text=True, timeout=60,
                           env={**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}", "RETRY_WAIT": "0", "REGISTRY": "r",
                                "TAGS": "latest 2026.12.28", "GITHUB_ENV": f"{tmp}/env"})
        env = tmp / "env"
        return r.returncode, len((tmp / "pushes").read_text().split()), env.read_text().strip() if env.exists() else ""

    for _what, _podman, _want in (
            ("goes well: once", "", (0, 1, "DIGEST=sha256:good")),
            ("stands still once: tried again", '[ "$n" -gt 1 ] || sleep 50', (0, 2, "DIGEST=sha256:good")),
            ("fails once: tried again", '[ "$n" -gt 1 ] || exit 125', (0, 2, "DIGEST=sha256:good")),
            ("keeps failing: the build fails after three tries, and nothing is signed", "exit 125", (125, 3, ""))):
        _r = _upload(_podman)
        klopt(_r == _want, f"build.yml: an upload that {_what}" + ("" if _r == _want else f": {_r}"))

# X026: a program that the build gets from its maker, with a version of its own, comes with a licence of its own. NOTICE.md names
# each of them with that version, so that nobody has to look for it in the image.
_makers = {"LACT": "LACT", "UMU": "umu-launcher", "GSR": "gpu-screen-recorder"}
_pins = {n: v for f in sorted((ROOT / "build_files").iterdir()) if f.is_file() and f.suffix != ".pub"
         for n, v in re.findall(r"^([A-Z]+)_VERSION=([\d.]+)", f.read_text(encoding="utf-8"), re.M)}
_notice = (ROOT / "NOTICE.md").read_text(encoding="utf-8")
_r = [n for n, v in _pins.items() if f"{_makers.get(n, '?')} {v}" not in _notice]
klopt(set(_makers) == set(_pins) and not _r, f"X026: NOTICE.md names every program that the build gets from its maker ({_pins}, not in it: {_r})")

# X027: every program on a bus can send every signal, also an app in Flatpak's sandbox. So a program of BugOS says whose signals it wants
# (bus_name, or the first argument of signal_subscribe), or gets the sender with it and looks (sender_keyword, sent_by).
_r = []
for _f in sorted((ROOT / "system_files" / "usr").rglob("*")):
    if not _f.is_file() or _f.suffix not in ("", ".py") or b"signal_" not in (_source := _f.read_bytes()) or not (
            _f.suffix == ".py" or _source.startswith(b"#!/usr/bin/python3")):
        continue
    for _n in ast.walk(ast.parse(_source)):
        if not isinstance(_n, ast.Call) or not isinstance(_n.func, ast.Attribute):
            continue
        _named = {k.arg: ast.unparse(k.value) for k in _n.keywords}
        _anyone = _n.func.attr == "add_signal_receiver" and not _named.keys() & {"bus_name", "sender_keyword"} \
            and _named.get("signal_name") != "'NameOwnerChanged'" and "rpmostree1.Transaction" not in _named.get("dbus_interface", "")
        if _anyone or _n.func.attr == "signal_subscribe" and (not _n.args or ast.unparse(_n.args[0]) == "None"):
            _r.append(f"{_f.relative_to(ROOT)}:{_n.lineno}")   # (the two left out: from the bus itself, and a connection to one program)
klopt(not _r, "X027: programs only take a signal from the program that should send it" + (f": {_r}" if _r else ""))

# B679: the shell (C++) and the apps (Python) agree on which drives are over the network: such a drive can keep whoever asks it something waiting.
from bugos_network_mounts import NETWORK_FS  # noqa: E402
_cpp = re.search(r"QSet<QByteArray> network\{(.*?)\}", (ROOT / "shell/src/drives.cpp").read_text(encoding="utf-8"), re.S)
_r = NETWORK_FS ^ set(re.findall(r'"([^"]+)"', _cpp[1]))
klopt(not _r, "B679: the shell knows the same network drives as the apps" + (f": not in both: {sorted(_r)}" if _r else ""))

# B637: the shell and our programs each have a list of the kinds of pictures that they read. When these differ, a picture that Settings
# takes for your background or your account leaves the desktop without one. (The shell also draws an SVG, for the icon in a notification;
# for our programs that is no photo, whatever its name.)
import bugos_picture_reader as _reader  # noqa: E402
_shell = (ROOT / "shell" / "src" / "plaatjes.cpp").read_text(encoding="utf-8")
_kinds = {n: set(re.findall(r'"(\w+)"', k)) for n, k in re.findall(r"QSet<QByteArray> (\w+)\{(.*?)\};", _shell, re.S)}
_scans = re.findall(r"\bscans\(\w+\) > (\d+)", _shell)
klopt(_kinds.get("photos") == _reader.PIXELS and _kinds.get("heavy", set()) - _reader.PIXELS == _reader.DRAWINGS and _scans == [str(_reader.SCANS)],
      f"B637: the shell and our programs read the same kinds of pictures (shell: {_kinds}, {_scans}; programs: {sorted(_reader.PIXELS)}, {_reader.SCANS})")

# A move to another Fedora: every place that names its number has to go along. Half a move gives a driver or a title bar for another system.
_places = {"Containerfile": r"(?:kinoite-main:|main-)(\d+)", ".github/workflows/build.yml": r"(?:kinoite-main:|main-|/fedora:)(\d+)",
           "tools/iso-local.sh": r"FEDORA:-(\d+)", "build_files/build.sh": r"/fedora-(\d+)-x86_64/", "tools/plymouth/echt.sh": r"/fedora:(\d+)"}
_r = {f: sorted(set(re.findall(p, (ROOT / f).read_text(encoding="utf-8")))) for f, p in _places.items()}
klopt(all(len(x) == 1 for x in _r.values()) and len({x[0] for x in _r.values()}) == 1, f"the build uses one Fedora everywhere ({_r})")

print(f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
