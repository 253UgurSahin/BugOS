#!/usr/bin/python3 -I
"""drm-reset - after a Console mode session: put display colour properties back to their defaults.

gamescope sets HDR and colour properties on the display (KMS) and resets them only when it exits cleanly; after an
HDR session on an RX 9070 XT the KDE desktop could look washed out (gamescope #2536). SteamOS runs a 'drm_janitor'
after its session for the same reason. This is BugOS's small version of it: 'bugos-console session' runs it after
gamescope has exited and before the session ends, when no compositor holds the screen (the first program that opens
the card then may change it). It only resets properties that are not at their default, and logs every change to the
journal (journalctl -t bugos-console). It never stops the session from ending: every error is logged and skipped.

Properties (value -> default):
  connector  HDR_OUTPUT_METADATA (blob -> 0), Colorspace (-> 0, Default)
  CRTC       CTM, GAMMA_LUT, DEGAMMA_LUT (blob -> 0), AMD_CRTC_REGAMMA_TF (-> 0, Default)
  plane      COLOR_PIPELINE (-> 0, Bypass); the AMD_PLANE_* colour properties of kernels with the AMD colour
             management patches (LUTs and CTM -> 0, transfer functions -> 0, HDR_MULT -> 1.0)

  drm-reset.py [--dry-run]     BUGOS_DRI: another /dev/dri (tests); BUGOS_CONSOLE_LOG: also log to this file (tests)
"""

from __future__ import annotations

import ctypes
import ctypes.util
import glob
import os
import sys

OBJECT_CRTC = 0xCCCCCCCC
OBJECT_CONNECTOR = 0xC0C0C0C0
OBJECT_PLANE = 0xEEEEEEEE
CAP_UNIVERSAL_PLANES = 2
CAP_ATOMIC = 3

HDR_MULT_ONE = 0x100000000  # S31.32 fixed point 1.0

# (object kind, property) -> default value
DEFAULTS = {
    ("connector", "HDR_OUTPUT_METADATA"): 0,
    ("connector", "Colorspace"): 0,
    ("crtc", "CTM"): 0,
    ("crtc", "GAMMA_LUT"): 0,
    ("crtc", "DEGAMMA_LUT"): 0,
    ("crtc", "AMD_CRTC_REGAMMA_TF"): 0,
    ("plane", "COLOR_PIPELINE"): 0,
    ("plane", "AMD_PLANE_DEGAMMA_LUT"): 0,
    ("plane", "AMD_PLANE_DEGAMMA_TF"): 0,
    ("plane", "AMD_PLANE_HDR_MULT"): HDR_MULT_ONE,
    ("plane", "AMD_PLANE_CTM"): 0,
    ("plane", "AMD_PLANE_SHAPER_LUT"): 0,
    ("plane", "AMD_PLANE_SHAPER_TF"): 0,
    ("plane", "AMD_PLANE_LUT3D"): 0,
    ("plane", "AMD_PLANE_BLEND_LUT"): 0,
    ("plane", "AMD_PLANE_BLEND_TF"): 0,
}


def log(text: str) -> None:
    """One line for the journal (journalctl -t bugos-console). Logging never stops anything."""
    try:
        import syslog

        syslog.openlog("bugos-console")
        syslog.syslog(syslog.LOG_INFO, text)
    except Exception:
        pass
    path = os.environ.get("BUGOS_CONSOLE_LOG")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            pass


def plan(objects: list[dict]) -> list[tuple]:
    """What to reset. objects: [{"kind": "connector"|"crtc"|"plane", "id": n, "props": {name: (prop_id, value)}}].
    Gives [(kind, object id, property name, property id, current value, default value)]: only non-default values."""
    out = []
    for obj in objects:
        for name, (prop_id, value) in sorted(obj["props"].items()):
            default = DEFAULTS.get((obj["kind"], name))
            if default is not None and value != default:
                out.append((obj["kind"], obj["id"], name, prop_id, value, default))
    return out


# --- libdrm (only what is needed; the structs are libdrm's xf86drmMode.h) -------------------------------------------

class _Res(ctypes.Structure):
    _fields_ = [("count_fbs", ctypes.c_int), ("fbs", ctypes.POINTER(ctypes.c_uint32)),
                ("count_crtcs", ctypes.c_int), ("crtcs", ctypes.POINTER(ctypes.c_uint32)),
                ("count_connectors", ctypes.c_int), ("connectors", ctypes.POINTER(ctypes.c_uint32)),
                ("count_encoders", ctypes.c_int), ("encoders", ctypes.POINTER(ctypes.c_uint32)),
                ("min_width", ctypes.c_uint32), ("max_width", ctypes.c_uint32),
                ("min_height", ctypes.c_uint32), ("max_height", ctypes.c_uint32)]


class _PlaneRes(ctypes.Structure):
    _fields_ = [("count_planes", ctypes.c_uint32), ("planes", ctypes.POINTER(ctypes.c_uint32))]


class _ObjProps(ctypes.Structure):
    _fields_ = [("count_props", ctypes.c_uint32), ("props", ctypes.POINTER(ctypes.c_uint32)),
                ("prop_values", ctypes.POINTER(ctypes.c_uint64))]


class _Prop(ctypes.Structure):
    _fields_ = [("prop_id", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("name", ctypes.c_char * 32),
                ("count_values", ctypes.c_int), ("values", ctypes.POINTER(ctypes.c_uint64)),
                ("count_enums", ctypes.c_int), ("enums", ctypes.c_void_p),
                ("count_blobs", ctypes.c_int), ("blob_ids", ctypes.POINTER(ctypes.c_uint32))]


def _libdrm():
    name = ctypes.util.find_library("drm") or "libdrm.so.2"
    lib = ctypes.CDLL(name, use_errno=True)
    lib.drmModeGetResources.restype = ctypes.POINTER(_Res)
    lib.drmModeGetPlaneResources.restype = ctypes.POINTER(_PlaneRes)
    lib.drmModeObjectGetProperties.restype = ctypes.POINTER(_ObjProps)
    lib.drmModeObjectGetProperties.argtypes = [ctypes.c_int, ctypes.c_uint32, ctypes.c_uint32]
    lib.drmModeGetProperty.restype = ctypes.POINTER(_Prop)
    lib.drmModeGetProperty.argtypes = [ctypes.c_int, ctypes.c_uint32]
    lib.drmModeObjectSetProperty.argtypes = [ctypes.c_int, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                                             ctypes.c_uint64]
    lib.drmSetClientCap.argtypes = [ctypes.c_int, ctypes.c_uint64, ctypes.c_uint64]
    return lib


def _objects(lib, fd: int) -> list[dict]:
    lib.drmSetClientCap(fd, CAP_UNIVERSAL_PLANES, 1)
    lib.drmSetClientCap(fd, CAP_ATOMIC, 1)
    found = []
    res = lib.drmModeGetResources(fd)
    if not res:
        return found
    ids = [("connector", OBJECT_CONNECTOR, res.contents.connectors[i]) for i in range(res.contents.count_connectors)]
    ids += [("crtc", OBJECT_CRTC, res.contents.crtcs[i]) for i in range(res.contents.count_crtcs)]
    lib.drmModeFreeResources(res)
    planes = lib.drmModeGetPlaneResources(fd)
    if planes:
        ids += [("plane", OBJECT_PLANE, planes.contents.planes[i]) for i in range(planes.contents.count_planes)]
        lib.drmModeFreePlaneResources(planes)
    for kind, otype, oid in ids:
        props = lib.drmModeObjectGetProperties(fd, oid, otype)
        if not props:
            continue
        named = {}
        for i in range(props.contents.count_props):
            prop = lib.drmModeGetProperty(fd, props.contents.props[i])
            if prop:
                named[prop.contents.name.decode(errors="replace")] = (prop.contents.prop_id,
                                                                      props.contents.prop_values[i])
                lib.drmModeFreeProperty(prop)
        lib.drmModeFreeObjectProperties(props)
        found.append({"kind": kind, "id": oid, "type": otype, "props": named})
    return found


def reset_card(path: str, dry_run: bool) -> int:
    """Reset one card. Gives the number of properties changed."""
    try:
        fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
    except OSError as e:
        log(f"cleanup: {path}: cannot open ({e.strerror})")
        return 0
    changed = 0
    try:
        lib = _libdrm()
        objects = _objects(lib, fd)
        types = {(o["kind"], o["id"]): o["type"] for o in objects}
        todo = plan(objects)
        if not todo:
            log(f"cleanup: {path}: display properties are at their defaults")
        for kind, oid, name, prop_id, value, default in todo:
            if dry_run:
                log(f"cleanup: {path}: would reset {kind} {oid} {name}: {value} -> {default}")
                continue
            rc = lib.drmModeObjectSetProperty(fd, oid, types[(kind, oid)], prop_id, default)
            if rc == 0:
                changed += 1
                log(f"cleanup: {path}: reset {kind} {oid} {name}: {value} -> {default}")
            else:
                err = ctypes.get_errno()
                log(f"cleanup: {path}: could not reset {kind} {oid} {name} ({os.strerror(err) if err else rc})")
    except (OSError, AttributeError, ValueError) as e:
        log(f"cleanup: {path}: display reset skipped ({e})")
    finally:
        os.close(fd)
    return changed


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    dri = os.environ.get("BUGOS_DRI", "/dev/dri")
    cards = sorted(glob.glob(os.path.join(dri, "card[0-9]*")))
    if not cards:
        log(f"cleanup: no display device in {dri}; nothing to reset")
        return 0
    for card in cards:
        reset_card(card, dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
