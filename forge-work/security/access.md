# Access matrix: every door against every role

One row per door, one column per role. A cell says what should happen; the last column is the guard in the code (file and line). Where
the code does something else than it should, the cell says so and names the finding. BugOS has no server and no accounts of its own, so the
roles are the accounts of the computer.

- **Nobody**: someone at the keyboard who is not signed in (the sign-in screen, the lock screen).
- **Network**: another computer or a device on the same network.
- **Child**: a standard account with limits from Settings > Family.
- **Standard**: a standard account, signed in at the computer.
- **Admin's program**: any program that an administrator runs, like a game or a script: what it can do without a password.
- **Admin**: an administrator who types the password.
- **Sandbox**: an app in Flatpak's sandbox, with the permissions that it has on Flathub.

What a cell can say: **allow**; **own only** (only what belongs to the account that asks); **asks** (an administrator's password, every time);
**asks (5 min)** (the same, and polkit does not ask again for five minutes in that program); **deny**.

Read from the code at the commit that `forge-work/security.md` names. The columns Child, Standard and Admin's program of table 1 are
compared with the `.policy` files by a script; no row differs.

## 1. BugOS's own programs that run as root (pkexec)

Nobody, Network and Sandbox are **deny** in every row of this table: pkexec only answers a program in somebody's session, no row allows a
caller without one (`allow_any` is never `yes`), and Flatpak gives an app neither pkexec nor a way to ask polkit. A child has what a standard
account has.

| door | Nobody | Network | Child | Standard | Admin's program | Admin | Sandbox | guard |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Set up or remove Android (`bugos-android-root`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.android.policy:6` |
| Repair the apps that everyone shares (`bugos-troubleshoot-root repair-apps`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.apps.policy:8` |
| Switch to or from Console mode (signs you in once) (`bugos-console-root session`) | deny | deny | own only | own only | own only | own only | deny | `org.bugos.console.policy:20`, `system_files/usr/libexec/bugos-console-root:144` |
| Take that switch back (`bugos-console-root clear`) | deny | deny | own only | own only | own only | own only | deny | `org.bugos.console.policy:33`, `system_files/usr/libexec/bugos-console-root:210` |
| Start in Console mode (`bugos-console-root autostart`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.console.policy:46` |
| Have the Nvidia driver's key accepted at the next start (`bugos-nvidia-key`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.drivers.policy:9` |
| Make an empty drive yours (`bugos-drive-own`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.drives.policy:9`, `system_files/usr/libexec/bugos-drive-own:55` |
| Read the health of a drive (`bugos-disk-health`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.drives.policy:23` |
| Change the limits of a child (`bugos-family-root set-policy`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.family.policy:11` |
| Remove the limits of a child (`bugos-family-root remove-child`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.family.policy:24` |
| Change the web filter (`bugos-family-root set-dns`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.family.policy:37` |
| See which programs listen (`bugos-firewall-root listeners`) | deny | deny | own only | own only | own only | own only | deny | `org.bugos.firewall.policy:10`, `system_files/usr/libexec/bugos-firewall-root:85` |
| Open or close the ports of Phone Link (`bugos-firewall-root phone-link`) | deny | deny | asks (5 min) | asks (5 min) | allow | allow | deny | `org.bugos.firewall.policy:27`, `system_files/usr/share/polkit-1/rules.d/50-bugos-firewall.rules:7` |
| Close a port that was opened (`bugos-firewall-root remove-rule`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.firewall.policy:40` |
| Put the firewall back (`bugos-firewall-root restore-defaults`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.firewall.policy:53` |
| Tune the graphics card (`bugos-gpu-root apply`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.gpu.policy:9` |
| Undo the tuning (`bugos-gpu-root reset`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.gpu.policy:22` |
| Unlock advanced tuning (`bugos-gpu-root unlock`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.gpu.policy:35` |
| Lock it again (`bugos-gpu-root lock`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.gpu.policy:48` |
| Read what the graphics card can do (`bugos-gpu-root probe`) | deny | deny | allow | allow | allow | allow | deny | `org.bugos.gpu.policy:63` |
| Give the lighting service the memory's bus (`bugos-lighting-root smbus-on`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.lighting.policy:10` |
| Take that away again (`bugos-lighting-root smbus-off`) | deny | deny | allow | allow | allow | allow | deny | `org.bugos.lighting.policy:24` |
| Look of the sign-in screen, automatic sign-in (`bugos-login`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.login.policy:6` |
| Add, change or remove a printer (`lpadmin`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.printers.policy:15` |
| Search for printers (`lpinfo`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.printers.policy:27` |
| Empty a printer's queue (`bugos-troubleshoot-root printer-clear`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.printers.policy:39` |
| Start a printer again (`bugos-troubleshoot-root printer-resume`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.printers.policy:52` |
| Set the clock, the time zone (`bugos-tijd`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.tijd.policy:11` |
| Do not wait for the network at the start (`bugos-troubleshoot-root waitonline-off`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.troubleshoot.policy:8` |
| Read the system's log for a report (`bugos-troubleshoot-root journal`) | deny | deny | asks | asks | asks | allow | deny | `org.bugos.troubleshoot.policy:22` |
| Update, go back, choose how updates come (`bugos-updates`) | deny | deny | asks (5 min) | asks (5 min) | asks (5 min) | allow | deny | `org.bugos.updates.policy:6` |

What the helper does with its input after that is chapter 2 of `threats.md`. "Own only" in the first two rows of Console mode: the account
comes from polkit, never from the caller.

## 2. The computer and the accounts

| door | Nobody | Network | Child | Standard | Admin's program | Admin | Sandbox | guard |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sign in at the screen | password | deny | password, within the hours | password | - | password | - | `system_files/usr/share/sddm/themes/bugos/Main.qml:133`, `build_files/style.sh:604` |
| Sign in over the network | - | deny (no ssh, no remote desktop) | deny | deny | deny | allow, after switching ssh on and opening the port | deny | `build_files/build.sh:652` |
| Unlock the screen | password of that account | deny | password | password | deny | own password only | deny | `system_files/usr/share/plasma/shells/org.bugos.schil/contents/lockscreen/LockScreen.qml:99` |
| Sleep, restart, shut down | allow | deny | allow | allow | allow | allow | deny | `system_files/usr/share/sddm/themes/bugos/Main.qml:771`; logind (Fedora) |
| Files of another account | deny | deny | deny | deny | deny | allow (as root) | deny | home folders are 0700 (`HOME_MODE` in Fedora's `/etc/login.defs`) |
| Own files | - | deny | allow | allow | allow | allow | what the app was given, or you choose in the file window | `system_files/usr/lib/bugos/python/bugos_kiezer_portal.py:135` |
| Add an account, make someone an administrator | deny | deny | asks | asks | asks | allow | deny | AccountsService (`org.freedesktop.accounts.user-administration`) |
| Change your own password | deny | deny | own only, with the present one | own only, with the present one | asks | allow | deny | `system_files/usr/lib/bugos/python/bugos_config_account.py:458` |
| Read the screen time of a child | deny | deny | deny (a message says when it is almost up) | deny | allow (read) | allow | deny | `system_files/usr/lib/tmpfiles.d/bugos-family.conf:5` |
| The hours of a child, and signing out | - | - | deny | deny | deny | allow | deny | `system_files/usr/lib/systemd/system/bugos-family.service:13` (runs as root) |
| Open a USB stick | deny | deny | allow | allow | allow | allow | what the app was given | udisks (Fedora: the active session) |
| Open a drive inside the computer | deny | deny | asks | asks | allow | allow | deny | `system_files/usr/share/polkit-1/rules.d/50-bugos-drives.rules:11` |
| Open a partition that starts a computer | deny | deny | asks | asks | asks | allow | deny | `system_files/usr/share/polkit-1/rules.d/50-bugos-drives.rules:7` (X018: was allow for the admin's program) |
| The Windows virtual machine: is it running | deny | deny | allow | allow | allow | allow | deny | libvirt's read-only socket |
| The Windows virtual machine: start, stop, change, remove | deny | deny | asks | asks | asks | allow | deny | `system_files/usr/share/polkit-1/rules.d/50-bugos-libvirt.rules:10` |
| The game marker (stops updates during a game) | deny | deny | own only | own only | own only | own only | deny | `system_files/usr/bin/bugos-game-mode:270` |
| Read the system's log | deny | deny | asks | asks | allow (group wheel) | allow | deny | journald; for a report: `org.bugos.troubleshoot.journal` in table 1 |
| Write in `/usr` | deny | deny | deny | deny | deny | deny (read-only; an update replaces it) | deny | ostree |
| Start another system, change the start-up line | allow | deny | allow | allow | allow | allow | deny | nothing found: Fedora's default, as on every PC without a firmware password; see 1.8 in `threats.md` |

## 3. What Fedora lets an account do without a password

BugOS leaves these rules of the base system as they are; they decide what "Admin's program" can do. An app in the sandbox reaches none of them.

| door | Child and Standard | Admin's program | Admin | guard |
| --- | --- | --- | --- | --- |
| Get and install an update of the system | allow | allow | allow | `org.projectatomic.rpmostree1.rules` |
| Add or remove a system package, go back a version | asks | allow | allow | `org.projectatomic.rpmostree1.rules` (a package comes from Fedora's signed repositories, and only counts after a restart) |
| Apps for everyone (Flatpak) | asks | allow | allow | `org.freedesktop.Flatpak.rules` |
| Apps for yourself | allow; for a child what the parental controls allow | allow | allow | Flatpak, malcontent |
| Change the firewall | asks | allow | allow | `org.fedoraproject.FirewallD1.rules` |
| Networks for everyone | asks | allow | allow | `org.freedesktop.NetworkManager.rules` |
| Networks for yourself | own only | own only | allow | NetworkManager (`settings.modify.own`); `system_files/usr/lib/bugos/python/bugos_wifi_agent.py:304` |
| Allow a Thunderbolt device | asks | allow | allow | `org.freedesktop.bolt.rules` |
| Firmware updates | asks | allow | allow | `org.freedesktop.fwupd.rules` |
| Printers | asks (table 1) | allow | allow | CUPS: `SystemGroup sys root wheel` |

An administrator's program can therefore open the firewall or add a package without a question. That is so on every Fedora desktop, and it is
why games and downloaded programs are better run by a standard account, or as a Flatpak. Listed as an open point in `security.md`.

## 4. Doors inside a session (D-Bus, files that one program leaves for another)

Only programs of the same account reach these. **Sandbox** is what counts here.

| door | another account | same account | Sandbox | guard |
| --- | --- | --- | --- | --- |
| Show a notification | deny | allow | allow through the portal, with its own name; it cannot press a button of another one | `shell/src/meldingen.cpp:170`, `system_files/usr/libexec/bugos-phone-link-agent:178` |
| Icon near the clock | deny | allow | allow | `shell/src/systeemvak.cpp:131` |
| Ask you for a file | deny | allow | allow: it gets the file that you choose | `system_files/usr/lib/bugos/python/bugos_kiezer_portal.py:655` |
| Print | deny | allow | allow, after your click | `system_files/usr/libexec/bugos-portal:332` |
| Record or see the screen | deny | asks you which screen or window | asks you which screen or window | KDE's portal; BugOS's recorder uses it too: `system_files/usr/libexec/bugos-captures:1230` |
| Show a file in Files | deny | allow | deny, unless its manifest names it; then only an address of this computer | `system_files/usr/lib/bugos/python/bugos_files_dbus.py:87` |
| Start a game of BugOS from Steam | deny | allow | Steam only: a number that BugOS gave out | `system_files/usr/lib/bugos/python/bugos_steam_shortcuts.py:1141` |
| Open a link | deny | allow | allow through the portal | `system_files/usr/bin/bugos-store:6208` for links to the Store |
| Read what you type in another window | deny | deny (Wayland) | deny | KWin; programs for the older X11 can see each other's keys, as on every Wayland desktop |

## 5. The network

| door | Network, in the standard zone (every new network) | Network, in the zone Public | guard |
| --- | --- | --- | --- |
| Any port that is not in this table | deny | deny | `build_files/build.sh:652` |
| Steam: games on your own network | allow (UDP 27031-27036, TCP 27036, 27037, 27040) | deny | `system_files/usr/lib/firewalld/services/bugos-steam.xml` |
| Phone Link and Nearby sharing, when switched on | allow to ask; pairing needs your yes | deny | `system_files/usr/lib/bugos/python/bugos_phone_link.py:501` |
| Phone Link, when switched off | deny | deny | `system_files/usr/lib/systemd/user/bugos-phone-link.service:7` |

Settings has no choice between a home and a public network; KDE's network page does (4.2 in `threats.md`).

## 6. The website and what is published

| door | visitor | someone with write access on GitHub | owner of the web host | guard |
| --- | --- | --- | --- | --- |
| Read the pages, download BugOS | allow | allow | allow | public on purpose |
| List folders, read hidden files | deny | deny | allow | `tools/website/htaccess:6` |
| Change the website or the download | deny | allow, by starting a workflow by hand | allow | `.github/workflows/website-host.yml:15`, `.github/workflows/iso.yml:22` |
| Publish an update | deny | allow, by starting a workflow by hand on `main` | deny | `.github/workflows/build.yml:619` |
| Start a workflow from a pull request | deny | deny | deny | `.github/workflows/build.yml:24` |

## What was tried, and what was only read

- The programs of table 1 were started with 1400 made-up lists of arguments (paths, options, quotes, newlines, other accounts): none was carried out.
- The drive rules ran in a real BugOS (a virtual machine) with the real udisks and polkit: a start-up partition asks, a data partition opens.
- The other rows were read in the code and in the configuration of the published image. `authz.py` does not apply: there are no web accounts.
