// PortaalMeldingen: meldingen van Flatpak-apps via het meldingenportaal (xdg-desktop-portal), als BugOS-kaartjes.
//
// Waarom: Firefox (Flatpak) mag org.freedesktop.Notifications niet zelf aanroepen. Zijn meldingen (downloads, Gmail,
// WhatsApp Web, Teams) gaan via xdg-desktop-portal, en dat geeft ze aan de 'achterkant' die kde-portals.conf noemt:
// Notification=plasmanotify, op de bus org.freedesktop.impl.portal.desktop.plasmanotify. Die zat in plasmashell.
// Zonder Plasma (de BugOS-sessie) had niemand die naam: de meldingen gingen stil verloren, en de app hoorde zelfs dat
// het gelukt was. bugos-shell neemt die naam nu, maar alleen als hij de schil van de sessie is (als hij
// org.kde.plasmashell heeft, zie main.cpp): in de klassieke sessie heeft plasmashell hem, en daar blijft de schil
// vanaf. Zo hoeft er aan de instellingen van het portaal (kde-portals.conf) niets te veranderen.
//
// De interface is versie 2 van org.freedesktop.impl.portal.Notification (xdg-desktop-portal 1.22 in Fedora 44,
// nagekeken in /usr/share/dbus-1/interfaces/org.freedesktop.impl.portal.Notification.xml in de test-VM). Het portaal
// leest onze versie maar één keer, als het zelf start: was de schil er toen nog niet, dan praat het versie 1 met ons.
// Daarom kunnen we beide: het pictogram als bytes (versie 1) of als open bestand (versie 2), 'body' en 'markup-body'.
//
// Klikken: een actie met 'app.' ervoor biedt de app zelf aan op de bus (GApplication); die starten we rechtstreeks
// (org.freedesktop.Application.ActivateAction op de naam van de app; zo nodig start D-Bus de app). Elke andere actie
// (libnotify, dus ook Firefox: 'default') gaat terug met het sein ActionInvoked, en het portaal geeft hem aan de app.
// Zo doet KDE het ook (plasma-workspace 6.8, libnotificationmanager/portal_p.cpp).
#pragma once

#include "meldingen.h"

#include <QHash>
#include <QList>
#include <QObject>
#include <QStringList>
#include <QVariant>
#include <QVariantList>
#include <QVariantMap>

class PortaalMeldingen : public QObject
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.freedesktop.impl.portal.Notification")
    Q_PROPERTY(uint version READ versie)
    // Welke 'category' en knop-'purpose' wij speciaal tonen: geen. (Alles komt als gewoon kaartje.)
    Q_PROPERTY(QVariantMap SupportedOptions READ opties)
public:
    explicit PortaalMeldingen(Meldingen *meldingen, QObject *ouder = nullptr);

    // Het object /org/freedesktop/portal/desktop en de naam org.freedesktop.impl.portal.desktop.plasmanotify.
    bool aanmelden();

    uint versie() const { return 2; }
    QVariantMap opties() const { return QVariantMap(); }

    // Het pictogram uit een melding van het portaal: een naam uit het thema, of melding:<n> (Plaatjes) voor bytes of
    // een open bestand. Leeg als er geen (bruikbaar) pictogram is. Ook voor de test.
    static QString icoonUit(const QVariant &waarde);
    // Een geldige naam op de bus voor een app (org.mozilla.firefox): punten, minstens twee delen, geen cijfer vooraan.
    static bool geldigeBusNaam(const QString &naam);
    // Het pad van het object van een app op de bus: /org/mozilla/firefox ('-' wordt '_', zoals GApplication doet).
    static QString appPad(const QString &appId);

public Q_SLOTS:
    Q_SCRIPTABLE void AddNotification(const QString &app_id, const QString &id, const QVariantMap &notification);
    Q_SCRIPTABLE void RemoveNotification(const QString &app_id, const QString &id);

Q_SIGNALS:
    Q_SCRIPTABLE void ActionInvoked(const QString &app_id, const QString &id, const QString &action,
                                    const QVariantList &parameter);

private:
    // Wat het portaal ons bij een kaartje gaf: van wie, zijn eigen naam ervoor, en wat elke knop doet.
    struct Item {
        QString appId;
        QString id;
        QString standaardActie;   // default-action (leeg: klikken opent de app, als die dat kan)
        QVariant standaardDoel;   // default-action-target
        QStringList acties;       // per knop: action (sleutel "knop<i>")
        QVariantList doelen;      // per knop: target
    };
    void actie(uint kaart, const QString &sleutel, const QString &token);
    uint kaartVan(const QString &appId, const QString &id) const;
    void onthoud(uint kaart, const Item &item);
    void vergeet(uint kaart);

    Meldingen *m_meldingen;
    QHash<uint, Item> m_items;   // nummer van het kaartje -> wat het portaal gaf
    QList<uint> m_volgorde;      // de oudste eerst; we onthouden er hoogstens MAX_ITEMS
};
