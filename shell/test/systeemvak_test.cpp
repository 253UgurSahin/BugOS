// Test van het systeemvak van bugos-shell (Systeemvak, Vakwachter, de menu's) met twee nep-apps op een eigen D-Bus.
// Draai binnen dbus-run-session (tools/test_shell_dbus.sh doet dat). Eén programma met twee verbindingen met de bus:
// de schil (de host, en zelf de watcher, want er is geen kded) en de nep-apps (een eigen naam op de bus).
//   app 1: KDE-stijl (een dienstnaam), pictogram als naam, een menu met een scheiding, een vinkje, een verborgen regel
//          en een sneltoets-teken (_Openen)
//   app 2: Ayatana-stijl (alleen een pad), pictogram als pixels (IconPixmap)
// "systeemvak-test busy": an app that gives no answer for half a minute; apart, because it takes that long.
#include "../src/activation.h"
#include "../src/dbusmenu.h"
#include "../src/systeemvak.h"
#include "silentdrive.h"

#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusMetaType>
#include <QDBusObjectPath>
#include <QDBusVirtualObject>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QGuiApplication>
#include <QIcon>
#include <QTemporaryDir>
#include <QThread>
#include <QTimer>
#include <QUrl>
#include <QtEndian>

#include <atomic>
#include <cstdio>
#include <functional>
#include <sys/stat.h>

static int fouten = 0;
static void klopt(bool goed, const char *wat)
{
    std::printf("%s%s\n", goed ? "OK    " : "FOUT  ", wat);
    if (!goed)
        ++fouten;
}

static bool wacht(const std::function<bool()> &klaar, int ms = 5000)
{
    QElapsedTimer t;
    t.start();
    while (!klaar() && t.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    return klaar();
}

// What the fake apps were asked, in the order it came (both live on the same thread).
static QStringList s_heard;

class NepItem : public QObject
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.kde.StatusNotifierItem")
    Q_PROPERTY(QString Id READ id)
    Q_PROPERTY(QString Title READ title)
    Q_PROPERTY(QString Status READ status)
    Q_PROPERTY(QString Category READ category)
    Q_PROPERTY(QString IconName READ iconName)
    Q_PROPERTY(QString IconThemePath READ iconThemePath)
    Q_PROPERTY(VakPixmaps IconPixmap READ iconPixmap)
    Q_PROPERTY(QString AttentionIconName READ attentionIconName)
    Q_PROPERTY(bool ItemIsMenu READ itemIsMenu)
    Q_PROPERTY(QDBusObjectPath Menu READ menu)
    Q_PROPERTY(VakTooltip ToolTip READ toolTip)
public:
    QString titel = QStringLiteral("Nep-app");
    QString naam = QStringLiteral("steam");
    QString state = QStringLiteral("Active"), attention;
    QString themaPad;
    VakPixmaps pixmaps;
    QString menuPad = QStringLiteral("/MenuBar");
    QString tipTekst = QStringLiteral("Draait");
    int geactiveerd = 0;

    QString id() const { return QStringLiteral("nep"); }
    QString title() const { return titel; }
    QString status() const { return state; }
    QString category() const { return QStringLiteral("ApplicationStatus"); }
    QString iconName() const { return naam; }
    QString attentionIconName() const { return attention; }
    QString iconThemePath() const { return themaPad; }
    VakPixmaps iconPixmap() const { return pixmaps; }
    bool itemIsMenu() const { return false; }
    QDBusObjectPath menu() const { return QDBusObjectPath(menuPad); }
    VakTooltip toolTip() const { return VakTooltip{QString(), {}, titel, tipTekst}; }

public Q_SLOTS:
    Q_SCRIPTABLE void ProvideXdgActivationToken(const QString &token) { s_heard << QStringLiteral("token ") + token; }
    Q_SCRIPTABLE void Activate(int, int)
    {
        s_heard << QStringLiteral("Activate");
        ++geactiveerd;
    }
    Q_SCRIPTABLE void SecondaryActivate(int, int) { s_heard << QStringLiteral("SecondaryActivate"); }
    Q_SCRIPTABLE void ContextMenu(int, int) { s_heard << QStringLiteral("ContextMenu"); }
    Q_SCRIPTABLE void Scroll(int delta, const QString &direction) { s_heard << QStringLiteral("Scroll %1 %2").arg(delta).arg(direction); }
};

class NepMenu : public QObject
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "com.canonical.dbusmenu")
public:
    QList<int> geklikt;
    int voorbereid = 0;

public Q_SLOTS:
    Q_SCRIPTABLE uint GetLayout(int, int, const QStringList &, MenuOnderdeel &laag)
    {
        auto regel = [](int id, QVariantMap e) { MenuOnderdeel o; o.id = id; o.eigenschappen = e; return o; };
        laag = MenuOnderdeel();
        laag.kinderen << regel(1, {{QStringLiteral("label"), QStringLiteral("_Openen")}})
                      << regel(2, {{QStringLiteral("type"), QStringLiteral("separator")}})
                      << regel(3, {{QStringLiteral("label"), QStringLiteral("Stil")},
                                   {QStringLiteral("toggle-type"), QStringLiteral("checkmark")},
                                   {QStringLiteral("toggle-state"), 1}})
                      << regel(4, {{QStringLiteral("label"), QStringLiteral("Verborgen")}, {QStringLiteral("visible"), false}})
                      << regel(5, {{QStringLiteral("label"), QStringLiteral("Stoppen")}, {QStringLiteral("enabled"), false}});
        MenuOnderdeel sub = regel(6, {{QStringLiteral("label"), QStringLiteral("Meer")},
                                      {QStringLiteral("children-display"), QStringLiteral("submenu")}});
        sub.kinderen << regel(7, {{QStringLiteral("label"), QStringLiteral("Over__app")}});
        laag.kinderen << sub;
        return 1;
    }
    Q_SCRIPTABLE bool AboutToShow(int) { ++voorbereid; return false; }
    Q_SCRIPTABLE void Event(int id, const QString &soort, const QDBusVariant &, uint)
    {
        if (soort == QLatin1String("clicked")) {
            s_heard << QStringLiteral("menu %1").arg(id);
            geklikt << id;
        }
    }
};

// A menu whose items have any form, also one that is not a menu item.
template<typename T>
struct AnyMenu {
    T items;
};
template<typename T>
static QDBusArgument &operator<<(QDBusArgument &arg, const AnyMenu<T> &m)
{
    arg.beginStructure();
    arg << 0 << QVariantMap() << m.items;
    arg.endStructure();
    return arg;
}
template<typename T>
static const QDBusArgument &operator>>(const QDBusArgument &arg, AnyMenu<T> &) { return arg; }

// A tray app whose answers can have any form, also a wrong one, or that gives none.
class AnyItem : public QDBusVirtualObject
{
public:
    QVariantMap properties;
    QVariant layout;
    std::atomic_bool hangs = false;
    std::atomic_int busy = 0;   // so many seconds before it gives its next answer
    QList<int> clicked;
    QString introspect(const QString &) const override { return QString(); }
    bool handleMessage(const QDBusMessage &message, const QDBusConnection &bus) override
    {
        if (hangs)
            return true;
        QThread::sleep(busy.exchange(0));
        if (message.member() == QLatin1String("GetAll"))
            return bus.send(message.createReply(properties));
        if (message.member() == QLatin1String("Event"))
            clicked << message.arguments().value(0).toInt();
        if (message.member() == QLatin1String("AboutToShow"))
            return bus.send(message.createReply(false));
        if (message.member() == QLatin1String("GetLayout"))
            return bus.send(message.createReply({1U, layout}));
        return false;
    }
};

// An app on a connection to the bus of its own, with an icon in the tray.
static AnyItem *trayApp(const QString &name, const QVariantMap &properties, const QVariant &layout, QThread *thread)
{
    auto *it = new AnyItem;
    it->properties = {{QStringLiteral("Title"), name}, {QStringLiteral("Status"), QStringLiteral("Active")},
                      {QStringLiteral("IconName"), QStringLiteral("steam")},
                      {QStringLiteral("Menu"), QVariant::fromValue(QDBusObjectPath("/MenuBar"))}};
    it->properties.insert(properties);
    it->layout = layout;
    QDBusConnection bus = QDBusConnection::connectToBus(QDBusConnection::SessionBus, name);
    bus.registerVirtualObject(QStringLiteral("/"), it, QDBusConnection::SubPath);
    it->moveToThread(thread);
    QDBusMessage m = QDBusMessage::createMethodCall(QStringLiteral("org.kde.StatusNotifierWatcher"), QStringLiteral("/StatusNotifierWatcher"),
                                                    QStringLiteral("org.kde.StatusNotifierWatcher"), QStringLiteral("RegisterStatusNotifierItem"));
    m << bus.baseService();
    bus.call(m, QDBus::BlockWithGui);
    return it;
}

static void newIcon(const QString &name)
{
    QDBusConnection(name).send(QDBusMessage::createSignal(QStringLiteral("/StatusNotifierItem"), QStringLiteral("org.kde.StatusNotifierItem"),
                                                          QStringLiteral("NewIcon")));
}

// B350: an app that was busy for longer than a question on D-Bus normally waits (25 seconds) lost its icon for good.
static void busyApp()
{
    Systeemvak vak(QDBusConnection::sessionBus());
    vak.start();
    QThread thread;
    thread.start();
    AnyItem *it = trayApp(QStringLiteral("Backup"), {}, {}, &thread);
    const auto title = [&] { return vak.data(vak.index(0), Systeemvak::TitelRol).toString(); };
    klopt(wacht([&] { return title() == QLatin1String("Backup"); }), "an app that copies files has an icon in the tray");
    it->properties.insert(QStringLiteral("Title"), QStringLiteral("Backup: done"));
    it->busy = 27;
    newIcon(QStringLiteral("Backup"));
    wacht([&] { return vak.rowCount() == 0; }, 26000);
    klopt(vak.rowCount() == 1, "it gives no answer for 26 seconds: its icon stays");
    klopt(wacht([&] { return title() == QLatin1String("Backup: done"); }), "and what it says after that is shown");
    QDBusConnection::disconnectFromBus(QStringLiteral("Backup"));
    thread.quit();
    thread.wait();
    delete it;
}

int main(int argc, char *argv[])
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    registreerDbusmenuTypen();
    if (argc > 1) {
        busyApp();
        std::printf("%d failed\n", fouten);
        return fouten ? 1 : 0;
    }

    QDBusConnection schilBus = QDBusConnection::sessionBus();
    QDBusConnection appBus = QDBusConnection::connectToBus(QDBusConnection::SessionBus, QStringLiteral("nep-app"));
    klopt(schilBus.isConnected() && appBus.isConnected(), "twee verbindingen met de (eigen) sessiebus");

    NepItem item1;
    NepMenu menu1;
    NepItem item2;
    item2.titel = QStringLiteral("Pixels");
    item2.naam.clear();
    item2.menuPad = QStringLiteral("/");
    VakPixmap p;
    p.breedte = p.hoogte = 16;
    p.pixels.resize(16 * 16 * 4);
    auto *px = reinterpret_cast<quint32 *>(p.pixels.data());
    for (int i = 0; i < 16 * 16; ++i)
        px[i] = qToBigEndian<quint32>(0xFFDE2F3E);   // BugOS-rood, ondoorzichtig
    item2.pixmaps << p;
    // The fake apps have a thread of their own, as real apps are programs of their own.
    QThread appDraad;
    item1.moveToThread(&appDraad);
    menu1.moveToThread(&appDraad);
    item2.moveToThread(&appDraad);
    appDraad.start();
    const auto export_ = QDBusConnection::ExportAllProperties | QDBusConnection::ExportScriptableSlots;
    appBus.registerObject(QStringLiteral("/StatusNotifierItem"), &item1, export_);
    appBus.registerObject(QStringLiteral("/MenuBar"), &menu1, QDBusConnection::ExportScriptableSlots);
    appBus.registerObject(QStringLiteral("/org/ayatana/NotificationItem/pixels"), &item2, export_);

    Systeemvak vak(schilBus);
    vak.start();
    klopt(schilBus.interface()->isServiceRegistered(QStringLiteral("org.kde.StatusNotifierWatcher")),
          "zonder kded is bugos-shell zelf de watcher");

    auto meld = [&](const QString &wat) {
        QDBusMessage m = QDBusMessage::createMethodCall(QStringLiteral("org.kde.StatusNotifierWatcher"),
                                                        QStringLiteral("/StatusNotifierWatcher"),
                                                        QStringLiteral("org.kde.StatusNotifierWatcher"),
                                                        QStringLiteral("RegisterStatusNotifierItem"));
        m << wat;
        return appBus.call(m, QDBus::BlockWithGui).type() == QDBusMessage::ReplyMessage;
    };
    klopt(meld(appBus.baseService()), "app 1 meldt zich aan met zijn dienstnaam (KDE-stijl)");
    klopt(meld(QStringLiteral("/org/ayatana/NotificationItem/pixels")), "app 2 meldt zich aan met alleen een pad (Ayatana-stijl)");

    auto rol = [&](int rij, int r) { return vak.data(vak.index(rij), r); };
    wacht([&] { return vak.rowCount() == 2 && !rol(1, Systeemvak::IcoonRol).toString().isEmpty()
                       && !rol(0, Systeemvak::TitelRol).toString().isEmpty(); });
    klopt(vak.rowCount() == 2, "twee pictogrammen in het systeemvak");
    klopt(rol(0, Systeemvak::TitelRol).toString() == QLatin1String("Nep-app")
              && rol(0, Systeemvak::IcoonRol).toString() == QLatin1String("image://icon/steam"),
          "app 1: titel en pictogram uit het thema");
    klopt(rol(0, Systeemvak::UitlegRol).toString() == QLatin1String("Nep-app\nDraait"), "app 1: de uitleg (tooltip)");
    klopt(rol(0, Systeemvak::HeeftMenuRol).toBool() && !rol(1, Systeemvak::HeeftMenuRol).toBool(),
          "app 1 heeft een menu, app 2 niet (Menu = /)");
    const QString icoon2 = rol(1, Systeemvak::IcoonRol).toString();
    klopt(icoon2.startsWith(QLatin1String("image://vak/")), "app 2: het pictogram uit de pixels (IconPixmap)");
    VakPictogrammen pictogrammen;
    QSize maat;
    const QImage beeld = pictogrammen.requestImage(icoon2.mid(12), &maat, QSize());
    klopt(maat == QSize(16, 16) && beeld.pixel(3, 3) == 0xFFDE2F3E, "app 2: de pixels komen goed over (ARGB, netwerkvolgorde)");

    // The menu of the app on this row, as the QML asks for it.
    const auto key = [&](int rij) { return rol(rij, Systeemvak::SleutelRol).toString(); };
    const auto menu = [&](int rij) {
        const QString asked = key(rij);
        QVariantList rows;
        bool answered = false;
        const auto answer = QObject::connect(&vak, &Systeemvak::menuReady, &vak, [&](const QString &sleutel, const QVariantList &regels) {
            if (sleutel == asked) {
                rows = regels;
                answered = true;
            }
        });
        vak.askMenu(asked);
        if (!wacht([&] { return answered; }))
            klopt(false, qPrintable(QStringLiteral("no answer about the menu of %1").arg(asked)));
        QObject::disconnect(answer);
        return rows;
    };
    const QVariantList m = menu(0);
    QStringList teksten;
    for (const QVariant &r : m)
        teksten << r.toMap().value(QStringLiteral("tekst")).toString();
    klopt(menu1.voorbereid == 1, "het menu krijgt eerst AboutToShow (sommige apps vullen het dan pas)");
    klopt(teksten == QStringList({QStringLiteral("Openen"), QString(), QStringLiteral("Stil"), QStringLiteral("Stoppen"),
                                  QStringLiteral("Meer")}),
          "het menu: zonder _ (sneltoets), zonder verborgen regel");
    klopt(m.size() == 5 && m.at(1).toMap().value(QStringLiteral("scheiding")).toBool()
              && m.at(2).toMap().value(QStringLiteral("gevinkt")).toBool()
              && !m.at(3).toMap().value(QStringLiteral("aan")).toBool(),
          "het menu: scheiding, vinkje en een regel die (nu) niet kan");
    const QVariantList sub = m.size() == 5 ? m.at(4).toMap().value(QStringLiteral("kinderen")).toList() : QVariantList();
    klopt(sub.size() == 1 && sub.at(0).toMap().value(QStringLiteral("tekst")).toString() == QLatin1String("Over_app"),
          "het menu: een submenu, en __ blijft één _");
    klopt(menu(1).isEmpty(), "app zonder menu: leeg (dan vraagt de schil de app zelf om zijn menu)");

    vak.menuKlik(key(0), 3);
    klopt(wacht([&] { return menu1.geklikt == QList<int>{3}; }), "een klik in het menu gaat naar de app (Event clicked)");
    klopt(vak.activeer(0, 10, 10) && wacht([&] { return item1.geactiveerd == 1; }), "klikken op het pictogram: Activate");
    klopt(s_heard == QStringList({QStringLiteral("menu 3"), QStringLiteral("Activate")}), "without a start token the app is not given one");

    // B659: an app that divides by 120 (a notch of a mouse wheel, as the panel of KDE sends it) did nothing with a 1.
    s_heard.clear();
    vak.scroll(0, 1);
    vak.scroll(0, -2);
    klopt(wacht([&] { return s_heard.size() == 2; })
              && s_heard == QStringList{QStringLiteral("Scroll 120 vertical"), QStringLiteral("Scroll -240 vertical")},
          "scrolling over the icon: the app gets 120 for every notch of the wheel");
    s_heard.clear();

    // A click that opens a window of the app comes with a start token, before the click itself: without one KWin leaves an
    // open window behind the others (B191). KWin's answer comes later, also when the list of icons changed meanwhile.
    {
        QList<Activation::Answer> answers;
        Activation::setSource([&](const QString &, Activation::Answer then) { answers << then; });
        s_heard.clear();
        vak.activeer(0, 10, 10);
        vak.secundair(0, 10, 10);
        vak.contextMenu(key(0), 10, 10);
        vak.menuKlik(key(0), 3);
        for (int i = 0; i < answers.size(); ++i)
            answers.at(i)(QStringLiteral("t%1").arg(i + 1));
        wacht([&] { return s_heard.size() >= 8; });
        klopt(s_heard == QStringList({QStringLiteral("token t1"), QStringLiteral("Activate"), QStringLiteral("token t2"),
                                      QStringLiteral("SecondaryActivate"), QStringLiteral("token t3"), QStringLiteral("ContextMenu"),
                                      QStringLiteral("token t4"), QStringLiteral("menu 3")}),
              qPrintable(QStringLiteral("every click on a tray icon or its menu brings a start token first (%1)")
                             .arg(s_heard.join(QStringLiteral(", ")))));
        Activation::setSource({});
    }

    item1.titel = QStringLiteral("Nieuwe titel");
    appBus.send(QDBusMessage::createSignal(QStringLiteral("/StatusNotifierItem"), QStringLiteral("org.kde.StatusNotifierItem"),
                                           QStringLiteral("NewTitle")));
    klopt(wacht([&] { return rol(0, Systeemvak::TitelRol).toString() == QLatin1String("Nieuwe titel"); }),
          "NewTitle: de schil leest de app opnieuw");
    // Opmaak in de uitleg (sommige apps sturen HTML): gewone tekst, zonder tags.
    item1.tipTekst = QStringLiteral("<b>3</b> nieuwe berichten<br/>Tom &amp; Jerry");
    appBus.send(QDBusMessage::createSignal(QStringLiteral("/StatusNotifierItem"), QStringLiteral("org.kde.StatusNotifierItem"),
                                           QStringLiteral("NewToolTip")));
    klopt(wacht([&] { return rol(0, Systeemvak::UitlegRol).toString() == QLatin1String("Nieuwe titel\n3 nieuwe berichten\nTom & Jerry"); }),
          "NewToolTip: de uitleg zonder opmaak (<b>, <br/>, &amp;)");
    // The text can be anything, such as the title of a song: a file that it points to is not read. With /dev/zero as its style
    // sheet the shell took all memory, and the desktop was gone (B564). This style sheet keeps the two spaces in <b>.
    {
        QTemporaryDir map;
        QFile css(map.filePath(QStringLiteral("song.css")));
        const bool written = css.open(QIODevice::WriteOnly) && css.write("b { white-space: pre; }") > 0;
        css.close();
        const auto tooltip = [&](const char *html) {
            const QString was = rol(0, Systeemvak::UitlegRol).toString();
            item1.tipTekst = QString::fromLatin1(html).arg(css.fileName());
            appBus.send(QDBusMessage::createSignal(QStringLiteral("/StatusNotifierItem"), QStringLiteral("org.kde.StatusNotifierItem"),
                                                   QStringLiteral("NewToolTip")));
            wacht([&] { return rol(0, Systeemvak::UitlegRol).toString() != was; });
            return rol(0, Systeemvak::UitlegRol).toString();
        };
        const QString link = tooltip("<link rel=\"stylesheet\" type=\"text/css\" href=\"%1\"/><b>One  song</b>");
        const QString import = tooltip("<style>@import url(\"%1\");</style><b>Two  songs</b>");
        klopt(written && link == QLatin1String("Nieuwe titel\nOne song") && import == QLatin1String("Nieuwe titel\nTwo songs"),
              qPrintable(QStringLiteral("a tooltip does not read a file that its text points to (%1; %2)").arg(link.section(u'\n', 1), import.section(u'\n', 1))));
    }

    // IconThemePath: the app's own icon folder. Only the usual places in it are looked at, it is never walked: "/" as
    // the folder made the shell walk the whole disk on the GUI thread (taskbar, Start and notifications froze).
    QTemporaryDir themaMap;
    const auto bestand = [&](const QString &pad) {
        QDir().mkpath(QFileInfo(themaMap.filePath(pad)).path());
        QFile f(themaMap.filePath(pad));
        return f.open(QIODevice::WriteOnly) && f.write("x") == 1;
    };
    bestand(QStringLiteral("hicolor/22x22/apps/bugos-test.png"));
    bestand(QStringLiteral("bugos-flat.svg"));
    bestand(QStringLiteral("deep/a/b/c/d/bugos-deep.png"));
    mkfifo(QFile::encodeName(themaMap.filePath(QStringLiteral("bugos-pipe.png"))).constData(), 0600);
    const auto nieuwIcoon = [&](const QString &naam, const QString &map) {
        const QString was = rol(0, Systeemvak::IcoonRol).toString();
        item1.naam = naam;
        item1.themaPad = map;
        appBus.send(QDBusMessage::createSignal(QStringLiteral("/StatusNotifierItem"), QStringLiteral("org.kde.StatusNotifierItem"),
                                               QStringLiteral("NewIcon")));
        wacht([&] { return rol(0, Systeemvak::IcoonRol).toString() != was; });
        return rol(0, Systeemvak::IcoonRol).toString();
    };
    klopt(nieuwIcoon(QStringLiteral("bugos-test"), themaMap.path())
              == QLatin1String("image://icon/") + themaMap.filePath(QStringLiteral("hicolor/22x22/apps/bugos-test.png")),
          "IconThemePath: an icon in <folder>/hicolor/<size>/apps is found");
    klopt(nieuwIcoon(QStringLiteral("bugos-flat"), themaMap.path())
              == QLatin1String("image://icon/") + themaMap.filePath(QStringLiteral("bugos-flat.svg")),
          "IconThemePath: an icon directly in the folder is found");
    klopt(nieuwIcoon(QStringLiteral("bugos-deep"), themaMap.path()) == QLatin1String("image://icon/bugos-deep"),
          "IconThemePath: the folder is not walked (an icon deep inside is not looked for)");
    klopt(nieuwIcoon(QStringLiteral("bugos-pipe"), themaMap.path()) == QLatin1String("image://icon/bugos-pipe"),
          "IconThemePath: a pipe with the icon's name is not used");
    QElapsedTimer heleSchijf;
    heleSchijf.start();
    klopt(nieuwIcoon(QStringLiteral("bugos-nowhere"), QStringLiteral("/")) == QLatin1String("image://icon/bugos-nowhere")
              && heleSchijf.elapsed() < 2000,
          "IconThemePath \"/\": answered at once, the disk is not walked");
    nieuwIcoon(QStringLiteral("steam"), QString());

    // An app that changes its pixel icon often (a badge, a progress ring): only its current picture is kept, not every
    // picture it ever sent.
    QStringList pixelIcons{rol(1, Systeemvak::IcoonRol).toString()};
    for (int i = 0; i < 5; ++i) {
        appBus.send(QDBusMessage::createSignal(QStringLiteral("/org/ayatana/NotificationItem/pixels"),
                                               QStringLiteral("org.kde.StatusNotifierItem"), QStringLiteral("NewIcon")));
        wacht([&] { return rol(1, Systeemvak::IcoonRol).toString() != pixelIcons.last(); });
        pixelIcons << rol(1, Systeemvak::IcoonRol).toString();
    }
    const auto bewaard = [&](const QString &url) {
        return !pictogrammen.requestImage(url.mid(12), nullptr, QSize()).isNull();
    };
    int oudeBewaard = 0;
    for (int i = 0; i + 1 < pixelIcons.size(); ++i)
        oudeBewaard += bewaard(pixelIcons.at(i)) ? 1 : 0;
    klopt(pixelIcons.size() == 6 && pixelIcons.removeDuplicates() == 0 && bewaard(pixelIcons.last()) && oudeBewaard == 0,
          "NewIcon with new pixels: the new picture is shown and the previous ones are freed");

    // An app can send the name of its icon and the picture itself. An app that brings its own icons (a Flatpak, an AppImage) sends a
    // name that the icon theme of BugOS does not have, and got the generic program icon although its picture was there (B346).
    QTemporaryDir theme;
    QDir(theme.path()).mkpath(QStringLiteral("test/22x22/apps"));
    QFile index(theme.filePath(QStringLiteral("test/index.theme")));
    index.open(QIODevice::WriteOnly);
    index.write("[Icon Theme]\nName=Test\nDirectories=22x22/apps\n\n[22x22/apps]\nSize=22\nType=Fixed\n");
    index.close();
    QImage(22, 22, QImage::Format_ARGB32).save(theme.filePath(QStringLiteral("test/22x22/apps/steam.png")));
    QIcon::setThemeSearchPaths({theme.path()});
    QIcon::setThemeName(QStringLiteral("test"));
    const auto sends = [&](const QString &name, const QString &folder = QString()) {
        const QString was = rol(1, Systeemvak::IcoonRol).toString();
        item2.naam = name;
        item2.themaPad = folder;
        appBus.send(QDBusMessage::createSignal(QStringLiteral("/org/ayatana/NotificationItem/pixels"),
                                               QStringLiteral("org.kde.StatusNotifierItem"), QStringLiteral("NewIcon")));
        wacht([&] { return rol(1, Systeemvak::IcoonRol).toString() != was; });
        return rol(1, Systeemvak::IcoonRol).toString();
    };
    const QString unknown = sends(QStringLiteral("example-sync-tray")), inSandbox = sends(QStringLiteral("/app/share/icons/example.png"));
    klopt(unknown.startsWith(QLatin1String("image://vak/")) && inSandbox.startsWith(QLatin1String("image://vak/")),
          qPrintable(QStringLiteral("a tray icon with a name (or a path) that is not here, and a picture: the picture (%1, %2)").arg(unknown, inSandbox)));
    const QString known = sends(QStringLiteral("steam")), own = sends(QStringLiteral("bugos-flat"), themaMap.path());
    klopt(known == QLatin1String("image://icon/steam") && own == QLatin1String("image://icon/") + themaMap.filePath(QStringLiteral("bugos-flat.svg")),
          qPrintable(QStringLiteral("a name that the icon theme or the app's own folder has goes before the picture (%1, %2)").arg(known, own)));
    // The icon can be on a network drive that is off (an AppImage that is there): the picture then, and the desktop does not wait (B679).
    {
        QTemporaryDir folder;
        const SilentDrive nas(folder.path());
        QDir(nas.path).mkpath(QStringLiteral("icons"));
        QImage picture(22, 22, QImage::Format_ARGB32);
        picture.save(nas.path + QStringLiteral("/app.png"));
        picture.save(nas.path + QStringLiteral("/icons/bugos-far.png"));
        nas.silent(true);
        QStringList off, on;
        const qint64 ms = took("a tray icon", [&] {
            off << sends(nas.path + QStringLiteral("/app.png")) << sends(QStringLiteral("bugos-far"), nas.path + QStringLiteral("/icons"));
        });
        nas.silent(false);
        on << sends(nas.path + QStringLiteral("/app.png")) << sends(QStringLiteral("bugos-far"), nas.path + QStringLiteral("/icons"));
        klopt(off.filter(QStringLiteral("image://vak/")).size() == 2 && ms < 1500
                  && on == QStringList{QStringLiteral("image://icon/%1/app.png").arg(nas.path), QStringLiteral("image://icon/%1/icons/bugos-far.png").arg(nas.path)},
              qPrintable(QStringLiteral("a tray icon on a drive that does not answer: the picture that the app sent (%1 ms), and its icon when the drive answers (%2; %3)")
                             .arg(ms).arg(off.join(QStringLiteral(", ")), on.join(QStringLiteral(", ")))));
    }
    sends(QString());
    // The same for an app that asks for attention: without an icon for that, it keeps its own.
    const auto attention = [&](const QString &state, const QString &name) {
        item1.state = state;
        item1.attention = name;
        item1.titel = state + name;
        appBus.send(QDBusMessage::createSignal(QStringLiteral("/StatusNotifierItem"), QStringLiteral("org.kde.StatusNotifierItem"),
                                               QStringLiteral("NewStatus")));
        wacht([&] { return rol(0, Systeemvak::TitelRol).toString() == state + name; });
        return rol(0, Systeemvak::IcoonRol).toString();
    };
    nieuwIcoon(QStringLiteral("example"), QString());
    const QString alarm = attention(QStringLiteral("NeedsAttention"), QStringLiteral("steam"));
    const QString none = attention(QStringLiteral("NeedsAttention"), QStringLiteral("example-alarm"));
    klopt(alarm == QLatin1String("image://icon/steam") && none == QLatin1String("image://icon/example"),
          qPrintable(QStringLiteral("an app that asks for attention: its icon for that, or else its own (%1, %2)").arg(alarm, none)));
    attention(QStringLiteral("Active"), QString());
    nieuwIcoon(QStringLiteral("steam"), QString());

    // A tray icon whose size does not match its pixels: 32768 x 32768 overflows a 32-bit width * height * 4 to 0, so
    // 16 bytes looked big enough and the copy read far past them (the shell crashed, and again after each restart,
    // because the app stays registered). Such an entry is skipped and the valid 16 x 16 entry is used.
    NepItem item3;
    item3.titel = QStringLiteral("Bad size");
    item3.naam.clear();
    item3.menuPad = QStringLiteral("/");
    VakPixmap overflow;
    overflow.breedte = overflow.hoogte = 32768;
    overflow.pixels = QByteArray(16, '\xff');
    VakPixmap tooWide;
    tooWide.breedte = 4096;
    tooWide.hoogte = 1;
    tooWide.pixels = QByteArray(4096 * 4, '\xff');
    item3.pixmaps << p << overflow;
    item3.moveToThread(&appDraad);
    appBus.registerObject(QStringLiteral("/org/ayatana/NotificationItem/badsize"), &item3, export_);
    klopt(meld(QStringLiteral("/org/ayatana/NotificationItem/badsize")), "app 3 (impossible icon size) registers");
    wacht([&] { return vak.rowCount() == 3 && !rol(2, Systeemvak::IcoonRol).toString().isEmpty(); });
    const QString icoon3 = vak.rowCount() == 3 ? rol(2, Systeemvak::IcoonRol).toString() : QString();
    QSize maat3;
    const QImage beeld3 = icoon3.startsWith(QLatin1String("image://vak/"))
                              ? pictogrammen.requestImage(icoon3.mid(12), &maat3, QSize()) : QImage();
    klopt(maat3 == QSize(16, 16) && beeld3.pixel(3, 3) == 0xFFDE2F3E,
          "tray icon with an impossible picture size: that entry is skipped, the valid one is shown");
    // A picture larger than the size cap (here 4096 x 1, with all its pixels) is not used either.
    item3.pixmaps = {tooWide, p};
    appBus.send(QDBusMessage::createSignal(QStringLiteral("/org/ayatana/NotificationItem/badsize"),
                                           QStringLiteral("org.kde.StatusNotifierItem"), QStringLiteral("NewIcon")));
    wacht([&] { return rol(2, Systeemvak::IcoonRol).toString() != icoon3; });
    const QString icoon3b = rol(2, Systeemvak::IcoonRol).toString();
    QSize maat3b;
    if (icoon3b.startsWith(QLatin1String("image://vak/")))
        pictogrammen.requestImage(icoon3b.mid(12), &maat3b, QSize());
    klopt(maat3b == QSize(16, 16), "tray icon with a picture over the size cap: that entry is skipped");
    // B357: a path as the icon went into the URL as it was, so the icon of an app in a folder "50%20off" was not found. The shell
    // decodes what Qt gives it (Pictogram in main.cpp); a plain name and a plain path stay readable.
    const auto iconUrl = [&](const QString &name) {
        item1.naam = name;
        const QString before = rol(0, Systeemvak::IcoonRol).toString();
        appBus.send(QDBusMessage::createSignal(QStringLiteral("/StatusNotifierItem"), QStringLiteral("org.kde.StatusNotifierItem"),
                                               QStringLiteral("NewIcon")));
        wacht([&] { return rol(0, Systeemvak::IcoonRol).toString() != before; });
        return rol(0, Systeemvak::IcoonRol).toString();
    };
    const QString odd = QStringLiteral("/opt/50%20off #1?wit/icon.png");
    const QUrl oddUrl(iconUrl(odd));
    const QString plain = iconUrl(QStringLiteral("/opt/app/icon.png"));
    klopt(QUrl::fromPercentEncoding(oddUrl.toString(QUrl::RemoveScheme | QUrl::RemoveAuthority).mid(1).toUtf8()) == odd
              && plain == QLatin1String("image://icon//opt/app/icon.png") && iconUrl(QStringLiteral("steam")) == QLatin1String("image://icon/steam"),
          qPrintable(QStringLiteral("a tray icon with a path: found whatever the path is (%1, %2)").arg(oddUrl.toString(), plain)));

    // B339: an answer in a wrong form was taken apart as if it was right, which reads through a null pointer: one tray app
    // took the whole desktop away, and again at every start, because its icon stays registered with kded.
    qDBusRegisterMetaType<QPair<QString, QString>>();
    qDBusRegisterMetaType<AnyMenu<QStringList>>();
    qDBusRegisterMetaType<AnyMenu<QVariantList>>();
    const QVariant numbers = QVariant::fromValue(QList<int>{16, 16, 0});
    const QVariant pair = QVariant::fromValue(qMakePair(QStringLiteral("Example"), QStringLiteral("running")));
    MenuOnderdeel quit;
    quit.id = 9;
    quit.eigenschappen = {{QStringLiteral("label"), QStringLiteral("Quit")}};
    const QVariantList mixed{QStringLiteral("Open"), pair, QVariant::fromValue(quit), numbers};
    const auto wrongApp = [&](const char *what, const QVariantMap &properties, const QVariant &layout, const QStringList &menuTexts) {
        const int before = vak.rowCount();
        AnyItem *wrong = trayApp(QStringLiteral("Example"), properties, layout, &appDraad);
        QStringList texts;
        wacht([&] { return vak.rowCount() == before + 1 && !rol(before, Systeemvak::TitelRol).toString().isEmpty(); });
        const QString icon = rol(before, Systeemvak::IcoonRol).toString();
        for (const QVariant &r : menu(before))
            texts << r.toMap().value(QStringLiteral("tekst")).toString();
        klopt(rol(before, Systeemvak::TitelRol).toString() == QLatin1String("Example") && !icon.isEmpty() && texts == menuTexts,
              qPrintable(QStringLiteral("a tray app with %1: the rest of it still works (icon %2, menu '%3')")
                             .arg(QLatin1String(what), icon, texts.join(QLatin1Char('|')))));
        QDBusConnection::disconnectFromBus(QStringLiteral("Example"));
        wacht([&] { return vak.rowCount() == before; });
        wrong->deleteLater();
    };
    const QVariant goodMenu = QVariant::fromValue(AnyMenu<QVariantList>{{QVariant::fromValue(quit)}});
    wrongApp("a tooltip that is a list of numbers", {{QStringLiteral("ToolTip"), numbers}}, goodMenu, {QStringLiteral("Quit")});
    wrongApp("a tooltip that is a pair of texts", {{QStringLiteral("ToolTip"), pair}}, goodMenu, {QStringLiteral("Quit")});
    wrongApp("a picture that is a list of numbers", {{QStringLiteral("IconName"), QString()}, {QStringLiteral("IconPixmap"), numbers}}, goodMenu,
             {QStringLiteral("Quit")});
    wrongApp("a picture that is a pair of texts", {{QStringLiteral("IconName"), QString()}, {QStringLiteral("IconPixmap"), pair}}, goodMenu,
             {QStringLiteral("Quit")});
    wrongApp("a menu whose items are texts", {}, QVariant::fromValue(AnyMenu<QStringList>{{QStringLiteral("Open")}}), {});
    wrongApp("a menu that is a list of numbers", {}, numbers, {});
    wrongApp("a menu with other things between its items", {}, QVariant::fromValue(AnyMenu<QVariantList>{mixed}), {QStringLiteral("Quit")});

    // Two apps next to each other: the one on the left hangs, and then goes away.
    {
        const int before = vak.rowCount();
        const QList<AnyItem *> two{trayApp(QStringLiteral("left-app"), {}, goodMenu, &appDraad),
                                   trayApp(QStringLiteral("right-app"), {}, goodMenu, &appDraad)};
        wacht([&] { return vak.rowCount() == before + 2 && rol(before + 1, Systeemvak::TitelRol).toString() == QLatin1String("right-app"); });
        // B349: an app that hangs held up the whole shell for three seconds after a right click on its icon.
        two[0]->hangs = true;
        QElapsedTimer clock, sinceLast;
        qint64 longest = 0;
        QTimer heartbeat;
        QObject::connect(&heartbeat, &QTimer::timeout, &vak, [&] { longest = qMax(longest, sinceLast.restart()); });
        heartbeat.start(20);
        clock.start();
        sinceLast.start();
        const QVariantList none = menu(before);
        const qint64 took = clock.elapsed();
        longest = qMax(longest, sinceLast.elapsed());
        klopt(none.isEmpty() && took > 1000 && longest < 500,
              qPrintable(QStringLiteral("an app that hangs: no menu after %1 ms, and the shell goes on in the meantime (it stood still for %2 ms at most)")
                             .arg(took).arg(longest)));
        // B347: a menu remembered its app by its place in the row. When the icon on its left goes, that place is of another app.
        const QString right = key(before + 1);
        const bool opened = menu(before + 1).size() == 1;
        newIcon(QStringLiteral("left-app"));   // the shell asks it for that icon, and is still waiting when it goes
        QDBusConnection::disconnectFromBus(QStringLiteral("left-app"));
        klopt(wacht([&] { return vak.rowCount() == before + 1; }), "an app that stops while the shell waits for its answer: its icon goes at once");
        vak.menuKlik(right, 9);
        klopt(opened && wacht([&] { return two[1]->clicked == QList<int>{9}; }) && two[0]->clicked.isEmpty(),
              "a click in an open menu goes to the app of that menu, also when an icon on its left has gone");
        QDBusConnection::disconnectFromBus(QStringLiteral("right-app"));
        wacht([&] { return vak.rowCount() == before; });
        s_heard.clear();
        vak.menuKlik(right, 9);
        vak.contextMenu(right, 10, 10);
        wacht([] { return !s_heard.isEmpty(); }, 300);
        klopt(s_heard.isEmpty(), "a click in the menu of an app that has stopped goes nowhere");
        for (AnyItem *it : two)
            it->deleteLater();
    }

    // Without kded the shell keeps the list of tray icons itself. The name comes from the app; one that D-Bus does not allow
    // ended the shell. It is refused, like a name that nobody has.
    const int rows = vak.rowCount();
    klopt(!meld(QStringLiteral("caf\u00e9.app")), "a tray app with a name that D-Bus does not allow is refused with an error");
    klopt(!meld(QStringLiteral("org.example.Nobody")), "a tray app with a name that nobody has is refused too");
    klopt(!meld(QStringLiteral("/not a path")), "and one with a path that D-Bus does not allow");
    QDBusMessage host = QDBusMessage::createMethodCall(QStringLiteral("org.kde.StatusNotifierWatcher"), QStringLiteral("/StatusNotifierWatcher"),
                                                       QStringLiteral("org.kde.StatusNotifierWatcher"), QStringLiteral("RegisterStatusNotifierHost"));
    host << QStringLiteral("h\u00f4te");
    klopt(appBus.call(host, QDBus::BlockWithGui).type() == QDBusMessage::ErrorMessage, "a tray (a host) with such a name is refused as well");
    host.setArguments({appBus.baseService()});
    klopt(appBus.call(host, QDBus::BlockWithGui).type() == QDBusMessage::ReplyMessage && vak.rowCount() == rows,
          "a tray with a good name is not, and nothing was added to the taskbar");

    // De verbinding gaat pas echt dicht als niemand hem meer vasthoudt (ook appBus hier niet).
    appBus = QDBusConnection(QStringLiteral("niets"));
    QDBusConnection::disconnectFromBus(QStringLiteral("nep-app"));
    klopt(wacht([&] { return vak.rowCount() == 0; }), "de apps stoppen: hun pictogrammen gaan weg");
    klopt(!bewaard(pixelIcons.last()), "an app that stops: its pixel icon is freed too");

    appDraad.quit();
    appDraad.wait();
    std::printf("%d fout(en).\n", fouten);
    return fouten ? 1 : 0;
}

#include "systeemvak_test.moc"
