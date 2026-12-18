#include "portaal.h"

#include "dbusnaam.h"
#include "kdebestand.h"
#include "meldingregels.h"
#include "plaatjes.h"

#include <QDBusArgument>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusMetaType>
#include <QDBusUnixFileDescriptor>
#include <QDBusVariant>
#include <QIcon>
#include <QRegularExpression>

namespace
{
constexpr int MAX_ITEMS = 100;   // meer dan het meldingencentrum (50) en de kaartjes (5) samen
constexpr int MAX_KNOPPEN = 3;   // zoals in GNOME en Windows: meer knoppen passen niet netjes op een kaartje

// Een naam uit het pictogramthema (geen pad): zo kan een app via het portaal geen bestand van jou als pictogram laten
// tonen. Uit een lijst (GThemedIcon geeft er meestal een paar, van precies naar algemeen) de eerste die het thema
// heeft; heeft het thema er geen, dan de eerste (de pictogrammenleverancier valt dan zelf terug).
QString themaNaam(const QStringList &namen)
{
    static const QRegularExpression vorm(QStringLiteral("^[A-Za-z0-9_][A-Za-z0-9._-]{0,127}$"));
    QString eerste;
    for (const QString &naam : namen) {
        if (!vorm.match(naam).hasMatch())
            continue;
        if (QIcon::hasThemeIcon(naam))
            return naam;
        if (eerste.isEmpty())
            eerste = naam;
    }
    return eerste;
}

// Een a{sv} die als QDBusArgument binnenkwam (de knoppen: aa{sv}) als lijst van QVariantMap.
QList<QVariantMap> alsKaarten(const QVariant &waarde)
{
    QList<QVariantMap> uit;
    if (!waarde.canConvert<QDBusArgument>())
        return uit;
    const QDBusArgument arg = waarde.value<QDBusArgument>();
    if (arg.currentSignature() != QLatin1String("aa{sv}"))
        return uit;
    arg >> uit;
    return uit;
}
} // namespace

PortaalMeldingen::PortaalMeldingen(Meldingen *meldingen, QObject *ouder)
    : QObject(ouder)
    , m_meldingen(meldingen)
{
    // Een knop op een kaartje dat van ons is (Meldingen geeft knoppen van het portaal niet als D-Bus-sein door).
    connect(m_meldingen, &Meldingen::andereActie, this, &PortaalMeldingen::actie);
}

bool PortaalMeldingen::aanmelden()
{
    auto bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return false;
    // Hetzelfde pad als elke portaal-achterkant. ExportScriptableContents: de methoden, het sein en de twee
    // eigenschappen (version, SupportedOptions), die het portaal bij zijn start leest.
    if (!bus.registerObject(QStringLiteral("/org/freedesktop/portal/desktop"), this,
                            QDBusConnection::ExportScriptableContents))
        return false;
    DbusNaam::neem(QStringLiteral("org.freedesktop.impl.portal.desktop.plasmanotify"), this);
    return true;
}

bool PortaalMeldingen::geldigeBusNaam(const QString &naam)
{
    static const QRegularExpression vorm(QStringLiteral("^[A-Za-z_-][A-Za-z0-9_-]*(\\.[A-Za-z_-][A-Za-z0-9_-]*)+$"));
    return naam.size() <= 255 && vorm.match(naam).hasMatch();
}

QString PortaalMeldingen::appPad(const QString &appId)
{
    QString pad = appId;
    pad.replace(QLatin1Char('.'), QLatin1Char('/'));
    pad.replace(QLatin1Char('-'), QLatin1Char('_'));
    return QLatin1Char('/') + pad;
}

QString PortaalMeldingen::icoonUit(const QVariant &waarde)
{
    if (!waarde.isValid())
        return QString();
    // 'Om historische redenen' mag het ook één naam als tekst zijn.
    if (waarde.metaType().id() == QMetaType::QString)
        return themaNaam({waarde.toString()});
    if (!waarde.canConvert<QDBusArgument>())
        return QString();
    // Anders (sv): ('themed', ['naam', ...]), ('bytes', <PNG/JPEG/SVG>) of ('file-descriptor', <open bestand>).
    const QDBusArgument arg = waarde.value<QDBusArgument>();
    if (arg.currentSignature() != QLatin1String("(sv)"))
        return QString();
    QString soort;
    QDBusVariant inhoud;
    arg.beginStructure();
    arg >> soort >> inhoud;
    arg.endStructure();
    const QVariant v = inhoud.variant();
    if (soort == QLatin1String("themed"))
        return themaNaam(v.toStringList());
    if (soort == QLatin1String("bytes"))
        return Plaatjes::bewaar(Plaatjes::uitBytes(v.toByteArray()));
    if (soort == QLatin1String("file-descriptor") && v.canConvert<QDBusUnixFileDescriptor>()) {
        // QtDBus heeft het bestand al voor ons gedupliceerd; het gaat dicht als 'fd' verdwijnt.
        const QDBusUnixFileDescriptor fd = v.value<QDBusUnixFileDescriptor>();
        if (fd.isValid())
            return Plaatjes::bewaar(Plaatjes::uitBytes(Plaatjes::uitBestand(fd.fileDescriptor())));
    }
    return QString();
}

void PortaalMeldingen::AddNotification(const QString &app_id, const QString &id, const QVariantMap &n)
{
    // Zonder eigen naam kan de app de melding nooit meer intrekken of bijwerken (KDE slaat die ook over).
    if (id.isEmpty())
        return;
    // De app-id komt van het portaal zelf (uit de zandbak, niet van de app), maar we controleren hem toch: hij wordt
    // een naam op de bus en een pad als je op een knop drukt. Een app buiten Flatpak heeft soms geen id.
    const QString appId = KdeBestand::geldigeId(app_id) ? app_id : QString();
    const KdeBestand::App app = appId.isEmpty() ? KdeBestand::App() : KdeBestand::app(appId);
    const QStringList hints = n.value(QStringLiteral("display-hint")).toStringList();

    // Dezelfde app met dezelfde id: de melding wordt bijgewerkt. 'show-as-new': de oude weg, een nieuw kaartje.
    uint oud = kaartVan(app_id, id);
    if (oud != 0 && (hints.contains(QStringLiteral("show-as-new")) || !m_meldingen->inBeeld(oud))) {
        // Niet meer in beeld (al verlopen), of de app wil hem als nieuw: de oude ook uit het meldingencentrum, anders
        // stond dezelfde melding daar twee keer.
        m_meldingen->trekIn(oud);
        vergeet(oud);
        oud = 0;
    }

    Meldingen::Kaart k;
    k.appId = appId;
    k.app = !app.naam.isEmpty() ? app.naam : appId;
    k.kop = n.value(QStringLiteral("title")).toString().left(MeldingRegels::MAX_KOP);
    // Versie 2 kan opmaak sturen (markup-body; het portaal liet alleen <b>, <i> en <a> over, en wij kijken nog eens).
    // Gewone tekst (body) tonen we precies zoals hij is: een '<' blijft een '<'.
    const QString opmaak = n.value(QStringLiteral("markup-body")).toString();
    k.tekst = !opmaak.isEmpty() ? MeldingRegels::veiligeOpmaak(opmaak)
                                : MeldingRegels::alsOpmaak(n.value(QStringLiteral("body")).toString());
    k.icoon = icoonUit(n.value(QStringLiteral("icon")));
    if (k.icoon.isEmpty())
        k.icoon = !app.icoon.isEmpty() ? app.icoon : appId;   // Flatpak: het pictogram heet zoals de app

    // urgent: blijft staan tot je hem wegklikt, ook bij 'niet storen'. low en high tonen we gewoon.
    k.dringend = n.value(QStringLiteral("priority")).toString() == QLatin1String("urgent");
    // Discord from Flathub can also notify through the portal: its ringing call counts as an incoming call.
    k.category = MeldingRegels::effectiveCategory(n.value(QStringLiteral("category")).toString().left(100), appId,
                                                  QString(), app.naam, k.kop, n.value(QStringLiteral("body")).toString());
    // display-hint (versie 2): transient = niet bewaren, tray = alleen in het meldingencentrum, persistent = blijft
    // staan (geen tijd), net zo lang als de app hem niet intrekt.
    k.vluchtig = hints.contains(QStringLiteral("transient"));
    k.geenKaartje = hints.contains(QStringLiteral("tray"));
    if (hints.contains(QStringLiteral("persistent")))
        k.ms = 0;

    Item item;
    item.appId = app_id;
    item.id = id;
    item.standaardActie = n.value(QStringLiteral("default-action")).toString();
    item.standaardDoel = n.value(QStringLiteral("default-action-target"));
    // Klikken op het kaartje doet altijd iets: de standaard-actie, of anders de app openen (zie actie()).
    k.standaard = true;
    for (const QVariantMap &knop : alsKaarten(n.value(QStringLiteral("buttons")))) {
        const QString label = knop.value(QStringLiteral("label")).toString().left(60);
        const QString actie = knop.value(QStringLiteral("action")).toString();
        // Een knop zonder tekst is een 'purpose' die wij niet kennen (system.custom-alert): niet tonen, zegt de
        // specificatie. Een knop zonder actie doet niets.
        if (label.isEmpty() || actie.isEmpty() || item.acties.size() >= MAX_KNOPPEN)
            continue;
        k.knoppen.append(QVariantMap{{QStringLiteral("sleutel"), QStringLiteral("knop%1").arg(item.acties.size())},
                                     {QStringLiteral("tekst"), label}});
        item.acties << actie;
        item.doelen << knop.value(QStringLiteral("target"));
    }

    const uint kaart = m_meldingen->plaats(k, oud, Meldingen::Bron::Portaal);
    if (oud != 0 && oud != kaart)
        vergeet(oud);
    onthoud(kaart, item);
}

void PortaalMeldingen::RemoveNotification(const QString &app_id, const QString &id)
{
    const uint kaart = kaartVan(app_id, id);
    if (kaart == 0)
        return;
    m_meldingen->trekIn(kaart);
    vergeet(kaart);
}

void PortaalMeldingen::actie(uint kaart, const QString &sleutel)
{
    const auto it = m_items.constFind(kaart);
    if (it == m_items.constEnd())
        return;   // een kaartje van de schil zelf, of al lang vergeten
    const Item item = *it;
    vergeet(kaart);   // het kaartje is weg (Meldingen sluit het na een klik)

    QString actie;
    QVariant doel;
    if (sleutel == QLatin1String("default")) {
        actie = item.standaardActie;
        doel = item.standaardDoel;
    } else if (sleutel.startsWith(QLatin1String("knop"))) {
        bool goed = false;
        const int i = sleutel.mid(4).toInt(&goed);
        if (!goed || i < 0 || i >= item.acties.size())
            return;
        actie = item.acties.at(i);
        doel = item.doelen.at(i);
    } else {
        return;
    }

    // Geen activatie-sleutel (activation-token): die kan alleen een programma met de KDE-bibliotheken (of een eigen
    // Wayland-verzoek) krijgen. Zonder beslist KWin zelf of het venster naar voren komt; zo was het ook al bij de
    // meldingen van notify-send-apps in deze schil.
    const QVariantMap platform;
    auto bus = QDBusConnection::sessionBus();
    if (actie.isEmpty()) {
        // Geen standaard-actie: klikken opent de app, zoals in GNOME (org.freedesktop.Application.Activate). Kan de app
        // dat niet (Firefox), dan gebeurt er niets, en is het kaartje gewoon weg.
        if (geldigeBusNaam(item.appId)) {
            QDBusMessage m = QDBusMessage::createMethodCall(item.appId, appPad(item.appId),
                                                            QStringLiteral("org.freedesktop.Application"),
                                                            QStringLiteral("Activate"));
            m << platform;
            bus.call(m, QDBus::NoBlock);
        }
        return;
    }
    if (actie.startsWith(QLatin1String("app."))) {
        // Een actie die de app zelf aanbiedt: rechtstreeks naar de app (zonder te wachten: de schil mag nooit op een
        // app blijven hangen).
        if (!geldigeBusNaam(item.appId))
            return;
        QVariantList param;
        if (doel.isValid())
            param << doel;
        QDBusMessage m = QDBusMessage::createMethodCall(item.appId, appPad(item.appId),
                                                        QStringLiteral("org.freedesktop.Application"),
                                                        QStringLiteral("ActivateAction"));
        m << actie.mid(4) << QVariant::fromValue(param) << platform;
        bus.call(m, QDBus::NoBlock);
        return;
    }
    // Anders via het portaal: [het doel (als er een is), de platformgegevens].
    QVariantList param;
    if (doel.isValid())
        param << doel;
    param << QVariant::fromValue(platform);
    Q_EMIT ActionInvoked(item.appId, item.id, actie, param);
}

uint PortaalMeldingen::kaartVan(const QString &appId, const QString &id) const
{
    // Van nieuw naar oud: als er (heel even) twee waren, telt de laatste.
    for (int i = m_volgorde.size() - 1; i >= 0; --i) {
        const uint kaart = m_volgorde.at(i);
        const Item &item = m_items[kaart];
        if (item.appId == appId && item.id == id)
            return kaart;
    }
    return 0;
}

void PortaalMeldingen::onthoud(uint kaart, const Item &item)
{
    if (kaart == 0)
        return;
    m_volgorde.removeAll(kaart);
    m_items.insert(kaart, item);
    m_volgorde.append(kaart);
    // Niet eindeloos: een kaartje dat al uit het meldingencentrum is, heeft niemand meer nodig.
    while (m_volgorde.size() > MAX_ITEMS)
        m_items.remove(m_volgorde.takeFirst());
}

void PortaalMeldingen::vergeet(uint kaart)
{
    m_items.remove(kaart);
    m_volgorde.removeAll(kaart);
}
