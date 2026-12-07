"""BugOS: de regels van het venster 'Bestand openen' en 'Opslaan als' (zonder Qt, zodat het goed te testen is).

Jip-en-Janneke: een app vraagt 'laat iemand een bestand kiezen'. Dat gaat via de portal (xdg-desktop-portal): de
dienst bugos-portal krijgt de vraag en start het venster bugos-kiezen. Die twee praten met één regel JSON:

  vraag (naar bugos-kiezen, op stdin):
    soort      "openen", "opslaan" of "opslaan_meer" (meer bestanden tegelijk in één map)
    titel      de titel die de app gaf (leeg = onze eigen)
    app        wie het vraagt (app-id, bijvoorbeeld org.mozilla.firefox; leeg bij een gewone app)
    knop       de tekst op de hoofdknop (leeg = onze eigen)
    meer       meer bestanden tegelijk kiezen (openen)
    map_kiezen een map kiezen in plaats van een bestand (openen)
    filters    [[naam, [[0, "*.png"], [1, "image/jpeg"]]], ...]   (0 = patroon, 1 = soort bestand / MIME)
    filter     welk filter eerst gekozen is (een getal), of null
    keuzes     [[id, tekst, [[waarde, tekst], ...], standaard], ...]  (geen opties = een vinkje 'true'/'false')
    naam       de voorgestelde naam (opslaan)
    map        de map waar we beginnen (leeg = de vorige keer voor deze app, anders Documenten)
    bestand    het bestand dat opnieuw wordt opgeslagen (opslaan): zijn map en naam
    bestanden  de namen van de bestanden (opslaan_meer)

  antwoord (van bugos-kiezen, op stdout):
    antwoord   0 = gekozen, 1 = geannuleerd
    uris       ["file:///home/bugie/Documenten/Brief.odt", ...]
    keuzes     [[id, waarde], ...]
    filter     welk filter gekozen was (een getal), of null

Zie docs/STANDALONE.md (Openen en Opslaan als).
"""

from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

SOORTEN = ("openen", "opslaan", "opslaan_meer")
GEKOZEN, GEANNULEERD, ANDERS = 0, 1, 2       # de antwoordcodes van de portal
MAX_ONTHOUDEN = 60                            # zoveel apps onthouden we de laatste map van


# ============================================================== de vraag ===

def leeg_verzoek(soort: str = "openen") -> dict:
    return {"soort": soort, "titel": "", "app": "", "knop": "", "meer": False, "map_kiezen": False, "filters": [],
            "filter": None, "keuzes": [], "naam": "", "map": "", "bestand": "", "bestanden": []}


def schoon_verzoek(ruw: dict) -> dict:
    """Een vraag die altijd klopt: onbekende of rare waarden worden een veilige standaard (de vraag komt van een
    app, via de portal: daar kan van alles in staan)."""
    v = leeg_verzoek()
    if not isinstance(ruw, dict):
        return v
    if ruw.get("soort") in SOORTEN:
        v["soort"] = ruw["soort"]
    for sleutel in ("titel", "app", "knop", "naam", "map", "bestand"):
        if isinstance(ruw.get(sleutel), str):
            v[sleutel] = ruw[sleutel].replace("\x00", "")[:4096]
    for sleutel in ("meer", "map_kiezen"):
        v[sleutel] = bool(ruw.get(sleutel)) and v["soort"] == "openen"
    filters = []
    for f in ruw.get("filters") or []:
        try:
            naam, regels = str(f[0]), [(int(s), str(p)) for s, p in f[1] if int(s) in (0, 1) and str(p)]
        except (TypeError, ValueError, IndexError):
            continue
        if regels:
            filters.append([naam or ", ".join(p for _s, p in regels), [list(r) for r in regels]])
    v["filters"] = filters[:64]
    f = ruw.get("filter")
    v["filter"] = f if isinstance(f, int) and not isinstance(f, bool) and 0 <= f < len(filters) else None
    keuzes = []
    for k in ruw.get("keuzes") or []:
        try:
            kid, tekst, opties, standaard = str(k[0]), str(k[1]), [[str(a), str(b)] for a, b in k[2]], str(k[3])
        except (TypeError, ValueError, IndexError):
            continue
        if kid:
            keuzes.append([kid, tekst, opties, standaard])
    v["keuzes"] = keuzes[:16]
    v["bestanden"] = [Path(str(b)).name for b in (ruw.get("bestanden") or []) if Path(str(b)).name][:4096]
    if v["soort"] == "opslaan_meer" and not v["bestanden"]:
        v["soort"] = "opslaan"
    return v


def soort_tekst(v: dict, t) -> tuple[str, str]:
    """(venstertitel, tekst op de hoofdknop). De app mag zelf iets zeggen; anders de woorden van BugOS."""
    if v["soort"] == "openen" and v["map_kiezen"]:
        titel, knop = t("Map kiezen", "Choose folder"), t("Deze map kiezen", "Choose this folder")
    elif v["soort"] == "openen":
        titel, knop = t("Openen", "Open"), t("Openen", "Open")
    elif v["soort"] == "opslaan_meer":
        titel, knop = t("Opslaan in een map", "Save to a folder"), t("Hier opslaan", "Save here")
    else:
        titel, knop = t("Opslaan als", "Save as"), t("Opslaan", "Save")
    return (v["titel"].strip() or titel), (_zonder_sneltoets(v["knop"]).strip() or knop)


def _zonder_sneltoets(tekst: str) -> str:
    """'_Open' (GTK) en '&Open' (Qt) worden 'Open'; '__' en '&&' blijven één teken."""
    uit, i = [], 0
    while i < len(tekst):
        c = tekst[i]
        if c in "_&":
            if i + 1 < len(tekst) and tekst[i + 1] == c:
                uit.append(c)
                i += 2
                continue
            i += 1
            continue
        uit.append(c)
        i += 1
    return "".join(uit)


# ============================================================== filters ===

def past(naam: str, filt: list | None, mime_van=None, is_map: bool = False) -> bool:
    """Laat het filter dit bestand zien? Mappen altijd (anders kun je nergens heen). Een patroon zoals '*.png' telt
    ook voor 'FOTO.PNG' (camera's schrijven vaak hoofdletters). mime_van(naam) geeft de soorten van het bestand
    (de eigen soort en waar hij van afstamt, zoals Qt's QMimeDatabase); zonder mime_van doen MIME-regels niet mee."""
    if is_map or not filt:
        return True
    klein = naam.lower()
    soorten: list[str] | None = None
    for soort, patroon in filt[1]:
        if soort == 0:
            if patroon in ("*", "*.*") or fnmatch.fnmatchcase(klein, patroon.lower()):
                return True
        elif mime_van is not None:
            if soorten is None:
                soorten = mime_van(naam)
            p = patroon.lower()
            if p in ("*", "*/*", "application/octet-stream") or p in soorten or (
                    p.endswith("/*") and any(s.startswith(p[:-1]) for s in soorten)):
                return True
    return False


def extensie_van(filt: list | None) -> str:
    """De extensie die bij het filter hoort ('*.png' -> '.png'), voor als je bij opslaan geen soort typt. Leeg als
    het filter er geen eenduidige heeft ('*', 'image/*', 'Foto*')."""
    if not filt:
        return ""
    for soort, patroon in filt[1]:
        if soort == 0 and patroon.startswith("*.") and not any(c in patroon[2:] for c in "*?[]"):
            return patroon[1:].lower()
    return ""


def heeft_soort(naam: str) -> bool:
    """Heeft de naam al een soort ('.jpg', '.odt')? 'Versie 2.1' en 'Dr. Jansen' niet: daar hoort er nog één bij."""
    ext = Path(naam).suffix[1:]
    return 1 <= len(ext) <= 5 and ext.isalnum() and not ext.isdigit() and " " not in ext


def met_extensie(naam: str, filt: list | None) -> str:
    """Bij opslaan: typ je 'Vakantie' terwijl het filter PNG is, dan wordt het 'Vakantie.png'. Typ je zelf een
    soort ('Vakantie.jpg'), of geeft het filter geen eenduidige soort, dan blijft de naam zoals je hem typte."""
    ext = extensie_van(filt)
    if not ext or past(naam, filt) or heeft_soort(naam):
        return naam
    return naam + ext


# ============================================================== namen ===

def naam_fout(naam: str, t) -> str:
    """Waarom kan dit geen bestandsnaam zijn? Leeg = het kan."""
    if not naam.strip():
        return t("Typ een naam.", "Type a name.")
    if "/" in naam or "\x00" in naam:
        return t("Een naam mag geen / bevatten.", "A name cannot contain /.")
    if naam.strip(".") == "":
        return t("Een naam mag niet alleen uit punten bestaan.", "A name cannot be only dots.")
    if len(os.fsencode(naam)) > 255:
        return t("Die naam is te lang.", "That name is too long.")
    return ""


def getypt_pad(tekst: str, huidig: Path) -> Path | None:
    """Typt iemand in het naamveld een pad ('~/Documenten', '/tmp', '../foto.png'), dan bedoelt hij dat pad.
    None als het gewoon een naam is."""
    tekst = tekst.strip()
    if not tekst or ("/" not in tekst and tekst != "~"):
        return None
    if tekst.startswith("file://"):
        tekst = pad_van_uri(tekst) or tekst
    pad = Path(os.path.expanduser(tekst))
    if not pad.is_absolute():
        pad = huidig / pad
    return Path(os.path.normpath(pad))


# ============================================================== adressen ===

def uri_van(pad: Path | str) -> str:
    """'/home/bugie/Mijn foto.png' -> 'file:///home/bugie/Mijn%20foto.png' (zoals de portal het wil)."""
    return "file://" + quote(os.fsencode(os.path.abspath(str(pad))), safe="/")


def pad_van_uri(uri: str) -> str:
    """Terug van 'file:///...' naar een pad; leeg als het geen bestand op deze computer is."""
    u = urlparse(uri)
    if u.scheme != "file" or u.netloc not in ("", "localhost"):
        return ""
    return os.fsdecode(unquote(u.path, encoding="utf-8", errors="surrogateescape").encode("utf-8", "surrogateescape"))


def antwoord(code: int, paden: list = (), keuzes: list = (), filt: int | None = None) -> dict:
    return {"antwoord": code, "uris": [uri_van(p) for p in paden], "keuzes": [list(k) for k in keuzes],
            "filter": filt}


# ============================================================== de map ===

def _onthoud_bestand() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "kiezen.json"


def lees_onthouden() -> dict:
    try:
        data = json.loads(_onthoud_bestand().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    mappen = data.get("mappen") if isinstance(data, dict) else None
    return {"mappen": {str(k): str(v) for k, v in mappen.items()} if isinstance(mappen, dict) else {},
            "verborgen": bool(data.get("verborgen"))}


def bewaar_map(app: str, map_: Path | str, verborgen: bool | None = None) -> None:
    """Onthoud waar je de vorige keer koos (per app), net als Windows. Een nieuwe app komt achteraan; de oudste valt
    eraf als het er te veel worden."""
    data = lees_onthouden() or {"mappen": {}, "verborgen": False}
    mappen = data["mappen"]
    mappen.pop(app or "-", None)
    mappen[app or "-"] = str(map_)
    while len(mappen) > MAX_ONTHOUDEN:
        mappen.pop(next(iter(mappen)))
    if verborgen is not None:
        data["verborgen"] = verborgen
    pad = _onthoud_bestand()
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = pad.with_suffix(".tmp")
        tijdelijk.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tijdelijk.replace(pad)
    except OSError:
        pass


def begin_map(v: dict, documenten: Path, thuis: Path | None = None) -> Path:
    """Waar begint het venster? 1. de map van het bestand dat opnieuw wordt opgeslagen, 2. de map die de app vraagt,
    3. waar je de vorige keer in deze app koos, 4. Documenten (bestaat die niet: je thuismap)."""
    thuis = thuis or Path.home()
    kandidaten = []
    if v.get("bestand"):
        kandidaten.append(Path(v["bestand"]).parent)
    if v.get("map"):
        kandidaten.append(Path(v["map"]))
    vorig = lees_onthouden().get("mappen", {}).get(v.get("app") or "-")
    if vorig:
        kandidaten.append(Path(vorig))
    kandidaten += [documenten, thuis]
    for k in kandidaten:
        try:
            if k.is_absolute() and k.is_dir() and os.access(k, os.R_OK | os.X_OK):
                return k
        except OSError:
            continue
    return Path("/")


def begin_naam(v: dict) -> str:
    """De naam die al in het veld staat bij opslaan."""
    if v.get("bestand"):
        return Path(v["bestand"]).name
    return Path(v.get("naam") or "").name


def stam_lengte(naam: str) -> int:
    """Hoeveel tekens van de naam kiezen we, zodat je meteen een nieuwe naam typt en de soort blijft
    ('Brief.odt' -> 5; 'archief.tar.gz' -> 7; '.bashrc' -> alles)."""
    p = Path(naam)
    if not p.suffix or p.stem == "" or naam.startswith(".") and naam.count(".") == 1:
        return len(naam)
    if p.stem.endswith(".tar"):
        return len(p.stem) - 4
    return len(p.stem)


def al_bestaand(v: dict, doelen: list[Path]) -> list[Path]:
    """Welke van de doelen bestaan al (dan vragen we eerst of ze vervangen mogen worden)."""
    return [d for d in doelen if d.exists() or d.is_symlink()]


def doelen_meer(map_: Path, v: dict) -> list[Path]:
    """Opslaan van meer bestanden tegelijk: elk bestand komt met zijn eigen naam in de gekozen map."""
    return [map_ / n for n in v.get("bestanden", [])]


# ============================================================== de dienst ===
# Wat bugos-portal van de app krijgt (D-Bus) en wat het venster nodig heeft, en terug.

def _tekst_van_bytes(waarde) -> str:
    """Een pad als 'ay' (bytes, met een 0 erachter) wordt een gewone tekst."""
    if isinstance(waarde, (bytes, bytearray)):
        return os.fsdecode(bytes(waarde).split(b"\x00", 1)[0])
    if isinstance(waarde, (list, tuple)):
        return os.fsdecode(bytes(int(b) & 0xFF for b in waarde).split(b"\x00", 1)[0])
    return str(waarde or "")


def verzoek_van_portal(methode: str, app_id: str, titel: str, opties: dict) -> dict:
    """OpenFile / SaveFile / SaveFiles met hun opties (zoals in org.freedesktop.impl.portal.FileChooser) -> vraag."""
    soort = {"OpenFile": "openen", "SaveFile": "opslaan", "SaveFiles": "opslaan_meer"}.get(methode, "openen")
    filters = [[f[0], [[int(s), str(p)] for s, p in f[1]]] for f in opties.get("filters", [])]
    filt = None
    huidig = opties.get("current_filter")
    if huidig:
        h = [huidig[0], [[int(s), str(p)] for s, p in huidig[1]]]
        if h in filters:
            filt = filters.index(h)
        elif not filters:
            filters, filt = [h], 0
        else:
            filters.append(h)
            filt = len(filters) - 1
    ruw = {
        "soort": soort, "titel": titel, "app": app_id, "knop": opties.get("accept_label", ""),
        "meer": opties.get("multiple", False), "map_kiezen": opties.get("directory", False),
        "filters": filters, "filter": filt,
        "keuzes": [[k[0], k[1], [[a, b] for a, b in k[2]], k[3]] for k in opties.get("choices", [])],
        "naam": opties.get("current_name", ""), "map": _tekst_van_bytes(opties.get("current_folder", b"")),
        "bestand": _tekst_van_bytes(opties.get("current_file", b"")),
        "bestanden": [_tekst_van_bytes(b) for b in opties.get("files", [])],
    }
    return schoon_verzoek(ruw)


def resultaat_voor_portal(antw: dict, v: dict) -> tuple[int, dict]:
    """Het antwoord van het venster -> (code, results) voor de portal. Alleen bestanden op deze computer."""
    code = antw.get("antwoord") if isinstance(antw, dict) else None
    if code != GEKOZEN:
        return (GEANNULEERD if code == GEANNULEERD else ANDERS), {}
    uris = [u for u in antw.get("uris", []) if isinstance(u, str) and pad_van_uri(u)]
    if not uris:
        return GEANNULEERD, {}
    uit: dict = {"uris": uris}
    keuzes = [(str(k[0]), str(k[1])) for k in antw.get("keuzes", []) if isinstance(k, (list, tuple)) and len(k) == 2]
    if keuzes:
        uit["choices"] = keuzes
    f = antw.get("filter")
    if isinstance(f, int) and not isinstance(f, bool) and 0 <= f < len(v.get("filters", [])):
        naam, regels = v["filters"][f]
        uit["current_filter"] = (naam, [(int(s), str(p)) for s, p in regels])
    if v.get("soort") == "openen" and not v.get("map_kiezen"):
        uit["writable"] = True
    return GEKOZEN, uit


def lees_antwoord(uitvoer: str) -> dict | None:
    """De laatste regel JSON van het venster; None als er niets bruikbaars kwam (het venster liep vast)."""
    for regel in reversed(uitvoer.strip().splitlines()):
        try:
            data = json.loads(regel)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("antwoord") in (GEKOZEN, GEANNULEERD):
            return data
    return None
