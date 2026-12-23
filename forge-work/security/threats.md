# Threat model per entry point

Every way into BugOS, read in the code at the commit that `forge-work/security.md` names. BugOS has no server and no accounts of
its own, so the usual list (sign-up, payment, webhooks) does not apply; its entry points are the website, the sign-in screen, the
programs that run with more rights than you, the messages that programs send each other, and everything that comes in from outside: files,
apps, updates, drives, devices and the network.

Per entry point: who can reach it, what it trusts, what could go wrong, what the code does about it (with file and line), and the
result: ok, or the number of the finding. "Abuse" says what someone could repeat to do harm, and what limits that. A finding with a
B number is in `forge-work/bugs.md`, one with an X number in `forge-work/security.md`; both say in which commit it was fixed.

The people and programs that are meant: someone without an account who sits at the computer; another computer on the same network; a child
account; a standard account; a program that an administrator runs (it can do what that person can do without typing a password); an
administrator who types the password; an app in Flatpak's sandbox; a website or a sender of files.

## 1. The computer itself

### 1.1 Sign-in screen
- **who can reach it**: anyone at the keyboard.
- **what it trusts**: PAM's answer. The names, pictures and sessions come from AccountsService and `/usr/share/wayland-sessions`, both root's.
- **what could go wrong**: guess a password; choose a session that skips something; text from PAM that is shown as markup; a screen that
  does not load, so nobody can sign in.
- **what the code does about it**: SDDM checks the password, the theme only passes it on (`system_files/usr/share/sddm/themes/bugos/Main.qml:133`);
  pam_unix waits about two seconds after a wrong one. A theme that does not load falls back to SDDM's own screen, and three starts without a sign-in
  put the other sign-in screen back (`build_files/style.sh:610`).
- **abuse**: guessing goes at pam_unix's pace, about one try in two seconds, without a lock-out (Fedora's default: `authselect enable-feature
  with-faillock` is off). Someone at the keyboard can do that all day; the disk can be read faster when it is not encrypted, see 1.8.
- **result**: ok.

### 1.2 Automatic sign-in and "Start in Console mode"
- **who can reach it**: whoever switches the computer on. An administrator sets it (`system_files/usr/share/polkit-1/actions/org.bugos.login.policy:6`,
  `system_files/usr/share/polkit-1/actions/org.bugos.console.policy:46`).
- **what it trusts**: two files in `/etc/sddm.conf.d` that only root writes.
- **what could go wrong**: the wrong person is signed in, a removed account stays set, a child gets in outside the allowed hours.
- **what the code does about it**: one automatic sign-in per computer, the last choice wins (`system_files/usr/libexec/bugos-console-root:227`);
  the name has to be a real person's account (`system_files/usr/libexec/bugos-console-root:155`); a removed account is taken out by
  `bugos-account-cleanup` (`system_files/usr/lib/systemd/system/bugos-account-cleanup.path:8`); the child hours are checked here too (1.4).
- **abuse**: none: it is a choice of the administrator, and Settings says what it means.
- **result**: B140, B151, B161 (fixed).

### 1.3 The switch to and from Console mode (signs you in once without a password)
- **who can reach it**: any program of the person in the active session (`system_files/usr/share/polkit-1/actions/org.bugos.console.policy:20`: yes for active).
- **what it trusts**: nothing the caller says about who they are: the name comes from polkit's `PKEXEC_UID` (`system_files/usr/libexec/bugos-console-root:144`).
- **what could go wrong**: sign in as someone else; leave the switch open, so that the next person at the computer gets your desktop.
- **what the code does about it**: only your own account; the session has to be an installed one (`system_files/usr/libexec/bugos-console-root:164`); the switch
  is used up by root when the sign-in opens (@{usr/libexec/bugos-console-root|if \[ "\$\{1:-\}" = autologin-used), cleared when it is refused
  (`system_files/usr/libexec/bugos-console-root:133`) and when SDDM starts (`system_files/usr/libexec/bugos-console-root:104`);
  clearing works for the person it is for only (`system_files/usr/libexec/bugos-console-root:210`).
- **abuse**: a program of yours can write the switch again and again; it then signs you, and only you, back in after signing out. It could already do
  anything in your account, so this gives it nothing new; what stays is that you are not signed out for the next person at the keyboard.
- **result**: B159, B164 (fixed).

### 1.4 Child accounts: hours, screen time, filters
- **who can reach it**: the child, a standard account, who wants more time.
- **what it trusts**: `/var/lib/bugos/family/policy.json` and the times that root writes; the clock of the computer.
- **what could go wrong**: the child changes the rules, stops the program that counts, signs in outside the hours, or uses another way in (text console,
  automatic sign-in); or the rules lock everyone out.
- **what the code does about it**: the rules are root's and changing them asks an administrator every time (`system_files/usr/share/polkit-1/actions/org.bugos.family.policy:11`); counting and
  signing out happens in a system service each minute (`system_files/usr/lib/systemd/system/bugos-family.service:13`), not in the child's session; the hours are in PAM for every way
  in: SDDM with and without automatic sign-in, Plasma Login and the text console (`build_files/style.sh:623`). Only an explicit
  "not now" refuses, so a broken file locks nobody out (`build_files/style.sh:632`). A standard account cannot set the clock without an administrator (`org.freedesktop.timedate1`, Fedora's default).
- **abuse**: signing out and in does not start the count again: the used minutes are kept per day by root.
- **result**: B142 to B150, B156, B165, B166, B187, B204 (fixed). B156 was the one that a child could use: after a parent had typed the password once, the child could switch the limits off without one for five minutes.
  Limit, on purpose: someone who starts the computer from a USB stick is not stopped (1.8).

### 1.5 Lock screen
- **who can reach it**: anyone at the keyboard while you are away.
- **what it trusts**: kscreenlocker's authenticator (PAM); KWin keeps every other window behind it.
- **what could go wrong**: unlock without the password, see or use the desktop behind it, read notifications.
- **what the code does about it**: BugOS only draws the screen; checking and unlocking is KDE's (`system_files/usr/share/plasma/shells/org.bugos.schil/contents/lockscreen/LockScreen.qml:99`). If the file does not load, KDE's
  own screen comes: never an open desktop. No notifications are shown on it. The taskbar and menus never take the keyboard while locked, KWin does not give it to them.
- **abuse**: a wrong password makes it wait three seconds (`system_files/usr/share/plasma/shells/org.bugos.schil/contents/lockscreen/LockScreen.qml:130`).
- **result**: ok.

### 1.6 Buttons that ask for an administrator (pkexec and polkit)
- **who can reach it**: every program of someone who is signed in can ask; `forge-work/security/access.md` has the complete table.
- **what it trusts**: polkit for who, and nothing in the arguments.
- **what could go wrong**: a program gets root through an argument (a path, a name that starts with `-`, a newline, `..`), through a file it swaps between the
  check and the use, or because no password is asked.
- **what the code does about it**: each helper has a short list of words it accepts and exits 2 for the rest: device names (`system_files/usr/libexec/bugos-disk-health:12`), PCI addresses
  (`system_files/usr/libexec/bugos-gpu-root:47`), printer names (`system_files/usr/libexec/bugos-troubleshoot-root:33`), time zones (`system_files/usr/bin/bugos-tijd:30`), a mount point that is not a link and is yours
  (`system_files/usr/libexec/bugos-drive-own:55`). No helper runs a shell on an argument or reads a file that the caller names. Actions that cannot be undone ask every time
  (`auth_admin`), others keep the answer for five minutes (`auth_admin_keep`). About 1400 hostile argument lists were run against every helper in this round: nothing was executed or written.
- **abuse**: asking again and again only shows the password window again; each refusal is a line in the journal.
- **result**: X018 (fixed). Within the five minutes of `auth_admin_keep` another program in the same session can use the same action without a new question: that is how polkit works, and why the actions
  that give most (family rules, unlocking the graphics card, restoring the firewall, removing a print queue, the Nvidia key) do not keep the answer.

### 1.7 The password window
- **who can reach it**: polkit starts it; any program can draw a window that looks like it.
- **what it trusts**: polkit's text about which program and which action.
- **what could go wrong**: another program reads the password or shows a false window; the text hides what will really run.
- **what the code does about it**: it shows the exact command that will run as administrator, as plain text (`system_files/usr/lib/bugos/python/bugos_wachtwoord_venster.py:327`); the password goes to polkit's own helper through a pipe and is not
  written anywhere (`system_files/usr/lib/bugos/python/bugos_wachtwoord_agent.py:457`). On Wayland no program sees the keys of another window. A false window cannot be prevented by any desktop without a secure key; sudo and polkit have the same limit.
- **result**: ok.

### 1.8 Someone with the computer in their hands
- **who can reach it**: a thief, or anyone with a USB stick and a few minutes.
- **what could go wrong**: read the disk from another system, change the start files, start in another mode.
- **what the code does about it**: that is what disk encryption (offered by the installer) and Secure Boot are for: the kernel and start files are Fedora's, signed. The start-up menu is hidden but not locked
  with a password, as on every Fedora. Magic SysRq is limited to sync (`kernel.sysrq = 16`).
- **result**: ok with encryption; without it the files can be read, as on any computer. The installer offers it, it is not on by default: a question for the owner, not a defect.

## 2. Programs on the desktop that talk to each other

### 2.1 Notifications
- **who can reach it**: every program on your session bus, and Flatpak apps through the portal.
- **what it trusts**: nothing: the text, icon, buttons and time come from the program.
- **what could go wrong**: markup or a link that starts something, a picture that is huge or a pipe, thousands of notifications, posing as another app.
- **what the code does about it**: lengths are cut (`shell/src/meldingen.cpp:287`), at most five on screen (`shell/src/meldingen.cpp:42`) and fifty in the list (`shell/src/meldingen.cpp:43`); a picture must be a normal file
  under a limit and is opened without waiting (`shell/src/plaatjes.cpp:252`); for a picture that comes as raw pixels the width, the height, the length of a row and the number of bytes have to fit together before anything is read
  (`shell/src/plaatjes.cpp:194`). A picture that can be any amount of work (a drawing, HEIC, AVIF, JPEG XL, TIFF, or a PNG with many packed texts) is read in a process of its own that the kernel ends:
  half a second of work for an icon, and at most two seconds a minute for the slow ones of all apps together (`shell/src/picturereader.h:19`). Which kinds those are, and which are not read at all, is one list (`shell/src/plaatjes.cpp:125`). BugOS's own programs put a name from outside (a download, a phone, a drive) in a notification as plain text (`system_files/usr/lib/bugos/python/bugos_base.py:398`).
  The app's name and icon are shown as the program gives them: every desktop has that limit; a sandboxed app cannot choose, the portal says who it is.
- **abuse**: each app can be switched off, and Do not disturb holds them all.
- **result**: B564 (fixed): a link in the name of a download, a phone or a drive was shown as a link. B638 (fixed): one notification with a drawing of 2 kB, also from an app that has no permission at all, kept the desktop busy without end: no taskbar, no Start. X006 and X007 were fixed in the round before.

### 2.2 Icons in the tray, and their menus
- **who can reach it**: every program on the session bus.
- **what it trusts**: sizes and pictures only after a check.
- **what could go wrong**: an impossible size that makes the shell read past the end; an icon folder that is the whole disk; a menu without end.
- **what the code does about it**: sizes in 64 bits, at most 1024 a side, and the data has to fit (`shell/src/systeemvak.cpp:399`); no search through a folder that the app names; a tooltip may have bold text and such, but reads no file that its text points to (`shell/src/systeemvak.cpp:37`).
- **result**: B564 (fixed): the text of a tooltip could make the taskbar read a file until the memory was full. B638 (fixed): as in 2.1, with the icon of a tray program. X006 and X007 were fixed in the round before.

### 2.3 Signals: what a program says to everybody
- **who can reach it**: every program on the session bus, and every app in Flatpak's sandbox: its proxy (xdg-dbus-proxy 0.1.9, tried for real) holds back calls to other programs, not a signal without a receiver. On the system's bus the same holds for every account.
- **what it trusts**: a signal only counts when it comes from the program that owns the name (`system_files/usr/lib/bugos/python/bugos_base.py:339`), or it is only a reason to read something again.
- **what could go wrong**: an app says "the button was pressed", "the phone sent a file", "the game started", and a program of BugOS acts on it.
- **what the code does about it**: a check goes over all programs and fails on a listener that does not say whose signal it wants (`tools/test_edges.py:1553`); the icons near the clock look at the sender (`shell/src/systeemvak.cpp:295`).
- **abuse**: a signal that makes Settings read something again can be sent all day; the reads are put together, one at a time.
- **result**: X027 (fixed): an app in the sandbox could open a drive that you had just plugged in. X012 was fixed in the round before.

### 2.4 "Show in Files" (org.freedesktop.FileManager1), Captures, and the other names BugOS owns
- **who can reach it**: programs on the session bus. A Flatpak app does not see these names (xdg-dbus-proxy) unless it may talk to them.
- **what it trusts**: `file://` addresses of this computer only (`system_files/usr/lib/bugos/python/bugos_files_dbus.py:87`).
- **what could go wrong**: open a network address by surprise, open so many windows that the desktop stops, start a recording without you knowing.
- **what the code does about it**: other addresses are left out; a folder is shown, never started. Captures answers on the bus of your session and shows that it records in the tray.
- **result**: ok.

### 2.5 Open, Save and Print windows (the portals)
- **who can reach it**: every app, also a sandboxed one: this is the door that is meant for it.
- **what it trusts**: the app's id from Flatpak, not from the app itself; titles and file names only as text.
- **what could go wrong**: an app chooses the file itself, puts a file in another place than the one you see, or hides the real name.
- **what the code does about it**: only what you choose in the window goes back; suggested names lose their folders (`system_files/usr/lib/bugos/python/bugos_kiezer_portal.py:135`); the window says for which app it is (`system_files/usr/lib/bugos/python/bugos_kiezer_portal.py:176`).
- **abuse**: an app can ask again and again; each time a window opens that you can close.
- **result**: ok.

### 2.6 Apps in Flatpak's sandbox
- **who can reach it**: any app from Flathub or another source you added.
- **what it trusts**: Flatpak keeps the box; BugOS adds a few permissions of its own, and shows them all in Settings > App permissions.
- **what could go wrong**: BugOS opens the box further than needed. The app itself stays in the box, but its name, its icon and the kinds of file that it opens come out of it and are shown by the desktop.
- **what the code does about it**: Steam gets the folders where drives are opened, not the whole computer (`system_files/usr/bin/bugos-theme:237`); themes read-only; the reading and writing of permissions uses `flatpak override`
  with checked words (`system_files/usr/lib/bugos/python/bugos_app_permissions.py:81`). An icon that comes with an app is read as a picture from outside (2.1), wherever the shell or BugOS's own programs show it by name
  (`shell/src/themeicons.h:14`, `system_files/usr/lib/bugos/python/bugos_pictures.py:472`); a starter that names a file as its icon has to name a harmless kind (`shell/src/plaatjes.cpp:362`).
- **result**: B694 (fixed): an app without any permission could bring along an icon that is work without end; Start, the taskbar and the notifications then stood still, with the app pinned also after every sign-in. X029 (open): KWin reads that icon too, with KDE's own code and without a limit; the details are not public until KDE knows them.
  X002 was fixed in the round before. B281 (the page showed something else than Flatpak gives): see `bugs.md`.

## 3. Files and apps from outside

### 3.1 A file from the internet, a stick or an archive, opened with a double-click
- **who can reach it**: anyone who can get you to open a file.
- **what it trusts**: the kind of file as the shared MIME database sees it, not the name.
- **what could go wrong**: a program that looks like a document; a starter (`.desktop`) with a false name and icon; a script that runs instead of being shown; a file
  name that turns itself around with invisible characters; a program that starts at once.
- **what the code does about it**: Files shows the real name and kind; a starter (`.desktop`) without the mark "executable" is opened as text, never started, and what comes out of an archive or from a drive without such marks does not get
  one (`system_files/usr/lib/bugos/python/bugos_uitpakken.py:923`); a `.bat` or `.cmd`
  asks first (`system_files/usr/bin/bugos-exe:875`); an AppImage and a package show what they are before anything runs; programs, installers and packages go to BugOS's own windows (`system_files/usr/lib/bugos/python/bugos_files_bewerken.py:110`), the rest to the app that is set for it.
- **what stays**: a plain Windows program (`.exe`) and a Java program (`.jar`) start at once on a double-click, without the question that Windows and macOS ask for a program from the internet.
- **result**: B088, B186, B240 (fixed). X019 (open, a question for the owner).

### 3.2 Archives
- **who can reach it**: anyone who can send you a `.zip`, `.7z`, `.rar`, `.tar` and so on.
- **what it trusts**: nothing in the archive.
- **what could go wrong**: a file that lands outside the folder (`../`, an absolute path, through a link), an archive that fills the disk, a device file, a name that no file system takes.
- **what the code does about it**: each name is checked (`system_files/usr/lib/bugos/python/bugos_uitpakken.py:182`), links may only point inside (`system_files/usr/lib/bugos/python/bugos_uitpakken.py:783`), nothing is written through a link or over a folder (`system_files/usr/lib/bugos/python/bugos_uitpakken.py:910`), a name with
  control characters is refused.
- **abuse**: a "zip bomb" goes on until the drive is full; then it stops with "not enough space" and removes what it wrote (`system_files/usr/lib/bugos/python/bugos_uitpakken.py:1119`). Free space is not counted beforehand.
- **result**: ok; B073 to B087 (fixed) were about lost files and wrong messages.

### 3.3 The quarantine box ("Try in quarantine")
- **who can reach it**: the program you put in it.
- **what it trusts**: nothing the program does.
- **what could go wrong**: the program gets out: reads your files, talks to other programs, stays running, or finds out that it is watched and waits.
- **what the code does about it**: bubblewrap with its own process list, network off unless you turn it on, `/usr` and `/etc` read-only, an empty home, no session bus (`system_files/usr/lib/bugos/python/bugos_quarantaine.py:286`); a Flatpak app
  gets no files of yours and no session bus (`system_files/usr/lib/bugos/python/bugos_quarantaine.py:370`). The report of what it did is written outside the box.
- **what stays**: it runs on the same kernel, and it can draw a window and see the keyboard while that window has it. A program that is dangerous on purpose belongs in a virtual machine; the window says that quarantine is no proof.
- **abuse**: the box ends with its first process and is removed with everything in it.
- **result**: B083, B084, B121, B255 (fixed).

### 3.4 Store: catalogue, downloads, updates
- **who can reach it**: whoever stands between you and the download, or controls a maker's website.
- **what it trusts**: Flathub's signatures (Flatpak checks them), the makers' own keys for direct downloads, sha256 from the maker's release list where there is no signature.
- **what could go wrong**: a changed program is installed; an address is moved to plain http; a name or description from the catalogue is shown as markup or starts something.
- **what the code does about it**: https only, also after a redirect (`system_files/usr/lib/bugos/python/bugos_store_direct.py:267`); gpgv with keys that are pinned by fingerprint (`system_files/usr/lib/bugos/python/bugos_store_direct.py:640`); sha256 and size are checked before a file is moved into place (`system_files/usr/lib/bugos/python/bugos_store_direct.py:362`);
  updates of apps that BugOS installs use the same checks as the first install. Text from the catalogue is shown as plain text or through a small filter.
- **abuse**: Flathub's list is fetched again only when it is older than a day (`system_files/usr/bin/bugos-store:595`) and not over a connection with a data plan; every download has an upper limit in size.
- **what stays**: some makers give no signature and no checksum; then https and the maker's own address are all there is. The Store says "Downloaded from <maker> (not from Flathub)" with every app of this kind (`system_files/usr/bin/bugos-store:1128`).
- **result**: B035 to B057 (fixed).

### 3.5 Installing a package (.rpm, .deb), an AppImage, a program for Windows, an Android app
- **who can reach it**: anyone who can get you to install something.
- **what it trusts**: you, after it has said what it is.
- **what could go wrong**: scripts in a package run as root; metadata that runs while it is only being looked at; a program that hides what it adds.
- **what the code does about it**: an AppImage's name and icon are read with unsquashfs, never by starting it (`system_files/usr/lib/bugos/python/bugos_appimage.py:169`); a package goes into a Distrobox container and never into the system (`system_files/usr/bin/bugos-package:342`);
  `.exe` and `.msi` run in Wine as you, in their own folder, never as root; Android apps stay in Waydroid's container.
- **result**: B036, B062 to B072, B174, B175, B244 to B254 (fixed). What stays: a Windows program can read your home folder (Wine is no sandbox), and a container shares your home folder too.

### 3.6 Links: `appstream:`, `flatpak+https:`, web addresses, `file:` in a message
- **who can reach it**: any website you visit, any app.
- **what it trusts**: nothing in the link but its form.
- **what could go wrong**: a click on a website installs something, opens a program with options, or a local file.
- **what the code does about it**: a Store link opens the page of the app, installing is a button there (`system_files/usr/bin/bugos-store:6249`); the address in a `flatpak+https:` link is never fetched, only an app id of Flathub is read from it (`system_files/usr/bin/bugos-store:6208`); a web app takes a plain `https:` address without
  signs that mean something to a shell (`system_files/usr/bin/bugos-webapp:11`); everything else goes to xdg-open with the address as one argument, never through a shell. Without a browser on the computer
  a web address goes to a small window of BugOS: it takes exactly one `http:` or `https:` address (`system_files/usr/lib/bugos/python/bugos_open_link.py:73`), shows only the name of the site (`system_files/usr/lib/bugos/python/bugos_open_link.py:24`) and offers a browser from the Store.
- **result**: ok. B428 (fixed): such a link opened as code in the Text editor.

### 3.7 Opening a document: PDF, pictures, music, video, text
- **who can reach it**: anyone who can send you a file.
- **what it trusts**: the libraries that read it: PDFium, Qt's picture readers, FFmpeg. They come from Fedora and are updated with the system.
- **what could go wrong**: a file made to break a library runs code as you; a PDF that opens a link or starts something by itself; a signature that is not what it seems; a name or a title in the file that is shown as markup; a file that is so
  big, or says that it is, that the computer stops.
- **what the code does about it**: a link in a PDF opens only after a click, and only a web or mail address (`system_files/usr/bin/bugos-pdf:535`); no scripts in a PDF run (Qt builds PDFium without V8); a PDF with a digital signature says so, and that saving a change makes it not valid.
  A picture is read by a program of its own (`system_files/usr/lib/bugos/python/bugos_picture_reader.py:84`), with a limit on the work and on the memory: a photo that you open gets a minute, and 1 GB for its pixels (`system_files/usr/bin/bugos-fotos:58`); a text file above 64 MB is refused with a message (`system_files/usr/lib/bugos/python/bugos_teksteditor.py:36`).
  Every text from outside (a file name, the title of a song, the name of a radio station, a command line) is shown as plain text: in a tooltip or a message through one function (`system_files/usr/lib/bugos/python/bugos_base.py:388`), and a check walks over all programs and fails on a new place without it (`tools/test_edges.py:915`).
- **abuse**: a file that keeps a program busy hurts that program only, and Task Manager can end it.
- **what stays**: these programs are not in a sandbox. The most used way in, the browser, is (Flatpak plus its own).
- **result**: B564 (fixed): an address of a radio station with a tag in it made Music read `/dev/zero` until the memory was full. B486 and B491 (fixed): a signed PDF looked unsigned, and your signature could land on more pages than one. B578 (fixed): a made-up `.aac` file kept Music busy.

### 3.8 Looking at a folder: the previews in Files and in the Open window
- **who can reach it**: anyone who can put a file in a folder that you open: a download, an attachment, a stick, a shared folder, an archive.
- **what it trusts**: the same libraries as 3.7, but here nobody clicked on the file.
- **what could go wrong**: the same as 3.7, without a click; a small file that costs hours of work or gigabytes of memory.
- **what the code does about it**: nothing of the file is read in the program that shows the folder. A photo goes to the program of 3.7, which reads only the kinds that are photos (`system_files/usr/lib/bugos/python/bugos_picture_reader.py:23`), a drawing only where one is asked for;
  the kernel ends it after ten seconds of work, or when it wants more memory than the size of the picture asks for. A JPEG that goes over its pixels more than a hundred times is refused (`system_files/usr/lib/bugos/python/bugos_picture_reader.py:57`). A PDF and a video go to poppler and ffmpegthumbnailer with a limit in time
  (`system_files/usr/lib/bugos/python/bugos_files_tegels.py:114`); the picture inside a document has a limit in bytes and in size (`system_files/usr/lib/bugos/python/bugos_files_tegels.py:134`). Leaving the folder ends all of them (`system_files/usr/lib/bugos/python/bugos_files_tegels.py:397`).
  The icon that an app brings with it goes the same way, by file and by name (`system_files/usr/lib/bugos/python/bugos_pictures.py:472`). A check walks over all programs and fails when one reads a picture from outside in another way (tools/test_pictures.py).
- **what stays**: the program that reads a picture has your rights: it is no sandbox. A sandbox for every preview, as GNOME has, would be better: a suggestion for the owner, not a defect.
- **result**: B115 (fixed): a document of 300 kB could take 600 MB. B637 (fixed): an SVG file of 2 kB kept the processor busy for good and stopped the previews, and an app with such an icon stopped Settings, the Store and Task Manager.

## 4. The network and devices

### 4.1 What this computer answers to on the network
- **who can reach it**: any computer on the same network.
- **what it trusts**: nobody; firewalld refuses what is not on a short list.
- **what could go wrong**: a program that listens is reachable from a café network without the owner knowing.
- **what the code does about it**: Fedora's desktop zone lets everything from port 1025 up through, and ssh. The image takes both out, and the build stops when that did not work
  (`build_files/build.sh:652`). What is left: DHCPv6, finding shared folders of others (samba-client), Steam's own ports for games on your network. The image check looks at the
  result (`tools/test_image.sh:429`). Settings > Firewall shows what is open and which program listens, and only shows an account its own programs and those of the system (`system_files/usr/libexec/bugos-firewall-root:85`).
- **abuse**: not limited per address; firewalld drops what is not allowed before a program sees it.
- **result**: B305, B306, B311 (fixed): the page could show the wrong state.

### 4.2 Phone Link and Nearby sharing (KDE Connect)
- **who can reach it**: devices on the same network, and only while one of the two is switched on (`system_files/usr/lib/bugos/python/bugos_phone_link.py:148`; the service does not start otherwise: `system_files/usr/lib/systemd/user/bugos-phone-link.service:7`).
- **what it trusts**: a device that you paired, by its key; both screens show the same code while pairing.
- **what could go wrong**: a stranger pairs, sends files or presses keys; a file that arrives is opened by itself; the ports stay open on a public network.
- **what the code does about it**: a request to pair that the settings do not allow is declined at once (`system_files/usr/lib/bugos/python/bugos_phone_link.py:501`, `system_files/usr/libexec/bugos-phone-link-agent:192`); computers only with "Everyone nearby" or while
  the window to add a device is open, five minutes at most. The ports open in the zones for the desktop, home and work, never in the zone Public
  (`system_files/usr/libexec/bugos-firewall-root:256`). A file that arrives goes to the folder that you chose and is only shown; opening it is a button, and only the
  notification service may press it (`system_files/usr/libexec/bugos-phone-link-agent:178`).
- **abuse**: with "Everyone nearby" someone can ask again and again: each request is one question that you can refuse; "My devices only" and Off stop it.
- **what stays**: every new network is in the zone for the desktop, also the one in a café, and Settings has no choice between a home and a public network
  (KDE's network page has it). So while Phone Link is on, strangers there can see this computer and ask; pairing still needs your yes.
- **result**: ok (X012 and X015 were fixed in the round before). B324 and B329 (fixed) were about what the window says.

### 4.3 Wi-Fi, and the sign-in page of a hotel or a train
- **who can reach it**: whoever runs a Wi-Fi network near you.
- **what it trusts**: NetworkManager for the connection; nothing of the page.
- **what could go wrong**: a false network with the name of yours gets your password; the sign-in page fills in or steals something, installs something, or stays open with the rights of a browser.
- **what the code does about it**: a password goes to NetworkManager over its own D-Bus answer, never on a command line where others can read it (`system_files/usr/lib/bugos/python/bugos_wifi_agent.py:152`). A network for everyone on this computer only when your account may do that, else for you alone
  (`system_files/usr/lib/bugos/python/bugos_wifi_agent.py:304`). The sign-in page opens in a window of its own that keeps nothing: no cookies on disk (`system_files/usr/lib/bugos/python/bugos_webview.py:40`), no downloads (`system_files/usr/lib/bugos/python/bugos_webview.py:47`), no files, camera, microphone or location (`system_files/usr/lib/bugos/python/bugos_webview.py:65`), only
  `http` and `https` (`system_files/usr/lib/bugos/python/bugos_webview.py:22`); the address is always shown, without a name in front of an `@`, and a certificate that is not valid asks first with "Cancel" chosen. It closes when the computer is online.
- **abuse**: the page can show message after message; the window has its own close button, and a message is cut at a fixed length.
- **what stays**: an open network has no encryption, and a network with the same name and password as yours is used without a question, as on every computer.
- **result**: B288, B321, B323, B327, B330, B334, B335 (fixed).

### 4.4 Printers
- **who can reach it**: a printer (or something that says it is one) on the network; its name and location are its own text.
- **what it trusts**: the address and the name only when they have the right form (`system_files/usr/lib/bugos/python/bugos_config_meldingen.py:1090`, `system_files/usr/lib/bugos/python/bugos_config_meldingen.py:567`).
- **what could go wrong**: a name that becomes an option of a command; a driver that runs something; a print goes to the wrong printer.
- **what the code does about it**: no shell, a name can not start with `-`; adding a printer goes through CUPS and asks an administrator; only drivers without programs of the maker (IPP Everywhere) are used by themselves. The port for printing on this computer is not open to the network.
- **result**: ok.

### 4.5 A USB stick, a memory card, an external drive
- **who can reach it**: anyone who gets you to plug something in, or does it for you.
- **what it trusts**: the kernel's file systems and udisks. The name of the drive is its own text.
- **what could go wrong**: a program starts by itself; a program on the stick looks like a document; the start files of another system are changed.
- **what the code does about it**: nothing on a drive starts by itself: there is a notification with "Open" (`system_files/usr/bin/bugos-drive-notify:2`). Files that come from a drive that has no "program" mark do not get one, neither when they are opened nor when they are copied (3.1). An administrator's program can open drives without a
  password, but not a partition that starts a computer (`system_files/usr/share/polkit-1/rules.d/50-bugos-drives.rules:7`). A child or standard account is asked for an administrator for drives inside the computer.
- **what stays**: a stick can say that it is a keyboard and type. No desktop asks about that by default; `usbguard` is not in the image.
- **result**: X018, B186, B240 (fixed).

## 5. Your own data on the move

### 5.1 Cloud backup (OneDrive, Google Drive)
- **who can reach it**: the cloud service, and whoever has your account there.
- **what it trusts**: rclone, the browser for signing in, https.
- **what could go wrong**: the key to your cloud lies readable for others; BugOS can see or remove more than its own files; a backup from the cloud overwrites newer files or puts a program back.
- **what the code does about it**: the settings of rclone are in your own folder, readable for you alone, apart from another rclone (`system_files/usr/lib/bugos/python/bugos_cloud.py:36`); with Google only access to files that BugOS made (`system_files/usr/lib/bugos/python/bugos_cloud.py:58`). Nothing is ever deleted there, and a restore never overwrites a file. "Sign out" removes the key from the
  computer (`system_files/usr/lib/bugos/python/bugos_cloud.py:218`); the window says where to end the access at the service itself.
- **what stays**: every program that runs as you can read that key, as with every backup program without a password of its own. The files are not encrypted by BugOS: the service can read them.
- **result**: ok.

### 5.2 Backup to a USB drive
- **who can reach it**: whoever finds the drive.
- **what could go wrong**: the drive is lost with everything on it, readable; a backup that somebody changed puts a program in your folders.
- **what the code does about it**: the folder has the computer's name and number, so two computers do not mix; a restore never overwrites, and gives nothing the mark "program" (`system_files/usr/bin/bugos-backup:172`).
- **what stays**: the backup is not encrypted. An encrypted drive (LUKS) works; the window does not offer to make one.
- **result**: B168, B186 (fixed).

### 5.3 The system report
- **who can reach it**: whoever you send it to.
- **what could go wrong**: it holds names, addresses, serial numbers or passwords.
- **what the code does about it**: it is made as you, sends nothing, reads nothing under your home folder, and every file in it goes through one filter: names of everybody with an account, the computer's name, addresses (MAC, IPv4, IPv6, mail), Wi-Fi names, serial numbers
  (`system_files/usr/lib/bugos/python/bugos_report.py:164`). README.txt in it says what was taken out.
- **what stays**: a program can write anything in the journal; the filter knows forms, not meanings. The window says to look at it before you send it.
- **result**: B285 (fixed).

### 5.4 BugOS Switch: a stick with files and settings from Windows
- **who can reach it**: whoever made the stick: normally you.
- **what it trusts**: nothing in the description on the stick: every text loses control characters and gets a maximum length (`system_files/usr/lib/bugos/python/bugos_overstap_toepassen.py:434`), every path has to stay inside the folder on the stick (`system_files/usr/lib/bugos/python/bugos_overstap_toepassen.py:441`), a file above 4 MB is not read (`system_files/usr/lib/bugos/python/bugos_overstap_toepassen.py:400`).
- **what could go wrong**: a file lands in another place than the one you see; existing files are overwritten; passwords lie on the stick; a program is installed without a question.
- **what the code does about it**: files are only added, never overwritten (`system_files/usr/lib/bugos/python/bugos_overstap_bestanden.py:104`); shortcuts and devices are left on the stick; apps are only suggested; Wi-Fi names come without passwords. Everything can be put back with "Undo".
- **what stays**: a Firefox or Thunderbird profile from the stick is a complete profile with its add-ons, so it is as safe as the computer it came from.
- **result**: see "Not checked" in `security.md`: a part of this review was stopped.

### 5.5 Clipboard and screen pictures
- **who can reach it**: the window that has the keyboard, and every program outside a sandbox: KWin 6.8 gives those the clipboard, the list of windows, the picture of the
  screen and made-up keys without a question (checked against the real KWin of the image: 63 interfaces for an ordinary program, 56 for one in Flatpak's sandbox; the clipboard, the windows, the screen and
  made-up keys are the ones that are missing there). An app in the sandbox gets the clipboard only while its window has the keyboard, and the screen only through the portal, where KDE asks which screen or window.
- **what could go wrong**: a password stays in a list; a picture of the screen shows more than you wanted; an app records the screen in secret.
- **what the code does about it**: the desktop keeps the last thing that you copied (so that it can still be pasted when the app is closed), and nothing older: in memory only, never on the disk, at most 64 MB (`shell/src/clipboard.h:21`),
  and not at all when a password manager marks it as secret (`shell/src/clipboard.cpp:34`). A recording shows an icon near the clock all the time (`system_files/usr/libexec/bugos-captures:35`); the recorder keeps the last moments only when you turn
  that on, in memory, and writes nothing until you ask.
- **what stays**: the sandbox is the line. A program that you start outside it (a downloaded .exe, an AppImage, a script) can read what you copy and look at your screen, as on every desktop where such a program can also read your files.
- **result**: ok. B472 (fixed): what you copied was gone when the app that you copied from closed.

## 6. Games, Windows, Android and programming

### 6.1 The Windows virtual machine
- **who can reach it**: programs in Windows, and other accounts on this computer.
- **what it trusts**: libvirt and QEMU; Windows itself is not trusted with more than the folder you share.
- **what could go wrong**: another account looks at or controls that Windows; its password is readable; a program of yours changes the machine so that it can read the whole disk.
- **what the code does about it**: the screen is on no port (`system_files/usr/lib/bugos/python/bugos_windows_vm.py:820`); every change of a machine asks an administrator (`system_files/usr/share/polkit-1/rules.d/50-bugos-libvirt.rules:10`); the password goes to the secret store, and to the program that shows Windows through a pipe, never on a command line (`system_files/usr/lib/bugos/python/bugos_windows_vm.py:1157`).
- **what stays**: the machine is on a private network of this computer, and the certificate it shows there is its own, so it is not checked (`system_files/usr/lib/bugos/python/bugos_windows_vm.py:1129`).
- **result**: ok (X003 and X004 were fixed in the round before).

### 6.2 Android
- **who can reach it**: Android apps, in Waydroid's container.
- **what it trusts**: the two addresses of Waydroid's own images, over https, and the check that Waydroid does on them.
- **what could go wrong**: the part that runs as root takes an address or a folder from the caller; removing Android removes something else.
- **what the code does about it**: the helper knows two words and no other input (`system_files/usr/libexec/bugos-android-root:48`); what it removes in your folder has to be yours and may not be a link (`system_files/usr/libexec/bugos-android-root:193`).
- **what stays**: Waydroid runs a container with root's help on the same kernel; it is not a virtual machine.
- **result**: B155, B174, B175, B183 (fixed).

### 6.3 Your other games in Steam
- **who can reach it**: anything inside Steam's sandbox: a game, a mod, a web page in Steam.
- **what it trusts**: a number, and only when BugOS itself gave it to a game (`system_files/usr/lib/bugos/python/bugos_steam_shortcuts.py:1141`).
- **what could go wrong**: something in the sandbox starts a program of its own choice outside it.
- **what the code does about it**: the sandbox can only write a file with a number in one folder; the name of the file, its kind and its size are checked, links are not followed (`system_files/usr/lib/bugos/python/bugos_steam_shortcuts.py:994`), and what starts is the command that BugOS kept outside the sandbox.
  To say that the game has ended, BugOS writes one empty line to the pipe that the shortcut holds open: only to a pipe, never through a link and never waiting (`system_files/usr/lib/bugos/python/bugos_steam_shortcuts.py:1046`, `system_files/usr/lib/bugos/python/bugos_steam_shortcuts.py:1069`). When the other side of
  that pipe is gone (Stop in Steam), the game that belongs to that number is ended, and no other program.
- **abuse**: a mod can start your games again and again; the switch in Settings turns the whole door off.
- **result**: ok. B383 (fixed): Stop in Steam did not end such a game.

### 6.4 Developer setup, VS Code and the "dev" box
- **who can reach it**: an extension or a project that you open in VS Code.
- **what it trusts**: you: this is for people who program.
- **what could go wrong**: opening a project runs a command on the computer.
- **what the code does about it**: it is off until you turn it on. VS Code's terminal opens a shell on the computer, because the tools are there; it is a setting of the app, only set when there is none (`system_files/usr/libexec/bugos-vscode-host:8`). VS Code's own question whether you trust a project stays on.
- **what stays**: an extension of VS Code can do what you can do. The Flatpak of VS Code has that right from its maker too, and a Distrobox container shares your home folder.
- **result**: ok.

### 6.5 The Terminal
- **who can reach it**: a website from which you copy a command, a file with a strange name that you drop on the window, a program whose output you look at.
- **what it trusts**: nothing in what you paste, drop or print.
- **what could go wrong**: pasted text presses Enter by itself or closes the paste; a file name runs a command; output changes the title, the clipboard or a key, or keeps the window busy.
- **what the code does about it**: a paste of more than one line asks first (`system_files/usr/lib/bugos/python/bugos_terminal.py:1347`); control characters are taken out of what you paste (`system_files/usr/lib/bugos/python/bugos_terminal.py:1317`); a file name is put between quotes.
- **result**: B433, B449 (fixed): a paste could press Enter by itself in a shell that does not mark a paste, and a file name with a control character could run a command. B465 (fixed): nine bytes of output froze the window for seconds.

## 7. The system and how it is updated

### 7.1 System services that run as root
- **who can reach it**: nobody directly: they start by a clock, a change of a file, or at start-up.
- **what it trusts**: files that only root can write. Two read something of an account: who is signed in, and the game marker (only a file of the account itself counts: `system_files/usr/bin/bugos-game-mode:270`).
- **what could go wrong**: root writes through a link that an account made, or runs a program that an account can change.
- **what the code does about it**: every place that root writes is under `/etc`, `/var/lib/bugos` or `/run`, and root's (`system_files/usr/lib/tmpfiles.d/bugos-family.conf:4`); programs are started by their full path in `/usr`, which is read-only. The start-up menu is changed with `/boot` mounted for that service alone (`system_files/usr/lib/systemd/system/bugos-boot-menu.service:17`).
- **result**: ok (X016 was fixed in the round before); B151, B167, B187, B241, B243 (fixed).

### 7.2 Updates of BugOS
- **who can reach it**: whoever stands between you and GitHub, or has the account that publishes.
- **what it trusts**: one public key that is in the image, and a spare one next to it once the owner has made it (`build_files/system.sh:156`, `build_files/system.sh:158`).
- **what could go wrong**: another image is installed; an older one with known holes; an update without a signature.
- **what the code does about it**: rpm-ostree refuses an image for this address without a signature of that key. A computer that was installed from a stick starts with the address without that check and is moved to the signed one at its first update
  (`system_files/usr/bin/bugos-ondertekend:63`); until then https and GitHub's registry are the check. "Go back" to the version before is a choice in the start-up menu and in Settings.
- **what stays**: a signature does not say how old an image is, so whoever controls the registry could offer an older signed one. Whoever has the key and the account can publish anything: see 7.4.
- **result**: B171 (fixed): `latest` now moves only after the image is signed. X024 (fixed): with one key, a lost or leaked one had no way back; the spare key is the owner's to make. X021 (fixed for the normal version, open for the one for
  Nvidia): the images were built on a base that gets no updates any more, so an update of BugOS could lack weeks of Fedora's security updates.

### 7.3 The live stick and the installer
- **who can reach it**: whoever has the stick; whoever changes the download.
- **what it trusts**: the checksum next to the download; the exact version (sha256) of BugOS that it installs (`iso_live/src/build.sh:79`).
- **what could go wrong**: a changed stick; the installer takes another image from the internet; the wrong disk is erased.
- **what the code does about it**: what comes from the internet has to match that sha256, so a signature adds nothing there (`iso_live/src/build.sh:349`). The live system has one account without a password and nothing that listens on the network (4.1). The installer names the disk and asks before it erases.
- **what stays**: the checksum is on the same website as the download; the GitHub release has it too.
- **result**: B184, B185 (fixed).

### 7.4 Building and publishing (GitHub Actions)
- **who can reach it**: whoever can write in the repository; a changed action of someone else; a pull request.
- **what it trusts**: GitHub, Fedora's and Universal Blue's images and packages with their signatures.
- **what could go wrong**: a changed part of somebody else gets into the image or gets the key; the upload gives the password of the web host to another server.
- **what the code does about it**: every workflow starts by hand (or on a clock, on `main`), never for a pull request; each action is fixed to one exact version (`.github/workflows/build.yml:51`); the token can only read unless a job needs more; the signature of each image that is fetched is checked before it is used (`.github/workflows/build.yml:561`); every build brings Fedora's updates and says it when a
  security update did not get in (`build_files/updates.sh:89`); the key is only there in the step that signs, and a key that the computers do not know publishes nothing (`.github/workflows/build.yml:636`).
  Downloads of others have a fixed version and checksum. The upload to the web host uses https's certificate, or the server's own key with sftp (`.github/workflows/iso.yml:223`).
- **result**: X020, X023, X024 (fixed); X021 (fixed for the normal version, open for Nvidia); X017 was fixed in the round before.

### 7.5 The website and the download
- **who can reach it**: everyone.
- **what it trusts**: nothing: no forms, no accounts, no scripts of others.
- **what could go wrong**: a script is added to a page; the site is shown inside another; the download is swapped.
- **what the code does about it**: each page only runs its own scripts, by their fingerprint (`tools/website/build.py:84`); no framing, no folder lists, no hidden files (`tools/website/htaccess:6`). Nothing is loaded from others, no cookies.
- **abuse**: many downloads cost the owner traffic; that is for the web host.
- **result**: ok. HSTS and https are switched on in `site.json` once the host has a certificate.
