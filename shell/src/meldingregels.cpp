#include "meldingregels.h"

#include <QRegularExpression>
#include <QUrl>

namespace
{
// KDE-diensten die meldingen sturen (hun naam in x-kde-appname, het bestand /usr/share/knotifications6/<naam>.notifyrc
// in de test-VM, Plasma 6.8) en wat BugOS ervan maakt. Alleen diensten: een gewone app (Konsole, Dolphin) houdt zijn
// eigen naam. 'Engels' is de naam die KDE zelf boven de melding zet als de taal Engels is (zie engelsNaarDienst):
// zo herkennen we een dienst ook als hij geen x-kde-appname meestuurt.
struct Dienst {
    const char *dienst;
    const char *engels;   // [Global] Name (of Comment) uit de notifyrc
    const char *nl;
    const char *en;
    const char *icoon;    // als de melding zelf geen eigen pictogram heeft
};

const Dienst DIENSTEN[] = {
    {"devicenotifications", "Device Notifier", "Apparaten", "Devices", "drive-removable-media-usb"},
    {"networkmanagement", "Network Management", "Internet", "Internet", "network-wireless"},
    {"powerdevil", "Power Management", "Batterij en energie", "Battery and power", "battery-good"},
    {"bluedevil", "Bluetooth", "Bluetooth", "Bluetooth", "preferences-system-bluetooth"},
    {"freespacenotifier", "Low Disk Space", "Opslag", "Storage", "drive-harddisk"},
    {"org.kde.kded.smart", "Device Health", "Opslag", "Storage", "drive-harddisk"},
    {"kded_bolt", "Thunderbolt Device Monitor", "Thunderbolt", "Thunderbolt", "preferences-desktop-thunderbolt"},
    {"printmanager", "Printer Management", "Printers", "Printers", "printer"},
    {"kaccess", "Accessibility", "Toegankelijkheid", "Accessibility", "preferences-desktop-accessibility"},
    {"ksecretd", "KDE Wallet", "Wachtwoorden", "Passwords", "dialog-password"},
    {"kwalletd6", "KDE Wallet", "Wachtwoorden", "Passwords", "dialog-password"},
    {"polkit-kde-authentication-agent-1", "Authentication System", "BugOS", "BugOS", "dialog-password"},
    {"libnotificationmanager", "Notification Manager", "Meldingen", "Notifications", "preferences-desktop-notification-bell"},
    {"plasma_workspace", "System Notifications", "BugOS", "BugOS", "bugos-logo"},
    {"ksmserver", "Screen Saver", "BugOS", "BugOS", "bugos-logo"},
    {"kwin", "KWin Window Manager", "BugOS", "BugOS", "bugos-logo"},
    {"oom_notifier", "Linux Kernel", "BugOS", "BugOS", "bugos-logo"},
    {"org.kde.kded.inotify", "inotify", "BugOS", "BugOS", "bugos-logo"},
    {"kwrited", "Local System Message Service", "BugOS", "BugOS", "bugos-logo"},
    {"drkonqi-coredump-launcher", "Crash Reporting System", "BugOS", "BugOS", "tools-report-bug"},
    {"org.kde.drkonqi", "Crash Reporting System", "BugOS", "BugOS", "tools-report-bug"},
    {"xdg-desktop-portal-kde", "KDE Portal Integration", "BugOS", "BugOS", "bugos-logo"},
    // Spectacle is onder de motorkap de camera van het BugOS-Knipprogramma (bugos-knip): zijn melding 'Schermafbeelding
    // bewaard' hoort bij het Knipprogramma, niet bij een KDE-programma dat je nooit zelf opende.
    {"spectacle", "Spectacle", "Knipprogramma", "Snipping Tool", "bugos-knip"},
    // KDE Connect is the engine of Phone Link (Settings > Mobile devices): your phone's notifications, a call, 'Ring my
    // phone' come from Phone Link, like on Windows, not from a KDE program you never opened.
    {"kdeconnect", "KDE Connect", "Telefoonkoppeling", "Phone Link", "phone"},
};

// Algemene KDE-pictogrammen van diensten (het KDE-logo, het Plasma-logo, Tux, de KDE-apparatenmelder) en hun
// BugOS-tegenhanger. Een eigen pictogram van een melding (battery-caution, network-wireless-disconnected) blijft.
struct Icoon {
    const char *kde;
    const char *bugos;
};
const Icoon ICONEN[] = {
    {"kde", "bugos-logo"},
    {"kde-symbolic", "bugos-logo"},
    {"start-here-kde", "bugos-logo"},
    {"start-here-kde-symbolic", "bugos-logo"},
    {"start-here-kde-plasma", "bugos-logo"},
    {"start-here-kde-plasma-symbolic", "bugos-logo"},
    {"plasma", "bugos-logo"},
    {"plasmashell", "bugos-logo"},
    {"org.kde.plasmashell", "bugos-logo"},
    {"kwin", "bugos-logo"},
    {"preferences-system-linux", "bugos-logo"},
    {"device-notifier", "drive-removable-media-usb"},
    {"device-notifier-symbolic", "drive-removable-media-usb"},
    {"preferences-system-power-management", "battery-good"},
    {"applications-internet", "network-wireless"},
    {"kwalletmanager", "dialog-password"},
    {"spectacle", "bugos-knip"},
    {"org.kde.spectacle", "bugos-knip"},
};

// The do not disturb allow-list (see passesDoNotDisturb). Add a category here, never a second mechanism.
enum class Pass {
    WhenCallsAllowed,      // callsAllowed() (game mode's BugOSAllowCalls, else BugOSPriorityCalls), not while shared
    WhenRemindersAllowed,  // BugOSPriorityReminders (on by default), not while the screen is shared
    Always,                // a BugOS notice that reveals nothing private: also while the screen is shared
};
struct Doorlaat {
    const char *category;
    Pass pass;
};
const Doorlaat DND_ALLOW[] = {
    {"call.incoming", Pass::WhenCallsAllowed},
    {"alarm.ringing", Pass::WhenRemindersAllowed},
    {"x-bugos.capture", Pass::Always},
};

// Apps that ring with an ordinary notification (no 'call.incoming' category): their desktop entry, and the app name
// they give. Discord from Flathub is com.discordapp.Discord; the distribution packages are discord, discord-canary
// and discord-ptb.
const char *const CALL_APPS[] = {"com.discordapp.Discord", "com.discordapp.DiscordCanary", "discord", "discord-canary",
                                 "discord-ptb"};
const char *const CALL_APP_NAMES[] = {"discord", "discord canary", "discord ptb"};
// What such an app's ringing call says, in its title or text (lower case). Discord: "Incoming Call", "<name> is
// calling you", "<name> started a call."; also Dutch.
const char *const CALL_WORDS[] = {"incoming call", "incoming video call", "is calling", "calling you", "started a call",
                                  "inkomend gesprek", "inkomende oproep", "belt je", "belt jou", "is aan het bellen",
                                  "startte een gesprek"};
// Calendar reminder services (x-kde-appname) whose reminders carry no category.
const char *const REMINDER_SERVICES[] = {"kalendarac", "korgac"};

const Dienst *zoekDienst(const QString &dienst, const QString &appNaam)
{
    if (!dienst.isEmpty()) {
        for (const Dienst &d : DIENSTEN) {
            if (dienst == QLatin1String(d.dienst))
                return &d;
        }
    }
    // Geen (bekende) x-kde-appname: dan op de Engelse naam die KDE boven de melding zet. Een vertaalde naam
    // ('Apparaatmelder') herkennen we zo niet, maar KNotification stuurt x-kde-appname eigenlijk altijd mee.
    if (!appNaam.isEmpty()) {
        for (const Dienst &d : DIENSTEN) {
            if (appNaam == QLatin1String(d.engels))
                return &d;
        }
    }
    return nullptr;
}
} // namespace

namespace MeldingRegels
{

bool alsWaar(const QString &waarde, bool standaard)
{
    const QString w = waarde.trimmed().toLower();
    if (w == QLatin1String("true") || w == QLatin1String("1") || w == QLatin1String("yes") || w == QLatin1String("on"))
        return true;
    if (w == QLatin1String("false") || w == QLatin1String("0") || w == QLatin1String("no") || w == QLatin1String("off"))
        return false;
    return standaard;
}

Beleid beleid(const QList<KdeBestand::Inhoud> &lagen, const QString &app, const QString &dienst)
{
    Beleid b;
    // KDE's jaarlijkse vraag om geld te doneren aan KDE (donationmessage, elk jaar vanaf 1 december) is geen
    // melding voor iemand die BugOS gebruikt. Hij hoort uit te staan (kded5rc); komt hij toch, dan tonen we hem niet
    // en bewaren we hem niet.
    if (dienst == QLatin1String("donationmessage")) {
        b.kaartje = false;
        b.bewaren = false;
        b.weg = true;
        return b;
    }
    // Eerst de app (Instellingen > Meldingen schrijft daar), dan de KDE-dienst. Bewust NIET [Applications][@other]
    // (KDE: 'apps zonder desktop-entry niet in de geschiedenis'): de meldingen van BugOS zelf (notify-send --app-name
    // BugOS: updates, opnieuw opstarten) hebben geen desktop-entry, en die moet je in het meldingencentrum terugvinden.
    const QStringList groepen{app.isEmpty() ? QString() : QStringLiteral("Applications/") + app,
                              dienst.isEmpty() ? QString() : QStringLiteral("Services/") + dienst};
    for (const QString &g : groepen) {
        if (g.isEmpty())
            continue;
        b.kaartje = b.kaartje && alsWaar(KdeBestand::waarde(lagen, g, QStringLiteral("ShowPopups")), true);
        b.bewaren = b.bewaren && alsWaar(KdeBestand::waarde(lagen, g, QStringLiteral("ShowInHistory")), true);
        b.ookBijNietStoren = b.ookBijNietStoren
            || alsWaar(KdeBestand::waarde(lagen, g, QStringLiteral("ShowPopupsInDndMode")), false);
    }
    return b;
}

bool isIncomingCall(const QString &category)
{
    return category.trimmed() == QLatin1String("call.incoming");
}

bool callsAllowed(const QList<KdeBestand::Inhoud> &lagen)
{
    const QString gameMode = KdeBestand::waarde(lagen, QStringLiteral("DoNotDisturb"), QStringLiteral("BugOSAllowCalls"));
    if (!gameMode.trimmed().isEmpty())
        return alsWaar(gameMode, false);
    return alsWaar(KdeBestand::waarde(lagen, QStringLiteral("DoNotDisturb"), QStringLiteral("BugOSPriorityCalls")), true);
}

bool remindersAllowed(const QList<KdeBestand::Inhoud> &lagen)
{
    return alsWaar(KdeBestand::waarde(lagen, QStringLiteral("DoNotDisturb"), QStringLiteral("BugOSPriorityReminders")),
                   true);
}

bool isCallApp(const QString &appId, const QString &appName)
{
    const QString id = KdeBestand::kaleId(appId);
    for (const char *app : CALL_APPS) {
        if (id.compare(QLatin1String(app), Qt::CaseInsensitive) == 0)
            return true;
    }
    const QString naam = appName.trimmed().toLower();
    for (const char *name : CALL_APP_NAMES) {
        if (naam == QLatin1String(name))
            return true;
    }
    return false;
}

QString effectiveCategory(const QString &category, const QString &appId, const QString &dienst, const QString &appName,
                          const QString &summary, const QString &body)
{
    const QString c = category.trimmed();
    if (!c.isEmpty() && c != QLatin1String("im") && c != QLatin1String("im.received"))
        return c;
    if (isCallApp(appId, appName)) {
        const QString tekst = (summary + QLatin1Char('\n') + body).toLower();
        for (const char *word : CALL_WORDS) {
            if (tekst.contains(QLatin1String(word)))
                return QStringLiteral("call.incoming");
        }
    }
    if (c.isEmpty()) {
        for (const char *service : REMINDER_SERVICES) {
            if (dienst == QLatin1String(service))
                return QStringLiteral("alarm.ringing");
        }
    }
    return c;
}

bool quietWhenFullscreen(const QList<KdeBestand::Inhoud> &lagen)
{
    return alsWaar(KdeBestand::waarde(lagen, QStringLiteral("DoNotDisturb"), QStringLiteral("WhenFullscreen")), true);
}

bool passesDoNotDisturb(const QString &category, const QList<KdeBestand::Inhoud> &lagen, bool screenShared)
{
    const QString c = category.trimmed();
    if (c.isEmpty())
        return false;
    for (const Doorlaat &d : DND_ALLOW) {
        if (c != QLatin1String(d.category))
            continue;
        switch (d.pass) {
        case Pass::Always:
            return true;
        case Pass::WhenCallsAllowed:
            return !screenShared && callsAllowed(lagen);
        case Pass::WhenRemindersAllowed:
            return !screenShared && remindersAllowed(lagen);
        }
    }
    return false;
}

bool ignoreInhibit(const QString &desktopEntry)
{
    return KdeBestand::kaleId(desktopEntry) == QLatin1String(CAPTURES_APP_ID);
}

QString bugosIcoon(const QString &icoon)
{
    for (const Icoon &i : ICONEN) {
        if (icoon == QLatin1String(i.kde))
            return QString::fromLatin1(i.bugos);
    }
    return icoon;
}

Herkomst herkomst(const QString &dienst, const QString &appNaam, const QString &icoon, bool nederlands)
{
    Herkomst h{appNaam, bugosIcoon(icoon)};
    if (const Dienst *d = zoekDienst(dienst, appNaam)) {
        h.naam = QString::fromUtf8(nederlands ? d->nl : d->en);
        if (h.icoon.isEmpty())
            h.icoon = QString::fromLatin1(d->icoon);
    }
    return h;
}

QString alsOpmaak(const QString &tekst)
{
    QString uit = tekst.left(MAX_TEKST).toHtmlEscaped();
    uit.replace(QLatin1Char('\n'), QLatin1String("<br>"));
    return uit;
}

// Every '&' that does not begin a character is an '&' itself ("Tom&Jerry", "?page=2&lang=nl"): StyledText leaves out a name that
// it does not know. It knows only these five; an apostrophe comes as &apos; (GLib) or &#39; and becomes the character here.
static QString characters(const QString &text)
{
    static const QRegularExpression ampersand(
        QStringLiteral("&(?:(amp|lt|gt|quot|nbsp);|(apos);|#([0-9]{1,8});|#[xX]([0-9A-Fa-f]{1,6});)?"));
    QString out;
    qsizetype from = 0;
    for (auto it = ampersand.globalMatch(text); it.hasNext();) {
        const auto m = it.next();
        out += text.mid(from, m.capturedStart() - from);
        from = m.capturedEnd();
        const char32_t code = m.hasCaptured(2) ? U'\'' : m.hasCaptured(3) ? m.captured(3).toUInt() : m.captured(4).toUInt(nullptr, 16);
        if (m.hasCaptured(1)) {
            out += m.captured();
        } else if (code >= 0x20 && code <= QChar::LastValidCodePoint && !QChar::isSurrogate(code)) {
            out += QString::fromUcs4(&code, 1).toHtmlEscaped();
        } else {
            out += QLatin1String("&amp;");
            from = m.capturedStart() + 1;
        }
    }
    return out + text.mid(from);
}

QString veiligeOpmaak(const QString &tekst)
{
    const QString invoer = tekst.left(MAX_TEKST);
    // Een tag: <naam ...>, </naam>, <naam/>. Commentaar (<!-- -->) gaat er in zijn geheel uit.
    static const QRegularExpression commentaar(QStringLiteral("<!--.*?-->"),
                                               QRegularExpression::DotMatchesEverythingOption);
    static const QRegularExpression tag(QStringLiteral("<\\s*(/?)\\s*([A-Za-z][A-Za-z0-9]*)([^<>]*)>"));
    static const QRegularExpression href(QStringLiteral("href\\s*=\\s*(\"([^\"]*)\"|'([^']*)')"),
                                         QRegularExpression::CaseInsensitiveOption);
    QString schoon = invoer;
    schoon.remove(commentaar);
    // De tekst tussen de tags: een losse '<' of '>' wordt een teken. Anders kon een half afgemaakte tag ('<img
    // src=...' zonder '>') of 'a < b' toch nog als opmaak gelezen worden. &amp; and &lt; stay: that is markup of the app.
    auto tekstDeel = [](const QString &deel) {
        QString t = characters(deel);
        t.replace(QLatin1Char('<'), QLatin1String("&lt;"));
        t.replace(QLatin1Char('>'), QLatin1String("&gt;"));
        t.replace(QLatin1Char('\n'), QLatin1String("<br>"));
        return t;
    };
    QString uit;
    int vanaf = 0;
    auto it = tag.globalMatch(schoon);
    while (it.hasNext()) {
        const auto m = it.next();
        uit += tekstDeel(schoon.mid(vanaf, m.capturedStart() - vanaf));
        vanaf = m.capturedEnd();
        const bool sluit = !m.captured(1).isEmpty();
        const QString naam = m.captured(2).toLower();
        if (naam == QLatin1String("b") || naam == QLatin1String("i") || naam == QLatin1String("u")) {
            uit += sluit ? QStringLiteral("</%1>").arg(naam) : QStringLiteral("<%1>").arg(naam);
        } else if (naam == QLatin1String("br")) {
            uit += QLatin1String("<br>");
        } else if (naam == QLatin1String("a")) {
            if (sluit) {
                uit += QLatin1String("</a>");
                continue;
            }
            // Alleen een gewone link (http, https, mailto) houdt zijn adres; de rest (javascript:, file:, ...) niet.
            const auto h = href.match(m.captured(3));
            const QString adres = h.hasMatch() ? (h.captured(2).isEmpty() ? h.captured(3) : h.captured(2)) : QString();
            const QString schema = QUrl(adres).scheme().toLower();
            if (schema == QLatin1String("http") || schema == QLatin1String("https") || schema == QLatin1String("mailto"))
                uit += QStringLiteral("<a href=\"%1\">").arg(adres.toHtmlEscaped());
            else
                uit += QLatin1String("<a>");
        }
        // Elke andere tag (img, font, span, script, ...): weg. De tekst ertussen blijft gewoon staan.
    }
    uit += tekstDeel(schoon.mid(vanaf));
    // One line break between two lines, none before or after: under the bell a text has three lines. (Plasma does this too.)
    static const QRegularExpression spaces(QStringLiteral("[ \\t\\r]+"));
    static const QRegularExpression breaks(QStringLiteral(" ?(?:<br> ?)+"));
    uit.replace(spaces, QStringLiteral(" ")).replace(breaks, QStringLiteral("<br>"));
    if (uit.startsWith(QLatin1String("<br>")))
        uit.remove(0, 4);
    if (uit.endsWith(QLatin1String("<br>")))
        uit.chop(4);
    return uit;
}

} // namespace MeldingRegels
