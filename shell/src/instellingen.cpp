#include "instellingen.h"
#include "kdebestand.h"
#include "plaatjes.h"

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QFileSystemWatcher>
#include <QHash>
#include <QImageReader>
#include <QRegularExpression>
#include <QSaveFile>
#include <QStandardPaths>

Instellingen::Instellingen(QObject *ouder)
    : QObject(ouder)
    , m_wachter(new QFileSystemWatcher(this))
{
    QDir().mkpath(map());
    m_wachter->addPath(map());
    // Een bestand dat verandert (schrijven op zijn plek) en een map waar een bestand bijkomt of vervangen wordt
    // (bewaar() en de meeste programma's schrijven een nieuw bestand en hernoemen het).
    connect(m_wachter, &QFileSystemWatcher::fileChanged, this, [this](const QString &pad) {
        Q_EMIT veranderd(QFileInfo(pad).fileName());
        kijkOpnieuw();
    });
    connect(m_wachter, &QFileSystemWatcher::directoryChanged, this, [this](const QString &) {
        const QStringList bekend = m_wachter->files();
        const QDir d(map());
        for (const QString &naam : d.entryList(QDir::Files)) {
            const QString pad = d.filePath(naam);
            if (!bekend.contains(pad))
                Q_EMIT veranderd(naam);
        }
        kijkOpnieuw();
    });
    kijkOpnieuw();
}

QString Instellingen::map() const
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QStringLiteral("/bugos");
}

QString Instellingen::bureaubladMap() const
{
    return QStandardPaths::writableLocation(QStandardPaths::DesktopLocation);
}

bool Instellingen::geldigeNaam(const QString &naam)
{
    static const QRegularExpression vorm(QStringLiteral("^[A-Za-z0-9_][A-Za-z0-9._-]{0,63}$"));
    return vorm.match(naam).hasMatch() && !naam.contains(QLatin1String(".."));
}

QString Instellingen::lees(const QString &naam) const
{
    if (!geldigeNaam(naam))
        return QString();
    QFile f(map() + QLatin1Char('/') + naam);
    if (!f.open(QIODevice::ReadOnly))
        return QString();
    return QString::fromUtf8(f.read(1024 * 1024));
}

bool Instellingen::bewaar(const QString &naam, const QString &tekst)
{
    if (!geldigeNaam(naam))
        return false;
    QDir().mkpath(map());
    QSaveFile f(map() + QLatin1Char('/') + naam);
    if (!f.open(QIODevice::WriteOnly))
        return false;
    f.write(tekst.toUtf8());
    return f.commit();
}

void Instellingen::kijkOpnieuw()
{
    // Alle bestanden in de map in de gaten houden (ook nieuwe); een vervangen bestand valt uit de lijst.
    const QDir d(map());
    QStringList paden;
    for (const QString &naam : d.entryList(QDir::Files))
        paden << d.filePath(naam);
    const QStringList al = m_wachter->files();
    for (const QString &p : paden) {
        if (!al.contains(p))
            m_wachter->addPath(p);
    }
}

QString Instellingen::eigenAchtergrondMap()
{
    // XDG_DATA_HOME/wallpapers/bugos-eigen, zoals bugos_config_scherm.eigen_achtergrond_map().
    return QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + QStringLiteral("/wallpapers/bugos-eigen");
}

bool Instellingen::achtergrondVanBuiten(const QString &pad, QString *fout)
{
    auto mis = [fout](const QString &waarom) {
        if (fout)
            *fout = waarom;
        return false;
    };
    const QFileInfo info(pad);
    if (!info.isFile() || !info.isReadable())
        return mis(QStringLiteral("Het bestand is er niet (of is niet te lezen)"));
    // Een achtergrond van meer dan 64 MB is geen foto meer (of een vergissing): niet kopiëren.
    if (info.size() <= 0 || info.size() > 64LL * 1024 * 1024)
        return mis(QStringLiteral("Het bestand is leeg of te groot"));
    // Alleen een beeld dat de schil ook echt kan tonen. De naam van het nieuwe bestand krijgt de echte soort, niet wat
    // de naam zegt (een .jpg die eigenlijk een PNG is, of helemaal geen beeld).
    QFile beeld(pad);
    const bool picture = beeld.open(QIODevice::ReadOnly) && Plaatjes::kindOf(beeld) != Plaatjes::Kind::Other;
    const QByteArray soort = picture ? QImageReader::imageFormat(&beeld).toLower() : QByteArray();
    static const QHash<QByteArray, QString> achtervoegsel{
        {"jpeg", QStringLiteral("jpg")}, {"jpg", QStringLiteral("jpg")}, {"png", QStringLiteral("png")},
        {"webp", QStringLiteral("webp")}, {"bmp", QStringLiteral("bmp")}, {"gif", QStringLiteral("gif")},
        {"tiff", QStringLiteral("tif")}, {"tif", QStringLiteral("tif")}, {"avif", QStringLiteral("avif")},
        {"heif", QStringLiteral("heic")}, {"heic", QStringLiteral("heic")}, {"jxl", QStringLiteral("jxl")},
        {"svg", QStringLiteral("svg")}};
    const QString achter = achtervoegsel.value(soort);
    if (achter.isEmpty())
        return mis(QStringLiteral("Dit is geen beeld dat BugOS als achtergrond kan tonen"));

    QString doel = info.absoluteFilePath();
    // BugOS' eigen achtergronden staan in /usr en blijven daar: niet kopiëren (zoals Instellingen).
    if (!doel.startsWith(QLatin1String("/usr/"))) {
        const QString map = eigenAchtergrondMap();
        QDir().mkpath(map);
        if (info.canonicalPath() != QFileInfo(map).canonicalFilePath()) {
            // Een veilige naam: alleen letters, cijfers, . _ en -, met de tijd erachter. Elke keer een nieuwe naam,
            // anders zag de schil bij een andere foto met dezelfde naam (IMG_0001.jpg) geen verandering (U343).
            QString stam = info.completeBaseName();
            stam.replace(QRegularExpression(QStringLiteral("[^A-Za-z0-9._-]")), QStringLiteral("_"));
            stam = stam.left(60);
            if (stam.isEmpty() || stam.startsWith(QLatin1Char('.')))
                stam = QStringLiteral("achtergrond") + stam;
            doel = QStringLiteral("%1/%2-%3.%4").arg(map, stam, QString::number(QDateTime::currentSecsSinceEpoch()), achter);
            QFile::remove(doel);   // (in dezelfde seconde nog een keer: de nieuwste wint)
            if (!QFile::copy(pad, doel))
                return mis(QStringLiteral("Kopiëren lukte niet (is de schijf vol?)"));
        }
    }
    if (!bewaar(QStringLiteral("achtergrond"), doel + QLatin1Char('\n')))
        return mis(QStringLiteral("De keuze bewaren lukte niet"));
    // Pas nu (het is gelukt) de oude eigen kopieën weg, zoals Instellingen: anders groeit die map bij elke foto.
    const QDir eigen(eigenAchtergrondMap());
    const QString nieuw = QFileInfo(doel).canonicalFilePath();
    for (const QFileInfo &oud : eigen.entryInfoList(QDir::Files)) {
        if (oud.canonicalFilePath() != nieuw)
            QFile::remove(oud.absoluteFilePath());
    }
    return true;
}

bool Instellingen::appBestaat(const QString &launcher) const
{
    QString id = launcher;
    if (id.startsWith(QLatin1String("applications:")))
        id = id.mid(13);
    if (!id.endsWith(QLatin1String(".desktop")))
        return true;   // something else (a file URL): let the task list decide
    id.chop(8);
    const QString file = KdeBestand::desktopFile(id);   // also a Windows program, in Wine's folders (B202)
    return !file.isEmpty() && KdeBestand::appUitBestand(file).gevonden;
}

QString Instellingen::desktopNaam(const QString &pad) const
{
    if (!pad.endsWith(QLatin1String(".desktop")))
        return QString();
    return KdeBestand::appUitBestand(pad).naam;
}

QString Instellingen::achtergrondBeeld(bool donker, bool zwart, bool own) const
{
    const QString standaard = qEnvironmentVariable("BUGOS_ACHTERGROND_PAKKET", QStringLiteral("/usr/share/wallpapers/bugos"));
    QString pad = lees(QStringLiteral("achtergrond")).section(QLatin1Char('\n'), 0, 0).trimmed();
    if (pad.startsWith(QLatin1String("file://")))
        pad = pad.mid(7);
    if (own || pad.isEmpty() || !QFileInfo::exists(pad))
        pad = standaard;
    const QFileInfo info(pad);
    // True black only for BugOS's own package (compared without symlinks: /home and /var/home are the same place).
    const QString standaardEcht = QFileInfo(standaard).canonicalFilePath();
    const bool zwartBeeld = donker && zwart && !standaardEcht.isEmpty();
    if (info.isFile()) {
        // "Dot (dark)" picked in Settings: the picture of the same size from the true-black set, when there is one.
        if (zwartBeeld && info.dir().dirName() == QLatin1String("images_dark")
            && QFileInfo(info.dir().absoluteFilePath(QStringLiteral("../.."))).canonicalFilePath() == standaardEcht) {
            const QFileInfo zwartBestand(standaardEcht + QStringLiteral("/contents/images_black/") + info.fileName());
            if (zwartBestand.isFile())
                return zwartBestand.absoluteFilePath();
        }
        return info.absoluteFilePath();
    }
    if (!info.isDir())
        return QString();
    QStringList mappen;
    if (zwartBeeld && info.canonicalFilePath() == standaardEcht)
        mappen << pad + QStringLiteral("/contents/images_black");
    if (donker)
        mappen << pad + QStringLiteral("/contents/images_dark");
    mappen << pad + QStringLiteral("/contents/images");
    for (const QString &m : std::as_const(mappen)) {
        const QFileInfoList beelden = QDir(m).entryInfoList(
            {QStringLiteral("*.jpg"), QStringLiteral("*.jpeg"), QStringLiteral("*.png"), QStringLiteral("*.webp")},
            QDir::Files, QDir::Size);
        if (!beelden.isEmpty())
            return beelden.first().absoluteFilePath();   // QDir::Size: de grootste eerst
    }
    return QString();
}
