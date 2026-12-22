#include "kdeglobaal.h"
#include "kdebestand.h"

#include <QFileInfo>
#include <QFileSystemWatcher>
#include <QStandardPaths>

namespace
{
QString eigenBestand()
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QStringLiteral("/kdeglobals");
}
}

KdeGlobaal::KdeGlobaal(QObject *ouder)
    : QObject(ouder)
    , m_wachter(new QFileSystemWatcher(this))
{
    // KConfig writes a new file and renames it over the old one: watch the folder for that, and the file itself for
    // a write in place. Re-adding the file after each change keeps it watched (a renamed-over file drops out).
    const QString map = QFileInfo(eigenBestand()).absolutePath();
    m_wachter->addPath(map);
    connect(m_wachter, &QFileSystemWatcher::directoryChanged, this, [this]() { lees(); });
    connect(m_wachter, &QFileSystemWatcher::fileChanged, this, [this]() { lees(); });
    lees();
}

void KdeGlobaal::lees()
{
    const QString bestand = eigenBestand();
    if (QFileInfo::exists(bestand) && !m_wachter->files().contains(bestand))
        m_wachter->addPath(bestand);
    const auto lagen = KdeBestand::lagen(QStringLiteral("kdeglobals"));
    const bool enkel = KdeBestand::waarde(lagen, QStringLiteral("KDE"), QStringLiteral("SingleClick"),
                                          QStringLiteral("false")).trimmed().toLower() == QLatin1String("true");
    bool goed = false;
    double factor = KdeBestand::waarde(lagen, QStringLiteral("KDE"), QStringLiteral("AnimationDurationFactor"),
                                       QStringLiteral("1")).trimmed().toDouble(&goed);
    if (!goed || factor < 0)
        factor = 1.0;
    factor = qMin(factor, 4.0);
    // "Inter,12,-1,5,400,...": the family, then the size in points (-1 when it is in pixels).
    const double points = qMax(0.0, KdeBestand::waarde(lagen, QStringLiteral("General"), QStringLiteral("font"))
                                        .section(QLatin1Char(','), 1, 1).trimmed().toDouble());
    if (enkel == m_enkeleKlik && qFuzzyCompare(factor + 1, m_animatieFactor + 1) && qFuzzyCompare(points + 1, m_fontPoints + 1))
        return;
    m_enkeleKlik = enkel;
    m_animatieFactor = factor;
    m_fontPoints = points;
    Q_EMIT veranderd();
}
