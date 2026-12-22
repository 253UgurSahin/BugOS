#include "opdracht.h"

#include "activation.h"

#include <QProcess>
#include <QProcessEnvironment>

Opdracht::Opdracht(QObject *ouder)
    : QObject(ouder)
{
}

void Opdracht::voerUit(const QStringList &argv, const QString &sleutel)
{
    if (argv.isEmpty()) {
        Q_EMIT klaar(sleutel, 127, QString());
        return;
    }
    auto *proces = new QProcess(this);
    proces->setProcessChannelMode(QProcess::SeparateChannels);
    connect(proces, &QProcess::finished, this, [this, proces, sleutel](int code, QProcess::ExitStatus status) {
        const QString uit = QString::fromUtf8(proces->readAllStandardOutput());
        Q_EMIT klaar(sleutel, status == QProcess::NormalExit ? code : 128, uit);
        proces->deleteLater();
    });
    connect(proces, &QProcess::errorOccurred, this, [this, proces, sleutel](QProcess::ProcessError fout) {
        if (fout == QProcess::FailedToStart) {
            Q_EMIT klaar(sleutel, 127, QString());
            proces->deleteLater();
        }
    });
    proces->start(argv.first(), argv.mid(1));
}

bool Opdracht::start(const QStringList &argv)
{
    if (argv.isEmpty())
        return false;
    return QProcess::startDetached(argv.first(), argv.mid(1));
}

void Opdracht::open(const QStringList &argv, const QString &appId)
{
    if (argv.isEmpty())
        return;
    Activation::withToken(appId, [argv](const QString &token) { startWith(argv, token); });
}

bool Opdracht::startWith(const QStringList &argv, const QString &token)
{
    if (argv.isEmpty())
        return false;
    QProcess program;
    program.setProgram(argv.first());
    program.setArguments(argv.mid(1));
    if (!token.isEmpty()) {
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert(QStringLiteral("XDG_ACTIVATION_TOKEN"), token);
        program.setProcessEnvironment(env);
    }
    return program.startDetached();
}
