#include "picturereader.h"
#include "plaatjes.h"

#include <QBuffer>
#include <QCryptographicHash>
#include <QElapsedTimer>
#include <QFile>
#include <QGuiApplication>
#include <QImageReader>
#include <QProcess>
#include <QSet>
#include <QTimer>
#include <QXmlStreamReader>

#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/resource.h>
#include <sys/time.h>
#include <unistd.h>

namespace
{
constexpr char ICONS[] = "--read-icons", PHOTO[] = "--read-photo";

struct Most {
    timeval work;    // of the processor, all threads together
    rlim_t memory;
    int wait;        // ms on the clock, for a process that does not work but waits
};
// The SVG icons of the image need 0.5 ms (half of them) to 45 ms. A photo of 12 megapixels needs 0.3 to 0.8 seconds, and Qt reads at most
// 64 megapixels. That leaves enough for a computer that is a lot slower.
constexpr Most FOR_ICON{{0, 500 * 1000}, 512 * 1024 * 1024, 3000}, FOR_PHOTO{{10, 0}, 1024 * 1024 * 1024, 20 * 1000};
constexpr int IDLE = 30 * 1000;   // ms
constexpr int QUICK = 100;        // ms of work, that an ordinary icon never needs
constexpr int PATIENCE = 2000;    // ms

struct Question {
    qint32 width, height, bytes;   // and then the file
};
struct Answer {
    qint32 width, height, alpha;   // and then the pixels, 4 bytes each; nothing read: 0 x 0
    qint32 work;                   // ms
};

class Process : public QProcess
{
public:
    Process(const QStringList &arguments, QObject *parent)
        : QProcess(parent)
    {
        setProgram(QCoreApplication::applicationFilePath());
        setArguments(arguments);
        setStandardErrorFile(QProcess::nullDevice());   // what Qt has to say about a picture is not for the journal
    }
    ~Process() override { stop(); }

    void stop()
    {
        kill();
        waitForFinished();
    }

    enum class Result { Read, Failed, TooMuch };   // Read: also when there was no picture in it
    // work: how many ms of the processor it took. (Of a process that was ended nobody knows: then the time that we waited.)
    Result answer(QImage &picture, int wait, qint64 *work = nullptr)
    {
        QElapsedTimer clock;
        clock.start();
        const auto get = [&](void *to, qint64 bytes) {
            for (qint64 have = 0; have < bytes;) {
                if (!bytesAvailable() && !waitForReadyRead(qMax(0, wait - int(clock.elapsed()))) && !bytesAvailable())
                    return false;
                have += read(static_cast<char *>(to) + have, bytes - have);
            }
            return true;
        };
        Answer answer{};
        bool good = get(&answer, sizeof answer);
        if (good && answer.width > 0 && answer.height > 0) {
            picture = QImage(answer.width, answer.height, answer.alpha ? QImage::Format_ARGB32_Premultiplied : QImage::Format_RGB32);
            good = !picture.isNull() && get(picture.bits(), picture.sizeInBytes());
        }
        if (work)
            *work = good ? answer.work : clock.elapsed();
        if (good)
            return Result::Read;
        picture = QImage();
        const bool tooMuch = error() == QProcess::Crashed;   // the kernel ended it
        std::fprintf(stderr, "bugos-shell: a picture is not read (%s)\n", tooMuch ? "too much work" : qPrintable(errorString()));
        stop();
        return tooMuch ? Result::TooMuch : Result::Failed;
    }
};

class IconReader : public QObject
{
public:
    IconReader()
        : QObject(qApp)
        , m_process({QString::fromLatin1(ICONS)}, this)
    {
        m_idle.setSingleShot(true);
        m_idle.setInterval(IDLE);
        m_minute.start();
        connect(&m_idle, &QTimer::timeout, &m_process, &Process::stop);
        connect(qApp, &QCoreApplication::aboutToQuit, &m_process, &Process::stop);
    }

    QImage read(const QByteArray &bytes, const QSize &size)
    {
        // A tray icon or an app on the desktop is read again and again, in more than one size: when that is too much work, it is so only
        // once. And an app can send another one every time: for slow icons together the desktop waits two seconds in a minute. After that
        // there are none. What counts is the work, not the clock: on a busy computer, or in a session that has a hundred apps, nobody
        // loses an ordinary icon.
        const QByteArray icon = QCryptographicHash::hash(bytes, QCryptographicHash::Sha1);
        if (m_minute.hasExpired(PictureReader::minute)) {
            m_minute.start();
            m_waited = 0;
        }
        if (m_waited > PATIENCE || m_tooMuch.contains(icon))
            return QImage();
        m_idle.start();
        if (m_process.state() == QProcess::NotRunning)
            m_process.start();
        const Question question{size.width(), size.height(), qint32(bytes.size())};
        m_process.write(reinterpret_cast<const char *>(&question), sizeof question);
        m_process.write(bytes);
        QImage picture;
        qint64 work = 0;
        const Process::Result result = m_process.answer(picture, FOR_ICON.wait, &work);
        if (work > QUICK) {
            m_waited += work - QUICK;
            if (picture.isNull() && result != Process::Result::Failed) {   // (Failed: it can be the computer that is busy)
                if (m_tooMuch.size() >= 100)
                    m_tooMuch.clear();
                m_tooMuch.insert(icon);
            }
        }
        return picture;
    }

private:
    Process m_process;
    QTimer m_idle;
    QSet<QByteArray> m_tooMuch;
    QElapsedTimer m_minute;
    qint64 m_waited = 0;   // ms, in this minute
};

// An SVG can use other files: a style sheet or a picture. Such a file can be a pipe, and then Qt waits for ever. A picture that is in the
// SVG itself is fine when it is a photo; anything else can be a program again.
bool needsNothingElse(const QByteArray &svg)
{
    QXmlStreamReader xml(svg);
    xml.setNamespaceProcessing(false);   // as Qt's own reader of SVG does
    while (!xml.atEnd()) {
        xml.readNext();
        if (xml.isProcessingInstruction() && xml.processingInstructionTarget() == QLatin1String("xml-stylesheet"))
            return false;
        if (!xml.isStartElement() || xml.name() != QLatin1String("image"))
            continue;
        for (const QLatin1String name : {QLatin1String("xlink:href"), QLatin1String("href")}) {
            const QString address = xml.attributes().value(name).trimmed().toString();
            if (address.isEmpty())
                continue;
            // data:image/png;base64,iVBORw0KGgo...
            const qsizetype comma = address.indexOf(QLatin1Char(','));
            QByteArray picture = QByteArray::fromBase64(address.mid(comma + 1).toLatin1());
            QBuffer file(&picture);
            if (!address.startsWith(QLatin1String("data:")) || !address.left(comma).endsWith(QLatin1String(";base64"))
                || address.contains(QLatin1Char('%')) || !file.open(QIODevice::ReadOnly) || Plaatjes::kindOf(file) != Plaatjes::Kind::Photo)
                return false;
        }
    }
    return true;   // or it is no good XML: then Qt draws nothing
}

// In the process: read one picture and say what is in it.
void answer(QIODevice &file, const QSize &size, Plaatjes::Fit fit, const Most &most)
{
    // This clock runs only while the process works (SIGPROF ends it): on a busy computer a picture comes later, but it comes.
    const itimerval work{{0, 0}, most.work}, none{};
    itimerval left{};
    setitimer(ITIMER_PROF, &work, nullptr);
    const QByteArray kind = QImageReader::imageFormat(&file);
    // An .svgz is packed, and only Qt can look in it: what it uses then is not there, because nothing opens as long as Qt reads it.
    rlimit files{};
    getrlimit(RLIMIT_NOFILE, &files);
    const rlimit closed{0, files.rlim_max};
    if (kind == "svgz")
        setrlimit(RLIMIT_NOFILE, &closed);
    QImage picture;
    if (kind != "svg" || needsNothingElse(file.readAll())) {
        picture = Plaatjes::read(file, size, fit);
        picture.convertTo(picture.hasAlphaChannel() ? QImage::Format_ARGB32_Premultiplied : QImage::Format_RGB32);
    }
    setrlimit(RLIMIT_NOFILE, &files);
    setitimer(ITIMER_PROF, &none, &left);
    const qint64 used = (most.work.tv_sec - left.it_value.tv_sec) * 1000 + (most.work.tv_usec - left.it_value.tv_usec) / 1000;
    const Answer answer{picture.width(), picture.height(), picture.hasAlphaChannel(), qint32(used)};
    std::fwrite(&answer, sizeof answer, 1, stdout);
    for (int y = 0; y < picture.height(); ++y)
        std::fwrite(picture.constScanLine(y), 4, size_t(picture.width()), stdout);
    std::fflush(stdout);
}
} // namespace

namespace PictureReader
{
int minute = 60 * 1000;

QImage icon(const QByteArray &bytes, const QSize &size)
{
    static IconReader *reader = new IconReader;   // the app is its parent
    return reader->read(bytes, size);
}

QImage photo(int fd, const QSize &size)
{
    Process reader({QString::fromLatin1(PHOTO), QString::number(size.width()), QString::number(size.height())}, nullptr);
    reader.setStandardInputFile(QStringLiteral("/proc/self/fd/%1").arg(fd));   // opened once more, so from its beginning
    reader.start();
    QImage picture;
    reader.answer(picture, FOR_PHOTO.wait);
    return picture;
}

bool isReader(int argc, char **argv)
{
    return argc > 1 && (std::strcmp(argv[1], ICONS) == 0 || (argc == 4 && std::strcmp(argv[1], PHOTO) == 0));
}

int run(int argc, char **argv)
{
    // Without a screen, and with nothing of the desktop.
    qputenv("QT_QPA_PLATFORM", "offscreen");
    for (const char *name : {"QT_QPA_PLATFORMTHEME", "QT_IM_MODULE", "QT_IM_MODULES"})
        qunsetenv(name);
    const bool icons = std::strcmp(argv[1], ICONS) == 0;
    const auto limit = [](auto what, rlim_t most) {
        const rlimit both{most, most};
        setrlimit(what, &both);
    };
    limit(RLIMIT_CORE, 1);   // 1: no report of a crash either
#ifndef __SANITIZE_ADDRESS__   // (that one needs terabytes of addresses)
    limit(RLIMIT_DATA, icons ? FOR_ICON.memory : FOR_PHOTO.memory);
#endif
    if (chdir("/") != 0)
        return 1;
    std::signal(SIGPROF, SIG_DFL);
    const QSize screen = icons ? QSize() : QSize(std::atoi(argv[2]), std::atoi(argv[3]));
    QGuiApplication app(argc, argv);
    if (!icons) {
        QFile file;
        if (!file.open(STDIN_FILENO, QIODevice::ReadOnly))
            return 1;
        answer(file, screen, Plaatjes::Fit::Photo, FOR_PHOTO);
        return 0;
    }
    Question question;
    while (std::fread(&question, sizeof question, 1, stdin) == 1) {
        QByteArray bytes(question.bytes, Qt::Uninitialized);
        QBuffer file(&bytes);
        if (std::fread(bytes.data(), size_t(bytes.size()), 1, stdin) != 1 || !file.open(QIODevice::ReadOnly))
            break;
        answer(file, QSize(question.width, question.height), Plaatjes::Fit::Icon, FOR_ICON);
    }
    return 0;   // the shell is gone
}

} // namespace PictureReader
