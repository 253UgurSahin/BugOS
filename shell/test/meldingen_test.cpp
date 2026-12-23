// Test van de meldingen van bugos-shell (Meldingen, PortaalMeldingen, MeldingRegels) op een eigen D-Bus.
// Draai binnen dbus-run-session (tools/test_shell_dbus.sh doet dat). Eén programma met drie verbindingen met de bus:
//   de schil       de meldingendienst (org.freedesktop.Notifications) en de portaal-achterkant (plasmanotify)
//   'app'          speelt het portaal (xdg-desktop-portal) en een app met org.freedesktop.Application na
//   'ander'        een tweede programma (iemand die stilzet en dan stopt, of andermans stilte probeert op te heffen)
// Wat we nagaan: een melding van een Flatpak-app via het portaal wordt een BugOS-kaartje (naam uit het .desktop-
// bestand, pictogram uit het thema, als bytes of als open bestand), knoppen gaan terug (ActionInvoked) of rechtstreeks
// naar de app (app.*: ActivateAction), intrekken en bijwerken; jouw keuze per app (ShowPopups, ShowInHistory) en de
// standaard van BugOS (ShowPopupsInDndMode); KDE-diensten met een BugOS-naam; even stil (Inhibit) en weer gewoon; geen
// plaatjes van internet in de tekst; en Instellingen leert nieuwe apps kennen (Seen, via kwriteconfig6).
//
// Er verandert niets aan je computer: alle mappen (XDG_*) en kwriteconfig6 zijn nep, in een tijdelijke map.
#include "../src/activation.h"
#include "../src/meldingen.h"
#include "../src/meldingregels.h"
#include "../src/osd.h"
#include "../src/picturereader.h"
#include "../src/plaatjes.h"
#include "../src/portaal.h"
#include "silentdrive.h"

#include <QBuffer>
#include <QDBusArgument>
#include <QDBusMetaType>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusUnixFileDescriptor>
#include <QDBusVariant>
#include <QDBusVirtualObject>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QGuiApplication>
#include <QImage>
#include <QImageReader>
#include <QImageWriter>
#include <QLocale>
#include <QTemporaryDir>
#include <QThread>
#include <QUrl>

#include <algorithm>
#include <atomic>
#include <cstdio>
#include <fcntl.h>
#include <functional>
#include <limits>
#include <random>
#include <sys/stat.h>
#include <thread>
#include <sys/mman.h>
#include <unistd.h>

static int fouten = 0;
static void klopt(bool goed, const QString &wat)
{
    std::printf("%s%s\n", goed ? "OK    " : "FOUT  ", qPrintable(wat));
    std::fflush(stdout);
    if (!goed)
        ++fouten;
}

static bool wacht(const std::function<bool()> &klaar, int ms = 4000)
{
    QElapsedTimer t;
    t.start();
    while (!klaar() && t.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    return klaar();
}

static void even(int ms = 150)
{
    QElapsedTimer t;
    t.start();
    while (t.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
}

// Een aanroep op de bus, zonder te blokkeren (de dienst zit in hetzelfde programma en moet kunnen antwoorden).
static QDBusMessage roep(const QDBusConnection &bus, const QString &naam, const QString &pad, const QString &iface,
                         const QString &methode, const QVariantList &args)
{
    QDBusMessage m = QDBusMessage::createMethodCall(naam, pad, iface, methode);
    m.setArguments(args);
    QDBusPendingCall pc = bus.asyncCall(m);
    wacht([&pc]() { return pc.isFinished(); });
    return pc.reply();
}

static const QString PORTAAL = QStringLiteral("org.freedesktop.impl.portal.desktop.plasmanotify");
static const QString PORTAAL_PAD = QStringLiteral("/org/freedesktop/portal/desktop");
static const QString PORTAAL_IF = QStringLiteral("org.freedesktop.impl.portal.Notification");
static const QString FDO = QStringLiteral("org.freedesktop.Notifications");
static const QString FDO_PAD = QStringLiteral("/org/freedesktop/Notifications");

// (sv): een pictogram zoals het portaal het stuurt ('themed', 'bytes' of 'file-descriptor'). Een eigen type (en geen
// los QDBusArgument): een open bestand (h) mag alleen mee als het bericht zelf weet dat de verbinding dat kan.
struct Pictogram {
    QString soort;
    QDBusVariant inhoud;
};
Q_DECLARE_METATYPE(Pictogram)
static QDBusArgument &operator<<(QDBusArgument &arg, const Pictogram &p)
{
    arg.beginStructure();
    arg << p.soort << p.inhoud;
    arg.endStructure();
    return arg;
}
static const QDBusArgument &operator>>(const QDBusArgument &arg, Pictogram &p)
{
    arg.beginStructure();
    arg >> p.soort >> p.inhoud;
    arg.endStructure();
    return arg;
}

static QVariant pictogram(const QString &soort, const QVariant &inhoud)
{
    return QVariant::fromValue(Pictogram{soort, QDBusVariant(inhoud)});
}

// (iiibiiay): a picture as an app sends it with a notification, in the hint image-data: rows of pixels, red first.
struct RawPicture {
    int width, height, stride;
    bool alpha;
    int bits, channels;
    QByteArray bytes;
};
Q_DECLARE_METATYPE(RawPicture)
static QDBusArgument &operator<<(QDBusArgument &arg, const RawPicture &p)
{
    arg.beginStructure();
    arg << p.width << p.height << p.stride << p.alpha << p.bits << p.channels << p.bytes;
    arg.endStructure();
    return arg;
}
static const QDBusArgument &operator>>(const QDBusArgument &arg, RawPicture &p)
{
    arg.beginStructure();
    arg >> p.width >> p.height >> p.stride >> p.alpha >> p.bits >> p.channels >> p.bytes;
    arg.endStructure();
    return arg;
}

// A red one, half transparent with four channels. GdkPixbuf has room after every row, except the last.
static RawPicture redPicture(int width, int height, int channels = 3, int room = 0)
{
    RawPicture p{width, height, width * channels + room, channels == 4, 8, channels, {}};
    const QByteArray row = QByteArray::fromHex("e6282880").first(channels).repeated(width) + QByteArray(room, 'x');
    p.bytes = row.repeated(height).chopped(room);
    return p;
}

static QVariant knoppen(const QList<QVariantMap> &lijst)
{
    return QVariant::fromValue(lijst);
}

// Een waarde uit een 'v' (soms dubbel ingepakt): de waarde zelf.
static QVariant uitpakken(QVariant v)
{
    while (v.canConvert<QDBusVariant>() && v.metaType() == QMetaType::fromType<QDBusVariant>())
        v = v.value<QDBusVariant>().variant();
    return v;
}

static QByteArray png(int maat, const QColor &kleur)
{
    QImage beeld(maat, maat, QImage::Format_ARGB32);
    beeld.fill(kleur);
    QByteArray bytes;
    QBuffer buf(&bytes);
    buf.open(QIODevice::WriteOnly);
    beeld.save(&buf, "PNG");
    return bytes;
}

static QVariantMap kaartje(const Meldingen &m, uint id, bool geschiedenis = false)
{
    for (const QVariant &v : geschiedenis ? m.geschiedenis() : m.lijst()) {
        if (v.toMap().value(QStringLiteral("id")).toUInt() == id)
            return v.toMap();
    }
    return QVariantMap();
}

static uint laatsteId(const Meldingen &m)
{
    return m.lijst().isEmpty() ? 0 : m.lijst().last().toMap().value(QStringLiteral("id")).toUInt();
}

// Een nep-app op de bus: org.freedesktop.Application, zoals een GApplication (GNotification-acties 'app.*').
class NepApp : public QObject
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.freedesktop.Application")
public:
    QStringList acties;
    QVariantList doelen;
    int geactiveerd = 0;
    QStringList tokens;   // 'activation-token' of each call
public Q_SLOTS:
    Q_SCRIPTABLE void ActivateAction(const QString &naam, const QVariantList &param, const QVariantMap &platform)
    {
        acties << naam;
        doelen << (param.isEmpty() ? QVariant() : param.first());
        tokens << platform.value(QStringLiteral("activation-token")).toString();
    }
    Q_SCRIPTABLE void Activate(const QVariantMap &platform)
    {
        ++geactiveerd;
        tokens << platform.value(QStringLiteral("activation-token")).toString();
    }
};

// A fake Captures service (org.bugos.Captures): the shell asks it whether an Inhibit without app id is its replay buffer.
// Like the real one it emits StateChanged when its state changes (zet).
class FakeCaptures : public QObject
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.bugos.Captures1")
    Q_PROPERTY(bool ReplayActive READ replayActive)
    Q_PROPERTY(bool Recording READ recording)
public:
    bool replay = false;
    bool rec = false;
    bool replayActive() const { return replay; }
    bool recording() const { return rec; }
    void zet(bool r, bool opname)
    {
        replay = r;
        rec = opname;
        Q_EMIT StateChanged();
    }
Q_SIGNALS:
    void StateChanged();
};

// Another program with the name of Captures, that answers everything with a list of numbers.
class OtherCaptures : public QDBusVirtualObject
{
public:
    int asked = 0;
    QString introspect(const QString &) const override { return QString(); }
    bool handleMessage(const QDBusMessage &message, const QDBusConnection &bus) override
    {
        ++asked;
        return bus.send(message.createReply(QVariant::fromValue(QList<int>{1, 2})));
    }
};

// Vangt de seinen op die de schil uitzendt (zoals het portaal en een notify-send-app ze krijgen).
class Luisteraar : public QObject
{
    Q_OBJECT
public:
    QList<QStringList> portaal;       // app, id, actie, en het eerste doel als tekst
    QList<QVariantList> parameters;
    QList<QPair<uint, uint>> gesloten;
    QList<QPair<uint, QString>> fdoActies;
    QStringList volgorde;             // what a notify-send app hears, in the order it comes
public Q_SLOTS:
    void portaalActie(const QString &app, const QString &id, const QString &actie, const QDBusMessage &bericht)
    {
        const QVariantList param = qdbus_cast<QVariantList>(bericht.arguments().value(3));
        QString doel;
        if (!param.isEmpty())
            doel = uitpakken(param.first()).toString();
        portaal << QStringList{app, id, actie, doel};
        parameters << param;
    }
    void dicht(uint id, uint reden)
    {
        gesloten << qMakePair(id, reden);
        volgorde << QStringLiteral("closed %1").arg(id);
    }
    void fdoActie(uint id, const QString &sleutel)
    {
        fdoActies << qMakePair(id, sleutel);
        volgorde << QStringLiteral("action %1 %2").arg(id).arg(sleutel);
    }
    void token(uint id, const QString &token) { volgorde << QStringLiteral("token %1 %2").arg(id).arg(token); }
};

static void schrijf(const QString &pad, const QByteArray &inhoud)
{
    QDir().mkpath(QFileInfo(pad).absolutePath());
    QFile f(pad);
    if (!f.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        std::printf("FOUT  kan %s niet schrijven\n", qPrintable(pad));
        ++fouten;
        return;
    }
    f.write(inhoud);
}

static QString log(const QString &pad)
{
    QFile f(pad);
    return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString();
}

// The shell's own words: the card after a quiet time with one and with two notifications, and the on-screen display.
static QString ownWords(Meldingen &meldingen)
{
    QStringList words;
    for (int count = 1; count <= 2; ++count) {
        meldingen.setFullscreen(true);
        for (int i = 0; i < count; ++i)
            meldingen.plaats(Meldingen::Kaart(), 0, Meldingen::Bron::Fdo);
        meldingen.setFullscreen(false);
        const QVariantMap card = meldingen.lijst().last().toMap();
        words << card.value(QStringLiteral("kop")).toString() << card.value(QStringLiteral("tekst")).toString();
    }
    Osd osd;
    const auto shown = [&](void (Osd::*change)(bool), bool on) {
        (osd.*change)(on);
        words << osd.tekst();
    };
    shown(&Osd::wifiEnabledChanged, false);
    shown(&Osd::powerManagementInhibitedChanged, true);
    osd.volumeChanged(0);
    words << osd.tekst();
    osd.powerProfileChanged(QStringLiteral("performance"));
    words << osd.tekst();
    return words.join(QStringLiteral(" | "));
}

// A picture from an app can keep its reader busy for good, however small it is, and then the desktop has no taskbar, Start and
// notifications any more (B638). What can be a lot of work is read by another process, that the kernel ends when it takes too much.
static void heavyPictures()
{
    QTemporaryDir map;
    const auto file = [&map](const QString &name, const QByteArray &bytes) {
        schrijf(map.filePath(name), bytes);
        return map.filePath(name);
    };
    const auto isRed = [](const QImage &picture) {
        const QColor middle = picture.isNull() ? QColor() : picture.pixelColor(picture.width() / 2, picture.height() / 2);
        return middle.red() > 250 && middle.green() < 5 && middle.blue() < 5;   // (a JPEG is never exact)
    };
    // A picture that never comes back ends the test here.
    const auto inTime = [](const QString &what, const std::function<QImage()> &read) {
        std::atomic<bool> done{false};
        std::thread guard([&]() {
            for (int i = 0; i < 1500 && !done; ++i)
                QThread::msleep(10);
            if (!done) {
                klopt(false, what + QStringLiteral(": still busy after 15 seconds"));
                std::_Exit(1);
            }
        });
        const QImage picture = read();
        done = true;
        guard.join();
        return picture;
    };

    // JPEG. A photo that becomes sharper while it loads goes over its picture ten times (its scans); a file can also do that 20,000 times.
    QImage red(64, 64, QImage::Format_RGB32);
    red.fill(Qt::red);
    QByteArray photo;
    QBuffer out(&photo);
    QImageWriter writer(&out, "jpeg");
    writer.setProgressiveScanWrite(true);
    writer.setQuality(100);
    writer.write(red);
    const QByteArray scan = QByteArray::fromHex("ffda0008010100013f00");
    QByteArray endless = photo;
    endless.replace(endless.indexOf(QByteArray::fromHex("ffc2")) + 5, 4, QByteArray::fromHex("1f401f40"));   // 8000 x 8000
    endless.insert(endless.lastIndexOf(QByteArray::fromHex("ffd9")), scan.repeated(20000));
    const QString endlessFile = file(QStringLiteral("endless.jpg"), endless);
    klopt(inTime(QStringLiteral("a JPEG with 20,000 scans as a photo"), [&]() { return Plaatjes::photo(endlessFile, QSize(80, 80)); }).isNull()
              && inTime(QStringLiteral("as an icon"), [&]() { return Plaatjes::fromPath(endlessFile, QSize(80, 80)); }).isNull()
              && inTime(QStringLiteral("as bytes"), [&]() { return Plaatjes::uitBytes(endless); }).isNull(),
          "a JPEG with 20,000 scans: not read");
    // What looks like a scan in the Exif (with a small photo in it) and behind the end of the photo (a phone puts a video there) is none.
    QByteArray phone = photo;
    phone.insert(2, QByteArray::fromHex("ffe107d6457869660000") + scan.repeated(199) + QByteArray(8, '\0'));
    phone += scan.repeated(20000);
    const QString phoneFile = file(QStringLiteral("phone.jpg"), phone);
    klopt(isRed(Plaatjes::photo(phoneFile, QSize(80, 80))) && isRed(Plaatjes::fromPath(phoneFile, QSize(80, 80))) && isRed(Plaatjes::uitBytes(phone)),
          "a photo with a small one in its Exif and a video behind it: read");

    // The other kinds, whatever the name of the file says.
    const auto kindOf = [](const QByteArray &bytes) {
        QBuffer buffer;
        buffer.setData(bytes);
        return buffer.open(QIODevice::ReadOnly) ? Plaatjes::kindOf(buffer) : Plaatjes::Kind::Other;
    };
    // Something that means nothing (FF 10) has no length, whatever comes after it: scans can hide there.
    QByteArray hidden = photo;
    hidden.insert(hidden.lastIndexOf(QByteArray::fromHex("ffd9")), QByteArray::fromHex("ffdd00040001") + scan + QByteArray::fromHex("ff10ffff") + scan.repeated(200));
    klopt(kindOf(hidden) == Plaatjes::Kind::Other, "a JPEG that hides its scans: not read");
    const QByteArray eps = "%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 9 9\n{} loop\n", zip = "PK\3\4" + QByteArray(34, '\0');
    klopt(kindOf(png(9, Qt::red)) == Plaatjes::Kind::Photo && kindOf(photo) == Plaatjes::Kind::Photo && kindOf(eps) == Plaatjes::Kind::Other
              && kindOf("%PDF-1.4\n1 0 obj\n<<>>\nendobj\n") == Plaatjes::Kind::Other && kindOf(zip + "application/x-krita" + zip) == Plaatjes::Kind::Other
              && kindOf(zip + "image/openraster" + zip) == Plaatjes::Kind::Other
              && kindOf(QByteArray::fromHex("8a4d4e470d0a1a0a0000001c4d484452") + QByteArray(99, '\0')) == Plaatjes::Kind::Other,
          "PDF, EPS, KRA, ORA and MNG are no photos");
    const QString epsFile = file(QStringLiteral("eps.jpg"), eps);
    klopt(inTime(QStringLiteral("a photo.jpg that is an EPS file"), [&]() { return Plaatjes::photo(epsFile, QSize(80, 80)); }).isNull(),
          "a photo.jpg that is an EPS file, a program without an end: not read");

    // Pictures that ask for too much. A PNG can have a lot of packed texts: of nearly 8 MB each (gigabytes of memory), or of more than that,
    // which libpng unpacks for nothing.
    const auto chunk = [](const QByteArray &name, const QByteArray &data) {
        quint32 sum = ~0u;
        for (const char c : name + data) {
            sum ^= uchar(c);
            for (int bit = 0; bit < 8; ++bit)
                sum = sum >> 1 ^ (sum & 1 ? 0xEDB88320u : 0);
        }
        QByteArray before, after;
        QDataStream(&before, QIODevice::WriteOnly) << quint32(data.size());
        QDataStream(&after, QIODevice::WriteOnly) << ~sum;
        return before + name + data + after;
    };
    const auto withTexts = [&chunk](int count, int size) {
        const QByteArray one = chunk("zTXt", QByteArray("Comment\0\0", 9) + qCompress(QByteArray(size, ' '), 9).mid(4));
        return png(20, Qt::red).insert(33, one.repeated(count));   // after the size of the picture
    };
    // In a TIFF every part can be the same piece of the file: a lot of empty blocks and then 16 x 16 grey pixels.
    const auto tiff = [](int side, int empty) {
        const QByteArray piece = QByteArray::fromHex("789c") + QByteArray::fromHex("000000ffff").repeated(empty) + QByteArray::fromHex("010001fffe")
            + QByteArray(256, char(0x80)) + QByteArray::fromHex("44c08001");
        const quint32 parts = quint32(side / 16 * side / 16), lists = 8 + 2 + 11 * 12 + 4;
        QByteArray all;
        QDataStream out(&all, QIODevice::WriteOnly);
        out.setByteOrder(QDataStream::LittleEndian);
        out << quint16(0x4949) << quint16(42) << quint32(8) << quint16(11);
        const auto tag = [&out](quint16 name, quint32 value, quint32 count = 1) { out << name << quint16(4) << count << value; };
        tag(256, side), tag(257, side), tag(258, 8), tag(259, 8), tag(262, 1), tag(277, 1), tag(284, 1), tag(322, 16), tag(323, 16);
        tag(324, lists, parts), tag(325, lists + 4 * parts, parts);
        out << quint32(0);
        for (quint32 i = 0; i < 2 * parts; ++i)
            out << (i < parts ? lists + 8 * parts : quint32(piece.size()));
        return all + piece;
    };
    const auto svg = [](const QByteArray &body) {
        return "<svg xmlns=\"http://www.w3.org/2000/svg\" xmlns:xlink=\"http://www.w3.org/1999/xlink\" width=\"100\" height=\"100\">" + body + "</svg>";
    };
    // Something with ten references to something with ten references ..., nine deep: a billion squares.
    const auto deep = [&svg](const QByteArray &start, const QByteArray &link, const QByteArray &end, const QByteArray &shown) {
        QByteArray body = "<defs>" + QByteArray(start).replace("#", "0") + "<rect width=\"50\" height=\"50\" fill=\"red\"/>" + end;
        for (int i = 1; i <= 9; ++i)
            body += QByteArray(start).replace("#", QByteArray::number(i)) + QByteArray(link).replace("#", "#a" + QByteArray::number(i - 1)).repeated(10) + end;
        return svg(body + "</defs>" + QByteArray(shown).replace("#", "#a9"));
    };
    const QString pipe = map.filePath(QStringLiteral("pipe"));
    mkfifo(QFile::encodeName(pipe).constData(), 0600);
    const QByteArray use = "<use xlink:href=\"#\"/>", place = "x=\"0\" y=\"0\" width=\"100\" height=\"100\"";
    QByteArray lines = "M0 0";   // from the top to the bottom and back
    for (int i = 0; i < 30000; ++i)
        lines += "L" + QByteArray::number(i * 7919 % 97) + (i % 2 ? " 0" : " 99");
    QByteArray inside = png(20, Qt::red).toBase64();
    inside.insert(40, "\n  ");   // as Inkscape writes it, in lines
    const QByteArray light = svg("<defs><g id=\"a\"><rect width=\"100\" height=\"100\" fill=\"blue\"/></g></defs><use href=\"#a\"/><image " + place
                                 + " xlink:href=\"data:image/png;base64," + inside + "\"/>");
    const QList<QByteArray> known = QImageReader::supportedImageFormats();
    const bool svgToo = known.contains("svg"), tiffToo = known.contains("tiff");
    QList<QPair<QString, QByteArray>> heavy{
        {QStringLiteral("a PNG with 1.4 GB of texts"), withTexts(60, 7900 * 1000)},
        {QStringLiteral("a PNG with 400 texts that are too large"), withTexts(400, 8200 * 1000)},
    };
    if (tiffToo)
        heavy << qMakePair(QStringLiteral("a TIFF with 262,144 times the same megabyte"), tiff(8192, 200 * 1000));
    // Too much work for Qt 6.11. An older one stops a few shapes deep and does not know patterns, markers and filters (6.7): then there is
    // a picture at once, and that is as good.
    QList<QPair<QString, QByteArray>> newer;
    if (svgToo) {
        newer = {
            {QStringLiteral("shapes in shapes"), deep("<g id=\"a#\">", use, "</g>", use)},
            {QStringLiteral("patterns in patterns"), deep("<pattern id=\"a#\" patternUnits=\"userSpaceOnUse\" " + place + ">", "<rect width=\"50\" height=\"50\" fill=\"url(#)\"/>",
                                                          "</pattern>", "<rect width=\"99\" height=\"99\" fill=\"url(#)\"/>")},
            {QStringLiteral("markers in markers"), deep("<marker id=\"a#\" markerWidth=\"5\" markerHeight=\"5\">", "<path d=\"M0 0L9 9L20 5L5 20\" stroke=\"red\" marker-mid=\"url(#)\"/>",
                                                        "</marker>", "<path d=\"M0 0L9 9L20 5\" stroke=\"red\" marker-mid=\"url(#)\"/>")},
            {QStringLiteral("a thousand times 3000 blurs"), svg("<filter id=\"f\">" + QByteArray("<feGaussianBlur stdDeviation=\"50\"/>").repeated(3000) + "</filter>"
                                                                + QByteArray("<rect width=\"99\" height=\"99\" filter=\"url(#f)\"/>").repeated(1000))},
        };
        heavy += {
            {QStringLiteral("a line of a million dashes (gigabytes of memory)"), svg("<path d=\"" + lines + "\" fill=\"none\" stroke=\"red\" stroke-width=\"2\" "
                                                                                     "stroke-linecap=\"round\" stroke-dasharray=\"1 1\"/>")},
            {QStringLiteral("a picture from a pipe"), svg("<image xlink:href=\"" + QFile::encodeName(pipe) + "\" " + place + "/>")},
            {QStringLiteral("a style sheet from a pipe"), "<?xml-stylesheet type=\"text/css\" href=\"" + QFile::encodeName(pipe) + "\"?>" + svg("<rect width=\"9\" height=\"9\"/>")},
        };
    }
    // And real ones of the same kinds.
    QList<QPair<QString, QByteArray>> good{{QStringLiteral("a PNG with eight texts"), withTexts(8, 300)}, {QStringLiteral("a PNG of nine megapixels"), png(3000, Qt::red)}};
    if (svgToo)
        good << qMakePair(QStringLiteral("an SVG with a photo in it"), light);

    PictureReader::minute = 0;   // no limit for all of them together yet
    QStringList wrong, drawn;
    int longest = 0;
    for (const auto &[what, bytes] : heavy + newer) {
        QElapsedTimer clock;
        clock.start();
        const QString path = file(QStringLiteral("heavy"), bytes);
        if (!inTime(what, [&]() { return Plaatjes::fromPath(path, QSize(96, 96)); }).isNull())
            (newer.contains(qMakePair(what, bytes)) ? drawn : wrong) << what;
        longest = qMax(longest, int(clock.elapsed()));
        if (what.endsWith(QStringLiteral("from a pipe")) && clock.elapsed() > 2500)   // refused for what it says, not after waiting for the pipe
            wrong << what + QStringLiteral(" (%1 ms)").arg(clock.elapsed());
        for (const auto &[name, next] : good) {   // and then another icon
            const QImage icon = Plaatjes::fromPath(file(QStringLiteral("good"), next), QSize(48, 48));
            if (qMax(icon.width(), icon.height()) < 20 || !isRed(icon))
                wrong << what + QStringLiteral(", then ") + name;
        }
    }
    klopt(wrong.isEmpty(), QStringLiteral("%1 icons that are too much work do not stop the shell, and the next icon is there (at most %2 ms; %3)")
                               .arg(heavy.size() + newer.size()).arg(longest).arg(wrong.join(QStringLiteral(" | "))));
    if (!drawn.isEmpty())
        std::printf("(this Qt draws these at once: %s)\n", qPrintable(drawn.join(QStringLiteral(", "))));
    const QByteArray &large = heavy.at(1).second;   // the reader works on this one until its time is over
    klopt(inTime(QStringLiteral("as bytes"), [&]() { return Plaatjes::uitBytes(large); }).isNull() && isRed(Plaatjes::uitBytes(good.last().second)),
          "the same for an icon that comes as bytes");
    QElapsedTimer clock;
    clock.start();
    klopt(Plaatjes::uitBytes(large).isNull() && clock.elapsed() < 250, QStringLiteral("the same icon once more: known (%1 ms)").arg(clock.elapsed()));
    if (tiffToo) {
        const QImage grey = Plaatjes::uitBytes(tiff(64, 1));
        klopt(grey.size() == QSize(64, 64) && grey.pixelColor(30, 30) == QColor(128, 128, 128), "a TIFF as an icon: read");
    }
    // An app that sends another one every time.
    PictureReader::minute = 60 * 1000;
    clock.start();
    for (int i = 1; i <= 20; ++i)
        Plaatjes::uitBytes(withTexts(400 + i, 8200 * 1000));
    klopt(Plaatjes::uitBytes(good.first().second).isNull() && !Plaatjes::uitBytes(photo).isNull(),
          QStringLiteral("twenty different ones: after two seconds of these the shell reads only the ordinary icons (%1 ms)").arg(clock.elapsed()));
    PictureReader::minute = 0;
    klopt(isRed(Plaatjes::uitBytes(good.first().second)), "... until the minute is over");

    // The wallpaper, or the picture on a card. QML reads these in another thread.
    const auto photoOf = [&](const QString &what, const QByteArray &bytes, const QSize &size) {
        const QString path = file(QStringLiteral("photo"), bytes);
        QImage picture;
        inTime(what, [&]() {
            std::thread([&]() { picture = Plaatjes::photo(path, size); }).join();
            return picture;
        });
        return picture;
    };
    wrong.clear();
    for (const auto &[what, bytes] : good) {
        const QImage picture = photoOf(what, bytes, QSize(300, 200));
        // An SVG fills it, the large one is made smaller, the small one stays small.
        const int side = what.startsWith(QStringLiteral("a PNG with")) ? 20 : 300;
        if (picture.size() != QSize(side, side) || !isRed(picture) || picture.hasAlphaChannel() != QImage::fromData(bytes).hasAlphaChannel())
            wrong << QStringLiteral("%1 (%2 x %3)").arg(what).arg(picture.width()).arg(picture.height());
    }
    klopt(wrong.isEmpty(), QStringLiteral("photos of these kinds are read, an SVG as large as the screen: ") + wrong.join(QStringLiteral(" | ")));
#ifndef __SANITIZE_ADDRESS__   // (there is no limit on the memory then)
    klopt(photoOf(heavy.first().first, heavy.first().second, QSize(300, 200)).isNull(), "a photo that asks for too much memory: not read");
#endif
    QStringList skipped;
    if (!svgToo)
        skipped << QStringLiteral("svg");
    if (!tiffToo)
        skipped << QStringLiteral("tiff");
    // The rest of what can be a lot of work: these are too complicated to make here. By their first bytes.
    for (const auto &[kind, head] : QList<QPair<QByteArray, QByteArray>>{{"heic", "00000018667479706865696300000000" "6d69663168656963"},
                                                                       {"avif", "00000018667479706176696600000000" "6d69663161766966"}, {"jxl", "ff0a"}}) {
        if (!known.contains(kind))
            skipped << QString::fromLatin1(kind);
        else
            klopt(kindOf(QByteArray::fromHex(head) + QByteArray(200, '\0')) == Plaatjes::Kind::Heavy, QString::fromLatin1(kind) + QStringLiteral(": not read by the shell itself"));
    }
    if (!skipped.isEmpty())
        std::printf("(this Qt has no reader for these, so they are not tested: %s)\n", qPrintable(skipped.join(QStringLiteral(", "))));
}

int main(int argc, char *argv[])
{
    if (PictureReader::isReader(argc, argv))   // the process that reads what can be a lot of work is the same program
        return PictureReader::run(argc, argv);
    // Alles in een tijdelijke map: instellingen (XDG_CONFIG_HOME, en /etc/xdg via XDG_CONFIG_DIRS), apps
    // (XDG_DATA_DIRS/applications) en een nep-kwriteconfig6 die opschrijft wat hij moest doen.
    QTemporaryDir tmp;
    const QString T = tmp.path();
    qputenv("XDG_CONFIG_HOME", (T + QStringLiteral("/config")).toUtf8());
    qputenv("XDG_CONFIG_DIRS", (T + QStringLiteral("/etc-xdg")).toUtf8());
    qputenv("XDG_DATA_HOME", (T + QStringLiteral("/data")).toUtf8());
    qputenv("XDG_DATA_DIRS", (T + QStringLiteral("/share")).toUtf8());
    qputenv("PATH", (T + QStringLiteral("/bin:") + qEnvironmentVariable("PATH")).toUtf8());
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QDir().mkpath(T + QStringLiteral("/config"));
    schrijf(T + QStringLiteral("/bin/kwriteconfig6"),
            QStringLiteral("#!/bin/sh\necho \"$*\" >> '%1/kw.log'\n").arg(T).toUtf8());
    QFile::setPermissions(T + QStringLiteral("/bin/kwriteconfig6"), QFileDevice::ReadOwner | QFileDevice::ExeOwner);
    // WirePlumber's rule for the sounds of notifications, as pw-metadata reads and writes it.
    qputenv("XDG_STATE_HOME", (T + QStringLiteral("/state")).toUtf8());
    schrijf(T + QStringLiteral("/bin/pw-metadata"),
            "#!/bin/sh\necho 'Found \"route-settings\" metadata 41'\n"
            "if [ -n \"$5\" ]; then echo \"$5\" >'" + T.toUtf8() + "/rule'; echo \"set property: id:0 key:$4 value:$5 type:$6\"\n"
            "elif [ -s '" + T.toUtf8() + "/rule' ]; then echo \"update: id:0 key:'$4' value:'$(cat '" + T.toUtf8()
            + "/rule')' type:'Spa:String:JSON'\"; fi\n");
    QFile::setPermissions(T + QStringLiteral("/bin/pw-metadata"), QFileDevice::ReadOwner | QFileDevice::ExeOwner);
    const auto sounds = [&](bool muted) {
        const QString rule = QStringLiteral("{\"mute\":%1}").arg(muted ? QLatin1String("true") : QLatin1String("false"));
        return wacht([&]() { return log(T + QStringLiteral("/rule")).trimmed() == rule; });
    };
    schrijf(T + QStringLiteral("/share/applications/org.example.App.desktop"),
            "[Desktop Entry]\nType=Application\nName=Example\nName[nl]=Voorbeeld\nIcon=org.example.App\nExec=x\n");
    schrijf(T + QStringLiteral("/share/applications/org.example.Stil.desktop"),
            "[Desktop Entry]\nType=Application\nName=Stil\nIcon=stil\nExec=x\n");
    schrijf(T + QStringLiteral("/share/applications/org.example.Verborgen.desktop"),
            "[Desktop Entry]\nType=Application\nName=Verborgen\nNoDisplay=true\nExec=x\n");
    schrijf(T + QStringLiteral("/share/applications/org.example.Dnd.desktop"),
            "[Desktop Entry]\nType=Application\nName=Dnd\nExec=x\n");
    // De standaard van BugOS/KDE (/etc/xdg/plasmanotifyrc): deze app mag ook bij 'niet storen'.
    schrijf(T + QStringLiteral("/etc-xdg/plasmanotifyrc"),
            "[Applications][org.example.Dnd]\nShowPopupsInDndMode=true\n\n[Services][kded_stil]\nShowPopups=false\n");
    // meldingen-test english: only the shell's own words, on an English computer (a program has one language).
    const bool english = argc > 1 && qstrcmp(argv[1], "english") == 0;
    QLocale::setDefault(english ? QLocale(QLocale::English, QLocale::UnitedStates) : QLocale(QLocale::Dutch, QLocale::Netherlands));

    QGuiApplication app(argc, argv);
    {
        Meldingen own;
        const QString words = ownWords(own);
        klopt(words == (english
                  ? QStringLiteral("Notifications were paused | 1 notification came in. You can find it under the bell. | "
                                   "Notifications were paused | 2 notifications came in. You can find them under the bell. | "
                                   "Wi-Fi off | Sleep and locking are paused | Sound off | Best performance")
                  : QStringLiteral("Meldingen stonden even stil | Er kwam 1 melding binnen. Je vindt hem onder de bel. | "
                                   "Meldingen stonden even stil | Er kwamen 2 meldingen binnen. Je vindt ze onder de bel. | "
                                   "Wifi uit | Slaapstand en vergrendelen staan even uit | Geluid uit | Beste prestaties")),
              QStringLiteral("the shell's own words in %1: %2").arg(english ? QStringLiteral("English") : QStringLiteral("Dutch"), words));
        if (english)
            return fouten == 0 ? 0 : 1;
    }
    qDBusRegisterMetaType<Pictogram>();
    qDBusRegisterMetaType<RawPicture>();
    qDBusRegisterMetaType<QList<QVariantMap>>();
    QDBusConnection schilBus = QDBusConnection::sessionBus();
    QDBusConnection appBus = QDBusConnection::connectToBus(QDBusConnection::SessionBus, QStringLiteral("nep-app"));
    // Als pointer: de verbinding gaat pas echt dicht als er geen QDBusConnection meer naar wijst (zie verderop).
    auto *anderBus = new QDBusConnection(QDBusConnection::connectToBus(QDBusConnection::SessionBus, QStringLiteral("ander")));
    klopt(schilBus.isConnected() && appBus.isConnected() && anderBus->isConnected(), "drie verbindingen met de (eigen) sessiebus");

    Meldingen meldingen;
    PortaalMeldingen portaal(&meldingen);
    klopt(meldingen.aanmelden() && portaal.aanmelden(), "de meldingendienst en de portaal-achterkant melden zich aan");
    klopt(wacht([&]() { return schilBus.interface()->isServiceRegistered(PORTAAL).value(); }),
          "de naam org.freedesktop.impl.portal.desktop.plasmanotify (van plasmashell) is nu van de schil");

    Luisteraar luister;
    appBus.connect(QString(), PORTAAL_PAD, PORTAAL_IF, QStringLiteral("ActionInvoked"), &luister,
                   SLOT(portaalActie(QString, QString, QString, QDBusMessage)));
    appBus.connect(QString(), FDO_PAD, FDO, QStringLiteral("NotificationClosed"), &luister, SLOT(dicht(uint, uint)));
    appBus.connect(QString(), FDO_PAD, FDO, QStringLiteral("ActionInvoked"), &luister, SLOT(fdoActie(uint, QString)));
    appBus.connect(QString(), FDO_PAD, FDO, QStringLiteral("ActivationToken"), &luister, SLOT(token(uint, QString)));
    NepApp nepApp;
    appBus.registerObject(QStringLiteral("/org/example/App"), &nepApp, QDBusConnection::ExportScriptableSlots);
    appBus.registerService(QStringLiteral("org.example.App"));

    // ----------------------------------------------------------------------------------------- het portaal
    const QDBusMessage versie = roep(appBus, PORTAAL, PORTAAL_PAD, QStringLiteral("org.freedesktop.DBus.Properties"),
                                     QStringLiteral("Get"), {PORTAAL_IF, QStringLiteral("version")});
    klopt(versie.type() == QDBusMessage::ReplyMessage
              && versie.arguments().value(0).value<QDBusVariant>().variant().toUInt() == 2,
          "portaal: version = 2 (de versie die xdg-desktop-portal 1.22 beschrijft)");
    const QDBusMessage opties = roep(appBus, PORTAAL, PORTAAL_PAD, QStringLiteral("org.freedesktop.DBus.Properties"),
                                     QStringLiteral("Get"), {PORTAAL_IF, QStringLiteral("SupportedOptions")});
    klopt(opties.type() == QDBusMessage::ReplyMessage, "portaal: SupportedOptions is te lezen");

    QVariantMap n1{{QStringLiteral("title"), QStringLiteral("Download klaar")},
                   {QStringLiteral("body"), QStringLiteral("a < b & c\nregel 2")},
                   {QStringLiteral("icon"), pictogram(QStringLiteral("themed"),
                                                      QStringList{QStringLiteral("../../etc/passwd"),
                                                                  QStringLiteral("document-save")})},
                   {QStringLiteral("default-action"), QStringLiteral("app.toon")},
                   // Zoals het portaal het doorgeeft: het doel zelf als waarde in de a{sv} (één keer ingepakt).
                   {QStringLiteral("default-action-target"), 42},
                   {QStringLiteral("buttons"),
                    knoppen({{{QStringLiteral("label"), QStringLiteral("Openen")},
                              {QStringLiteral("action"), QStringLiteral("open")},
                              {QStringLiteral("target"), QStringLiteral("rapport.pdf")}},
                             {{QStringLiteral("action"), QStringLiteral("alarm")},
                              {QStringLiteral("purpose"), QStringLiteral("system.custom-alert")}}})}};
    QDBusMessage r = roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
                          {QStringLiteral("org.example.App"), QStringLiteral("n1"), n1});
    klopt(r.type() == QDBusMessage::ReplyMessage, "portaal: AddNotification lukt");
    const uint id1 = laatsteId(meldingen);
    const QVariantMap k1 = kaartje(meldingen, id1);
    klopt(k1.value(QStringLiteral("app")).toString() == QLatin1String("Voorbeeld")
              && k1.value(QStringLiteral("kop")).toString() == QLatin1String("Download klaar"),
          QStringLiteral("portaal: een BugOS-kaartje met de naam van de app uit zijn .desktop-bestand (%1)")
              .arg(k1.value(QStringLiteral("app")).toString()));
    klopt(k1.value(QStringLiteral("tekst")).toString() == QLatin1String("a &lt; b &amp; c<br>regel 2"),
          QStringLiteral("portaal: gewone tekst blijft gewone tekst ('<' wordt geen opmaak) (%1)")
              .arg(k1.value(QStringLiteral("tekst")).toString()));
    klopt(k1.value(QStringLiteral("icoon")).toString() == QLatin1String("document-save"),
          QStringLiteral("portaal: pictogram uit het thema; een 'naam' die een pad is telt niet (%1)")
              .arg(k1.value(QStringLiteral("icoon")).toString()));
    const QVariantList kn = k1.value(QStringLiteral("knoppen")).toList();
    klopt(kn.size() == 1 && kn.first().toMap().value(QStringLiteral("tekst")).toString() == QLatin1String("Openen")
              && k1.value(QStringLiteral("standaard")).toBool(),
          "portaal: de knop met tekst staat erop, een knop zonder tekst (alleen een 'purpose') niet");
    klopt(!kaartje(meldingen, id1, true).isEmpty(), "portaal: de melding staat ook in het meldingencentrum");

    meldingen.actie(id1, kn.first().toMap().value(QStringLiteral("sleutel")).toString());
    wacht([&]() { return !luister.portaal.isEmpty(); });
    klopt(luister.portaal.value(0) == QStringList({QStringLiteral("org.example.App"), QStringLiteral("n1"),
                                                   QStringLiteral("open"), QStringLiteral("rapport.pdf")}),
          QStringLiteral("portaal: een knop gaat terug als ActionInvoked(app, id, actie, [doel, ...]) (%1)")
              .arg(luister.portaal.value(0).join(QLatin1Char('|'))));
    klopt(luister.parameters.value(0).size() == 2, "portaal: met het doel en de platformgegevens (twee waarden, zoals KDE)");
    klopt(kaartje(meldingen, id1).isEmpty() && kaartje(meldingen, id1, true).isEmpty() && luister.fdoActies.isEmpty(),
          "portaal: na de klik is het kaartje weg (en notify-send-apps hoorden niets)");

    // Klikken op het kaartje: de standaard-actie 'app.toon' gaat rechtstreeks naar de app (ActivateAction).
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("org.example.App"), QStringLiteral("n2"), n1});
    const uint id2 = laatsteId(meldingen);
    meldingen.actie(id2, QStringLiteral("default"));
    wacht([&]() { return !nepApp.acties.isEmpty(); });
    klopt(nepApp.acties == QStringList{QStringLiteral("toon")} && uitpakken(nepApp.doelen.value(0)).toInt() == 42,
          "portaal: een actie 'app.toon' gaat rechtstreeks naar de app (org.freedesktop.Application.ActivateAction)");
    // Zonder standaard-actie: klikken opent de app (Activate), zoals in GNOME.
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("org.example.App"), QStringLiteral("n3"),
          QVariantMap{{QStringLiteral("title"), QStringLiteral("Zonder actie")}}});
    meldingen.actie(laatsteId(meldingen), QStringLiteral("default"));
    klopt(wacht([&]() { return nepApp.geactiveerd == 1; }), "portaal: zonder standaard-actie opent een klik de app (Activate)");

    // Een pictogram als bytes (versie 1) en als open bestand (versie 2: memfd, zoals het portaal stuurt).
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("org.example.App"), QStringLiteral("bytes"),
          QVariantMap{{QStringLiteral("title"), QStringLiteral("Bytes")},
                      {QStringLiteral("icon"), pictogram(QStringLiteral("bytes"), png(48, Qt::red))}}});
    const QString icoonBytes = kaartje(meldingen, laatsteId(meldingen)).value(QStringLiteral("icoon")).toString();
    klopt(Plaatjes::isPlaatje(icoonBytes) && Plaatjes::haal(icoonBytes).width() == 48,
          QStringLiteral("portaal: een pictogram als bytes wordt een beeld in het geheugen (%1)").arg(icoonBytes));
    const QString appIcon = kaartje(meldingen, laatsteId(meldingen), true).value(QStringLiteral("appIcon")).toString();
    klopt(appIcon == QLatin1String("org.example.App"), QStringLiteral("portal: under the bell the app keeps its own icon (%1)").arg(appIcon));
    const int fd = memfd_create("bugos-test-icoon", MFD_ALLOW_SEALING);
    const QByteArray groen = png(64, Qt::green);
    const bool geschreven = fd >= 0 && write(fd, groen.constData(), size_t(groen.size())) == groen.size();
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("org.example.App"), QStringLiteral("fd"),
          QVariantMap{{QStringLiteral("title"), QStringLiteral("Bestand")},
                      {QStringLiteral("icon"), pictogram(QStringLiteral("file-descriptor"),
                                                         QVariant::fromValue(QDBusUnixFileDescriptor(fd)))}}});
    if (fd >= 0)
        close(fd);
    const QString icoonFd = kaartje(meldingen, laatsteId(meldingen)).value(QStringLiteral("icoon")).toString();
    const QImage beeldFd = Plaatjes::haal(icoonFd);
    klopt(geschreven && Plaatjes::isPlaatje(icoonFd) && beeldFd.width() == 64 && beeldFd.pixelColor(10, 10) == QColor(Qt::green),
          QStringLiteral("portaal: een pictogram als open bestand (memfd) wordt vanaf het begin gelezen (%1)").arg(icoonFd));
    klopt(Plaatjes::uitBytes(QByteArray(10, 'x')).isNull() && Plaatjes::uitBytes(QByteArray()).isNull(),
          "portaal: geen beeld (rommel): geen pictogram, en niets loopt vast");

    // Intrekken, bijwerken, en 'show-as-new'.
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("RemoveNotification"),
         {QStringLiteral("org.example.App"), QStringLiteral("fd")});
    klopt(kaartje(meldingen, laatsteId(meldingen)).value(QStringLiteral("kop")).toString() != QLatin1String("Bestand"),
          "portaal: RemoveNotification trekt het kaartje in");
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("org.example.App"), QStringLiteral("bij"), QVariantMap{{QStringLiteral("title"), QStringLiteral("10%")}}});
    const uint idBij = laatsteId(meldingen);
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("org.example.App"), QStringLiteral("bij"), QVariantMap{{QStringLiteral("title"), QStringLiteral("90%")}}});
    int keerInCentrum = 0;
    for (const QVariant &v : meldingen.geschiedenis())
        keerInCentrum += v.toMap().value(QStringLiteral("kop")).toString().endsWith(QLatin1Char('%')) ? 1 : 0;
    klopt(laatsteId(meldingen) == idBij && kaartje(meldingen, idBij).value(QStringLiteral("kop")).toString() == QLatin1String("90%")
              && keerInCentrum == 1,
          "portaal: dezelfde id nog een keer werkt hetzelfde kaartje bij (ook maar één keer in het meldingencentrum)");
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("org.example.App"), QStringLiteral("bij"),
          QVariantMap{{QStringLiteral("title"), QStringLiteral("Klaar")},
                      {QStringLiteral("display-hint"), QStringList{QStringLiteral("show-as-new")}}}});
    klopt(laatsteId(meldingen) != idBij && kaartje(meldingen, idBij).isEmpty(), "portaal: 'show-as-new' maakt een nieuw kaartje");
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("org.example.App"), QStringLiteral("dringend"),
          QVariantMap{{QStringLiteral("title"), QStringLiteral("Wekker")}, {QStringLiteral("priority"), QStringLiteral("urgent")}}});
    klopt(kaartje(meldingen, laatsteId(meldingen)).value(QStringLiteral("dringend")).toBool(),
          "portaal: priority 'urgent' is een dringend kaartje (blijft staan, ook bij niet storen)");
    // Een notify-send-app kan geen kaartje van het portaal wegklikken (CloseNotification op een geraden nummer).
    const uint idPortaal = laatsteId(meldingen);
    roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("CloseNotification"), {idPortaal});
    klopt(!kaartje(meldingen, idPortaal).isEmpty(), "CloseNotification sluit geen kaartje van het portaal");
    meldingen.trekIn(idPortaal);

    // ------------------------------------------------------------------------- notify-send-apps: de regels
    auto notify = [&](const QString &app, const QString &icoon, const QString &kop, const QString &tekst,
                      const QVariantMap &hints) {
        const QDBusMessage a = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Notify"),
                                    {app, 0u, icoon, kop, tekst, QStringList(), hints, 5000});
        return a.arguments().value(0).toUInt();
    };
    // More than five cards at once: the oldest goes, but not one that waits for you (B217).
    const uint waits = notify(QStringLiteral("Power"), QString(), QStringLiteral("Battery almost empty"), QString(),
                              {{QStringLiteral("urgency"), QVariant::fromValue(uchar(2))}});
    QList<uint> many;
    for (int i = 0; i < 6; ++i)
        many << notify(QStringLiteral("Chat"), QString(), QStringLiteral("Message %1").arg(i), QString(), {});
    klopt(!kaartje(meldingen, waits).isEmpty() && kaartje(meldingen, many.at(0)).isEmpty() && kaartje(meldingen, many.at(1)).isEmpty()
              && !kaartje(meldingen, many.at(2)).isEmpty() && !kaartje(meldingen, many.at(5)).isEmpty() && meldingen.lijst().size() == 5,
          "six messages after an urgent one: the urgent card stays, the oldest messages go to the notification centre");
    meldingen.trekIn(waits);
    for (const uint id : many)
        meldingen.trekIn(id);
    // Jouw keuze in Instellingen > Meldingen: deze app geen kaartjes (wel in het centrum), die ook niet in het centrum.
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"),
            "[Applications][org.example.Stil]\nShowPopups=false\n\n[Applications][org.example.Weg]\nShowInHistory=false\n");
    luister.gesloten.clear();
    const uint stil = notify(QStringLiteral("Stil"), QString(), QStringLiteral("Psst"), QString(),
                             {{QStringLiteral("desktop-entry"), QStringLiteral("org.example.Stil")}});
    wacht([&]() { return luister.gesloten.contains(qMakePair(stil, 1u)); });   // the ones above can still come in
    klopt(kaartje(meldingen, stil).isEmpty() && !kaartje(meldingen, stil, true).isEmpty()
              && luister.gesloten.contains(qMakePair(stil, 1u)),
          "jouw keuze (ShowPopups=false): geen kaartje, wel in het meldingencentrum; de app hoort 'vervallen'");
    const uint weg = notify(QStringLiteral("Weg"), QString(), QStringLiteral("Niet bewaren"), QString(),
                            {{QStringLiteral("desktop-entry"), QStringLiteral("org.example.Weg.desktop")}});
    klopt(!kaartje(meldingen, weg).isEmpty() && kaartje(meldingen, weg, true).isEmpty(),
          "jouw keuze (ShowInHistory=false, desktop-entry met .desktop): wel een kaartje, niet in het centrum");
    // KDE-dienst uitgezet in /etc/xdg ([Services][kded_stil]).
    const uint dienst = notify(QStringLiteral("Iets"), QString(), QStringLiteral("Dienst"), QString(),
                               {{QStringLiteral("x-kde-appname"), QStringLiteral("kded_stil")}});
    klopt(kaartje(meldingen, dienst).isEmpty(), "de standaard in /etc/xdg geldt ook ([Services][dienst] ShowPopups=false)");
    // B208: the service itself says whether do not disturb is on, for the bell next to the clock: when it starts, when another
    // program changes it (the quick menu, Settings, Game mode), and when its time is over.
    const auto dndOn = [](const Meldingen &m) { return m.property("doNotDisturb").toBool(); };
    klopt(!dndOn(meldingen), "do not disturb: off without a time in plasmanotifyrc");
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\n");
    klopt(wacht([&]() { return dndOn(meldingen); }), "do not disturb: another program turns it on: the shell sees it at once");
    klopt(dndOn(Meldingen()), "do not disturb: still on when you sign in: known from the start");
    QFile::remove(T + QStringLiteral("/config/plasmanotifyrc"));
    klopt(wacht([&]() { return !dndOn(meldingen); }), "do not disturb: turned off again (the file is gone)");
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"),
            "[DoNotDisturb]\nUntil=" + QDateTime::currentDateTime().addSecs(3).toString(QStringLiteral("yyyy,M,d,H,m,s")).toUtf8() + "\n");
    const bool startedWithTime = wacht([&]() { return dndOn(meldingen); });
    klopt(startedWithTime && wacht([&]() { return !dndOn(meldingen); }, 6000),
          "do not disturb with an end time: off by itself when the time is over");
    // Niet storen, maar deze app mag (ShowPopupsInDndMode=true in /etc/xdg); een andere niet.
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\n");
    const uint dnd = notify(QStringLiteral("Dnd"), QString(), QStringLiteral("Mag"), QString(),
                            {{QStringLiteral("desktop-entry"), QStringLiteral("org.example.Dnd")}});
    const uint nietDnd = notify(QStringLiteral("Ander"), QString(), QStringLiteral("Mag niet"), QString(), {});
    klopt(!kaartje(meldingen, dnd).isEmpty() && kaartje(meldingen, nietDnd).isEmpty(),
          "niet storen: geen kaartjes, behalve van een app die het mag (ShowPopupsInDndMode, /etc/xdg)");
    // Priority notifications (Settings > Notifications): incoming calls show through do not disturb by default
    // (BugOSPriorityCalls, Windows' "Show incoming calls"); turned off, they are quiet too.
    const QVariantMap callHints{{QStringLiteral("category"), QStringLiteral("call.incoming")}};
    const uint callWithoutGameMode = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Anna calls"), QString(), callHints);
    klopt(!kaartje(meldingen, callWithoutGameMode).isEmpty(),
          "do not disturb: an incoming call shows (priority notifications: calls are on by default)");
    meldingen.trekIn(callWithoutGameMode);
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\nBugOSPriorityCalls=false\n");
    const uint callPriorityOff = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Anna calls"), QString(), callHints);
    klopt(kaartje(meldingen, callPriorityOff).isEmpty(),
          "do not disturb with priority calls off (BugOSPriorityCalls=false): an incoming call is quiet");
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\nBugOSAllowCalls=false\n");
    const uint callGameModeOff = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Anna calls"), QString(), callHints);
    klopt(kaartje(meldingen, callGameModeOff).isEmpty(),
          "game mode with 'Let calls through' off (BugOSAllowCalls=false): its choice wins over the priority default");
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\n");

    // Discord: its ringing call is an ordinary notification (no category). From Discord (desktop entry, the app name,
    // or the portal) and saying it rings, it counts as an incoming call; a Discord message does not, and another
    // app's text about a call does not either.
    const uint discordCall = notify(QStringLiteral("Discord"), QString(), QStringLiteral("Anna"), QStringLiteral("Incoming Call"),
                                    {{QStringLiteral("desktop-entry"), QStringLiteral("com.discordapp.Discord")}});
    const uint discordByName = notify(QStringLiteral("Discord"), QString(), QStringLiteral("Bram is calling you"), QString(), {});
    const uint discordMessage = notify(QStringLiteral("Discord"), QString(), QStringLiteral("Anna"), QStringLiteral("gg wp"),
                                       {{QStringLiteral("desktop-entry"), QStringLiteral("com.discordapp.Discord")}});
    const uint otherCallText = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Incoming call"), QString(), {});
    klopt(!kaartje(meldingen, discordCall).isEmpty() && !kaartje(meldingen, discordByName).isEmpty(),
          "do not disturb: Discord's ringing call shows (desktop entry com.discordapp.Discord, or the name Discord)");
    klopt(kaartje(meldingen, discordMessage).isEmpty() && kaartje(meldingen, otherCallText).isEmpty(),
          "do not disturb: a Discord message, and another app's text about a call, stay quiet");
    meldingen.trekIn(discordCall);
    meldingen.trekIn(discordByName);
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("com.discordapp.Discord"), QStringLiteral("ring"),
          QVariantMap{{QStringLiteral("title"), QStringLiteral("Incoming Call")},
                      {QStringLiteral("body"), QStringLiteral("Cas")}}});
    klopt(kaartje(meldingen, laatsteId(meldingen)).value(QStringLiteral("kop")).toString() == QLatin1String("Incoming Call"),
          "do not disturb: Discord's ringing call through the portal (Flatpak) shows too");
    meldingen.trekIn(laatsteId(meldingen));
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\nBugOSPriorityCalls=false\n");
    const uint discordOff = notify(QStringLiteral("Discord"), QString(), QStringLiteral("Anna"), QStringLiteral("Incoming Call"),
                                   {{QStringLiteral("desktop-entry"), QStringLiteral("com.discordapp.Discord")}});
    klopt(kaartje(meldingen, discordOff).isEmpty(), "priority calls off: Discord's ringing call is quiet too");
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"),
            "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\nBugOSAllowCalls=true\nBugOSPriorityCalls=false\n");
    const uint discordGameMode = notify(QStringLiteral("Discord"), QString(), QStringLiteral("Anna"), QStringLiteral("Incoming Call"),
                                        {{QStringLiteral("desktop-entry"), QStringLiteral("discord")}});
    klopt(!kaartje(meldingen, discordGameMode).isEmpty(),
          "game mode's 'Let calls through' (BugOSAllowCalls=true) lets Discord's call through, whatever the priority list");
    meldingen.trekIn(discordGameMode);

    // Reminders: 'alarm.ringing', and KDE's calendar reminder service without a category, show by default.
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\n");
    const uint reminder = notify(QStringLiteral("Calendar"), QString(), QStringLiteral("Dentist"), QString(),
                                 {{QStringLiteral("category"), QStringLiteral("alarm.ringing")}});
    const uint kdeReminder = notify(QStringLiteral("Reminders"), QString(), QStringLiteral("Meeting"), QString(),
                                    {{QStringLiteral("x-kde-appname"), QStringLiteral("kalendarac")}});
    klopt(!kaartje(meldingen, reminder).isEmpty() && !kaartje(meldingen, kdeReminder).isEmpty(),
          "do not disturb: reminders show (priority notifications: reminders are on by default)");
    meldingen.trekIn(reminder);
    meldingen.trekIn(kdeReminder);
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\nBugOSPriorityReminders=false\n");
    const uint reminderOff = notify(QStringLiteral("Calendar"), QString(), QStringLiteral("Dentist"), QString(),
                                    {{QStringLiteral("category"), QStringLiteral("alarm.ringing")}});
    klopt(kaartje(meldingen, reminderOff).isEmpty(), "priority reminders off (BugOSPriorityReminders=false): quiet");
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\n");
    // Captures: "Clip saved" (category x-bugos.capture) is on the same allow-list and always shows.
    const QVariantMap captureHints{{QStringLiteral("category"), QStringLiteral("x-bugos.capture")},
                                   {QStringLiteral("desktop-entry"), QStringLiteral("bugos-captures")},
                                   {QStringLiteral("urgency"), QVariant::fromValue(uchar(0))}};
    const uint clip = notify(QStringLiteral("Captures"), QString(), QStringLiteral("Clip saved"), QStringLiteral("Last 30 seconds"),
                             captureHints);
    const uint otherCategory = notify(QStringLiteral("Chat"), QString(), QStringLiteral("x-bugos.capturex"), QString(),
                                      {{QStringLiteral("category"), QStringLiteral("x-bugos.capturex")}});
    klopt(!kaartje(meldingen, clip).isEmpty() && kaartje(meldingen, otherCategory).isEmpty(),
          "do not disturb: 'Clip saved' (x-bugos.capture) shows; a look-alike category does not");
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\nBugOSAllowCalls=true\n");
    const uint call = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Anna calls"), QString(), callHints);
    const uint message = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Anna: hi"), QString(),
                                {{QStringLiteral("category"), QStringLiteral("im.received")}});
    const uint missed = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Missed call"), QString(),
                               {{QStringLiteral("category"), QStringLiteral("call.unanswered")}});
    klopt(!kaartje(meldingen, call).isEmpty() && kaartje(meldingen, message).isEmpty() && kaartje(meldingen, missed).isEmpty(),
          "game mode (BugOSAllowCalls): an incoming call shows; a message and a missed call stay quiet");
    roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"),
         {QStringLiteral("org.example.Chat"), QStringLiteral("call"),
          QVariantMap{{QStringLiteral("title"), QStringLiteral("Bram calls")},
                      {QStringLiteral("category"), QStringLiteral("call.incoming")}}});
    const QVariantMap portalCall = kaartje(meldingen, laatsteId(meldingen));
    klopt(portalCall.value(QStringLiteral("kop")).toString() == QLatin1String("Bram calls"),
          "game mode (BugOSAllowCalls): an incoming call from a Flatpak app (portal, category) shows too");
    meldingen.trekIn(laatsteId(meldingen));
    QFile::remove(T + QStringLiteral("/config/plasmanotifyrc"));

    // KDE-diensten krijgen een BugOS-naam en -pictogram; KDE's vraag om te doneren komt er niet door.
    const uint kde = notify(QStringLiteral("Device Notifier"), QStringLiteral("device-notifier"),
                            QStringLiteral("USB-stick"), QString(),
                            {{QStringLiteral("x-kde-appname"), QStringLiteral("devicenotifications")}});
    klopt(kaartje(meldingen, kde).value(QStringLiteral("app")).toString() == QLatin1String("Apparaten")
              && kaartje(meldingen, kde).value(QStringLiteral("icoon")).toString() == QLatin1String("drive-removable-media-usb"),
          QStringLiteral("KDE-dienst 'Device Notifier' heet hier 'Apparaten', met een BugOS-pictogram (%1, %2)")
              .arg(kaartje(meldingen, kde).value(QStringLiteral("app")).toString(),
                   kaartje(meldingen, kde).value(QStringLiteral("icoon")).toString()));
    const uint plasma = notify(QStringLiteral("Power Management"), QStringLiteral("kde-symbolic"),
                               QStringLiteral("Batterij"), QString(), {});
    klopt(kaartje(meldingen, plasma).value(QStringLiteral("app")).toString() == QLatin1String("Batterij en energie")
              && kaartje(meldingen, plasma).value(QStringLiteral("icoon")).toString() == QLatin1String("bugos-logo"),
          "ook zonder x-kde-appname (op de Engelse naam), en het KDE-logo wordt het BugOS-logo");
    const uint donatie = notify(QStringLiteral("Request for Donation"), QStringLiteral("kde-symbolic"),
                                QStringLiteral("Donate to KDE"), QString(),
                                {{QStringLiteral("x-kde-appname"), QStringLiteral("donationmessage")}});
    klopt(kaartje(meldingen, donatie).isEmpty() && kaartje(meldingen, donatie, true).isEmpty(),
          "KDE's jaarlijkse vraag om te doneren: geen kaartje en niet in het meldingencentrum");
    // Geen plaatjes van internet en geen javascript-links in de tekst; gewone opmaak blijft.
    const uint opmaak = notify(QStringLiteral("App"), QString(), QStringLiteral("Opmaak"),
                               QStringLiteral("<b>vet</b> <img src='https://volger.example/p.png'>tekst "
                                              "<a href=\"javascript:alert(1)\">klik</a> <a href='https://bugos.nl'>site</a> "
                                              "<img src=x"),
                               {});
    const QString tekst = kaartje(meldingen, opmaak).value(QStringLiteral("tekst")).toString();
    klopt(tekst == QLatin1String("<b>vet</b> tekst <a>klik</a> <a href=\"https://bugos.nl\">site</a> &lt;img src=x"),
          QStringLiteral("opmaak: geen plaatje van internet, geen javascript-link, een halve tag wordt tekst (%1)").arg(tekst));
    // What an app sends as text is shown as text: the card's markup leaves out an '&' that it does not know, with the letters
    // behind it, and shows a line break as a space.
    const QList<QPair<const char *, const char *>> texts{
        {"Tom&Jerry.mkv", "Tom&amp;Jerry.mkv"},
        {"Q&A, AT&T & more: https://example.com/?page=2&lang=nl;&", "Q&amp;A, AT&amp;T &amp; more: https://example.com/?page=2&amp;lang=nl;&amp;"},
        {"&<b>Tom</b>&", "&amp;<b>Tom</b>&amp;"},
        // What an app wrote as markup stays what it is; the card knows only these five names.
        {"Tom &amp; Jerry &lt;3 &quot;x&quot;&nbsp;&gt;", "Tom &amp; Jerry &lt;3 &quot;x&quot;&nbsp;&gt;"},
        {"Anna&apos;s, Anna&#39;s, Anna&#x27;s caf&#233; &#x1F600;", "Anna's, Anna's, Anna's café 😀"},
        {"&#60;b&#62; &#38;lt;", "&lt;b&gt; &amp;lt;"},
        {"&hellip; &#0; &#xD83D; &#x110000; &#99999999999; &#; &;", "&amp;hellip; &amp;#0; &amp;#xD83D; &amp;#x110000; &amp;#99999999999; &amp;#; &amp;;"},
        // One line break between two lines, and none at the end: the bell has room for three lines.
        {"3 files copied\n2 files skipped\n", "3 files copied<br>2 files skipped"},
        {"web.example.com\r\n\r\n  Anna: are you coming?", "web.example.com<br>Anna: are you coming?"},
        {"\n<br/>one<br> <br/>\n two\n<b>\nthree</b>", "one<br>two<br><b><br>three</b>"},
        {"", ""},
        {"\n", ""},
    };
    QStringList other;
    for (const auto &[sent, markup] : texts) {
        const QString got = MeldingRegels::veiligeOpmaak(QString::fromUtf8(sent));
        if (got != QString::fromUtf8(markup))
            other << QStringLiteral("'%1' gives '%2'").arg(QString::fromUtf8(sent), got);
    }
    klopt(other.isEmpty(), QStringLiteral("the text of an app keeps its '&', its line breaks and its characters (%1)").arg(other.join(QStringLiteral("; "))));
    QElapsedTimer textClock;
    textClock.start();
    for (const char *piece : {" ", "&", "<", "\n", "<br> ", "&#", "<b>", "<!--"})
        MeldingRegels::veiligeOpmaak(QString::fromLatin1(piece).repeated(4000));
    klopt(textClock.elapsed() < 500, QStringLiteral("a text of 4000 strange characters takes no time (%1 ms for eight)").arg(textClock.elapsed()));

    // Instellingen leert apps kennen (Seen=true, via kwriteconfig6): één keer, alleen echte apps, niet BugOS zelf.
    notify(QStringLiteral("Voorbeeld"), QString(), QStringLiteral("a"), QString(),
           {{QStringLiteral("desktop-entry"), QStringLiteral("org.example.App")}});
    notify(QStringLiteral("Voorbeeld"), QString(), QStringLiteral("b"), QString(),
           {{QStringLiteral("desktop-entry"), QStringLiteral("org.example.App")}});
    notify(QStringLiteral("Verborgen"), QString(), QStringLiteral("c"), QString(),
           {{QStringLiteral("desktop-entry"), QStringLiteral("org.example.Verborgen")}});
    notify(QStringLiteral("BugOS"), QString(), QStringLiteral("d"), QString(),
           {{QStringLiteral("desktop-entry"), QStringLiteral("bugos-store")}});
    notify(QStringLiteral("Raar"), QString(), QStringLiteral("e"), QString(),
           {{QStringLiteral("desktop-entry"), QStringLiteral("--delete")}});
    wacht([&]() { return log(T + QStringLiteral("/kw.log")).contains(QLatin1String("org.example.App")); });
    even(300);
    const QString kw = log(T + QStringLiteral("/kw.log"));
    klopt(kw.count(QStringLiteral("--file plasmanotifyrc --group Applications --group org.example.App --key Seen true")) == 1
              && !kw.contains(QLatin1String("Verborgen")) && !kw.contains(QLatin1String("bugos"))
              && !kw.contains(QLatin1String("delete")),
          QStringLiteral("Instellingen > Meldingen leert nieuwe apps kennen (Seen), één keer, geen verborgen of BugOS (%1)")
              .arg(kw.trimmed()));

    // ------------------------------------------------------------------- quiet during games and movies (fullscreen)
    // The shell's QML sets fullscreen from the taskbar's detection. WhenFullscreen is true unless set to false.
    QFile::remove(T + QStringLiteral("/config/plasmanotifyrc"));
    int fullscreenSignals = 0;
    QObject::connect(&meldingen, &Meldingen::fullscreenChanged, [&]() { ++fullscreenSignals; });
    meldingen.setFullscreen(true);
    meldingen.setFullscreen(true);
    klopt(meldingen.fullscreen() && fullscreenSignals == 1 && meldingen.fullscreenQuiet(),
          "fullscreen: the property changes once; without a choice Quiet during games and movies is on (WhenFullscreen)");
    klopt(sounds(true), "fullscreen: the sounds of notifications are muted too");
    const uint inGame = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Anna: gg"), QString(), {});
    const uint urgentInGame = notify(QStringLiteral("App"), QString(), QStringLiteral("Battery low"), QString(),
                                     {{QStringLiteral("urgency"), QVariant::fromValue(uchar(2))}});
    const uint dndAppInGame = notify(QStringLiteral("Dnd"), QString(), QStringLiteral("Allowed"), QString(),
                                     {{QStringLiteral("desktop-entry"), QStringLiteral("org.example.Dnd")}});
    const uint clipInGame = notify(QStringLiteral("Captures"), QString(), QStringLiteral("Clip saved"), QString(),
                                   {{QStringLiteral("category"), QStringLiteral("x-bugos.capture")}});
    // Priority notifications > Incoming calls off: a call waits like the rest (on, it would show: the same rule set).
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nBugOSPriorityCalls=false\n");
    const uint callInGame = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Anna calls"), QString(), callHints);
    klopt(kaartje(meldingen, inGame).isEmpty() && !kaartje(meldingen, inGame, true).isEmpty(),
          "fullscreen: no popup for an ordinary notification, it is in the notification center");
    klopt(!kaartje(meldingen, urgentInGame).isEmpty() && !kaartje(meldingen, dndAppInGame).isEmpty()
              && !kaartje(meldingen, clipInGame).isEmpty(),
          "fullscreen: the do not disturb rules apply: urgent, an app allowed in do not disturb and 'Clip saved' show");
    klopt(kaartje(meldingen, callInGame).isEmpty(),
          "fullscreen: an incoming call is quiet with priority calls off and no game mode");
    // Game mode on (do not disturb with BugOSAllowCalls) over the fullscreen game: the same rule set, calls show.
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\nBugOSAllowCalls=true\n");
    const uint callGameMode = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Bram calls"), QString(), callHints);
    const uint msgGameMode = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Bram: hi"), QString(), {});
    klopt(!kaartje(meldingen, callGameMode).isEmpty() && kaartje(meldingen, msgGameMode).isEmpty(),
          "fullscreen and game mode: an incoming call shows, a message waits (one rule set)");
    // The game ends: one card says how many came in (game mode's do not disturb is off by then too).
    QFile::remove(T + QStringLiteral("/config/plasmanotifyrc"));
    meldingen.setFullscreen(false);
    const QVariantMap afterGame = kaartje(meldingen, laatsteId(meldingen));
    klopt(!meldingen.fullscreen() && afterGame.value(QStringLiteral("kop")).toString() == QLatin1String("Meldingen stonden even stil")
              && afterGame.value(QStringLiteral("tekst")).toString().contains(QLatin1String("3 meldingen")),
          QStringLiteral("fullscreen over: one card 'N notifications came in' (%1)")
              .arg(afterGame.value(QStringLiteral("tekst")).toString()));
    const uint afterGameNote = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Back"), QString(), {});
    klopt(!kaartje(meldingen, afterGameNote).isEmpty(), "fullscreen over: popups show again");
    klopt(sounds(false), "fullscreen over: the sounds of notifications are back");
    // Quiet during games and movies off (Settings writes WhenFullscreen=false): a fullscreen window changes nothing.
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nWhenFullscreen=false\n");
    meldingen.setFullscreen(true);
    const uint movieOff = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Movie night"), QString(), {});
    even(500);
    klopt(!meldingen.fullscreenQuiet() && !kaartje(meldingen, movieOff).isEmpty() && sounds(false),
          "fullscreen with Quiet during games and movies off: popups show as usual, and their sounds play");
    meldingen.setFullscreen(false);
    klopt(kaartje(meldingen, laatsteId(meldingen)).value(QStringLiteral("kop")).toString() != QLatin1String("Meldingen stonden even stil"),
          "fullscreen with the setting off: no 'came in' card afterwards");
    QFile::remove(T + QStringLiteral("/config/plasmanotifyrc"));

    // The time on a notification is written like the clock on the taskbar: 14:05 or 2:05 PM (B226).
    QStringList timeTexts;
    for (const char *region : {"nl_NL", "en_US"}) {
        QLocale::setDefault(QLocale(QString::fromLatin1(region)));
        const QString before = QTime::currentTime().toString(QLocale().timeFormat(QLocale::ShortFormat));
        const uint timed = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Dinner"), QString(), {});
        const QString after = QTime::currentTime().toString(QLocale().timeFormat(QLocale::ShortFormat));
        const QString shown = kaartje(meldingen, timed).value(QStringLiteral("tijd")).toString();
        if (shown != before && shown != after)
            timeTexts << QStringLiteral("%1: '%2', the clock says '%3'").arg(QString::fromLatin1(region), shown, after);
    }
    QLocale::setDefault(QLocale(QLocale::Dutch, QLocale::Netherlands));
    klopt(timeTexts.isEmpty(), QStringLiteral("the time on a notification is the time of the clock (%1)").arg(timeTexts.join(QStringLiteral("; "))));

    // ----------------------------------------------------------------------------------- even stil (Inhibit)
    const QDBusMessage koek = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"),
                                   {QStringLiteral("org.example.App"), QStringLiteral("Scherm delen"), QVariantMap()});
    const uint koekje = koek.arguments().value(0).toUInt();
    klopt(sounds(true), "sharing your screen (Inhibit): the sounds of notifications are muted too");
    klopt(koekje > 0 && meldingen.stil() && meldingen.stilDoor() == QLatin1String("Voorbeeld"),
          QStringLiteral("even stil: Inhibit geeft een nummer, en de schil weet op wiens vraag (%1)").arg(meldingen.stilDoor()));
    const uint tijdensStil = notify(QStringLiteral("App"), QString(), QStringLiteral("Tijdens het delen"), QString(), {});
    QVariantMap dringendeHints{{QStringLiteral("urgency"), QVariant::fromValue(uchar(2))}};
    const uint dringend = notify(QStringLiteral("App"), QString(), QStringLiteral("Accu bijna leeg"), QString(), dringendeHints);
    klopt(kaartje(meldingen, tijdensStil).isEmpty() && !kaartje(meldingen, tijdensStil, true).isEmpty()
              && !kaartje(meldingen, dringend).isEmpty(),
          "even stil: geen kaartjes (wel in het meldingencentrum), behalve een dringende");
    roep(*anderBus, FDO, FDO_PAD, FDO, QStringLiteral("UnInhibit"), {koekje});
    klopt(meldingen.stil(), "even stil: een ander programma kan de stilte niet opheffen");
    roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("UnInhibit"), {koekje});
    const QVariantMap samenvatting = kaartje(meldingen, laatsteId(meldingen));
    klopt(sounds(false), "sharing is over (UnInhibit): the sounds are back");
    klopt(!meldingen.stil() && samenvatting.value(QStringLiteral("kop")).toString() == QLatin1String("Meldingen stonden even stil")
              && samenvatting.value(QStringLiteral("tekst")).toString().contains(QLatin1String("1 melding")),
          QStringLiteral("even stil voorbij: één kaartje 'er kwam 1 melding binnen' (%1)")
              .arg(samenvatting.value(QStringLiteral("tekst")).toString()));
    // Iemand zet stil en stopt dan (vastgelopen, of het delen stopte hard): dan houdt het stil zijn vanzelf op.
    roep(*anderBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"), {QString(), QStringLiteral("x"), QVariantMap()});
    klopt(meldingen.stil(), "even stil: ook zonder app-naam");
    delete anderBus;
    QDBusConnection::disconnectFromBus(QStringLiteral("ander"));
    klopt(wacht([&]() { return !meldingen.stil(); }), "even stil: stopt wie het vroeg, dan zijn meldingen weer gewoon");
    const QStringList kunnen = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("GetCapabilities"), {}).arguments().value(0).toStringList();
    klopt(kunnen.contains(QStringLiteral("inhibitions")) && kunnen.contains(QStringLiteral("actions")),
          "GetCapabilities zegt dat Inhibit kan (inhibitions), zoals Plasma");

    // Captures records through the portal; xdg-desktop-portal-kde then asks for quiet with app id bugos-captures for as
    // long as the replay buffer runs. That is ignored: the caller gets a cookie, notifications keep showing.
    for (const QString &id : {QStringLiteral("bugos-captures"), QStringLiteral("bugos-captures.desktop")}) {
        const uint c = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"), {id, QStringLiteral("Screencast"), QVariantMap()})
                           .arguments().value(0).toUInt();
        const uint n = notify(QStringLiteral("App"), QString(), QStringLiteral("While replay runs"), QString(), {});
        klopt(c > 0 && !meldingen.stil() && !kaartje(meldingen, n).isEmpty(),
              QStringLiteral("Inhibit from %1 (Captures) is ignored: a cookie, and popups keep showing").arg(id));
        roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("UnInhibit"), {c});
        klopt(!meldingen.stil(), QStringLiteral("UnInhibit with the cookie Captures got does nothing (%1)").arg(id));
    }
    const uint lookAlike = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"),
                                {QStringLiteral("bugos-captures-fake"), QStringLiteral("x"), QVariantMap()})
                               .arguments().value(0).toUInt();
    klopt(meldingen.stil(), "another app id (bugos-captures-fake) still silences popups");
    // While another app shares the screen: 'Clip saved' still shows, an incoming call does not (who calls is private).
    schrijf(T + QStringLiteral("/config/plasmanotifyrc"), "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\nBugOSAllowCalls=true\n");
    const uint clipWhileShared = notify(QStringLiteral("Captures"), QString(), QStringLiteral("Clip saved"), QString(), captureHints);
    const uint callWhileShared = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Anna calls"), QString(), callHints);
    klopt(!kaartje(meldingen, clipWhileShared).isEmpty() && kaartje(meldingen, callWhileShared).isEmpty(),
          "screen shared by another app: 'Clip saved' shows, an incoming call stays quiet");
    QFile::remove(T + QStringLiteral("/config/plasmanotifyrc"));
    roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("UnInhibit"), {lookAlike});
    klopt(!meldingen.stil(), "UnInhibit: popups are back");

    // No app id (the portal could not resolve it): the shell asks Captures. Replay on, no recording: lifted again.
    FakeCaptures fakeCaptures;
    QDBusConnection capturesBus = QDBusConnection::connectToBus(QDBusConnection::SessionBus, QStringLiteral("captures"));
    capturesBus.registerObject(QStringLiteral("/org/bugos/Captures"), &fakeCaptures,
                               QDBusConnection::ExportAllProperties | QDBusConnection::ExportAllSignals);
    klopt(capturesBus.registerService(QStringLiteral("org.bugos.Captures")), "fake Captures service on the bus");
    // As with the real portal: the Inhibit comes when the ScreenCast starts, before PipeWire is negotiated, so Captures
    // still says ReplayActive=false. About 2 s later its buffer runs (StateChanged): then the Inhibit is lifted.
    const uint early = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"), {QString(), QStringLiteral("x"), QVariantMap()})
                           .arguments().value(0).toUInt();
    even(600);
    klopt(early > 0 && meldingen.stil(), "Inhibit without app id while Captures' replay buffer is still starting: quiet for now");
    fakeCaptures.zet(false, false);   // other state changes (still starting) change nothing
    even(1400);
    klopt(meldingen.stil(), "Captures still starting (StateChanged, replay not active yet): still quiet");
    fakeCaptures.zet(true, false);
    klopt(wacht([&]() { return !meldingen.stil(); }),
          "Captures' replay buffer runs 2 s after the Inhibit (StateChanged): the Inhibit without app id is lifted");
    fakeCaptures.zet(false, false);
    const uint early2 = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"), {QString(), QStringLiteral("x"), QVariantMap()})
                            .arguments().value(0).toUInt();
    even(300);
    fakeCaptures.zet(true, true);
    even(500);
    klopt(meldingen.stil(), "the buffer starts, but with a regular recording running: kept (it could be a real screen share)");
    roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("UnInhibit"), {early2});
    fakeCaptures.replay = true;
    fakeCaptures.rec = false;
    const uint noId = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"), {QString(), QStringLiteral("x"), QVariantMap()})
                          .arguments().value(0).toUInt();
    klopt(noId > 0 && wacht([&]() { return !meldingen.stil(); }),
          "Inhibit without app id while Captures' replay buffer runs: lifted again");
    fakeCaptures.rec = true;
    const uint noIdRecording = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"), {QString(), QStringLiteral("x"), QVariantMap()})
                                   .arguments().value(0).toUInt();
    even(500);
    klopt(meldingen.stil(), "Inhibit without app id while Captures records: kept (it could be a real screen share)");
    roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("UnInhibit"), {noIdRecording});
    fakeCaptures.rec = false;
    fakeCaptures.replay = false;
    const uint noIdOff = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"), {QString(), QStringLiteral("x"), QVariantMap()})
                             .arguments().value(0).toUInt();
    even(500);
    klopt(meldingen.stil(), "Inhibit without app id while replay is off: kept");
    roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("UnInhibit"), {noIdOff});
    klopt(!meldingen.stil(), "UnInhibit: popups are back");
    // B339: an answer in another form was taken apart as if it was right, and that ended the shell.
    OtherCaptures otherCaptures;
    capturesBus.unregisterObject(QStringLiteral("/org/bugos/Captures"));
    capturesBus.registerVirtualObject(QStringLiteral("/org/bugos/Captures"), &otherCaptures);
    const uint noIdOther = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Inhibit"), {QString(), QStringLiteral("x"), QVariantMap()})
                               .arguments().value(0).toUInt();
    wacht([&]() { return otherCaptures.asked > 0; });
    even(200);
    klopt(otherCaptures.asked == 1 && meldingen.stil(), "Captures answers in another form than agreed: kept, and the shell runs on");
    roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("UnInhibit"), {noIdOther});
    capturesBus.unregisterObject(QStringLiteral("/org/bugos/Captures"));
    capturesBus.unregisterService(QStringLiteral("org.bugos.Captures"));

    // Een kaartje van de schil zelf: een knop gaat niet als D-Bus-sein naar notify-send-apps.
    luister.fdoActies.clear();
    const uint eigen = meldingen.eigenMelding(QStringLiteral("Van de schil"), QStringLiteral("Tekst"));
    klopt(kaartje(meldingen, eigen).value(QStringLiteral("app")).toString() == QLatin1String("BugOS"), "een kaartje van de schil zelf heet BugOS");
    meldingen.actie(eigen, QStringLiteral("default"));
    even(200);
    klopt(luister.fdoActies.isEmpty(), "een klik op een kaartje van de schil gaat niet naar notify-send-apps");

    // Een gewone notify-send-app: zijn knop gaat wel als ActionInvoked naar hem.
    const uint gewoon = notify(QStringLiteral("App"), QString(), QStringLiteral("Gewoon"), QString(), {});
    meldingen.actie(gewoon, QStringLiteral("open"));
    klopt(wacht([&]() { return luister.fdoActies.contains(qMakePair(gewoon, QStringLiteral("open"))); }),
          "een knop van een notify-send-app gaat nog steeds als ActionInvoked naar die app");

    // The network wants you to sign in on a web page first (a hotel). KDE's "Log in" opens the page in the default browser,
    // and BugOS has none until you choose one: the button opens BugOS's own window for the page (B288).
    {
        QTemporaryDir bin;
        const QByteArray path = qgetenv("PATH");
        const QString started = bin.filePath(QStringLiteral("started"));
        const QVariantMap portal{{QStringLiteral("x-kde-appname"), QStringLiteral("networkmanagement")},
                                 {QStringLiteral("x-kde-eventId"), QStringLiteral("CaptivePortal")}};
        qputenv("PATH", QFile::encodeName(bin.path()));
        // Without the window's program (it did not come with this version): as before, the click goes to KDE.
        luister.fdoActies.clear();
        const uint without = notify(QStringLiteral("Network Management"), QString(), QStringLiteral("Sign in"), QString(), portal);
        meldingen.actie(without, QStringLiteral("1"));
        klopt(wacht([&]() { return luister.fdoActies.contains(qMakePair(without, QStringLiteral("1"))); }),
              "sign-in page: without bugos-network-sign-in the button still goes to KDE");
        schrijf(bin.filePath(QStringLiteral("bugos-network-sign-in")),
                "#!/bin/sh\necho \"${XDG_ACTIVATION_TOKEN-none}\" > " + started.toUtf8() + "\n");
        QFile::setPermissions(bin.filePath(QStringLiteral("bugos-network-sign-in")),
                              QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        Activation::setSource([](const QString &, Activation::Answer then) { then(QStringLiteral("kwin-9")); });
        wacht([&]() { return luister.volgorde.contains(QStringLiteral("closed %1").arg(without)); });
        luister.fdoActies.clear();
        luister.volgorde.clear();
        const uint hotel = notify(QStringLiteral("Network Management"), QString(), QStringLiteral("Sign in"), QString(), portal);
        meldingen.actie(hotel, QStringLiteral("1"));
        const auto token = [&]() {
            QFile f(started);
            return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()).trimmed() : QStringLiteral("(not started)");
        };
        wacht([&]() { return token() == QLatin1String("kwin-9"); });
        even(200);
        klopt(token() == QLatin1String("kwin-9") && luister.fdoActies.isEmpty()
                  && luister.volgorde == QStringList{QStringLiteral("closed %1").arg(hotel)},
              QStringLiteral("sign-in page: the button of KDE's notification opens bugos-network-sign-in, with a start token (%1; %2)")
                  .arg(token(), luister.volgorde.join(QStringLiteral(", "))));
        // Another notification of the same KDE service keeps its own button.
        const uint other = notify(QStringLiteral("Network Management"), QString(), QStringLiteral("Failed"), QString(),
                                  {{QStringLiteral("x-kde-appname"), QStringLiteral("networkmanagement")},
                                   {QStringLiteral("x-kde-eventId"), QStringLiteral("FailedToActivateConnection")}});
        meldingen.actie(other, QStringLiteral("1"));
        klopt(wacht([&]() { return luister.fdoActies.contains(qMakePair(other, QStringLiteral("1"))); }),
              "another notification of the network service: its button still goes to KDE");
        Activation::setSource({});
        qputenv("PATH", path);
    }

    // A click on a notification brings the app a start token: without one KWin leaves its open window behind the others
    // (B191). The token first, then the click, and only then 'closed': an app may stop listening after that.
    {
        QStringList asked;
        QList<Activation::Answer> answers;
        Activation::setSource([&](const QString &appId, Activation::Answer then) {
            asked << appId;
            answers << then;
        });
        const auto answer = [&](const QString &token) {
            const QList<Activation::Answer> now = answers;
            answers.clear();
            for (const Activation::Answer &a : now)
                a(token);
        };
        // The cards of the checks above go first: their six seconds could end in the middle of this one.
        for (const QVariant &card : meldingen.lijst())
            meldingen.sluit(card.toMap().value(QStringLiteral("id")).toUInt());
        even();
        luister.volgorde.clear();
        const uint chat = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Anna"), QStringLiteral("Lunch?"),
                                 {{QStringLiteral("desktop-entry"), QStringLiteral("org.example.App")}});
        meldingen.actie(chat, QStringLiteral("default"));
        meldingen.actie(chat, QStringLiteral("default"));   // a double click
        even();
        const QStringList early = luister.volgorde;
        answer(QStringLiteral("abc"));
        wacht([&]() { return luister.volgorde.size() >= 3; });
        even();
        klopt(early.isEmpty() && asked == QStringList{QStringLiteral("org.example.App")}
                  && luister.volgorde == QStringList({QStringLiteral("token %1 abc").arg(chat), QStringLiteral("action %1 default").arg(chat),
                                                      QStringLiteral("closed %1").arg(chat)}),
              QStringLiteral("a click on a notification: ActivationToken, ActionInvoked, NotificationClosed, once (asked for: %1; heard: %2)")
                  .arg(asked.join(QStringLiteral(", ")), luister.volgorde.join(QStringLiteral(", "))));

        // From the notification centre too, and without a token there is no ActivationToken.
        luister.volgorde.clear();
        const uint later = notify(QStringLiteral("Chat"), QString(), QStringLiteral("Bob"), QString(), {});
        meldingen.actieUitGeschiedenis(later, QStringLiteral("open"));
        answer(QString());
        wacht([&]() { return luister.volgorde.size() >= 2; });
        klopt(luister.volgorde == QStringList({QStringLiteral("action %1 open").arg(later), QStringLiteral("closed %1").arg(later)}),
              QStringLiteral("no token from KWin: the click still reaches the app (%1)").arg(luister.volgorde.join(QStringLiteral(", "))));

        // Flatpak apps (the portal): the token travels in the platform data, for all three ways a click goes to the app.
        nepApp.tokens.clear();
        luister.parameters.clear();
        const auto portal = [&](const QString &id, QVariantMap n) {
            n.insert(QStringLiteral("title"), id);
            roep(appBus, PORTAAL, PORTAAL_PAD, PORTAAL_IF, QStringLiteral("AddNotification"), {QStringLiteral("org.example.App"), id, n});
            meldingen.actie(laatsteId(meldingen), QStringLiteral("default"));
        };
        portal(QStringLiteral("t1"), {{QStringLiteral("default-action"), QStringLiteral("app.toon")}});
        answer(QStringLiteral("one"));
        portal(QStringLiteral("t2"), {});
        answer(QStringLiteral("two"));
        portal(QStringLiteral("t3"), {{QStringLiteral("default-action"), QStringLiteral("open")}});
        answer(QStringLiteral("three"));
        wacht([&]() { return nepApp.tokens.size() >= 2 && !luister.parameters.isEmpty(); });
        const QVariantMap platform = qdbus_cast<QVariantMap>(uitpakken(luister.parameters.value(0).value(0)));
        klopt(nepApp.tokens == QStringList({QStringLiteral("one"), QStringLiteral("two")})
                  && platform.value(QStringLiteral("activation-token")).toString() == QLatin1String("three"),
              QStringLiteral("a Flatpak app gets the token in the platform data (%1; %2)")
                  .arg(nepApp.tokens.join(QStringLiteral(", ")), platform.value(QStringLiteral("activation-token")).toString()));
        Activation::setSource({});
    }

    // A notification with a button, or with an action for a click, stays open for the app as long as the bell keeps it: a
    // closed card or a quiet time does not end it, so a click under the bell reaches the app. Without one it ends with its card.
    {
        meldingen.wisGeschiedenis();
        for (const QVariant &card : meldingen.lijst())
            meldingen.sluit(card.toMap().value(QStringLiteral("id")).toUInt());
        const auto heard = [&]() {   // what the app heard since the last time
            even();
            const QString all = luister.volgorde.join(QStringLiteral(", "));
            luister.volgorde.clear();
            return all;
        };
        heard();
        luister.gesloten.clear();
        const auto ended = [&](uint id, uint reason) { return luister.gesloten.count(qMakePair(id, reason)); };
        const QStringList button{QStringLiteral("now"), QStringLiteral("Update now")};
        const auto send = [&](const QStringList &actions, int ms) {
            return roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Notify"),
                        {QStringLiteral("App"), 0u, QString(), QStringLiteral("Head"), QString(), actions, QVariantMap(), ms})
                .arguments().value(0).toUInt();
        };

        const uint crossed = send(button, 0);
        meldingen.sluit(crossed);
        QString first = heard();
        meldingen.actieUitGeschiedenis(crossed, QStringLiteral("now"));
        QString then = heard();
        klopt(first.isEmpty() && then == QStringLiteral("action %1 now, closed %1").arg(crossed),
              QStringLiteral("under the bell: the button of a card that was closed still works (heard first: '%1', after the click: '%2')")
                  .arg(first, then));

        const uint expired = send({QStringLiteral("default"), QStringLiteral("Open")}, 50);
        wacht([&]() { return kaartje(meldingen, expired).isEmpty(); });
        first = heard();
        meldingen.actieUitGeschiedenis(expired, QStringLiteral("default"));
        then = heard();
        klopt(first.isEmpty() && then == QStringLiteral("action %1 default, closed %1").arg(expired),
              QStringLiteral("under the bell: a click on a notification whose time was over still works (heard first: '%1', after the click: '%2')")
                  .arg(first, then));

        meldingen.setFullscreen(true);
        const uint quiet = send(button, -1);
        const bool noCard = kaartje(meldingen, quiet).isEmpty() && !kaartje(meldingen, quiet, true).isEmpty();
        first = heard();
        meldingen.wisGeschiedenis();
        then = heard();
        meldingen.setFullscreen(false);
        klopt(noCard && first.isEmpty() && then == QStringLiteral("closed %1").arg(quiet) && ended(quiet, 2) == 1,
              QStringLiteral("no card (a game): the app waits, until 'Clear all' (heard first: '%1', after that: '%2')").arg(first, then));

        const uint removed = send(button, 0);
        meldingen.uitGeschiedenis(removed);
        first = heard();   // its card is still on the screen
        meldingen.sluit(removed);
        then = heard();
        const uint removedLater = send(button, 0);
        meldingen.sluit(removedLater);
        meldingen.uitGeschiedenis(removedLater);
        klopt(first.isEmpty() && then == QStringLiteral("closed %1").arg(removed) && heard() == QStringLiteral("closed %1").arg(removedLater)
                  && ended(removedLater, 2) == 1,
              QStringLiteral("removed under the bell and off the screen, in either order: closed, once (%1, %2)").arg(first, then));

        const uint withdrawn = send(button, 0);
        meldingen.sluit(withdrawn);
        heard();
        roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("CloseNotification"), {withdrawn});
        then = heard();
        klopt(then == QStringLiteral("closed %1").arg(withdrawn) && ended(withdrawn, 3) == 1 && kaartje(meldingen, withdrawn, true).isEmpty(),
              QStringLiteral("the app withdraws a notification that is only under the bell: closed, once (%1)").arg(then));

        const uint oldest = send(button, 0);
        meldingen.sluit(oldest);
        for (int i = 0; i < 50; ++i)
            send({}, 1);
        heard();
        klopt(kaartje(meldingen, oldest, true).isEmpty() && ended(oldest, 1) == 1 && luister.gesloten.count(qMakePair(oldest, 2u)) == 0,
              "the bell is full and the oldest one goes: closed (expired), once");

        const uint plain = send({}, 0);
        meldingen.sluit(plain);
        then = heard();
        klopt(then == QStringLiteral("closed %1").arg(plain) && !kaartje(meldingen, plain, true).isEmpty(),
              QStringLiteral("a notification without a button: closed with its card, as before (%1)").arg(then));
        meldingen.wisGeschiedenis();
        klopt(heard().isEmpty(), "and not a second time when it leaves the bell");

        // An app can wait for hours now. After a restart of the shell its number must not come back for another notification.
        Meldingen::Kaart k;
        k.kop = QStringLiteral("x");
        Meldingen before, after;
        const qint64 one = before.plaats(k, 0, Meldingen::Bron::Schil), other = after.plaats(k, 0, Meldingen::Bron::Schil);
        klopt(qAbs(one - other) > 100 && one > 0 && other > 0 && one < (1LL << 31) && other < (1LL << 31),
              QStringLiteral("a shell that starts again uses other numbers (%1, %2)").arg(one).arg(other));
    }

    // A program that keeps its notification up to date (replaces_id: the steps of an installation, a download, the song that
    // plays) has one notification, with one number, also when its card is no longer on the screen.
    {
        const auto clear = [&]() {
            for (const QVariant &card : meldingen.lijst())
                meldingen.sluit(card.toMap().value(QStringLiteral("id")).toUInt());
            meldingen.wisGeschiedenis();
        };
        const auto send = [&](uint replaces, const QString &text, const QVariantMap &hints = QVariantMap()) {
            return roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Notify"),
                        {QStringLiteral("App"), replaces, QString(), text, QString(), QStringList(), hints, 0}).arguments().value(0).toUInt();
        };
        const auto heads = [](const QVariantList &cards) {
            QStringList all;
            for (const QVariant &card : cards)
                all << card.toMap().value(QStringLiteral("kop")).toString();
            return all.join(QStringLiteral(", "));
        };
        // The bell, the number of new ones on the clock, and the cards on the screen.
        const auto state = [&]() {
            return QStringLiteral("%1 | %2 | %3").arg(heads(meldingen.geschiedenis())).arg(meldingen.ongelezen()).arg(heads(meldingen.lijst()));
        };

        clear();
        const uint id = send(0, QStringLiteral("1 of 3"));
        QList<uint> ids{send(id, QStringLiteral("2 of 3")), send(id, QStringLiteral("3 of 3"))};
        klopt(ids == QList<uint>({id, id}) && state() == QLatin1String("3 of 3 | 1 | 3 of 3"),
              QStringLiteral("updated while its card is on the screen: one notification, and one new one (%1)").arg(state()));

        meldingen.sluit(id);
        ids = {send(id, QStringLiteral("step 2"))};
        klopt(ids == QList<uint>({id}) && state() == QLatin1String("step 2 | 1 | step 2"),
              QStringLiteral("updated after you closed its card: the same notification (%1)").arg(state()));

        clear();
        meldingen.setFullscreen(true);
        ids = {send(id, QStringLiteral("1 of 3")), send(id, QStringLiteral("2 of 3")), send(id, QStringLiteral("3 of 3"))};
        const QString during = state();
        meldingen.setFullscreen(false);
        klopt(ids == QList<uint>({id, id, id}) && during == QLatin1String("3 of 3 | 1 | "),
              QStringLiteral("updated during a game: one row under the bell (%1)").arg(during));
        const QString after = meldingen.lijst().value(0).toMap().value(QStringLiteral("tekst")).toString();
        klopt(after.startsWith(QLatin1String("Er kwam 1 melding binnen.")),
              QStringLiteral("and after the game it counts as one (%1)").arg(after));

        // What is not under the bell (an app that withdrew it, one that is only for now) is not there to be found either.
        clear();
        meldingen.setFullscreen(true);
        send(0, QStringLiteral("for now"), {{QStringLiteral("transient"), true}});
        roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("CloseNotification"), {send(0, QStringLiteral("withdrawn"))});
        meldingen.setFullscreen(false);
        klopt(state() == QLatin1String(" | 0 | "), QStringLiteral("a game over and nothing under the bell: no card about it (%1)").arg(state()));

        // The new one takes the place of the old one completely, also when the bell does not keep the new one.
        clear();
        send(id, QStringLiteral("Copying"));
        meldingen.sluit(id);
        ids = {send(id, QStringLiteral("Copied"), {{QStringLiteral("transient"), true}})};
        klopt(ids == QList<uint>({id}) && state() == QLatin1String(" | 0 | Copied"),
              QStringLiteral("replaced by one that is only for now: the old text is gone (%1)").arg(state()));

        // The number of new ones: an update of one that you have seen is new again; removing one that you have seen changes nothing.
        clear();
        const uint first = send(0, QStringLiteral("A")), second = send(0, QStringLiteral("B"));
        send(0, QStringLiteral("C"));
        meldingen.allesGelezen();
        send(first, QStringLiteral("A2"));
        const QString updated = state();
        meldingen.uitGeschiedenis(second);
        const QString seenGone = state();
        meldingen.uitGeschiedenis(first);
        klopt(updated == QLatin1String("A2, C, B | 1 | A2, B, C") && seenGone == QLatin1String("A2, C | 1 | A2, B, C")
                  && state() == QLatin1String("C | 0 | A2, B, C"),
              QStringLiteral("the number of new ones follows (%1; %2; %3)").arg(updated, seenGone, state()));

        // Not the number of a notification of the shell or of the portal, and nobody gets a number that an app uses already.
        clear();
        const uint own = meldingen.eigenMelding(QStringLiteral("BugOS"), QString());
        const uint other = send(own, QStringLiteral("not BugOS"));
        klopt(other != own && state() == QLatin1String("not BugOS, BugOS | 2 | BugOS, not BugOS"),
              QStringLiteral("an app cannot take the place of a notification of the shell (%1)").arg(state()));
        const uint taken = send(other + 2, QStringLiteral("mine"));
        const uint next = send(0, QStringLiteral("next")), later = send(0, QStringLiteral("later"));
        klopt(taken == other + 2 && next != taken && later != taken && next != later && !kaartje(meldingen, taken).isEmpty(),
              QStringLiteral("a number that is in use is not given out (%1; %2, %3)").arg(taken).arg(next).arg(later));
        clear();
    }

    // An app can send a picture with its notification: who wrote the message, the cover of the song (B612).
    {
        const auto send = [&](const QVariantMap &hints, const QString &icon = QStringLiteral("app-icon")) {
            return kaartje(meldingen, notify(QStringLiteral("Chat"), icon, QStringLiteral("Anna"), QStringLiteral("Hi"), hints), true);
        };
        const auto icon = [](const QVariantMap &card) { return card.value(QStringLiteral("icoon")).toString(); };
        const auto pictureOf = [&](const RawPicture &raw, const char *name = "image-data") {
            return Plaatjes::haal(icon(send({{QLatin1String(name), QVariant::fromValue(raw)}}, QString())));
        };
        for (const char *name : {"image-data", "image_data", "icon_data"}) {
            const QImage picture = pictureOf(redPicture(48, 40, 3, 5), name);
            klopt(picture.size() == QSize(48, 40) && picture.pixel(0, 0) == 0xFFE62828 && picture.pixel(47, 39) == 0xFFE62828,
                  QStringLiteral("a picture with the notification (%1) is on the card").arg(QLatin1String(name)));
        }
        RawPicture solid = redPicture(8, 8, 4);
        solid.alpha = false;
        klopt(pictureOf(redPicture(8, 8, 4)).pixel(3, 3) == 0x80E62828 && pictureOf(solid).pixel(3, 3) == 0xFFE62828,
              "a picture with four channels: transparent only when the app says so");
        // The cards show 40 px, and the bell keeps fifty notifications.
        const QImage large = pictureOf(redPicture(1024, 1024));
        klopt(large.size() == QSize(128, 128) && large.pixel(64, 64) == 0xFFE62828,
              QStringLiteral("a large picture is kept small (%1 px)").arg(large.width()));

        // The order of the specification: image-data, image-path, the icon of the app, icon_data.
        const QString file = T + QStringLiteral("/50% of Anna #1.png");
        Plaatjes::uitBytes(png(16, Qt::blue)).save(file);
        const QString address = QString::fromLatin1(QUrl::fromLocalFile(file).toEncoded());
        const QVariant raw = QVariant::fromValue(redPicture(48, 48));
        const QString image_data = QStringLiteral("image-data"), image_path = QStringLiteral("image-path"), icon_data = QStringLiteral("icon_data");
        const QVariantMap everything = send({{image_data, raw}, {image_path, file}, {icon_data, raw}});
        klopt(Plaatjes::isPlaatje(icon(everything)) && everything.value(QStringLiteral("appIcon")).toString() == QLatin1String("app-icon"),
              QStringLiteral("image-data comes first, and the app keeps its own icon for the bell (%1)").arg(icon(everything)));
        klopt(icon(send({{image_path, file}, {icon_data, raw}})) == file && icon(send({{image_path, address}})) == file
                  && icon(send({{QStringLiteral("image_path"), QString(QStringLiteral("file://") + file)}})) == file,
              QStringLiteral("then the file of image-path, as a path or as an address (%1)").arg(icon(send({{image_path, address}}))));
        klopt(icon(send({{icon_data, raw}})) == QLatin1String("app-icon") && icon(send({{image_path, file + QStringLiteral(".gone")}})) == QLatin1String("app-icon"),
              "then the icon of the app: before icon_data, and when the file is not there");

        // Every number comes from the app: what does not fit together is no picture.
        const QList<std::function<void(RawPicture &)>> odd = {
            [](RawPicture &p) { p.width = 0; },          [](RawPicture &p) { p.width = -48; },
            [](RawPicture &p) { p.height = 0; },         [](RawPicture &p) { p.height = -48; },
            [](RawPicture &p) { p.height = 49; },        [](RawPicture &p) { p.stride = 143; },
            [](RawPicture &p) { p.stride = -144; },      [](RawPicture &p) { p.stride = std::numeric_limits<int>::max(); },
            [](RawPicture &p) { p.bits = 16; },          [](RawPicture &p) { p.channels = 4; },
            [](RawPicture &p) { p.channels = 2; },       [](RawPicture &p) { p.channels = -3; },
            [](RawPicture &p) { p.bytes.chop(1); },      [](RawPicture &p) { p.bytes.clear(); },
            [](RawPicture &p) { p.width = p.height = 1 << 30; },   // times four is 0 in 32 bits
            [](RawPicture &p) { p = redPicture(1025, 1); }, [](RawPicture &p) { p = redPicture(1, 1025); }};
        QStringList shown;
        for (qsizetype i = 0; i < odd.size(); ++i) {
            RawPicture p = redPicture(48, 48);
            odd.at(i)(p);
            if (const QString on = icon(send({{image_data, QVariant::fromValue(p)}})); on != QLatin1String("app-icon"))
                shown << QStringLiteral("%1: %2").arg(i).arg(on);
        }
        for (const QVariant &other : {QVariant(QStringLiteral("x")), QVariant(7), QVariant(QByteArray(99, 'x')), pictogram(QStringLiteral("bytes"), 1)}) {
            QVariantMap hints{{image_data, other}};
            if (other.metaType() != QMetaType::fromType<QString>())
                hints.insert(image_path, other);
            if (const QString on = icon(send(hints)); on != QLatin1String("app-icon"))
                shown << QStringLiteral("%1: %2").arg(QLatin1String(other.typeName()), on);
        }
        klopt(shown.isEmpty(), QStringLiteral("a picture whose numbers are wrong, or no picture at all: the icon of the app (%1)").arg(shown.join(QStringLiteral(", "))));
    }

    // Icons from an absolute path that an app gives (a notification's app_icon or image-path, a tray icon's IconName,
    // a menu's icon-name) are loaded on the GUI thread. A pipe as the icon made the shell wait for a writer forever:
    // taskbar, Start and notifications froze. Only a regular file of a sane size is read.
    {
        QTemporaryDir map;
        const QString pijp = map.filePath(QStringLiteral("icon.png"));
        const QString link = map.filePath(QStringLiteral("link.png"));
        mkfifo(QFile::encodeName(pijp).constData(), 0600);
        QFile::link(pijp, link);
        // Loads 'pad'; if that still waits after 2 s, a writer opens and closes the pipe so the test can go on.
        const auto blijftHangen = [&](const QString &pad, QImage &uit, bool wallpaper = false) {
            std::atomic<bool> klaar{false}, losgemaakt{false};
            std::thread wachter([&]() {
                QElapsedTimer t;
                t.start();
                while (!klaar && t.elapsed() < 2000)
                    QThread::msleep(10);
                while (!klaar) {
                    losgemaakt = true;
                    const int fd = ::open(QFile::encodeName(pijp).constData(), O_WRONLY | O_NONBLOCK);
                    if (fd >= 0)
                        ::close(fd);
                    QThread::msleep(10);
                }
            });
            uit = wallpaper ? Plaatjes::photo(pad, QSize(32, 32)) : Plaatjes::fromPath(pad, QSize(32, 32));
            klaar = true;
            wachter.join();
            return bool(losgemaakt);
        };
        QImage uit;
        klopt(!blijftHangen(pijp, uit) && uit.isNull(), "icon path to a pipe: not read, the shell does not wait");
        klopt(!blijftHangen(link, uit) && uit.isNull(), "icon path to a symlink to a pipe: not read either");
        klopt(Plaatjes::fromPath(QStringLiteral("/"), QSize(32, 32)).isNull(), "icon path to a folder: no icon");
        klopt(Plaatjes::fromPath(QStringLiteral("/dev/zero"), QSize(32, 32)).isNull(), "icon path to a device: no icon");
        QFile groot(map.filePath(QStringLiteral("big.png")));
        groot.open(QIODevice::WriteOnly);
        groot.resize(Plaatjes::MAX_BYTES + 1);
        groot.close();
        klopt(Plaatjes::fromPath(groot.fileName(), QSize(32, 32)).isNull(), "icon file over the size limit: not read");
        QImage rood(64, 64, QImage::Format_ARGB32);
        rood.fill(0xFFDE2F3E);
        const QString goed = map.filePath(QStringLiteral("ok.png"));
        rood.save(goed);
        const QImage gelezen = Plaatjes::fromPath(goed, QSize(32, 32));
        klopt(gelezen.size() == QSize(32, 32) && gelezen.pixel(5, 5) == 0xFFDE2F3E,
              "icon path to a regular PNG: loaded at the size asked for");
        const QString svg = map.filePath(QStringLiteral("ok.svg"));
        QFile svgBestand(svg);
        svgBestand.open(QIODevice::WriteOnly);
        svgBestand.write("<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"16\" height=\"16\">"
                         "<rect width=\"16\" height=\"16\" fill=\"#DE2F3E\"/></svg>");
        svgBestand.close();
        if (QImageReader::supportedImageFormats().contains("svg")) {
            const QImage vector = Plaatjes::fromPath(svg, QSize(48, 48));
            klopt(vector.size() == QSize(48, 48) && vector.pixel(40, 40) == 0xFFDE2F3E,
                  "icon path to a regular SVG: drawn at the size asked for");
        } else {
            std::printf("(no SVG image plugin in this Qt: the SVG icon check is skipped)\n");
        }

        // The wallpaper: as many pixels as the screen has, never fewer (blurry) and not many more than that (memory) (B342).
        QImage wide(400, 200, QImage::Format_RGB32);
        wide.fill(0xFFDE2F3E);
        const QString jpg = map.filePath(QStringLiteral("photo of a cat.jpg"));
        wide.save(jpg);
        klopt(Plaatjes::photo(jpg, QSize(100, 100)).size() == QSize(200, 100) && Plaatjes::photo(jpg, QSize(200, 50)).size() == QSize(200, 100),
              "wallpaper: covers the whole screen, in width and in height");
        klopt(Plaatjes::photo(jpg, QSize(1000, 1000)).size() == wide.size(), "wallpaper: a picture smaller than the screen stays as it is");
        const QString turned = map.filePath(QStringLiteral("turned.jpg"));
        QFile flat(jpg), phone(turned);   // the same picture, with an Exif header that says: turn it a quarter (orientation 6)
        flat.open(QIODevice::ReadOnly);
        phone.open(QIODevice::WriteOnly);
        phone.write(flat.readAll().insert(2, QByteArray::fromHex("ffe1002245786966000049492a000800000001001201030001000000060000000000"
                                                                 "0000")));
        phone.close();
        klopt(Plaatjes::photo(turned, QSize(100, 100)).size() == QSize(100, 200), "wallpaper: a photo that a phone took on its side stands upright");
        QImage none;
        klopt(!blijftHangen(pijp, none, true) && none.isNull() && Plaatjes::photo(QStringLiteral("/"), QSize(9, 9)).isNull(),
              "wallpaper: only a regular file is read");

        // The same for the picture on a notification, for instance a screenshot. The limits of an icon are not for that: a screenshot of
        // a large screen is more than 4 MB, or more than 8192 pixels wide (B345).
        const QString shot = map.filePath(QStringLiteral("Screenshot.png"));
        QImage screens(8640, 1620, QImage::Format_RGB32);
        screens.fill(0xFFDE2F3E);
        std::generate_n(reinterpret_cast<quint32 *>(screens.bits()), 8640 * 200, std::mt19937(1));   // a photo: PNG cannot make it smaller
        screens.save(shot);
        const QImage card = Plaatjes::photo(shot, QSize(80, 80));
        klopt(QFileInfo(shot).size() > Plaatjes::MAX_BYTES && card.size() == QSize(426, 80) && card.pixel(200, 40) == 0xFFDE2F3E,
              QStringLiteral("a screenshot of three screens next to each other: read, as big as a card needs it (%1 x %2)").arg(card.width()).arg(card.height()));
        QFile padded(shot);
        padded.resize(Plaatjes::MAX_PHOTO + 1);
        klopt(Plaatjes::photo(shot, QSize(80, 80)).isNull(), "a picture file over the size limit: not read");
        QFile small(jpg), says(map.filePath(QStringLiteral("says.jpg")));   // the same picture; its header says 30000 x 20000 (after SOF0)
        small.open(QIODevice::ReadOnly);
        says.open(QIODevice::WriteOnly);
        QByteArray bytes = small.readAll();
        const qsizetype sof = bytes.indexOf(QByteArray::fromHex("ffc0"));
        says.write(bytes.replace(sof + 5, 4, QByteArray::fromHex("4e207530")));
        says.close();
        klopt(sof > 0 && QImageReader(says.fileName()).size() == QSize(30000, 20000) && Plaatjes::photo(says.fileName(), QSize(80, 80)).isNull(),
              "a small file that says it is 600 megapixels: not read");
    }

    heavyPictures();

    // A picture on a network drive that is off: whoever asks that drive something waits, sometimes for good (B679). The desktop itself
    // reads an icon, and one other thread every photo: the wallpaper, a cover, the screenshot on a card.
    {
        const SilentDrive nas(T);
        const QString icon = nas.path + QStringLiteral("/an icon.png"), cover = nas.path + QStringLiteral("/cover.jpg");
        const QString drawing = nas.path + QStringLiteral("/drawing.svg"), here = T + QStringLiteral("/here.png");
        QImage red(200, 100, QImage::Format_RGB32);
        red.fill(0xFFDE2F3E);
        for (const QString &file : {icon, cover, here})
            red.save(file);
        schrijf(drawing, "<svg xmlns='http://www.w3.org/2000/svg' width='20' height='10'><rect width='20' height='10' fill='#DE2F3E'/></svg>");
        schrijf(nas.path + QStringLiteral("/Far.desktop"), "[Desktop Entry]\nType=Application\nName=Far away\nIcon=far\nExec=x\n");
        QFile::link(nas.path + QStringLiteral("/Far.desktop"), T + QStringLiteral("/share/applications/org.example.Far.desktop"));
        const auto size = [](const QImage &picture) {
            return picture.isNull() ? QStringLiteral("none") : QStringLiteral("%1 x %2").arg(picture.width()).arg(picture.height());
        };
        const auto notify = [&]() {
            const uint id = roep(appBus, FDO, FDO_PAD, FDO, QStringLiteral("Notify"),
                                 {QString(), 0u, QUrl::fromLocalFile(icon).toString(QUrl::FullyEncoded), QStringLiteral("New"), QString(), QStringList(),
                                  QVariantMap{{QStringLiteral("image-path"), QUrl::fromLocalFile(cover).toString()},
                                              {QStringLiteral("desktop-entry"), QStringLiteral("org.example.Far")}}, 0})
                                .arguments().value(0).toUInt();
            const QVariantMap card = kaartje(meldingen, id);
            return card.value(QStringLiteral("kop")).toString() + QStringLiteral(" | ") + card.value(QStringLiteral("app")).toString()
                + QStringLiteral(" | ") + QFileInfo(card.value(QStringLiteral("icoon")).toString()).fileName();
        };
        const QString good = notify();
        QStringList read{size(Plaatjes::fromPath(icon, QSize(32, 32))), size(Plaatjes::photo(cover, QSize(50, 50)))};
        const bool svg = QImageReader::supportedImageFormats().contains("svg");
        klopt(read == QStringList({QStringLiteral("32 x 16"), QStringLiteral("100 x 50")}) && good == QLatin1String("New | Far away | cover.jpg")
                  && (!svg || Plaatjes::photo(drawing, QSize(50, 50)).size() == QSize(100, 50)),
              QStringLiteral("pictures on a network drive: an icon, a photo, a drawing, and a notification with one (%1; %2)")
                  .arg(read.join(QStringLiteral(", ")), good));

        nas.silent(true);
        read.clear();
        const qint64 first = took("the icon of an app", [&] { read << size(Plaatjes::fromPath(icon, QSize(32, 32))); });
        const qint64 second = took("another icon", [&] { read << size(Plaatjes::fromPath(drawing, QSize(32, 32))); });
        klopt(read.count(QStringLiteral("none")) == 2 && first < 1000 && second < 100,
              QStringLiteral("the drive does not answer: no icon, and the desktop goes on (%1 ms, the next one %2 ms)").arg(first).arg(second));
        QString card;
        const qint64 third = took("a notification with a picture", [&] { card = notify(); });
        klopt(card == QLatin1String("New |  | an icon.png") && third < 1000,
              QStringLiteral("a notification with pictures there, of an app whose launcher is there: it comes (%1; %2 ms)").arg(card).arg(third));
        nas.silent(false);
        klopt(notify() == good, "the drive answers again: with its picture");

        nas.silent(true);
        QImage next;
        const qint64 photo = took("a photo", [&] {
            read = {size(Plaatjes::photo(cover, QSize(50, 50), 300)), size(Plaatjes::photo(drawing, QSize(50, 50), 300))};
            next = Plaatjes::photo(here, QSize(50, 50));
        });
        klopt(read.count(QStringLiteral("none")) == 2 && next.size() == QSize(100, 50) && photo < 2000,
              QStringLiteral("a photo there does not hold up the photo after it (%1 ms)").arg(photo));
        nas.silent(false);
        // It can go off in the middle of a file too. What comes after that is for nobody, and nothing stays open.
        const auto open = [] { return QDir(QStringLiteral("/proc/self/fd")).entryList(QDir::Files | QDir::System).size(); };
        const qsizetype before = open();
        for (const QString &file : {icon, cover}) {
            nas.silent(true, ".stuck");
            const qint64 ms = took("reading a picture", [&] {
                read = {size(file == icon ? Plaatjes::fromPath(file, QSize(32, 32)) : Plaatjes::photo(file, QSize(50, 50), 300))};
                next = Plaatjes::photo(here, QSize(50, 50));
            });
            nas.silent(false, ".stuck");
            klopt(read.value(0) == QLatin1String("none") && next.size() == QSize(100, 50) && ms < 1000 && wacht([&] { return open() == before; }),
                  QStringLiteral("a drive that goes off while %1 is read (%2 ms; %3 files open before, %4 now)").arg(QFileInfo(file).fileName()).arg(ms).arg(before).arg(open()));
        }
        QFile::remove(T + QStringLiteral("/share/applications/org.example.Far.desktop"));
    }

    std::printf("%d fout(en).\n", fouten);
    return fouten == 0 ? 0 : 1;
}

#include "meldingen_test.moc"
