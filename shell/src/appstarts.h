// AppStarts: notices every app that starts, whatever started it, for "Recently used" in Start.
//
// Desktop launchers start an app in a systemd unit of its own, named after its .desktop file (the XDG convention
// "app-[<launcher>-]<desktop id>[@<random>].service" or "app-[<launcher>-]<desktop id>-<random>.scope"): Start and
// the taskbar (bugos-start-data), KIO (Files, Dolphin, .desktop activation, xdg-open through the portal) and Flatpak
// itself ("app-flatpak-<app id>-<pid>.scope", for every 'flatpak run': Chrome, Steam, ...). systemd's user manager
// announces each new unit on the session bus (org.freedesktop.systemd1.Manager.UnitNew, after Subscribe()), so one
// signal covers every route. Units started at sign-in (xdg-autostart, "@autostart") are not apps you opened, and neither
// are those of a reload (a switch in Settings that turns on a service): systemd then announces everything that runs again.
#pragma once

#include <QDBusConnection>
#include <QDeadlineTimer>
#include <QObject>
#include <QString>

class AppStarts : public QObject
{
    Q_OBJECT
public:
    explicit AppStarts(const QDBusConnection &bus, QObject *parent = nullptr);

    // Subscribe to systemd's user manager on the bus. False when there is none (no systemd for the user).
    bool start();

    // The desktop id ("com.google.Chrome.desktop") of an app unit, or empty for any other unit (a service, a slice,
    // an autostarted app, a name that is not a desktop id).
    static QString desktopIdFromUnit(const QString &unit);

Q_SIGNALS:
    // An app started: its desktop id, with ".desktop".
    void started(const QString &desktopId);

private Q_SLOTS:
    // (Only the unit's name: its object path is not needed, and a slot with fewer arguments than the signal is fine.)
    void unitNew(const QString &unit);
    // systemd reads its files again (true), and is ready with that and with its announcements (false).
    void reloading(bool active);

private:
    QDBusConnection m_bus;
    QDeadlineTimer m_reload;   // runs during a reload
};
