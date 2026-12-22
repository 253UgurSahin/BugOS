"""The window of bugos-network-sign-in: the sign-in page of a network, its address, and nothing else.

The page comes from a network BugOS does not know, so the web view (bugos_webview) keeps nothing and lets it do nothing
but be a page. The window asks NetworkManager every few seconds whether the computer is online, and then closes.
"""
from __future__ import annotations

import os
import sys
import syslog

try:
    import bugos_webview   # first: before the QApplication, as Qt asks, and before bugos_shell (its factory there)
except ImportError as error:   # no web view: the program opens the browser instead; --preview goes without
    bugos_webview = None
    syslog.syslog(syslog.LOG_WARNING, f"no web view: {error}")

from PySide6.QtCore import QLocale, QProcess, QProcessEnvironment, QTimer, QUrl
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QStackedWidget, QVBoxLayout, QWidget

from bugos_settings_onderdelen import BetaBadge
from bugos_shell import Melding, ronde_knop
from bugos_ui import Voortgang, maak_app, px, t, uitvoeren

NAME = "bugos-network-sign-in"
CHECK_EVERY = 4000   # ms
ONLINE_SHOWS = 3000  # ms that "You're online." stays before the window closes


class SignIn(QWidget):
    """address: where the page starts. new_view(new_page): makes a web view (None: a window without a page, for
    --preview); new_page() makes the page of a window that a page opens."""

    def __init__(self, address: str, new_view=None):
        super().__init__()
        self.new_view = new_view
        self.is_online = False
        self.setWindowTitle(t("Aanmelden bij netwerk", "Network sign-in"))
        self.resize(px(960), px(720))
        self.setMinimumSize(px(420), px(360))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(px(12), px(8), px(12), px(4))
        bar.setSpacing(px(8))
        self.back = ronde_knop("links", t("Terug", "Back"))
        self.back.clicked.connect(self.go_back)
        self.again = ronde_knop("verversen", t("Opnieuw laden", "Reload"))
        self.again.clicked.connect(self.reload)
        self.address = QLineEdit(address)
        self.address.setReadOnly(True)
        self.address.setAccessibleName(t("Adres", "Address"))
        bar.addWidget(self.back)
        bar.addWidget(self.again)
        bar.addWidget(self.address, 1)
        bar.addWidget(BetaBadge())
        lay.addLayout(bar)
        self.progress = Voortgang()
        self.progress.setAccessibleName(t("Laden", "Loading"))
        stays = self.progress.sizePolicy()
        stays.setRetainSizeWhenHidden(True)   # the page does not jump up and down
        self.progress.setSizePolicy(stays)
        self.progress.hide()
        lay.addWidget(self.progress)
        self.message = Melding()
        beside = QHBoxLayout()
        beside.setContentsMargins(px(12), px(2), px(12), px(4))
        beside.addWidget(self.message)
        lay.addLayout(beside)
        self.pages = QStackedWidget()   # the page, and on top of it the windows that were opened from it
        lay.addWidget(self.pages, 1)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Back), self, activated=self.go_back)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Refresh), self, activated=self.reload)

        self.nmcli = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("LC_ALL", "C")
        self.nmcli.setProcessEnvironment(environment)
        self.nmcli.finished.connect(self.checked)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        if new_view is not None:
            self.new_page().load(QUrl(address))
            self.timer.start(CHECK_EVERY)
        self.update_bar()

    # ------------------------------------------------------------------------------------------------ the pages ---
    def new_page(self):
        view = self.new_view(self.new_page)
        page = view.page()
        page.urlChanged.connect(self.update_bar)
        page.loadingChanged.connect(lambda info, v=view: self.loading(v, info))
        page.renderProcessTerminated.connect(lambda how, code, v=view: self.failed(v, f"page process: {how} {code}"))
        page.windowCloseRequested.connect(lambda v=view: self.close_page(v))
        page.download_refused.connect(self.no_download)
        page.loadProgress.connect(lambda done, v=view: self.progressed(v, done))
        self.pages.addWidget(view)
        self.pages.setCurrentWidget(view)
        view.setFocus()
        return page

    def close_page(self, view) -> None:
        """A window that a page opened is done (a sign-in with another account, terms to read)."""
        if self.pages.count() > 1:
            self.pages.removeWidget(view)
            view.deleteLater()
            self.pages.currentWidget().setFocus()
            self.progress.hide()
            self.quiet()
            self.update_bar()

    def go_back(self) -> None:
        view = self.pages.currentWidget()
        if view is not None and view.history().canGoBack():
            view.back()
        elif view is not None:
            self.close_page(view)

    def reload(self) -> None:
        if self.pages.currentWidget() is not None:
            self.pages.currentWidget().reload()

    def update_bar(self, *_url) -> None:
        view = self.pages.currentWidget()
        self.back.setEnabled(view is not None and (view.history().canGoBack() or self.pages.count() > 1))
        if view is not None:
            self.address.setText(view.address())
            self.address.setCursorPosition(0)

    def progressed(self, view, done: int) -> None:
        if view is self.pages.currentWidget():
            self.progress.setValue(done)
            self.progress.setVisible(done < 100 and not self.is_online)

    def quiet(self) -> None:
        """No message any more; "You're online." stays until the window closes, whatever the page still does."""
        if not self.is_online:
            self.message.hide()

    def loading(self, view, info) -> None:
        status = info.LoadStatus
        if info.status() == status.LoadStartedStatus and view is self.pages.currentWidget():
            self.quiet()
        elif info.status() == status.LoadFailedStatus:
            self.failed(view, info.errorString())
        self.update_bar()

    def failed(self, view, why: str) -> None:
        syslog.syslog(syslog.LOG_WARNING, f"a page did not open: {why}")
        if view is self.pages.currentWidget() and not self.is_online:
            self.message.toon(t("Kan deze pagina niet openen.", "Can't open this page."), "fout",
                              t("Opnieuw proberen", "Try again"), self.reload, seconden=0)

    def no_download(self) -> None:
        if not self.is_online:
            self.message.toon(t("Downloaden kan hier niet.", "Downloads aren't available here."), "fout")

    # ------------------------------------------------------------------------------------------- the connection ---
    def check(self) -> None:
        if self.nmcli.state() == QProcess.ProcessState.NotRunning:
            self.nmcli.start("nmcli", ["-t", "networking", "connectivity", "check"])

    def checked(self) -> None:
        if "full" in bytes(self.nmcli.readAllStandardOutput().data()).decode("utf-8", "replace").split():
            self.online()

    def online(self) -> None:
        self.is_online = True
        self.timer.stop()
        self.progress.hide()
        self.message.toon(t("Je bent online.", "You're online."), "goed", seconden=0)
        QTimer.singleShot(ONLINE_SHOWS, self, self.close)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        if self.nmcli.state() != QProcess.ProcessState.NotRunning:
            self.nmcli.kill()
            self.nmcli.waitForFinished(1000)
        super().closeEvent(event)


def languages() -> str:
    """Your languages for the page (Accept-Language): 'nl-NL,nl;q=0.9,en;q=0.8'."""
    names = list(dict.fromkeys([n for n in QLocale.system().uiLanguages()[:4] if n != "C"] + ["en"]))
    return ",".join(name if i == 0 else f"{name};q={1 - i / 10:.1f}" for i, name in enumerate(names))


def run(address: str, preview: bool = False) -> int:
    if preview:
        app = maak_app(NAME, NAME, sys.argv[:1])
        return uitvoeren(app, SignIn(address))
    if bugos_webview is None:
        return 1
    app = maak_app(NAME, NAME, sys.argv[:1], een_keer=True)
    profile = bugos_webview.new_profile(app, languages())
    code = uitvoeren(app, SignIn(address, lambda new_page: bugos_webview.View(profile, new_page)))
    sys.stdout.flush()
    os._exit(code)   # the window is closed: how Chromium goes away after that is not an error
