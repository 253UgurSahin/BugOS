#include "systeemvak.h"

#include "activation.h"
#include "drives.h"
#include "themeicons.h"

#include <QCoreApplication>
#include <QDBusConnectionInterface>
#include <QDBusError>
#include <QDBusMetaType>
#include <QDBusObjectPath>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusServiceWatcher>
#include <QDateTime>
#include <QDir>
#include <QFileInfo>
#include <QTextDocument>
#include <QTextDocumentFragment>
#include <QUrl>
#include <QtEndian>

#include <functional>
#include <limits>

namespace {
const QString WATCHER = QStringLiteral("org.kde.StatusNotifierWatcher");
const QString WATCHER_PAD = QStringLiteral("/StatusNotifierWatcher");
const QString ITEM = QStringLiteral("org.kde.StatusNotifierItem");
const QString MENU = QStringLiteral("com.canonical.dbusmenu");
const QString EIGENSCHAPPEN = QStringLiteral("org.freedesktop.DBus.Properties");
constexpr int MENU_WACHT_MS = 1500;   // an app that gives no answer within this time to a question about its menu has none
constexpr int MAX_PIXMAP_SIDE = 1024;   // a tray icon picture larger than this per side is not used

// For reading a text with markup: a file that it points to (a style sheet) counts as empty and is never read. The text can be
// the title of a song, and with /dev/zero as its style sheet the shell took all memory, and the desktop was gone (B564).
class NoFiles : public QTextDocument
{
protected:
    QVariant loadResource(int, const QUrl &) override { return QByteArray(); }
};

// 'dienst/pad' of alleen een dienst (dan het standaardpad).
void splits(const QString &sleutel, QString &dienst, QString &pad)
{
    const int i = sleutel.indexOf(QLatin1Char('/'));
    if (i < 0) {
        dienst = sleutel;
        pad = QStringLiteral("/StatusNotifierItem");
    } else {
        dienst = sleutel.left(i);
        pad = sleutel.mid(i);
    }
}

QString zonderSneltoets(QString label)
{
    // '_Openen' -> 'Openen'; '__' is een echte '_'.
    label.replace(QLatin1String("__"), QStringLiteral("\x01"));
    label.remove(QLatin1Char('_'));
    label.replace(QStringLiteral("\x01"), QStringLiteral("_"));
    return label;
}

// An icon in an app's own icon folder (IconThemePath), looked up only in the usual places: directly in the folder, or
// in a theme layout (<folder>[/hicolor]/<size>/<context>/<name>), with a fixed, small number of checks. The folder
// comes from the app and is never walked: "/" would walk the whole disk on the GUI thread. Only a regular file counts.
QString iconInThemePath(const QString &folder, const QString &name)
{
    const QDir dir(folder);
    if (name.contains(QLatin1Char('/')) || name.startsWith(QLatin1Char('.')) || !dir.exists())
        return QString();
    static const QStringList suffixes{QStringLiteral(".svg"), QStringLiteral(".png")};
    QStringList candidates;
    for (const QString &suffix : suffixes)
        candidates << name + suffix;
    static const QStringList themes{QString(), QStringLiteral("hicolor/")};
    static const QStringList sizes{QStringLiteral("scalable"), QStringLiteral("32x32"), QStringLiteral("24x24"),
                                   QStringLiteral("22x22"), QStringLiteral("48x48"), QStringLiteral("16x16"),
                                   QStringLiteral("64x64"), QStringLiteral("128x128"), QStringLiteral("256x256")};
    static const QStringList contexts{QStringLiteral("apps"), QStringLiteral("status"), QStringLiteral("panel")};
    for (const QString &theme : themes)
        for (const QString &size : sizes)
            for (const QString &context : contexts)
                for (const QString &suffix : suffixes)
                    candidates << theme + size + QLatin1Char('/') + context + QLatin1Char('/') + name + suffix;
    for (const QString &candidate : std::as_const(candidates)) {
        const QFileInfo info(dir.filePath(candidate));
        if (info.isFile())
            return info.filePath();
    }
    return QString();
}
} // namespace

void registreerDbusmenuTypen()
{
    static bool gedaan = false;
    if (gedaan)
        return;
    gedaan = true;
    qDBusRegisterMetaType<MenuOnderdeel>();
    qDBusRegisterMetaType<VakPixmap>();
    qDBusRegisterMetaType<VakPixmaps>();
    qDBusRegisterMetaType<VakTooltip>();
}

// ============================================================================================== Vakwachter ===

Vakwachter::Vakwachter(const QDBusConnection &bus, QObject *ouder)
    : QObject(ouder)
    , m_bus(bus)
    , m_diensten(new QDBusServiceWatcher(this))
{
    m_diensten->setConnection(m_bus);
    m_diensten->setWatchMode(QDBusServiceWatcher::WatchForUnregistration);
    connect(m_diensten, &QDBusServiceWatcher::serviceUnregistered, this, [this](const QString &dienst) {
        m_diensten->removeWatchedService(dienst);
        m_hosts.removeAll(dienst);
        for (const QString &item : QStringList(m_items)) {
            if (item.startsWith(dienst + QLatin1Char('/')) || item == dienst) {
                m_items.removeAll(item);
                Q_EMIT StatusNotifierItemUnregistered(item);
            }
        }
    });
}

bool Vakwachter::aanmelden()
{
    if (!m_bus.registerService(WATCHER))
        return false;
    m_bus.registerObject(WATCHER_PAD, this, QDBusConnection::ExportScriptableSlots
                                               | QDBusConnection::ExportScriptableSignals
                                               | QDBusConnection::ExportAllProperties);
    return true;
}

void Vakwachter::RegisterStatusNotifierItem(const QString &dienst, const QDBusMessage &bericht)
{
    // Twee vormen: een dienstnaam (KDE, Qt), of alleen een pad (Ayatana/libappindicator): dan de afzender zelf.
    QString naam = dienst;
    QString pad = QStringLiteral("/StatusNotifierItem");
    if (dienst.startsWith(QLatin1Char('/'))) {
        naam = bericht.service();
        pad = dienst;
    }
    if (!onTheBus(naam) || QDBusObjectPath(pad).path().isEmpty()) {
        refuse(bericht);
        return;
    }
    const QString item = naam + pad;
    if (m_items.contains(item))
        return;
    m_items.append(item);
    m_diensten->addWatchedService(naam);
    Q_EMIT StatusNotifierItemRegistered(item);
}

void Vakwachter::RegisterStatusNotifierHost(const QString &dienst, const QDBusMessage &bericht)
{
    if (!onTheBus(dienst)) {
        refuse(bericht);
        return;
    }
    if (!m_hosts.contains(dienst)) {
        m_hosts.append(dienst);
        m_diensten->addWatchedService(dienst);
    }
    Q_EMIT StatusNotifierHostRegistered();
}

// The app gives the name itself. addWatchedService makes a match rule of it, and libdbus ends the program when there is a
// letter in it that D-Bus does not allow. A name that is on the bus now is always a good one.
bool Vakwachter::onTheBus(const QString &name) const
{
    return m_bus.interface()->isServiceRegistered(name).value();
}

void Vakwachter::refuse(const QDBusMessage &call)
{
    const QString name = call.arguments().value(0).toString().left(100);
    qInfo("tray: \"%s\" is refused: not the name of a program on the bus, or not a path", qPrintable(name));
    call.setDelayedReply(true);   // this error is the answer
    m_bus.send(call.createErrorReply(QDBusError::InvalidArgs,
                                     QStringLiteral("\"%1\" is not the name of a program on the bus, or not a path").arg(name)));
}

// ========================================================================================= VakPictogrammen ===

VakPictogrammen::VakPictogrammen()
    : QQuickImageProvider(QQuickImageProvider::Image)
{
}

QHash<QString, QImage> &VakPictogrammen::opslag()
{
    static QHash<QString, QImage> h;
    return h;
}

QString VakPictogrammen::bewaar(const QImage &beeld)
{
    static int volgende = 1;
    const QString sleutel = QString::number(volgende++);
    opslag().insert(sleutel, beeld);
    // Niet eindeloos bewaren: oude pictogrammen (een app die elke seconde een nieuw stuurt) weg.
    if (opslag().size() > 400) {
        const int grens = volgende - 300;
        for (auto it = opslag().begin(); it != opslag().end();) {
            if (it.key().toInt() < grens)
                it = opslag().erase(it);
            else
                ++it;
        }
    }
    return sleutel;
}

void VakPictogrammen::vergeet(const QString &url)
{
    if (url.startsWith(QLatin1String("image://vak/")))
        opslag().remove(url.mid(12));
}

QImage VakPictogrammen::requestImage(const QString &id, QSize *maat, const QSize &gevraagd)
{
    QImage beeld = opslag().value(id);
    if (!beeld.isNull() && gevraagd.isValid() && !gevraagd.isEmpty())
        beeld = beeld.scaled(gevraagd, Qt::KeepAspectRatio, Qt::SmoothTransformation);
    if (maat)
        *maat = beeld.size();
    return beeld;
}

// ============================================================================================== Systeemvak ===

Systeemvak::Systeemvak(const QDBusConnection &bus, QObject *ouder)
    : QAbstractListModel(ouder)
    , m_bus(bus)
{
    registreerDbusmenuTypen();
}

void Systeemvak::start()
{
    if (!m_bus.isConnected())
        return;
    // Is er nog geen watcher (geen kded), dan zijn we hem zelf.
    if (!m_bus.interface()->isServiceRegistered(WATCHER)) {
        m_eigenWachter = new Vakwachter(m_bus, this);
        if (!m_eigenWachter->aanmelden()) {
            delete m_eigenWachter;
            m_eigenWachter = nullptr;
        }
    }
    m_hostNaam = QStringLiteral("org.kde.StatusNotifierHost-%1").arg(QCoreApplication::applicationPid());
    m_bus.registerService(m_hostNaam);
    m_bus.connect(WATCHER, WATCHER_PAD, WATCHER, QStringLiteral("StatusNotifierItemRegistered"), this, SLOT(erbij(QString)));
    m_bus.connect(WATCHER, WATCHER_PAD, WATCHER, QStringLiteral("StatusNotifierItemUnregistered"), this, SLOT(eraf(QString)));
    // Alle apps: een nieuw pictogram, titel, status of uitleg (van welke app ook: we zoeken hem op aan de afzender).
    for (const char *sein : {"NewIcon", "NewAttentionIcon", "NewOverlayIcon", "NewTitle", "NewToolTip", "NewStatus", "NewMenu"}) {
        m_bus.connect(QString(), QString(), ITEM, QString::fromLatin1(sein), this, SLOT(watcherTerug(QDBusMessage)));
    }
    // Komt de watcher opnieuw (kded herstart), dan opnieuw aanmelden.
    auto *terug = new QDBusServiceWatcher(WATCHER, m_bus, QDBusServiceWatcher::WatchForRegistration, this);
    connect(terug, &QDBusServiceWatcher::serviceRegistered, this, &Systeemvak::watcherWeer);
    aanmeldenBijWatcher();
}

void Systeemvak::aanmeldenBijWatcher()
{
    QDBusMessage m = QDBusMessage::createMethodCall(WATCHER, WATCHER_PAD, WATCHER,
                                                    QStringLiteral("RegisterStatusNotifierHost"));
    m << m_hostNaam;
    m_bus.call(m, QDBus::NoBlock);
    QDBusMessage vraag = QDBusMessage::createMethodCall(WATCHER, WATCHER_PAD, EIGENSCHAPPEN, QStringLiteral("Get"));
    vraag << WATCHER << QStringLiteral("RegisteredStatusNotifierItems");
    auto *wacht = new QDBusPendingCallWatcher(m_bus.asyncCall(vraag), this);
    connect(wacht, &QDBusPendingCallWatcher::finished, this, [this](QDBusPendingCallWatcher *w) {
        QDBusPendingReply<QDBusVariant> antwoord = *w;
        w->deleteLater();
        if (antwoord.isError())
            return;
        for (const QString &sleutel : antwoord.value().variant().toStringList())
            erbij(sleutel);
    });
}

void Systeemvak::watcherWeer()
{
    aanmeldenBijWatcher();
}

void Systeemvak::watcherTerug(const QDBusMessage &m)
{
    // Een sein van een app (NewIcon, ...): welke? De afzender staat in het bericht.
    for (const Item &it : std::as_const(m_items)) {
        const QString eigenaar = m_bus.interface()->serviceOwner(it.dienst).value();
        if ((it.dienst == m.service() || eigenaar == m.service()) && it.pad == m.path()) {
            haal(it.sleutel);
            return;
        }
    }
}

int Systeemvak::rijVan(const QString &sleutel) const
{
    for (int i = 0; i < m_items.size(); ++i) {
        if (m_items.at(i).sleutel == sleutel)
            return i;
    }
    return -1;
}

void Systeemvak::erbij(const QString &sleutel)
{
    if (sleutel.isEmpty() || rijVan(sleutel) >= 0)
        return;
    Item it;
    it.sleutel = sleutel;
    splits(sleutel, it.dienst, it.pad);
    beginInsertRows(QModelIndex(), m_items.size(), m_items.size());
    m_items.append(it);
    endInsertRows();
    Q_EMIT aantalVeranderd();
    haal(sleutel);
}

void Systeemvak::eraf(const QString &sleutel)
{
    const int rij = rijVan(sleutel);
    if (rij < 0)
        return;
    beginRemoveRows(QModelIndex(), rij, rij);
    VakPictogrammen::vergeet(m_items.at(rij).icoon);
    m_items.removeAt(rij);
    endRemoveRows();
    Q_EMIT aantalVeranderd();
}

void Systeemvak::haal(const QString &sleutel)
{
    const int rij = rijVan(sleutel);
    if (rij < 0)
        return;
    const Item &it = m_items.at(rij);
    QDBusMessage vraag = QDBusMessage::createMethodCall(it.dienst, it.pad, EIGENSCHAPPEN, QStringLiteral("GetAll"));
    vraag << ITEM;
    // Without a limit: an app that is busy for a minute answers after that. When it goes away, the bus gives an error at once.
    auto *wacht = new QDBusPendingCallWatcher(m_bus.asyncCall(vraag, std::numeric_limits<int>::max()), this);
    connect(wacht, &QDBusPendingCallWatcher::finished, this, [this, sleutel](QDBusPendingCallWatcher *w) {
        QDBusPendingReply<QVariantMap> antwoord = *w;
        w->deleteLater();
        if (antwoord.isError()) {
            // Een app die zich aanmeldde maar al weg is: niet laten staan.
            eraf(sleutel);
            return;
        }
        verwerk(sleutel, antwoord.value());
    });
}

QString Systeemvak::icoonVoor(const QVariantMap &e, bool aandacht) const
{
    const QString naamSleutel = aandacht ? QStringLiteral("AttentionIconName") : QStringLiteral("IconName");
    const QString pixSleutel = aandacht ? QStringLiteral("AttentionIconPixmap") : QStringLiteral("IconPixmap");
    const QString naam = e.value(naamSleutel).toString();
    // A path from the app: Pictogram (main.cpp) decodes it again, so a % or a ? in it is no longer read as part of the URL.
    const auto url = [](const QString &name) {
        return QStringLiteral("image://icon/") + QString::fromLatin1(QUrl::toPercentEncoding(name, "/"));
    };
    // First the name, when there is such an icon here. An app that brings its own icons (a Flatpak, an AppImage) can send a name or a
    // path that only it knows, with the picture next to it.
    if (naam.startsWith(QLatin1Char('/'))) {
        if (Drives::isFile(naam))
            return url(naam);
    } else if (!naam.isEmpty()) {
        // Een eigen map met pictogrammen van de app (IconThemePath): daar eerst zoeken.
        const QString map = e.value(QStringLiteral("IconThemePath")).toString();
        if (map.startsWith(QLatin1Char('/'))) {
            const QString gevonden = Drives::ask(map, [map, naam] { return iconInThemePath(map, naam); }).value_or(QString());
            if (!gevonden.isEmpty())
                return url(gevonden);
        }
        if (ThemeIcons::exists(naam))
            return url(naam);
    }
    // Neither the name nor a picture: the generic program icon. For attention: nothing, so the app keeps its own icon.
    const QString none = aandacht ? QString() : url(naam.isEmpty() ? QStringLiteral("application-x-executable") : naam);
    VakPixmaps lijst;
    takeApart(e.value(pixSleutel), "a(iiay)", lijst);
    // Het beste formaat: het kleinste dat minstens 32 px is, anders het grootste.
    const VakPixmap *beste = nullptr;
    for (const VakPixmap &p : std::as_const(lijst)) {
        // The size comes from the app: compute the byte count in 64 bits (32768 x 32768 x 4 overflows an int to 0),
        // and skip a picture larger than a tray icon can ever need.
        if (p.breedte <= 0 || p.hoogte <= 0 || p.breedte > MAX_PIXMAP_SIDE || p.hoogte > MAX_PIXMAP_SIDE
            || qint64(p.pixels.size()) < qint64(p.breedte) * p.hoogte * 4)
            continue;
        if (!beste)
            beste = &p;
        else if (p.breedte >= 32 && (beste->breedte < 32 || p.breedte < beste->breedte))
            beste = &p;
        else if (beste->breedte < 32 && p.breedte > beste->breedte)
            beste = &p;
    }
    if (!beste)
        return none;
    QImage beeld(beste->breedte, beste->hoogte, QImage::Format_ARGB32);
    if (beeld.isNull())
        return none;
    const auto *bron = reinterpret_cast<const quint32 *>(beste->pixels.constData());
    for (int y = 0; y < beste->hoogte; ++y) {
        auto *regel = reinterpret_cast<quint32 *>(beeld.scanLine(y));
        for (int x = 0; x < beste->breedte; ++x)
            regel[x] = qFromBigEndian(bron[y * beste->breedte + x]);   // ARGB in netwerkvolgorde
    }
    return QStringLiteral("image://vak/") + VakPictogrammen::bewaar(beeld);
}

void Systeemvak::verwerk(const QString &sleutel, const QVariantMap &e)
{
    const int rij = rijVan(sleutel);
    if (rij < 0)
        return;
    Item &it = m_items[rij];
    it.titel = e.value(QStringLiteral("Title")).toString();
    if (it.titel.isEmpty())
        it.titel = e.value(QStringLiteral("Id")).toString();
    it.status = e.value(QStringLiteral("Status")).toString();
    it.alleenMenu = e.value(QStringLiteral("ItemIsMenu")).toBool();
    const QVariant menu = e.value(QStringLiteral("Menu"));
    it.menuPad = menu.canConvert<QDBusObjectPath>() ? menu.value<QDBusObjectPath>().path() : menu.toString();
    if (it.menuPad == QLatin1String("/"))
        it.menuPad.clear();
    QString icoon;
    if (it.status == QLatin1String("NeedsAttention"))
        icoon = icoonVoor(e, true);
    const QString vorig = it.icoon;
    it.icoon = icoon.isEmpty() ? icoonVoor(e, false) : icoon;
    // Every update of a pixel icon is a new picture: free the one it replaces, else they piled up.
    if (vorig != it.icoon)
        VakPictogrammen::vergeet(vorig);
    VakTooltip tip;
    takeApart(e.value(QStringLiteral("ToolTip")), "(sa(iiay)ss)", tip);
    // Sommige apps sturen opmaak mee (<b>, <br>, &amp;): de uitleg is gewone tekst (ook voor een schermlezer).
    const NoFiles files;
    const auto gewoon = [&files](const QString &tekst) {
        return Qt::mightBeRichText(tekst) || tekst.contains(QLatin1Char('&'))
                   ? QTextDocumentFragment::fromHtml(tekst, &files).toPlainText().trimmed()
                   : tekst.trimmed();
    };
    const QString kop = gewoon(tip.kop), tekst = gewoon(tip.tekst);
    it.uitleg = kop.isEmpty() ? it.titel : kop;
    if (!tekst.isEmpty() && tekst != it.uitleg)
        it.uitleg += QStringLiteral("\n") + tekst;
    Q_EMIT dataChanged(index(rij), index(rij));
}

int Systeemvak::rowCount(const QModelIndex &ouder) const
{
    return ouder.isValid() ? 0 : m_items.size();
}

QVariant Systeemvak::data(const QModelIndex &i, int rol) const
{
    if (!i.isValid() || i.row() >= m_items.size())
        return {};
    const Item &it = m_items.at(i.row());
    switch (rol) {
    case SleutelRol: return it.sleutel;
    case TitelRol: return it.titel;
    case IcoonRol: return it.icoon;
    case StatusRol: return it.status;
    case UitlegRol: return it.uitleg;
    case AlleenMenuRol: return it.alleenMenu;
    case HeeftMenuRol: return !it.menuPad.isEmpty();
    default: return {};
    }
}

QHash<int, QByteArray> Systeemvak::roleNames() const
{
    return {{SleutelRol, "sleutel"}, {TitelRol, "titel"}, {IcoonRol, "icoon"}, {StatusRol, "status"},
            {UitlegRol, "uitleg"}, {AlleenMenuRol, "alleenMenu"}, {HeeftMenuRol, "heeftMenu"}};
}

bool Systeemvak::activeer(int rij, int x, int y)
{
    if (rij < 0 || rij >= m_items.size())
        return true;
    const Item &it = m_items.at(rij);
    if (it.alleenMenu)
        return false;
    QDBusMessage m = QDBusMessage::createMethodCall(it.dienst, it.pad, ITEM, QStringLiteral("Activate"));
    m << x << y;
    clickWithToken(it, m);
    return true;
}

void Systeemvak::secundair(int rij, int x, int y)
{
    if (rij < 0 || rij >= m_items.size())
        return;
    const Item &it = m_items.at(rij);
    QDBusMessage m = QDBusMessage::createMethodCall(it.dienst, it.pad, ITEM, QStringLiteral("SecondaryActivate"));
    m << x << y;
    clickWithToken(it, m);
}

void Systeemvak::scroll(int rij, int stappen)
{
    if (rij < 0 || rij >= m_items.size())
        return;
    const Item &it = m_items.at(rij);
    QDBusMessage m = QDBusMessage::createMethodCall(it.dienst, it.pad, ITEM, QStringLiteral("Scroll"));
    m << stappen * 120 << QStringLiteral("vertical");   // 120 for each notch, as the panel of KDE sends it
    m_bus.call(m, QDBus::NoBlock);
}

void Systeemvak::contextMenu(const QString &sleutel, int x, int y)
{
    const int rij = rijVan(sleutel);
    if (rij < 0)
        return;
    const Item &it = m_items.at(rij);
    QDBusMessage m = QDBusMessage::createMethodCall(it.dienst, it.pad, ITEM, QStringLiteral("ContextMenu"));
    m << x << y;
    clickWithToken(it, m);
}

QVariantList Systeemvak::menuLijst(const MenuOnderdeel &wortel)
{
    QVariantList uit;
    for (const MenuOnderdeel &k : wortel.kinderen) {
        const QVariantMap &e = k.eigenschappen;
        if (e.contains(QStringLiteral("visible")) && !e.value(QStringLiteral("visible")).toBool())
            continue;
        QVariantMap regel;
        regel.insert(QStringLiteral("id"), k.id);
        regel.insert(QStringLiteral("tekst"), zonderSneltoets(e.value(QStringLiteral("label")).toString()));
        regel.insert(QStringLiteral("aan"), !e.contains(QStringLiteral("enabled")) || e.value(QStringLiteral("enabled")).toBool());
        regel.insert(QStringLiteral("scheiding"), e.value(QStringLiteral("type")).toString() == QLatin1String("separator"));
        const QString vink = e.value(QStringLiteral("toggle-type")).toString();
        regel.insert(QStringLiteral("vink"), vink);
        regel.insert(QStringLiteral("gevinkt"), (vink == QLatin1String("checkmark") || vink == QLatin1String("radio"))
                                                    && e.value(QStringLiteral("toggle-state")).toInt() == 1);
        regel.insert(QStringLiteral("icoon"), e.value(QStringLiteral("icon-name")).toString());
        regel.insert(QStringLiteral("kinderen"), menuLijst(k));
        uit.append(regel);
    }
    return uit;
}

void Systeemvak::askMenu(const QString &sleutel)
{
    const int rij = rijVan(sleutel);
    if (rij < 0)
        return;
    const Item it = m_items.at(rij);   // by value: when the app answers, it may be gone or on another row
    if (it.menuPad.isEmpty()) {
        Q_EMIT menuReady(sleutel, {});
        return;
    }
    const auto ask = [this, it](const QString &what, const QVariantList &arguments, const std::function<void(const QDBusMessage &)> &then) {
        QDBusMessage vraag = QDBusMessage::createMethodCall(it.dienst, it.menuPad, MENU, what);
        vraag.setArguments(arguments);
        auto *wacht = new QDBusPendingCallWatcher(m_bus.asyncCall(vraag, MENU_WACHT_MS), this);
        connect(wacht, &QDBusPendingCallWatcher::finished, this, [then](QDBusPendingCallWatcher *w) {
            w->deleteLater();
            then(w->reply());
        });
    };
    // AboutToShow: sommige apps vullen hun menu pas op dat moment.
    ask(QStringLiteral("AboutToShow"), {QVariant(0)}, [this, sleutel, ask](const QDBusMessage &) {
        ask(QStringLiteral("GetLayout"), {QVariant(0), QVariant(-1), QStringList()}, [this, sleutel](const QDBusMessage &antwoord) {
            MenuOnderdeel wortel;
            takeApart(antwoord.arguments().value(1), "(ia{sv}av)", wortel);
            Q_EMIT menuReady(sleutel, menuLijst(wortel));
        });
    });
}

void Systeemvak::menuKlik(const QString &sleutel, int id)
{
    const int rij = rijVan(sleutel);
    if (rij < 0)
        return;
    const Item &it = m_items.at(rij);
    if (it.menuPad.isEmpty())
        return;
    QDBusMessage m = QDBusMessage::createMethodCall(it.dienst, it.menuPad, MENU, QStringLiteral("Event"));
    m << id << QStringLiteral("clicked") << QVariant::fromValue(QDBusVariant(QString()))
      << static_cast<uint>(QDateTime::currentSecsSinceEpoch());
    clickWithToken(it, m);
}

void Systeemvak::clickWithToken(const Item &it, const QDBusMessage &click) const
{
    // By value: when KWin answers, the app may be gone or on another row.
    QDBusMessage give = QDBusMessage::createMethodCall(it.dienst, it.pad, ITEM, QStringLiteral("ProvideXdgActivationToken"));
    Activation::withToken(QString(), [bus = m_bus, give, click](const QString &token) mutable {
        if (!token.isEmpty()) {
            give << token;
            bus.call(give, QDBus::NoBlock);
        }
        bus.call(click, QDBus::NoBlock);
    });
}
