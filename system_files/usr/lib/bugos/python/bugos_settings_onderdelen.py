"""BugOS Instellingen: wat alle pagina's delen. Werk op de achtergrond, de stijl, de kleine
onderdelen (keuzes, schuifbalken, menu's), Blad (een pagina) en de dialogen om iets te kiezen.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager, suppress
from functools import cache

from bugos_base import log_error
from bugos_ui import (Groep, K, Chip, FilterList, Knop, Pagina, Rij, Schuif, StreepKnop, Venster, Zoekveld, button_text, for_once,
                      kde_instelling, label, lijn_icoon, ronde_knop, px, schaal_css, schermmaat, t, thread_run, zoeksleutel)
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QBoxLayout, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout, QLayout,
    QLineEdit, QListWidgetItem, QMenu, QPushButton, QSlider, QVBoxLayout, QWidget,
)
from shiboken6 import isValid


# ============================================================ achtergrond ===

class Answers(QObject):
    """Brings the answer of work in the background to the page or dialog that asked for it, if that is still there. There is one,
    and it never goes away: a messenger that belonged to the dialog was thrown away while the other thread used it, when the
    dialog closed just as its answer was ready, and that took the whole program down (B424)."""
    ready = Signal(int, object)

    def __init__(self):
        super().__init__()
        self.asked: dict[int, tuple] = {}   # what is not ready yet: who asked, what to do with the answer, the work
        self.last = 0
        self.wrong: set[tuple] = set()
        self.ready.connect(self.deliver, Qt.ConnectionType.QueuedConnection)

    def expect(self, owner: QObject, done, work) -> int:
        self.last += 1
        self.asked[self.last] = (owner, done, work)
        return self.last

    def do(self, number: int) -> None:
        """In the other thread. That keeps nothing: a widget must not end its life there."""
        try:
            answer = self.asked[number][2]()
        except BaseException as e:  # noqa: BLE001  a setting that does not work never takes the window down
            answer = None
            self.log(self.asked[number][2], e)
        with suppress(RuntimeError):   # the program is closing
            self.ready.emit(number, answer)

    def log(self, work, e: BaseException) -> None:
        """Once: a page that is open reads again every few seconds."""
        name = f"{getattr(work, '__module__', '')}.{getattr(work, '__qualname__', work)}"
        if (name, str(e)) not in self.wrong:
            self.wrong.add((name, str(e)))
            log_error(f"{name} went wrong")

    def deliver(self, number: int, answer) -> None:
        owner, done, _work = self.asked.pop(number)
        if isValid(owner):
            done(answer)


@cache
def answers() -> Answers:
    return Answers()   # (made in the thread of the windows, by the first that asks something)


# in_order(): what still waits, by page and by place in the code, while the same change is being saved.
_waiting: dict[tuple, list[int]] = {}
_waiting_lock = threading.Lock()


class Klusje(QRunnable):
    def __init__(self, number: int, place: tuple | None = None):
        super().__init__()
        self.number, self.place = number, place

    @thread_run
    def run(self) -> None:
        while self.number:
            answers().do(self.number)
            self.number = self.next()

    def next(self) -> int:
        with _waiting_lock:
            if _waiting.get(self.place):
                return _waiting[self.place].pop(0)
            _waiting.pop(self.place, None)
            return 0


def _start(job: Klusje) -> None:
    """These jobs wait for other programs, and need no processor for that. Qt runs as many as the processor has threads: with two
    of them, looking for updates and for networks kept every other page empty (B423)."""
    pool = QThreadPool.globalInstance()
    pool.setMaxThreadCount(max(16, pool.maxThreadCount()))
    pool.start(job)


def still_reading(page: QWidget) -> bool:
    """Is there work in the background for this page, or for a part of it, that is not ready yet?"""
    for owner, _done, _work in list(answers().asked.values()):
        while owner is not None and owner is not page and isValid(owner):
            owner = owner.parent()
        if owner is page:
            return True
    return False


def run_dialog(dialog: QDialog) -> int:
    """exec() a dialog made for one question, and delete it once the caller is done with it (when control is back
    in the event loop). A closed dialog with a parent otherwise stays in memory, hidden, for as long as Settings is
    open: one more for every time it was opened."""
    try:
        return dialog.exec()
    finally:
        if isinstance(dialog, QObject):   # (tests hand in plain stand-ins)
            dialog.deleteLater()


def op_achtergrond(ouder: QObject, werk, klaar) -> None:
    """Doe iets traags (wifi zoeken, bluetooth vragen) zonder dat het venster vastloopt. (A setting that you can change twice
    in a moment: in_order. Something that takes minutes: in_own_thread.)"""
    if getattr(ouder, "_reading", False):
        klaar = ouder.busy_with("read", klaar)
    _start(Klusje(answers().expect(ouder, klaar, werk)))


def in_order(ouder: QObject, werk, klaar) -> None:
    """op_achtergrond for a change: made again before it is saved, it waits for the one before it. Side by side the older one
    could be saved last, with an arrow key held down on a choice or a double click on a switch (B480)."""
    if isinstance(ouder, Blad):
        klaar = ouder.busy_with("save", klaar)
    place, number = (id(ouder), werk.__code__), answers().expect(ouder, klaar, werk)
    with _waiting_lock:
        if place in _waiting:
            _waiting[place].append(number)
            return
        _waiting[place] = []
    _start(Klusje(number, place))


def in_own_thread(ouder: QObject, werk, klaar) -> None:
    """op_achtergrond for what can take minutes: it keeps no place in the queue of the short jobs, and Settings does not wait
    for it when it closes."""
    threading.Thread(target=answers().do, args=(answers().expect(ouder, klaar, werk),), daemon=True).start()


def tegelijk(*werk) -> tuple:
    """Doe een paar dingen die niet op elkaar wachten tegelijk (op de achtergrond), en geef hun uitkomsten in dezelfde
    volgorde: tegelijk(bi.batterij, bi.energieprofiel) -> (batterij, profiel).

    Waarom: een pagina vraagt vaak vijf tot tien dingen aan de computer (nmcli, kreadconfig6, xdg-mime, pactl), en
    elk programma kost op een oudere laptop 50 tot 300 ms. Na elkaar duurde het dan seconden voor een pagina of de
    regels op Start ingevuld waren; tegelijk duurt het zo lang als het traagste. Gaat er één mis, dan gaat het geheel
    mis (net als eerst, toen alles na elkaar in één klusje stond: dan geeft op_achtergrond None)."""
    import threading
    uit: list = [None] * len(werk)
    fout: list[BaseException] = []

    def doe(i: int) -> None:
        try:
            uit[i] = werk[i]()
        except BaseException as e:  # noqa: BLE001  (doorgeven aan wie wacht)
            fout.append(e)

    draden = [threading.Thread(target=doe, args=(i,), daemon=True) for i in range(1, len(werk))]
    for d in draden:
        d.start()
    if werk:
        doe(0)   # het eerste in deze draad zelf: één draad minder
    for d in draden:
        d.join()
    if fout:
        raise fout[0]
    return tuple(uit)


class Follow(QObject):
    """Keeps an open page up with what happens outside it: a headset that is plugged in, a connection that drops, the
    volume keys. It reads again in the background while the page is on screen: every few seconds, or with a wake only after
    that says that something changed. One read at a time, so slow answers do not pile up (B277), and the page hears only of
    an answer that differs from the last one.

    now(): read at once and show it (the page opens, a button did something). change(work, done): change something in the
    background, hand the answer to done and read again. What was read before that says how it was: it is not shown."""

    EVERY_MS = 3000
    NOTHING = object()   # not None, which can be an answer: no headset

    def __init__(self, page: QWidget, read, show, busy=lambda: False, wake: QObject | None = None):
        """busy: somebody is dragging a slider of the page: show nothing now, and look again.
        wake: an Outside (bugos_settings_outside), for what tells by itself that it changed (B600)."""
        super().__init__(page)
        self.page, self.read, self.show, self.busy, self.wake = page, read, show, busy, wake
        self.shown: object = self.NOTHING    # the answer that the page shows
        self.reading = self.again = False
        self.due = False                     # woken, and not read since
        self.changing = 0
        self.timer = QTimer(self)
        self.timer.setInterval(self.EVERY_MS)
        self.timer.timeout.connect(self.look)
        if wake is not None:
            wake.setParent(self)
            wake.changed.connect(self.woken)
        page.installEventFilter(self)
        if page.isVisible():
            self.timer.start()

    def eventFilter(self, _page, e: QEvent) -> bool:  # noqa: N802
        if e.type() == QEvent.Type.Show:
            self.timer.start()
        elif e.type() == QEvent.Type.Hide:
            self.timer.stop()
        return False

    def on_screen(self) -> bool:
        # On Wayland a window does not hear that it is minimised, but it is no longer exposed.
        window = self.page.window()
        handle = window.windowHandle()
        return self.page.isVisible() and not window.isMinimized() and (handle is None or handle.isExposed())

    def held(self) -> bool:
        """Not now: a slider that is dragged, or a menu of a row, which goes away with its row."""
        return self.busy() or QApplication.activePopupWidget() is not None

    def woken(self) -> None:
        self.due = True
        self.look()

    def look(self) -> None:
        if self.wake is not None and (not self.due or self.held()):
            return
        if not self.reading and not self.changing and self.on_screen() and QApplication.activeModalWidget() is None:
            self._start()

    def now(self) -> None:
        self.shown = self.NOTHING
        if self.reading:
            self.again = True
        else:
            self._start()

    def change(self, work, done=lambda _answer: None) -> None:
        self.changing += 1

        def changed(answer) -> None:
            self.changing -= 1
            done(answer)
            self.now()
        in_order(self, work, changed)

    def _start(self) -> None:
        self.reading, self.again, self.due = True, False, False
        op_achtergrond(self, self.read, self._answered)

    def _answered(self, answer) -> None:
        self.reading = False
        if self.changing:   # how it was: changed() reads again
            return
        if self.again:
            self._start()
        elif self.held():
            self.due = True
        else:
            if answer != self.shown:
                self.shown = answer
                self.show(answer)
            if self.due:   # it changed again while it was read
                self.look()


@contextmanager
def keep_focus(card: Groep):
    """While the rows of a card are made again: the keyboard stays on the row with the same title (or on its button),
    and goes to the nearest row that can be chosen when that one is gone."""
    def rows() -> list:
        return [w for w in (card.lay.itemAt(i).widget() for i in range(card.lay.count())) if hasattr(w, "titel")]

    def target(row) -> QWidget | None:
        return next((w for w in (row, *row.findChildren(QPushButton))
                     if w.focusPolicy() != Qt.FocusPolicy.NoFocus and w.isEnabled()), None)

    focus = QApplication.focusWidget()
    was = next(((i, r.titel.text()) for i, r in enumerate(rows())
                if focus is not None and (r is focus or r.isAncestorOf(focus))), None)
    yield
    able = [r for r in rows() if target(r)] if was is not None else []
    if able:
        row = min(able, key=lambda r: (r.titel.text() != was[1], abs(rows().index(r) - was[0])))
        row.show()   # a new row is not on screen yet, and a widget that is not cannot have the focus
        target(row).setFocus(Qt.FocusReason.OtherFocusReason)


# ============================================================ onderdelen ===

def stijl() -> str:
    # (QFrame#melding: een dun randje, want de melding zweeft over de pagina, B-15.)
    return schaal_css(f"""
QFrame#snel {{ background: {K['vlak']}; border: 1px solid {K['rand']}; border-radius: 12px; }}
QPushButton#keus {{ background: transparent; border: none; border-radius: 9px; padding: 8px 14px; font-size: 14px;
    font-weight: 600; color: {K['tekst2']}; }}
QPushButton#keus:hover {{ color: {K['tekst']}; }}
QPushButton#keus:checked {{ background: {K['accent_zacht']}; color: {K['accent_gekozen']}; }}
QPushButton#keus[ring="true"] {{ border: 2px solid {K['accent']}; padding: 6px 12px; }}
QPushButton#keus:disabled {{ color: {K['text_off']}; }}
QPushButton#keus:checked:disabled {{ background: {K['knop_hover']}; }}
QFrame#melding {{ border: 1px solid {K['rand']}; }}
QFrame#keuzes {{ background: {K['knop']}; border-radius: 10px; }}
QPushButton#plaatje {{ background: transparent; border: 2px solid transparent; border-radius: 12px; padding: 3px; }}
QPushButton#plaatje:hover {{ border: 2px solid {K['rand_sterk']}; }}
QPushButton#plaatje:checked {{ border: 2px solid {K['accent']}; }}
QPushButton#plaatjeplus {{ background: transparent; border: 1px dashed {K['rand_sterk']}; border-radius: 10px;
    color: {K['tekst3']}; font-size: 22px; font-weight: 300; }}
QPushButton#plaatjeplus:hover {{ border-color: {K['tekst3']}; color: {K['tekst2']}; }}
QPushButton#themaplaatje, QPushButton#stijlplaatje {{ background: transparent; border: none; }}
QFrame#stat {{ background: {K['vlak']}; border: 1px solid {K['rand']}; border-radius: 12px; }}
QFrame#stat:hover {{ border-color: {K['rand_sterk']}; }}
QFrame#stat QLabel {{ background: transparent; border: none; }}
""")


def verborgen(w: QWidget) -> bool:
    """Is dit onderdeel echt verborgen (hide())? Niet: nog niet getoond omdat het venster nog niet open is.
    (Qt's isHidden() is ook True voor een onderdeel dat nog nooit getoond is; dan telde een Doorloop of Kolommen bij
    het bouwen niets mee, en bleef de eerste maat fout: de keuzes gingen dan niet onder de tekst, B-02.) Dezelfde
    regel als Qt zelf gebruikt om te kiezen of een kind mee verschijnt met zijn ouder."""
    return w.isHidden() and w.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)


def leeg(item) -> bool:
    """Telt dit stukje van een indeling niet mee (een verborgen onderdeel)?"""
    w = item.widget()
    return verborgen(w) if w is not None else item.isEmpty()


class Doorloop(QLayout):
    """Onderdelen naast elkaar, links uitgelijnd; wat niet meer past, gaat naar de volgende regel (zoals tekst).

    Waarom: een gewone QHBoxLayout wordt nooit smaller dan alles naast elkaar. Bij 150 % of met grote letters is er
    op een laptop van 1280 x 800 te weinig ruimte, en dan schoof de hele pagina opzij (of viel een knop eraf). Een
    Doorloop zet wat niet meer past op een nieuwe regel. Gebruikt voor de tabjes boven een pagina (R07) en de
    plaatjes van de achtergrond op Uiterlijk (D05). Hij stond eerst in bugos-settings zelf; hier kunnen de pagina's
    hem ook gebruiken (bugos-settings haalt hem hier vandaan, dus 'Doorloop' bestaat daar nog steeds)."""

    def __init__(self, ruimte: int = 4, smal_links: int | None = None):
        super().__init__()
        self._items: list = []
        # Dezelfde ruimte tussen twee onderdelen naast elkaar én tussen twee regels.
        self.setSpacing(ruimte)
        # smal_links: past het breedste onderdeel niet meer met de gewone linkermarge (bijv. de knoppen onder Updates,
        # die 52 px inspringen zodat ze onder de tekst van de regel staan), dan deze kleinere marge. Anders werd de
        # pagina op een half scherm (640 px) breder dan het venster en schoof hij opzij (B-02).
        self.smal_links = smal_links

    # --- de gewone QLayout-functies: een eenvoudige lijst met onderdelen ---

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802
        # Wil zelf niet groeien: de onderdelen houden hun eigen maat, de rest van de regel blijft leeg.
        return Qt.Orientation(0)

    # --- de hoogte hangt af van de breedte (meer regels als het smaller wordt) ---

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, breed: int) -> int:  # noqa: N802
        # Alleen uitrekenen hoe hoog het wordt, niets verplaatsen.
        return self._leg(QRect(0, 0, breed, 0), alleen_meten=True)

    def setGeometry(self, r: QRect) -> None:  # noqa: N802
        super().setGeometry(r)
        self._leg(r)

    def sizeHint(self) -> QSize:  # noqa: N802
        """Alles op één regel."""
        m = self.contentsMargins()
        zichtbaar = [i.sizeHint() for i in self._items if not leeg(i)]
        breed = sum(z.width() for z in zichtbaar) + self.spacing() * max(0, len(zichtbaar) - 1)
        hoog = max((z.height() for z in zichtbaar), default=0)
        return QSize(breed + m.left() + m.right(), hoog + m.top() + m.bottom())

    def minimumSize(self) -> QSize:  # noqa: N802
        """Zo smal als het breedste onderdeel: de rest kan eronder. (Dit maakt dat de pagina niet opzij schuift.)"""
        m = self.contentsMargins()
        z = QSize()
        for i in self._items:
            z = z.expandedTo(i.minimumSize())
        links = m.left() if self.smal_links is None else min(m.left(), self.smal_links)
        return QSize(z.width() + links + m.right(), z.height() + m.top() + m.bottom())

    def _leg(self, r: QRect, alleen_meten: bool = False) -> int:
        """Leg de onderdelen neer in r (of meet alleen) en geef de hoogte die daarvoor nodig is."""
        m = self.contentsMargins()
        links, rechts = r.x() + m.left(), r.right() - m.right()
        if self.smal_links is not None:
            # Het breedste onderdeel moet heel blijven: past het niet met de gewone marge, dan de kleine.
            breedst = max((i.sizeHint().width() for i in self._items if not leeg(i)), default=0)
            if rechts - links + 1 < breedst:
                links = r.x() + min(m.left(), self.smal_links)
        x, y, regel = links, r.y() + m.top(), 0
        for item in self._items:
            if leeg(item):     # verborgen onderdelen tellen niet mee
                continue
            z = item.sizeHint()
            if x > links and x + z.width() - 1 > rechts:   # past niet meer: volgende regel
                x, y, regel = links, y + regel + self.spacing(), 0
            if not alleen_meten:
                # Nooit breder dan de regel zelf (één onderdeel dat breder is dan alles, wordt smaller).
                item.setGeometry(QRect(QPoint(x, y), QSize(min(z.width(), rechts - links + 1), z.height())))
            x += z.width() + self.spacing()
            regel = max(regel, z.height())
        return y + regel + m.bottom() - r.y()


class Kolommen(QWidget):
    """Kaarten naast elkaar en even breed (Energie: zuinig, gebalanceerd, snel; Start: de vier snelle schuifjes).

    Past dat niet meer (Instellingen op de helft van het scherm, 150 %, grote letters), dan komen er minder op één
    regel: 4 -> 2 -> 1, of 3 -> 2 -> 1. Waarom: een QHBoxLayout wordt nooit smaller dan alles naast elkaar. Op een
    half scherm (640 px) werd de pagina daardoor breder dan het venster: een balk om opzij te schuiven en de kaart
    'Snel' half weg (B-02). Verborgen kaarten (geen wifi, geen bluetooth) tellen niet mee en laten geen gat achter."""

    def __init__(self, ruimte: int = 12, at_most: int = 0):
        """at_most: never more than this many next to each other (0: as many as fit)."""
        super().__init__()
        self.at_most = at_most
        self._rooster = QGridLayout(self)
        self._rooster.setContentsMargins(0, 0, 0, 0)
        self._rooster.setSpacing(ruimte)
        # Het rooster mag de breedte van alles-naast-elkaar niet als minimum vastleggen: dat bepalen we zelf
        # (minimumSizeHint hieronder), anders wordt de kaart nooit smaller.
        self._rooster.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self._items: list[QWidget] = []
        self.kolommen = 0      # hoeveel kaarten er nu naast elkaar staan (de test kijkt hiernaar)

    def voeg(self, w: QWidget) -> QWidget:
        self._items.append(w)
        # Wordt een kaart verborgen of weer getoond, dan opnieuw neerleggen (anders blijft er een gat).
        w.installEventFilter(self)
        self._leg(self._aantal(self.width()) if self.width() > 0 else len(self.zichtbaar()) or 1)
        return w

    def clear(self) -> None:
        for w in self._items:
            w.removeEventFilter(self)
            self._rooster.removeWidget(w)
            w.hide()   # at once: deleteLater only happens in the next round of the event loop
            w.deleteLater()
        self._items = []

    def zichtbaar(self) -> list[QWidget]:
        return [w for w in self._items if not verborgen(w)]

    def _smalst(self) -> int:
        """De breedte die de breedste kaart minstens nodig heeft."""
        return max((max(w.minimumSizeHint().width(), w.minimumWidth()) for w in self.zichtbaar()), default=0)

    def _aantal(self, breed: int) -> int:
        """How many cards fit next to each other in this width? Of four never three (then one is alone under them)."""
        n = len(self.zichtbaar())
        if n <= 1:
            return 1
        nodig, ruimte = self._smalst(), self._rooster.spacing()
        for k in range(min(n, self.at_most or n), 0, -1):
            if 3 < n < 2 * k and n % k == 1:
                continue      # 4 cards: 4 or 2 next to each other, not 3 + 1 (in a long list one may be alone, B718)
            if k == 1 or k * nodig + (k - 1) * ruimte <= breed:
                return k
        return 1

    def _leg(self, k: int) -> None:
        """Leg de zichtbare kaarten neer in k kolommen, even breed."""
        # removeWidget, not takeAt: from Python, takeAt leaves the old layout item alive. The card then keeps telling that
        # one when it changes, and the grid never hears that a line appeared in it (B304: the text was cut off).
        for w in self._items:
            self._rooster.removeWidget(w)  # (de kaarten zelf blijven bestaan; ze komen er zo weer in)
        for i in range(max(self._rooster.columnCount(), len(self._items))):
            self._rooster.setColumnStretch(i, 0)
        for i, w in enumerate(self.zichtbaar()):
            self._rooster.addWidget(w, i // k, i % k)
        for i in range(k):
            self._rooster.setColumnStretch(i, 1)
        self.kolommen = k
        self._rooster.invalidate()
        self.updateGeometry()

    def herschik(self) -> None:
        """Opnieuw tellen wat er past (na het verbergen of tonen van een kaart, of een andere breedte)."""
        self._leg(self._aantal(self.width()))

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if e.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent) and obj in self._items:
            # Pas na deze gebeurtenis is isHidden() bijgewerkt: dan pas opnieuw neerleggen.
            QTimer.singleShot(0, self.herschik)
        return False

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """Zo smal als de breedste kaart (dan staan ze onder elkaar); zo hoog als ze nu liggen."""
        return QSize(self._smalst(), self._rooster.minimumSize().height())

    def sizeHint(self) -> QSize:  # noqa: N802
        z = self.zichtbaar()
        breed = sum(w.sizeHint().width() for w in z) + self._rooster.spacing() * max(0, len(z) - 1)
        return QSize(breed, self._rooster.sizeHint().height())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        k = self._aantal(self.width())
        if k != self.kolommen:
            self._leg(k)


class Keuzes(QFrame):
    """Een paar knoppen naast elkaar waarvan er één gekozen is (zoals 100% · 125% · 150%)."""

    gekozen = Signal(object)

    def __init__(self, opties: list[tuple[object, str]]):
        super().__init__()
        self.setObjectName("keuzes")
        # Een Doorloop, geen QHBoxLayout: past een rij keuzes niet (Instellingen op een half scherm, 640 px), dan gaan
        # de laatste naar een tweede regel. Met een QHBoxLayout werd de pagina breder dan het venster en vielen
        # '200%', 'Omgekeerd' en 'Nooit' rechts weg (B-02).
        lay = Doorloop(2)
        self.setLayout(lay)
        lay.setContentsMargins(3, 3, 3, 3)
        self.groep = QButtonGroup(self)
        self.knoppen: dict[object, QPushButton] = {}
        for waarde, tekst in opties:
            # Gekozen: zacht rood met rode letters (zoals de zijbalk en de tabjes) en een korte rode streep eronder.
            k = StreepKnop(button_text(tekst), "keus")
            k.clicked.connect(lambda _c=False, w=waarde: self.gekozen.emit(w))
            self.groep.addButton(k)
            self.knoppen[waarde] = k
            lay.addWidget(k)
        self.now_shown: tuple[Rij, str] | None = None   # show_choice: the row with 'Now: ...', and its line without
        self.gekozen.connect(self._picked)

    def _picked(self, _waarde: object) -> None:
        if self.now_shown is not None:
            (row, line), self.now_shown = self.now_shown, None
            row.zet_uitleg(line)

    def zet(self, waarde: object) -> None:
        k = self.knoppen.get(waarde)
        if k is not None:
            k.setChecked(True)


def niets_gekozen(k: Keuzes) -> None:
    k.groep.setExclusive(False)
    for knop in k.knoppen.values():
        knop.setChecked(False)
    k.groep.setExclusive(True)


def show_choice(row: Rij, choices: Keuzes, value: object, words: str, line: str = "") -> None:
    """Mark the button of this value, and set the line of the row. Set to something that is none of the buttons (KDE's own
    settings have more): no button is marked, and until you pick one the line starts with what it is: 'Now: 15 min · ...'."""
    known = value in choices.knoppen and not choices.knoppen[value].isHidden()
    if known:
        choices.zet(value)
    else:
        niets_gekozen(choices)
    now = "" if known or not words else t("Nu: {value}", "Now: {value}").format(value=words)
    row.zet_uitleg(" · ".join(x for x in (now, line) if x))
    choices.now_shown = (row, line) if now else None


class Regelaar(QWidget):
    """Een schuifbalk met het getal ernaast (volume, helderheid)."""

    veranderd = Signal(int)

    def __init__(self, waarde: int | None = None):
        """waarde None: not read yet. No number and nothing to drag until zet() says how it is (B135)."""
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.balk = QSlider(Qt.Orientation.Horizontal)
        self.balk.setRange(0, 100)
        self.balk.setValue(waarde or 0)
        self.balk.setEnabled(waarde is not None)
        # Smaller mag tot 120 px (was 220): op een half scherm (640 px) hield de schuifbalk de pagina anders breder
        # dan het venster (B-02). Met ruimte genoeg wordt hij gewoon breder (rekfactor 1).
        self.balk.setMinimumWidth(px(120))
        self.balk.setCursor(Qt.CursorShape.PointingHandCursor)
        lay.addWidget(self.balk, 1)
        self.getal = label("" if waarde is None else f"{waarde}%", "kop3", wrap=False)
        self.getal.setFixedWidth(px(52))   # '100%' past, ook met grote letters (U085)
        self.getal.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.getal)
        self.wacht = QTimer(self)
        self.wacht.setSingleShot(True)
        self.wacht.setInterval(120)  # niet bij elke pixel iets aan de computer veranderen
        self.wacht.timeout.connect(lambda: self.veranderd.emit(self.balk.value()))
        self.balk.valueChanged.connect(lambda w: (self.getal.setText(f"{w}%"), self.wacht.start()))

    def sizeHint(self) -> QSize:  # noqa: N802
        """Long enough to set 1 % with the mouse, where there is room."""
        return QSize(px(340), super().sizeHint().height())

    def held(self) -> bool:
        """Somebody is moving it, or did just now: what was read must not move it back."""
        return self.balk.isSliderDown() or self.wacht.isActive()

    def zet(self, waarde: int) -> None:
        self.balk.blockSignals(True)
        self.balk.setMaximum(max(100, waarde))   # a volume above 100 %: 100 % is a place on the slider then (B313)
        self.balk.setValue(waarde)
        self.balk.blockSignals(False)
        self.balk.setEnabled(True)
        self.getal.setText(f"{waarde}%")


def schuifje(aan: bool, omgezet) -> Schuif:
    s = Schuif(aan)
    s.toggled.connect(omgezet)
    return s


def menu_bij(knop: QWidget, items: list[tuple[str | QIcon, str, object]]) -> None:
    """Een klein menu onder een knop: [(icoon, tekst, actie), ...]. icoon: a line icon by its name, or a picture (an app)."""
    m = for_once(QMenu(knop))
    for ic, tekst, actie in items:
        a = m.addAction(ic if isinstance(ic, QIcon) else lijn_icoon(ic, "tekst", 18, gekozen=None), button_text(tekst))
        a.triggered.connect(lambda _c=False, f=actie: f())
    m.exec(knop.mapToGlobal(knop.rect().bottomLeft()))


def meer_knop(items_maker, icoon: str = "meer", tip: str = "") -> QPushButton:
    """Een '…'-knopje dat een menu opent (items_maker geeft de lijst voor menu_bij). A click on its row opens the menu too."""
    k = ronde_knop(icoon, tip or t("Meer", "More"), klein=True)
    k.setProperty("row_opens", True)
    k.clicked.connect(lambda _c=False: menu_bij(k, items_maker()))
    return k


TOON_KDE_KNOP = False


# ================================================================== Beta ===
# New features carry a Beta label until they are proven on real hardware (CLAUDE.md, product standard). The label is
# data: a page key in BETA_PAGES puts it next to the page title, a 'page/anchor' in BETA_ROWS next to that row's title
# (the anchor as in settings-index.json: the English title as 'charge-limit'; 'section-…' for a card heading). When
# the owner confirms a feature works on real hardware, delete its line here; nothing else changes. docs/PLAN.md lists
# what is in these two sets.
BETA_PAGES = frozenset({
    "console-mode",      # Apps and gaming > Console mode
    "captures",          # Apps and gaming > Captures
    "graphics-card",     # Apps and gaming > Graphics card (FSR 4 / DLSS upgrade, performance tuning)
    "vpn",               # Network and internet > VPN (NetworkManager)
    "firewall",          # Account and privacy > Firewall
    "app-permissions",   # Account and privacy > App permissions (Flatpak permission store and overrides)
    "family",            # Account and privacy > Family (screen time, Family-safe DNS)
    "troubleshoot",      # Updates and system > Troubleshoot
    "windows-apps",      # Apps and gaming > Windows apps (Windows in a virtual machine)
    "headset",           # Devices > Headset (HeadsetControl)
    "controllers",       # Devices > Controllers (test view, vibration, the controller overlay)
    "lighting",          # Devices > Lighting (OpenRGB)
    "battery-usage",     # Power > Battery usage (the estimate of bugos_battery_usage)
    "telefoon",          # Devices > Mobile devices (Phone Link, KDE Connect)
    "nearby",            # Devices > Nearby sharing (KDE Connect)
    "contrast",          # Easier to see > Contrast themes
})
BETA_ROWS = frozenset({
    "inloggen/fingerprint",          # fprintd; lock screen, sudo and password prompts take the finger
    "energie/battery-health",
    "energie/charge-limit",
    "energie/battery-usage",         # the row that opens Power > Battery usage
    "muis/dpi",                      # gaming mouse (ratbagd)
    "muis/polling-rate",
    "muis/profile",
    "muis/buttons",
    "muis/dpi-stages",
    "updates/reset-this-pc",         # Recovery: Reset this PC (bugos_reset)
    "spelen/performance-overlay",
    "spelen/let-calls-through",      # game mode 2.0
    "spelen/while-you-play",         # game mode 2.0
    "spelen/hdr-in-games",
    "spelen/turn-on-with-games",     # bugos-game-watch: game mode with games
    "spelen/section-recent-games",   # game mode and HDR per game
    "meldingen/section-priority-notifications",   # calls (Discord too), reminders and apps through Do not disturb
    "spelen/section-ready-for-anti-cheat",
    "zien/animation-effects",        # Accessibility (Windows 11 level)
    "zien/pointer-colour",
    "zien/colour-filter",
    "zien/invert-colours",
    "zien/mono-audio",
    "zien/flash-the-screen-for-alerts",
    "zien/live-captions",
    "zien/bounce-keys",
    "zien/mouse-keys",
    "zien/on-screen-keyboard",
    "telefoon/use-as-a-remote",      # KDE Connect's remote input needs the remote desktop portal on Wayland
    "scherm/hdr",                    # HDR and variable refresh rate per screen (bugos_display_hdr)
    "scherm/sdr-content-brightness",
    "scherm/adaptive-sync-vrr",
    "scherm/fix-scaling-for-apps",   # Advanced scaling (XwaylandClientsScale)
    "scherm/windows-programs",       # Wine text size, and High DPI scaling per Windows program (Apps)
    "console-mode/add-my-other-games-to-steam",   # non-Steam shortcuts for Heroic, Lutris, Flatpak and Windows games
    "multitasking/open-extracted-files",           # Files: this window, a tab or a new window (bugos_files_open)
    "multitasking/show-snap-suggestions", "multitasking/snap-layouts",          # Snap Assist (the KWin effect bugos_snapassist)
    "start/section-often-used",      # Home: the pages you open the most
    "geluid/section-app-volume",     # the volume of each app that plays something (pactl sink-inputs)
    "taakbalk/clock-and-quick-menu",               # the dock's tray next to the apps (Paneel.qml trayBijApps)
})


class BetaBadge(Chip):
    """The small 'Beta' pill next to a page title, a row title or a card heading. Theme-aware like every Chip."""

    def __init__(self):
        super().__init__(t("Bèta", "Beta"), "accent")
        self.setObjectName("beta")
        self.setAccessibleName(t("Bèta", "Beta"))

    def thema_veranderd(self) -> None:
        self.setStyleSheet(f"background:{K['accent_zacht']};color:{K['accent_gekozen']};border-radius:8px;"
                           f"padding:1px 7px;font-size:{px(12)}px;font-weight:600;")


def is_beta(page: str, anchor: str = "") -> bool:
    """Is this page (anchor ''), or this row or heading on it, still Beta?"""
    return page in BETA_PAGES if not anchor else f"{page}/{anchor}" in BETA_ROWS


def beta_row(rij, page: str, anchor: str):
    """Put the Beta badge next to a row's title when BETA_ROWS lists it. Returns the row (g.voeg(beta_row(...))).
    While the whole page is Beta its title carries the one badge; the row gets its own once the page is proven."""
    if is_beta(page, anchor) and not is_beta(page) and getattr(rij, "badge", None) is None:
        rij.add_badge(BetaBadge())
    return rij


class _BadgeWithLabel(QObject):
    """Hides and shows the row of a label and its Beta badge together with the label: a heading that is hidden (Recent
    games, before a game was played) does not leave its badge on the page."""

    def eventFilter(self, w, e):  # noqa: N802
        if e.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            row = w.parentWidget()
            if row is not None and row.objectName() == "beta_rij":
                row.setVisible(not w.isHidden())
        return False


_BADGE_WITH_LABEL: _BadgeWithLabel | None = None


def beta_next_to(w: QWidget, page: str, anchor: str = "") -> QWidget | None:
    """Put the Beta badge after a label in its own layout (a page title, a card heading) when listed. The label moves
    into a small row with the badge after it; its text, role and place in the page stay the same, and the row shows
    exactly while the label does."""
    global _BADGE_WITH_LABEL
    lay = w.parentWidget().layout() if w.parentWidget() is not None else None
    if not is_beta(page, anchor) or lay is None or lay.indexOf(w) < 0:
        return None
    if not isinstance(lay, QBoxLayout):
        return None
    i = lay.indexOf(w)
    lay.removeWidget(w)
    row = QWidget()
    row.setObjectName("beta_rij")
    h = QHBoxLayout(row)
    # The room above a card heading (sectie) goes to the row, so the badge is level with the words.
    m = w.contentsMargins()
    w.setContentsMargins(m.left(), 0, m.right(), 0)
    h.setContentsMargins(0, m.top(), 0, m.bottom())
    h.setSpacing(px(10))
    h.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
    badge = BetaBadge()
    h.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
    h.addStretch(1)
    lay.insertWidget(i, row)
    if _BADGE_WITH_LABEL is None:
        _BADGE_WITH_LABEL = _BadgeWithLabel()
    w.installEventFilter(_BADGE_WITH_LABEL)
    row.setVisible(not w.isHidden())
    return badge


# ======================================================= hidden settings ===
# A setting this computer's hardware or driver does not support is not shown at all (CLAUDE.md): no greyed-out row and
# no 'Not supported' line. Why it is hidden goes to the journal once per Settings process (journalctl -t
# bugos-settings). BUGOS_SETTINGS_LOG: also to this file (tests).
_hidden_logged: set[str] = set()


def log_hidden(what: str, why: str) -> None:
    """'<what> hidden: <why>' to the journal, once per process for the same what and why. Logging never fails."""
    key = f"{what}\n{why}"
    if key in _hidden_logged:
        return
    _hidden_logged.add(key)
    line = f"{what} hidden: {why}"
    import os
    extra = os.environ.get("BUGOS_SETTINGS_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-settings", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging must never break Settings
        pass

PAGINA_MARGE, PAGINA_MARGE_SMAL = 40, 20   # links en rechts van een pagina; smal: onder SMAL_VANAF px breed
SMAL_VANAF = 480


def pagina_marge(breed: int) -> int:
    """De marge links en rechts van een pagina (en van de tabjes erboven) bij deze breedte (B-02)."""
    return PAGINA_MARGE_SMAL if breed < px(SMAL_VANAF) else PAGINA_MARGE


def kaart_zonder_kop(lay: QVBoxLayout) -> Groep:
    """Een kaart met regels, zoals Pagina.kaart(), maar het kopje staat er los boven (dan kan het apart weg)."""
    g = Groep()
    g.lay.setContentsMargins(4, 4, 4, 4)
    lay.addWidget(g)
    return g


class Blad(Pagina):
    """Een pagina van Instellingen: titel, uitleg, kaarten, en onderaan de weg naar KDE voor gevorderden."""

    sleutel = ""
    icoon = ""
    titel_nl = titel_en = ""
    uitleg_nl = uitleg_en = ""
    zoekwoorden = ""
    setting_keywords: dict[str, str] = {}   # extra search words for single settings, by anchor (settings-index.json)
    kde = ""  # het KDE-onderdeel achter 'Meer instellingen (voor gevorderden)'

    # ------------------------------------------------- pas bouwen bij het eerste bezoek ---
    # Instellingen heeft 18 pagina's. Eerst bouwde het venster ze allemaal bij het openen (honderden onderdelen, en
    # een paar pagina's vroegen daarbij ook nog iets aan de computer), en zag je pas daarna een venster: op een oudere
    # laptop duurde dat seconden. Nu maakt Instellingen elke pagina 'uitgesteld': alleen de titel, de uitleg en de
    # melding staan er; de rest (bouw) komt als je de pagina voor het eerst opent. Wie een pagina zelf maakt
    # (Blad(venster), zoals de tests), krijgt hem meteen helemaal, zoals altijd.
    _bouw_stand = "klaar"   # 'wacht' (nog niet gebouwd), 'bezig' (bouw() loopt) of 'klaar'

    def __init__(self, venster: Venster, uitgesteld: bool = False):
        super().__init__(self.naam(), t(self.uitleg_nl, self.uitleg_en) if self.uitleg_nl else "")
        self.venster = venster
        # Beta next to the title while the page is in BETA_PAGES.
        self.beta_label = beta_next_to(self.titel, self.sleutel) if self.titel is not None else None
        if uitgesteld:
            self.melding_zwevend()   # de melding kan er al zijn (tweede_start zegt bijv. 'De update is nog bezig')
            self._bouw_stand = "wacht"
            return
        self._bouw_stand = "bezig"
        try:
            self._bouw_inhoud()
        finally:
            self._bouw_stand = "klaar"
        self.melding_zwevend()

    def _bouw_inhoud(self) -> None:
        self.bouw()
        # Geen 'Meer instellingen' meer onder elke pagina: dat bracht je steeds naar KDE. Alles van KDE staat nu op
        # één plek: Over deze computer > Geavanceerde instellingen. (self.kde blijft: wie het nodig heeft, weet welk
        # KDE-onderdeel bij de pagina hoort.)
        if self.kde and TOON_KDE_KNOP:
            meer = Knop(t("Meer instellingen (voor gevorderden)", "More settings (advanced)"), "stil", "lijn:code")
            meer.clicked.connect(lambda _c=False: kde_instelling(self.kde))
            self.lay.addWidget(meer, 0, Qt.AlignmentFlag.AlignLeft)
        self.klaar()

    def save_setting(self, work) -> None:
        """Save a setting in the background; work says whether that worked."""
        in_order(self, work, self.saved)

    def saved(self, ok) -> None:
        """Not saved: a short message, and the page shows again what is really set."""
        if not ok:
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
            self.ververs()

    # What ververs() reads while a change is being saved can still be how it was: the page reads again after both (B480).
    _reading = _overlap = False   # ververs() runs now; it did while something was being saved
    _busy = {"read": 0, "save": 0}

    def busy_with(self, what: str, done):
        """One more read or save in the background. Gives what must be called with its answer."""
        self._busy = {**self._busy, what: self._busy[what] + 1}
        self._overlap |= all(self._busy.values())

        def finished(answer) -> None:
            self._busy = {**self._busy, what: self._busy[what] - 1}
            done(answer)
            if self._overlap and not any(self._busy.values()):
                self._overlap = False
                self.ververs()
        return finished

    @property
    def gebouwd(self) -> bool:
        return self._bouw_stand == "klaar"

    def zorg_gebouwd(self) -> None:
        """Bouw de pagina als dat nog niet gebeurd is (bij het eerste bezoek)."""
        if self._bouw_stand != "wacht":
            return
        self._bouw_stand = "bezig"
        try:
            self._bouw_inhoud()
        finally:
            self._bouw_stand = "klaar"
        self.plaats_melding()

    def __getattr__(self, naam: str):
        """Vraagt iemand iets van een pagina die nog niet gebouwd is (self.schakel, self.rijen, ...), dan eerst bouwen.
        (Python komt hier alleen als het gevraagde niet bestaat.) Niet voor _namen en de vraag van bugos_ui of er een
        thema_veranderd is: die stelt hij aan elk onderdeel, en dan werden alle pagina's alsnog meteen gebouwd."""
        if naam.startswith("_") or naam == "thema_veranderd" or self._bouw_stand != "wacht":
            raise AttributeError(naam)
        self.zorg_gebouwd()
        return getattr(self, naam)

    def __init_subclass__(cls, **kw) -> None:
        """ververs() van elke pagina bouwt eerst de pagina; thema_veranderd() doet niets zolang hij niet gebouwd is
        (bouw() gebruikt dan straks vanzelf de nieuwe kleuren)."""
        super().__init_subclass__(**kw)
        ververs = getattr(cls, "ververs", None)
        if callable(ververs) and not getattr(ververs, "_bouwt_eerst", False):
            def ververs_gebouwd(self, *args, _ververs=ververs, **kwargs):
                self.zorg_gebouwd()
                outer, self._reading = self._reading, True
                try:
                    return _ververs(self, *args, **kwargs)
                finally:
                    self._reading = outer
            ververs_gebouwd._bouwt_eerst = True
            ververs_gebouwd.__doc__ = ververs.__doc__
            cls.ververs = ververs_gebouwd
        thema = cls.__dict__.get("thema_veranderd")
        if callable(thema):
            def thema_gebouwd(self, *args, _thema=thema, **kwargs):
                if self._bouw_stand == "klaar":
                    return _thema(self, *args, **kwargs)
                return None
            cls.thema_veranderd = thema_gebouwd
        # hideEvent() van een pagina stopt wat er loopt (de microfoontest op Geluid, de klok van Wifi). Een pagina die
        # nooit gebouwd is, heeft niets om te stoppen; Qt verbergt hem wel (een ander tabje in de groep).
        verberg = cls.__dict__.get("hideEvent")
        if callable(verberg):
            def verberg_gebouwd(self, e, _verberg=verberg):
                if self._bouw_stand == "klaar":
                    return _verberg(self, e)
                return super(Blad, self).hideEvent(e)
            cls.hideEvent = verberg_gebouwd

    def showEvent(self, e) -> None:  # noqa: N802
        self.zorg_gebouwd()   # (Instellingen bouwt al vóór het tonen; dit is voor de zekerheid)
        super().showEvent(e)

    def findChildren(self, *args, **kwargs):  # noqa: N802
        """Wie in een pagina zoekt (de tests: welke teksten, welke knoppen), vindt wat er straks ook echt staat."""
        self.zorg_gebouwd()
        return super().findChildren(*args, **kwargs)

    def findChild(self, *args, **kwargs):  # noqa: N802
        self.zorg_gebouwd()
        return super().findChild(*args, **kwargs)

    # ------------------------------------------------------------- de melding zweeft (B-15) ---
    MELDING_BOVEN = 12   # px tussen de bovenkant van de pagina en de melding

    def melding_zwevend(self) -> None:
        """De groene of rode melding ('Klaar…', 'Dat lukte niet') zweeft bovenaan over de pagina, in plaats van ertussen.

        Waarom: stond hij in de pagina, dan schoof alles eronder ~60 px omlaag als hij verscheen, en weer omhoog als
        hij na een paar seconden verdween. Een klik op '100%' viel dan net naast de knop (B-15). Nu blijft alles op
        zijn plek; de melding ligt over de titel (daar valt niets te klikken) en verdwijnt vanzelf."""
        self.lay.removeWidget(self.melding)
        self.melding.setParent(self)        # een kind van het schuifvlak zelf: hij schuift niet mee met de pagina
        self.melding.installEventFilter(self)
        self.melding.hide()

    def plaats_melding(self) -> None:
        """Zet de melding bovenaan, zo breed als de inhoud van de pagina (met dezelfde marges als de kaarten)."""
        m = getattr(self, "melding", None)
        if m is None or m.parentWidget() is not self or m.isHidden():
            return
        inhoud = self.lay.parentWidget()
        marge = self.lay.contentsMargins()
        vp = self.viewport().geometry()
        links = vp.x() + max(0, inhoud.mapTo(self.viewport(), QPoint(0, 0)).x()) + marge.left()
        breed = max(px(200), min(inhoud.width() - marge.left() - marge.right(), vp.right() - links - marge.right()))
        hoog = m.heightForWidth(breed) if m.hasHeightForWidth() else m.sizeHint().height()
        hoog = max(hoog, m.minimumSizeHint().height())
        doel = QRect(links, vp.y() + px(self.MELDING_BOVEN), breed, hoog)
        if m.geometry() != doel:
            m.setGeometry(doel)
        m.raise_()

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        # De melding verschijnt of krijgt een andere tekst (dus misschien een andere hoogte): opnieuw neerleggen.
        if obj is getattr(self, "melding", None) and e.type() in (QEvent.Type.Show, QEvent.Type.LayoutRequest):
            self.plaats_melding()
        return super().eventFilter(obj, e)

    @classmethod
    def naam(cls) -> str:
        return t(cls.titel_nl, cls.titel_en)

    def bouw(self) -> None:
        pass

    def resizeEvent(self, e) -> None:  # noqa: N802
        """Op een smalle pagina (Instellingen op de helft van het scherm) een kleinere marge links en rechts, zoals
        Windows 11: dan past een rij keuzes of knoppen nog naast elkaar in plaats van dat de pagina opzij schuift
        (B-02). Boven en onder blijven zoals ze zijn (onder de tabjes is de bovenmarge kleiner)."""
        super().resizeEvent(e)
        zijkant = pagina_marge(self.viewport().width())
        m = self.lay.contentsMargins()
        if m.left() != zijkant:
            self.lay.setContentsMargins(zijkant, m.top(), zijkant, m.bottom())
        self.plaats_melding()


# ================================================================ kiezen ===

class KiesDialoog(QDialog):
    """Een lijst om één ding uit te kiezen (tijdzone, taal), met een zoekveld als de lijst lang is."""

    def __init__(self, ouder: QWidget, titel_tekst: str, items: list[tuple[object, str]], huidig: object = None,
                 zoek_hint: str = "", zoekwoorden=None):
        """zoekwoorden: een functie waarde -> extra tekst waarop je die keuze ook vindt (bijv. de Engelse naam van een
        stad naast de Nederlandse, B-17)."""
        super().__init__(ouder)
        self.setModal(True)   # shown with exec(); said here too, for KWin's bar (own-title-bar, test_kwin_bugos)
        self.setWindowTitle(titel_tekst)
        self.setMinimumWidth(460)
        self.gekozen = huidig
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(titel_tekst, "kop2"))
        self.zoekveld = None
        if zoek_hint:
            self.zoekveld = Zoekveld(zoek_hint)
            self.zoekveld.textChanged.connect(self.filter)
            lay.addWidget(self.zoekveld)
        self.lijst = FilterList()
        self.lijst.setObjectName("keuzelijst")
        # Niet hoger dan het scherm (1280x800 bij 150 %: 445 px vrij): de lijst schuift, de knoppen blijven te zien.
        ruimte = schermmaat((0, 9999))[0][1] - px(36) * (3 if zoek_hint else 2) - 110
        self.lijst.setMinimumHeight(max(120, min(400, 42 * len(items) + 12, ruimte)))
        for waarde, tekst in items:
            it = QListWidgetItem(tekst)
            it.setData(Qt.ItemDataRole.UserRole, waarde)
            # Waarop je zoekt: de tekst, en wat zoekwoorden() erbij geeft (één keer uitgerekend, niet bij elke letter).
            extra = zoekwoorden(waarde) if zoekwoorden is not None else ""
            it.setData(Qt.ItemDataRole.UserRole + 1, zoeksleutel(f"{tekst} {extra}"))
            it.setSizeHint(QSize(0, 40))
            self.lijst.addItem(it)
            if waarde == huidig:
                self.lijst.setCurrentItem(it)
        self.lijst.itemDoubleClicked.connect(lambda _it: self.accept())
        lay.addWidget(self.lijst, 1)
        # Zoek je iets wat er niet is, dan zeggen we dat (eerst bleef de lijst gewoon leeg, B-17).
        self.niets = label(t("Niets gevonden. Probeer een ander woord.", "Nothing found. Try another word."), "klein")
        self.niets.hide()
        lay.addWidget(self.niets)
        knoppen = QHBoxLayout()
        knoppen.addStretch(1)
        weg = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        weg.clicked.connect(self.reject)
        ok = Knop(t("Kiezen", "Choose"), "hoofd", "lijn:vink")
        ok.clicked.connect(self.accept)
        ok.setDefault(True)
        self.ok = ok
        knoppen.addWidget(weg)
        knoppen.addWidget(ok)
        lay.addLayout(knoppen)
        if self.lijst.currentItem() is not None:
            self.lijst.scrollToItem(self.lijst.currentItem(), QAbstractItemView.ScrollHint.PositionAtCenter)

    def filter(self, tekst: str) -> None:
        woorden = zoeksleutel(tekst).split()   # (U268)
        gevonden = 0
        for i in range(self.lijst.count()):
            it = self.lijst.item(i)
            bron = it.data(Qt.ItemDataRole.UserRole + 1) or zoeksleutel(it.text())
            past = all(w in bron for w in woorden)
            it.setHidden(not past)
            gevonden += past
        # Niets gevonden: dat zeggen, en 'Kiezen' kan dan niet (er is niets om te kiezen) (B-17).
        self.niets.setVisible(gevonden == 0)
        self.ok.setEnabled(gevonden > 0)

    def accept(self) -> None:  # noqa: N802
        it = self.lijst.currentItem()
        if it is None or it.isHidden():
            it = next((self.lijst.item(i) for i in range(self.lijst.count()) if not self.lijst.item(i).isHidden()),
                      None)
        if it is None:
            return
        self.gekozen = it.data(Qt.ItemDataRole.UserRole)
        super().accept()


class WachtwoordDialoog(QDialog):
    """Twee keer het nieuwe wachtwoord typen; pas als ze gelijk zijn, kan het.
    huidig=True: ook je huidige wachtwoord hier (voor wie geen beheerder is: dan vraagt KDE het niet)."""

    MINIMUM = 6

    def __init__(self, ouder: QWidget, huidig: bool = False):
        super().__init__(ouder)
        self.setModal(True)   # shown with exec(); said here too, for KWin's bar (own-title-bar, test_kwin_bugos)
        self.setWindowTitle(t("Nieuw wachtwoord", "New password"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(10)
        lay.addWidget(label(t("Kies een nieuw wachtwoord", "Choose a new password"), "kop2"))
        uitleg = t("Minstens {n} tekens.", "At least {n} characters.").format(n=self.MINIMUM)
        lay.addWidget(label(uitleg, "klein"))
        self.nu: QLineEdit | None = None
        if huidig:
            self.nu = QLineEdit()
            self.nu.setEchoMode(QLineEdit.EchoMode.Password)
            self.nu.setPlaceholderText(t("Huidig wachtwoord", "Current password"))
            lay.addWidget(self.nu)
        self.een = QLineEdit()
        self.een.setEchoMode(QLineEdit.EchoMode.Password)
        self.een.setPlaceholderText(t("Nieuw wachtwoord", "New password"))
        self.twee = QLineEdit()
        self.twee.setEchoMode(QLineEdit.EchoMode.Password)
        self.twee.setPlaceholderText(t("Nog een keer", "Once more"))
        lay.addWidget(self.een)
        lay.addWidget(self.twee)
        for veld in (self.nu, self.een, self.twee):
            if veld is not None:
                veld.setAccessibleName(veld.placeholderText())   # a placeholder is no name for a screen reader
        self.fout = label("", "fout")
        lay.addWidget(self.fout)
        self.oog = Knop(t("Laten zien", "Show"), "stil", "lijn:oog")
        self.oog.setCheckable(True)
        self.oog.toggled.connect(self.laat_zien)
        lay.addWidget(self.oog, 0, Qt.AlignmentFlag.AlignLeft)
        knoppen = QHBoxLayout()
        knoppen.addStretch(1)
        weg = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        weg.clicked.connect(self.reject)
        self.ok = Knop(t("Wachtwoord instellen", "Set password"), "hoofd", "lijn:slot")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self.accept)
        knoppen.addWidget(weg)
        knoppen.addWidget(self.ok)
        lay.addLayout(knoppen)
        self.een.textChanged.connect(self.controleer)
        self.twee.textChanged.connect(self.controleer)
        if self.nu is not None:
            self.nu.textChanged.connect(self.controleer)

    def laat_zien(self, aan: bool) -> None:
        for veld in (self.een, self.twee, self.nu):
            if veld is not None:
                veld.setEchoMode(QLineEdit.EchoMode.Normal if aan else QLineEdit.EchoMode.Password)

    def controleer(self) -> None:
        a, b = self.een.text(), self.twee.text()
        self.ok.setEnabled(len(a) >= self.MINIMUM and a == b and (self.nu is None or bool(self.nu.text())))
        if a and len(a) < self.MINIMUM:
            self.fout.setText(t("Nog te kort.", "Still too short."))
        elif a and b and a != b:
            self.fout.setText(t("De twee wachtwoorden zijn niet hetzelfde.", "The two passwords are not the same."))
        else:
            self.fout.setText("")

    @property
    def wachtwoord(self) -> str:
        return self.een.text()

    @property
    def huidig_wachtwoord(self) -> str:
        return self.nu.text() if self.nu is not None else ""
