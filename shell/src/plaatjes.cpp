#include "plaatjes.h"

#include <QBuffer>
#include <QFile>
#include <QFileInfo>
#include <QHash>
#include <QImageReader>
#include <QList>
#include <QMutex>

#include <cerrno>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace
{
// De opslag zelf. Met een slot: de QML vraagt pictogrammen meestal in de hoofddraad op, maar dat is niet gegarandeerd
// (een Image met asynchronous: true), en het kost bijna niets.
struct Opslag {
    QMutex slot;
    QHash<QString, QImage> beelden;
    QList<QString> volgorde;   // de oudste eerst: die gaat weg als er te veel zijn
    quint64 volgende = 1;
};

Opslag &opslag()
{
    static Opslag o;
    return o;
}
} // namespace

namespace Plaatjes
{

QString bewaar(const QImage &beeld)
{
    if (beeld.isNull())
        return QString();
    Opslag &o = opslag();
    QMutexLocker slot(&o.slot);
    const QString naam = QStringLiteral("melding:") + QString::number(o.volgende++);
    o.beelden.insert(naam, beeld);
    o.volgorde.append(naam);
    // Een melding die al uit het meldingencentrum is, heeft zijn beeld niet meer nodig. Gaat er toch eens een beeld
    // weg dat nog getoond wordt, dan toont het kaartje gewoon geen pictogram: niets loopt vast.
    while (o.volgorde.size() > MAX)
        o.beelden.remove(o.volgorde.takeFirst());
    return naam;
}

QImage haal(const QString &naam)
{
    Opslag &o = opslag();
    QMutexLocker slot(&o.slot);
    return o.beelden.value(naam);
}

bool isPlaatje(const QString &naam)
{
    return naam.startsWith(QLatin1String("melding:"));
}

QImage uitBytes(const QByteArray &bytes)
{
    if (bytes.isEmpty() || bytes.size() > MAX_BYTES)
        return QImage();
    QBuffer buffer;
    buffer.setData(bytes);
    if (!buffer.open(QIODevice::ReadOnly))
        return QImage();
    QImageReader lezer(&buffer);
    lezer.setAutoTransform(true);   // een foto van een telefoon: rechtop, zoals hij bedoeld is
    // Eerst de maat die het beeld zelf opgeeft: een kleine PNG kan zeggen dat hij 100000 x 100000 is, en dan kost
    // uitpakken gigabytes. Zoiets lezen we niet. Een groot beeld laten we meteen kleiner uitpakken (sneller, minder
    // geheugen); een SVG juist op de grootste maat, anders wordt hij wazig opgeblazen.
    const QSize maat = lezer.size();
    const bool svg = lezer.format().startsWith("svg");
    if (maat.isValid()) {
        if (maat.width() > 8192 || maat.height() > 8192)
            return QImage();
        if (svg || maat.width() > MAX_MAAT || maat.height() > MAX_MAAT)
            lezer.setScaledSize(maat.scaled(MAX_MAAT, MAX_MAAT, Qt::KeepAspectRatio));
    }
    QImage beeld = lezer.read();
    if (beeld.isNull())
        return QImage();
    if (beeld.width() > MAX_MAAT || beeld.height() > MAX_MAAT)
        beeld = beeld.scaled(MAX_MAAT, MAX_MAAT, Qt::KeepAspectRatio, Qt::SmoothTransformation);
    return beeld;
}

QByteArray uitBestand(int fd)
{
    if (fd < 0)
        return QByteArray();
    struct stat info {};
    // Alleen een gewoon bestand (het portaal stuurt een 'memfd', en dat telt als gewoon bestand) van een redelijke
    // grootte. Een pijp of een apparaat zou eindeloos kunnen blijven geven.
    if (fstat(fd, &info) != 0 || !S_ISREG(info.st_mode) || info.st_size <= 0 || info.st_size > MAX_BYTES)
        return QByteArray();
    QByteArray uit(qsizetype(info.st_size), Qt::Uninitialized);
    qint64 gelezen = 0;
    while (gelezen < info.st_size) {
        // pread en niet read: het bestand is met de afzender gedeeld, en die heeft het net beschreven. De 'plek' in
        // het bestand staat dan aan het eind; pread leest vanaf het begin zonder die plek te verzetten.
        const ssize_t n = pread(fd, uit.data() + gelezen, size_t(info.st_size - gelezen), off_t(gelezen));
        if (n < 0) {
            if (errno == EINTR)
                continue;
            return QByteArray();
        }
        if (n == 0)
            break;
        gelezen += n;
    }
    uit.truncate(qsizetype(gelezen));
    return uit;
}

QImage fromPath(const QString &path, const QSize &size)
{
    if (!path.startsWith(QLatin1Char('/')) || size.isEmpty())
        return QImage();
    // Look before opening: opening a pipe for reading waits for a writer (on the GUI thread the whole shell stops),
    // and opening a device can have side effects. stat follows symlinks, so a link to a pipe is caught as well.
    const QByteArray naam = QFile::encodeName(path);
    struct stat info {};
    if (stat(naam.constData(), &info) != 0 || !S_ISREG(info.st_mode) || info.st_size <= 0 || info.st_size > MAX_BYTES)
        return QImage();
    // O_NONBLOCK: if the path is swapped for a pipe after the check, open still returns at once, and uitBestand checks
    // the open file itself (fstat) before it reads.
    const int fd = ::open(naam.constData(), O_RDONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
    if (fd < 0)
        return QImage();
    QByteArray bytes = uitBestand(fd);
    ::close(fd);
    if (bytes.isEmpty())
        return QImage();
    QBuffer buffer(&bytes);
    if (!buffer.open(QIODevice::ReadOnly))
        return QImage();
    QImageReader lezer(&buffer);
    // As QIcon does: an SVG is drawn at the size asked for, a larger picture is scaled down, a smaller one is kept.
    const QSize maat = lezer.size();
    if (maat.isValid()) {
        if (maat.width() > 8192 || maat.height() > 8192)
            return QImage();
        if (lezer.format().startsWith("svg") || maat.width() > size.width() || maat.height() > size.height())
            lezer.setScaledSize(maat.scaled(size, Qt::KeepAspectRatio));
    }
    QImage beeld = lezer.read();
    if (!beeld.isNull() && (beeld.width() > size.width() || beeld.height() > size.height()))
        beeld = beeld.scaled(size, Qt::KeepAspectRatio, Qt::SmoothTransformation);
    return beeld;
}

QImage photo(const QString &path, const QSize &size)
{
    if (size.isEmpty() || !QFileInfo(path).isFile())   // a pipe or a device: reading it can wait forever
        return QImage();
    QImageReader reader(path);
    reader.setAutoTransform(true);   // a photo that a phone took on its side: upright, as Photos shows it
    const QSize whole = reader.size();
    if (whole.isValid()) {
        // The reader makes it smaller before it turns it.
        const bool onItsSide = reader.transformation() & QImageIOHandler::TransformationRotate90;
        const QSize filling = whole.scaled(onItsSide ? size.transposed() : size, Qt::KeepAspectRatioByExpanding);
        if (filling.width() < whole.width() || reader.format().startsWith("svg"))
            reader.setScaledSize(filling);
    }
    return reader.read();
}

} // namespace Plaatjes
