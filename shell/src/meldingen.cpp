#include "meldingen.h"

#include "activation.h"
#include "dbusform.h"
#include "drives.h"
#include "meldingregels.h"
#include "notificationsound.h"
#include "opdracht.h"
#include "plaatjes.h"

#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusServiceWatcher>
#include <QDir>
#include <QFileInfo>
#include <QFileSystemWatcher>
#include <QLocale>
#include <QPointer>
#include <QProcess>
#include <QRandomGenerator>
#include <QStandardPaths>
#include <QTimer>
#include <QTimeZone>
#include <QUrl>

#include <algorithm>
#include <iterator>
#include <utility>

static const QDBusArgument &operator>>(const QDBusArgument &arg, Plaatjes::Pixels &p)
{
    arg.beginStructure();
    arg >> p.width >> p.height >> p.stride >> p.alpha >> p.bits >> p.channels >> p.bytes;
    arg.endStructure();
    return arg;
}

namespace {
constexpr int STANDAARD_MS = 6000;   // zoals Plasma: een melding zonder eigen tijd blijft 6 seconden staan
constexpr int MAX_KAARTJES = 5;      // nooit meer dan vijf tegelijk op het scherm
constexpr int MAX_GESCHIEDENIS = 50; // zoveel bewaart het meldingencentrum

bool nederlands()
{
    static const bool nl = QLocale().name().startsWith(QLatin1String("nl"));
    return nl;
}

// Nederlands of Engels, zoals de rest van BugOS (t("...", "...")). (Not called tr: see osd.cpp.)
QString t(const char *nl, const char *en)
{
    return QString::fromUtf8(nederlands() ? nl : en);
}

QString bronNaam(Meldingen::Bron bron)
{
    switch (bron) {
    case Meldingen::Bron::Portaal:
        return QStringLiteral("portaal");
    case Meldingen::Bron::Schil:
        return QStringLiteral("schil");
    case Meldingen::Bron::Fdo:
        break;
    }
    return QStringLiteral("fdo");
}

// Your own plasmanotifyrc (KdeBestand::lagen reads the ones of the system under it).
QString ownSettings()
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QStringLiteral("/plasmanotifyrc");
}

int plekIn(const QVariantList &lijst, uint id)
{
    for (int i = 0; i < lijst.size(); ++i) {
        if (lijst.at(i).toMap().value(QStringLiteral("id")).toUInt() == id)
            return i;
    }
    return -1;
}

// An icon or a picture as an app names it: a name, a path, or the address of a file. In an address a space is %20, but not every app
// writes it like that: then the path is what is written there.
QString nameOrPath(const QString &icon)
{
    if (!icon.startsWith(QLatin1String("file://")))
        return icon;
    const QString path = QUrl(icon).toLocalFile(), written = icon.mid(7);
    return !Drives::isFile(path) && Drives::isFile(written) ? written : path;
}

// What the app wants on the card besides its own icon: who wrote the message, the cover of the song. In the order of the specification:
// the hint image-data, then image-path, then the icon of the app, and then icon_data. The names with a _ are the older ones; KDE's
// apps still use image_data. Empty: nothing that can be shown.
QString pictureOf(const QVariantMap &hints, bool hasIcon)
{
    const auto pixels = [&hints](const QString &hint) {
        Plaatjes::Pixels p;
        return takeApart(hints.value(hint), "(iiibiiay)", p) ? Plaatjes::bewaar(Plaatjes::fromPixels(p)) : QString();
    };
    for (const QString &hint : {QStringLiteral("image-data"), QStringLiteral("image_data")}) {
        if (const QString picture = pixels(hint); !picture.isEmpty())
            return picture;
    }
    for (const QString &hint : {QStringLiteral("image-path"), QStringLiteral("image_path")}) {
        const QVariant value = hints.value(hint);
        const QString picture = value.metaType() == QMetaType::fromType<QString>() ? nameOrPath(value.toString()) : QString();
        if (!picture.isEmpty() && (!picture.startsWith(QLatin1Char('/')) || Drives::isFile(picture)))
            return MeldingRegels::bugosIcoon(picture);
    }
    return hasIcon ? QString() : pixels(QStringLiteral("icon_data"));
}

// A notification with a button, or that does something when you click it.
bool canBeUsed(const QVariantMap &card)
{
    return card.value(QStringLiteral("standaard")).toBool() || !card.value(QStringLiteral("knoppen")).toList().isEmpty();
}
} // namespace

Meldingen::Meldingen(QObject *ouder)
    : QObject(ouder)
    // Not 1 at every start: after a restart of the shell another notification would get the number that a program still
    // waits for.
    , m_volgende(QRandomGenerator::global()->bounded(1u, 1u << 30))
    , m_wachter(new QDBusServiceWatcher(this))
    , m_sound(new NotificationSound(this))
    , m_settings(new QFileSystemWatcher(this))
    , m_doNotDisturbEnd(new QTimer(this))
{
    m_klok.start();
    // KConfig writes a new file and renames it over the old one: watch the folder for that, and the file for a write in
    // place (as KdeGlobaal does).
    m_settings->addPath(QFileInfo(ownSettings()).absolutePath());
    connect(m_settings, &QFileSystemWatcher::directoryChanged, this, &Meldingen::readDoNotDisturb);
    connect(m_settings, &QFileSystemWatcher::fileChanged, this, &Meldingen::readDoNotDisturb);
    m_doNotDisturbEnd->setSingleShot(true);
    connect(m_doNotDisturbEnd, &QTimer::timeout, this, &Meldingen::readDoNotDisturb);
    readDoNotDisturb();
    // Wie meldingen even stil zette en daarna van de bus verdwijnt (gestopt, vastgelopen): dan houdt het stil zijn op.
    // Anders bleven je meldingen stil tot je opnieuw inlogde.
    m_wachter->setConnection(QDBusConnection::sessionBus());
    m_wachter->setWatchMode(QDBusServiceWatcher::WatchForUnregistration);
    connect(m_wachter, &QDBusServiceWatcher::serviceUnregistered, this, [this](const QString &dienst) {
        QList<uint> koekjes;
        for (auto it = m_tegenhouders.cbegin(); it != m_tegenhouders.cend(); ++it) {
            if (it->dienst == dienst)
                koekjes << it.key();
        }
        m_wachter->removeWatchedService(dienst);
        stilVoorbij(koekjes);
    });
}

bool Meldingen::aanmelden()
{
    auto bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return false;
    // Alleen de methoden en seinen met Q_SCRIPTABLE, geen eigenschappen: lijst en geschiedenis zijn voor de QML, niet
    // voor andere programma's.
    bus.registerObject(QStringLiteral("/org/freedesktop/Notifications"), this,
                       QDBusConnection::ExportScriptableSlots | QDBusConnection::ExportScriptableSignals);
    // Captures says when its replay buffer starts: an Inhibit without app id that came just before may be its own.
    bus.connect(QStringLiteral("org.bugos.Captures"), QStringLiteral("/org/bugos/Captures"),
                QStringLiteral("org.bugos.Captures1"), QStringLiteral("StateChanged"), this, SLOT(capturesVeranderd()));
    if (!bus.registerService(QStringLiteral("org.freedesktop.Notifications")))
        return false;
    // The popups are ours from here on, so the sounds that apps play with them follow.
    connect(this, &Meldingen::stilVeranderd, this, &Meldingen::soundFollows);
    connect(this, &Meldingen::fullscreenChanged, this, &Meldingen::soundFollows);
    connect(m_settings, &QFileSystemWatcher::directoryChanged, this, &Meldingen::soundFollows);
    connect(m_settings, &QFileSystemWatcher::fileChanged, this, &Meldingen::soundFollows);
    connect(m_doNotDisturbEnd, &QTimer::timeout, this, &Meldingen::soundFollows);
    soundFollows();
    return true;
}

void Meldingen::soundFollows()
{
    m_sound->setQuiet(quiet(KdeBestand::lagen(QStringLiteral("plasmanotifyrc"))));
}

QStringList Meldingen::GetCapabilities()
{
    // body-markup: de kaartjes tonen <b>, <i>, <u> en links als opmaak (MeldingRegels::veiligeOpmaak).
    // inhibitions: Inhibit/UnInhibit werken (zoals bij Plasma).
    return {QStringLiteral("body"), QStringLiteral("body-markup"), QStringLiteral("actions"),
            QStringLiteral("icon-static"), QStringLiteral("persistence"), QStringLiteral("inhibitions")};
}

QString Meldingen::GetServerInformation(QString &vendor, QString &version, QString &spec_version)
{
    vendor = QStringLiteral("BugOS");
    version = QStringLiteral("1");
    spec_version = QStringLiteral("1.2");
    return QStringLiteral("BugOS");
}

QDateTime Meldingen::readTime(const QString &text)
{
    const QString t = text.trimmed();
    if (t.isEmpty())
        return QDateTime();
    const QStringList delen = t.split(QLatin1Char(','));
    QDateTime tot;
    if (delen.size() >= 3) {
        int g[6] = {0, 0, 0, 0, 0, 0};
        for (int i = 0; i < 6 && i < delen.size(); ++i)
            g[i] = int(delen.at(i).trimmed().toDouble());
        tot = QDateTime(QDate(g[0], g[1], g[2]), QTime(g[3], g[4], g[5]));
        if (delen.size() > 6) {
            const QTimeZone zone(delen.at(6).trimmed().toUtf8());
            if (zone.isValid())
                tot.setTimeZone(zone);
        }
    } else {
        tot = QDateTime::fromString(t, Qt::ISODate);
    }
    return tot;
}

bool Meldingen::tijdInToekomst(const QString &tekst, const QDateTime &nu)
{
    const QDateTime tot = readTime(tekst);
    return tot.isValid() && tot > nu;
}

void Meldingen::readDoNotDisturb()
{
    const QString file = ownSettings();
    if (QFileInfo::exists(file) && !m_settings->files().contains(file))
        m_settings->addPath(file);   // a file that was replaced drops out of the watcher
    const auto lagen = KdeBestand::lagen(QStringLiteral("plasmanotifyrc"));
    const bool on = nietStoren(lagen);
    if (on) {
        // Look again at the end time, and at least once a minute: a timer stands still while the computer sleeps, and the
        // clock can be set.
        const QDateTime end = readTime(KdeBestand::waarde(lagen, QStringLiteral("DoNotDisturb"), QStringLiteral("Until")));
        m_doNotDisturbEnd->start(int(qBound(qint64(100), QDateTime::currentDateTime().msecsTo(end), qint64(60000))));
    } else {
        m_doNotDisturbEnd->stop();
    }
    if (on == m_doNotDisturb)
        return;
    m_doNotDisturb = on;
    Q_EMIT doNotDisturbChanged();
}

bool Meldingen::nietStoren(const QList<KdeBestand::Inhoud> &lagen) const
{
    // KConfig zet '2026,11,30,22,0,0' zonder aanhalingstekens; KdeBestand geeft de tekst zoals hij er staat.
    return tijdInToekomst(KdeBestand::waarde(lagen, QStringLiteral("DoNotDisturb"), QStringLiteral("Until")),
                          QDateTime::currentDateTime());
}

bool Meldingen::quiet(const QList<KdeBestand::Inhoud> &lagen) const
{
    return nietStoren(lagen) || !m_tegenhouders.isEmpty() || fullscreenQuiet(lagen);
}

uint Meldingen::Notify(const QString &app_name, uint replaces_id, const QString &app_icon, const QString &summary,
                       const QString &body, const QStringList &actions, const QVariantMap &hints, int expire_timeout)
{
    Kaart k;
    k.appId = KdeBestand::kaleId(hints.value(QStringLiteral("desktop-entry")).toString());
    const QString dienst = hints.value(QStringLiteral("x-kde-appname")).toString();
    k.dienst = KdeBestand::geldigeId(dienst) ? dienst : QString();

    // The icon of the app: the app_icon, else the one of its .desktop file, or simply its name (a Flatpak has an icon with the name of
    // the app).
    QString icoon = nameOrPath(app_icon);
    const KdeBestand::App app = k.appId.isEmpty() ? KdeBestand::App() : KdeBestand::app(k.appId);
    if (icoon.isEmpty())
        icoon = !app.icoon.isEmpty() ? app.icoon : k.appId;

    // KDE-diensten krijgen een BugOS-naam en -pictogram; een app zonder naam de naam uit zijn .desktop-bestand.
    const MeldingRegels::Herkomst h = MeldingRegels::herkomst(k.dienst, app_name, icoon, nederlands());
    k.app = !h.naam.isEmpty() ? h.naam : app.naam;
    k.appIcon = h.icoon;
    k.icoon = pictureOf(hints, !app_icon.isEmpty());
    if (k.icoon.isEmpty())
        k.icoon = h.icoon;
    k.kop = summary.left(MeldingRegels::MAX_KOP);
    k.tekst = MeldingRegels::veiligeOpmaak(body);

    for (int i = 0; i + 1 < actions.size(); i += 2) {
        if (actions.at(i) == QLatin1String("default"))
            continue;   // de 'standaard'-actie is klikken op het kaartje zelf
        k.knoppen.append(QVariantMap{{QStringLiteral("sleutel"), actions.at(i)}, {QStringLiteral("tekst"), actions.at(i + 1)}});
    }
    k.standaard = actions.contains(QStringLiteral("default"));
    // The network has a sign-in page (a hotel, a train). KDE's "Log in" opens it in the default browser, and BugOS has no
    // browser until you choose one: BugOS's own window for that page does not need one (B288).
    if (k.dienst == QLatin1String("networkmanagement")
        && hints.value(QStringLiteral("x-kde-eventId")).toString() == QLatin1String("CaptivePortal"))
        k.program = QStringLiteral("bugos-network-sign-in");
    k.dringend = hints.value(QStringLiteral("urgency")).toUInt() == 2;
    // Discord's ringing call (no category of its own) counts as an incoming call, a calendar reminder as a reminder.
    k.category = MeldingRegels::effectiveCategory(hints.value(QStringLiteral("category")).toString().left(100), k.appId,
                                                  k.dienst, app_name, summary, body);
    // 'transient': een melding die alleen nu telt (bijv. volume); die bewaren we niet.
    k.vluchtig = hints.value(QStringLiteral("transient")).toBool();
    k.ms = expire_timeout;
    return plaats(k, replaces_id, Bron::Fdo);
}

uint Meldingen::plaats(const Kaart &k, uint vervang, Bron bron)
{
    // The number: a notification that is replaced keeps it (the specification), also when its card is gone or you removed it
    // from the bell, as the app goes on with that number. Only one of the same kind: an app cannot take the place of a
    // notification of the portal or the shell. A new number is not 0 ('none') and not in use (an app may pick one itself).
    uint id = vervang;
    if (vervang == 0 || (known(vervang) && bronVan(vervang) != bron)) {
        do
            id = m_volgende++;
        while (id == 0 || known(id));
    }
    const int plek = plekIn(m_lijst, id);
    const bool fdo = bron == Bron::Fdo;
    // Komt er geen kaartje, terwijl het kaartje dat dit vervangt er nog staat: dat klopt niet meer, dus ook weg.
    // Zonder sein NotificationClosed: de app hoort via vervallen() al dat zijn melding weg is (anders kreeg hij er twee).
    auto oudeWeg = [this, plek, id]() {
        if (plek < 0)
            return;
        delete m_klokken.take(id);
        m_lijst.removeAt(plek);
        Q_EMIT lijstVeranderd();
    };

    // Elke keer opnieuw gelezen (een klein bestand): zet je in Instellingen een app uit, dan geldt dat meteen.
    const QList<KdeBestand::Inhoud> lagen = KdeBestand::lagen(QStringLiteral("plasmanotifyrc"));
    const MeldingRegels::Beleid beleid = MeldingRegels::beleid(lagen, k.appId, k.dienst);
    if (beleid.weg) {
        oudeWeg();
        if (fdo)
            vervallen(id);
        return id;
    }
    if (bron != Bron::Schil)
        registreerApp(k.appId);

    const QVariantMap kaartje{
        {QStringLiteral("id"), id},
        {QStringLiteral("app"), k.app},
        {QStringLiteral("appId"), k.appId},   // for the start token (actie)
        {QStringLiteral("icoon"), k.icoon},
        {QStringLiteral("appIcon"), k.appIcon},
        {QStringLiteral("kop"), k.kop},
        {QStringLiteral("tekst"), k.tekst},
        {QStringLiteral("knoppen"), k.knoppen},
        {QStringLiteral("program"), k.program},
        {QStringLiteral("standaard"), k.standaard},
        {QStringLiteral("dringend"), k.dringend},
        // 14:05 or 2:05 PM, like the clock on the taskbar (Paneel.qml).
        {QStringLiteral("tijd"), QTime::currentTime().toString(QLocale().timeFormat(QLocale::ShortFormat))},
        // Waar het vandaan komt: een knop gaat naar notify-send-apps (D-Bus) of terug naar het portaal of de schil.
        {QStringLiteral("bron"), bronNaam(bron)},
    };
    if (!k.vluchtig && beleid.bewaren) {
        bewaarInGeschiedenis(kaartje);
    } else if (const int old = plekIn(m_geschiedenis, id); old >= 0) {
        takeRow(old);   // it replaces that one, also when the bell does not keep the new one
        Q_EMIT geschiedenisVeranderd();
    }

    // Geen kaartje: deze app staat uit (Instellingen), 'niet storen' staat aan, of het is even stil (scherm delen).
    // Een dringende melding komt er wel door, en een app die bij niet storen mag (/etc/xdg: energie, het
    // Knipprogramma) ook. Het meldingencentrum heeft hem in elk geval (hierboven).
    // The do not disturb allow-list (MeldingRegels::passesDoNotDisturb): an incoming call when do not disturb allows
    // calls (game mode) and nobody shares the screen; "Clip saved" from Captures always.
    // A fullscreen window with "Quiet during games and movies" on is quiet under the same rules as do not disturb
    // (game mode's do not disturb included): one rule set, so a call that game mode lets through also shows over a
    // fullscreen game, and an urgent notification always shows.
    const bool volSchermStil = fullscreenQuiet(lagen);
    const bool stilNu = quiet(lagen);
    const bool doorgelaten = MeldingRegels::passesDoNotDisturb(k.category, lagen, !m_tegenhouders.isEmpty());
    const bool tonen = !k.geenKaartje && beleid.kaartje
        && (!stilNu || k.dringend || beleid.ookBijNietStoren || doorgelaten);
    if (!tonen) {
        oudeWeg();
        if ((!m_tegenhouders.isEmpty() || volSchermStil) && beleid.kaartje && !k.geenKaartje)
            m_missed.insert(id);
        // De app hoort dat de melding 'vervallen' is, zodat hij niet blijft wachten.
        if (fdo)
            vervallen(id);
        return id;
    }
    m_missed.remove(id);
    if (plek >= 0) {
        m_lijst[plek] = kaartje;
    } else {
        m_lijst.append(kaartje);
        while (m_lijst.size() > MAX_KAARTJES) {
            // The oldest one goes, but not one that waits for you, unless they all do (the last one is the new one).
            const auto last = std::prev(m_lijst.cend());
            const auto old = std::find_if(m_lijst.cbegin(), last, [](const QVariant &card) {
                return !card.toMap().value(QStringLiteral("dringend")).toBool();
            });
            weg((old == last ? m_lijst.first() : *old).toMap().value(QStringLiteral("id")).toUInt(), 1);
        }
    }

    delete m_klokken.take(id);
    if (!k.dringend && k.ms != 0) {
        auto *klok = new QTimer(this);
        klok->setSingleShot(true);
        connect(klok, &QTimer::timeout, this, [this, id]() { weg(id, 1); });
        klok->start(k.ms > 0 ? k.ms : STANDAARD_MS);
        m_klokken.insert(id, klok);
    }
    Q_EMIT lijstVeranderd();
    return id;
}

void Meldingen::vervallen(uint id)
{
    if (!waitsInCentre(id))
        QTimer::singleShot(0, this, [this, id]() { Q_EMIT NotificationClosed(id, 1); });
}

// The app that sent it stops listening after NotificationClosed. The bell keeps the notification with its buttons, so for the
// app it is closed when it leaves the bell (leftCentre), not when its card goes.
bool Meldingen::waitsInCentre(uint id) const
{
    const int i = plekIn(m_geschiedenis, id);
    return i >= 0 && canBeUsed(m_geschiedenis.at(i).toMap());
}

void Meldingen::leftCentre(const QVariantMap &card, uint reason)
{
    const uint id = card.value(QStringLiteral("id")).toUInt();
    if (card.value(QStringLiteral("bron")).toString() == QLatin1String("fdo") && canBeUsed(card) && !inBeeld(id))
        Q_EMIT NotificationClosed(id, reason);
}

QString Meldingen::veldVan(uint id, const QString &veld) const
{
    // Eerst wat in beeld is, dan het meldingencentrum (een knop op een oude melding).
    int i = plekIn(m_lijst, id);
    if (i >= 0)
        return m_lijst.at(i).toMap().value(veld).toString();
    i = plekIn(m_geschiedenis, id);
    return i >= 0 ? m_geschiedenis.at(i).toMap().value(veld).toString() : QString();
}

Meldingen::Bron Meldingen::bronVan(uint id) const
{
    const QString bron = veldVan(id, QStringLiteral("bron"));
    if (bron == QLatin1String("portaal"))
        return Bron::Portaal;
    if (bron == QLatin1String("schil"))
        return Bron::Schil;
    return Bron::Fdo;
}

bool Meldingen::inBeeld(uint id) const
{
    return plekIn(m_lijst, id) >= 0;
}

bool Meldingen::known(uint id) const
{
    return inBeeld(id) || plekIn(m_geschiedenis, id) >= 0;
}

void Meldingen::CloseNotification(uint id)
{
    // Een app mag alleen zijn eigen soort kaartjes sluiten: niet die van het portaal of van de schil (zo kan een
    // programma niet raden en andermans melding wegklikken).
    if (known(id) && bronVan(id) != Bron::Fdo)
        return;
    // De app zegt zelf dat de melding niet meer klopt: ook uit het meldingencentrum.
    trekIn(id);
}

void Meldingen::trekIn(uint id)
{
    uitGeschiedenis(id, 3);
    weg(id, 3);
}

void Meldingen::sluit(uint id)
{
    weg(id, 2);
}

void Meldingen::actie(uint id, const QString &sleutel)
{
    // KWin's answer takes a moment: a second click on the card in that time is not a second click for the app.
    if (m_clicked.contains(id))
        return;
    m_clicked.insert(id);
    const QString s = sleutel.isEmpty() ? QStringLiteral("default") : sleutel;
    const Bron bron = bronVan(id);
    const QString program = veldVan(id, QStringLiteral("program"));
    Activation::withToken(veldVan(id, QStringLiteral("appId")), [self = QPointer<Meldingen>(this), id, s, bron, program](const QString &token) {
        if (!self)
            return;
        self->m_clicked.remove(id);
        // The token, then the click, and only then closed: an app may stop listening once its card is closed.
        if (!program.isEmpty() && Opdracht::startWith({program}, token)) {
            // The sender only hears that its card is closed. If the program did not start: the click goes to the sender.
        } else if (bron == Bron::Fdo) {
            if (!token.isEmpty())
                Q_EMIT self->ActivationToken(id, token);
            Q_EMIT self->ActionInvoked(id, s);
        } else {
            Q_EMIT self->andereActie(id, s, token);
        }
        self->uitGeschiedenis(id);   // gedaan: hoeft niet meer in het meldingencentrum
        self->weg(id, 2);
    });
}

void Meldingen::actieUitGeschiedenis(uint id, const QString &sleutel)
{
    actie(id, sleutel);
}

void Meldingen::weg(uint id, uint reden)
{
    delete m_klokken.take(id);
    const int i = plekIn(m_lijst, id);
    if (i < 0)
        return;
    const bool fdo = m_lijst.at(i).toMap().value(QStringLiteral("bron")).toString() == QLatin1String("fdo");
    m_lijst.removeAt(i);
    Q_EMIT lijstVeranderd();
    // Alleen notify-send-apps luisteren naar NotificationClosed; het portaal kent geen 'gesloten'.
    if (fdo && !waitsInCentre(id))
        Q_EMIT NotificationClosed(id, reden);
}

void Meldingen::bewaarInGeschiedenis(const QVariantMap &kaartje)
{
    const uint id = kaartje.value(QStringLiteral("id")).toUInt();
    const int i = plekIn(m_geschiedenis, id);
    if (i >= 0)
        takeRow(i);   // een vervangen melding (replaces_id): de nieuwe bovenaan
    m_geschiedenis.prepend(kaartje);
    while (m_geschiedenis.size() > MAX_GESCHIEDENIS)
        leftCentre(m_geschiedenis.takeLast().toMap(), 1);
    m_ongelezen = qMin(m_ongelezen + 1, int(m_geschiedenis.size()));
    Q_EMIT geschiedenisVeranderd();
}

// Out of the bell, without telling anyone. The new ones are the first m_ongelezen rows: opening the bell makes all of them seen.
QVariantMap Meldingen::takeRow(int row)
{
    if (row < m_ongelezen)
        --m_ongelezen;
    return m_geschiedenis.takeAt(row).toMap();
}

void Meldingen::uitGeschiedenis(uint id, uint reden)
{
    const int i = plekIn(m_geschiedenis, id);
    if (i < 0)
        return;
    const QVariantMap card = takeRow(i);
    Q_EMIT geschiedenisVeranderd();
    leftCentre(card, reden);
}

void Meldingen::wisGeschiedenis()
{
    const QVariantList cards = std::exchange(m_geschiedenis, {});
    m_ongelezen = 0;
    Q_EMIT geschiedenisVeranderd();
    for (const QVariant &card : cards)
        leftCentre(card.toMap(), 2);
}

void Meldingen::allesGelezen()
{
    if (m_ongelezen == 0)
        return;
    m_ongelezen = 0;
    Q_EMIT geschiedenisVeranderd();
}

uint Meldingen::eigenMelding(const QString &kop, const QString &tekst, const QString &icoon)
{
    Kaart k;
    k.app = QStringLiteral("BugOS");
    k.icoon = icoon.isEmpty() ? QStringLiteral("bugos-logo") : icoon;
    k.kop = kop.left(MeldingRegels::MAX_KOP);
    k.tekst = MeldingRegels::alsOpmaak(tekst);
    return plaats(k, 0, Bron::Schil);
}

void Meldingen::registreerApp(const QString &appId)
{
    // Instellingen > Meldingen toont de apps die al eens een melding gaven: de groepen [Applications][<app>] in
    // plasmanotifyrc. Plasma schreef daar 'Seen=true'; zonder Plasma doen wij dat, anders kon je een app die pas in
    // de nieuwe schil meldingen gaf nooit uitzetten. Eén keer per app per sessie, en alleen voor een echte app (met
    // een .desktop-bestand dat niet verborgen is), net als Plasma.
    if (appId.isEmpty() || m_bekendeApps.contains(appId))
        return;
    m_bekendeApps.insert(appId);
    // BugOS zelf staat bewust niet in die lijst: updates en 'opnieuw opstarten' moet je blijven zien (Instellingen
    // laat je die ook niet uitzetten).
    if (appId.startsWith(QLatin1String("bugos")) || appId.startsWith(QLatin1String("org.bugos")))
        return;
    const KdeBestand::App app = KdeBestand::app(appId);
    if (!app.gevonden || app.verborgen)
        return;
    if (KdeBestand::lees(ownSettings()).contains(QStringLiteral("Applications/") + appId))
        return;   // al bekend (jouw keuze, of Plasma zag hem al)
    // Via kwriteconfig6, met de sloten van KConfig: Instellingen schrijft hetzelfde bestand. appId is gecontroleerd
    // (KdeBestand::geldigeId): geen ']', geen '/', geen '--', dus geen andere groep en geen optie.
    const QString kw = QStandardPaths::findExecutable(QStringLiteral("kwriteconfig6"));
    if (kw.isEmpty())
        return;
    QProcess::startDetached(kw, {QStringLiteral("--file"), QStringLiteral("plasmanotifyrc"), QStringLiteral("--group"),
                                 QStringLiteral("Applications"), QStringLiteral("--group"), appId, QStringLiteral("--key"),
                                 QStringLiteral("Seen"), QStringLiteral("true")});
}

// ------------------------------------------------------------------------------------------- even stil (Inhibit)

uint Meldingen::Inhibit(const QString &desktop_entry, const QString &reason, const QVariantMap &hints)
{
    Q_UNUSED(hints)
    // Wie het vraagt: de unieke naam op de bus (':1.42'). Verdwijnt die, dan houdt dit stil zijn vanzelf op.
    const QString dienst = calledFromDBus() ? message().service() : QString();
    uint koekje = ++m_laatsteKoekje;
    if (koekje == 0)
        koekje = ++m_laatsteKoekje;   // 0 betekent 'mislukt'
    // Captures records through the portal for as long as instant replay is on: its screencast does not silence
    // notifications. The caller still gets a cookie (UnInhibit with it does nothing).
    if (MeldingRegels::ignoreInhibit(desktop_entry)) {
        qInfo("notifications: ignored Inhibit from %s (Captures screencast)", qPrintable(desktop_entry));
        return koekje;
    }
    const bool zonderApp = desktop_entry.trimmed().isEmpty();
    m_tegenhouders.insert(koekje, Tegenhouder{KdeBestand::kaleId(desktop_entry), reason.left(200), dienst, zonderApp,
                                              m_klok.elapsed()});
    if (!dienst.isEmpty())
        m_wachter->addWatchedService(dienst);
    Q_EMIT stilVeranderd();
    if (zonderApp)
        vraagCaptures();
    return koekje;
}

// How long after an Inhibit without app id Captures' replay buffer may still start and claim it. The portal sends
// the Inhibit when its ScreenCast Start succeeds; gpu-screen-recorder then still opens PipeWire and negotiates (up to
// 5 s), and the service reports ReplayActive 1.5 s after that.
static constexpr qint64 CAPTURES_VENSTER_MS = 10000;

void Meldingen::capturesVeranderd()
{
    vraagCaptures();
}

void Meldingen::vraagCaptures()
{
    // The portal could not tell which app records (no app id): ask Captures, without starting it, whether this is its
    // replay buffer. Replay on and no regular recording: then the Inhibit is Captures' own and is lifted again. Asked
    // when the Inhibit comes and again on every StateChanged within CAPTURES_VENSTER_MS, because the portal sends it
    // before the buffer counts as running. Trade-off: a real screen share that starts while replay runs (or just
    // before it starts) does not silence notifications.
    QList<uint> jong;
    QList<uint> nieuw;
    const qint64 nu = m_klok.elapsed();
    for (auto it = m_tegenhouders.cbegin(); it != m_tegenhouders.cend(); ++it) {
        if (it->zonderApp && nu - it->sinds <= CAPTURES_VENSTER_MS) {
            jong << it.key();
            if (nu - it->sinds < 500)
                nieuw << it.key();
        }
    }
    if (jong.isEmpty())
        return;
    QDBusMessage m = QDBusMessage::createMethodCall(QStringLiteral("org.bugos.Captures"), QStringLiteral("/org/bugos/Captures"),
                                                    QStringLiteral("org.freedesktop.DBus.Properties"), QStringLiteral("GetAll"));
    m.setArguments({QStringLiteral("org.bugos.Captures1")});
    m.setAutoStartService(false);
    auto *w = new QDBusPendingCallWatcher(QDBusConnection::sessionBus().asyncCall(m, 3000), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, jong, nieuw](QDBusPendingCallWatcher *w) {
        w->deleteLater();
        const QDBusPendingReply<QVariantMap> antwoord = *w;   // an error too when the answer has another form
        if (antwoord.isError()) {
            if (!nieuw.isEmpty())
                qInfo("notifications: Inhibit without app id kept (Captures not running)");
            return;
        }
        const QVariantMap p = antwoord.value();
        const bool replay = p.value(QStringLiteral("ReplayActive")).toBool();
        const bool recording = p.value(QStringLiteral("Recording")).toBool();
        QList<uint> weg;
        for (uint koekje : jong) {
            if (m_tegenhouders.contains(koekje))
                weg << koekje;
        }
        if (!replay || recording || weg.isEmpty()) {
            if (!nieuw.isEmpty())
                qInfo("notifications: Inhibit without app id kept for now (replay %d, recording %d); asking again "
                      "when Captures starts within %lld s", replay, recording, CAPTURES_VENSTER_MS / 1000);
            return;
        }
        qInfo("notifications: %lld Inhibit(s) without app id lifted (Captures replay buffer)", qint64(weg.size()));
        stilVoorbij(weg);
    });
}

void Meldingen::UnInhibit(uint cookie)
{
    // Alleen wie het stil zette mag het weer opheffen (of de schil zelf); een ander programma kan niet raden en
    // andermans stilte opheffen.
    const auto it = m_tegenhouders.constFind(cookie);
    if (it == m_tegenhouders.constEnd())
        return;
    if (calledFromDBus() && !it->dienst.isEmpty() && it->dienst != message().service())
        return;
    stilVoorbij({cookie});
}

void Meldingen::stilVoorbij(const QList<uint> &koekjes)
{
    bool veranderd = false;
    for (uint koekje : koekjes) {
        const auto it = m_tegenhouders.constFind(koekje);
        if (it == m_tegenhouders.constEnd())
            continue;
        const QString dienst = it->dienst;
        m_tegenhouders.erase(it);
        veranderd = true;
        // Niemand van die naam houdt nog iets stil: dan hoeven we hem ook niet meer in de gaten te houden.
        bool nog = false;
        for (const Tegenhouder &t : std::as_const(m_tegenhouders))
            nog = nog || t.dienst == dienst;
        if (!nog && !dienst.isEmpty())
            m_wachter->removeWatchedService(dienst);
    }
    if (!veranderd)
        return;
    Q_EMIT stilVeranderd();
    reportMissed();
}

bool Meldingen::fullscreenQuiet(const QList<KdeBestand::Inhoud> &lagen) const
{
    return m_fullscreen && MeldingRegels::quietWhenFullscreen(lagen);
}

bool Meldingen::fullscreenQuiet() const
{
    return m_fullscreen && fullscreenQuiet(KdeBestand::lagen(QStringLiteral("plasmanotifyrc")));
}

void Meldingen::setFullscreen(bool on)
{
    if (m_fullscreen == on)
        return;
    m_fullscreen = on;
    qInfo("notifications: fullscreen window %s", on ? "active (popups wait when Quiet during games and movies is on)"
                                                     : "gone");
    Q_EMIT fullscreenChanged();
    if (!on)
        reportMissed();
}

void Meldingen::reportMissed()
{
    if (!m_tegenhouders.isEmpty() || fullscreenQuiet())
        return;
    // Weer gewoon: zeg in één kaartje hoeveel er binnenkwamen (zoals Plasma). Vluchtig: het meldingencentrum heeft
    // de meldingen zelf al. (Only what is still there: the card says that you find them under the bell.)
    const QSet<uint> missed = std::exchange(m_missed, {});
    const auto aantal = std::count_if(missed.begin(), missed.end(), [this](uint id) { return plekIn(m_geschiedenis, id) >= 0; });
    if (aantal == 0)
        return;
    Kaart k;
    k.app = QStringLiteral("BugOS");
    k.icoon = QStringLiteral("preferences-desktop-notification-bell");
    k.kop = t("Meldingen stonden even stil", "Notifications were paused");
    k.tekst = MeldingRegels::alsOpmaak(
        aantal == 1 ? t("Er kwam 1 melding binnen. Je vindt hem onder de bel.",
                         "1 notification came in. You can find it under the bell.")
                    : t("Er kwamen %1 meldingen binnen. Je vindt ze onder de bel.",
                         "%1 notifications came in. You can find them under the bell.").arg(aantal));
    k.vluchtig = true;
    plaats(k, 0, Bron::Schil);
}

QString Meldingen::stilDoor() const
{
    QStringList namen;
    for (const Tegenhouder &t : m_tegenhouders) {
        QString naam;
        if (!t.appId.isEmpty()) {
            const KdeBestand::App app = KdeBestand::app(t.appId);
            naam = app.naam.isEmpty() ? t.appId : app.naam;
        }
        if (!naam.isEmpty() && !namen.contains(naam))
            namen << naam;
    }
    return namen.join(QStringLiteral(", "));
}
