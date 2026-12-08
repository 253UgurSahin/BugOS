// DbusNaam: een naam op de sessiebus nemen, en het opnieuw proberen als een ander programma hem nog even heeft.
//
// Waarom opnieuw proberen: bij het starten van de sessie (of na een wissel van bureaublad) kan een Plasma die net
// stopt, of de KDE-schermkeuze (kscreen_osd_service, die stopt pas na een minuut niets doen), de naam nog hebben.
// QDBusConnection::registerService staat niet in de rij (DBUS_NAME_FLAG_DO_NOT_QUEUE) en geeft dan meteen 'nee'.
// Daarom elke twee seconden opnieuw, een minuut lang. We nemen een naam nooit af van een ander programma dat hem
// echt gebruikt (geen ReplaceExistingService): in de klassieke sessie blijft alles van Plasma.
#pragma once

#include <QDBusConnection>
#include <QObject>
#include <QString>
#include <QTimer>

#include <functional>
#include <memory>

namespace DbusNaam
{
// Neemt 'naam' (meteen of later). gelukt() komt één keer, zodra de naam van ons is (ook als dat meteen is: dan nog
// vóór neem() terugkomt). Geeft true als het meteen lukte. ouder: zolang die bestaat, blijft het proberen lopen.
inline bool neem(const QString &naam, QObject *ouder, const std::function<void()> &gelukt = {})
{
    if (QDBusConnection::sessionBus().registerService(naam)) {
        if (gelukt)
            gelukt();
        return true;
    }
    auto *klok = new QTimer(ouder);
    klok->setInterval(2000);
    auto pogingen = std::make_shared<int>(0);
    QObject::connect(klok, &QTimer::timeout, ouder, [klok, pogingen, naam, gelukt]() {
        if (QDBusConnection::sessionBus().registerService(naam)) {
            if (gelukt)
                gelukt();
            klok->deleteLater();
        } else if (++*pogingen >= 30) {
            klok->deleteLater();   // een minuut geprobeerd: dan heeft een ander programma hem echt
        }
    });
    klok->start();
    return false;
}
} // namespace DbusNaam
