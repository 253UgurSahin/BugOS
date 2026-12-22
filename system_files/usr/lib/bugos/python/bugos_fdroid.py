"""BugOS en F-Droid: een vaste lijst goede Android-apps, veilig gehaald bij F-Droid, zonder de F-Droid-app.

De Winkel (pagina Android-apps) laat de lijst uit /usr/share/bugos/android/apps.json zien, met per app Installeren,
en daarna Openen en Verwijderen. Het zware werk gebeurt in een los proces (bugos-android catalogus | haal <pakket>),
nooit in de Winkel zelf: zie 'Zuinig met geheugen' hieronder.

Waarom niet gewoon f-droid.org/api/v1? Die zegt per app welke versie 'de beste' is, maar niet voor welke processor
(ABI) die gebouwd is en niet wie hem ondertekende. Lichess, NewPipe en Shattered Pixel Dungeon kregen zo de
verkeerde: een APK alleen voor telefoons (arm64-v8a), of van een andere ondertekenaar (dan weigert Android later het
bijwerken). Daarom leest BugOS de echte lijst van F-Droid (index-v2.json) en kiest zelf (kies_versie).

Alles is nagekeken, van één vastgezette sleutel tot elke APK (de keten, nagegaan met de echte bestanden van F-Droid):
  1. entry.jar (2,6 KB) is ondertekend door F-Droid. openssl controleert die handtekening met alleen onze vastgezette
     sleutel (/usr/share/bugos/android/fdroid-repo.pem; die heeft zelf de vingerafdruk VINGERAFDRUK).
  2. Die handtekening dekt META-INF/<naam>.SF; daarin staat de sha256 van MANIFEST.MF; daarin die van entry.json.
  3. entry.json noemt de sha256 en grootte van index-v2.json: die controleren we na het downloaden.
  4. index-v2.json noemt per APK zijn sha256 en grootte: die controleren we vóór het installeren.
  5. Android controleert zelf de handtekening in de APK, en neemt een update alleen aan van dezelfde ondertekenaar.
Daarbij nooit terug in de tijd: een entry.jar die ouder is dan wat we al hadden, telt niet (iemand die een oude lijst
met oude, lekke versies terugstuurt).

Zuinig met geheugen: index-v2.json is 75 MB (24 MB ingepakt), met 5000 apps. json.load daarvan kostte in een
testcomputer 617 MB geheugen. Daarom komt de lijst in stukjes op schijf (haal_index), en leest lees_pakketten alleen
de apps uit onze lijst (mmap: zoeken in het bestand zonder het in te lezen, en alleen dat stukje als JSON lezen). Wat
overblijft is een klein catalogus.json in je cache (~/.cache/bugos/android), dat de Winkel wel zelf mag lezen.

Wat f-droid.org ziet: je IP-adres en welke APK's je haalt (zoals bij elke download). We sturen alleen 'BugOS' als
naam van het programma mee, verder niets.
"""

from __future__ import annotations

import base64
import errno
import gzip
import hashlib
import http.client
import io
import json
import mmap
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path

from bugos_android import PAKKET, data_map, disk_full

# Waar F-Droid zijn apps neerzet (de officiële 'repo'). (Anders: alleen voor de test, met een nagemaakte repo.)
REPO = os.environ.get("BUGOS_FDROID_REPO", "https://f-droid.org/repo").rstrip("/")
# Wat BugOS zelf meelevert: de lijst (apps.json), de vastgezette sleutel en de pictogrammen van bij het bouwen.
DATA = Path(os.environ.get("BUGOS_ANDROID_DATA", "/usr/share/bugos/android"))
SLEUTEL = Path(os.environ.get("BUGOS_FDROID_SLEUTEL", str(DATA / "fdroid-repo.pem")))
# De SHA-256-vingerafdruk van het certificaat waarmee F-Droid zijn repo ondertekent (de sleutel 'Ciaran Gultnieks',
# geldig tot 2037; dezelfde als op f-droid.org en in de F-Droid-app). sleutel_klopt() vergelijkt het bestand hiermee,
# zodat een verkeerd bestand in BugOS nooit stilletjes als sleutel gaat tellen.
VINGERAFDRUK = os.environ.get("BUGOS_FDROID_VINGERAFDRUK",
                              "43238d512c1e5eb2d6569f4a3afbf5523418b82e0a3ed1552770abb9a9c9ccab")
UA = {"User-Agent": "BugOS"}
# Het Android van Waydroid: LineageOS 20, dat is Android 13 (SDK 33; nagekeken aan de naam van de beelden).
# Een app die minstens een nieuwer Android vraagt, installeert daar niet.
MAX_SDK = 33
# Hoe oud de catalogus mag zijn voordat de Winkel hem vanzelf ververst (F-Droid werkt zijn lijst ongeveer elke dag bij).
VERS_S = 12 * 3600
# De vorm van een bestandsnaam in de repo ('/org.schabi.newpipe_1015_cb84069.apk', '/<pakket>/en-US/icon_<..>.png'):
# alleen deze tekens, en nooit '..' (dan kan een naam nooit buiten de repo wijzen).
_APK_NAAM = re.compile(r"^/[A-Za-z0-9._-]+\.apk$")
_ICOON_NAAM = re.compile(r"^/[A-Za-z0-9._=/-]+\.png$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class Offline(Exception):
    """Geen verbinding met f-droid.org (of die gaf een fout)."""


class NietGevonden(Exception):
    """F-Droid heeft dit bestand niet (meer): de repo houdt alleen de laatste paar versies."""


class ControleMislukt(Exception):
    """Iets klopte niet: een handtekening, een sha256, een grootte, of de vorm van de lijst. Nooit gebruiken."""


# =========================================================================================== waar wat staat ===

def cache_map() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "bugos" / "android"


def catalogus_pad() -> Path:
    return cache_map() / "catalogus.json"


def icoon_map() -> Path:
    """De pictogrammen die bugos-android catalogus ophaalt (vers, met sha256 uit de index)."""
    return cache_map() / "iconen"


def eigen_pad() -> Path:
    """Wat BugOS zelf installeerde: {pakket: {'vc', 'signer'}}. Nodig voor een latere update: Android neemt die alleen
    aan van dezelfde ondertekenaar."""
    return data_map() / "bugos" / "android" / "apps.json"


def abis() -> tuple[str, ...]:
    """Voor welke processor een APK moet zijn, van best naar minder goed. Waydroid's beeld is x86_64 op een gewone pc;
    32-bit x86 draait daar ook (aanname: geen van de apps in de lijst heeft het nodig), dus alleen als reserve."""
    m = platform.machine().lower()
    if m in ("aarch64", "arm64"):
        return ("arm64-v8a", "armeabi-v7a")
    return ("x86_64", "x86")


def lijst() -> list[dict]:
    """De vaste lijst van BugOS: [{pakket, naam, soort ('app', 'spel' of 'winkel'), nl, en}]. Kapot of weg: leeg.
    Zonder versienummers: F-Droid houdt alleen de laatste paar versies in zijn repo, dus die kiezen we elke keer."""
    try:
        data = json.loads((DATA / "apps.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    uit = []
    for a in data.get("apps", []) if isinstance(data, dict) else []:
        if not isinstance(a, dict) or not PAKKET.match(str(a.get("pakket", ""))) or not a.get("naam"):
            continue
        uit.append({"pakket": str(a["pakket"]), "naam": str(a["naam"]), "soort": str(a.get("soort", "app")),
                    "nl": str(a.get("nl", "")), "en": str(a.get("en", ""))})
    return uit


def in_lijst(pakket: str) -> dict | None:
    return next((a for a in lijst() if a["pakket"] == pakket), None)


def _schrijf_json(pad: Path, data: dict) -> None:
    """Eerst een nieuw bestand, dan in één keer op zijn plek: nooit een half geschreven bestand."""
    pad.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=pad.parent, prefix=pad.name + ".", suffix=".nieuw")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, pad)
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        raise


def _lees_json(pad: Path) -> dict:
    try:
        data = json.loads(pad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# ========================================================================================== downloaden ===

def _open(url: str, kop: dict | None = None, timeout: int = 60):
    """Een adres openen, met alleen 'BugOS' als naam (geen gegevens over jou). Fouten worden Offline of NietGevonden."""
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers={**UA, **(kop or {})}), timeout=timeout)
    except urllib.error.HTTPError as e:
        raise (NietGevonden if e.code in (404, 410) else Offline)(f"{e.code} {url}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Offline(f"{url}: {e}") from None


def _haal_klein(url: str, max_bytes: int) -> bytes:
    """Een klein bestand (entry.jar, een pictogram) helemaal ophalen; groter dan max_bytes telt niet."""
    with _open(url) as r:
        try:
            data = r.read(max_bytes + 1)
        except OSError as e:
            raise Offline(f"{url}: {e}") from None
    if len(data) > max_bytes:
        raise ControleMislukt(f"te groot: {url}")
    return data


def _haal_naar(url: str, doel: Path, grootte: int, sha256: str, voortgang=None, ingepakt: bool = False) -> None:
    """Downloaden in stukjes van 64 KB naar doel (nooit alles in het geheugen), en alleen houden als de grootte en de
    sha256 precies kloppen. Eerst naar een tijdelijk bestand ernaast (een eigen naam: twee tegelijk zitten elkaar
    niet in de weg), pas daarna op zijn plek. voortgang(procent) bij elk nieuw procent.
    ingepakt: om een gzip-versie vragen (de index: 24 in plaats van 75 MB); de controle gaat over het uitgepakte."""
    doel.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=doel.parent, prefix=doel.name + ".", suffix=".deel")
    h = hashlib.sha256()
    n = 0
    laatste = -1
    try:
        with os.fdopen(fd, "wb") as f, _open(url, {"Accept-Encoding": "gzip"} if ingepakt else None) as r:
            bron = r
            if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                bron = gzip.GzipFile(fileobj=r)
            while True:
                try:
                    stuk = bron.read(1 << 16)
                except (OSError, EOFError, zlib.error, http.client.HTTPException) as e:   # the connection broke
                    raise Offline(f"{url}: {e}") from None
                if not stuk:
                    break
                n += len(stuk)
                if n > grootte:
                    raise ControleMislukt(f"groter dan gezegd: {url}")
                h.update(stuk)
                f.write(stuk)
                if voortgang is not None and grootte > 0 and n * 100 // grootte != laatste:
                    laatste = n * 100 // grootte
                    voortgang(laatste)
        if n < grootte:   # the connection closed before the end: that is not 'damaged or changed' (B183)
            raise Offline(f"{n} of {grootte} bytes: {url}")
        if n != grootte or h.hexdigest() != sha256:
            raise ControleMislukt(f"klopt niet: {url}")
        os.replace(tmp, doel)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# ===================================================================================== de keten nakijken ===

def _b64_sha256(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


def _manifest(tekst: str) -> list[dict[str, str]]:
    """De secties van een JAR-manifest (MANIFEST.MF, <naam>.SF): regels 'Naam: waarde', een lege regel begint de
    volgende sectie, en een regel die met één spatie begint, hoort nog bij de vorige (regels zijn hoogstens 72
    bytes lang, een lange waarde loopt zo door)."""
    secties: list[dict[str, str]] = []
    huidig: dict[str, str] = {}
    laatste = ""
    for regel in tekst.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not regel:
            if huidig:
                secties.append(huidig)
            huidig, laatste = {}, ""
            continue
        if regel.startswith(" ") and laatste:
            huidig[laatste] += regel[1:]
            continue
        sleutel, scheiding, waarde = regel.partition(": ")
        if scheiding:
            huidig[sleutel] = waarde
            laatste = sleutel
    if huidig:
        secties.append(huidig)
    return secties


def sleutel_klopt(pad: Path | None = None) -> bool:
    """Is het sleutelbestand echt het certificaat van F-Droid (zijn SHA-256 is VINGERAFDRUK)? Zonder openssl."""
    try:
        # utf-8 met 'replace': boven het certificaat staat uitleg in het Nederlands (met ë); het certificaat zelf is
        # gewone base64.
        pem = (pad or SLEUTEL).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    m = re.search(r"-----BEGIN CERTIFICATE-----([A-Za-z0-9+/=\s]+)-----END CERTIFICATE-----", pem)
    if m is None:
        return False
    try:
        der = base64.b64decode("".join(m.group(1).split()), validate=True)
    except ValueError:
        return False
    return hashlib.sha256(der).hexdigest() == VINGERAFDRUK.lower().replace(":", "")


def controleer_entry(jar: bytes) -> dict:
    """entry.jar nakijken (stap 1 en 2 van de keten) en entry.json teruggeven. Bij elke afwijking: ControleMislukt.

    De handtekening zelf (PKCS#7 in META-INF/<naam>.RSA) controleert openssl, met -nointern en -certfile: dan telt
    alleen onze vastgezette sleutel, nooit een certificaat dat in het bestand zelf meekomt. -noverify: het certificaat
    van F-Droid is door F-Droid zelf ondertekend (geen keten naar een bekende instantie); het vastzetten is de
    controle. -binary: de .SF precies zoals hij is (geen omzetting van regeleinden)."""
    if not sleutel_klopt():
        raise ControleMislukt("de vastgezette sleutel klopt niet")
    openssl = shutil.which("openssl")
    if openssl is None:
        raise ControleMislukt("openssl ontbreekt")
    try:
        z = zipfile.ZipFile(io.BytesIO(jar))
    except zipfile.BadZipFile:
        raise ControleMislukt("entry.jar is geen zip") from None
    with z:
        namen = z.namelist()
        if any(i.file_size > (1 << 20) for i in z.infolist()):
            raise ControleMislukt("entry.jar: te groot")
        sf = [n for n in namen if n.upper().startswith("META-INF/") and n.upper().endswith(".SF")]
        if len(sf) != 1:
            raise ControleMislukt("entry.jar: niet precies één .SF")
        basis = sf[0][:-3]
        blokken = [basis + e for e in (".RSA", ".EC", ".DSA") if basis + e in namen]
        if len(blokken) != 1 or "META-INF/MANIFEST.MF" not in namen or "entry.json" not in namen:
            raise ControleMislukt("entry.jar: onderdelen ontbreken")
        sf_b, blok_b = z.read(sf[0]), z.read(blokken[0])
        mf_b, entry_b = z.read("META-INF/MANIFEST.MF"), z.read("entry.json")
    with tempfile.TemporaryDirectory(prefix="bugos-fdroid-") as tmp:
        sf_p, blok_p = Path(tmp) / "handtekening.sf", Path(tmp) / "handtekening.blok"
        sf_p.write_bytes(sf_b)
        blok_p.write_bytes(blok_b)
        try:
            r = subprocess.run([openssl, "cms", "-verify", "-inform", "DER", "-in", str(blok_p), "-content", str(sf_p),
                                "-binary", "-noverify", "-nointern", "-certfile", str(SLEUTEL), "-out", os.devnull],
                               capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            raise ControleMislukt("openssl liep niet") from None
    if r.returncode != 0:
        raise ControleMislukt("de handtekening van entry.jar klopt niet")
    hoofd = _manifest(sf_b.decode("utf-8", "replace"))
    if not hoofd or hoofd[0].get("SHA-256-Digest-Manifest") != _b64_sha256(mf_b):
        raise ControleMislukt("de .SF past niet bij MANIFEST.MF")
    sectie = next((s for s in _manifest(mf_b.decode("utf-8", "replace")) if s.get("Name") == "entry.json"), None)
    if sectie is None or sectie.get("SHA-256-Digest") != _b64_sha256(entry_b):
        raise ControleMislukt("MANIFEST.MF past niet bij entry.json")
    try:
        entry = json.loads(entry_b)
    except ValueError:
        raise ControleMislukt("entry.json is geen JSON") from None
    index = entry.get("index") if isinstance(entry, dict) else None
    # De vorm van index-v2 (entry 'version' 20000 en hoger, nu 30000). Een heel andere vorm: liever niets dan raden.
    if not isinstance(index, dict) or not isinstance(entry.get("version"), int) or entry["version"] < 20000 \
            or not isinstance(entry.get("timestamp"), int) or index.get("name") != "/index-v2.json" \
            or not _SHA256.match(str(index.get("sha256", ""))) or not isinstance(index.get("size"), int) \
            or not 0 < index["size"] < (1 << 30):
        raise ControleMislukt("entry.json heeft een onbekende vorm")
    return entry


def haal_entry() -> dict:
    """entry.jar van F-Droid ophalen en nakijken. Offline of ControleMislukt als het niet kan of niet klopt."""
    return controleer_entry(_haal_klein(REPO + "/entry.jar", 1 << 20))


def haal_index(entry: dict, doel: Path) -> None:
    """index-v2.json ophalen (ingepakt) naar doel, en alleen houden als hij precies is wat entry.json zegt."""
    index = entry["index"]
    _haal_naar(REPO + index["name"], doel, index["size"], index["sha256"], ingepakt=True)


# ======================================================================================== de lijst lezen ===
_DECODER = json.JSONDecoder()


def _object_op(mm: mmap.mmap, plek: int) -> object | None:
    """Het JSON-object dat op deze plek begint. Alleen een stukje lezen, en groter als het er niet in past (één app
    is meestal een paar honderd KB: alle versies, met hun teksten in tientallen talen)."""
    venster = 1 << 18
    while True:
        stuk = mm[plek:plek + venster].decode("utf-8", errors="ignore")
        try:
            return _DECODER.raw_decode(stuk)[0]
        except json.JSONDecodeError:
            if plek + venster >= len(mm) or venster >= (64 << 20):
                return None
            venster *= 4


def _pakket_uit(mm: mmap.mmap, pakket: str, vanaf: int) -> dict | None:
    """Het stuk van één app uit de lijst ("<pakket>": {"metadata": ..., "versions": ...}). Een pakketnaam tussen
    aanhalingstekens kan in geldige JSON alleen als sleutel of als hele tekst voorkomen (een aanhalingsteken in een
    tekst staat er altijd als \\"); als hij gevolgd wordt door ':' en '{', is het een sleutel. Precies één app met
    'metadata' en 'versions', anders liever niets."""
    sleutel = b'"' + pakket.encode("ascii") + b'"'
    leeg = b" \t\r\n"
    gevonden: list[dict] = []
    i = mm.find(sleutel, vanaf)
    while i >= 0 and len(gevonden) < 2:
        j = i + len(sleutel)
        while j < len(mm) and mm[j] in leeg:
            j += 1
        if j < len(mm) and mm[j] == ord(":"):
            j += 1
            while j < len(mm) and mm[j] in leeg:
                j += 1
            if j < len(mm) and mm[j] == ord("{"):
                obj = _object_op(mm, j)
                if isinstance(obj, dict) and isinstance(obj.get("metadata"), dict) \
                        and isinstance(obj.get("versions"), dict):
                    gevonden.append(obj)
        i = mm.find(sleutel, i + 1)
    return gevonden[0] if len(gevonden) == 1 else None


def lees_pakketten(pad: Path, pakketten: list[str]) -> dict[str, dict]:
    """{pakket: zijn stuk uit index-v2.json} voor alleen deze apps, zonder de hele lijst in te lezen (zie boven)."""
    uit: dict[str, dict] = {}
    with open(pad, "rb") as f:
        if os.fstat(f.fileno()).st_size == 0:
            return uit
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            begin = mm.find(b'"packages"')
            if begin < 0:
                return uit
            for pakket in pakketten:
                if PAKKET.match(pakket):
                    obj = _pakket_uit(mm, pakket, begin)
                    if obj is not None:
                        uit[pakket] = obj
    return uit


def _ondertekenaars(versie: dict) -> list[str]:
    s = (versie.get("manifest") or {}).get("signer") or {}
    return [x for x in s.get("sha256") or [] if isinstance(x, str)] if isinstance(s, dict) else []


def kies_versie(pakket: dict, signer: str | None = None, abis_: tuple[str, ...] | None = None,
                max_sdk: int = MAX_SDK) -> dict | None:
    """De APK die BugOS van deze app installeert, of None als er geen is die hier werkt. De regels:
      1. de processor (ABI): geen eigen code (werkt overal), of code voor deze pc (x86_64). x86 alleen als reserve;
      2. alleen stabiele versies (geen 'releaseChannels', dus geen bèta);
      3. niet voor een nieuwer Android dan dat van Waydroid (minSdkVersion <= MAX_SDK);
      4. de ondertekenaar: installeerde BugOS deze app al eens, dan dezelfde als toen (anders weigert Android de
         update); anders die F-Droid aanraadt (metadata.preferredSigner, de maker zelf): dan kan de F-Droid-app hem
         later bijwerken. Is er van die ondertekenaar niets bruikbaars, dan een andere (alleen bij een nieuwe app);
      5. de hoogste versionCode.
    Gemaakt op de echte lijst van F-Droid (30-11-2026): Lichess krijgt 300301 (x86_64) in plaats van 300303 (arm64,
    wat api/v1 aanraadt); NewPipe 1015 van de maker in plaats van 1017 (ondertekend door F-Droid).
    Uit: {vc, versie, bestand, sha256, grootte, signer, minsdk}."""
    abis_ = abis_ or abis()
    meta = pakket.get("metadata") or {}
    bruikbaar: list[tuple[int, int, dict]] = []
    for v in (pakket.get("versions") or {}).values():
        if not isinstance(v, dict):
            continue
        man = v.get("manifest") or {}
        bestand = v.get("file") or {}
        code = man.get("versionCode")
        if not isinstance(code, int) or not isinstance(bestand, dict):
            continue
        eigen = man.get("nativecode") or []
        if eigen and not any(a in eigen for a in abis_):
            continue
        if v.get("releaseChannels"):
            continue
        sdk = (man.get("usesSdk") or {}).get("minSdkVersion", 1)
        if not isinstance(sdk, int) or sdk > max_sdk:
            continue
        if not _APK_NAAM.match(str(bestand.get("name", ""))) or ".." in str(bestand.get("name", "")) \
                or not _SHA256.match(str(bestand.get("sha256", ""))) or not isinstance(bestand.get("size"), int) \
                or not 0 < bestand["size"] < (2 << 30):
            continue
        # Hoe goed de processor past: geen eigen code of de beste ABI (2) gaat voor de reserve-ABI (1).
        rang = 2 if not eigen or abis_[0] in eigen else 1
        bruikbaar.append((rang, code, v))
    voorkeur = signer or meta.get("preferredSigner")
    met_voorkeur = [b for b in bruikbaar if voorkeur and voorkeur in _ondertekenaars(b[2])]
    kandidaten = met_voorkeur if (signer or met_voorkeur) else bruikbaar
    if not kandidaten:
        return None
    _rang, _code, v = max(kandidaten, key=lambda b: (b[0], b[1]))
    man, bestand = v["manifest"], v["file"]
    return {"vc": man["versionCode"], "versie": str(man.get("versionName") or ""), "bestand": bestand["name"],
            "sha256": bestand["sha256"], "grootte": bestand["size"],
            "signer": (_ondertekenaars(v) or [""])[0], "minsdk": (man.get("usesSdk") or {}).get("minSdkVersion", 1)}


def _icoon_van(meta: dict) -> dict | None:
    """Het pictogram van een app uit de lijst: {naam, sha256} (Engels, of anders de eerste taal)."""
    icoon = meta.get("icon")
    if not isinstance(icoon, dict) or not icoon:
        return None
    keuze = icoon.get("en-US") or next(iter(icoon.values()))
    if not isinstance(keuze, dict):
        return None
    naam, sha = str(keuze.get("name", "")), str(keuze.get("sha256", ""))
    if not _ICOON_NAAM.match(naam) or ".." in naam or not _SHA256.match(sha):
        return None
    return {"naam": naam, "sha256": sha}


# =========================================================================================== de catalogus ===

def lees_catalogus() -> dict:
    """De catalogus zoals bugos-android catalogus hem schreef (klein: alleen de apps uit de lijst). Leeg als er nog
    geen is. Licht genoeg voor de Winkel zelf."""
    cat = _lees_json(catalogus_pad())
    return cat if isinstance(cat.get("apps"), dict) else {}


def is_vers(cat: dict, nu: float | None = None) -> bool:
    """Is de catalogus nog goed: jonger dan VERS_S, voor deze processor, en gemaakt van dezelfde lijst van BugOS (na
    een update van BugOS kan er een app bij zijn gekomen)?"""
    if not cat:
        return False
    nu = time.time() if nu is None else nu
    return (0 <= nu - float(cat.get("gemaakt", 0)) < VERS_S and cat.get("abis") == list(abis())
            and cat.get("lijst") == sorted(a["pakket"] for a in lijst()))


def _lees_index(werkmap: Path, oud: dict) -> tuple[dict, dict[str, dict] | None]:
    """(entry, {pakket: stuk}) van de lijst van nu. Is de index niet veranderd sinds oud (dezelfde sha256), dan
    None voor de pakketten: niets te doen, geen 24 MB downloaden. De index zelf gaat altijd weer weg."""
    entry = haal_entry()
    if oud and entry["timestamp"] < int(oud.get("tijd", 0)):
        raise ControleMislukt("deze lijst is ouder dan wat we al hadden")
    pakketten = sorted(a["pakket"] for a in lijst())
    if oud and oud.get("index_sha256") == entry["index"]["sha256"] and oud.get("abis") == list(abis()) \
            and oud.get("lijst") == pakketten:
        return entry, None
    werkmap.mkdir(parents=True, exist_ok=True)
    fd, naam = tempfile.mkstemp(dir=werkmap, prefix="index-v2.", suffix=".json")
    os.close(fd)
    pad = Path(naam)
    try:
        haal_index(entry, pad)
        return entry, lees_pakketten(pad, pakketten)
    finally:
        pad.unlink(missing_ok=True)


def ververs(nu: bool = False) -> str:
    """De catalogus bijwerken (in een los proces: bugos-android catalogus). 'KLAAR', 'offline', 'controle-mislukt'
    (een handtekening, sha256 of grootte klopte niet: niets gebruikt), 'schijf-vol' of 'fout' (schrijven in je cache
    lukte niet). nu=False: niets doen zolang hij vers is (is_vers)."""
    oud = lees_catalogus()
    if not nu and is_vers(oud):
        return "KLAAR"
    try:
        entry, pakketten = _lees_index(cache_map(), oud)
        if pakketten is None:
            oud["gemaakt"] = time.time()
            _schrijf_json(catalogus_pad(), oud)
            haal_iconen(oud, icoon_map())
            return "KLAAR"
        eigen = lees_eigen()
        apps: dict[str, dict] = {}
        iconen: dict[str, dict] = {}
        for pakket, stuk in pakketten.items():
            keuze = kies_versie(stuk, signer=(eigen.get(pakket) or {}).get("signer") or None)
            if keuze is not None:
                apps[pakket] = keuze
            icoon = _icoon_van(stuk.get("metadata") or {})
            if icoon is not None:
                iconen[pakket] = icoon
        cat = {"versie": 1, "index_sha256": entry["index"]["sha256"], "tijd": entry["timestamp"],
               "gemaakt": time.time(), "abis": list(abis()), "lijst": sorted(a["pakket"] for a in lijst()),
               "apps": apps, "iconen": iconen}
        _schrijf_json(catalogus_pad(), cat)
        haal_iconen(cat, icoon_map())
        return "KLAAR"
    except Offline:
        return "offline"
    except ControleMislukt:
        return "controle-mislukt"
    except OSError as e:
        return "schijf-vol" if disk_full(e) else "fout"


def haal_iconen(cat: dict, map_: Path) -> int:
    """De pictogrammen uit de catalogus ophalen naar map_ (<pakket>.png), elk nagekeken met zijn sha256 uit de index.
    Al goed: niet opnieuw. Lukt een pictogram niet, dan blijft het het lijnicoontje (geen fout). Geeft het aantal."""
    aantal = 0
    for pakket, icoon in (cat.get("iconen") or {}).items():
        if not PAKKET.match(pakket) or not isinstance(icoon, dict) or not _SHA256.match(str(icoon.get("sha256", ""))):
            continue
        doel = map_ / f"{pakket}.png"
        try:
            if doel.is_file() and hashlib.sha256(doel.read_bytes()).hexdigest() == icoon["sha256"]:
                aantal += 1
                continue
        except OSError:
            pass
        if not _ICOON_NAAM.match(str(icoon.get("naam", ""))) or ".." in str(icoon.get("naam", "")):
            continue
        try:
            data = _haal_klein(REPO + icoon["naam"], 1 << 20)
        except (Offline, NietGevonden, ControleMislukt):
            continue
        if hashlib.sha256(data).hexdigest() != icoon["sha256"] or not data.startswith(b"\x89PNG"):
            continue
        try:
            map_.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=map_, prefix=f"{pakket}.", suffix=".deel")
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.chmod(tmp, 0o644)
            os.replace(tmp, doel)
            aantal += 1
        except OSError:
            continue
    return aantal


def bouw_iconen(map_: Path) -> int:
    """Bij het bouwen van BugOS: de pictogrammen van de apps in de lijst in het image zetten (/usr/share/bugos/android/
    iconen). Dan staan ze er ook als de Winkel nog nooit de lijst van F-Droid ophaalde (vóór het klaarzetten, of
    zonder internet). Dezelfde nagekeken keten als altijd. Geeft het aantal; zonder internet 0 (geen fout)."""
    with tempfile.TemporaryDirectory(prefix="bugos-fdroid-bouw-") as tmp:
        try:
            _entry, pakketten = _lees_index(Path(tmp), {})
        except (Offline, ControleMislukt, OSError):
            return 0
        iconen: dict[str, dict] = {}
        for pakket, stuk in (pakketten or {}).items():
            gevonden = _icoon_van(stuk.get("metadata") or {})
            if gevonden is not None:
                iconen[pakket] = gevonden
        return haal_iconen({"iconen": iconen}, map_)


def icoon(pakket: str) -> str:
    """Het pictogram van een app uit de lijst: vers uit de cache, anders dat uit het image, anders '' (dan tekent de
    Winkel het lijnicoontje)."""
    for map_ in (icoon_map(), DATA / "iconen"):
        pad = map_ / f"{pakket}.png"
        if pad.is_file():
            return str(pad)
    return ""


# ============================================================================== een app ophalen en bijhouden ===

def keuze_van(pakket: str, verversen: bool = True) -> dict | None:
    """Wat BugOS van deze app zou installeren (uit de catalogus). Staat hij er niet in en mag het: eerst de catalogus
    bijwerken. None: geen APK die hier werkt. Offline/ControleMislukt als bijwerken niet lukte (volle schijf: OSError)."""
    cat = lees_catalogus()
    if pakket in (cat.get("apps") or {}):
        return cat["apps"][pakket]
    if verversen:
        uitkomst = ververs(nu=not cat or not is_vers(cat) or pakket not in (cat.get("lijst") or []))
        if uitkomst == "offline":
            raise Offline("catalogus")
        if uitkomst == "schijf-vol":
            raise OSError(errno.ENOSPC, "catalogus")
        if uitkomst != "KLAAR":
            raise ControleMislukt("catalogus")
        return (lees_catalogus().get("apps") or {}).get(pakket)
    return None


def haal_apk(pakket: str, keuze: dict, voortgang=None) -> Path:
    """De APK van deze keuze downloaden naar ~/.cache/bugos/android/apk/<pakket>.apk, alleen als de grootte en de
    sha256 precies zijn wat de (nagekeken) index zegt. NietGevonden: F-Droid heeft hem niet meer (ververs dan de
    catalogus); Offline; ControleMislukt."""
    bestand = str(keuze.get("bestand", ""))
    if not PAKKET.match(pakket) or not _APK_NAAM.match(bestand) or ".." in bestand \
            or not _SHA256.match(str(keuze.get("sha256", ""))) or not isinstance(keuze.get("grootte"), int):
        raise ControleMislukt("een rare keuze")
    doel = cache_map() / "apk" / f"{pakket}.apk"
    _haal_naar(REPO + bestand, doel, keuze["grootte"], keuze["sha256"], voortgang=voortgang)
    return doel


def lees_eigen() -> dict:
    return _lees_json(eigen_pad())


def onthoud(pakket: str, keuze: dict) -> None:
    """Na installeren: welke versie en welke ondertekenaar (voor een latere update)."""
    eigen = lees_eigen()
    eigen[pakket] = {"vc": keuze.get("vc"), "signer": keuze.get("signer", "")}
    try:
        _schrijf_json(eigen_pad(), eigen)
    except OSError:
        pass


def vergeet(pakket: str) -> None:
    """Na verwijderen: BugOS houdt deze app niet meer bij."""
    eigen = lees_eigen()
    if eigen.pop(pakket, None) is not None:
        try:
            _schrijf_json(eigen_pad(), eigen)
        except OSError:
            pass
