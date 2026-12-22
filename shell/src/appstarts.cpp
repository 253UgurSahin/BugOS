#include "appstarts.h"

#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QRegularExpression>

static const QString systemdService = QStringLiteral("org.freedesktop.systemd1");
static const QString systemdPath = QStringLiteral("/org/freedesktop/systemd1");
static const QString systemdManager = QStringLiteral("org.freedesktop.systemd1.Manager");

AppStarts::AppStarts(const QDBusConnection &bus, QObject *parent)
    : QObject(parent)
    , m_bus(bus)
{
}

bool AppStarts::start()
{
    if (!m_bus.isConnected())
        return false;
    // Match on the well-known name: Qt follows its owner, so a restarted user manager is followed too.
    const bool connected = m_bus.connect(systemdService, systemdPath, systemdManager, QStringLiteral("UnitNew"), this,
                                         SLOT(unitNew(QString)));
    m_bus.connect(systemdService, systemdPath, systemdManager, QStringLiteral("Reloading"), this, SLOT(reloading(bool)));
    // systemd only sends UnitNew to clients that subscribed. Asynchronous: the shell does not wait for systemd.
    m_bus.asyncCall(QDBusMessage::createMethodCall(systemdService, systemdPath, systemdManager,
                                                   QStringLiteral("Subscribe")));
    return connected;
}

// systemd's unit name escaping ("\x2d" for '-', "\x5c" for '\'), back to the plain text.
static QString unescape(const QString &text)
{
    QByteArray out;
    const QByteArray in = text.toUtf8();
    for (int i = 0; i < in.size(); ++i) {
        if (in[i] == '\\' && i + 3 < in.size() && in[i + 1] == 'x') {
            bool ok = false;
            const int value = in.mid(i + 2, 2).toInt(&ok, 16);
            if (ok) {
                out.append(char(value));
                i += 3;
                continue;
            }
        }
        out.append(in[i]);
    }
    return QString::fromUtf8(out);
}

QString AppStarts::desktopIdFromUnit(const QString &unit)
{
    if (!unit.startsWith(QLatin1String("app-")))
        return QString();
    QString body = unit.mid(4);
    if (body.endsWith(QLatin1String(".service"))) {
        body.chop(8);
        const int at = body.indexOf(QLatin1Char('@'));
        if (at >= 0) {
            // Started at sign-in (systemd-xdg-autostart-generator): not an app you opened.
            if (body.mid(at + 1) == QLatin1String("autostart"))
                return QString();
            body = body.left(at);
        }
    } else if (body.endsWith(QLatin1String(".scope"))) {
        body.chop(6);
        // A scope always ends in "-<random>" (a pid, a counter or a UUID).
        const int dash = body.lastIndexOf(QLatin1Char('-'));
        if (dash <= 0)
            return QString();
        body = body.left(dash);
    } else {
        return QString();
    }
    // "[<launcher>-]<desktop id>": a launcher escapes the '-' in the id, so the first plain '-' ends the launcher.
    // Flatpak writes the app id as it is ("app-flatpak-org.example.My-App-1234.scope"): the rest is the id.
    const int dash = body.indexOf(QLatin1Char('-'));
    QString id = unescape(dash >= 0 ? body.mid(dash + 1) : body);
    static const QRegularExpression desktopId(QStringLiteral("^[A-Za-z0-9_][A-Za-z0-9_.+-]*$"));
    if (id.isEmpty() || !desktopId.match(id).hasMatch())
        return QString();
    if (id.endsWith(QLatin1String(".desktop")))
        id.chop(8);
    return id + QStringLiteral(".desktop");
}

void AppStarts::reloading(bool active)
{
    m_reload.setRemainingTime(active ? 10000 : 0);   // (a user manager that restarts halfway never says that it is ready)
}

void AppStarts::unitNew(const QString &unit)
{
    if (!m_reload.hasExpired())
        return;
    const QString id = desktopIdFromUnit(unit);
    if (!id.isEmpty())
        Q_EMIT started(id);
}
