// LauncherEntries: what an app says about its own button on the taskbar: how many unread messages there are, and how far a
// download or a copy is.
//
// Apps send it as a signal on the session bus, com.canonical.Unity.LauncherEntry.Update(uri, properties): Thunderbird,
// Telegram, Discord and Slack a number, Firefox, Chrome and KDE's apps how far a download is. uri is
// "application://<desktop id>". It holds until the app changes it or leaves the bus.
#pragma once

#include <QDBusConnection>
#include <QDBusServiceWatcher>
#include <QObject>
#include <QVariantMap>

class QDBusMessage;

class LauncherEntries : public QObject
{
    Q_OBJECT
    // desktop id (with ".desktop") -> { count: a number, or 0; progress: 0 to 1, or -1; urgent: it asks for attention }
    Q_PROPERTY(QVariantMap entries READ entries NOTIFY changed)
public:
    explicit LauncherEntries(const QDBusConnection &bus, QObject *parent = nullptr);
    void start();
    QVariantMap entries() const;

    // "application://org.x.y.desktop" -> "org.x.y.desktop"; empty when it is not a desktop id.
    static QString desktopId(const QString &uri);

Q_SIGNALS:
    void changed();

private Q_SLOTS:
    void update(const QString &uri, const QVariantMap &properties, const QDBusMessage &message);

private:
    struct Entry {
        QString owner;             // who said it: gone from the bus, then this goes too
        QVariantMap properties;    // an app sends only what changed
    };
    QDBusConnection m_bus;
    QDBusServiceWatcher m_owners;
    QHash<QString, Entry> m_entries;
};
