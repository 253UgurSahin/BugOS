// Test of AppStarts (shell/src/appstarts.cpp): "Recently used" in Start notices every app that starts.
//
//  - which systemd units are app starts, and their desktop id: Flatpak's own scope (Chrome, Steam), a scope from
//    Start or the taskbar (bugos-start-data, with an escaped '-'), a KIO service (Files, .desktop activation), a GNOME
//    launcher; not an autostarted app, a slice, a plain service or a strange name;
//  - on a private session bus (dbus-run-session) with a stand-in systemd user manager: AppStarts subscribes
//    (Manager.Subscribe) and turns UnitNew into started("<id>.desktop"); a UnitNew from another sender is ignored, and so
//    are those of a reload, in which systemd names every app that runs once more.
//
// Usage: dbus-run-session -- appstarts-test
#include "../src/appstarts.h"

#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusObjectPath>
#include <QElapsedTimer>
#include <QStringList>

#include <cstdio>
#include <functional>

static int failures = 0;
static void check(bool good, const QString &what)
{
    std::printf("%s%s\n", good ? "OK    " : "FAIL  ", qPrintable(what));
    std::fflush(stdout);
    if (!good)
        ++failures;
}

// The stand-in for systemd's user manager: it only counts Subscribe calls.
class FakeManager : public QObject
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.freedesktop.systemd1.Manager")
public:
    int subscribed = 0;
public Q_SLOTS:
    void Subscribe() { ++subscribed; }
};

static void waitFor(const std::function<bool()> &done, int ms = 3000)
{
    QElapsedTimer t;
    t.start();
    while (!done() && t.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
}

static QDBusMessage managerSignal(const QString &name, const QVariantList &arguments)
{
    QDBusMessage m = QDBusMessage::createSignal(QStringLiteral("/org/freedesktop/systemd1"),
                                                QStringLiteral("org.freedesktop.systemd1.Manager"), name);
    m.setArguments(arguments);
    return m;
}

static QDBusMessage unitNew(const QString &unit)
{
    return managerSignal(QStringLiteral("UnitNew"),
                         {unit, QVariant::fromValue(QDBusObjectPath(QStringLiteral("/org/freedesktop/systemd1/unit/x")))});
}

static QDBusMessage reloading(bool active) { return managerSignal(QStringLiteral("Reloading"), {active}); }

int main(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);

    const struct {
        const char *unit;
        const char *id;
        const char *what;
    } cases[] = {
        {"app-flatpak-com.google.Chrome-12345.scope", "com.google.Chrome.desktop", "Flatpak's own scope (Chrome)"},
        {"app-flatpak-com.valvesoftware.Steam-801.scope", "com.valvesoftware.Steam.desktop", "Flatpak's own scope (Steam)"},
        {"app-flatpak-org.example.My-App-77.scope", "org.example.My-App.desktop", "Flatpak keeps a '-' in the app id"},
        {"app-bugos\\x2dfiles-3f2a1b2c3d.scope", "bugos-files.desktop", "Start or the taskbar (bugos-start-data)"},
        {"app-org.kde.dolphin@0b1c2d3e4f5a.service", "org.kde.dolphin.desktop", "a KIO service (Files, .desktop)"},
        {"app-gnome-org.gnome.Calculator-4242.scope", "org.gnome.Calculator.desktop", "another launcher's scope"},
        {"app-com.valvesoftware.Steam@autostart.service", "", "an app started at sign-in does not count"},
        {"app.slice", "", "a slice is not an app"},
        {"app-flatpak.slice", "", "Flatpak's slice is not an app"},
        {"plasma-powerdevil.service", "", "a service is not an app"},
        {"app-noscope.scope", "", "a scope without a random part"},
        {"app-flatpak-x;rm\\x20-rf-1.scope", "", "a name that is no desktop id"},
    };
    for (const auto &c : cases) {
        const QString got = AppStarts::desktopIdFromUnit(QString::fromUtf8(c.unit));
        check(got == QString::fromUtf8(c.id),
              QStringLiteral("%1: %2 -> '%3'").arg(QString::fromUtf8(c.what), QString::fromUtf8(c.unit), got));
    }

    // A stand-in user manager on its own connection, owning systemd's name on this private bus.
    QDBusConnection systemd = QDBusConnection::connectToBus(QDBusConnection::SessionBus, QStringLiteral("systemd"));
    FakeManager manager;
    const bool owned = systemd.registerService(QStringLiteral("org.freedesktop.systemd1"))
                       && systemd.registerObject(QStringLiteral("/org/freedesktop/systemd1"), &manager,
                                                 QDBusConnection::ExportAllSlots);
    check(owned, QStringLiteral("a stand-in systemd user manager on the private bus"));

    AppStarts starts(QDBusConnection::sessionBus());
    QStringList seen;
    QObject::connect(&starts, &AppStarts::started, [&seen](const QString &id) { seen << id; });
    check(starts.start(), QStringLiteral("AppStarts listens to the user manager"));
    waitFor([&] { return manager.subscribed > 0; });
    check(manager.subscribed == 1, QStringLiteral("it subscribes, so systemd sends UnitNew (%1)").arg(manager.subscribed));

    systemd.send(unitNew(QStringLiteral("app-flatpak-com.google.Chrome-12345.scope")));
    systemd.send(unitNew(QStringLiteral("app-com.valvesoftware.Steam@autostart.service")));
    systemd.send(unitNew(QStringLiteral("app-bugos\\x2dfiles-3f2a1b.scope")));
    waitFor([&] { return seen.size() >= 2; });
    check(seen == QStringList({QStringLiteral("com.google.Chrome.desktop"), QStringLiteral("bugos-files.desktop")}),
          QStringLiteral("UnitNew of an app becomes started(<id>.desktop); an autostart does not (%1)")
              .arg(seen.join(QLatin1Char(','))));

    // The same signal from another program on the bus is not systemd's word.
    QDBusConnection other = QDBusConnection::connectToBus(QDBusConnection::SessionBus, QStringLiteral("other"));
    other.send(unitNew(QStringLiteral("app-flatpak-org.evil.App-1.scope")));
    QElapsedTimer t;
    t.start();
    while (t.elapsed() < 300)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    check(!seen.contains(QStringLiteral("org.evil.App.desktop")),
          QStringLiteral("a UnitNew from another sender is ignored (%1)").arg(seen.join(QLatin1Char(','))));

    // A switch in Settings that turns on a service makes systemd read its files again. It then names every unit as new,
    // also the apps that were open already: they all went to the top of Recently used (B351).
    seen.clear();
    systemd.send(reloading(true));
    systemd.send(unitNew(QStringLiteral("app-flatpak-com.google.Chrome-12345.scope")));
    systemd.send(unitNew(QStringLiteral("app-bugos\\x2dfiles-3f2a1b.scope")));
    systemd.send(reloading(false));
    systemd.send(unitNew(QStringLiteral("app-org.kde.dolphin@0b1c2d3e4f5a.service")));
    waitFor([&] { return seen.contains(QStringLiteral("org.kde.dolphin.desktop")); });
    check(seen == QStringList{QStringLiteral("org.kde.dolphin.desktop")},
          QStringLiteral("systemd reads its files again: apps that were open already do not count, one that starts after it does (%1)")
              .arg(seen.join(QLatin1Char(','))));

    std::printf("%s\n", failures == 0 ? "All good." : "Failures.");
    return failures == 0 ? 0 : 1;
}

#include "appstarts_test.moc"
