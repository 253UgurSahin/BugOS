"""'Ready for anti-cheat' (Settings > Apps and gaming): the points anti-cheat on Linux looks at, read without root.
No Qt: unit-tested with fake /sys and /proc trees in tools/test_settings_gaming.py.

Why these points: Easy Anti-Cheat v2 (the Fortnite beta, December 2026) only accepts a Secure Boot chain with keys of
the distribution (Fedora, Universal Blue), a TPM 2.0, and a kernel that nobody signed with a home-made key
(docs: the gaming proposal, section 2 row 2 and 4.4). What we read, and where:

- Secure Boot: the UEFI variable SecureBoot (efivarfs files are readable for every account: 4 bytes attributes, then
  the value) and SetupMode (1: no keys, so nothing is checked). No /sys/firmware/efi: the PC starts in legacy BIOS
  mode. Fallback: 'mokutil --sb-state'.
- TPM: /sys/class/tpm/tpm0/tpm_version_major ("2"); no tpm device at all: off in the BIOS, or not there.
- Kernel: the Authenticode signatures in the running kernel's own file, /usr/lib/modules/<release>/vmlinuz (readable
  for everyone on BugOS). The BugOS kernel is Fedora's kernel-core, signed by 'Fedora Secure Boot Signer' (and also by
  Universal Blue's 'ublue kernel' key, from the Universal Blue base image).
- Drivers: /proc/sys/kernel/tainted, bit 13 ('E'): a module without a valid signature was loaded.
- Keys: the extra Secure Boot keys (MOK) shim exposes as the UEFI variable MokListRT. Fedora's own CA and Universal
  Blue's key (the BugOS installer enrols it for NVIDIA drivers) are fine; anything else was added by hand.
  Fallback: 'mokutil --list-enrolled'. Neither readable: unknown, and we say so.
- Kernel lockdown: /sys/kernel/security/lockdown (readable for everyone), e.g. 'none [integrity] confidentiality': the
  bracketed word is the current mode. Fedora's kernel locks itself down to 'integrity' when it starts with Secure
  Boot, so it says whether the chain really reached the running kernel. 'none' is a warning, not a failure: no
  anti-cheat on Linux documents it as a requirement (the proposal asks to check whether it is feasible, section 4.4).
- IOMMU: /sys/class/iommu/ has an entry per IOMMU the kernel uses (ivhdN on AMD: AMD-Vi; dmarN on Intel: VT-d).
  Anti-cheat on Windows asks for it against cheats that read memory over hardware (DMA); on Linux no anti-cheat
  documents it yet, so a missing IOMMU is a warning with the BIOS setting to turn on, not a failure.
"""

from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import bugos_config as _c
from bugos_base import t

EFI_GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"   # EFI_GLOBAL_VARIABLE: SecureBoot, SetupMode
SHIM_GUID = "605dab50-e046-4300-abb6-3dd810dd8b23"    # shim's variables: MokListRT
X509_TYPE = bytes.fromhex("a159c0a5e494a74a87b5ab155c2bf072")   # EFI_CERT_X509_GUID (a5c059a1-94e4-4aa7-...)
TAINT_UNSIGNED_MODULE = 1 << 13

OK, BAD, WARN, UNKNOWN = "ok", "bad", "warn", "unknown"
# The points, in the order the page shows them: first what is set in the BIOS/UEFI, then the running system.
KEYS = ("secure_boot", "tpm", "iommu", "kernel", "lockdown", "drivers", "keys")
# Signers and keys that come with the distribution, not from someone at home.
_TRUSTED = re.compile(r"fedora|red hat|universal blue|ublue", re.IGNORECASE)


@dataclass
class Item:
    key: str                    # one of KEYS
    state: str                  # ok | bad | warn | unknown
    why: str = ""               # a short code for the text (off, legacy, setup_mode, none, v1, other, key_add, ...)
    names: list[str] = field(default_factory=list)   # signers or key names, to show


# ------------------------------------------------------------------------------------------------ DER bits ---

def _tlv(data: bytes, i: int) -> tuple[int, int, int] | None:
    """One DER element at i: (tag, start of content, end of content). None when it does not fit."""
    if i + 2 > len(data):
        return None
    tag, n = data[i], data[i + 1]
    i += 2
    if n & 0x80:
        count = n & 0x7F
        if count == 0 or count > 4 or i + count > len(data):
            return None
        n = int.from_bytes(data[i:i + count], "big")
        i += count
    if i + n > len(data):
        return None
    return tag, i, i + n


def _children(data: bytes, start: int, end: int) -> list[tuple[int, int, int]]:
    out, i = [], start
    while i < end:
        el = _tlv(data, i)
        if el is None or el[2] > end:
            break
        out.append(el)
        i = el[2]
    return out


_CN, _OU, _O = bytes.fromhex("550403"), bytes.fromhex("55040b"), bytes.fromhex("55040a")


def _name(data: bytes, start: int, end: int) -> str:
    """An X.509 Name (SEQUENCE of SET of SEQUENCE {OID, value}) as 'CN, OU, ..., O': Fedora's kernel signer is
    'kernel-signer, Fedora Secure Boot Signer, bkernel01 kernel, Red Hat, Inc.', so the OU matters too."""
    found: dict[bytes, list[str]] = {_CN: [], _OU: [], _O: []}
    for _t, s, e in _children(data, start, end):                 # SET
        for _t2, s2, e2 in _children(data, s, e):                # SEQUENCE {OID, value}
            parts = _children(data, s2, e2)
            if len(parts) == 2 and parts[0][0] == 0x06:
                oid = data[parts[0][1]:parts[0][2]]
                if oid in found:
                    found[oid].append(data[parts[1][1]:parts[1][2]].decode("utf-8", "replace"))
    return ", ".join(found[_CN] + found[_OU] + found[_O])


def friendly(name: str) -> str:
    """For the page: 'Fedora' or 'Universal Blue' for theirs, otherwise the first part (the CN)."""
    low = name.lower()
    if "fedora" in low or "red hat" in low:
        return "Fedora"
    if "universal blue" in low or "ublue" in low:
        return "Universal Blue"
    return name.split(", ")[0]


def certificate_subjects(data: bytes) -> list[str]:
    """The subject of every X.509 certificate in a DER blob (a certificate, or a PKCS#7 signature that carries
    certificates), found by walking the structure: a certificate is SEQUENCE {tbs SEQUENCE, algorithm SEQUENCE,
    BIT STRING}, and in tbs the subject is the SEQUENCE after the validity."""
    subjects: list[str] = []

    def walk(start: int, end: int, depth: int) -> None:
        if depth > 12:
            return
        for tag, s, e in _children(data, start, end):
            if tag == 0x30:
                parts = _children(data, s, e)
                if len(parts) == 3 and parts[0][0] == 0x30 and parts[1][0] == 0x30 and parts[2][0] == 0x03:
                    tbs = _children(data, parts[0][1], parts[0][2])
                    if tbs and tbs[0][0] == 0xA0:        # [0] version
                        tbs = tbs[1:]
                    # serial, signature algorithm, issuer, validity, subject
                    if len(tbs) >= 5 and tbs[4][0] == 0x30:
                        subjects.append(_name(data, tbs[4][1], tbs[4][2]))
                        continue
            if tag & 0x20:                                # constructed: look inside
                walk(s, e, depth + 1)

    walk(0, len(data), 0)
    return [s for s in subjects if s]


# ------------------------------------------------------------------------------------- kernel signatures ---

def pe_signatures(path: Path) -> list[bytes] | None:
    """The Authenticode blobs (PKCS#7) in a PE file, such as an EFI-stub kernel. [] when it is not signed, None when
    the file cannot be read. Only the headers and the certificate table are read, not the whole 15-20 MB."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
            if head[:2] != b"MZ" or len(head) < 0x40:
                return []
            pe = struct.unpack_from("<I", head, 0x3C)[0]
            if pe + 24 > len(head) or head[pe:pe + 4] != b"PE\0\0":
                return []
            opt = pe + 24
            magic = struct.unpack_from("<H", head, opt)[0]
            dirs = opt + (96 if magic == 0x10B else 112 if magic == 0x20B else 0)
            if dirs == opt or dirs + 5 * 8 > len(head):
                return []
            count = struct.unpack_from("<I", head, dirs - 4)[0]
            if count < 5:
                return []
            offset, size = struct.unpack_from("<II", head, dirs + 4 * 8)   # entry 4: the certificate table
            if not offset or not size or size > 1 << 20:
                return []
            f.seek(offset)
            table = f.read(size)
    except (OSError, struct.error):
        return None
    blobs, i = [], 0
    while i + 8 <= len(table):
        length, _revision, kind = struct.unpack_from("<IHH", table, i)
        if length < 8 or i + length > len(table):
            break
        if kind == 2:   # WIN_CERT_TYPE_PKCS_SIGNED_DATA
            blobs.append(table[i + 8:i + length])
        i += (length + 7) & ~7
    return blobs


def kernel_path(modules: Path, release: str) -> Path:
    return modules / release / "vmlinuz"


def check_kernel(modules: Path, release: str) -> Item:
    blobs = pe_signatures(kernel_path(modules, release))
    if blobs is None:
        blobs = pe_signatures(Path("/boot") / f"vmlinuz-{release}") if modules == Path("/usr/lib/modules") else None
    if blobs is None:
        return Item("kernel", UNKNOWN, "unreadable")
    signers = []
    for b in blobs:
        for s in certificate_subjects(b):
            if s not in signers:
                signers.append(s)
    if not signers:
        return Item("kernel", BAD, "unsigned")
    if any("fedora secure boot" in s.lower() for s in signers):
        return Item("kernel", OK, "fedora", signers)
    if any(_TRUSTED.search(s) for s in signers):
        return Item("kernel", OK, "distribution", signers)
    return Item("kernel", BAD, "other", signers)


# ----------------------------------------------------------------------------------------- Secure Boot ---

def _efi_value(sys_root: Path, name: str, guid: str) -> int | None | bool:
    """The one-byte value of a UEFI variable; False when the variable is not there, None when it cannot be read."""
    path = sys_root / "firmware" / "efi" / "efivars" / f"{name}-{guid}"
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return False
    except OSError:
        return None
    return data[4] if len(data) >= 5 else None


def check_secure_boot(sys_root: Path) -> Item:
    if not (sys_root / "firmware" / "efi").is_dir():
        return Item("secure_boot", BAD, "legacy")
    value = _efi_value(sys_root, "SecureBoot", EFI_GLOBAL)
    if value is None or (value is False and not any((sys_root / "firmware" / "efi" / "efivars").glob("*"))):
        # Not readable, or efivarfs is not mounted: ask mokutil.
        code, out = RUN("mokutil", "--sb-state")
        low = out.lower()
        if code == 0 and "secureboot enabled" in low:
            return Item("secure_boot", OK)
        if "secureboot disabled" in low:
            return Item("secure_boot", BAD, "off")
        if "doesn't support secure boot" in low or "not supported" in low:
            return Item("secure_boot", BAD, "unsupported")
        return Item("secure_boot", UNKNOWN, "unreadable")
    if value is False:
        return Item("secure_boot", BAD, "unsupported")   # UEFI without the variable: no Secure Boot at all
    if value != 1:
        return Item("secure_boot", BAD, "off")
    if _efi_value(sys_root, "SetupMode", EFI_GLOBAL) == 1:
        return Item("secure_boot", BAD, "setup_mode")
    return Item("secure_boot", OK)


# ------------------------------------------------------------------------------------------------- TPM ---

def check_tpm(sys_root: Path) -> Item:
    tpm_class = sys_root / "class" / "tpm"
    try:
        devices = sorted(p for p in tpm_class.iterdir() if re.fullmatch(r"tpm\d+", p.name))
    except FileNotFoundError:
        devices = []
    except OSError:
        return Item("tpm", UNKNOWN, "unreadable")
    if not devices:
        return Item("tpm", BAD, "none")
    versions = []
    for d in devices:
        try:
            versions.append((d / "tpm_version_major").read_text().strip())
        except OSError:
            versions.append("")
    if "2" in versions:
        return Item("tpm", OK)
    if "1" in versions:
        return Item("tpm", BAD, "v1")
    return Item("tpm", UNKNOWN, "version")


# -------------------------------------------------------------------------------------- lockdown, IOMMU ---

def check_lockdown(sys_root: Path) -> Item:
    """Kernel lockdown, from securityfs: 'none [integrity] confidentiality' (the current mode in brackets)."""
    path = sys_root / "kernel" / "security" / "lockdown"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return Item("lockdown", UNKNOWN, "missing")
    except OSError:
        return Item("lockdown", UNKNOWN, "unreadable")
    m = re.search(r"\[([a-z]+)\]", text)
    if not m:
        return Item("lockdown", UNKNOWN, "unreadable")
    if m.group(1) in ("integrity", "confidentiality"):
        return Item("lockdown", OK, m.group(1), [m.group(1)])
    return Item("lockdown", WARN, "none")


def check_iommu(sys_root: Path) -> Item:
    """IOMMU: the kernel lists each IOMMU it uses under /sys/class/iommu (ivhd0 on AMD, dmar0 on Intel)."""
    try:
        names = sorted(p.name for p in (sys_root / "class" / "iommu").iterdir())
    except FileNotFoundError:
        names = []
    except OSError:
        return Item("iommu", UNKNOWN, "unreadable")
    if not names:
        return Item("iommu", WARN, "none")
    kinds = []
    for name in names:
        kind = "AMD-Vi" if name.startswith("ivhd") else "Intel VT-d" if name.startswith("dmar") else name
        if kind not in kinds:
            kinds.append(kind)
    return Item("iommu", OK, "", kinds)


# ---------------------------------------------------------------------------------------- drivers, keys ---

def check_drivers(proc_root: Path) -> Item:
    try:
        taint = int((proc_root / "sys" / "kernel" / "tainted").read_text().strip())
    except (OSError, ValueError):
        return Item("drivers", UNKNOWN, "unreadable")
    if taint & TAINT_UNSIGNED_MODULE:
        return Item("drivers", BAD, "unsigned")
    return Item("drivers", OK)


def signature_list_entries(data: bytes) -> tuple[list[str], int]:
    """EFI_SIGNATURE_LISTs (as in MokListRT): (subjects of the X.509 keys, number of other entries such as file
    hashes)."""
    names, others, i = [], 0, 0
    while i + 28 <= len(data):
        kind = data[i:i + 16]
        list_size, header_size, sig_size = struct.unpack_from("<III", data, i + 16)
        if list_size < 28 or i + list_size > len(data) or sig_size <= 16:
            break
        j = i + 28 + header_size
        while j + sig_size <= i + list_size:
            entry = data[j + 16:j + sig_size]   # (16 bytes: who added it)
            if kind == X509_TYPE:
                names.extend(certificate_subjects(entry) or ["?"])
            else:
                others += 1
            j += sig_size
        i += list_size
    return names, others


def _mokutil_names(out: str) -> list[str]:
    """'mokutil --list-enrolled': each 'Subject:' line (OpenSSL's 'O = Universal Blue, OU = ..., CN = ...') as
    'CN, OU, O', like _name."""
    names = []
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("Subject:"):
            continue
        parts = {"CN": [], "OU": [], "O": []}
        for key, value in re.findall(r"(?:^|[,/]|Subject:)\s*(CN|OU|O)\s*=\s*([^,/]+)", line):
            parts[key].append(value.strip())
        names.append(", ".join(parts["CN"] + parts["OU"] + parts["O"]))
    return [n for n in names if n]


def check_keys(sys_root: Path, secure_boot: Item) -> Item:
    if secure_boot.state != OK:
        return Item("keys", UNKNOWN, "no_secure_boot")
    data = None
    for path in (sys_root / "firmware" / "efi" / "mok-variables" / "MokListRT",
                 sys_root / "firmware" / "efi" / "efivars" / f"MokListRT-{SHIM_GUID}"):
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            continue
        except OSError:
            continue
        data = raw if "mok-variables" in str(path) else raw[4:]
        break
    if data is not None:
        names, others = signature_list_entries(data)
    else:
        code, out = RUN("mokutil", "--list-enrolled")
        if code != 0 and "is empty" in out.lower():
            names, others = [], 0
        elif code != 0 or not out.strip():
            return Item("keys", UNKNOWN, "unreadable")
        else:
            names, others = _mokutil_names(out), 0
    own = [n for n in names if not _TRUSTED.search(n)]
    if own or others:
        return Item("keys", WARN, "own", own + [t("{n} vingerafdruk(ken) van bestanden", "{n} file fingerprint(s)")
                                              .format(n=others)] * bool(others))
    return Item("keys", OK, "", names)


# ----------------------------------------------------------------------------------------------- the lot ---

def _run(*cmd: str, timeout: int = 10) -> tuple[int, str]:
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, check=False)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return 1, ""


RUN = _run   # tests put a fake mokutil here


PREVIEW = [Item("secure_boot", BAD, "off"), Item("tpm", OK), Item("iommu", OK, "", ["AMD-Vi"]),
           Item("kernel", OK, "fedora", ["Fedora Secure Boot Signer"]), Item("lockdown", WARN, "none"),
           Item("drivers", OK), Item("keys", UNKNOWN, "no_secure_boot")]


def check(sys_root: Path = Path("/sys"), proc_root: Path = Path("/proc"), modules: Path = Path("/usr/lib/modules"),
          release: str | None = None) -> list[Item]:
    """All the points (KEYS), in the order the page shows them."""
    if _c.VOORBEELD:
        return [Item(i.key, i.state, i.why, list(i.names)) for i in PREVIEW]
    sb, drivers = check_secure_boot(sys_root), check_drivers(proc_root)
    keys = check_keys(sys_root, sb)
    if sb.why in ("off", "setup_mode"):
        # Secure Boot refuses the Nvidia driver of this computer until it has the key of that driver: that comes first. With
        # Secure Boot off, the kernel never counts that key (load_uefi_certs), so the driver has no valid signature now.
        import bugos_drivers
        key = bugos_drivers.running_driver_key(sys_root)
        if key in ("add", "confirm"):
            sb.why = "key_" + key
        if key and drivers.state == BAD:
            drivers.why = "key_" + key
    return [sb, check_tpm(sys_root), check_iommu(sys_root), check_kernel(modules, release or os.uname().release),
            check_lockdown(sys_root), drivers, keys]


def verdict(items: list[Item]) -> str:
    """'ready' (all fine), 'not_ready' (something to do) or 'unsure' (could not read everything, or a warning)."""
    states = {i.state for i in items}
    if BAD in states:
        return "not_ready"
    return "ready" if states <= {OK} else "unsure"


# ------------------------------------------------------------------------------------------------- texts ---

def title(item: Item) -> str:
    return {
        "secure_boot": t("Beveiligd opstarten (Secure Boot)", "Secure Boot"),
        "tpm": t("TPM 2.0", "TPM 2.0"),
        "iommu": t("IOMMU (bescherming van het geheugen)", "IOMMU (memory protection)"),
        "lockdown": t("Kernel afgeschermd (lockdown)", "Kernel lockdown"),
        "kernel": t("Kernel ondertekend door Fedora", "Kernel signed by Fedora"),
        "drivers": t("Alleen ondertekende stuurprogramma's", "Only signed drivers"),
        "keys": t("Geen zelfgemaakte sleutels", "No home-made keys"),
    }.get(item.key, item.key)


def status_word(item: Item) -> str:
    return {OK: t("In orde", "OK"), BAD: t("Niet in orde", "Not OK"), WARN: t("Let op", "Check"),
            UNKNOWN: t("Onbekend", "Unknown")}[item.state]


def explanation(item: Item) -> str:
    """What we found and, when it is not right, what to do: in plain words."""
    names = ", ".join(dict.fromkeys(friendly(n) for n in item.names))
    k, w = item.key, item.why
    if item.state == UNKNOWN:
        if k == "keys" and w == "no_secure_boot":
            return t("Pas te controleren als Secure Boot aan staat.", "Can only be checked when Secure Boot is on.")
        if k == "lockdown" and w == "missing":
            return t("Deze kernel meldt niet of hij afgeschermd is.", "This kernel does not report its lockdown.")
        return t("BugOS kon dit niet lezen zonder beheerdersrechten. Het kan best in orde zijn.",
                 "BugOS could not read this without administrator rights. It may well be fine.")
    if k == "secure_boot":
        return {
            "": t("Staat aan.", "Is on."),
            "off": t("Zet Secure Boot aan in je BIOS/UEFI. BugOS start daarna gewoon: het is ondertekend door Fedora.",
                     "Turn on Secure Boot in your BIOS/UEFI. BugOS still starts afterwards: it is signed by Fedora."),
            "key_add": t("Voeg eerst de sleutel van het Nvidia-stuurprogramma toe.",
                         "Add the key of the Nvidia driver first."),
            "key_confirm": t("Start eerst opnieuw op, voor de sleutel van het Nvidia-stuurprogramma.",
                             "Restart first, to confirm the key of the Nvidia driver."),
            "setup_mode": t("Secure Boot staat in de instelmodus en controleert dan niets. Kies in je BIOS/UEFI "
                            "'standaardsleutels herstellen' (Restore Factory Keys).",
                            "Secure Boot is in setup mode, so it checks nothing. Choose 'Restore Factory Keys' in "
                            "your BIOS/UEFI."),
            "legacy": t("Je pc start in de oude BIOS-stand (Legacy of CSM). Secure Boot werkt alleen in de UEFI-stand.",
                        "Your PC starts in the old BIOS mode (Legacy or CSM). Secure Boot only works in UEFI mode."),
            "unsupported": t("De firmware van deze pc kent geen Secure Boot.",
                             "This PC's firmware has no Secure Boot."),
        }.get(w, "")
    if k == "tpm":
        return {
            "": t("Aanwezig.", "Present."),
            "none": t("Geen TPM gevonden. Zet hem aan in je BIOS/UEFI: bij AMD heet hij fTPM, bij Intel PTT.",
                      "No TPM found. Turn it on in your BIOS/UEFI: on AMD it is called fTPM, on Intel PTT."),
            "v1": t("Je pc heeft een oudere TPM 1.2. Kijk in je BIOS/UEFI of je fTPM (AMD) of PTT (Intel) kunt "
                    "kiezen: dat is TPM 2.0.",
                    "Your PC has an older TPM 1.2. See whether your BIOS/UEFI offers fTPM (AMD) or PTT (Intel): that "
                    "is TPM 2.0."),
        }.get(w, "")
    if k == "iommu":
        if item.state == OK:
            return t("Staat aan: {n}.", "Is on: {n}.").format(n=", ".join(item.names))
        return t("Geen IOMMU gevonden. Sommige anti-cheat vraagt erom, tegen valsspelen via hardware. Zet hem aan in "
                 "je BIOS/UEFI: bij AMD heet hij IOMMU of AMD-Vi (zet ook SVM aan), bij Intel VT-d.",
                 "No IOMMU found. Some anti-cheat asks for it, against cheating through hardware. Turn it on in your "
                 "BIOS/UEFI: on AMD it is called IOMMU or AMD-Vi (turn on SVM too), on Intel VT-d.")
    if k == "lockdown":
        if item.state == OK:
            return t("Staat aan ({n}): ook een beheerder kan de draaiende kernel niet aanpassen.",
                     "Is on ({n}): not even an administrator can change the running kernel.").format(n=w)
        return t("Staat uit. Dat gaat vanzelf aan als BugOS met Secure Boot start. Staat Secure Boot al aan, dan "
                 "is de kernel gestart met lockdown=none: vraag eerst hulp.",
                 "Is off. It turns on by itself when BugOS starts with Secure Boot. If Secure Boot is on already, "
                 "the kernel was started with lockdown=none: ask for help first.")
    if k == "kernel":
        if item.state == OK:
            return t("Ondertekend door: {n}.", "Signed by: {n}.").format(n=names)
        if w == "unsigned":
            return t("De kernel die nu draait is niet ondertekend. Start BugOS opnieuw op met zijn eigen kernel.",
                     "The running kernel is not signed. Restart BugOS with its own kernel.")
        return t("De kernel die nu draait is ondertekend door {n}, niet door Fedora. Start BugOS opnieuw op met zijn "
                 "eigen kernel.", "The running kernel is signed by {n}, not by Fedora. Restart BugOS with its own "
                 "kernel.").format(n=names)
    if k == "drivers":
        if item.state == OK:
            return t("Er draait geen stuurprogramma zonder geldige handtekening.",
                     "No driver without a valid signature is running.")
        if w == "key_add":
            return t("Het Nvidia-stuurprogramma heeft zijn sleutel nodig voordat Secure Boot aan gaat.",
                     "The Nvidia driver needs its key before Secure Boot goes on.")
        if w == "key_confirm":
            return t("De sleutel van het Nvidia-stuurprogramma wacht op opnieuw opstarten.",
                     "The key of the Nvidia driver waits for a restart.")
        if w == "key_there":
            return t("Zet Secure Boot aan. De sleutel van het Nvidia-stuurprogramma is er al.",
                     "Turn on Secure Boot. The key of the Nvidia driver is there already.")
        return t("Er draait een stuurprogramma zonder geldige handtekening. Anti-cheat weigert dan. Zet Secure Boot aan: "
                 "dat houdt zulke stuurprogramma's tegen.",
                 "A driver without a valid signature is running, so anti-cheat refuses. Turn on Secure Boot: it "
                 "blocks such drivers.")
    if k == "keys":
        if item.state == OK:
            return (t("Alleen sleutels van Fedora en Universal Blue: {n}.",
                      "Only keys from Fedora and Universal Blue: {n}.").format(n=names) if names
                    else t("Geen extra sleutels.", "No extra keys."))
        return t("Er staat een Secure Boot-sleutel die niet van Fedora of Universal Blue komt: {n}. Anti-cheat "
                 "vertrouwt deze pc dan misschien niet. Haal hem niet zomaar weg: vraag eerst hulp.",
                 "A Secure Boot key that does not come from Fedora or Universal Blue is enrolled: {n}. Anti-cheat "
                 "may not trust this PC. Do not just remove it: ask for help first.").format(n=names)
    return ""


def verdict_text(items: list[Item]) -> tuple[str, str]:
    """(headline, one line under it)."""
    v = verdict(items)
    todo = sum(1 for i in items if i.state == BAD)
    if v == "ready":
        return (t("Klaar voor anti-cheat", "Ready for anti-cheat"),
                t("Je pc voldoet aan wat anti-cheat op Linux vraagt, voor games die Linux toelaten.",
                  "Your PC meets what anti-cheat on Linux asks, for games that allow Linux."))
    if v == "not_ready":
        return (t("Nog niet klaar voor anti-cheat", "Not ready for anti-cheat yet"),
                t("Nog {n} ding te doen.", "{n} thing left to do.").format(n=todo) if todo == 1 else
                t("Nog {n} dingen te doen.", "{n} things left to do.").format(n=todo))
    if UNKNOWN in {i.state for i in items}:
        line = t("Niet alles kon gecontroleerd worden. Kijk hieronder.", "Not everything could be checked. See below.")
    else:
        line = t("Er is iets om naar te kijken. Kijk hieronder.", "Something may need a look. See below.")
    return t("Waarschijnlijk klaar voor anti-cheat", "Probably ready for anti-cheat"), line


def never_text() -> str:
    """Honest: some games block Linux on purpose, whatever this PC does."""
    return t("Sommige games werken nooit op Linux, ook als alles hierboven in orde is: de makers houden Linux bewust "
             "tegen, vaak met anti-cheat in de kernel van Windows. Bijvoorbeeld Valorant en League of Legends "
             "(Vanguard), Call of Duty, Battlefield 6, EA Sports FC, Apex Legends, Rainbow Six Siege, GTA Online, PUBG "
             "en Destiny 2. Kijk vóór je een game koopt op areweanticheatyet.com.",
             "Some games never work on Linux, even when everything above is OK: their makers block Linux on purpose, "
             "often with anti-cheat inside the Windows kernel. For example Valorant and League of Legends (Vanguard), "
             "Call of Duty, Battlefield 6, EA Sports FC, Apex Legends, Rainbow Six Siege, GTA Online, PUBG and "
             "Destiny 2. Before you buy a game, check it on areweanticheatyet.com.")
