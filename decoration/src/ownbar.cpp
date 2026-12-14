#include "ownbar.h"

#include <QFile>

namespace BugOS
{

QString OwnBarList::path()
{
    const QString env = qEnvironmentVariable("BUGOS_OWN_TITLE_BAR_LIST");
    return env.isEmpty() ? QStringLiteral("/usr/share/bugos/own-title-bar") : env;
}

QSet<QString> OwnBarList::parse(const QByteArray &text)
{
    QSet<QString> ids;
    const QList<QByteArray> lines = text.split('\n');
    for (QByteArray line : lines) {
        const int hash = line.indexOf('#');
        if (hash >= 0) {
            line.truncate(hash);
        }
        QString id = QString::fromUtf8(line.trimmed());
        if (id.endsWith(QLatin1String(".desktop"))) {
            id.chop(8);
        }
        if (!id.isEmpty() && !id.contains(QLatin1Char(' '))) {
            ids.insert(id);
        }
    }
    return ids;
}

QString OwnBarList::appId(const QString &windowClass)
{
    const QString trimmed = windowClass.trimmed();
    const qsizetype space = trimmed.lastIndexOf(QLatin1Char(' '));
    return space < 0 ? trimmed : trimmed.mid(space + 1);
}

void OwnBarList::reload()
{
    m_loaded = true;
    QFile file(path());
    // A missing or unreadable list means: every window gets KWin's bar (the safe default).
    if (!file.open(QIODevice::ReadOnly)) {
        m_ids.clear();
        return;
    }
    m_ids = parse(file.read(64 * 1024));
}

void OwnBarList::setIds(const QSet<QString> &ids)
{
    m_ids = ids;
    m_loaded = true;
}

bool OwnBarList::ownsBar(const QString &windowClass, bool modal) const
{
    if (modal || m_ids.isEmpty()) {
        return false;
    }
    const QString id = appId(windowClass);
    return !id.isEmpty() && m_ids.contains(id);
}

bool OwnBarList::isBugOSApp(const QString &windowClass)
{
    return appId(windowClass).startsWith(QLatin1String("bugos-"));
}

OwnBarList &OwnBarList::shared()
{
    static OwnBarList list;
    if (!list.m_loaded) {
        list.reload();
    }
    return list;
}

} // namespace BugOS
