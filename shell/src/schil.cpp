#include "schil.h"

#include "dbusnaam.h"
#include "instellingen.h"

#include <QDBusConnection>
#include <QDBusArgument>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusMetaType>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusVariant>
#include <QDBusServiceWatcher>
#include <QGuiApplication>
#include <QMargins>
#include <QPainterPath>
#include <QRegion>
#include <QScreen>
#include <QTimer>
#include <QUrl>
#include <QWindow>

#include <memory>

#ifdef BUGOS_LAYERSHELL
#include <LayerShellQt/Window>
#endif
#ifdef BUGOS_BLUR
#include <KWindowEffects>
#endif

// Een sneltoets zoals kglobalaccel hem over D-Bus stuurt: (ai), een rijtje van vier toetscodes (Qt-codes, 0 = leeg).
struct Sneltoets {
    QList<int> codes;
};
Q_DECLARE_METATYPE(Sneltoets)
static QDBusArgument &operator<<(QDBusArgument &arg, const Sneltoets &t)
{
    arg.beginStructure();
    arg << t.codes;
    arg.endStructure();
    return arg;
}
static const QDBusArgument &operator>>(const QDBusArgument &arg, Sneltoets &t)
{
    arg.beginStructure();
    arg >> t.codes;
    arg.endStructure();
    return arg;
}

namespace {
const QString KGLOBALACCEL = QStringLiteral("org.kde.kglobalaccel");
// Dezelfde namen als Plasma (shellcorona.cpp): een eigen keuze in Systeeminstellingen > Sneltoetsen geldt zo ook hier.
const QStringList STARTMENU_ACTIE{QStringLiteral("plasmashell"), QStringLiteral("activate application launcher"),
                                  QStringLiteral("plasmashell"), QStringLiteral("Activate Application Launcher")};
// Win+X: the quick link menu of the Start button. Plasma has no such action, so the name is BugOS's own, in the same
// component (its signal arrives on the same path as the Start menu's).
const QStringList SNELLE_LIJST_ACTIE{QStringLiteral("plasmashell"), QStringLiteral("bugos quick link menu"),
                                     QStringLiteral("plasmashell"), QStringLiteral("Quick Link Menu")};
// Win+A (the quick menu), Win+N (the notifications) and Win+1 to Win+9 (the apps on the taskbar, with Plasma's own names for
// them, so keys that you chose in the classic session stay).
const QString QUICK_MENU = QStringLiteral("bugos quick menu"), NOTIFICATIONS = QStringLiteral("bugos notifications");
const QString TASK_ENTRY = QStringLiteral("activate task manager entry ");
constexpr int TASK_KEYS = 9;
// KWin's own action to close the window with the keyboard: Alt+F4, or the keys you chose for it.
const QStringList CLOSE_ACTION{QStringLiteral("kwin"), QStringLiteral("Window Close")};
// kglobalaccel: SetShortcutFlag (kglobalaccel_interface): SetPresent = 2, NoAutoloading = 4, IsDefault = 8
// (nagegaan in de VM: vlag 8 zet de standaardtoets, 1 is geen geldige vlag).
constexpr uint IS_DEFAULT = 8;   // KGlobalAccel::SetShortcutFlag: SetPresent=2, NoAutoloading=4, IsDefault=8 (1 bestaat niet)
constexpr uint SET_PRESENT = 2;
}

Schil::Schil(QObject *ouder)
    : QObject(ouder)
{
    connect(qGuiApp, &QGuiApplication::primaryScreenChanged, this, &Schil::hoofdSchermVeranderd);
    connect(qGuiApp, &QGuiApplication::screenAdded, this, &Schil::hoofdSchermVeranderd);
    connect(qGuiApp, &QGuiApplication::screenRemoved, this, &Schil::hoofdSchermVeranderd);
    connect(&m_outputOrder, &OutputOrder::changed, this, &Schil::hoofdSchermVeranderd);
    m_outputOrder.start();
    // KWin leaves show-desktop mode by itself (a window is activated, Win+D, an app opens) and says so with this
    // signal: the shell follows it, so 'Show desktop' on the taskbar menu always toggles from the real state.
    QDBusConnection::sessionBus().connect(QStringLiteral("org.kde.KWin"), QStringLiteral("/KWin"),
                                          QStringLiteral("org.kde.KWin"), QStringLiteral("showingDesktopChanged"),
                                          this, SLOT(kwinBureaublad(bool)));
}

void Schil::sneltoetsenAanmelden()
{
    qDBusRegisterMetaType<Sneltoets>();
    qDBusRegisterMetaType<QList<Sneltoets>>();
    auto bus = QDBusConnection::sessionBus();
    // Het signaal van kglobalaccel als de sneltoets wordt ingedrukt (ook als hij er nu nog niet is).
    bus.connect(KGLOBALACCEL, QStringLiteral("/component/plasmashell"), QStringLiteral("org.kde.kglobalaccel.Component"),
                QStringLiteral("globalShortcutPressed"), this, SLOT(sneltoetsIngedrukt(QString, QString, qlonglong)));
    bus.connect(KGLOBALACCEL, QStringLiteral("/component/kwin"), QStringLiteral("org.kde.kglobalaccel.Component"),
                QStringLiteral("globalShortcutPressed"), this, SLOT(sneltoetsIngedrukt(QString, QString, qlonglong)));
    auto aanmelden = [bus]() mutable {
        auto bericht = [](const QString &methode) {
            return QDBusMessage::createMethodCall(KGLOBALACCEL, QStringLiteral("/kglobalaccel"),
                                                  QStringLiteral("org.kde.KGlobalAccel"), methode);
        };
        // Like KGlobalAccel::setDefaultShortcut and then setShortcut (with autoloading): first the default, then make it
        // active. A key you chose yourself is kept by kglobalaccel (the answer is what holds now). In order (D-Bus keeps
        // it), without waiting: kglobalaccel lives in KWin, which must never make the shell hang.
        auto meld = [&](const QStringList &actie, const QList<Sneltoets> &toetsen) {
            QDBusMessage registreer = bericht(QStringLiteral("doRegister"));
            registreer << actie;
            QDBusMessage standaard = bericht(QStringLiteral("setShortcutKeys"));
            standaard << actie << QVariant::fromValue(toetsen) << IS_DEFAULT;
            QDBusMessage actief = bericht(QStringLiteral("setShortcutKeys"));
            actief << actie << QVariant::fromValue(toetsen) << SET_PRESENT;
            bus.asyncCall(registreer);
            bus.asyncCall(standaard);
            bus.asyncCall(actief);
        };
        // Alleen de Meta-toets (Qt::Key_Meta, zoals kglobalaccel hem bij 'alleen Meta' meldt), en Alt+F1.
        meld(STARTMENU_ACTIE, {Sneltoets{{int(Qt::Key_Meta), 0, 0, 0}},
                               Sneltoets{{(Qt::ALT | Qt::Key_F1).toCombined(), 0, 0, 0}}});
        meld(SNELLE_LIJST_ACTIE, {Sneltoets{{(Qt::META | Qt::Key_X).toCombined(), 0, 0, 0}}});
        const auto own = [&](const QString &action, const QString &name, Qt::Key key) {
            meld({STARTMENU_ACTIE.at(0), action, STARTMENU_ACTIE.at(2), name}, {Sneltoets{{(Qt::META | key).toCombined(), 0, 0, 0}}});
        };
        own(QUICK_MENU, QStringLiteral("Quick Menu"), Qt::Key_A);
        own(NOTIFICATIONS, QStringLiteral("Notifications"), Qt::Key_N);
        for (int i = 1; i <= TASK_KEYS; ++i)
            own(TASK_ENTRY + QString::number(i), QStringLiteral("Activate Task Manager Entry %1").arg(i), Qt::Key(Qt::Key_0 + i));
    };
    auto *wachter = new QDBusServiceWatcher(KGLOBALACCEL, bus, QDBusServiceWatcher::WatchForRegistration, this);
    connect(wachter, &QDBusServiceWatcher::serviceRegistered, this, aanmelden);
    if (bus.interface() && bus.interface()->isServiceRegistered(KGLOBALACCEL))
        aanmelden();
}

void Schil::sneltoetsIngedrukt(const QString &onderdeel, const QString &actie, qlonglong tijd)
{
    Q_UNUSED(tijd)
    if (onderdeel == STARTMENU_ACTIE.at(0) && actie == STARTMENU_ACTIE.at(1))
        Q_EMIT startmenu();
    else if (onderdeel == SNELLE_LIJST_ACTIE.at(0) && actie == SNELLE_LIJST_ACTIE.at(1))
        Q_EMIT snelleLijst();
    else if (onderdeel == STARTMENU_ACTIE.at(0) && actie == QUICK_MENU)
        Q_EMIT quickMenuKey();
    else if (onderdeel == STARTMENU_ACTIE.at(0) && actie == NOTIFICATIONS)
        Q_EMIT notificationsKey();
    else if (onderdeel == STARTMENU_ACTIE.at(0) && actie.startsWith(TASK_ENTRY))
        Q_EMIT taskKey(actie.mid(TASK_ENTRY.size()).toInt());
    else if (onderdeel == CLOSE_ACTION.at(0) && actie == CLOSE_ACTION.at(1)) {
        // KWin closes an app or a menu itself, but does nothing when the desktop or the taskbar has the keyboard.
        const QWindow *window = QGuiApplication::focusWindow();
        const QString kind = window ? window->property("soort").toString() : QString();   // LaagVenster.qml
        if (kind == QLatin1String("achtergrond") || kind.startsWith(QLatin1String("paneel")))
            Q_EMIT closeKey();
    }
}

QString Schil::hoofdSchermNaam() const
{
    // The first monitor of KWin's order that is there. Qt's own primaryScreen() is only the first one KWin announced: 'Make
    // main screen' in Settings did nothing for Start, the notifications and the tray (B192).
    const QList<QScreen *> screens = QGuiApplication::screens();
    for (const QString &name : m_outputOrder.names()) {
        for (const QScreen *screen : screens) {
            if (screen->name() == name)
                return name;
        }
    }
    const QScreen *s = QGuiApplication::primaryScreen();
    return s ? s->name() : QString();
}

bool Schil::aanmelden()
{
    auto bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return false;
    bus.registerObject(QStringLiteral("/PlasmaShell"), this, QDBusConnection::ExportScriptableSlots);
    sneltoetsenAanmelden();
    // Is de naam (nog) van een ander (een Plasma die net stopt, of die er per ongeluk ook is), dan probeert
    // DbusNaam::neem het elke twee seconden opnieuw, een minuut lang. Zonder die naam doet de Windows-toets niets
    // (KWin roept activateLauncherMenu aan op org.kde.plasmashell).
    return DbusNaam::neem(QStringLiteral("org.kde.plasmashell"), this, [this]() { naamBinnen(); });
}

QString Schil::snapLayouts(const QString &request)
{
    snapChosen(QString());   // one that still waits: nothing was chosen
    if (calledFromDBus()) {
        setDelayedReply(true);
        m_snapCall = message();
    }
    Q_EMIT snapLayoutsAsked(request);
    return QString();
}

void Schil::snapChosen(const QString &part)
{
    if (m_snapCall.type() != QDBusMessage::MethodCallMessage)
        return;
    QDBusConnection::sessionBus().send(m_snapCall.createReply(part));
    m_snapCall = QDBusMessage();
}

void Schil::naamBinnen()
{
    m_isBureaublad = true;
    Q_EMIT bureaubladNaam();
    if (m_klaarGevraagd) {
        stuurKsplash();
        return;
    }
    // Vangnet: zegt de QML het niet (de taakbalk tekende nooit, bijvoorbeeld zonder beeldscherm), dan na tien seconden
    // toch. Een bureaublad zonder taakbalk is beter dan een opstartscherm dat er veertig seconden over doet.
    QTimer::singleShot(10000, this, [this]() { stuurKsplash(); });
}

void Schil::bureaubladKlaar()
{
    // Nog niet het bureaublad van deze sessie (de naam komt misschien later, of nooit: met --geen-dbus naast Plasma)?
    // Dan onthouden; naamBinnen stuurt het dan.
    if (!m_isBureaublad) {
        m_klaarGevraagd = true;
        return;
    }
    stuurKsplash();
}

void Schil::stuurKsplash()
{
    if (m_ksplashGemeld || !m_isBureaublad)
        return;
    m_ksplashGemeld = true;
    // Zoals plasmashell (shellcorona.cpp): org.kde.KSplash /KSplash setStage("desktop"), zonder te wachten. Draait
    // het opstartscherm nog niet, dan start D-Bus 'plasma_waitforname org.kde.KSplash' (de .service van KSplash), die
    // even wacht tot het er is; zo komt de stap ook aan als de schil sneller is dan het opstartscherm. Is er geen
    // opstartscherm (uitgezet), dan geeft dat na een paar tellen een fout die niemand ziet.
    QDBusMessage m = QDBusMessage::createMethodCall(QStringLiteral("org.kde.KSplash"), QStringLiteral("/KSplash"),
                                                    QStringLiteral("org.kde.KSplash"), QStringLiteral("setStage"));
    m << QStringLiteral("desktop");
    QDBusConnection::sessionBus().call(m, QDBus::NoBlock);
}

void Schil::setWallpaper(const QString &wallpaperPlugin, const QVariantMap &parameters, uint screenNum)
{
    Q_UNUSED(screenNum)
    auto fout = [this](const QString &tekst) {
        if (calledFromDBus())
            sendErrorReply(QDBusError::NotSupported, tekst);
    };
    // Alleen een foto (dat is wat het achtergrondportaal van KDE vraagt); een kleur of een diavoorstelling kent de
    // schil niet.
    if (wallpaperPlugin != QLatin1String("org.kde.image")) {
        fout(QStringLiteral("bugos-shell kent alleen org.kde.image"));
        return;
    }
    // Een bestand op deze computer: file:///... of een gewoon pad. Nooit iets van internet ophalen.
    const QString tekst = parameters.value(QStringLiteral("Image")).toString();
    const QUrl url(tekst);
    const QString pad = url.isLocalFile() ? url.toLocalFile() : (tekst.startsWith(QLatin1Char('/')) ? tekst : QString());
    if (pad.isEmpty()) {
        fout(QStringLiteral("Image moet een bestand op deze computer zijn"));
        return;
    }
    // Het portaal vraagt het voor elk scherm apart, vlak na elkaar, met dezelfde foto: één keer kopiëren is genoeg.
    if (pad == m_laatsteAchtergrond && m_achtergrondKlok.isValid() && m_achtergrondKlok.elapsed() < 10000)
        return;
    if (!m_instellingen) {
        fout(QStringLiteral("De achtergrond bewaren lukte niet"));
        return;
    }
    // The answer comes when the photo is copied, or not.
    const bool first = !m_wallpaperCalls.contains(pad);
    QList<QDBusMessage> &calls = m_wallpaperCalls[pad];
    if (calledFromDBus()) {
        setDelayedReply(true);
        calls << message();
    }
    if (!first)
        return;
    m_instellingen->achtergrondVanBuiten(pad, [this, pad](const QString &error) {
        for (const QDBusMessage &call : m_wallpaperCalls.take(pad))
            QDBusConnection::sessionBus().send(error.isEmpty() ? call.createReply() : call.createErrorReply(QDBusError::NotSupported, error));
        if (error.isEmpty()) {
            m_laatsteAchtergrond = pad;
            m_achtergrondKlok.start();
        }
    });
}

void Schil::activateLauncherMenu()
{
    Q_EMIT startmenu();
}

void Schil::toggleDashboard()
{
    Q_EMIT startmenu();
}

void Schil::showDesktop(bool tonen)
{
    Q_EMIT bureaublad(tonen);
}

bool Schil::heeftLagen() const
{
#ifdef BUGOS_LAYERSHELL
    return qEnvironmentVariable("XDG_SESSION_TYPE") == QLatin1String("wayland")
        || qEnvironmentVariableIsSet("WAYLAND_DISPLAY");
#else
    return false;
#endif
}

bool Schil::laag(QWindow *venster, const QString &soortMetRand, int marge)
{
#ifdef BUGOS_LAYERSHELL
    if (!venster || !heeftLagen())
        return false;
    using W = LayerShellQt::Window;
    W *l = W::get(venster);
    if (!l)
        return false;
    // "-boven": the taskbar is at the top of the screen (Settings > Taskbar > Place): the bar and the menus that
    // open from it (start menu, quick menu, calendar, notification centre) hang from the top edge instead.
    const bool boven = soortMetRand.endsWith(QLatin1String("-boven"));
    const QString soort = boven ? soortMetRand.chopped(6) : soortMetRand;
    const W::Anchor rand = boven ? W::AnchorTop : W::AnchorBottom;
    // KWin takes the kind of the window from this name. While it shows the desktop (Win+D) it hides every window but a "desktop" and
    // a "dock": with names of our own the wallpaper, the icons and the taskbar went too, and the screen was black (B746).
    l->setScope(soort == QLatin1String("achtergrond") ? QStringLiteral("desktop")
                : soort == QLatin1String("paneel") ? QStringLiteral("dock")
                                                   : QStringLiteral("bugos-") + soort);
#ifdef BUGOS_LAYERSHELL_SCHERM
    // De taakbalk en de achtergrond horen bij één scherm: vast aan dat scherm, niet 'waar de compositor wil'. Zonder
    // dit kwamen de taakbalken van alle schermen soms op één scherm terecht, op elkaar gestapeld (2026-11).
    if (soort == QLatin1String("paneel") || soort == QLatin1String("achtergrond"))
        l->setScreen(venster->screen());
#endif
    if (soort == QLatin1String("paneel")) {
        l->setLayer(W::LayerTop);
        l->setAnchors(W::Anchors(rand | W::AnchorLeft | W::AnchorRight));
        // The room windows leave free: the bar's height until the QML says otherwise with ruimte() (a floating bar
        // also reserves its margin, a bar that hides reserves nothing). The QML calls it again whenever the size,
        // style, place or hiding changes, so there is no heightChanged connection here any more: the window can be
        // taller than the room it reserves (the soft shadow of a floating bar). Once ruimte() was used, a re-anchor
        // (bottom <-> top) keeps that room instead of falling back to the window's height.
        const QVariant gegeven = venster->property("bugosRuimte");
        l->setExclusiveZone(gegeven.isValid() ? gegeven.toInt() : venster->height());
        // A click on the taskbar leaves the keyboard with the window you were in. With OnDemand KWin gave it to the
        // taskbar at every click, and when the bar came back over a full-screen game, and it stayed there after Start or
        // the calendar closed: what you typed went nowhere (B193). See takeKeyboard().
        l->setKeyboardInteractivity(venster->property("bugosKeyboard").toBool() ? W::KeyboardInteractivityOnDemand
                                                                                 : W::KeyboardInteractivityNone);
    } else if (soort == QLatin1String("links") || soort == QLatin1String("rechts")) {
        l->setLayer(W::LayerTop);
        l->setAnchors(W::Anchors(rand | (soort == QLatin1String("links") ? W::AnchorLeft : W::AnchorRight)));
        // marge is the distance to the bar (more while the bar can hide: it then reserves no room itself); from the
        // side of the screen it stays at most 8 px.
        const int zij = qMin(marge, 8);
        l->setMargins(boven ? QMargins(zij, marge, zij, 0) : QMargins(zij, 0, zij, marge));
        l->setExclusiveZone(0);
        // Het startmenu moet je kunnen intypen (zoeken), ook als het met de Meta-toets openging.
        l->setKeyboardInteractivity(W::KeyboardInteractivityExclusive);
    } else if (soort == QLatin1String("bij")) {
        // The quick menu, the calendar and the notification centre above a tray that sits next to the apps on a dock
        // (Settings > Taskbar > Clock and quick menu): anchored on the left, at the x the QML gives (vanLinks).
        l->setLayer(W::LayerTop);
        l->setAnchors(W::Anchors(rand | W::AnchorLeft));
        const int links = qMax(0, venster->property("vanLinks").toInt());
        l->setMargins(boven ? QMargins(links, marge, 0, 0) : QMargins(links, 0, 0, marge));
        l->setExclusiveZone(0);
        l->setKeyboardInteractivity(W::KeyboardInteractivityExclusive);
    } else if (soort == QLatin1String("midden")) {
        // The start menu above a centred taskbar: in the middle, like the Start button it belongs to.
        l->setLayer(W::LayerTop);
        l->setAnchors(W::Anchors(rand));
        l->setMargins(boven ? QMargins(0, marge, 0, 0) : QMargins(0, 0, 0, marge));
        l->setExclusiveZone(0);
        l->setKeyboardInteractivity(W::KeyboardInteractivityExclusive);
    } else if (soort == QLatin1String("melding")) {
        l->setLayer(W::LayerOverlay);
        l->setAnchors(W::Anchors(W::AnchorBottom | W::AnchorRight));
        l->setMargins(QMargins(0, 0, marge, marge));
        l->setExclusiveZone(0);
        l->setKeyboardInteractivity(W::KeyboardInteractivityNone);
    } else if (soort == QLatin1String("osd")) {
        l->setLayer(W::LayerOverlay);
        l->setAnchors(W::Anchors(W::AnchorBottom));
        l->setMargins(QMargins(0, 0, 0, marge));
        l->setExclusiveZone(0);
        l->setKeyboardInteractivity(W::KeyboardInteractivityNone);
    } else if (soort == QLatin1String("achtergrond")) {
        l->setLayer(W::LayerBackground);
        l->setAnchors(W::Anchors(W::AnchorTop | W::AnchorBottom | W::AnchorLeft | W::AnchorRight));
        l->setExclusiveZone(-1);
        // The desktop takes the keyboard when you click it, like Windows: Esc cancels a selection rectangle, Ctrl+A
        // selects every icon (Bureaublad.qml). KWin also gives it the keyboard when no window is left, and with Win+D.
        l->setKeyboardInteractivity(W::KeyboardInteractivityOnDemand);
    } else if (soort == QLatin1String("menu")) {
        // menu, uitleg and preview: exclusive zone -1, so the place plaats() gives is from the top left of the screen
        // itself, whatever edge the taskbar is on (with 0, a bar at the top would push them down by its height).
        l->setLayer(W::LayerOverlay);
        l->setAnchors(W::Anchors(W::AnchorTop | W::AnchorLeft));
        l->setMargins(QMargins(marge, marge, 0, 0));
        l->setExclusiveZone(-1);
        l->setKeyboardInteractivity(W::KeyboardInteractivityExclusive);
    } else if (soort == QLatin1String("uitleg")) {
        // De uitleg als je een knop op de taakbalk aanwijst (een tooltip): boven alles, op de plek die plaats()
        // zet, zonder toetsenbord. Hij pakt ook de muis niet (Qt::WindowTransparentForInput in de QML).
        l->setLayer(W::LayerOverlay);
        l->setAnchors(W::Anchors(W::AnchorTop | W::AnchorLeft));
        l->setMargins(QMargins(marge, marge, 0, 0));
        l->setExclusiveZone(-1);
        l->setKeyboardInteractivity(W::KeyboardInteractivityNone);
    } else if (soort == QLatin1String("preview")) {
        // Window previews above a taskbar button (WindowPreview.qml, like Windows 11): above everything, at the place
        // plaats() sets. Unlike the tooltip it takes the mouse (click a thumbnail, its close button), but never the
        // keyboard: the window you were typing in keeps the focus.
        l->setLayer(W::LayerOverlay);
        l->setAnchors(W::Anchors(W::AnchorTop | W::AnchorLeft));
        l->setMargins(QMargins(marge, marge, 0, 0));
        l->setExclusiveZone(-1);
        l->setKeyboardInteractivity(W::KeyboardInteractivityNone);
    } else if (soort == QLatin1String("overlay")) {
        // The controller overlay (ControllerOverlay.qml): the overlay layer, so it is above a fullscreen game, on the
        // left like the Xbox Game Bar's guide, and with the keyboard while it is open (Esc and the arrows work too).
        l->setLayer(W::LayerOverlay);
        l->setAnchors(W::Anchors(W::AnchorLeft));
        l->setMargins(QMargins(marge, 0, 0, 0));
        l->setExclusiveZone(-1);
        l->setKeyboardInteractivity(W::KeyboardInteractivityExclusive);
    } else if (soort == QLatin1String("vangnet")) {
        l->setLayer(W::LayerTop);
        l->setAnchors(W::Anchors(W::AnchorTop | W::AnchorBottom | W::AnchorLeft | W::AnchorRight));
        l->setExclusiveZone(-1);
        l->setKeyboardInteractivity(W::KeyboardInteractivityNone);
    } else {
        return false;
    }
    return true;
#else
    Q_UNUSED(venster)
    Q_UNUSED(soortMetRand)
    Q_UNUSED(marge)
    return false;
#endif
}

bool Schil::ruimte(QWindow *venster, int zone)
{
#ifdef BUGOS_LAYERSHELL
    if (!venster || !heeftLagen())
        return false;
    LayerShellQt::Window *l = LayerShellQt::Window::get(venster);
    if (!l)
        return false;
    l->setExclusiveZone(qMax(0, zone));
    venster->setProperty("bugosRuimte", qMax(0, zone));   // for laag() when the bar moves to the other edge
    return true;
#else
    Q_UNUSED(venster)
    Q_UNUSED(zone)
    return false;
#endif
}

void Schil::takeKeyboard(QWindow *window, bool take)
{
#ifdef BUGOS_LAYERSHELL
    LayerShellQt::Window *l = window && heeftLagen() ? LayerShellQt::Window::get(window) : nullptr;
    if (!l)
        return;
    window->setProperty("bugosKeyboard", take);   // for laag() when the bar moves to the other edge
    l->setKeyboardInteractivity(take ? LayerShellQt::Window::KeyboardInteractivityOnDemand
                                     : LayerShellQt::Window::KeyboardInteractivityNone);
#else
    Q_UNUSED(window)
    Q_UNUSED(take)
#endif
}

// Rectangles from QML (Qt.rect(...), in window coordinates) as one region. straal > 0: with rounded corners (for
// the blur behind a rounded bar).
static QRegion vlakkenNaarRegio(const QVariantList &vlakken, int straal)
{
    QRegion regio;
    for (const QVariant &v : vlakken) {
        const QRect r = v.toRectF().toAlignedRect();
        if (r.isEmpty())
            continue;
        if (straal <= 0) {
            regio += r;
            continue;
        }
        QPainterPath pad;
        pad.addRoundedRect(QRectF(r), straal, straal);
        regio += QRegion(pad.toFillPolygon().toPolygon());
    }
    return regio;
}

void Schil::invoer(QWindow *venster, const QVariantList &vlakken)
{
    if (!venster)
        return;
    // QWindow::setMask is the input region on Wayland: clicks outside it go to the window below. An empty list
    // means the whole window again.
    venster->setMask(vlakkenNaarRegio(vlakken, 0));
}

bool Schil::vervaag(QWindow *venster, bool aan, const QVariantList &vlakken, int straal)
{
#ifdef BUGOS_BLUR
    if (!venster)
        return false;
    KWindowEffects::enableBlurBehind(venster, aan, aan ? vlakkenNaarRegio(vlakken, straal) : QRegion());
    return true;
#else
    Q_UNUSED(venster)
    Q_UNUSED(aan)
    Q_UNUSED(vlakken)
    Q_UNUSED(straal)
    return false;
#endif
}

bool Schil::plaats(QWindow *venster, int x, int y)
{
#ifdef BUGOS_LAYERSHELL
    if (!venster || !heeftLagen())
        return false;
    LayerShellQt::Window *l = LayerShellQt::Window::get(venster);
    if (!l)
        return false;
    l->setMargins(QMargins(qMax(0, x), qMax(0, y), 0, 0));
    return true;
#else
    if (venster)
        venster->setPosition(x, y);
    return false;
#endif
}

void Schil::kwinBureaublad(bool tonen)
{
    m_bureaubladGetoond = tonen;
    Q_EMIT bureaublad(tonen);
}

void Schil::bureaubladWissel()
{
    // Ask KWin whether it shows the desktop now, then ask for the other state. A flag kept in the shell went stale
    // whenever KWin left show-desktop mode on its own, and the next 'Show desktop' then did nothing.
    QDBusMessage vraag = QDBusMessage::createMethodCall(QStringLiteral("org.kde.KWin"), QStringLiteral("/KWin"),
                                                        QStringLiteral("org.freedesktop.DBus.Properties"),
                                                        QStringLiteral("Get"));
    vraag << QStringLiteral("org.kde.KWin") << QStringLiteral("showingDesktop");
    auto *wacht = new QDBusPendingCallWatcher(QDBusConnection::sessionBus().asyncCall(vraag, 2000), this);
    connect(wacht, &QDBusPendingCallWatcher::finished, this, [this](QDBusPendingCallWatcher *w) {
        QDBusPendingReply<QDBusVariant> antwoord = *w;
        w->deleteLater();
        // Without an answer (an older KWin): the last state KWin reported, or that this shell asked for.
        const bool nu = antwoord.isError() ? m_bureaubladGetoond : antwoord.value().variant().toBool();
        bureaubladTonen(!nu);
    });
}

void Schil::bureaubladTonen(bool tonen)
{
    m_bureaubladGetoond = tonen;
    QDBusMessage m = QDBusMessage::createMethodCall(QStringLiteral("org.kde.KWin"), QStringLiteral("/KWin"),
                                                    QStringLiteral("org.kde.KWin"), QStringLiteral("showDesktop"));
    m << tonen;
    QDBusConnection::sessionBus().call(m, QDBus::NoBlock);
}
