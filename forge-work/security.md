# Security check
Date: 2026-12-23
Level: 5 (Exhaustive)
Verdict: FAIL
Counts: 0 critical, 1 high, 3 medium, 1 low open; fixed in this round: 4 medium, 3 low

Project: BugOS at commit 4232e4b (branch ccr-868b04ff-9pisl5). A bootable Fedora Kinoite 44 image (Containerfile, bootc) with its own
shell (C++/QML), its own apps (Python/Qt, bash), polkit helpers, systemd units, a Store that installs programs of other makers, GitHub
Actions that build and sign the image, and a static website. No server accounts, no database, no payments.

Later, 30 December 2026: X021 is repaired for BugOS for Nvidia too, on branch ccr-868b04ff-9pisl5 only (6095994a). The verdict stays FAIL until
that version was tried on a real computer with an Nvidia card and is on `main`; `latest` still has the old kernel and driver.

The verdict is FAIL for one reason: BugOS for Nvidia stays on the kernel and the driver of 7 November (X021). BugOS itself gets all updates
of Fedora with every build now. What to do about the Nvidia version is a choice for the owner. X001 to X017 are from the round before
(level 4, all fixed); that report is `forge-work/security-2026-12-21.md`.

## What was checked
- Level 5 (Exhaustive). Served: the website at http://localhost:8080 (`python3 -m http.server --directory website`, built at this commit;
  the real host uses Apache with website/.htaccess). BugOS itself ran as the published image and as a complete trial build in containers,
  and as a virtual machine with the real systemd, udisks, polkit, KWin and rpm-ostree. At the owner's
  request the project's own workflow also built trial images of this branch: it puts them in the registry under the name of the branch
  only, never as `latest`, so no computer takes one as its update.
- The threat model of every way in, 42 of them: `forge-work/security/threats.md`. Every door against every role: `forge-work/security/access.md`.
  Both name the line of code that guards it.
- By reading the code, in sixteen areas that each had a reviewer of its own: every program that runs with more rights than the person at the keyboard, and
  everything that reads something from outside. All programs that run as root were started with 1400 hostile lists of arguments: none did
  what it should not.
- By trying it: hostile archives, PDFs, pictures, playlists, notifications, tray icons, file names and clipboard texts; the real
  xdg-dbus-proxy of Flatpak; the real udisks and polkit in the virtual machine; podman, skopeo, ostree and cosign against a registry of
  its own with right, wrong and missing signatures.
- The lock screen in the virtual machine, with every full-screen part of the desktop open: the overview of windows stayed on top of it, with what was in
  the windows (B750). Repaired; no computer ever had it, because the overview did not open at all before this round (B748).
- Secrets: secretscan over the project (9794 files, nothing high, 6 medium) and over the whole git history, all 1840 commits: nothing of a high rating; the medium
  hits are test passwords, an error word and Microsoft's public key token in an app manifest.
- codecheck, flowcheck, deps (npm audit), supply with the SBOM (the list of every package the project pins), trackers: no findings.
  probe.py on the website: only the folder list of Python's test server, which the real host switches off (`Options -Indexes`).
- Fedora's own list of security updates against the packages in the image (X021), and the licences of all 2319 packages (Licences, below).
- Framework checks: static site, containers. Skipped: Laravel, Django, Next.js, Stripe (not used).

## Coverage
| OWASP 2021 | result |
| --- | --- |
| A01 Broken access control | X018 (fixed); ok otherwise: access.md, every door against six roles; authz.py does not apply: no accounts at all (accounts are those of the computer, checked in the code and in the virtual machine) |
| A02 Cryptographic failures | X020, X022 (fixed); ok otherwise: secretscan.py over the files and the whole history, flowcheck.py; the Store takes https only, also after a redirect; HSTS is a setting of the web host |
| A03 Injection | ok: codecheck.py, flowcheck.py, probe.py; bugs in the Terminal B433, B449 (fixed); no shell with input in a program that runs as root |
| A04 Insecure design | X019 (open), X027 (fixed); the threat model, with per entry point what somebody could repeat and what limits it |
| A05 Security misconfiguration | ok: probe.py, the services and ports of the image (access.md, chapters 3 and 5); packcheck.py does not apply to an operating system |
| A06 Vulnerable and outdated components | X021 (open for Nvidia), X025, X028 (open, licences), X026 (fixed); deps.py and supply.py: no findings |
| A07 Identification and authentication failures | X022 (fixed); bugs B140, B156, B159, B161, B164, B165 (fixed); a wrong password costs two seconds each time; no lock-out after many (a choice: somebody else could lock you out) |
| A08 Software and data integrity failures | X023, X024 (fixed), B171 (fixed); updates only with a right signature; the Store checks hash or signature of every download |
| A09 Security logging and monitoring failures | ok: flowcheck.py, and per entry point in the threat model what it leaves in the journal. Whether anyone reads the journal is a question for the owner |
| A10 Server-side request forgery | does not apply: no server; what BugOS fetches itself is named in the threat model (Store, updates, covers, cloud) |
| Privacy (AVG/GDPR) | ok: trackers.py; nothing about you goes to the maker of BugOS; see the checklist |
| Denial of service of the desktop (not in OWASP's list) | X029 (open); bugs B339, B355, B465, B564, B578, B637, B638, B694 (fixed) |

AVG/GDPR checklist (not legal advice):
- No tracker and no cookie on the website: its pages may load nothing from another place (Content-Security-Policy `default-src 'none'`).
- BugOS collects nothing and sends nothing to its maker. What goes to others is what you switch on yourself: cloud backup, the Store, song covers.
- Removing a person removes the files, the fingerprints and the automatic sign-in of that person (B140, B151).
- Passwords are kept by Linux itself, with yescrypt (X022). Passwords of Wi-Fi and cloud stay in NetworkManager and in rclone's file of that person.
- Processors, retention periods and a plan for a data leak do not apply to an operating system that sends nothing home. For the website, the log of
  the web host is the only personal data: see "Not checked".

## Findings
### X021 [high] Security updates of Fedora did not reach BugOS; for Nvidia the kernel and the driver still stay behind
where: `.github/workflows/build.yml:496`, `build_files/updates.sh:13`
why:   BugOS took its base image as it was, and the makers of that image build it less and less: the one for Nvidia was last made on 7 November 2026 and
       is stopped for good (their announcement of that day). The BugOS of 21 December missed 22 security updates, 11 of them rated important; the Nvidia
       base missed more than two hundred. Every build brings Fedora's updates in now. But in BugOS for Nvidia the kernel (7.2.15) and the driver (620.70.06)
       have to stay: the driver is built and signed for that one kernel. Since then Fedora published two security updates of the kernel (7.3.3 on 10
       November, 7.3.10 on 21 December), and there will be more.
fix:   another base for the Nvidia version: kinoite-main with Universal Blue's signed Nvidia modules, or a newer Fedora, or Fedora's own Kinoite (docs/PLAN.md).
       This is a choice for the owner, because it also decides which graphics cards keep working
effort: L
note:  the first version of this repair undid what the base image had changed in the settings of SELinux, and the sign-in screen could not have written in a new
       home folder (B743). The virtual machine showed it before anything was published. It is repaired, and the build stops when it ever comes back.
story: Somebody with BugOS for Nvidia starts a game that a stranger put on a forum. The game has no more rights than they have. A hole in the kernel that
       Fedora closed weeks ago is still open here; the game uses it to become the administrator of the computer, reads the files of everybody who uses it, and
       stays after a restart. Nothing on the screen shows that this BugOS is behind. That there is a ready-made attack for one of these two holes is a guess; that the
       holes are known and still open is not. With another base the kernel comes along with every weekly build, as it does in BugOS itself since this round.
fixed: ae02330 for BugOS itself; 6095994a for BugOS for Nvidia, on the branch only. The base is now kinoite-main with Universal Blue's signed Nvidia modules
       and the kernel they are made for (7.3.11, driver 620.85.02). The complete build of 30 December passed (run 52738144748), with its checks of the
       driver, the key and the start-up files. Still to do: a real computer with an Nvidia card and Secure Boot (docs/TESTING.md), then `main`

### X018 [medium] A program could write on the start-up partition of another drive
where: `system_files/usr/share/polkit-1/rules.d/50-bugos-drives.rules:3`
why:   BugOS opens drives inside the computer without a password for an administrator, as Windows does. That also counted for the small partition that starts Windows
       from a second drive. Who writes there decides what runs at the next start, before the operating system.
fix:   an administrator's password for partitions that start a computer
effort: S
story: Somebody has Windows on a second drive and starts a downloaded program in BugOS. The program asks for the start-up partition of the Windows drive, gets it without
       a question, and puts its own file in the place of the one that starts Windows. From then on it runs before Windows and before any virus scanner. The writing was
       tried in a virtual machine and worked; with Secure Boot on, the computer would refuse a file without a right signature. Now the password window comes up, for something
       that nobody asked for, and without the password the partition stays closed.
fixed: 6160b8c (tried in the virtual machine with the real udisks and polkit)

### X019 [medium] A program from the internet starts at a double-click, without a question
where: `system_files/usr/bin/bugos-exe:1118`, `system_files/usr/bin/bugos-jar:57`
why:   Windows and macOS ask once when a program comes from the internet. BugOS starts an .exe and a .jar at once; a package, an AppImage and an installer do ask. The program can
       read and send away everything that you can read. "Open in quarantine" is there, but only for who knows it.
fix:   one question the first time that a file from outside is opened: Open, Open in quarantine, Cancel. This is a choice for the owner: it is one more click for
       every downloaded game
effort: M
story: Somebody looks for a free tool and finds a page that offers "Setup.exe". On Windows a blue window would say that nobody knows this program. BugOS starts it. It
       looks installed for a moment and closes; meanwhile it has read the browser's profile and the documents folder and sent them away. What stops it now is only that the
       name can no longer pretend to be a document (B128), that such a program gets no administrator rights without the password, and quarantine for who chooses it.
fixed: open, for the owner

### X020 [medium] An upload over sftp gave the password to whatever server answered
where: .github/workflows/iso.yml and website-host.yml, the step that uploads
why:   with FTP_PROTOCOL set to sftp both uploads accepted any server. The computer that GitHub builds on starts without a list of known servers, so it could not see the difference.
       The default, ftps, checks the certificate and was fine.
fix:   only the server with the key in the variable SFTP_HOST_KEY; without it the run stops and says so (docs/WEBSITE.md)
effort: S
story: The owner changes the upload to sftp because the web host asks for it. Somebody who sits between GitHub and the web host, or who took over the name of the server, answers in its
       place. The upload signs in there with the real password. With that password they put another BugOS on the download page, with something extra in it. Whether FTP_PROTOCOL
       is set to sftp now could not be seen from here. With the fix another server gets nothing.
fixed: edf733b (tried with the real lftp and OpenSSH)

### X023 [medium] The build took any image that the registry sent
where: `.github/containers/policy.json`, the step "Accept only signed images" in build.yml and iso.yml
why:   Universal Blue signs the base image and BugOS signs itself, but nothing looked at it while building. Whatever stood under the name of the base image went into BugOS, and got BugOS's own signature.
fix:   podman and skopeo check the signature while they fetch; every other place is refused
effort: M
story: Somebody gets hold of the account that Universal Blue publishes with, and puts an image with a back door under the usual name. On Monday night BugOS builds itself again, takes that image, signs the
       result with its own good key, and every computer with BugOS installs it as an ordinary update. They need the account but not the signing key: that is what the fix asks for now. Without the right signature the build stops.
fixed: 2a0d464 (tried with the versions of GitHub's build computer on a registry of its own; and the real base image passes)

### X024 [medium] A lost or leaked signing key would have shut out every computer for good
where: `build_files/system.sh:156`, docs/ONDERTEKENEN.md
why:   a computer only accepts the key that is in the BugOS it has. With that key lost, or in the hands of somebody else, there was no way to another one: an update with a new key is refused, and so is every
       update after it, also the one that would repair it.
fix:   BugOS can know a spare key; the build refuses to publish with a key that computers do not have
effort: M
story: The key stands in one place: the secrets of the GitHub project. Somebody who gets into that account copies it. The owner notices and makes a new key, but every computer refuses updates that are signed with it, while
       updates of the thief are accepted. Everybody has to repair that by hand on every computer, or install BugOS again. With a spare key the next update switches over. **This only works when the owner makes that spare key and keeps
       it away from GitHub (docs/ONDERTEKENEN.md, "Another key"); until then the old situation holds.**
fixed: 7785b77 (the way to a second key; making it is for the owner)

### X025 [medium] The video library in the image says itself that it may not be passed on
where: the package ffmpeg 8.1.4 of negativo17, in the base image (`.github/workflows/build.yml:493`)
why:   it is built with parts under the GPL and with a part that does not go together with it (`--enable-gpl --enable-nonfree --enable-libfdk-aac`). `ffmpeg -L` says: "This version of ffmpeg has nonfree parts compiled in.
       Therefore it is not legally redistributable." BugOS passes it on, in the image and on the ISO. Not legal advice; the base image of Universal Blue does the same.
fix:   take ffmpeg from Fedora (`ffmpeg-free`) or from RPM Fusion, and see which films stop playing or which recordings can no longer be made; or ask somebody who knows this law. A choice for the owner
effort: M
story: Nobody breaks in here. Somebody who owns a part of that library, or who is annoyed with BugOS, writes to GitHub or to the web host that the download breaks a licence. The image is taken offline, and with it the
       updates of every computer. How likely that is, is a guess: many projects do the same.
fixed: open, for the owner

### X029 [medium] An app that you installed can still make the window manager stand still with its icon
where: KWin 6.8.4 and Qt's reader for drawings, in the base image; the lists of windows that BugOS draws inside KWin: `system_files/usr/share/kwin/tabbox/bugos/contents/ui/Kaart.qml:76`, `system_files/usr/share/kwin/effects/bugos_overview/contents/ui/main.qml:308`
why:   the shell and BugOS's own programs read the icon of an app with a limit now (B694). KWin reads it with KDE's own code, without a limit. How it is done is not
       in this public report, because KDE does not know it yet; the owner has the details.
fix:   report it to KDE and Qt, where the real repair belongs. Until then BugOS can look at the icon of an app when the Store installs or updates it, and put an ordinary one in its place when it is too much work
effort: M
story: Somebody puts a game with such an icon in an app source of their own. You add the source and install the game. It has no permission at all, and it cannot read your files or leave its box. But when you use it, the
       screen can stand still, and only the power button helps. Flathub looks at every app before it is offered, so it needs a source from outside, or an app that turns bad later.
fixed: open: the part in BugOS itself is done (B694)

### X022 [low] A password that you set in Settings was easier to guess than one set with passwd
where: `system_files/usr/lib/bugos/python/bugos_config_account.py:423`
why:   Settings made the stored form of the password itself, in an older way that takes 2 thousandths of a second per guess. Fedora's own way takes 85, and needs memory for each guess, which makes graphics cards much slower at it.
fix:   the way that the system prefers itself
effort: S
story: Somebody steals a laptop without disk encryption, or finds a backup with /etc/shadow in it. The passwords in there are not readable, but can be guessed at home, without end and without anyone noticing. With the old form that
       went about forty times as fast on the same computer. A password that is also used for e-mail then opens the mail. A password that was set before keeps its old form until it is changed.
fixed: 01c7e49

### X026 [low] The licence list did not name one of the programs in the image
where: NOTICE.md
why:   umu-launcher (GPL-3.0), which starts Windows games, is taken from its maker and put in the image, but NOTICE.md did not say so. That licence asks to tell people.
fix:   the row in NOTICE.md, and a check that compares it with what the build takes in
effort: S
story: Nobody breaks in here. Somebody who gets BugOS cannot see that they have a right to the source of this program; its maker can ask BugOS to stop passing it on.
fixed: 2217319

### X027 [low] An app in the sandbox could press "Open" on the notification of a drive
where: `system_files/usr/bin/bugos-drive-notify:92`, `system_files/usr/lib/bugos/python/bugos_base.py:339`
why:   every program can send every signal on the session bus, and Flatpak's proxy lets an app in the sandbox do that too. BugOS took "the button was pressed" from anybody.
fix:   only the notification service itself is believed
effort: S
story: An app from the Store may not start programs or open drives. It sends "Open was pressed" for the numbers 1 to 200, over and over. You plug in a stick with private photos, and Files opens it by itself while somebody
       is looking along. The app does not get to see the files that way, unless it already had access to drives. Tried with the real proxy: before, the stick opened; now the signal is ignored and written down in the journal.
fixed: 173c2ce

### X028 [low] Parts of BugOS run inside KDE's window manager, under a licence that may not fit there
where: `decoration/CMakeLists.txt`, `system_files/usr/share/kwin`, `system_files/usr/share/kwin-wayland`, LICENSE
why:   BugOS's own title bars, its Alt+Tab list, the overview of windows, Snap Assist and the outline for snapping are loaded into KWin, which is GPL. BugOS's own work may not be used commercially, and the GPL does not allow such a limit for one work as a whole. Whether these parts and
       KWin are one work is a question for a lawyer. Everything else of BugOS uses KDE and Qt in the way that their licences (LGPL, BSD, MIT) allow, or starts GPL programs as programs of their own.
fix:   give these few parts a licence that fits, next to PolyForm (LGPL or MIT). A choice for the owner
effort: S
story: Nobody breaks in here. Somebody of KDE, or somebody who wants to use BugOS in a company, points at it and asks for the title bar under the GPL. With a second licence for these parts there is nothing to point at.
fixed: open, for the owner

## Security bugs that the test part found
These are in `forge-work/bugs.md`, with the steps and the test that failed before; all of them are fixed. In short, what somebody could have done with them:

| bug | rating | what somebody could do | fixed in |
| --- | --- | --- | --- |
| B433 | high | a web page decides what "copy this command" really holds: in the Terminal the rest of the text ran at once, without Enter | 216508f |
| B449 | medium | a file name with a hidden key press in it ran a command when you dropped the file on the Terminal | 90561d9 |
| B077 | critical | an archive replaced a whole folder of yours, for example Documents, while it was extracted into your home folder | 96b96bf |
| B088 | medium | a starter from an archive looked like a PDF, and ran its command at a double-click | f70fc60 |
| B128 | medium | "Invoice_fdp.exe" was shown as "Invoice_exe.pdf", also in the question that BugOS asks before it installs | b120da8 |
| B240 | medium | a starter copied from a camera card or a Windows drive started without a question | c07a78e |
| B083 | high | a program in quarantine without internet could still send data out, hidden in names that it looked up | 256a342 |
| B121 | medium | Stop in quarantine left a Store app running | 878959a |
| B165 | high | a child switched its own screen time off with one command | 6f01f88 |
| B156 | medium | a parent typed the password once, and the child could change the limits for minutes after that | 47056cb |
| B143 | medium | a child that was made administrator kept hidden limits that nobody could remove | 03bdd95 |
| B140 | medium | the finger of a removed person opened the account of a new person with the same name | aa343a3 |
| B151 | low | a removal that was cancelled still switched off the automatic sign-in | 9fa4648 |
| B159 | low | a switch to Console mode that did not go through left one sign-in without a password behind | 67e6402 |
| B164 | low | the same, after a child was refused in the last minute of its hours | 62236ce |
| B161 | low | the computer signed in somebody else than Settings said | ade19bd |
| B171 | medium | an update could be the newest one before it was signed; every computer then refused to update | 2a4adbc |
| B486 | high | a PDF that somebody signed digitally looked unsigned, and saving it broke the signature without a word | 676295f |
| B115 | low | opening a folder with one small document used all memory | 82d2dfc |
| B564 | medium | a radio station with a tag in its name made Music read until the memory was full | ee49502 |
| B578 | low | a sound file made to be slow kept a program busy for a long time | 33f4bba |
| B637 | high | looking at a folder with one small drawing kept two processors busy for good, and no preview came any more | 3fb6e8d |
| B638 | high | the same in the taskbar and the notifications, with a picture that an app sends along | 35d7a04 |
| B694 | high | the same with the icon of an app that you installed, also one without any permission: Start and the taskbar stood still, after every sign-in again | 8db2f78 |
| B339 | medium | one tray app with a wrong answer crashed the desktop, again at every start | 5db926e |
| B355 | low | a link with a certain name on the desktop stopped the taskbar and Start | d0e9698 |
| B465 | low | a log file with nine odd bytes in it froze the Terminal | e997a0a |

## Licences
Not legal advice: the choices are the owner's.
- BugOS's own work: PolyForm Noncommercial 1.0.0. Versions up to 43d54db were GPL-3.0-or-later, and stay so for who has them.
- What it is built on (Python, Qt and PySide6, KDE's libraries, dbus-python, PyGObject, pypdf, zstandard): LGPL, BSD, MIT or PSF, used as separate libraries, which those licences allow. None of the Qt parts that BugOS uses is GPL only.
- Programs under the GPL that BugOS starts (the recorder, OpenRGB, poppler, ffmpegthumbnailer, Wine and others) are programs of their own; NOTICE.md names those that the build takes from their maker, with the version (X026).
- The image has 2319 packages: 2262 of Fedora, 45 of negativo17 (X025; also Fraunhofer's libfdk-aac, liblc3plus and mpeghdec, which have licences of their own about patents), 5 of Universal Blue, and cosign, lact and oversteer's rules of their makers.
- The tests of the website use 6 packages (Apache-2.0 and MPL-2.0); they are not in BugOS.
- Icons, wallpapers, pointers, the start-up picture and the pictures on the website are made by the project's own scripts or are pictures of BugOS itself. No logo of another maker is in the project: its web apps have a letter or a plain sign, and an
  installed program brings its own icon. The fonts have their texts (OFL) with them, and so have the game lists (ODbL, DbCL, MIT).
- X028: the parts that run inside KWin.

## Answered since the round before
- A starter from an archive did run without a question: B088 and B240, fixed.
- Flatpak's proxy lets an app send any signal that is not for one receiver: X027, fixed, with a check over all programs.
- A document with a huge preview picture in it: B115, fixed.
- Qt's reader for drawings (SVG) does open other files that the drawing names, and has no limit on the work: B637, B638, B694, fixed; what stays is X029.
- The order of the sign-in rules (PAM) for the hours of a child: B142, B164, fixed; the image has no sssd or authselect in between.
- The start-up partition: X018, fixed. The base image's own rules for polkit are read and in access.md, chapter 3. The virtual machine of Windows listens to nothing (`listen=none`).
- The first update after an installation: the list of accepted keys (/etc/containers/policy.json) is in the image, so the first update already needs a right signature.

## Not checked
- authz.py: no accounts at all, the website has no sign-in. The accounts of the computer are in access.md.
- probe.py on the real host (Apache with .htaccess): the domain is not in forge-work/scope.json, so nothing was sent to it.
- The review of three things stopped halfway, because the model that did it refused to go on (its safety rules for security work): the app for the Windows virtual machine, most of the Windows program `BugOS-Switch.ps1`, and what Switch takes along
  of a browser. Open leads from it, not worked out: Switch says that sign-ins do not go along, but some data of Firefox does; "Undo everything" can put a browser profile in the trash that is in use. A person should look at these.
- The programs of others (kernel, KWin, Plasma, Qt, NetworkManager, Flatpak, Wine, Steam): only their versions and Fedora's list of security updates, not their code.
- Real hardware: Secure Boot with the Nvidia key, a fingerprint reader, a stolen laptop with and without encryption, FireWire and Thunderbolt.
- Test sticks made at home with tools/iso-local.sh trust the registry over https only; the published ISO is made by GitHub with the signature check.
- The settings of the GitHub project (who can push, protected branches, who can see the secrets): not readable from here.
- Always a question for the owner: who can sign in at the web host and at GitHub, and with what second step; whether a backup of the signing key exists and was tried; whether anyone reads the journal or the log of the web host; and who does what when the
  key or the web host is broken into.
- Opt-outs: no file uses `forge:allow`.

## Accepted risks
None.
