# Security check
Date: 2026-12-21
Level: 4 (Thorough)
Verdict: PASS (after fixes; the first verdict at 9886c70 was FAIL)
Counts: 0 critical, 0 high, 0 medium, 0 low open; fixed: 2 high, 5 medium, 10 low

Project: BugOS at commit 9886c70 (branch ccr-868b04ff-9pisl5). A bootable Fedora Kinoite 44 image (Containerfile,
bootc) with its own shell (C++/QML), its own apps (Python/Qt, bash), polkit helpers, systemd units, a Store that
installs vendor packages, GitHub Actions that build and sign the image, and a static website. No server accounts,
no database, no payments.

## What was checked
- Level 4 (Thorough). Served: the website at http://localhost:8080 (`python3 -m http.server --directory website`,
  the built site at this commit; the real host uses Apache with website/.htaccess). The OS parts were read in the
  code and run offscreen with fakes in this container; nothing ran with real privilege.
- secretscan (28,958 files incl. two agent work copies; 18 medium hits, all false positives: test passwords, a
  "password" label, Microsoft's public key token in an app manifest). codecheck (1,143 files, 90 hits, all false
  positives: comments that mention exec()/eval(), QDialog.exec stand-ins in tests, a local test helper using
  `new Function`). flowcheck: no findings.
- deps (npm audit, e2e/package-lock.json): no findings. supply with the SBOM (the list of every package the project
  pins in a lockfile): no findings, 6 packages. trackers: Google Maps, only as a web app the user installs from the
  Store; BugOS itself loads no third-party service.
- semgrep 1.190 (p/default, 521 rules, 9,676 files): 64 hits. In shipped code none is a problem: subprocess with an
  argument list (no shell), `local IFS` in bash, 0700/0755 modes, sha1 for non-security ids, XML parsed by
  ElementTree on expat 2.9 (no external entities, entity-bomb protection). In the build: X017.
- probe.py on the website (30 requests): one medium, `/assets/` lists its files; that is Python's test server.
  Production has `Options -Indexes` in .htaccess, so it is no finding. Headers: read in website/.htaccess and the
  pages' Content-Security-Policy (hashes for every inline script, `default-src 'none'`, no unsafe-eval);
  nosniff, Referrer-Policy, X-Frame-Options DENY, Permissions-Policy, COOP. HSTS is left to the host (https is a
  switch in tools/website/site.json).
- Containers: packcheck.py flags "runs as root", no .env.example and no healthcheck: these do not apply to a bootable
  OS image (it is the root filesystem). .dockerignore keeps .git, forge-work and build output out.
- By reading the code (two reviews):
  - Everything that runs with more privilege than the signed-in user. Covered: polkit actions and rules, the pkexec
    helpers, systemd system units, udev, tmpfiles, the update chain (sigstore policy, signing in build.yml), file
    modes, isolation between accounts, and the Flatpak overrides BugOS sets.
  - Everything that reads untrusted input. Covered: downloaded apps, archive extraction, .deb/.rpm/AppImage
    installs, the Store's resolvers and writers, Wine and Java installers, Files' Windows paths, the file chooser and
    print portals, notification and tray D-Bus input, and the phone link.
- Framework checks: static site (CSP, no secrets in the build); containers. Skipped: Laravel, Django, Next.js,
  Stripe (not used).

## Coverage
| OWASP 2021 | result |
| --- | --- |
| A01 Broken access control | X002, X003, X004, X005, X010, X011, X012, X014, X015; authz.py does not apply: no accounts at all (accounts are local Linux users, checked in the code: homes 0700 through AccountsService, no shared writable paths trusted by root) |
| A02 Cryptographic failures | ok: secretscan.py, flowcheck.py; Store downloads https only (also after redirects), apt/rpm signatures checked against pinned keys; website HSTS is the host's setting |
| A03 Injection | X009; ok otherwise: codecheck.py, flowcheck.py, semgrep, probe.py (no reflected input); no shell=True or eval with input in helpers |
| A04 Insecure design | X001, X008, X013 |
| A05 Security misconfiguration | X016; probe.py (directory listing only on the test server), packcheck.py (does not apply to an OS image) |
| A06 Vulnerable and outdated components | ok: deps.py, supply.py (npm only: the Fedora packages in packages.txt are not pinned in a lockfile, they follow the signed base image) |
| A07 Identification and authentication failures | X014; ok otherwise: no home-made password storage (passwd in a pty, libcrypt SHA-512) |
| A08 Software and data integrity failures | X017; ok otherwise: signed image updates (sigstoreSigned policy), vendor packages checked by hash and signature |
| A09 Security logging and monitoring failures | ok: flowcheck.py (no secrets in logs); hidden settings and failures go to the journal. Whether anyone reads the journal is a question for the owner |
| A10 Server-side request forgery | does not apply: no server; outgoing calls go to fixed hosts from the catalogue |
| Privacy (AVG/GDPR) | ok: trackers.py; no telemetry; see the checklist below |
| Denial of service of the desktop (not in OWASP's list) | X006, X007 |

AVG/GDPR checklist (not legal advice): BugOS collects no personal data and sends nothing to its maker. The website
loads nothing from third parties (CSP `default-src 'none'`) and sets no cookies. Processors, DPAs, retention and a
breach plan do not apply to the OS; for the website host see "Not checked".

## Findings
### X001 [high] Opening a downloaded AppImage runs it before you choose anything
where: system_files/usr/bin/bugos-appimage:111-113, system_files/usr/lib/bugos/python/bugos_appimage.py:72, 111-121
why:   a website can send any program with the AppImage mark in it, under any name. Double-clicking it in Files or
       Downloads opens the BugOS AppImage window, which makes the file executable and runs it twice (to read its name
       and icon) while it is still asking "Install / Just open / Try in quarantine". The program has run as you
       before you pressed anything. Shown with a test program that wrote a file on each run.
fix:   never run the file to read its metadata: read the squashfs inside it (unsquashfs with the offset, or a small
       reader) or show the file name until you press Install; no chmod +x when the window opens
effort: M
fixed: 8166bcf (the name and icon are read from the squashfs with unsquashfs; the file is made executable only on Install or Just open)

### X002 [high] A Steam game can read your whole computer and leave the Steam sandbox
where: system_files/usr/bin/bugos-theme:233 (game_toegang: `flatpak override --user --filesystem=host-root:ro`)
why:   added on 2026-12-13 so Steam accepts a library on a second drive. It gives everything in the Steam sandbox (a
       game, a mod, a non-Steam game you add, Steam's web view) read access to all your files (~/.ssh, browser
       profiles) and to the sockets under /run, among them your own session bus. Through the session bus it can start
       programs outside the sandbox (systemd StartTransientUnit), so a malicious game gets your account; on an
       administrator account it can go on to root through X003.
fix:   take host-root back (`--nofilesystem=host-root`, marker games-2) and find another way for Steam's drive check
       (this is a choice for the owner: Steam's "Add drive" window needed it)
effort: M
fixed: bab09b1 (host-root taken back at the next sign-in, marker games-2; Steam keeps /run/media and /var/mnt. Valve fixed Add drive in the client in November 2026)

### X003 [medium] Administrators manage the system libvirt without a password, which equals root
where: system_files/usr/share/polkit-1/rules.d/50-bugos-libvirt.rules:5-10
why:   any program running as an administrator (a script, a downloaded app, an escaped game) can define a VM with the
       computer's own disk attached, boot it, and change /etc: root that survives a restart, without a prompt.
fix:   AUTH_ADMIN_KEEP instead of YES (the password once per 5 minutes when Windows starts), or qemu:///session
effort: S
fixed: 710c1f9 (auth_admin_keep; reads go through libvirt's read-only socket, changes in one virsh connection per action)

### X004 [medium] The Windows VM's screen is open to every program on the computer, without a password
where: system_files/usr/lib/bugos/python/bugos_windows_vm.py:780 (`--graphics spice`)
why:   libvirt's default is SPICE on 127.0.0.1 with no password. Another account, or any Flatpak with network access,
       connects and gets the VM's screen, keyboard and mouse, can boot it from its own USB stick, and reach the home
       folder that is shared into Windows.
fix:   `--graphics spice,listen=none` (virt-viewer still connects through libvirt), or a random password per VM
effort: S
fixed: fe794e4 (spice listen=none; an existing VM is switched at its next start; Show screen attaches through libvirt)

### X005 [medium] Every program of the signed-in user can write to the memory and motherboard SMBus
where: build_files/packages.txt:50-51 (openrgb-udev-rules), system_files/usr/lib/modules-load.d/bugos-ddc.conf,
       system_files/usr/lib/udev/rules.d/60-bugos-ddc.rules:5-6
why:   OpenRGB's udev rules give the user /dev/i2c-* (always there, i2c-dev loads at boot), also while Lighting is off.
       A program or a Flatpak with --device=all can write the memory modules' SPD chips: memory that no longer boots.
fix:   no uaccess on the SMBus buses (an override of 60-openrgb.rules); give OpenRGB the I2C access through a root
       step when Lighting is switched on; keep the GPU's DDC bus for brightness
effort: M
fixed: 9ba6060 (61-bugos-smbus.rules: non-GPU I2C buses and /dev/port root-only unless Lighting is on, which asks an administrator once)

### X006 [medium] An app can crash the shell, again after each restart, with a tray icon's size
where: shell/src/systeemvak.cpp:309, shell/src/dbusmenu.h:58-59
why:   width * height * 4 is computed in int: 32768 x 32768 overflows to 0, so a 16-byte picture passes the size check
       and the copy reads far past it. The tray item stays registered, so the shell crashes again when it comes back.
fix:   compute in qint64, cap the size (for example 1024), require pixels.size() == w * h * 4
effort: S
fixed: 516d6be (qint64, at most 1024 px a side, data must fit)

### X007 [medium] A notification or tray icon path to a pipe freezes the whole shell
where: shell/src/main.cpp:129 (Pictogram image provider), fed by shell/src/meldingen.cpp:148-150 and the tray's
       IconName; shell/src/systeemvak.cpp:293-296 (IconThemePath walked recursively)
why:   the icon is loaded on the GUI thread with QIcon(path) for any existing absolute path. An app (a Flatpak too:
       ~/.var/app/<id> is the same path on the host) gives a FIFO as its icon, or "/" as its icon theme path, and the
       taskbar, Start and notifications stop answering. Shown: QIcon(fifo) blocks.
fix:   accept only regular files under a size cap, load off the GUI thread (async image provider), look icons up in a
       fixed hicolor-style layout instead of a recursive walk
effort: M
fixed: af983a9 (only regular files up to 4 MB, opened non-blocking; no recursive walk of IconThemePath)

### X008 [low] A crafted archive can copy any file you can read into the folder it extracts
where: system_files/usr/lib/bugos/python/bugos_uitpakken.py:628-648
why:   a symlink target is checked before the links it goes through exist (a -> r1/r2/../../secret.txt, then r1 -> .,
       r2 -> .), and a hard link entry then copies through it with shutil.copy2. The extracted folder then holds a
       copy of, say, ~/.ssh/id_ed25519, which leaks when you share or upload that folder. Writing outside was blocked.
fix:   refuse symlink targets with ".." or an absolute path (or resolve them part by part against what was created);
       a hard link only to a regular file this extraction made
effort: S
fixed: 98e129f (no absolute or inner '..' targets, depth checked; hard links only to files this extraction wrote)

### X009 [low] A new line in a file name inside a downloaded app adds lines to its starter
where: system_files/usr/lib/bugos/python/bugos_download_apps.py:492-493, bugos_uitpakken.py:103 (veilige_naam)
why:   Exec, Path and Icon come from names in the archive and may hold a new line. After Install, the app's .desktop
       file can get, for example, `MimeType=x-scheme-handler/https`, so the app makes itself your web link handler.
fix:   refuse names with characters below 0x20 and 0x7f in veilige_naam; escape or refuse them in Exec, Path and Icon
effort: S
fixed: fe540e2 (control characters refused in names, Exec, Path and Icon)

### X010 [low] A sandboxed app can pre-fill a save path outside the folder shown
where: system_files/usr/lib/bugos/python/bugos_kiezer_portal.py:143, bugos_kiezer.py:812-816
why:   SaveFile passes the app's suggested name as is, and "~/.config/autostart/x.desktop" is expanded. A user who just
       presses Save gives the app write access to an autostart file. Read in the code, not run.
fix:   Path(current_name).name, as SaveFiles already does
effort: S
fixed: 2397474 (only the file name of the app's suggestion, never expanded)

### X011 [low] Print tokens are not tied to the app that made them
where: system_files/usr/libexec/bugos-portal:115-118, 261-271
why:   tokens count up from 0x40000001 and are not checked against the app; another sandboxed app can guess a pending
       token and print with the first app's settings without a dialog.
fix:   keep app_id with the token and check it on Print; random tokens
effort: S
fixed: f038119 (random tokens tied to the app that made them)

### X012 [low] The phone link opens a received file on anyone's "action clicked" signal
where: system_files/usr/libexec/bugos-phone-link-agent:217, 169
why:   no sender filter on ActionInvoked: any program on the session bus can make it open a file the phone sent.
fix:   sender_keyword, checked against the owner of org.freedesktop.Notifications
effort: S
fixed: 43eb0cd (only the owner of org.freedesktop.Notifications is listened to)

### X013 [low] The Store's archive writer checks symlink targets as text only
where: system_files/usr/lib/bugos/python/bugos_store_direct.py:1089-1100, 1362-1372
why:   normpath accepts jre/s -> "." followed by jre/esc -> "s/s/s/../../../..", which resolves outside. Low: the
       input is a vendor archive checked against a pinned sha256.
fix:   resolve each target against the tree written so far, or refuse ".."
effort: S
fixed: 181ca78 (targets checked against the real tree written so far)

### X014 [low] A second account can make the computer sign in to itself after every sign-out, until a restart
where: system_files/usr/share/polkit-1/actions/org.bugos.console.policy:25, system_files/usr/libexec/bugos-console-root:144-170
why:   the one-time automatic sign-in is cleared by the user's own unit; an account that masks that unit keeps it set,
       so nobody else reaches the sign-in screen until the next restart.
fix:   clear it as root when the session opens (the pam_exec hook in /etc/pam.d/sddm-autologin)
effort: S
fixed: eabc953 (cleared as root by pam_exec in sddm-autologin when the session opens)

### X015 [low] Two firewall actions work for any account without a password
where: system_files/usr/share/polkit-1/actions/org.bugos.firewall.policy:17,33, system_files/usr/libexec/bugos-firewall-root:57-72,224-251
why:   `listeners` shows every account's listening programs; `phone-link on|off` opens or closes ports 1714-1764 also
       for an administrator.
fix:   filter listeners to the caller's own processes and system services; auth_admin_keep for phone-link for
       accounts outside wheel
effort: S
fixed: 299248f (listeners: the caller's own and system services only; Phone Link's rule needs an administrator outside wheel)

### X016 [low] A root service writes into a folder of the sddm account and follows links there
where: system_files/usr/bin/bugos-inlogscherm:28,131
why:   hardening: were the sddm account ever taken over, a symlink there makes root empty any file.
fix:   keep the counter in /var/lib/bugos, or write with O_NOFOLLOW
effort: S
fixed: 2b5bb18 (a link or pipe is removed first; written with O_NOFOLLOW)

### X017 [low] GitHub's own actions are pinned by tag in the workflow that signs the image
where: .github/workflows/build.yml:51, 435, 449, 476 and the other workflows (actions/checkout@v4, upload-artifact@v4)
why:   a tag can be moved; the job that holds the signing key runs whatever the tag points to. Third-party actions
       are already pinned by commit.
fix:   pin actions/* by commit as well (with the version in a comment)
effort: S
fixed: d9c3c33 (every actions/* pinned by commit; tools/test_edges.py checks it)

## Not checked
- above level 4: the threat model per entry point, the access matrix of every action against every account kind,
  abuse and rate-limit cases, the git history scanned for secrets, the licence review.
- probe.py on the real host (Apache, .htaccess): the domain is not in forge-work/scope.json; the headers were read
  in the file only.
- authz.py: no accounts at all, the website has no sign-in (local Linux accounts were checked in the code).
- KIO running an executable .desktop file that came out of an archive (likely without a prompt); not run here.
- Which D-Bus signals Flatpak's proxy lets an app emit (decides how far X012 reaches).
- An ODF thumbnail with a huge Thumbnails/thumbnail.png (bugos_files_tegels.py:152 reads it with no size cap).
- Whether Qt's SVG reader follows external references in icons or thumbnails.
- The PAM stack of the built image: pam_time (Family sign-in hours) is appended after `account include
  password-auth`; with authselect's sssd profile pam_localuser may end the stack first. Check `authselect current`.
- Mounting the EFI partition without a password as an administrator (50-bugos-drives.rules) and editing grub.cfg.
- The base image's own polkit rules, Fedora 44's flatpak version, libvirt's real SPICE listen address: check on the
  machine (`virsh domdisplay`, `ss -ltn`).
- The first update after a fresh install trusts the registry over TLS until bugos-ondertekend switches to signed
  updates.
- Always a question: who can sign in on the website's host, whether backups are tested, whether the journal is read.
- Opt-outs: no file uses `forge:allow`.

## After the fixes (2026-12-21)
All 17 findings are fixed, each with a test that failed before its fix, one commit each (the `fixed:` lines).
To confirm on a real BugOS machine after the next update, because this container has no real root, libvirt,
SDDM, SMBus or Steam:
- `virsh -r -c qemu:///system dominfo bugos-windows` works without a password; Windows setup asks three times, Start,
  Stop and Remove once; `ss -ltn` shows no 59xx port; `virsh dumpxml bugos-windows` shows `<listen type='none'/>`.
- `ls -l /dev/i2c-*` and `getfacl`: the SMBus bus root-only with Lighting off; the GPU buses keep the user ACL
  (`ddcutil detect`); Lighting on asks once and memory RGB comes back. MSI boards that drive RGB through Super I/O
  (/dev/port) lose that RGB.
- `flatpak override --user --show com.valvesoftware.Steam` shows `!host-root`; the Steam library on the second
  drive still opens; Add drive accepts a new folder on the stable client.
- `grep bugos-console /etc/pam.d/sddm-autologin`; `ausearch -m avc -ts recent` shows no denial for it.
- A real AppImage (zstd squashfs) shows its name and icon before you choose, and nothing ran.

## Accepted risks
None.
