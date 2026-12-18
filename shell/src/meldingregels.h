// MeldingRegels: wat de schil met een melding doet vóór hij een kaartje wordt.
//
//  - Beleid: wat jij per app koos in Instellingen > Meldingen (plasmanotifyrc, [Applications][<app>] ShowPopups=false),
//    en wat BugOS of KDE als standaard meegeeft (/etc/xdg/plasmanotifyrc: bijvoorbeeld 'energie mag ook bij niet
//    storen'). Dezelfde sleutels als Plasma, zodat de keuze in de klassieke sessie ook geldt.
//  - BugOS-namen: meldingen van KDE-diensten (KNotification) kwamen binnen als 'Device Notifier', 'Network
//    Management', 'Power Management' met het KDE-logo. Die krijgen hier een gewone BugOS-naam en -pictogram.
//  - Veilige opmaak: een melding mag een beetje opmaak hebben (vet, schuin, een link), maar geen plaatjes van
//    internet (<img src="https://...">): die zou de schil anders zelf ophalen, en dan weet een website wanneer jij
//    een melding kreeg.
#pragma once

#include "kdebestand.h"

#include <QString>

namespace MeldingRegels
{
struct Beleid {
    bool kaartje = true;            // ShowPopups: een kaartje rechtsonder
    bool bewaren = true;            // ShowInHistory: in het meldingencentrum (de bel)
    bool ookBijNietStoren = false;  // ShowPopupsInDndMode: ook als 'niet storen' aan staat
    bool weg = false;               // helemaal niet tonen en niet bewaren (zie beleid())
};

// Het beleid voor een melding van deze app (desktop-entry, zonder .desktop) en/of KDE-dienst (x-kde-appname). lagen:
// plasmanotifyrc zoals KdeBestand::lagen het geeft (jouw keuzes eerst). Staat het kaartje bij de app óf bij de dienst
// uit, dan komt er geen kaartje (zo doet Plasma het ook).
Beleid beleid(const QList<KdeBestand::Inhoud> &lagen, const QString &app, const QString &dienst);

// KConfig schrijft true/false, maar leest ook 1/0, yes/no en on/off. Iets anders: de standaard.
bool alsWaar(const QString &waarde, bool standaard);

// An incoming call: the category 'call.incoming' (the hint "category" of org.freedesktop.Notifications, or the
// "category" of the notification portal, version 2). Only that one: a missed or ended call is an ordinary notification.
bool isIncomingCall(const QString &category);
// Do not disturb lets incoming calls through. While game mode is on, bugos-game-mode writes [DoNotDisturb]
// BugOSAllowCalls (true or false, from its 'Let calls through') and that decides; otherwise the priority setting
// [DoNotDisturb] BugOSPriorityCalls of Settings > Notifications > Priority notifications does (on unless false, as
// Windows' "Show incoming calls").
bool callsAllowed(const QList<KdeBestand::Inhoud> &lagen);
// Priority notifications: reminders ('alarm.ringing') show while do not disturb is on, unless [DoNotDisturb]
// BugOSPriorityReminders=false.
bool remindersAllowed(const QList<KdeBestand::Inhoud> &lagen);

// Apps whose call notifications carry no category: Discord (Flatpak com.discordapp.Discord, and the discord package
// names) sends an ordinary notification for a ringing call. appId: the desktop entry (without .desktop); appName: the
// name the notification gave ("Discord"), for a client that sends no desktop entry.
bool isCallApp(const QString &appId, const QString &appName);
// The category this notification counts as: its own, or 'call.incoming' for a call app's ringing call (its title or
// text says so), or 'alarm.ringing' for a calendar reminder service (KDE's kalendarac and korgac). dienst:
// x-kde-appname.
QString effectiveCategory(const QString &category, const QString &appId, const QString &dienst, const QString &appName,
                          const QString &summary, const QString &body);

// The do not disturb allow-list: one table of categories that may show a popup while do not disturb (or game mode) is
// on. 'call.incoming' only when calls are allowed and nobody is sharing the screen; 'alarm.ringing' when reminders are
// allowed, also not while the screen is shared; 'x-bugos.capture' ("Clip saved", from Settings > Apps and gaming >
// Captures) always, like the Game Bar's toast in a game.
bool passesDoNotDisturb(const QString &category, const QList<KdeBestand::Inhoud> &lagen, bool screenShared);

// "Quiet during games and movies" (Settings > Notifications): [DoNotDisturb] WhenFullscreen in plasmanotifyrc, true
// unless set to false (Plasma's default too).
bool quietWhenFullscreen(const QList<KdeBestand::Inhoud> &lagen);

// Captures (bugos-captures) records the screen through the portal, so xdg-desktop-portal-kde asks the notification
// server to be quiet for as long as it records (Inhibit). A replay buffer runs for hours: that request is ignored.
// desktop_entry: as Inhibit got it (with or without .desktop).
bool ignoreInhibit(const QString &desktopEntry);
inline constexpr const char *CAPTURES_APP_ID = "bugos-captures";

struct Herkomst {
    QString naam;    // boven het kaartje (Firefox, Apparaten, BugOS, ...)
    QString icoon;   // naam uit het thema of pad
};
// De naam en het pictogram die je ziet. dienst: x-kde-appname van een KDE-dienst (of leeg); appNaam en icoon: wat de
// melding zelf zei. Een bekende KDE-dienst krijgt een BugOS-naam; een algemeen KDE-pictogram een BugOS-pictogram.
Herkomst herkomst(const QString &dienst, const QString &appNaam, const QString &icoon, bool nederlands);
// Alleen het pictogram: het KDE-logo en andere KDE-pictogrammen voor diensten worden die van BugOS.
QString bugosIcoon(const QString &icoon);

// Opmaak die een kaartje mag tonen (QML StyledText): <b>, <i>, <u>, <br> en <a href="http(s)/mailto">. Al het andere
// gaat eruit, de tekst ertussen blijft. Hoogstens MAX_TEKST tekens.
QString veiligeOpmaak(const QString &tekst);
// Gewone tekst (zonder opmaak) zo dat hij als opmaak precies zo te zien is: '<' en '&' blijven tekens, een nieuwe
// regel wordt <br>.
QString alsOpmaak(const QString &tekst);

constexpr int MAX_KOP = 300;     // een kop is één regel; meer dan dit is nooit nodig
constexpr int MAX_TEKST = 4000;  // het kaartje toont vijf regels; het meldingencentrum ook
}
