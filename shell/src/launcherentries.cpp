#include "launcherentries.h"

#include <QDBusMessage>
#include <QRegularExpression>

#include <cmath>

namespace
{
constexpr int MOST = 500;   // so many apps, not more: any program can send this
}

LauncherEntries::LauncherEntries(const QDBusConnection &bus, QObject *parent)
    : QObject(parent)
    , m_bus(bus)
{
    m_owners.setConnection(m_bus);
    m_owners.setWatchMode(QDBusServiceWatcher::WatchForUnregistration);
    connect(&m_owners, &QDBusServiceWatcher::serviceUnregistered, this, [this](const QString &owner) {
        m_owners.removeWatchedService(owner);
        if (m_entries.removeIf([&owner](const auto &entry) { return entry.value().owner == owner; }) > 0)
            Q_EMIT changed();
    });
}

void LauncherEntries::start()
{
    m_bus.connect(QString(), QString(), QStringLiteral("com.canonical.Unity.LauncherEntry"), QStringLiteral("Update"), this,
                  SLOT(update(QString, QVariantMap, QDBusMessage)));
}

QString LauncherEntries::desktopId(const QString &uri)
{
    static const QRegularExpression form(QStringLiteral("^application:/{0,3}([A-Za-z0-9_.-]{1,200}\\.desktop)$"));
    return form.match(uri).captured(1);
}

void LauncherEntries::update(const QString &uri, const QVariantMap &properties, const QDBusMessage &message)
{
    const QString id = desktopId(uri);
    if (id.isEmpty() || (!m_entries.contains(id) && m_entries.size() >= MOST))
        return;
    const QVariantMap before = entries();
    Entry &entry = m_entries[id];
    if (entry.owner != message.service()) {   // the app started again: what the last one said is over
        entry = {message.service(), {}};
        m_owners.addWatchedService(entry.owner);
    }
    for (auto it = properties.begin(); it != properties.end(); ++it) {
        if (it.key() == QLatin1String("count") || it.key() == QLatin1String("count-visible") || it.key() == QLatin1String("progress")
            || it.key() == QLatin1String("progress-visible") || it.key() == QLatin1String("urgent"))
            entry.properties.insert(it.key(), it.value());
    }
    if (entries() != before)
        Q_EMIT changed();
}

QVariantMap LauncherEntries::entries() const
{
    QVariantMap out;
    for (auto it = m_entries.begin(); it != m_entries.end(); ++it) {
        const QVariantMap &p = it.value().properties;
        const qint64 count = p.value(QStringLiteral("count-visible")).toBool() ? qMax(0LL, p.value(QStringLiteral("count")).toLongLong()) : 0;
        const double far = p.value(QStringLiteral("progress")).toDouble();
        // (Whole percents: a big download would paint the taskbar again for every packet.)
        const double progress = p.value(QStringLiteral("progress-visible")).toBool() && std::isfinite(far)
            ? std::round(qBound(0.0, far, 1.0) * 100) / 100 : -1;
        const bool urgent = p.value(QStringLiteral("urgent")).toBool();
        if (count > 0 || progress >= 0 || urgent)
            out.insert(it.key(), QVariantMap{{QStringLiteral("count"), count}, {QStringLiteral("progress"), progress},
                                             {QStringLiteral("urgent"), urgent}});
    }
    return out;
}
