// Meldingen: de meldingendienst van BugOS (org.freedesktop.Notifications), die in Plasma in plasmashell zat.
// Zonder deze dienst werkt notify-send niet, en BugOS meldt veel zo (updates, apps klaar, Steam, ...).
//
// De QML toont de lijst (lijst) als kaartjes rechtsonder. Een melding verdwijnt vanzelf na de tijd die de app vraagt
// (standaard 6 seconden), behalve een dringende (urgency 2). 'Niet storen' (snelmenu) staat in plasmanotifyrc
// [DoNotDisturb] Until, zoals bugos-start-data het schrijft: dan geen kaartje (behalve dringend).
//
// The bell (geschiedenis) keeps the last 50 with their buttons. An app stops listening after NotificationClosed: for one with
// a button or a click action that signal comes when it leaves the bell, so its buttons keep working there. The app then waits
// (notify-send --action too), possibly for hours. For any other notification it comes when the card goes.
//
// Verder (zie MeldingRegels):
//  - Wat je per app koos in Instellingen > Meldingen (plasmanotifyrc [Applications][<app>] ShowPopups=false) geldt
//    hier ook, net als de standaarden van BugOS en KDE in /etc/xdg/plasmanotifyrc (ShowInHistory, ShowPopupsInDndMode).
//    Een app die een melding stuurt, komt in die lijst van Instellingen (Seen=true, zoals Plasma dat deed).
//  - Meldingen van KDE-diensten heten hier 'Apparaten', 'Internet', 'Batterij en energie' in plaats van 'Device
//    Notifier' en de rest, met een BugOS-pictogram. KDE's jaarlijkse vraag om te doneren komt er niet door.
//  - Even stil (Inhibit/UnInhibit, zoals Plasma): xdg-desktop-portal-kde vraagt dat zolang je je scherm deelt. Dan
//    geen kaartjes (behalve dringende), wel in het meldingencentrum, en daarna één kaartje 'er kwamen N meldingen
//    binnen'. Stopt de app die erom vroeg (of loopt hij vast) zonder UnInhibit, dan houdt het stil zijn vanzelf op.
//    Captures (bugos-captures) is the exception: its replay buffer is a screencast that runs for hours, so its Inhibit
//    is ignored (MeldingRegels::ignoreInhibit). An Inhibit without app id is asked about: lifted when Captures' replay
//    buffer runs now, or starts within a few seconds (its StateChanged signal; see vraagCaptures).
//  - Quiet during games and movies (Settings > Notifications; plasmanotifyrc [DoNotDisturb] WhenFullscreen, default
//    true, as in Plasma): while a fullscreen window is active (fullscreen, set by the shell's QML from the taskbar's
//    own fullscreen detection), popups wait in the notification center under the same rules as do not disturb: urgent
//    ones, apps allowed in do not disturb and the allow-list still show. When the window is gone, one card says how
//    many came in, as after a screen share.
//  - Whenever it is quiet (do not disturb, Inhibit or a fullscreen window), the sounds that apps play with their
//    notifications are muted, as Plasma's applet did (NotificationSound).
//  - Dezelfde kaartjes voor het meldingenportaal van Flatpak-apps (PortaalMeldingen) en voor de schil zelf
//    (eigenMelding). Hun knoppen gaan niet als D-Bus-sein naar notify-send-apps, maar terug naar wie het kaartje
//    maakte (het sein andereActie).
#pragma once

#include "kdebestand.h"

#include <QDBusContext>
#include <QDateTime>
#include <QElapsedTimer>
#include <QHash>
#include <QObject>
#include <QSet>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>

class NotificationSound;
class QDBusServiceWatcher;
class QFileSystemWatcher;
class QTimer;

class Meldingen : public QObject, protected QDBusContext
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.freedesktop.Notifications")
    Q_PROPERTY(QVariantList lijst READ lijst NOTIFY lijstVeranderd)
    // Het meldingencentrum (de bel): de laatste meldingen, nieuwste eerst, ook die je tijdens 'niet storen' niet zag.
    Q_PROPERTY(QVariantList geschiedenis READ geschiedenis NOTIFY geschiedenisVeranderd)
    Q_PROPERTY(int ongelezen READ ongelezen NOTIFY geschiedenisVeranderd)
    // Voor het meldingencentrum: staan meldingen nu even stil (Inhibit), en op wiens vraag ('Firefox').
    // (Alleen voor de QML: deze eigenschappen staan niet op D-Bus, want het object exporteert geen eigenschappen. Zo kan
    // geen ander programma je meldingen (geschiedenis) uitlezen.)
    Q_PROPERTY(bool stil READ stil NOTIFY stilVeranderd)
    Q_PROPERTY(QString stilDoor READ stilDoor NOTIFY stilVeranderd)
    // Do not disturb is on right now (see the top), for the bell next to the clock and the switch above the notifications.
    // The quick menu, Settings and Game mode change it in the file; at its end time it goes off by itself.
    Q_PROPERTY(bool doNotDisturb READ doNotDisturb NOTIFY doNotDisturbChanged)
    // A fullscreen window (a game, a video) is active on one of the screens. Written by the shell's QML (Shell.qml,
    // from Takenlijst.qml fullscreenActive: only a real, visible window with a size counts). Not on D-Bus either.
    Q_PROPERTY(bool fullscreen READ fullscreen WRITE setFullscreen NOTIFY fullscreenChanged)
public:
    // Van wie een kaartje komt: een gewone app (D-Bus, notify-send), het meldingenportaal (Flatpak), of de schil zelf.
    enum class Bron { Fdo, Portaal, Schil };

    // Een nieuw kaartje, van welke bron ook (zie plaats).
    struct Kaart {
        QString app;              // de naam boven het kaartje (Firefox, Apparaten, BugOS)
        QString icoon;            // naam uit het thema, een pad, of melding:<n> (Plaatjes)
        QString appIcon;          // the icon of the app, also when 'icoon' is a picture that came with the notification
        QString kop;              // gewone tekst (geen opmaak)
        QString tekst;            // al veilige opmaak (MeldingRegels::veiligeOpmaak of alsOpmaak)
        QVariantList knoppen;     // [{sleutel, tekst}]
        QString program;          // a click starts this program of BugOS instead of going back to the sender
        bool standaard = false;   // klikken op het kaartje zelf doet iets (sleutel "default")
        bool dringend = false;    // blijft staan tot je hem wegklikt, ook bij 'niet storen'
        bool vluchtig = false;    // niet bewaren in het meldingencentrum
        bool geenKaartje = false; // alleen in het meldingencentrum, niet rechtsonder
        QString category;         // e.g. call.incoming, x-bugos.capture: see MeldingRegels::passesDoNotDisturb
        int ms = -1;              // hoe lang in beeld: -1 standaard (6 s), 0 blijft staan
        QString appId;            // desktop-entry zonder .desktop: voor jouw keuze per app (en Seen)
        QString dienst;           // x-kde-appname van een KDE-dienst: voor de keuzes per dienst
    };

    explicit Meldingen(QObject *ouder = nullptr);
    bool aanmelden();
    QVariantList lijst() const { return m_lijst; }
    QVariantList geschiedenis() const { return m_geschiedenis; }
    int ongelezen() const { return m_ongelezen; }
    bool stil() const { return !m_tegenhouders.isEmpty(); }
    QString stilDoor() const;
    bool doNotDisturb() const { return m_doNotDisturb; }
    bool fullscreen() const { return m_fullscreen; }
    void setFullscreen(bool on);
    // Popups are held for a fullscreen window right now: one is active and "Quiet during games and movies" is on.
    bool fullscreenQuiet() const;

    // Een kaartje tonen (en/of bewaren) volgens de regels; geeft zijn nummer. vervang: the number of the notification that this
    // one replaces (it keeps that number), or 0.
    uint plaats(const Kaart &kaart, uint vervang, Bron bron);
    // Een melding klopt niet meer (de app trekt hem in): van het scherm en uit het meldingencentrum.
    void trekIn(uint id);
    // Staat dit nummer nog in beeld?
    bool inBeeld(uint id) const;

    // Het meldingencentrum: alles weg, één weg, alles gezien (de bel opent), of een knop van een oude melding.
    Q_INVOKABLE void wisGeschiedenis();
    Q_INVOKABLE void uitGeschiedenis(uint id, uint reden = 2);
    Q_INVOKABLE void allesGelezen();
    Q_INVOKABLE void actieUitGeschiedenis(uint id, const QString &sleutel);

    // Vanuit de QML: een kaartje dichtklikken (reden 2) of een knop erop (actie).
    Q_INVOKABLE void sluit(uint id);
    Q_INVOKABLE void actie(uint id, const QString &sleutel);

    // Een kaartje van de schil zelf (bijvoorbeeld: 'het scherm veranderen lukte niet'), als BugOS.
    Q_INVOKABLE uint eigenMelding(const QString &kop, const QString &tekst, const QString &icoon = QString());

    // Hulp voor 'niet storen' (ook voor de test): 'jaar,maand,dag,uur,min,sec[,zone]' of een ISO-tijd.
    static bool tijdInToekomst(const QString &tekst, const QDateTime &nu);
    static QDateTime readTime(const QString &text);   // the same notation; not valid when it is no time

public Q_SLOTS:
    Q_SCRIPTABLE QStringList GetCapabilities();
    Q_SCRIPTABLE uint Notify(const QString &app_name, uint replaces_id, const QString &app_icon,
                             const QString &summary, const QString &body, const QStringList &actions,
                             const QVariantMap &hints, int expire_timeout);
    Q_SCRIPTABLE void CloseNotification(uint id);
    Q_SCRIPTABLE QString GetServerInformation(QString &vendor, QString &version, QString &spec_version);
    // Even stil (een uitbreiding van KDE op de specificatie, die xdg-desktop-portal-kde gebruikt bij scherm delen).
    // Geeft een nummer ('koekje') terug; met UnInhibit(koekje) mag het weer.
    Q_SCRIPTABLE uint Inhibit(const QString &desktop_entry, const QString &reason, const QVariantMap &hints);
    Q_SCRIPTABLE void UnInhibit(uint cookie);

private Q_SLOTS:
    void capturesVeranderd();   // Captures' StateChanged: did its replay buffer just start?

Q_SIGNALS:
    Q_SCRIPTABLE void NotificationClosed(uint id, uint reason);
    // The start token for the click that ActionInvoked tells next: with it the app may bring its window to the front.
    Q_SCRIPTABLE void ActivationToken(uint id, const QString &activation_token);
    Q_SCRIPTABLE void ActionInvoked(uint id, const QString &action_key);
    void lijstVeranderd();
    void geschiedenisVeranderd();
    void stilVeranderd();
    void doNotDisturbChanged();
    void fullscreenChanged();
    // Een knop (of het kaartje zelf: "default") op een kaartje van het portaal of de schil, met het startbewijs (of leeg).
    void andereActie(uint id, const QString &sleutel, const QString &token);

private:
    struct Tegenhouder {
        QString appId;    // wie het vroeg (desktop-entry), voor 'stil op vraag van Firefox'
        QString reden;
        QString dienst;   // de unieke naam op de bus (':1.42'): verdwijnt die, dan stopt dit stil zijn
        bool zonderApp = false;   // no app id: possibly Captures' own screencast (vraagCaptures)
        qint64 sinds = 0;         // when it came (m_klok, ms)
    };

    void weg(uint id, uint reden);
    void vervallen(uint id);   // een D-Bus-app hoort meteen dat zijn melding 'vervallen' is (geen kaartje)
    bool known(uint id) const;   // on the screen or under the bell
    QVariantMap takeRow(int row);
    bool waitsInCentre(uint id) const;   // the bell keeps it, with a button or a click that the app waits for
    void leftCentre(const QVariantMap &card, uint reason);   // the app of such a notification hears that it is closed
    bool nietStoren(const QList<KdeBestand::Inhoud> &lagen) const;
    void readDoNotDisturb();   // the file changed, or the end time came
    bool quiet(const QList<KdeBestand::Inhoud> &lagen) const;   // popups wait: do not disturb, Inhibit or fullscreen
    void soundFollows();   // the sounds of notifications are muted while it is quiet
    void bewaarInGeschiedenis(const QVariantMap &kaartje);
    void registreerApp(const QString &appId);
    void stilVoorbij(const QList<uint> &koekjes);
    void reportMissed();   // quiet is over (no Inhibit, no fullscreen quiet): one card with how many came in
    bool fullscreenQuiet(const QList<KdeBestand::Inhoud> &lagen) const;
    void vraagCaptures();   // Inhibits without app id: is it Captures' replay buffer?
    Bron bronVan(uint id) const;
    QString veldVan(uint id, const QString &veld) const;

    QVariantList m_lijst;
    QVariantList m_geschiedenis;
    int m_ongelezen = 0;
    QHash<uint, QTimer *> m_klokken;
    uint m_volgende;

    QHash<uint, Tegenhouder> m_tegenhouders;   // koekje -> wie
    QElapsedTimer m_klok;                      // monotonic, for Tegenhouder::sinds
    uint m_laatsteKoekje = 0;
    QSet<uint> m_missed;                       // no card because it was quiet for a moment (Inhibit, a fullscreen window)
    bool m_fullscreen = false;                 // a fullscreen window is active (from the QML)
    QDBusServiceWatcher *m_wachter;
    NotificationSound *m_sound;
    QFileSystemWatcher *m_settings;            // plasmanotifyrc, for doNotDisturb and the sounds
    QTimer *m_doNotDisturbEnd;
    bool m_doNotDisturb = false;
    QSet<QString> m_bekendeApps;               // al aangemeld bij Instellingen (Seen), deze sessie
    QSet<uint> m_clicked;                      // clicked, and waiting for KWin's start token
};
