#include "svgpainter.h"
#include "plaatjes.h"

#include <QBuffer>
#include <QCryptographicHash>
#include <QElapsedTimer>
#include <QGuiApplication>
#include <QImageReader>
#include <QProcess>
#include <QSet>
#include <QTimer>
#include <QXmlStreamReader>

#include <csignal>
#include <cstdio>
#include <cstring>
#include <sys/resource.h>
#include <sys/time.h>
#include <unistd.h>

namespace
{
constexpr char ARGUMENT[] = "--svg-painter";

// The icons of the image need 0.5 ms (half of them) to 45 ms. That leaves enough for a computer that is ten times slower.
constexpr timeval MOST_WORK{0, 500 * 1000};
constexpr rlim_t MOST_MEMORY = 512 * 1024 * 1024;
constexpr int LONGEST = 3000;     // ms on the clock, for a process that does not work but waits
constexpr int IDLE = 30 * 1000;   // ms

struct Question {
    qint32 width, height, bytes;   // and then the file
};
struct Answer {
    qint32 width, height;   // and then the pixels, ARGB32_Premultiplied; nothing drawn: 0 x 0
};

class Painter : public QProcess
{
public:
    Painter()
        : QProcess(qApp)
    {
        setProgram(QCoreApplication::applicationFilePath());
        setArguments({QString::fromLatin1(ARGUMENT)});
        setStandardErrorFile(QProcess::nullDevice());   // what Qt has to say about a drawing is not for the journal
        m_idle.setSingleShot(true);
        m_idle.setInterval(IDLE);
        connect(&m_idle, &QTimer::timeout, this, &Painter::stop);
        connect(qApp, &QCoreApplication::aboutToQuit, this, &Painter::stop);
    }

    QImage draw(const QByteArray &svg, const QSize &size)
    {
        // A tray icon or an app on the desktop is drawn again and again: when that is too much work, it is so only once.
        const auto drawing = [&]() {
            return QCryptographicHash::hash(svg, QCryptographicHash::Sha1) + QByteArray::number(size.width()) + 'x' + QByteArray::number(size.height());
        };
        if (svg.isEmpty() || (!m_tooMuch.isEmpty() && m_tooMuch.contains(drawing())))
            return QImage();
        m_idle.start();
        if (state() == QProcess::NotRunning)
            start();
        const Question question{size.width(), size.height(), qint32(svg.size())};
        write(reinterpret_cast<const char *>(&question), sizeof question);
        write(svg);
        QElapsedTimer clock;
        clock.start();
        QByteArray got;
        do {
            got += readAllStandardOutput();
            Answer answer{};
            if (got.size() < qsizetype(sizeof answer))
                continue;
            std::memcpy(&answer, got.constData(), sizeof answer);
            const QSize drawn(answer.width, answer.height);
            if (drawn.isEmpty())
                return QImage();
            if (drawn != drawn.boundedTo(size))
                break;
            if (got.size() >= qsizetype(sizeof answer) + qsizetype(4) * drawn.width() * drawn.height())
                return QImage(reinterpret_cast<const uchar *>(got.constData()) + sizeof answer, drawn.width(), drawn.height(),
                              4 * drawn.width(), QImage::Format_ARGB32_Premultiplied).copy();
        } while (waitForReadyRead(qMax(0, LONGEST - int(clock.elapsed()))));
        const bool tooMuch = error() == QProcess::Crashed;
        std::fprintf(stderr, "bugos-shell: an SVG icon of %lld bytes is not drawn (%s)\n", (long long)svg.size(),
                     tooMuch ? "too much work" : qPrintable(errorString()));
        if (tooMuch) {
            if (m_tooMuch.size() >= 100)
                m_tooMuch.clear();
            m_tooMuch.insert(drawing());
        }
        stop();
        return QImage();
    }

private:
    void stop()
    {
        kill();
        waitForFinished();
    }

    QTimer m_idle;
    QSet<QByteArray> m_tooMuch;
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

QImage drawing(QByteArray svg, const QSize &size)
{
    QBuffer file(&svg);
    if (!needsNothingElse(svg) || !file.open(QIODevice::ReadOnly))
        return QImage();
    QImageReader reader(&file, "svg");
    reader.setAutoDetectImageFormat(false);
    reader.setScaledSize(reader.size().scaled(size, Qt::KeepAspectRatio));
    return reader.read().convertToFormat(QImage::Format_ARGB32_Premultiplied);
}
} // namespace

namespace SvgPainter
{

QImage draw(const QByteArray &svg, const QSize &size)
{
    static Painter *painter = new Painter;   // the app is its parent
    return painter->draw(svg, size);
}

bool isPainter(int argc, char **argv)
{
    return argc > 1 && std::strcmp(argv[1], ARGUMENT) == 0;
}

int run(int argc, char **argv)
{
    // Without a screen, and with nothing of the desktop.
    qputenv("QT_QPA_PLATFORM", "offscreen");
    for (const char *name : {"QT_QPA_PLATFORMTHEME", "QT_IM_MODULE", "QT_IM_MODULES"})
        qunsetenv(name);
    const auto limit = [](auto what, rlim_t most) {
        const rlimit both{most, most};
        setrlimit(what, &both);
    };
    limit(RLIMIT_CORE, 1);   // 1: no report of a crash either
#ifndef __SANITIZE_ADDRESS__   // (that one needs terabytes of addresses)
    limit(RLIMIT_DATA, MOST_MEMORY);
#endif
    if (chdir("/") != 0)
        return 1;
    std::signal(SIGPROF, SIG_DFL);
    QGuiApplication app(argc, argv);
    Question question;
    while (std::fread(&question, sizeof question, 1, stdin) == 1) {
        QByteArray svg(question.bytes, Qt::Uninitialized);
        if (std::fread(svg.data(), size_t(svg.size()), 1, stdin) != 1)
            break;
        // This clock runs only while the process works (SIGPROF ends it): on a busy computer an icon comes later, but it comes.
        const itimerval most{{0, 0}, MOST_WORK}, none{};
        setitimer(ITIMER_PROF, &most, nullptr);
        const QImage picture = drawing(svg, QSize(question.width, question.height));
        setitimer(ITIMER_PROF, &none, nullptr);
        const Answer answer{picture.width(), picture.height()};
        std::fwrite(&answer, sizeof answer, 1, stdout);
        for (int y = 0; y < picture.height(); ++y)
            std::fwrite(picture.constScanLine(y), 4, size_t(picture.width()), stdout);
        std::fflush(stdout);
    }
    return 0;   // the shell is gone
}

} // namespace SvgPainter
