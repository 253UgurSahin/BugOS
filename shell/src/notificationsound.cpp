#include "notificationsound.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QProcessEnvironment>
#include <QRegularExpression>
#include <QTimer>

namespace
{
constexpr int RETRY_MS = 2000;
constexpr int MAX_TRIES = 60;    // two minutes: longer than a slow login
constexpr int ANSWER_MS = 5000;

// There while it was the shell that muted them. On disk, as WirePlumber's own memory.
QString noteFile()
{
    const QString state = qEnvironmentVariable("XDG_STATE_HOME");
    return (state.isEmpty() ? QDir::homePath() + QStringLiteral("/.local/state") : state)
        + QStringLiteral("/bugos/notification-sounds-muted");
}

bool writeNote()
{
    QFile note(noteFile());
    return QDir().mkpath(QFileInfo(note).absolutePath()) && note.open(QIODevice::WriteOnly);
}
} // namespace

NotificationSound::NotificationSound(QObject *parent)
    : QObject(parent)
    , m_retry(new QTimer(this))
{
    m_retry->setSingleShot(true);
    m_retry->setInterval(RETRY_MS);
    connect(m_retry, &QTimer::timeout, this, &NotificationSound::next);
}

void NotificationSound::setQuiet(bool quiet)
{
    if (m_known && quiet == m_quiet)
        return;
    m_known = true;
    m_quiet = quiet;
    m_settled = false;
    m_tries = 0;
    m_retry->stop();
    next();
}

void NotificationSound::next()
{
    if (!m_busy && (m_quiet ? !m_settled : QFile::exists(noteFile())))
        mute(m_quiet);
}

void NotificationSound::mute(bool on)
{
    metadata({}, [this, on](const QString &now) {
        if (!now.contains(QLatin1String("\"route-settings\"")))
            return later();
        if (on != m_quiet)
            return next();
        // The volume is in there too: only the mute changes. Never set yet: nothing at all.
        static const QRegularExpression stored(QStringLiteral("value:'(\\{.*\\})' type:"));
        QJsonObject rule = QJsonDocument::fromJson(stored.match(now).captured(1).toUtf8()).object();
        if (on && rule.value(QLatin1String("mute")).toBool()) {
            m_settled = true;
            return;
        }
        if (on && !writeNote()) {
            qWarning("notifications: the sounds stay on, no note can be kept in %s", qPrintable(noteFile()));
            m_settled = true;
            return;
        }
        rule.insert(QStringLiteral("mute"), on);
        metadata({QString::fromUtf8(QJsonDocument(rule).toJson(QJsonDocument::Compact)), QStringLiteral("Spa:String:JSON")},
                 [this, on](const QString &answer) {
            if (!answer.contains(QLatin1String("set property:")))
                return later();   // the note stays: it may have worked after all
            qInfo("notifications: sounds %s", on ? "muted" : "on again");
            if (!on)
                QFile::remove(noteFile());
            m_settled = on && m_quiet;
            next();
        });
    });
}

void NotificationSound::later()
{
    if (++m_tries < MAX_TRIES)
        m_retry->start();
    else
        qWarning("notifications: WirePlumber does not answer, their sounds stay as they are");
}

void NotificationSound::metadata(const QStringList &value, const std::function<void(const QString &)> &done)
{
    m_busy = true;
    auto *process = new QProcess(this);
    auto finish = [this, process, done](const QString &output) {
        process->disconnect(this);
        process->deleteLater();
        m_busy = false;
        done(output);
    };
    connect(process, &QProcess::finished, this, [process, finish]() {
        finish(QString::fromUtf8(process->readAllStandardOutput()));
    });
    connect(process, &QProcess::errorOccurred, this, [finish](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart)
            finish(QString());
    });
    QTimer::singleShot(ANSWER_MS, process, &QProcess::kill);
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(QStringLiteral("LC_ALL"), QStringLiteral("C.UTF-8"));
    process->setProcessEnvironment(env);
    process->start(QStringLiteral("pw-metadata"),
                   QStringList{QStringLiteral("-n"), QStringLiteral("route-settings"), QStringLiteral("0"),
                               QStringLiteral("restore.stream.Output/Audio.media.role:Notification")} + value);
}
