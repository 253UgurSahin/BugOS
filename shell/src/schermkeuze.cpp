#include "schermkeuze.h"

#include "dbusnaam.h"

#include <QDBusConnection>

SchermKeuze::SchermKeuze(QObject *ouder)
    : QObject(ouder)
{
}

bool SchermKeuze::aanmelden()
{
    auto bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return false;
    if (!bus.registerObject(QStringLiteral("/org/kde/kscreen/osdService"), this, QDBusConnection::ExportScriptableSlots))
        return false;
    DbusNaam::neem(QStringLiteral("org.kde.kscreen.osdService"), this);
    return true;
}

void SchermKeuze::showActionSelector()
{
    // Meteen terug (de sneltoets wacht met dbus-send --print-reply op het antwoord); de QML doet de rest.
    Q_EMIT tonen();
}

void SchermKeuze::hideOsd()
{
    Q_EMIT verbergen();
}
