#include "plaatjes.h"
#include "drives.h"
#include "picturereader.h"

#include <QBuffer>
#include <QCache>
#include <QFile>
#include <QGuiApplication>
#include <QHash>
#include <QImageReader>
#include <QList>
#include <QMutex>
#include <QPalette>
#include <QSet>

#include <cerrno>
#include <fcntl.h>
#include <optional>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <utility>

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

// How many times a JPEG goes over the whole picture (its scans). A photo that becomes sharper while it loads does that about ten times,
// but a file of 1 MB can do it 100,000 times.
static int scans(QIODevice &file)
{
    char block[64 * 1024];
    qint64 have = 0, at = 0;
    const auto next = [&]() -> int {
        if (at == have) {
            at = 0;
            have = file.read(block, sizeof block);
            if (have <= 0) {
                have = 0;
                return -1;
            }
        }
        return uchar(block[at++]);
    };
    // From marker (FF and a number) to marker, until the end of the picture. What comes after that is no part of it: a phone puts a
    // video there. Neither is what is inside a segment: the Exif of a photo has a small JPEG in it.
    int found = 0;
    for (int byte = next(); byte >= 0; byte = next()) {
        if (byte != 0xFF)
            continue;
        while (byte == 0xFF)
            byte = next();
        if (byte < 0 || byte == 0xD9)
            break;
        if (byte < 0xC0 || (byte >= 0xD0 && byte <= 0xD8))
            continue;   // no segment: an FF in the pixels, something that means nothing, a restart, or the start of the picture
        found += byte == 0xDA;
        const int high = next();
        for (int left = high * 256 + next() - 2; left > 0 && next() >= 0; --left)
            ;
    }
    return found;
}

// How many packed texts a PNG has (an icon file can have a PNG in it). Each can unpack to 8 MB, and Qt needs three times that: a file of
// 1 MB can want 3 GB. A real one has a few.
static int texts(QIODevice &file)
{
    int found = 0;
    QByteArray block;
    while (true) {
        const QByteArray more = file.read(64 * 1024);
        if (more.isEmpty())
            return found;
        block = block.right(3) + more;   // a name can begin in the one before
        found += block.count("zTXt") + block.count("iTXt");
    }
}

Kind kindOf(QIODevice &file)
{
    // The image has readers for some fifty kinds. Not on these lists: PDF, EPS (that starts Ghostscript, which has no limit), MNG (loops in
    // loops), KRA and ORA (a file of 1.5 MB that needs 1.5 GB), and what nobody uses for an icon or a photo. bugos_pictures.py has the
    // same list (tools/test_edges.py compares them).
    static const QSet<QByteArray> photos{"avci", "avif", "avifs", "bmp", "cur", "gif", "heic", "heif", "hej2", "ico", "jpeg", "jpg", "jxl", "pbm", "pgm",
                                         "png", "ppm", "tga", "tif", "tiff", "webp", "xbm", "xpm"};
    static const QSet<QByteArray> heavy{"svg", "svgz", "avci", "avif", "avifs", "heic", "heif", "hej2", "jxl", "tif", "tiff"};
    const qint64 start = file.pos();
    const QByteArray kind = QImageReader::imageFormat(&file).toLower();
    if (heavy.contains(kind))
        return Kind::Heavy;
    if (!photos.contains(kind))
        return Kind::Other;
    const bool endless = (kind == "jpeg" || kind == "jpg") && scans(file) > 100;
    const bool large = (kind == "png" || kind == "ico" || kind == "cur") && texts(file) > 4;
    file.seek(start);
    return endless ? Kind::Other : large ? Kind::Heavy : Kind::Photo;
}

static QImage atMost(const QSize &size, const QImage &picture)
{
    if (picture.width() <= size.width() && picture.height() <= size.height())
        return picture;
    return picture.scaled(size, Qt::KeepAspectRatio, Qt::SmoothTransformation);
}

QImage read(QIODevice &file, const QSize &size, Fit fit)
{
    file.seek(0);
    QImageReader reader(&file);
    reader.setAutoTransform(true);   // a photo that a phone took on its side: upright, as Photos shows it
    const bool drawing = reader.format().startsWith("svg");   // (or svgz) that is sharp at every size
    // First the size that it says it has: a small PNG can say that it is 100000 x 100000, and unpacking that costs gigabytes. A large
    // picture becomes smaller while it is unpacked (faster, less memory), before it is turned.
    const QSize whole = reader.size();
    if (fit == Fit::Icon ? whole.width() > 8192 || whole.height() > 8192 : qint64(whole.width()) * whole.height() > MAX_PIXELS)
        return QImage();
    if (whole.isValid()) {
        const bool onItsSide = reader.transformation() & QImageIOHandler::TransformationRotate90;
        const QSize fitting = whole.scaled(onItsSide ? size.transposed() : size, fit == Fit::Icon ? Qt::KeepAspectRatio : Qt::KeepAspectRatioByExpanding);
        if (drawing || fitting.width() < whole.width())
            reader.setScaledSize(fitting);
    }
    const QImage picture = reader.read();
    return fit == Fit::Icon ? atMost(size, picture) : picture;
}

// An icon from bytes that somebody gave us. The desktop waits for it, so here only what is a few ms of work.
static QImage icon(const QByteArray &bytes, const QSize &size)
{
    QBuffer file;
    file.setData(bytes);
    const Kind kind = file.open(QIODevice::ReadOnly) ? kindOf(file) : Kind::Other;
    if (kind == Kind::Other)
        return QImage();
    if (kind == Kind::Photo) {
        const QSize whole = QImageReader(&file).size();
        if (whole.isValid() && qint64(whole.width()) * whole.height() <= 2048 * 2048)
            return read(file, size, Fit::Icon);
    }
    return PictureReader::icon(bytes, size);
}

QImage uitBytes(const QByteArray &bytes)
{
    return bytes.size() > MAX_BYTES ? QImage() : icon(bytes, QSize(MAX_MAAT, MAX_MAAT));   // the largest size, or an SVG would be blurry
}

QImage fromPixels(const Pixels &p)
{
    const qint64 row = qint64(p.width) * p.channels;
    // After the last row there may be nothing: GdkPixbuf leaves out the room that it has after every other row.
    if (p.width < 1 || p.height < 1 || p.width > MAX_SIDE || p.height > MAX_SIDE || p.bits != 8 || (p.channels != 3 && p.channels != 4)
        || p.stride < row || p.bytes.size() < qint64(p.stride) * (p.height - 1) + row)
        return QImage();
    const bool alpha = p.alpha && p.channels == 4;
    QImage picture(p.width, p.height, alpha ? QImage::Format_ARGB32 : QImage::Format_RGB32);
    if (picture.isNull())
        return picture;
    for (int y = 0; y < p.height; ++y) {
        const auto *from = reinterpret_cast<const uchar *>(p.bytes.constData()) + qint64(p.stride) * y;
        auto *to = reinterpret_cast<QRgb *>(picture.scanLine(y));
        for (int x = 0; x < p.width; ++x, from += p.channels)
            to[x] = qRgba(from[0], from[1], from[2], alpha ? from[3] : 0xFF);
    }
    return atMost(QSize(MAX_MAAT, MAX_MAAT), picture);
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

// Opens a regular file of at most 'most' bytes. Anything else: -1.
static int openHere(const QByteArray &naam, qint64 most)
{
    // Look before opening: opening a pipe for reading waits for a writer (on the GUI thread the whole shell stops),
    // and opening a device can have side effects. stat follows symlinks, so a link to a pipe is caught as well.
    const auto fits = [most](const struct stat &info) { return S_ISREG(info.st_mode) && info.st_size > 0 && info.st_size <= most; };
    struct stat info {};
    if (stat(naam.constData(), &info) != 0 || !fits(info))
        return -1;
    // O_NONBLOCK: if the path is swapped for a pipe after the check, open still returns at once. So check the open file too.
    const int fd = ::open(naam.constData(), O_RDONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
    if (fd >= 0 && (fstat(fd, &info) != 0 || !fits(info))) {
        ::close(fd);
        return -1;
    }
    return fd;
}

// An open file that closes itself: a drive can answer when nobody waits for it any longer.
class Open
{
public:
    explicit Open(int fd = -1)
        : m_fd(fd)
    {
    }
    Open(Open &&other) noexcept
        : m_fd(other.take())
    {
    }
    Open &operator=(Open &&other) noexcept
    {
        std::swap(m_fd, other.m_fd);
        return *this;
    }
    ~Open()
    {
        if (m_fd >= 0)
            ::close(m_fd);
    }
    int take() { return std::exchange(m_fd, -1); }
    int fd() const { return m_fd; }

private:
    int m_fd;
};

// All of it as a file in memory.
static Open copyOf(const Open &file, qint64 most)
{
    Open copy(file.fd() < 0 ? -1 : ::memfd_create("picture", MFD_CLOEXEC));
    QByteArray block(256 * 1024, Qt::Uninitialized);
    for (qint64 left = most; copy.fd() >= 0 && left > 0;) {
        const ssize_t size = ::read(file.fd(), block.data(), size_t(qMin<qint64>(left, block.size())));
        if (size == 0)
            break;
        if (size > 0 && ::write(copy.fd(), block.constData(), size_t(size)) == size)
            left -= size;
        else if (size > 0 || errno != EINTR)
            return Open();
    }
    if (copy.fd() >= 0)
        ::lseek(copy.fd(), 0, SEEK_SET);
    return copy;
}

// The same, for a path that somebody else chose. It can be on a drive that does not answer, and whoever reads there waits too: from such a
// drive it comes as a copy in memory. -1 as well when that is not there after 'patience' ms.
static int openFile(const QString &path, qint64 most, int patience)
{
    const bool far = !Drives::follow(path).drive.isEmpty();
    std::optional<Open> file = Drives::ask(path, [name = QFile::encodeName(path), most, far] {
        Open here(openHere(name, most));
        return far ? copyOf(here, most) : std::move(here);
    }, patience);
    return file ? file->take() : -1;
}

// The icons of KDE and its apps say which parts have a colour of the theme, in a style sheet with this name. KDE's own icon loader puts the
// colours in it that are in use now, or a black icon would stay black on a dark taskbar. The last one counts, so this goes at the end of it.
static QByteArray inColours(QByteArray svg, const QByteArray &colours)
{
    const qsizetype name = svg.indexOf("\"current-color-scheme\""), start = name < 0 ? -1 : svg.lastIndexOf('<', name);
    const qsizetype text = start < 0 ? -1 : svg.indexOf('>', name), end = text < 0 ? -1 : svg.indexOf("</style", text);
    return end < 0 || svg.at(text - 1) == '/' || svg.mid(start, 6) != "<style" ? svg : svg.insert(end, colours);
}

static QByteArray coloursNow()
{
    const QPalette palette = QGuiApplication::palette();
    QByteArray sheet;
    for (const auto &[part, role] : {std::pair("Text", QPalette::WindowText), std::pair("Background", QPalette::Window), std::pair("Highlight", QPalette::Highlight),
                                     std::pair("HighlightedText", QPalette::HighlightedText), std::pair("Accent", QPalette::Highlight)})
        sheet += QByteArray(".ColorScheme-") + part + "{color:" + palette.color(role).name().toLatin1() + "}";
    return sheet;
}

QImage fromPath(const QString &path, const QSize &size)
{
    if (!path.startsWith(QLatin1Char('/')) || size.isEmpty())
        return QImage();
    const int fd = openFile(path, MAX_BYTES, Drives::PATIENCE);
    if (fd < 0)
        return QImage();
    // Start shows a hundred icons each time that it opens, and a button on the taskbar draws its own again with every window that opens:
    // the same file is not read again. (Flatpak gives all its files the same date, but the kernel also knows when it wrote them.)
    static QCache<QByteArray, QImage> known(32 * 1024);   // kB: a thousand icons of 48 pixels at 200 %
    const QByteArray colours = coloursNow();
    struct stat info {};
    fstat(fd, &info);
    const qint64 facts[]{qint64(info.st_dev), qint64(info.st_ino), info.st_size, info.st_ctim.tv_sec, info.st_ctim.tv_nsec, size.width(), size.height()};
    const QByteArray key = QByteArray(reinterpret_cast<const char *>(facts), sizeof facts) + colours;
    const QImage *const before = known.object(key);
    const QImage picture = before ? *before : icon(inColours(uitBestand(fd), colours), size);
    ::close(fd);
    if (!before && !picture.isNull())
        known.insert(key, new QImage(picture), picture.sizeInBytes() / 1024 + 1);
    return picture;
}

bool isHarmless(const QString &path)
{
    const std::optional<mode_t> kind = Drives::ask(path, [name = QFile::encodeName(path)] {
        struct stat info {};
        return ::stat(name.constData(), &info) == 0 ? mode_t(info.st_mode & S_IFMT) : mode_t(0);
    });
    if (kind != mode_t(S_IFREG))
        return kind == mode_t(0) || kind == mode_t(S_IFDIR);
    QFile file(path);
    const int fd = openFile(path, MAX_PHOTO, Drives::PATIENCE);
    if (fd < 0 || !file.open(fd, QIODevice::ReadOnly, QFileDevice::AutoCloseHandle))
        return ::access(QFile::encodeName(path).constData(), R_OK) != 0;   // one that nobody can open is no work
    // Qt takes a file for a drawing because of its name; any other one that it does not know it leaves alone.
    const bool unknown = QImageReader::imageFormat(&file).isEmpty() && !path.contains(QLatin1String(".svg"), Qt::CaseInsensitive);
    return unknown || kindOf(file) == Kind::Photo || !fromPath(path, QSize(48, 48)).isNull();
}

QImage photo(const QString &path, const QSize &size, int patience)
{
    QFile file(path);
    const int fd = size.isEmpty() ? -1 : openFile(path, MAX_PHOTO, patience);
    if (fd < 0 || !file.open(fd, QIODevice::ReadOnly, QFileDevice::AutoCloseHandle))
        return QImage();
    const Kind kind = kindOf(file);
    return kind == Kind::Photo ? read(file, size, Fit::Photo) : kind == Kind::Heavy ? PictureReader::photo(fd, size) : QImage();
}

} // namespace Plaatjes
