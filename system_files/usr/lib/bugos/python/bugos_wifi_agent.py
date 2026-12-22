"""BugOS: verbind met één opgeslagen netwerk en geef zelf het wachtwoord (een 'secret agent' van NetworkManager).

Waarom niet 'nmcli --ask': nmcli vraagt bij school- en werkwifi eerst de gebruikersnaam en plakt de eerste regel van
stdin daar achter (het wachtwoord kwam zo in de gebruikersnaam, die onversleuteld door de lucht gaat). En als nmcli geen
antwoord heeft, vraagt NetworkManager het volgende 'agent': dat is KDE (plasma-nm), met zijn eigen wachtwoordvenster.

Dit hulpje registreert zich als agent op dezelfde D-Bus-verbinding die de verbinding start. NetworkManager vraagt dan
eerst ons. We geven het getypte wachtwoord één keer. Vraagt NetworkManager daarna weer, dan klopte het niet en zeggen we
'UserCanceled': dan stopt NetworkManager, zonder een tweede poging en zonder KDE-venster.

NetworkManager uses the password it has saved, without asking. So a typed one clears the saved one first (B330: the
right password after a typing error was never used). Does the question still say 'the last one was wrong' (REQUEST_NEW)
while the typed one was not given yet, then that is about the saved one.

    python3 -I bugos_wifi_agent.py <uuid> [<seconden>]      (het wachtwoord op stdin, precies zoals getypt; leeg = geen)
    python3 -I bugos_wifi_agent.py --ssid <name> [<seconds>]    (a home or open Wi-Fi network: the saved one, or a new one)
    python3 -I bugos_wifi_agent.py --hidden <name> [<seconds>]  (the same, for a network that does not send its name)

A new network is saved for everyone on this computer when this account may do that (an administrator), and else for this
account alone (connection.permissions): that needs nobody's password (org.freedesktop.NetworkManager.settings.modify.own).
In the same way an account that may not change the password of a network of everyone gets one of its own.

A hidden network is saved with 802-11-wireless.hidden: then NetworkManager searches for its name itself. 'nmcli device wifi
connect ... hidden yes' looks in the list as soon as the search has begun, and fails the first time (B327).

Op stdout één regel JSON (zie uitslag()); code 0 als het verbonden is. Alleen python3-dbus en GLib (zitten in de image).
Het wachtwoord komt nooit op de opdrachtregel, in de uitvoer of in een log.
"""

from __future__ import annotations

import json
import os
import pwd
import sys
import uuid as uuidlib

NM = "org.freedesktop.NetworkManager"
AGENT_IFACE = NM + ".SecretAgent"
AGENT_PAD = "/org/freedesktop/NetworkManager/SecretAgent"   # het pad waarop NetworkManager agents aanroept
AGENT_NAAM = "org.bugos.instellingen.wifi"

VRAAG_OPNIEUW = 0x2           # NM_SECRET_AGENT_GET_SECRETS_FLAG_REQUEST_NEW: het vorige wachtwoord werkte niet

# NMActiveConnectionState
ACTIEF, UIT = 2, 4

WIFI = 2                                          # NM_DEVICE_TYPE_WIFI
PRIVACY = 0x1                                     # NM_802_11_AP_FLAGS_PRIVACY
WITH_SECRET = 0x100 | 0x200 | 0x400 | 0x2000      # NM_802_11_AP_SEC_KEY_MGMT_PSK, _802_1X, _SAE, _EAP_SUITE_B_192
NO_ADAPTER, NOT_FOUND = 36, 53                    # NM_DEVICE_STATE_REASON_REMOVED, _SSID_NOT_FOUND
IN_WALLET = 0x1                                   # NM_SETTING_SECRET_FLAG_AGENT_OWNED: KDE keeps the password itself


def secret_name(group: str, settings: dict) -> str:
    """What the password is called in this part of a profile ('' = a part that we have no password for)."""
    if group == "802-1x":
        return "password"
    if group != "802-11-wireless-security":
        return ""
    return "wep-key0" if settings.get(group, {}).get("key-mgmt") == "none" else "psk"


def antwoord(instelling: str, geheim: str, wachtwoord: str, al_gegeven: bool) -> dict | None:
    """Wat geven we NetworkManager als hij om een geheim vraagt? Een dict met het geheim, of None = 'UserCanceled'
    (stop: niet nog eens proberen, en niet een ander agent laten vragen)."""
    if al_gegeven or not wachtwoord or not geheim:
        return None
    return {instelling: {geheim: wachtwoord}}


def uitslag(**kw) -> dict:
    """De regel die we op stdout zetten. gelukt; staat/reden: van de actieve verbinding (NMActiveConnectionState,
    ...StateReason); apparaat_reden: NMDeviceStateReason als het apparaat mislukte; gevraagd: zo vaak vroeg NM een
    geheim; opnieuw: the password was refused (the typed one, or without one the saved one); zonder: NM vroeg het, maar
    we hadden er geen; te_laat: onze eigen tijd was op (apparaat_staat: how far it was then, an NMDeviceState);
    fout/melding: een D-Bus-fout (naam en tekst) bij het starten."""
    u = {"gelukt": False, "staat": 0, "reden": 0, "apparaat_reden": 0, "apparaat_staat": 0, "gevraagd": 0,
         "opnieuw": False, "zonder": False, "te_laat": False, "fout": "", "melding": "", "bewaard": False}
    u.update(kw)
    return u


def security(flags: int, wpa: int, rsn: int) -> str:
    """What an access point asks for, from its flags: 'wpa', 'wep' or '' (nothing: open or Enhanced Open)."""
    if (wpa | rsn) & WITH_SECRET:
        return "wpa"
    return "wep" if flags & PRIVACY and not (wpa | rsn) else ""


def strongest(objects: dict, ssid: bytes) -> tuple[str, str, str]:
    """(device, access point, security()) of the strongest access point with this name, in NetworkManager's object tree
    (GetManagedObjects). Not in sight: the first Wi-Fi adapter, '' and ''. No Wi-Fi: '', '' and ''."""
    first, best = "", None
    for path, interfaces in objects.items():
        if int(interfaces.get(NM + ".Device", {}).get("DeviceType", 0)) != WIFI:
            continue
        first = first or str(path)
        for point in interfaces.get(NM + ".Device.Wireless", {}).get("AccessPoints", []):
            a = objects.get(point, {}).get(NM + ".AccessPoint")
            if a and bytes(a["Ssid"]) == ssid and (best is None or int(a["Strength"]) > best[0]):
                best = (int(a["Strength"]), str(path), str(point),
                        security(int(a["Flags"]), int(a["WpaFlags"]), int(a["RsnFlags"])))
    return best[1:] if best else (first, "", "")


def new_profile(ssid: bytes, password: str, kind: str, owner: str) -> dict:
    """The settings of a new network; NetworkManager fills in the rest (its name, the sort of security) from the access
    point. owner: the account it is saved for ('' = everyone on this computer)."""
    profile = {"connection": {"uuid": str(uuidlib.uuid4()), "type": "802-11-wireless"},
               "802-11-wireless": {"ssid": ssid}}
    if owner:
        profile["connection"]["permissions"] = ["user:" + owner + ":"]
    if kind == "wep":
        key = len(password) in (5, 10, 13, 26)   # a key; anything else is a pass phrase (NMWepKeyType 1 and 2)
        profile["802-11-wireless-security"] = {"key-mgmt": "none", "wep-key0": password, "wep-key-type": 1 if key else 2}
    elif kind:
        profile["802-11-wireless-security"] = {"psk": password}
    return profile


def own_copy(saved: dict, password: str, owner: str) -> dict:
    """A network of everyone, for one account alone and with another password."""
    copy = {group: dict(values) for group, values in saved.items()}
    copy["connection"] = {k: v for k, v in copy["connection"].items() if k not in ("timestamp", "read-only")}
    copy["connection"].update(uuid=str(uuidlib.uuid4()), permissions=["user:" + owner + ":"])
    copy["802-11-wireless"].pop("seen-bssids", None)
    group = "802-11-wireless-security"
    if group in copy:
        copy[group][secret_name(group, copy)] = password
    return copy


def for_dbus(dbus, profile: dict):
    """The settings of a profile with the types NetworkManager wants: it takes no part of one with a wrong type."""
    types = {bytes: dbus.ByteArray, int: dbus.UInt32}
    return dbus.Dictionary({group: dbus.Dictionary({k: types.get(type(v), lambda x: x)(v) for k, v in values.items()},
                                                   signature="sv") for group, values in profile.items()},
                           signature="sa{sv}")


def main(argv: list[str]) -> int:
    hidden = argv[1:2] == ["--hidden"]
    by_name = hidden or argv[1:2] == ["--ssid"]
    name, *rest = argv[2 if by_name else 1:] or [""]
    if not name or (name.startswith("-") and not by_name):
        print(json.dumps(uitslag(fout="gebruik")))
        return 2
    uuid = "" if by_name else name
    profile = None          # a new network that we make
    seconden = int(rest[0]) if rest and rest[0].isdigit() else 45
    wachtwoord = sys.stdin.read()   # precies zoals getypt: geen spaties of tabs eraf
    try:
        import dbus
        import dbus.mainloop.glib
        import dbus.service
        from gi.repository import GLib
    except ImportError:
        print(json.dumps(uitslag(fout="geen_dbus")))
        return 1

    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    lus = GLib.MainLoop()
    stand = uitslag()
    toestand = {"pad": None, "actief": None, "apparaten": set(), "gegeven": False, "klaar": False,
                "vroeg": {}, "mislukt": {}}   # signalen die binnenkwamen voordat we ons pad kenden

    class Geannuleerd(dbus.DBusException):
        _dbus_error_name = AGENT_IFACE + ".UserCanceled"

    class GeenGeheimen(dbus.DBusException):
        _dbus_error_name = AGENT_IFACE + ".NoSecrets"

    class Agent(dbus.service.Object):
        @dbus.service.method(AGENT_IFACE, in_signature="a{sa{sv}}osasu", out_signature="a{sa{sv}}")
        def GetSecrets(self, verbinding, pad, instelling, hints, vlaggen):  # noqa: N802, ARG002
            if str(verbinding.get("connection", {}).get("uuid", "")) != uuid:
                raise GeenGeheimen("Niet onze verbinding")   # iets anders: dan mag een ander agent het vragen
            stand["gevraagd"] += 1
            if int(vlaggen) & VRAAG_OPNIEUW and (toestand["gegeven"] or not wachtwoord):
                stand["opnieuw"] = True
            if not wachtwoord:
                stand["zonder"] = True
            geheim = antwoord(str(instelling), secret_name(str(instelling), verbinding), wachtwoord, toestand["gegeven"])
            if geheim is None:
                raise Geannuleerd("BugOS vraagt het zelf")
            toestand["gegeven"] = True
            return dbus.Dictionary({k: dbus.Dictionary(v, signature="sv") for k, v in geheim.items()},
                                   signature="sa{sv}")

        @dbus.service.method(AGENT_IFACE, in_signature="os", out_signature="")
        def CancelGetSecrets(self, pad, instelling):  # noqa: N802, ARG002
            pass

        @dbus.service.method(AGENT_IFACE, in_signature="a{sa{sv}}o", out_signature="")
        def SaveSecrets(self, verbinding, pad):  # noqa: N802, ARG002
            pass

        @dbus.service.method(AGENT_IFACE, in_signature="a{sa{sv}}o", out_signature="")
        def DeleteSecrets(self, verbinding, pad):  # noqa: N802, ARG002
            pass

    def klaar(**kw) -> None:
        if toestand["klaar"]:
            return
        toestand["klaar"] = True
        stand.update(kw)
        lus.quit()

    def eigenschap(pad: str, iface: str, naam: str):
        return bus.get_object(NM, pad).Get(iface, naam, dbus_interface="org.freedesktop.DBus.Properties")

    def known(ssid: bytes, kind: str) -> tuple[str, dict]:
        """(path, settings) of the saved profile for this network: this account's own one first, then the one used last.
        Not a hotspot of this computer, not one with a user name (school, work), and not an open one when the network
        has a password now (or the other way round). ('', {}): not saved."""
        best = ((), "", {})
        service = bus.get_object(NM, "/org/freedesktop/NetworkManager/Settings")
        for path in service.ListConnections(dbus_interface=NM + ".Settings"):
            try:
                saved = bus.get_object(NM, path).GetSettings(dbus_interface=NM + ".Settings.Connection", byte_arrays=True)
            except dbus.DBusException:
                continue   # just forgotten, or of somebody else
            wifi, locked = saved.get("802-11-wireless", {}), saved.get("802-11-wireless-security", {})
            if bytes(wifi.get("ssid", b"")) != ssid or wifi.get("mode") == "ap" or "802-1x" in saved \
                    or bool(locked and locked.get("key-mgmt") != "owe") != bool(kind):
                continue
            rank = (own(saved), int(saved["connection"].get("timestamp", 0)))
            if rank > best[0]:
                best = (rank, str(path), saved)
        return best[1:]

    def own(saved: dict) -> bool:
        return [str(x) for x in saved["connection"].get("permissions", [])] == ["user:" + me + ":"]

    def actief_veranderd(staat, reden, pad=None) -> None:
        if toestand["actief"] is None:
            toestand["vroeg"][str(pad)] = (int(staat), int(reden))
            return
        if str(pad) != toestand["actief"]:
            return
        stand["staat"], stand["reden"] = int(staat), int(reden)
        if int(staat) == ACTIEF:
            klaar(gelukt=True)
        elif int(staat) == UIT:
            klaar(gelukt=False)

    def apparaat_veranderd(nieuw, oud, reden, pad=None) -> None:  # noqa: ARG001
        if int(nieuw) != 120:   # 120 = NM_DEVICE_STATE_FAILED
            return
        toestand["mislukt"][str(pad)] = int(reden)
        if str(pad) in toestand["apparaten"]:
            stand["apparaat_reden"] = int(reden)

    def te_laat() -> bool:
        if toestand["actief"]:
            try:
                for a in toestand["apparaten"]:
                    stand["apparaat_staat"] = int(eigenschap(a, NM + ".Device", "State"))
                bus.get_object(NM, "/org/freedesktop/NetworkManager").DeactivateConnection(
                    toestand["actief"], dbus_interface=NM)
            except dbus.DBusException:
                pass
        klaar(te_laat=True)
        return False

    def gestart(actief) -> None:
        toestand["actief"] = str(actief)
        try:
            toestand["apparaten"] = {str(a) for a in eigenschap(str(actief), NM + ".Connection.Active", "Devices")}
            staat = int(eigenschap(str(actief), NM + ".Connection.Active", "State"))
        except dbus.DBusException:
            staat = 0
        for a in toestand["apparaten"]:
            if a in toestand["mislukt"]:
                stand["apparaat_reden"] = toestand["mislukt"][a]
        if str(actief) in toestand["vroeg"]:
            actief_veranderd(*toestand["vroeg"][str(actief)], pad=str(actief))
        if staat == ACTIEF:
            klaar(gelukt=True, staat=staat)
        elif staat == UIT:
            klaar(gelukt=False, staat=staat)

    def mislukt(e) -> None:
        klaar(fout=e.get_dbus_name() or "", melding=str(e.get_dbus_message() or ""))

    try:
        nm = bus.get_object(NM, "/org/freedesktop/NetworkManager")
        if by_name:
            ssid, me = name.encode("utf-8", "surrogateescape"), pwd.getpwuid(os.getuid()).pw_name
            objects = bus.get_object(NM, "/org/freedesktop").GetManagedObjects(
                dbus_interface="org.freedesktop.DBus.ObjectManager", byte_arrays=True)
            device, point, kind = strongest(objects, ssid)
            if not device or not (point or hidden):
                print(json.dumps(uitslag(apparaat_reden=NOT_FOUND if device else NO_ADAPTER)))
                return 1
            if not point:   # then what was typed says whether it has a password, or what is saved
                kind = "wpa" if wachtwoord or known(ssid, "wpa")[0] else ""
            path, saved = known(ssid, kind)
            if kind and not wachtwoord and not path:
                print(json.dumps(uitslag(zonder=True)))
                return 1
            everyone = str(nm.GetPermissions(dbus_interface=NM).get(NM + ".settings.modify.system", "")) == "yes"
            if not path:
                profile = new_profile(ssid, wachtwoord, kind, "" if everyone else me)
                if kind and not point:   # nothing for NetworkManager to look at; this is WPA2 and WPA3
                    profile["802-11-wireless-security"]["key-mgmt"] = "wpa-psk"
            elif wachtwoord and not everyone and not own(saved):
                profile = own_copy(saved, wachtwoord, me)
            if hidden and not (profile or saved)["802-11-wireless"].get("hidden"):
                (profile or saved)["802-11-wireless"]["hidden"] = True
                if not profile and (everyone or own(saved)):   # saved when it still sent its name
                    bus.get_object(NM, path).Update2(saved, dbus.UInt32(0x1), dbus.Dictionary({}, signature="sv"),
                                                     dbus_interface=NM + ".Settings.Connection")
            uuid = str((profile or saved)["connection"]["uuid"])
            toestand["gegeven"] = bool(profile and kind)   # it is in the profile: a question means that it was refused
        Agent(bus, AGENT_PAD)
        manager = bus.get_object(NM, "/org/freedesktop/NetworkManager/AgentManager")
        manager.RegisterWithCapabilities(AGENT_NAAM, dbus.UInt32(0), dbus_interface=NM + ".AgentManager")
        bus.add_signal_receiver(actief_veranderd, signal_name="StateChanged",
                                dbus_interface=NM + ".Connection.Active", bus_name=NM, path_keyword="pad")
        bus.add_signal_receiver(apparaat_veranderd, signal_name="StateChanged",
                                dbus_interface=NM + ".Device", bus_name=NM, path_keyword="pad")
        if profile:
            nm.AddAndActivateConnection(
                for_dbus(dbus, profile), dbus.ObjectPath(device), dbus.ObjectPath(point or "/"), dbus_interface=NM,
                reply_handler=lambda path, active: (toestand.update(pad=str(path)), gestart(active)),
                error_handler=mislukt)
        else:
            instellingen = bus.get_object(NM, "/org/freedesktop/NetworkManager/Settings")
            toestand["pad"] = str(instellingen.GetConnectionByUuid(uuid, dbus_interface=NM + ".Settings"))
            if wachtwoord:
                try:
                    bus.get_object(NM, toestand["pad"]).ClearSecrets(dbus_interface=NM + ".Settings.Connection")
                except dbus.DBusException:
                    pass   # then the saved one goes first, and NetworkManager asks for ours after it
            nm.ActivateConnection(
                dbus.ObjectPath(toestand["pad"]), dbus.ObjectPath("/"), dbus.ObjectPath("/"), dbus_interface=NM,
                reply_handler=gestart, error_handler=mislukt)
    except dbus.DBusException as e:
        print(json.dumps(uitslag(fout=e.get_dbus_name() or "", melding=str(e.get_dbus_message() or ""))))
        return 1
    GLib.timeout_add_seconds(max(5, seconden), te_laat)
    lus.run()
    if not stand["apparaat_reden"] and len(toestand["mislukt"]) == 1:   # het apparaat was al van de verbinding los
        stand["apparaat_reden"] = next(iter(toestand["mislukt"].values()))

    # Not kept: a new network whose password was refused (U498, U503), or a hidden one that is nowhere (a typing error).
    if profile and (stand["opnieuw"] or hidden and stand["apparaat_reden"] == NOT_FOUND):
        try:
            bus.get_object(NM, toestand["pad"]).Delete(dbus_interface=NM + ".Settings.Connection")
        except dbus.DBusException:
            pass

    # Gelukt met een nieuw wachtwoord: staat het nu ook echt in het profiel? NetworkManager bewaart wat een agent geeft
    # (password-flags 0); zo niet, dan zetten we het er zelf in (via D-Bus, niet via een opdrachtregel).
    if stand["gelukt"] and wachtwoord and toestand["gegeven"]:
        stand["bewaard"] = bewaar(bus, dbus, toestand["pad"], wachtwoord)
    try:
        manager.Unregister(dbus_interface=NM + ".AgentManager")
    except dbus.DBusException:
        pass
    print(json.dumps(stand))
    return 0 if stand["gelukt"] else 1


def bewaar(bus, dbus, pad: str, wachtwoord: str) -> bool:
    verbinding = bus.get_object(NM, pad)
    iface = NM + ".Settings.Connection"
    try:
        instellingen = verbinding.GetSettings(dbus_interface=iface)
        stuk = "802-1x" if "802-1x" in instellingen else "802-11-wireless-security"
        geheim = secret_name(stuk, instellingen)
        flags = {"wep-key0": "wep-key"}.get(geheim, geheim) + "-flags"
        if int(instellingen[stuk].get(flags, 0)) & IN_WALLET:   # made in the Plasma desktop: from now on it is ours
            instellingen[stuk][flags] = dbus.UInt32(0)
        else:
            try:
                geheimen = verbinding.GetSecrets(stuk, dbus_interface=iface)
                if str(geheimen.get(stuk, {}).get(geheim, "")) == wachtwoord:
                    return True
            except dbus.DBusException:
                pass
        instellingen[stuk][geheim] = wachtwoord
        verbinding.Update2(instellingen, dbus.UInt32(0x1), dbus.Dictionary({}, signature="sv"), dbus_interface=iface)
        return True
    except (dbus.DBusException, KeyError):
        return False


if __name__ == "__main__":
    sys.exit(main(sys.argv))
