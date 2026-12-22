"""Sound outputs for the quick menu: the PipeWire sinks, which one is the default, and switching to another one.

Qt-free; bugos-start-data uses it, and Settings > Sound for the switching. The source is `pw-dump` (PipeWire's own
JSON of every object), because it has what `pactl` does not: the routes of a sound card with their port type and, for
HDMI and DisplayPort, the monitor's name from its ELD (`device.product.name`). Switching is `wpctl set-default <id>`.
WirePlumber then moves every stream that follows the default; a stream that was moved by hand earlier (pavucontrol,
Plasma's applet) keeps a `target.object` in the "default" metadata and would stay behind, so those targets are cleared
and the stream follows too (like the output list in Windows 11's quick settings).
"""

from __future__ import annotations

import json
import subprocess

# Port types (ACP "port.type") and form factors that tell what kind of output it is.
_HEADPHONE_PORTS = {"headphones", "headphone"}
_HEADSET_PORTS = {"headset", "handsfree", "hands-free"}
_SCREEN_PORTS = {"hdmi", "displayport", "dp"}
_GENERIC_ROUTES = {"analog output", "speakers", "digital output (s/pdif)", "line out", "headphones"}

ICONS = {
    "speakers": "audio-speakers",
    "headphones": "audio-headphones",
    "headset": "audio-headset",
    "screen": "video-display",
    "bluetooth": "audio-headset-bluetooth",
    "usb": "audio-card",
}


def _run(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=5, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_dump(text: str) -> list[dict]:
    """The objects of `pw-dump` (a JSON list); anything else is an empty list."""
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return []
    return [o for o in data if isinstance(o, dict)] if isinstance(data, list) else []


def _props(obj: dict) -> dict:
    info = obj.get("info")
    props = info.get("props") if isinstance(info, dict) else None
    if not isinstance(props, dict):
        props = obj.get("props") if isinstance(obj.get("props"), dict) else {}
    return props


def _params(obj: dict, name: str) -> list[dict]:
    info = obj.get("info")
    params = info.get("params") if isinstance(info, dict) else None
    found = params.get(name) if isinstance(params, dict) else None
    return [p for p in found if isinstance(p, dict)] if isinstance(found, list) else []


def _route_info(route: dict) -> dict:
    """The "info" of a route: pw-dump writes the SPA struct as [n, key, value, key, value, ...] (or an object)."""
    info = route.get("info")
    if isinstance(info, dict):
        return {str(k): str(v) for k, v in info.items()}
    if not isinstance(info, list):
        return {}
    items = info[1:] if info and isinstance(info[0], int) else info
    return {str(items[i]): str(items[i + 1]) for i in range(0, len(items) - 1, 2)}


def _metadata(objects: list[dict], name: str) -> list[dict]:
    for o in objects:
        if "Metadata" in str(o.get("type", "")) and _props(o).get("metadata.name") == name:
            entries = o.get("metadata")
            return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []
    return []


def _metadata_name(value) -> str:
    """'{"name": "alsa_output..."}' (a JSON string or an already parsed object) -> the node name."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return ""
    return str(value.get("name", "")) if isinstance(value, dict) else ""


def default_sink_name(objects: list[dict]) -> str:
    entries = {e.get("key"): e.get("value") for e in _metadata(objects, "default") if e.get("subject") == 0}
    return _metadata_name(entries.get("default.audio.sink")) or _metadata_name(entries.get("default.configured.audio.sink"))


def _active_route(device: dict | None, node_props: dict) -> dict | None:
    """The route (port) the sink plays on now: the device's active "Route" for the node's card profile device."""
    if device is None:
        return None
    wanted = node_props.get("card.profile.device")
    for route in _params(device, "Route"):
        if route.get("direction", "Output") != "Output":
            continue
        if wanted is None or str(route.get("device")) == str(wanted):
            return route
    return None


def _kind(props: dict, port_type: str) -> str:
    form = str(props.get("device.form-factor") or props.get("device.form_factor") or "").lower()
    bus = str(props.get("device.bus") or "").lower()
    api = str(props.get("device.api") or "").lower()
    name = str(props.get("node.name") or "").lower()
    if api == "bluez5" or bus == "bluetooth" or name.startswith("bluez_"):
        return "bluetooth"
    if port_type in _SCREEN_PORTS or form in ("tv", "monitor") or ".hdmi-" in name or "hdmi" in str(
            props.get("device.profile.name") or "").lower():
        return "screen"
    if port_type in _HEADSET_PORTS or form in ("headset", "hands-free", "handset"):
        return "headset"
    if port_type in _HEADPHONE_PORTS or form == "headphone":
        return "headphones"
    if bus == "usb":
        return "usb"
    return "speakers"


def _available(route: dict | None) -> bool:
    """Is something plugged in? An HDMI output without a screen is on almost every PC; choosing it means silence."""
    return route is None or str(route.get("available", "unknown")) != "no"


def read_outputs(objects: list[dict]) -> list[dict]:
    """Every real sound output: {"id", "node", "name", "detail", "kind", "icon", "default"}, the default one marked.

    Left out: the "Dummy Output" PipeWire makes when there is no sound card, and outputs with nothing plugged in
    (an HDMI port without a screen), unless that one is the default right now (like Settings > Sound, U496)."""
    devices = {o.get("id"): o for o in objects if "Device" in str(o.get("type", ""))}
    default = default_sink_name(objects)
    outputs: list[dict] = []
    for o in objects:
        if "Node" not in str(o.get("type", "")):
            continue
        props = _props(o)
        if props.get("media.class") != "Audio/Sink" or not isinstance(o.get("id"), int):
            continue
        node = str(props.get("node.name") or "")
        if node in ("auto_null", ""):
            continue
        device = devices.get(props.get("device.id"))
        all_props = dict(_props(device) if device else {}, **props)
        route = _active_route(device, props)
        if not _available(route) and node != default:
            continue
        info = _route_info(route) if route else {}
        port_type = info.get("port.type", "").lower()
        kind = _kind(all_props, port_type)
        card = str(all_props.get("device.description") or "")
        node_desc = str(props.get("node.description") or card or node)
        route_desc = str(route.get("description") or "") if route else ""
        monitor = info.get("device.product.name", "").strip()
        if kind == "screen" and monitor:
            name, detail = monitor, route_desc or card
        elif kind == "bluetooth":
            name, detail = node_desc, "Bluetooth"
        elif str(all_props.get("device.bus") or "").lower() == "usb" and card:
            name, detail = card, "USB"   # a USB headset or DAC by its own name ("Arctis 7")
        elif route_desc and card:
            # 'Speakers' / 'Headphones' with the sound card under it, like Windows ("Speakers (Realtek Audio)").
            name, detail = route_desc, card
        else:
            name, detail = node_desc, ""
        outputs.append({"id": o["id"], "node": node, "name": name, "detail": detail, "kind": kind,
                        "icon": ICONS[kind], "default": node == default})
    # Two outputs with the same name (two 'Speakers'): the full PipeWire description tells them apart.
    names = [x["name"] for x in outputs]
    for x in outputs:
        if names.count(x["name"]) > 1 and x["detail"]:
            x["name"] = f'{x["name"]} ({x["detail"]})'
    return outputs


def stream_targets(objects: list[dict]) -> list[int]:
    """Playback streams that were moved to a sink by hand: they have a target in the "default" metadata."""
    streams = {o.get("id") for o in objects
               if "Node" in str(o.get("type", "")) and _props(o).get("media.class") == "Stream/Output/Audio"}
    return sorted({e["subject"] for e in _metadata(objects, "default")
                   if e.get("key") in ("target.object", "target.node") and e.get("subject") in streams})


def outputs(run=_run) -> list[dict]:
    return read_outputs(parse_dump(run("pw-dump")))


def set_default_output(node: int | str, run=_run) -> bool:
    """Make this output (its id or its name) the default one and let every playing stream follow it. False when it is
    not an output."""
    objects = parse_dump(run("pw-dump"))
    node_id = next((o["id"] for o in read_outputs(objects) if node in (o["id"], o["node"])), None)
    if node_id is None:
        return False
    run("wpctl", "set-default", str(node_id))
    for stream in stream_targets(objects):
        run("pw-metadata", "-n", "default", "-d", str(stream), "target.object")
        run("pw-metadata", "-n", "default", "-d", str(stream), "target.node")
    return True
