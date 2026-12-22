#!/usr/bin/env python3
"""Test of 'Network sign-in' (bugos-network-sign-in): the sign-in page of a hotel network, without a browser.

Everywhere (also where Python has no web view, as on GitHub):
  - the page starts at the address NetworkManager checks with, and only at an http address;
  - when the window cannot start, the page opens in the default browser, as before;
  - NetworkManager says 'full': "You're online.", and the window closes by itself.

With Qt's web view (in the BugOS image: tools/test_image.sh runs this with --web, and then it has to be there), against a
small web server on this computer that plays the hotel:
  - the redirect to the hotel's page, its cookie and its form (a POST) work, and the address shows where the page is;
  - a link that opens a new window opens in the same window; Back and the page's own 'Close' go back;
  - a download, a file:/// link, a link to an app and the location are refused; nothing starts another program;
  - a page that does not open says so, and Try again works; a certificate that is not valid is a question;
  - the real program signs in, says goodbye by itself, and leaves nothing in the home folder.

Nothing on your computer changes. Usage:  python3 tools/test_network_sign_in.py [--web]
"""
from __future__ import annotations

import http.server
import importlib.machinery
import importlib.util
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYS = ROOT / "system_files"
PROGRAM = SYS / "usr/bin/bugos-network-sign-in"
TMP = Path(tempfile.mkdtemp(prefix="bugos-network-sign-in-"))
HOME, BIN = TMP / "home", TMP / "bin"
HOME.mkdir()
BIN.mkdir()
(TMP / "run").mkdir(mode=0o700)
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_CACHE_HOME=str(HOME / ".cache"),
                  XDG_DATA_HOME=str(HOME / ".local/share"), XDG_RUNTIME_DIR=str(TMP / "run"), LC_ALL="C.UTF-8",
                  LANG="C.UTF-8", QT_QPA_PLATFORM="offscreen", BUGOS_PYTHON=str(SYS / "usr/lib/bugos/python"),
                  BUGOS_MEERDERE="1", PATH=f"{BIN}:{os.environ.get('PATH', '/usr/bin')}", PYTHONDONTWRITEBYTECODE="1",
                  QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu")
os.environ.pop("LANGUAGE", None)
sys.dont_write_bytecode = True
sys.path.insert(0, os.environ["BUGOS_PYTHON"])
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


def script(name: str, text: str) -> None:
    (BIN / name).write_text("#!/bin/sh\n" + text)
    (BIN / name).chmod(0o755)


# What the program asks of the computer: NetworkManager's word and its check address, and the default browser.
WORD, OPENED = TMP / "word", TMP / "opened"
WORD.write_text("portal\n")
script("nmcli", f'[ "$*" = "-t networking connectivity check" ] && cat "{WORD}"\n')
script("xdg-open", f'echo "$*" >>"{OPENED}"\n')


def nm_address(address: str) -> None:
    script("busctl", f"echo '{json.dumps({'type': 's', 'data': address})}'\n")


def opened() -> list[str]:
    return OPENED.read_text().splitlines() if OPENED.exists() else []


loader = importlib.machinery.SourceFileLoader("network_sign_in_program", str(PROGRAM))
program = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(program)

# ------------------------------------------------------------------------------------- where the page starts ---
nm_address("http://check.example/hotspot.txt")
check(program.check_address() == "http://check.example/hotspot.txt",
      f"the page starts at the address NetworkManager checks with ({program.check_address()})")
nm_address("https://check.example/")
check(program.check_address() == program.FEDORA and program.FEDORA.startswith("http://"),
      "an https address cannot be answered by the network: Fedora's own http address")
script("busctl", "exit 1\n")
check(program.check_address() == program.FEDORA, "NetworkManager does not answer: Fedora's own address")

# --------------------------------------------------------------------------- the web view cannot start: xdg-open ---
nm_address("http://check.example/hotspot.txt")
codes: list[int] = []
program.subprocess = types.SimpleNamespace(run=lambda cmd, **_k: subprocess.CompletedProcess(cmd, codes.pop(0)))
_started: list = []
program.start = lambda *cmd: _started.append(cmd)
codes[:] = [0]
program.main([])
check(_started == [], "you closed the window: nothing else opens")
codes[:] = [-6]   # Chromium aborts: no sandbox, no graphics
program.main([])
check(_started == [("xdg-open", "http://check.example/hotspot.txt")],
      f"the window could not start: the page opens in the default browser ({_started})")

try:
    from PySide6 import QtWebEngineWidgets  # noqa: F401
    WEB = True
except ImportError:
    WEB = False
# The same with the real program: Chromium really stops there as root with its sandbox on, or the web view is not there.
if not WEB or os.geteuid() == 0:
    environment = {k: v for k, v in os.environ.items() if k != "QTWEBENGINE_DISABLE_SANDBOX"}
    ended = subprocess.run([sys.executable, str(PROGRAM)], env=environment, timeout=60, capture_output=True, text=True)
    deadline = time.monotonic() + 5
    while not opened() and time.monotonic() < deadline:
        time.sleep(0.05)
    check(ended.returncode == 0 and opened() == ["http://check.example/hotspot.txt"],
          f"the real program without a web view: the page opens in the default browser ({ended.returncode}, {opened()})")
    OPENED.unlink(missing_ok=True)

# ------------------------------------------------------------------------------------------------- the window ---
if WEB and os.geteuid() == 0:
    os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"   # Chromium has no sandbox for root (a test in a container)
import bugos_network_sign_in as sign_in  # noqa: E402  before the QApplication

bugos_webview = sign_in.bugos_webview
import bugos_ui  # noqa: E402
from PySide6.QtCore import QPoint, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

app = bugos_ui.maak_app(sign_in.NAME, sign_in.NAME, [sys.argv[0]])


def until(condition, seconds: float = 15.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return bool(condition())


check(sign_in.languages().startswith("en") and "q=1" not in sign_in.languages(),
      f"the page hears which languages you read ({sign_in.languages()})")
sign_in.CHECK_EVERY, sign_in.ONLINE_SHOWS = 100, 700
window = sign_in.SignIn("http://check.example/")
window.show()
check(window.windowTitle() == "Network sign-in" and window.address.isReadOnly() and not window.back.isEnabled(),
      "the window shows the address, and you cannot change it")
window.check()
until(lambda: window.nmcli.state() == window.nmcli.ProcessState.NotRunning)
check(window.message.isHidden() and window.isVisible(), "NetworkManager says 'portal': the window stays")
WORD.write_text("Warning: nmcli and NetworkManager versions don't match.\nfull\n")
window.check()
check(until(lambda: window.message.isVisible()) and window.message.tekst.text() == "You're online.",
      f"NetworkManager says 'full': {window.message.tekst.text()!r}")
check(until(lambda: not window.isVisible(), 5), "and the window closes by itself")
window.deleteLater()
WORD.write_text("portal\n")

if not WEB:
    if "--web" in sys.argv:
        check(False, "Python has Qt's web view (PySide6 QtWebEngine)")
    else:
        print("(no web view in this Python: the pages themselves are tested in the BugOS image)")
    shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n{failures} failed.")
    sys.exit(1 if failures else 0)

# =================================================================================== with a page: the hotel ===
seen: list[tuple[str, str, str]] = []   # (method, path, cookie or body)

WELCOME = """<!doctype html><title>Hotel</title><style>body{font:20px sans-serif} a,button,input{display:block;margin:8px}</style>
<form method=post action=/sign-in><input name=room id=room><button id=go>Connect</button></form>
<a id=terms href=/terms target=_blank>Terms</a> <a id=voucher href=/voucher>Voucher</a>
<a id=file href="file:///etc/hostname">File</a> <a id=other href="example-app://open">App</a>
<a id=mail href="mailto:desk@hotel.example">Mail</a> <input type=file id=upload>
<script>
navigator.geolocation.getCurrentPosition(() => fetch('/seen?place=given'), e => fetch('/seen?place=' + e.code));
Notification.requestPermission().then(a => fetch('/seen?notify=' + a));
window.open('/terms');
</script>"""


class Hotel(http.server.BaseHTTPRequestHandler):
    signed_in = False

    def answer(self, code: int, text: str = "", **headers: str) -> None:
        self.send_response(code)
        for name, value in {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(text.encode())),
                            **{n.replace("_", "-"): v for n, v in headers.items()}}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(text.encode())

    def do_GET(self) -> None:  # noqa: N802
        seen.append(("GET", self.path, self.headers.get("Cookie") or ""))
        path = self.path.split("?")[0]
        if path == "/check":   # what NetworkManager asks for: every address leads to the hotel's page
            self.answer(200, "OK") if Hotel.signed_in else self.answer(302, Location="/welcome", Set_Cookie="guest=7")
        elif path == "/auto":   # a page that signs in without a person, for the run of the real program
            self.answer(200, WELCOME + "<script>room.value = '12'; document.forms[0].submit()</script>", Set_Cookie="guest=7")
        elif path == "/welcome":
            self.answer(200, WELCOME)
        elif path == "/terms":
            self.answer(200, "<title>Terms</title><button id=close onclick='window.close()'>Close</button>")
        elif path == "/voucher":
            self.answer(200, "voucher", Content_Disposition="attachment; filename=voucher.exe")
        elif path == "/done":
            self.answer(200, "<title>Welcome</title>You are signed in")
        else:
            self.answer(204)

    def do_POST(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        seen.append(("POST", self.path, body))
        if "guest=7" in (self.headers.get("Cookie") or "") and "room=12" in body:
            Hotel.signed_in = True
            WORD.write_text("full\n")
            self.answer(303, Location="/done")
        else:
            self.answer(403, "no")

    def log_message(self, *_a) -> None:
        pass


def serve(port: int = 0, certificate: Path | None = None) -> http.server.ThreadingHTTPServer:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Hotel)
    if certificate is not None:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


hotel = serve()
BASE = f"http://127.0.0.1:{hotel.server_port}"
profile = bugos_webview.new_profile(app, "nl-NL,nl;q=0.9")
check(profile.isOffTheRecord(), "the profile is off the record")
sign_in.ONLINE_SHOWS = 1500
window = sign_in.SignIn(BASE + "/check", lambda new_page: bugos_webview.View(profile, new_page))
window.timer.stop()   # asked by hand below, so the page stays until the checks are done
window.show()


def js(code: str):
    answer: list = []
    window.pages.currentWidget().page().runJavaScript(code, 0, answer.append)
    until(lambda: answer, 5)
    return answer[0] if answer else None


def click(name: str) -> None:
    """A real click on something in the page."""
    x, y = json.loads(js(f"(() => {{const r = document.getElementById('{name}').getBoundingClientRect();"
                         "return JSON.stringify([r.x + r.width / 2, r.y + r.height / 2])})()"))
    QTest.mouseClick(window.pages.currentWidget().focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(int(x), int(y)))


def at(path: str) -> bool:
    return window.address.text() == BASE + path


def loaded(path: str) -> bool:
    """The page is there and drawn: Chromium throws away a click on a page that it has not drawn yet."""
    return at(path) and js("document.readyState === 'complete' && "
                           "performance.getEntriesByName('first-contentful-paint').length > 0") is True


check(until(lambda: loaded("/welcome")), f"the hotel's page opens, and the address says where it is ({window.address.text()})")
check(until(lambda: {"/seen?place=1", "/seen?notify=denied"} <= {p for _m, p, _b in seen}),
      f"the page asks for the location and notifications: refused ({[p for _m, p, _b in seen if p.startswith('/seen')]})")

check(window.pages.count() == 1 and window.progress.isHidden(), "a window that opens without a click is blocked")

# What a page says or asks itself: a BugOS question with the name of the site above it.
said: list = []


def answer_dialog(button: str):
    """Press a button of the question that opens, and write down what it said."""
    def press() -> None:
        d = app.activeModalWidget()
        if d is None:
            QTimer.singleShot(50, press)
            return
        said.append((d.windowTitle(), d.uitleg.text(), not d.nee.isHidden()))
        if d.veld is not None:
            d.veld.setText("77")
        getattr(d, button).click()
    QTimer.singleShot(50, press)


for code, button, wanted in (("alert('Room 12?')", "ja", None), ("confirm('Sure?')", "ja", True), ("confirm('Sure?')", "nee", False),
                             ("prompt('Code?', '1')", "ja", "77"), ("prompt('Code?', '1')", "nee", None)):
    answer_dialog(button)
    got = js(f"JSON.stringify([{code}])")
    check(got is not None and json.loads(got) == [wanted] and said[-1] == ("127.0.0.1", code.split("'")[1], "alert" not in code),
          f"the page's own {code.split('(')[0]}: {said[-1:]}, the page hears {got}")

# The menu of a text field and of a text; no saving and no page source.
menus: list = []


def close_menu() -> None:
    menu = app.activePopupWidget()
    if menu is not None:
        menus.append([a.text() for a in menu.actions()])
        menu.close()


looking = QTimer()
looking.timeout.connect(close_menu)
looking.start(50)
QTest.mouseClick(window.pages.currentWidget().focusProxy(), Qt.MouseButton.RightButton, pos=QPoint(500, 500))
until(lambda: False, 0.4)
where = json.loads(js("(() => {const r = room.getBoundingClientRect(); return JSON.stringify([r.x + 9, r.y + 9])})()"))
QTest.mouseClick(window.pages.currentWidget().focusProxy(), Qt.MouseButton.RightButton, pos=QPoint(*map(int, where)))
check(until(lambda: menus, 5) and menus == [["Cut", "Copy", "Paste", "Select all"]],
      f"right click: a text menu in a field, none next to it ({menus})")
looking.stop()

# A new window opens in this one, and Back or the page itself goes back to what you typed.
js("room.value = '12'")
click("terms")
check(until(lambda: loaded("/terms")) and window.pages.count() == 2 and window.back.isEnabled(),
      f"a link that opens a new window opens in the same window ({window.pages.count()}, {window.address.text()})")
window.back.click()
check(until(lambda: at("/welcome")) and window.pages.count() == 1 and js("room.value") == "12" and not window.back.isEnabled(),
      f"Back: the hotel's page again, with what you typed ({js('room.value')!r})")
click("terms")
until(lambda: loaded("/terms"))
click("close")
check(until(lambda: at("/welcome")) and window.pages.count() == 1, "the new window closes itself: back to the hotel's page")

# What a page may not do.
click("voucher")
check(until(lambda: window.message.isVisible()) and window.message.tekst.text() == "Downloads aren't available here."
      and at("/welcome"), f"a download: {window.message.tekst.text()!r}")
for name in ("file", "other", "mail"):
    click(name)
    until(lambda: False, 0.6)
    check(at("/welcome") and js("document.title") == "Hotel" and window.pages.count() == 1, f"a link to {name}: nothing happens")
click("upload")
until(lambda: False, 0.6)
check(len([w for w in app.topLevelWidgets() if w.isVisible()]) == 1 and js("upload.files.length") == 0, "no choosing of files")
check(opened() == [], f"nothing started another program ({opened()})")
page = window.pages.currentWidget().page()
check(not page.acceptNavigationRequest(QUrl("file:///etc/passwd"), page.NavigationType.NavigationTypeTyped, True)
      and page.acceptNavigationRequest(QUrl("https://hotel.example/"), page.NavigationType.NavigationTypeTyped, True)
      and page.acceptNavigationRequest(QUrl("about:blank"), page.NavigationType.NavigationTypeOther, False),
      "only http, https and an empty frame")

# The form: a POST with the cookie, a redirect, and then NetworkManager is online.
click("go")
check(until(lambda: loaded("/done")) and ("POST", "/sign-in", "room=12") in seen,
      f"the form with the hotel's cookie: signed in ({window.address.text()})")
window.check()
until(lambda: window.message.isVisible())
window.again.click()
until(lambda: False, 0.5)
check(window.message.isVisible() and window.message.tekst.text() == "You're online." and window.progress.isHidden()
      and until(lambda: not window.isVisible(), 6), "online: the window says so, also when the page still loads, and closes by itself")
for view in [window.pages.widget(i) for i in range(window.pages.count())]:
    view.deleteLater()
window.deleteLater()
WORD.write_text("portal\n")
Hotel.signed_in = False

# A page that does not open, and Try again.
port = hotel.server_port
hotel.shutdown()
hotel.server_close()
window = sign_in.SignIn(BASE + "/welcome", lambda new_page: bugos_webview.View(profile, new_page))
window.timer.stop()
window.show()
check(until(lambda: window.message.isVisible()) and window.message.tekst.text() == "Can't open this page."
      and window.message.knop.text() == "Try again", f"a page that does not open: {window.message.tekst.text()!r}")
hotel = serve(port)
window.message.knop.click()
check(until(lambda: loaded("/welcome") and js("document.title") == "Hotel") and window.message.isHidden(), "Try again: the page opens")
window.pages.currentWidget().load(QUrl(f"http://www.bank.example@127.0.0.1:{port}/terms"))
check(until(lambda: loaded("/terms")), f"an address that looks like another site shows the real one ({window.address.text()})")

# A certificate that is not valid: a question, and the page waits for it.
pem = TMP / "hotel.pem"
made = subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=hotel.example",
                       "-keyout", str(TMP / "key"), "-out", str(TMP / "crt")], capture_output=True) \
    if shutil.which("openssl") else None
if made is not None and made.returncode == 0:
    pem.write_text((TMP / "key").read_text() + (TMP / "crt").read_text())
    secure = serve(certificate=pem)
    asked: list = []
    for answer in (False, True):
        bugos_webview.vraag_ja = lambda _p, title, text, *_a, **_k: asked.append((title, text)) or answer
        window.pages.currentWidget().load(QUrl(f"https://127.0.0.1:{secure.server_port}/done"))
        until(lambda: len(asked) == (2 if answer else 1), 10)
        until(lambda: js("document.title") == "Welcome" if answer else window.message.isVisible(), 5)
        check(len(asked) == (2 if answer else 1) and asked[-1][0] == "Continue to 127.0.0.1?"
              and (js("document.title") == "Welcome") is answer,
              f"a certificate that is not valid: the question {asked[-1:]}, {'Continue' if answer else 'Cancel'}: "
              f"the page {'opens' if answer else 'stays away'}")
else:
    print("(no openssl here: the certificate question is not tested)")
window.close()
for view in [window.pages.widget(i) for i in range(window.pages.count())]:
    view.deleteLater()
window.deleteLater()
until(lambda: False, 0.3)

# ----------------------------------------------------------------------------------- the real program, by itself ---
before = {str(p.relative_to(HOME)) for p in HOME.rglob("*") if p.is_file()}
nm_address(BASE + "/auto")
ended = subprocess.run([sys.executable, str(PROGRAM)], timeout=90, capture_output=True, text=True)
check(ended.returncode == 0 and Hotel.signed_in and opened() == [],
      f"the real program: signed in, closed by itself, no browser ({ended.returncode}, {opened()}, {ended.stderr[-200:]!r})")
left = sorted({str(p.relative_to(HOME)) for p in HOME.rglob("*") if p.is_file()} - before)
check(not left, f"it leaves nothing in the home folder ({left[:5]})")
hotel.shutdown()
QTimer.singleShot(0, app.quit)
app.exec()
print(f"\n{failures} failed.")
sys.stdout.flush()
shutil.rmtree(TMP, ignore_errors=True)
os._exit(1 if failures else 0)   # not through Python's end: Chromium goes away in its own order
