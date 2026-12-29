// Test of LauncherEntries: the number and the progress that apps give their button on the taskbar. Needs a session bus
// (dbus-run-session).
#include "../src/launcherentries.h"

#include <QCoreApplication>
#include <QDBusMessage>
#include <QElapsedTimer>

#include <cstdio>
#include <functional>

static int failed = 0;
static void check(bool good, const char *what)
{
    std::printf("%s  %s\n", good ? "OK  " : "FAIL", what);
    failed += good ? 0 : 1;
}
static bool until(const std::function<bool()> &ready)
{
    QElapsedTimer clock;
    clock.start();
    while (!ready() && clock.elapsed() < 3000)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 10);
    return ready();
}
static void say(QDBusConnection &app, const QString &uri, const QVariantMap &properties)
{
    QDBusMessage signal = QDBusMessage::createSignal(QStringLiteral("/com/canonical/unity/launcherentry/1"),
                                                     QStringLiteral("com.canonical.Unity.LauncherEntry"), QStringLiteral("Update"));
    signal << uri << properties;
    app.send(signal);
}

int main(int argc, char *argv[])
{
    QCoreApplication qt(argc, argv);
    check(LauncherEntries::desktopId("application://org.mozilla.Thunderbird.desktop") == "org.mozilla.Thunderbird.desktop"
              && LauncherEntries::desktopId("application:///x.desktop") == "x.desktop"
              && LauncherEntries::desktopId("application://../../x.desktop").isEmpty() && LauncherEntries::desktopId("x").isEmpty(),
          "the desktop id in the address, and nothing else");
    LauncherEntries entries(QDBusConnection::sessionBus());
    entries.start();
    QDBusConnection mail = QDBusConnection::connectToBus(QDBusConnection::SessionBus, "mail");
    const auto of = [&](const char *id) { return entries.entries().value(QString::fromLatin1(id)).toMap(); };
    say(mail, "application://mail.desktop", {{"count", 3LL}, {"count-visible", true}});
    check(until([&]() { return of("mail.desktop").value("count").toInt() == 3; }), "three unread messages");
    check(of("mail.desktop").value("progress").toDouble() == -1, "... and no progress");
    say(mail, "application://mail.desktop", {{"progress", 0.456}, {"progress-visible", true}});
    check(until([&]() { return of("mail.desktop").value("progress").toDouble() == 0.46; }) && of("mail.desktop").value("count").toInt() == 3,
          "only the progress changes: the number stays");
    say(mail, "application://mail.desktop", {{"count-visible", false}, {"progress", 7.0}});
    check(until([&]() { return of("mail.desktop").value("progress").toDouble() == 1; }) && of("mail.desktop").value("count").toInt() == 0,
          "no number any more, and a progress outside 0 to 1 is cut off");
    say(mail, "application://mail.desktop", {{"progress-visible", false}});
    check(until([&]() { return entries.entries().isEmpty(); }), "nothing to show: no entry");
    say(mail, "application://mail.desktop", {{"count", 9LL}, {"count-visible", true}});
    until([&]() { return !entries.entries().isEmpty(); });
    mail = QDBusConnection(QString());
    QDBusConnection::disconnectFromBus("mail");
    check(until([&]() { return entries.entries().isEmpty(); }), "the app stops: its number goes");
    std::printf("%d failed\n", failed);
    return failed ? 1 : 0;
}
