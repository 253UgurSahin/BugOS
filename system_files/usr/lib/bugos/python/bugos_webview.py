"""Qt's web view for pages from a network BugOS does not know (the sign-in page of a hotel, a train or a guest Wi-Fi).

This is no browser. The page may show itself and take what you type, and nothing more:
  - the profile is in memory: cookies and the cache are gone when the window closes;
  - only http and https; a link to a file, an app or a mail address does nothing, and no other program is started;
  - no downloads, no choosing of files, and no camera, microphone, location, notifications or screen;
  - a new window opens in the same window, and only after a click.

Import this before the QApplication is made: Qt WebEngine asks for that. Used by bugos-network-sign-in.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtGui import QAction
from PySide6.QtWebEngineCore import QWebEngineCertificateError, QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QMenu, QWidget

from bugos_ui import t, vraag_ja, vraag_tekst  # before bugos_shell, which needs it
from bugos_shell import VraagDialoog

SCHEMES = ("http", "https")
BLANK = ("about:blank", "about:srcdoc")   # an empty frame, or one the page fills itself
LONGEST = 1000   # characters of a page's own message

Setting = QWebEngineSettings.WebAttribute
OFF = (Setting.JavascriptCanOpenWindows, Setting.JavascriptCanAccessClipboard, Setting.PluginsEnabled,
       Setting.PdfViewerEnabled, Setting.FullScreenSupportEnabled, Setting.ScreenCaptureEnabled,
       Setting.NavigateOnDropEnabled, Setting.LocalContentCanAccessFileUrls, Setting.HyperlinkAuditingEnabled,
       Setting.ErrorPageEnabled)


def allowed(url: QUrl) -> bool:
    """May the window go to this address?"""
    return url.scheme().lower() in SCHEMES or url.toString() in BLANK


def new_profile(parent, languages: str = "") -> QWebEngineProfile:
    """A profile without a name: off the record, all in memory. languages: for Accept-Language."""
    profile = QWebEngineProfile(parent)
    if languages:
        profile.setHttpAcceptLanguage(languages)
    settings = profile.settings()
    for what in OFF:
        settings.setAttribute(what, False)
    settings.setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.DisallowUnknownUrlSchemes)
    profile.downloadRequested.connect(refuse)
    return profile


def refuse(download) -> None:
    download.cancel()
    if isinstance(download.page(), Page):
        download.page().download_refused.emit()


class Page(QWebEnginePage):
    """One page with the rules above. view: the web view it is in; new_page() gives the page for a new window."""

    download_refused = Signal()

    def __init__(self, profile: QWebEngineProfile, view: QWidget, new_page):
        super().__init__(profile, view)
        self.new_page = new_page
        self.permissionRequested.connect(lambda asked: asked.deny())
        self.certificateError.connect(self.certificate)

    def acceptNavigationRequest(self, url, _kind, _main) -> bool:  # noqa: N802
        return allowed(url)

    def createWindow(self, _kind):  # noqa: N802
        return self.new_page()

    def chooseFiles(self, _mode, _old, _types) -> list[str]:  # noqa: N802
        return []

    def javaScriptConsoleMessage(self, *_message) -> None:  # noqa: N802
        """A page's notes to its maker do not belong in the journal."""

    # What a page asks or says itself: a BugOS question with the name of the site above it.
    def javaScriptAlert(self, site, text) -> None:  # noqa: N802
        d = VraagDialoog(self.parent(), site.host(), text[:LONGEST], t("OK", "OK"))
        d.nee.hide()
        d.exec()
        d.deleteLater()

    def javaScriptConfirm(self, site, text) -> bool:  # noqa: N802
        return vraag_ja(self.parent(), site.host(), text[:LONGEST], t("OK", "OK"))

    def javaScriptPrompt(self, site, text, default):  # noqa: N802
        answer = vraag_tekst(self.parent(), site.host(), text[:LONGEST], default)
        return answer is not None, answer or ""

    def certificate(self, error: QWebEngineCertificateError) -> None:
        """Networks like these often have a sign-in page with a certificate that is not valid. Without this question you
        could not sign in at all."""
        if not error.isOverridable() or not error.isMainFrame():
            error.rejectCertificate()
            return
        error = QWebEngineCertificateError(error)
        error.defer()   # the answer comes later; the page waits

        def ask() -> None:
            if vraag_ja(self.parent(), t("Doorgaan naar {}?", "Continue to {}?").format(error.url().host()),
                        t("Het certificaat van deze site is niet geldig. Anderen op dit netwerk kunnen misschien meelezen.",
                          "This site's certificate isn't valid. Others on this network might be able to read what you "
                          "type."),
                        t("Doorgaan", "Continue"), enter_is_nee=True):
                error.acceptCertificate()
            else:
                error.rejectCertificate()
        QTimer.singleShot(0, self, ask)


class View(QWebEngineView):
    """The page on screen, with a menu for text only (Qt's own offers saving and the page source)."""

    def __init__(self, profile: QWebEngineProfile, new_page):
        super().__init__()
        self.setPage(Page(profile, self, new_page))
        self.setAcceptDrops(False)

    def address(self) -> str:
        """Where the page really is: without 'bank.example@' in front, and a name in another script stays xn--."""
        url = self.url()
        url.setUserInfo(None)   # none at all; with "" the @ stays
        return url.toEncoded().data().decode("ascii", "replace")

    def menu(self) -> QMenu:
        asked = self.lastContextMenuRequest()
        typing = asked is not None and asked.isContentEditable()
        chosen = bool(asked is not None and asked.selectedText())
        menu = QMenu(self)
        do = QWebEnginePage.WebAction
        for text, what, usable, shown in (
                (t("Knippen", "Cut"), do.Cut, chosen, typing),
                (t("Kopiëren", "Copy"), do.Copy, chosen, typing or chosen),
                (t("Plakken", "Paste"), do.Paste, True, typing),
                (t("Alles selecteren", "Select all"), do.SelectAll, True, typing or chosen)):
            if shown:
                action = QAction(text, menu)
                action.setEnabled(usable)
                action.triggered.connect(lambda _on=False, w=what: self.page().triggerAction(w))
                menu.addAction(action)
        return menu

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = self.menu()
        if menu.actions():
            menu.exec(event.globalPos())
        menu.deleteLater()
