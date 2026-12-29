// Test of Clipboard: what you copied is still there when the app that you copied from has closed, and nothing else comes
// back. The compositor here is a stand-in on a socket of its own. It speaks the part of Wayland that this needs
// (ext-data-control-v1), and follows KWin's rule for an offer that is marked with application/x-kde-onlyReplaceEmpty: only
// when nothing is on the clipboard and the program that had it last is gone (seat.cpp of KWin 6.8).
//
//   clipboard-test                              the class itself
//   clipboard-test <bugos-shell> <file.qml>     the shell starts it, on a D-Bus of its own (tools/test_shell_dbus.sh)
#include "../src/clipboard.h"
#include "../src/fileclipboard.h"

#include <QBuffer>
#include <QClipboard>
#include <QElapsedTimer>
#include <QGuiApplication>
#include <QHash>
#include <QImage>
#include <QMimeData>
#include <QPair>
#include <QProcess>
#include <QSocketNotifier>
#include <QTemporaryDir>
#include <QUrl>

#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <functional>
#include <memory>
#include <poll.h>
#include <pthread.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <thread>
#include <unistd.h>

static int failed = 0;
static void check(bool good, const QString &what)
{
    std::printf("%s%s\n", good ? "OK    " : "FAIL  ", qPrintable(what));
    std::fflush(stdout);
    if (!good)
        ++failed;
}

static bool until(const std::function<bool()> &ready, int ms = 4000)
{
    QElapsedTimer t;
    t.start();
    while (!ready() && t.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 10);
    return ready();
}
static void wait(int ms)
{
    until([]() { return false; }, ms);
}

static QByteArray word(quint32 v) { return QByteArray(reinterpret_cast<const char *>(&v), 4); }
static QByteArray text(const QByteArray &t)
{
    QByteArray r = word(quint32(t.size() + 1)) + t + '\0';
    return r + QByteArray((4 - r.size() % 4) % 4, '\0');
}
static quint32 wordAt(const QByteArray &d, int at)
{
    quint32 v = 0;
    std::memcpy(&v, d.constData() + at, 4);
    return v;
}
static QByteArray textAt(const QByteArray &d, int at) { return d.mid(at + 4, int(wordAt(d, at)) - 1); }

static const QByteArray MARK = "application/x-kde-onlyReplaceEmpty";
static const QByteArray NOTHING = "(nothing)";
static const QByteArray UTF8 = "text/plain;charset=utf-8";

// What a program copied: its formats in its own order.
struct Copied {
    QList<QPair<QByteArray, QByteArray>> formats;
    bool answers = true;   // false: it takes the question and never writes a byte
    bool leaves = false;   // true: it answers one question, and stops at once
    QList<QByteArray> names() const
    {
        QList<QByteArray> all;
        for (const auto &f : formats)
            all << f.first;
        return all;
    }
    QByteArray data(const QByteArray &name) const
    {
        for (const auto &f : formats)
            if (f.first == name)
                return f.second;
        return {};
    }
};
static Copied words(const QByteArray &value) { return {{{UTF8, value}, {"text/plain", value}}}; }

class Compositor : public QObject
{
public:
    enum Owner { Nobody, App, Shell };
    Owner owner = Nobody;           // whose contents are on the clipboard
    QList<QByteArray> asked;        // the formats that the shell asked for
    int middleAsked = 0;            // ... of the selection of the middle mouse button
    int refused = 0;                // offers of the shell that came while the owner was still there
    int connections = 0;
    bool knowsClipboard = true;
    QList<quint32> openOffers;      // offers that the shell did not give back

    explicit Compositor(const QByteArray &path)
    {
        m_listen = ::socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
        sockaddr_un a{};
        a.sun_family = AF_UNIX;
        std::memcpy(a.sun_path, path.constData(), size_t(path.size()));
        if (::bind(m_listen, reinterpret_cast<sockaddr *>(&a), sizeof a) != 0 || ::listen(m_listen, 4) != 0)
            qFatal("no socket");
        auto *n = new QSocketNotifier(m_listen, QSocketNotifier::Read, this);
        connect(n, &QSocketNotifier::activated, this, [this]() {
            m_client = ::accept4(m_listen, nullptr, nullptr, SOCK_CLOEXEC);
            ++connections;
            m_kinds = {{1, Display}};
            m_buffer.clear();
            openOffers.clear();
            delete m_notifier;
            m_notifier = new QSocketNotifier(m_client, QSocketNotifier::Read, this);
            connect(m_notifier, &QSocketNotifier::activated, this, &Compositor::read);
        });
    }

    // --- what the programs do
    void copy(const Copied &what)   // Ctrl+C
    {
        if (owner == Shell)
            event(m_source, 1);   // cancelled
        m_app = what;
        owner = m_last = App;
        announce();
    }
    void middleMouse(const Copied &what)
    {
        m_middle = offer(what.names());
        event(m_device, 3, word(m_middle));
    }
    void close()   // the program stops: KWin sees that its connection is gone
    {
        if (m_last == App)
            m_last = Nobody;
        if (owner == App) {
            owner = Nobody;
            announce();
        }
    }
    void empty()   // a program empties the clipboard, and stays
    {
        if (owner == Shell)
            event(m_source, 1);
        owner = Nobody;
        announce();
    }
    // Ctrl+V in some program. The other end of the pipe (for a program that does something odd): 'keep'.
    QByteArray paste(const QByteArray &name, int *keep = nullptr)
    {
        if (owner != Shell || !m_sources.value(m_source).contains(name))
            return NOTHING;
        int ends[2];
        if (::pipe2(ends, O_CLOEXEC) != 0)
            return "no pipe";
        event(m_source, 0, text(name), ends[1]);
        ::close(ends[1]);
        if (keep) {
            *keep = ends[0];
            return {};
        }
        QByteArray all;
        char part[4096];
        pollfd p{ends[0], POLLIN, 0};
        while (::poll(&p, 1, 3000) == 1) {
            const ssize_t n = ::read(ends[0], part, sizeof part);
            if (n <= 0) {
                ::close(ends[0]);
                return all;
            }
            all.append(part, n);
        }
        ::close(ends[0]);
        return "(no answer)";
    }
    QList<QByteArray> onClipboard() const { return owner == Shell ? m_sources.value(m_source) : QList<QByteArray>(); }
    void finish()   // the seat is gone
    {
        event(m_device, 2);
        m_device = 0;
    }
    // The compositor crashes, and starts again with an empty clipboard.
    void restart()
    {
        delete m_notifier;
        m_notifier = nullptr;
        if (m_client >= 0)
            ::close(m_client);
        m_client = -1;
        m_device = 0;
        owner = m_last = Nobody;
        m_sources.clear();
        openOffers.clear();
    }
    bool ready() const { return m_device != 0; }
    ~Compositor() override
    {
        for (const int fd : std::as_const(m_kept))
            ::close(fd);
    }

private:
    enum Kind { Display, Registry, Seat, Manager, Device, Source, Callback };

    void event(quint32 object, quint32 opcode, const QByteArray &body = {}, int fd = -1)
    {
        if (m_client < 0)
            return;
        QByteArray all = word(object) + word(quint32(8 + body.size()) << 16 | opcode) + body;
        iovec b{all.data(), size_t(all.size())};
        msghdr h{};
        h.msg_iov = &b;
        h.msg_iovlen = 1;
        alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))] = {};
        if (fd >= 0) {
            h.msg_control = control;
            h.msg_controllen = sizeof control;
            cmsghdr *c = CMSG_FIRSTHDR(&h);
            c->cmsg_level = SOL_SOCKET;
            c->cmsg_type = SCM_RIGHTS;
            c->cmsg_len = CMSG_LEN(sizeof(int));
            std::memcpy(CMSG_DATA(c), &fd, sizeof fd);
        }
        if (::sendmsg(m_client, &h, MSG_NOSIGNAL) != ssize_t(all.size()))
            check(false, "the shell takes what the compositor sends");
    }
    quint32 offer(const QList<QByteArray> &names)
    {
        const quint32 id = m_nextOffer++;
        event(m_device, 0, word(id));   // data_offer
        for (const QByteArray &name : names)
            event(id, 0, text(name));
        openOffers << id;
        return id;
    }
    void announce()   // selection, to the shell as to every other program that follows the clipboard
    {
        if (!m_device)
            return;
        m_offer = owner == Nobody ? 0 : offer(owner == App ? m_app.names() : m_sources.value(m_source));
        event(m_device, 1, word(m_offer));
    }
    void read()
    {
        char data[4096];
        alignas(cmsghdr) char control[CMSG_SPACE(28 * sizeof(int))];
        iovec b{data, sizeof data};
        msghdr h{};
        h.msg_iov = &b;
        h.msg_iovlen = 1;
        h.msg_control = control;
        h.msg_controllen = sizeof control;
        const ssize_t n = ::recvmsg(m_client, &h, MSG_CMSG_CLOEXEC);
        if (n <= 0) {
            m_notifier->setEnabled(false);
            return;
        }
        for (cmsghdr *c = CMSG_FIRSTHDR(&h); c; c = CMSG_NXTHDR(&h, c)) {
            const int count = int((c->cmsg_len - CMSG_LEN(0)) / sizeof(int));
            for (int i = 0; i < count; ++i) {
                int fd;
                std::memcpy(&fd, CMSG_DATA(c) + i * int(sizeof(int)), sizeof fd);
                m_fds << fd;
            }
        }
        m_buffer.append(data, n);
        while (m_buffer.size() >= 8 && m_buffer.size() >= int(wordAt(m_buffer, 4) >> 16)) {
            const quint32 object = wordAt(m_buffer, 0), info = wordAt(m_buffer, 4);
            const QByteArray body = m_buffer.mid(8, int(info >> 16) - 8);
            m_buffer.remove(0, int(info >> 16));
            request(object, info & 0xffff, body);
        }
    }
    void made(quint32 id, Kind kind)
    {
        if (id != ++m_highest && kind != Registry)
            check(false, QStringLiteral("the shell numbers its objects one after the other (%1 after %2)").arg(id).arg(m_highest - 1));
        if (kind == Registry)
            m_highest = id;
        m_kinds.insert(id, kind);
    }
    void request(quint32 object, quint32 opcode, const QByteArray &body)
    {
        if (object >= 0xff000000) {   // an offer
            if (opcode == 1) {
                openOffers.removeAll(object);
            } else {
                const int fd = m_fds.takeFirst();
                const QByteArray name = textAt(body, 0);
                if (object == m_middle)
                    ++middleAsked;
                else
                    asked << name;
                if (object != m_offer || owner != App) {
                    ::close(fd);
                } else if (!m_app.answers) {
                    m_kept << fd;
                } else if (m_app.leaves) {
                    const QByteArray d = m_app.data(name);
                    if (::write(fd, d.constData(), size_t(d.size())) != d.size())
                        check(false, "the program gives its text");
                    ::close(fd);
                    close();
                } else {
                    // As a program does it: write everything, and close. In a thread, as a program is something else than KWin.
                    std::thread([fd, d = m_app.data(name)]() {
                        sigset_t s;
                        sigemptyset(&s);
                        sigaddset(&s, SIGPIPE);
                        pthread_sigmask(SIG_BLOCK, &s, nullptr);
                        for (qsizetype done = 0; done < d.size();) {
                            const ssize_t w = ::write(fd, d.constData() + done, size_t(d.size() - done));
                            if (w <= 0)
                                break;
                            done += w;
                        }
                        ::close(fd);
                    }).detach();
                }
            }
            return;
        }
        switch (m_kinds.value(object, Callback)) {
        case Display:
            made(wordAt(body, 0), opcode == 1 ? Registry : Callback);
            if (opcode == 1) {   // get_registry
                event(wordAt(body, 0), 0, word(1) + text("wl_compositor") + word(6));
                event(wordAt(body, 0), 0, word(5) + text("wl_seat") + word(9));
                if (knowsClipboard)
                    event(wordAt(body, 0), 0, word(9) + text("ext_data_control_manager_v1") + word(1));
            } else {   // sync
                event(wordAt(body, 0), 0, word(0));
                event(1, 1, word(wordAt(body, 0)));   // delete_id
            }
            break;
        case Registry:   // bind: name, interface, version, new object
            made(wordAt(body, body.size() - 4), wordAt(body, 0) == 5 ? Seat : Manager);
            break;
        case Manager:
            made(wordAt(body, 0), opcode == 0 ? Source : Device);
            if (opcode == 1) {   // get_data_device: what is on the clipboard now
                m_device = wordAt(body, 0);
                announce();
            }
            break;
        case Device:   // set_selection
            if (opcode == 0) {
                const quint32 source = wordAt(body, 0);
                if (m_sources.value(source).contains(MARK) && (owner != Nobody || m_last != Nobody)) {
                    ++refused;
                    event(source, 1);   // cancelled
                } else {
                    m_source = source;
                    owner = m_last = Shell;
                    announce();
                }
            }
            break;
        case Source:
            if (opcode == 0) {
                m_sources[object] << textAt(body, 0);
            } else {   // destroy
                m_sources.remove(object);
                m_kinds.remove(object);
                event(1, 1, word(object));   // delete_id
            }
            break;
        default:
            break;
        }
    }

    int m_listen = -1, m_client = -1;
    QSocketNotifier *m_notifier = nullptr;
    QByteArray m_buffer;
    QList<int> m_fds, m_kept;
    QHash<quint32, Kind> m_kinds;
    quint32 m_highest = 1, m_nextOffer = 0xff000000, m_device = 0;
    quint32 m_offer = 0, m_middle = 0, m_source = 0;
    Owner m_last = Nobody;   // the program that had something on the clipboard last, as long as it runs
    Copied m_app;
    QHash<quint32, QList<QByteArray>> m_sources;
};

// The real program: it keeps the clipboard when it is the desktop of the session, and only then.
static void withShell(const QStringList &command, const QString &folder)
{
    qputenv("XDG_CONFIG_HOME", folder.toUtf8());
    qputenv("QT_QPA_PLATFORM", "offscreen");
    Compositor kwin((folder + QStringLiteral("/wayland-test")).toUtf8());
    QProcess shell;
    shell.setProcessChannelMode(QProcess::ForwardedChannels);
    shell.start(command[0], {QStringLiteral("--qml"), command[1], QStringLiteral("--geen-dbus")});
    until([&]() { return kwin.connections > 0; });   // it asks for the order of the monitors
    wait(1000);
    check(shell.state() == QProcess::Running && !kwin.ready(), "a shell that is not the desktop of the session leaves the clipboard alone");
    shell.terminate();
    until([&]() { return shell.state() == QProcess::NotRunning; });
    kwin.restart();
    shell.start(command[0], {QStringLiteral("--qml"), command[1]});
    check(until([&]() { return kwin.ready(); }, 8000), "the shell that is the desktop follows the clipboard");
    kwin.copy(words("kept"));
    until([&]() { return kwin.openOffers.isEmpty(); });
    kwin.close();
    until([&]() { return kwin.owner == Compositor::Shell; });
    check(kwin.paste(UTF8) == "kept", "what was copied is still there after its program closed: " + kwin.paste(UTF8));
    shell.terminate();
    until([&]() { return shell.state() == QProcess::NotRunning; });
}

static QString show(const QList<QByteArray> &all)
{
    return QString::fromUtf8(all.isEmpty() ? QByteArray("nothing") : all.join(", "));
}

int main(int argc, char *argv[])
{
    qputenv("QT_QPA_PLATFORM", "offscreen");   // (the compositor here has no windows)
    QGuiApplication app(argc, argv);
    QTemporaryDir tmp;
    qputenv("XDG_RUNTIME_DIR", tmp.path().toUtf8());
    qunsetenv("WAYLAND_DISPLAY");
    {
        Clipboard none;   // no compositor at all: nothing happens, and it stops
        none.start();
        wait(50);
    }
    qputenv("WAYLAND_DISPLAY", "wayland-test");
    if (argc == 3) {
        withShell(app.arguments().mid(1), tmp.path());
        std::printf("%d failed\n", failed);
        return failed ? 1 : 0;
    }
    ClipboardLimits limits;
    limits.bytes = 4 * 1024 * 1024;
    limits.readMs = 700;
    limits.askMs = 400;
    limits.pauseMs = 40;
    limits.retryMs = 20;
    limits.retries = 5;   // 620 ms in all
    limits.pasteMs = 500;
    limits.reconnectMs = 100;

    Compositor kwin(tmp.filePath(QStringLiteral("wayland-test")).toUtf8());
    auto clipboard = std::make_unique<Clipboard>();
    QList<QPair<QStringList, bool>> told;   // what the desktop hears of the files on the clipboard
    QObject::connect(clipboard.get(), &Clipboard::files, qGuiApp, [&told](const QStringList &paths, bool cut) { told << qMakePair(paths, cut); });
    clipboard->start(limits);
    check(until([&]() { return kwin.ready(); }), "the shell follows the clipboard");
    clipboard->start(limits);
    wait(100);
    check(kwin.connections == 1, "a second start changes nothing");
    const auto read = [&]() { return until([&]() { return kwin.openOffers.isEmpty(); }); };   // the shell has all it wants
    const auto kept = [&]() { return until([&]() { return kwin.owner == Compositor::Shell; }, 2000); };
    const auto paste = [&](const QByteArray &name = UTF8) { return kwin.paste(name); };

    // --- text, and the program closes
    kwin.copy(words("one"));
    check(read() && kwin.owner == Compositor::App && kwin.refused == 0, "while the program is there, the clipboard stays its own");
    kwin.close();
    kept();
    check(paste() == "one" && paste("text/plain") == "one", "text is still there after the program closed: " + paste());
    kwin.copy(words("two"));
    read();
    kwin.close();
    kept();
    check(paste() == "two", "... and the next thing that you copy: " + paste());

    int there = 0;
    for (int i = 0; i < 50; ++i) {
        Copied quick = words("quick " + QByteArray::number(i));
        quick.leaves = true;
        kwin.copy(quick);
        kept();
        there += paste() == "quick " + QByteArray::number(i);
        wait(45);
    }
    check(there == 50, QStringLiteral("a program that stops as soon as it has given its text (%1 of 50 times)").arg(there));

    // --- which formats
    kwin.asked.clear();
    kwin.copy({{{"UTF8_STRING", "bold é"}, {UTF8, "bold é"}, {"STRING", "bold \xe9"}, {"text/plain;charset=utf-16", "b\0"},
                {"text/html", "<b>bold é</b>"}, {"TARGETS", "x"}, {"application/pdf", "%PDF"}, {"text/rtf", "{\\rtf1}"}, {"UTF8_STRING", "twice"},
                {"image/bmp", "BM"}, {"image/png", "PNG"}, {"image/svg+xml", "<svg/>"}, {"application/x-openoffice-link", "x"},
                {"application/vnd.portal.filetransfer", "key"}}});
    read();
    check(kwin.asked == QList<QByteArray>{UTF8, "text/html", "text/rtf", "image/png", "image/svg+xml"},
          "text, HTML, RTF and one picture are kept, the text is asked for once: " + show(kwin.asked));
    kwin.close();
    kept();
    check(kwin.onClipboard() == QList<QByteArray>{"UTF8_STRING", UTF8, "text/html", "text/rtf", "image/png", "image/svg+xml", "image/bmp", MARK}
              && paste("UTF8_STRING") == "bold é" && paste("text/html") == "<b>bold é</b>" && paste("image/png") == "PNG",
          "... and offered in the order of the program: " + show(kwin.onClipboard()));
    kwin.asked.clear();
    kwin.copy({{{"text/uri-list", "file:///home/me/a%20b.txt\r\n"}, {"text/plain", "/home/me/a b.txt"}, {"application/x-kde-cutselection", "1"},
                {"x-special/gnome-copied-files", "cut\nfile:///home/me/a%20b.txt"}, {"image/jpeg", "JPEG"}}});
    read();
    kwin.close();
    kept();
    check(until([&]() { return !told.isEmpty() && told.last() == QPair{QStringList{"/home/me/a b.txt"}, true}; }),
          "the desktop hears which files were cut, for Paste");
    check(paste("text/uri-list") == "file:///home/me/a%20b.txt\r\n" && paste("application/x-kde-cutselection") == "1"
              && paste("x-special/gnome-copied-files").startsWith("cut") && paste("image/jpeg") == "JPEG",
          "a file that was cut is still a file that was cut: " + show(kwin.onClipboard()));
    kwin.asked.clear();
    kwin.copy({{{"text/html", "<img>"}, {"image/tiff", "II"}, {"image/png", "PNG"}}});
    read();
    check(kwin.asked == QList<QByteArray>{"image/png", "text/html"}, "a picture from a browser: the picture first: " + show(kwin.asked));
    kwin.copy({{{"STRING", "caf\xe9"}}});   // an old X11 program
    read();
    kwin.close();
    kept();
    check(paste("STRING") == "caf\xe9", "a program that has only the old name for text");

    // --- a picture in a Windows program (under Wine): that asks for a bitmap (B665)
    QImage drawn(4000, 3000, QImage::Format_RGB32);
    drawn.fill(Qt::red);
    for (int x = 0; x < drawn.width(); ++x)
        drawn.setPixelColor(x, x * 3 / 4, Qt::blue);
    QByteArray png;
    QBuffer out(&png);
    drawn.save(&out, "PNG");
    kwin.copy({{{"image/png", png}, {"text/html", "<img>"}}});
    read();
    kwin.close();
    kept();
    QElapsedTimer clock;
    clock.start();
    const bool same = QImage::fromData(paste("image/bmp"), "BMP") == drawn;
    const qint64 once = clock.restart();
    check(kwin.onClipboard() == QList<QByteArray>{"image/png", "text/html", "image/bmp", MARK} && same && paste("image/png") == png,
          "a picture is there as a bitmap too: " + show(kwin.onClipboard()));
    clock.restart();
    for (int i = 0; i < 20 && same; ++i) {   // each looks at the first bytes only
        int end = -1;
        kwin.paste("image/bmp", &end);
        pollfd p{end, POLLIN, 0};
        ::poll(&p, 1, 3000);
        ::close(end);
    }
    check(same && clock.elapsed() < 5 * once, QStringLiteral("... made once, however often a program asks for it (%1 ms, then twenty times in %2 ms)").arg(once).arg(clock.elapsed()));
    // What is not a PNG, whatever its name says (an SVG can be work without an end), one that says it has 600 megapixels, and one with a lot
    // of packed texts: each can take 8 MB, and Qt unpacks them all.
    const QByteArray notPng = "P6\n1 1\n255\nabc", huge = QByteArray::fromHex("89504e470d0a1a0a0000000d494844520000753000004e20080200000040f79cde"
                                                                               "0000001149444154789c63601805a360140c77000003e80001b3a6d346");
    QByteArray fullOfTexts = png;
    fullOfTexts.insert(33, QByteArray::fromHex("0000000c7a545874610000789c4b020000630063b8d9258f").repeated(5));
    for (const QByteArray &bytes : {QByteArray("PNG"), notPng, huge, fullOfTexts}) {
        kwin.copy({{{"image/png", bytes}, {UTF8, "text"}}});
        read();
        kwin.close();
        kept();
        check(paste("image/bmp").isEmpty() && paste("image/png") == bytes && paste() == "text", "a PNG that is not read: there is no bitmap, and the rest is there");
    }
    kwin.copy({{{"image/bmp", "its own bitmap"}}});
    read();
    kwin.close();
    kept();
    check(kwin.onClipboard() == QList<QByteArray>{"image/bmp", MARK} && paste("image/bmp") == "its own bitmap", "a program that has only a bitmap: " + show(kwin.onClipboard()));

    // --- what stays empty
    kwin.copy(words("code 1234"));
    read();
    kwin.empty();
    check(until([&]() { return kwin.refused == 6; }) && kwin.owner == Compositor::Nobody, "a program that empties the clipboard itself: it stays empty");
    kwin.close();
    wait(300);
    check(kwin.owner == Compositor::Nobody && kwin.refused == 6, "... also when that program stops later");
    kwin.refused = 0;
    kwin.copy(words("three"));
    read();
    kwin.empty();   // as Files does it: it empties the clipboard, and stops a moment later
    wait(150);
    kwin.close();
    kept();
    check(paste() == "three", "a program that empties the clipboard because it stops: what was copied is there: " + paste());
    kwin.empty();   // now it is the shell's, and some program empties it
    wait(800);
    check(kwin.owner == Compositor::Nobody, "what the shell kept can be emptied as well");

    kwin.copy(words("a note"));
    read();
    kwin.asked.clear();
    kwin.copy({{{UTF8, "secret word"}, {"x-kde-passwordManagerHint", "secret"}}});
    read();
    kwin.close();
    wait(300);
    check(kwin.asked.isEmpty() && kwin.owner == Compositor::Nobody, "a password is not read and not kept, and what was copied before it does not come back");
    kwin.copy({{{UTF8, "secret word"}, {"Clipboard Viewer Ignore", "1"}}});
    read();
    kwin.close();
    wait(300);
    check(kwin.asked.isEmpty() && kwin.owner == Compositor::Nobody, "... and the same for the mark of a Windows program");

    kwin.middleMouse(words("selected"));
    read();
    kwin.copy(words("copied"));
    read();
    kwin.close();
    kept();
    check(kwin.middleAsked == 0 && paste() == "copied", "the selection of the middle mouse button is left alone");

    // --- programs that do not behave
    kwin.copy({{{UTF8, "never"}, {"text/html", "never"}}, false});
    wait(200);
    kwin.copy(words("four"));
    read();
    kwin.close();
    kept();
    check(paste() == "four", "a program that does not answer does not hold up the next one: " + paste());
    kwin.copy({{{UTF8, "never"}}, false});
    check(read(), "... and is not waited for for ever");
    kwin.close();
    wait(200);
    check(kwin.owner == Compositor::Nobody, "... and nothing of it is on the clipboard");

    const QByteArray large(3 * 1024 * 1024, 'a'), larger(5 * 1024 * 1024, 'b');
    kwin.copy({{{UTF8, large}, {"text/html", large}, {"image/png", "PNG"}}});
    read();
    kwin.close();
    kept();
    check(paste() == large && paste("text/html") == NOTHING && paste("image/png") == "PNG",
          "a format that does not fit is left out, the others stay: " + show(kwin.onClipboard()));
    int other = -1;
    kwin.paste(UTF8, &other);   // a program that pastes a lot, and does not read it
    check(paste("image/png") == "PNG", "a program that does not read what it pastes does not hold up another one");
    char part[16];
    check(::read(other, part, sizeof part) > 0, "a program that pastes and stops halfway");
    ::close(other);
    wait(100);
    check(paste("image/png") == "PNG", "... does not end the shell");
    kwin.paste(UTF8, &other);
    wait(700);
    fcntl(other, F_SETFL, O_NONBLOCK);
    QByteArray all(1024 * 1024, 0);
    qsizetype got = 0;
    for (ssize_t n; (n = ::read(other, all.data(), size_t(all.size()))) > 0;)
        got += n;
    check(got > 0 && got < large.size() && ::read(other, part, sizeof part) == 0, "a program that reads nothing for a long time gets no more");
    ::close(other);
    kwin.copy({{{"image/png", larger}}});
    read();
    kwin.close();
    wait(200);
    check(kwin.owner == Compositor::Nobody, "something too large is not kept at all");

    kwin.asked.clear();
    for (int i = 0; i < 40; ++i) {
        kwin.copy(words("copy " + QByteArray::number(i)));
        wait(5);
    }
    read();
    kwin.close();
    kept();
    check(paste() == "copy 39" && kwin.asked.size() <= 15,
          QStringLiteral("a program that copies again and again is read a few times, and its last copy is kept (%1 of 40)").arg(kwin.asked.size()));

    // --- the seat is gone and back, and the compositor starts again
    kwin.copy(words("five"));
    read();
    kwin.finish();
    check(until([&]() { return kwin.connections == 2 && kwin.ready(); }), "the clipboard of KWin ends: the shell asks for it again");
    read();
    kwin.close();
    kept();
    check(paste() == "five", "... and still keeps what is copied: " + paste());
    kwin.restart();
    until([&]() { return kwin.connections == 3; });
    kept();
    check(paste() == "five", "after a restart of KWin, what was copied is there: " + paste());

    // --- Cut, Copy and Paste on the desktop
    FileClipboard desktop;
    desktop.put({"/home/me/a b.txt", "/home/me/c.txt"}, true);
    check(desktop.files().size() == 2 && desktop.cut(), "Ctrl+X on the desktop: these can be pasted, and move");
    const QMimeData *data = QGuiApplication::clipboard()->mimeData();
    check(data && data->urls().size() == 2 && data->data("application/x-kde-cutselection") == "1"
              && data->data("x-special/gnome-copied-files") == "cut\nfile:///home/me/a%20b.txt\nfile:///home/me/c.txt",
          "... with the marks of the file managers of KDE and GNOME");
    desktop.pasted();
    check(desktop.files().isEmpty(), "... after Paste there is nothing more to paste");
    desktop.set({"/home/me/a b.txt", "/home/me/c.txt"}, true);
    check(desktop.files().isEmpty(), "... also when the clipboard of the other program still has them");
    desktop.set({"/home/me/c.txt"}, false);
    desktop.pasted();
    check(desktop.files().size() == 1 && !desktop.cut(), "what was copied can be pasted again and again");
    desktop.putPaths({"/a", "/b"});
    check(QGuiApplication::clipboard()->text() == "/a\n/b" && desktop.files().isEmpty(), "Copy as path is text");

    clipboard.reset();   // the shell stops; not while KWin waits for it, and at once
    kwin.restart();
    kwin.knowsClipboard = false;
    clipboard = std::make_unique<Clipboard>();
    clipboard->start(limits);
    check(until([&]() { return kwin.connections == 4; }), "a compositor without this protocol");
    wait(100);
    QElapsedTimer stopping;
    stopping.start();
    clipboard.reset();
    check(stopping.elapsed() < 1000, "the shell stops at once");

    std::printf("%d failed\n", failed);
    return failed ? 1 : 0;
}
