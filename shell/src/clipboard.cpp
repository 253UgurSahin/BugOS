#include "clipboard.h"
#include "plaatjes.h"
#include "waylandwire.h"

#include <QBuffer>
#include <QByteArrayList>
#include <QDebug>
#include <QElapsedTimer>
#include <QFile>
#include <QHash>
#include <QImage>
#include <QSocketNotifier>
#include <QTimer>
#include <QUrl>

#include <algorithm>
#include <cerrno>
#include <functional>
#include <csignal>
#include <fcntl.h>
#include <pthread.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

using namespace WaylandWire;

namespace
{
const QByteArray MANAGER = QByteArrayLiteral("ext_data_control_manager_v1");
const QByteArray SEAT = QByteArrayLiteral("wl_seat");
const QByteArray ONLY_WHEN_EMPTY = QByteArrayLiteral("application/x-kde-onlyReplaceEmpty");
const QByteArray PNG = QByteArrayLiteral("image/png"), BITMAP = QByteArrayLiteral("image/bmp");
// What is marked with one of these is a password: the mark of programs on Linux, and those of Windows programs (their own
// names for the clipboard, which Wine passes on).
const QByteArrayList PASSWORD{"x-kde-passwordManagerHint", "ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore"};
constexpr int MAX_FDS = 28;   // so many can come with one read (libwayland sends no more either)

// One question to the owner, and the names under which the answer is offered again.
struct Question {
    QByteArray ask;
    QByteArrayList names;
};

// What to keep of all the formats that the owner has, the most important first: files, text, everything that is text (HTML,
// RTF, JSON), one picture. Not the rest: an app makes a format when somebody asks for it (LibreOffice a whole document,
// Inkscape a PDF, GIMP the picture in ten file types), so it would stand still for a while after every Ctrl+C. That is
// also what Klipper keeps, plus the marks of file managers (cut or copy).
QList<Question> questions(const QByteArrayList &offered)
{
    static const QByteArrayList UTF8{"text/plain;charset=utf-8", "utf8_string", "text/plain", "text"};   // best name first
    static const QByteArrayList FILES{"text/uri-list", "application/x-kde4-urilist", "application/x-kde-cutselection",
                                      "application/x-kde-suggestedfilename"};
    static const QByteArrayList TEXT{"application/json", "application/xml", "application/rtf", "string"};
    Question plain, picture;
    QList<Question> files, texts, drawings;
    qsizetype best = UTF8.size();
    for (const QByteArray &name : offered) {
        const QByteArray low = name.toLower();
        if (const qsizetype place = UTF8.indexOf(low); place >= 0) {   // one text under many names: ask once
            plain.names << name;
            if (place < best) {
                best = place;
                plain.ask = name;
            }
        } else if (FILES.contains(low) || low.startsWith("x-special/")) {
            files << Question{name, {name}};
        } else if (low.startsWith("image/svg")) {
            drawings << Question{name, {name}};
        } else if (low.startsWith("image/")) {
            if (picture.ask.isEmpty() || low == "image/png")
                picture = {name, {name}};
        } else if (low.startsWith("text/") || TEXT.contains(low)) {
            texts << Question{name, {name}};
        }
    }
    if (!picture.ask.isEmpty())
        drawings.prepend(picture);
    if (plain.ask.isEmpty())   // only a picture, with a line of HTML around it: "Copy image" in a browser
        return files + drawings + texts;
    // The same text again, in another character set.
    texts.removeIf([](const Question &q) { return q.ask.toLower().startsWith("text/plain") || q.ask.toLower() == "string"; });
    return files + QList<Question>{plain} + texts + drawings;
}

// The kept picture for a program that does not know PNG. A 4K screen takes 0.1 to 0.2 seconds and 25 MB. Empty when it is no PNG, or one
// that can be a lot of work (Plaatjes::Kind).
QByteArray bitmap(const QByteArray &png)
{
    QByteArray made;
    QBuffer in, out(&made);
    in.setData(png);
    if (!in.open(QIODevice::ReadOnly) || Plaatjes::kindOf(in) != Plaatjes::Kind::Photo || !QImage::fromData(png, "PNG").save(&out, "BMP"))
        qInfo("clipboard: there is no bitmap of this picture: it is not read");
    return made;
}

// Gives what was kept to a program that pastes, as fast as that program reads.
class Paste : public QObject
{
public:
    Paste(const QByteArray &data, int fd, int patience, QObject *parent)
        : QObject(parent)
        , m_data(data)
        , m_fd(fd)
        , m_writable(fd, QSocketNotifier::Write)
    {
        ::fcntl(fd, F_SETFL, ::fcntl(fd, F_GETFL) | O_NONBLOCK);
        connect(&m_writable, &QSocketNotifier::activated, this, &Paste::write);
        m_patience.setSingleShot(true);
        connect(&m_patience, &QTimer::timeout, this, &Paste::stop);
        m_patience.start(patience);
    }
    ~Paste() override
    {
        m_writable.setEnabled(false);
        ::close(m_fd);
    }

private:
    void write()
    {
        while (m_done < m_data.size()) {
            const ssize_t written = ::write(m_fd, m_data.constData() + m_done, size_t(m_data.size() - m_done));
            if (written < 0 && errno == EINTR)
                continue;
            if (written < 0 && errno == EAGAIN)
                return;   // it still has to read what it got
            if (written < 0)
                break;    // it has gone
            m_done += written;
            m_patience.start();
        }
        stop();
    }
    void stop()
    {
        m_writable.setEnabled(false);
        deleteLater();
    }

    const QByteArray m_data;
    const int m_fd;
    qsizetype m_done = 0;
    QSocketNotifier m_writable;
    QTimer m_patience;
};

// Lives in the thread of Clipboard, and talks to KWin over a connection of its own: a small Wayland client.
class Keeper : public QObject
{
public:
    Keeper(const ClipboardLimits &limits, std::function<void(const QStringList &, bool)> tell)
        : m_limits(limits)
        , m_tell(std::move(tell))
    {
        for (QTimer *timer : {&m_reconnect, &m_start, &m_deadline, &m_again})
            timer->setSingleShot(true);
        connect(&m_reconnect, &QTimer::timeout, this, &Keeper::connectToCompositor);
        connect(&m_start, &QTimer::timeout, this, &Keeper::startReading);
        connect(&m_deadline, &QTimer::timeout, this, [this]() {
            qInfo().noquote() << "clipboard: the program that copied gives no answer for" << m_questions.first().ask;
            stopReading();
        });
        connect(&m_again, &QTimer::timeout, this, &Keeper::offerKept);
    }
    ~Keeper() override { disconnectFromCompositor(); }

    void begin()
    {
        // A program can stop reading halfway a paste. write() tells that as well; the signal would end the shell.
        sigset_t mask;
        sigemptyset(&mask);
        sigaddset(&mask, SIGPIPE);
        pthread_sigmask(SIG_BLOCK, &mask, nullptr);
        connectToCompositor();
    }

private:
    // --- the connection
    void connectToCompositor()
    {
        sockaddr_un address{};
        address.sun_family = AF_UNIX;
        const QByteArray path = QFile::encodeName(socketPath());
        if (path.isEmpty() || path.size() >= qsizetype(sizeof address.sun_path))
            return;
        std::memcpy(address.sun_path, path.constData(), size_t(path.size()));
        m_socket = ::socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
        if (m_socket < 0 || ::connect(m_socket, reinterpret_cast<const sockaddr *>(&address), sizeof address) != 0) {
            lost();
            return;
        }
        m_readable = new QSocketNotifier(m_socket, QSocketNotifier::Read, this);
        connect(m_readable, &QSocketNotifier::activated, this, &Keeper::receive);
        m_writable = new QSocketNotifier(m_socket, QSocketNotifier::Write, this);
        m_writable->setEnabled(false);
        connect(m_writable, &QSocketNotifier::activated, this, &Keeper::flush);
        m_lastObject = DISPLAY;
        m_registry = newObject();
        m_allKnown = newObject();
        send(DISPLAY, 1, word(m_registry));   // get_registry: one 'global' for everything that KWin has
        send(DISPLAY, 0, word(m_allKnown));   // sync: 'done' after the last one
    }

    void disconnectFromCompositor()
    {
        stopReading();
        m_again.stop();
        for (QSocketNotifier *notifier : {m_readable, m_writable}) {
            if (notifier) {
                notifier->setEnabled(false);
                notifier->deleteLater();
            }
        }
        m_readable = m_writable = nullptr;
        for (const int fd : std::as_const(m_fds))
            ::close(fd);
        for (const Request &request : std::as_const(m_requests)) {
            if (request.fd >= 0)
                ::close(request.fd);
        }
        if (m_socket >= 0)
            ::close(m_socket);
        m_socket = -1;
        m_fds.clear();
        m_requests.clear();
        m_buffer.clear();
        m_offers.clear();
        m_sources.clear();
        m_registry = m_allKnown = m_seat = m_manager = m_device = m_source = 0;
        m_ours = false;
    }

    // KWin stopped; it starts again by itself when it crashed. What was kept is offered to the new one: its clipboard is empty.
    void lost()
    {
        disconnectFromCompositor();
        if (!m_mistake)
            m_reconnect.start(m_limits.reconnectMs);
    }

    quint32 newObject() { return ++m_lastObject; }   // KWin wants the next number, or one that it gave back

    // A request, with a file descriptor that is KWin's from then on.
    void send(quint32 object, quint16 opcode, const QByteArray &body = {}, int fd = -1)
    {
        m_requests << Request{message(object, opcode, body), fd};
        flush();
    }

    void flush()
    {
        while (!m_requests.isEmpty()) {
            Request &request = m_requests.first();
            iovec bytes{request.bytes.data(), size_t(request.bytes.size())};
            msghdr header{};
            header.msg_iov = &bytes;
            header.msg_iovlen = 1;
            alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))] = {};
            if (request.fd >= 0) {
                header.msg_control = control;
                header.msg_controllen = sizeof control;
                cmsghdr *extra = CMSG_FIRSTHDR(&header);
                extra->cmsg_level = SOL_SOCKET;
                extra->cmsg_type = SCM_RIGHTS;
                extra->cmsg_len = CMSG_LEN(sizeof(int));
                std::memcpy(CMSG_DATA(extra), &request.fd, sizeof(int));
            }
            const ssize_t sent = ::sendmsg(m_socket, &header, MSG_NOSIGNAL);
            if (sent < 0 && errno == EINTR)
                continue;
            if (sent < 0) {   // KWin is busy: later. (Or it has gone: receive() hears that.)
                m_writable->setEnabled(errno == EAGAIN);
                return;
            }
            if (request.fd >= 0)
                ::close(request.fd);
            request.fd = -1;
            request.bytes.remove(0, sent);
            if (request.bytes.isEmpty())
                m_requests.removeFirst();
        }
        m_writable->setEnabled(false);
    }

    void receive()
    {
        bool gone = false;
        while (true) {
            char data[16384];
            alignas(cmsghdr) char control[CMSG_SPACE(MAX_FDS * sizeof(int))];
            iovec bytes{data, sizeof data};
            msghdr header{};
            header.msg_iov = &bytes;
            header.msg_iovlen = 1;
            header.msg_control = control;
            header.msg_controllen = sizeof control;
            const ssize_t got = ::recvmsg(m_socket, &header, MSG_CMSG_CLOEXEC);
            if (got < 0 && errno == EINTR)
                continue;
            if (got <= 0) {
                gone = got == 0 || errno != EAGAIN;
                break;
            }
            for (cmsghdr *extra = CMSG_FIRSTHDR(&header); extra; extra = CMSG_NXTHDR(&header, extra)) {
                if (extra->cmsg_level != SOL_SOCKET || extra->cmsg_type != SCM_RIGHTS)
                    continue;
                for (size_t at = 0; CMSG_LEN(at + sizeof(int)) <= extra->cmsg_len; at += sizeof(int)) {
                    int fd;
                    std::memcpy(&fd, CMSG_DATA(extra) + at, sizeof fd);
                    m_fds << fd;
                }
            }
            m_buffer.append(data, got);
        }
        while (m_buffer.size() >= HEADER) {
            const quint32 object = wordAt(m_buffer, 0), sizeAndOpcode = wordAt(m_buffer, 4);
            const qsizetype size = sizeAndOpcode >> 16;
            if (size < HEADER) {   // not Wayland
                m_mistake = gone = true;
                break;
            }
            if (m_buffer.size() < size)
                break;   // the rest is still to come
            const QByteArray body = m_buffer.mid(HEADER, size - HEADER);
            m_buffer.remove(0, size);
            handle(object, quint16(sizeAndOpcode & 0xffff), body);
        }
        if (gone)
            lost();
    }

    void handle(quint32 object, quint16 opcode, const QByteArray &body)
    {
        if (object == DISPLAY && opcode == 0) {   // error: KWin closes the connection after it, and it would do so again
            m_mistake = true;
            qWarning().noquote() << "clipboard: the compositor says" << QString::fromUtf8(textAt(body, 8));
        } else if (object == DISPLAY) {   // delete_id: nothing more comes for this source
            m_sources.remove(wordAt(body, 0));
        } else if (object == m_registry && opcode == 0) {   // global: number, interface, version
            const QByteArray interface = textAt(body, 4);
            quint32 *ours = interface == SEAT ? &m_seat : interface == MANAGER ? &m_manager : nullptr;
            if (ours && !*ours) {
                *ours = newObject();
                send(m_registry, 0, word(wordAt(body, 0)) + text(interface) + word(1) + word(*ours));   // bind, version 1
            }
        } else if (object == m_allKnown) {
            if (m_seat && m_manager) {
                m_device = newObject();
                send(m_manager, 1, word(m_device) + word(m_seat));   // get_data_device
            } else {
                qWarning("clipboard: the compositor has no ext-data-control-v1: what was copied is gone when its app closes");
            }
        } else if (object == m_device && opcode == 0) {   // data_offer: the names of its formats follow
            m_offers.insert(wordAt(body, 0), {});
        } else if (object == m_device && opcode == 1) {   // selection: Ctrl+C in some program, or 0
            selection(wordAt(body, 0));
        } else if (object == m_device && opcode == 2) {   // finished: this seat is gone. Ask for everything again.
            lost();
        } else if (object == m_device) {   // primary_selection: the middle mouse button
            drop(wordAt(body, 0));
        } else if (auto offer = m_offers.find(object); offer != m_offers.end()) {   // offer: a format
            const QByteArray name = textAt(body, 0);
            if (!offer->contains(name))   // KWin has two names of X11 for text/plain
                offer->append(name);
        } else if (auto source = m_sources.find(object); source != m_sources.end()) {
            if (opcode == 1) {
                cancelled(object);
            } else if (!m_fds.isEmpty()) {   // send: some program pastes this format
                const QByteArray name = textAt(body, 0);
                if (name == BITMAP && !source->contains(name))   // made once: a program can ask for it a thousand times
                    source->insert(name, bitmap(source->value(PNG)));
                new Paste(source->value(name), m_fds.takeFirst(), m_limits.pasteMs, this);
            }
        }
    }

    // --- what is copied
    void selection(quint32 offer)
    {
        if (!offer && m_answer)
            read();   // the owner has gone, but what it answered last can still be in the pipe
        stopReading();
        m_again.stop();
        m_retry = 0;
        if (!offer) {
            offerKept();
            return;
        }
        const QByteArrayList names = m_offers.value(offer);
        if (names.contains(ONLY_WHEN_EMPTY)) {   // KWin took what we offered
            m_ours = m_source != 0;
            drop(offer);
            return;
        }
        m_ours = false;
        m_source = 0;
        m_kept.clear();   // somebody copied something else
        tellFiles();
        if (std::any_of(PASSWORD.begin(), PASSWORD.end(), [&names](const QByteArray &mark) { return names.contains(mark); })) {
            drop(offer);
            return;
        }
        m_offer = offer;
        m_names = names;
        m_questions = questions(names);
        const qint64 wait = m_clock.isValid() ? m_limits.pauseMs - m_clock.elapsed() : 0;
        m_start.start(int(qMax(qint64(0), wait)));
    }

    void drop(quint32 offer)
    {
        if (m_offers.remove(offer))
            send(offer, 1);   // destroy
    }

    void startReading()
    {
        m_clock.start();
        m_size = 0;
        m_deadline.start(m_limits.readMs);
        ask();
    }

    void ask()
    {
        int ends[2];
        if (m_questions.isEmpty() || m_clock.elapsed() > m_limits.askMs || ::pipe2(ends, O_CLOEXEC) != 0) {
            stopReading();
            return;
        }
        ::fcntl(ends[0], F_SETFL, O_NONBLOCK);   // only our end: many programs do not expect a pipe that refuses to wait
        m_pipe = ends[0];
        m_answer = new QSocketNotifier(m_pipe, QSocketNotifier::Read, this);
        connect(m_answer, &QSocketNotifier::activated, this, &Keeper::read);
        send(m_offer, 0, text(m_questions.first().ask), ends[1]);   // receive
    }

    void read()
    {
        char part[65536];
        while (true) {
            const ssize_t got = ::read(m_pipe, part, sizeof part);
            if (got < 0 && errno == EINTR)
                continue;
            if (got < 0 && errno == EAGAIN)
                return;   // more to come
            if (got > 0)
                m_data.append(part, got);
            const bool tooMuch = m_size + m_data.size() > m_limits.bytes;
            if (got > 0 && !tooMuch)
                continue;
            if (tooMuch)
                qInfo().noquote() << "clipboard: too large to keep:" << m_questions.first().ask;
            if (got < 0 || tooMuch)
                m_data.clear();
            break;
        }
        const Question question = m_questions.takeFirst();
        if (!m_data.isEmpty()) {
            m_size += m_data.size();
            for (const QByteArray &name : question.names)
                m_kept.insert(name, m_data);
        }
        closePipe();
        tellFiles();
        ask();
    }

    // Which files there are on the clipboard, for the desktop (only when that changed).
    void tellFiles()
    {
        QStringList paths;
        for (const QByteArray &line : m_kept.value("text/uri-list").split('\n')) {
            const QUrl url = QUrl::fromEncoded(line.trimmed());
            if (url.isLocalFile())
                paths << url.toLocalFile();
        }
        const bool cut = m_kept.value("application/x-kde-cutselection").trimmed() == "1"
            || m_kept.value("x-special/gnome-copied-files").startsWith("cut");
        if (paths == m_told && (paths.isEmpty() || cut == m_toldCut))
            return;
        m_told = paths;
        m_toldCut = cut;
        m_tell(paths, cut);
    }

    void closePipe()
    {
        if (m_answer) {
            m_answer->setEnabled(false);
            m_answer->deleteLater();
            m_answer = nullptr;
            ::close(m_pipe);
        }
        m_data.clear();
    }

    void stopReading()
    {
        m_start.stop();
        m_deadline.stop();
        closePipe();
        m_questions.clear();
        if (m_offer && m_socket >= 0)
            drop(m_offer);
        m_offer = 0;
    }

    // --- when the clipboard is empty
    void offerKept()
    {
        if (m_kept.isEmpty() || !m_device)
            return;
        m_source = newObject();
        send(m_manager, 0, word(m_source));   // create_data_source
        for (const QByteArray &name : std::as_const(m_names)) {
            if (m_kept.contains(name))
                send(m_source, 0, text(name));   // offer
        }
        if (m_kept.contains(PNG))   // a Windows program asks for a bitmap
            send(m_source, 0, text(BITMAP));
        send(m_source, 0, text(ONLY_WHEN_EMPTY));
        send(m_device, 0, word(m_source));   // set_selection
        QHash<QByteArray, QByteArray> all = m_kept;
        all.insert(ONLY_WHEN_EMPTY, "1");
        m_sources.insert(m_source, all);
    }

    void cancelled(quint32 source)
    {
        send(source, 1);   // destroy; a paste that has begun goes on
        if (source != m_source)
            return;
        m_source = 0;
        if (m_ours) {   // it was on the clipboard, and somebody copied something else or emptied it
            m_ours = false;
            m_kept.clear();
            tellFiles();
        } else if (m_retry < m_limits.retries) {   // the owner is still there: maybe it is just closing
            m_again.start(m_limits.retryMs << m_retry++);
        } else {
            qInfo("clipboard: emptied by its own program, so it stays empty");
            m_kept.clear();
            tellFiles();
        }
    }

    struct Request {
        QByteArray bytes;
        int fd;
    };
    const ClipboardLimits m_limits;
    const std::function<void(const QStringList &, bool)> m_tell;
    QStringList m_told;
    bool m_toldCut = false;
    int m_socket = -1;
    QSocketNotifier *m_readable = nullptr, *m_writable = nullptr;
    QList<Request> m_requests;   // still to send
    QByteArray m_buffer;         // came in and is not a whole message yet
    QList<int> m_fds;            // came in and belongs to a message that is still to come
    bool m_mistake = false;      // KWin does not want this client: do not try again
    quint32 m_lastObject = 0, m_registry = 0, m_allKnown = 0, m_seat = 0, m_manager = 0, m_device = 0;
    QHash<quint32, QByteArrayList> m_offers;                      // what a program offers: the names of its formats
    QHash<quint32, QHash<QByteArray, QByteArray>> m_sources;      // what we offered, until KWin has forgotten it

    quint32 m_offer = 0;             // what is being read
    QByteArrayList m_names;          // all formats of the owner, in its order
    QList<Question> m_questions;     // still to ask; the first one is asked now
    int m_pipe = -1;
    QSocketNotifier *m_answer = nullptr;
    QByteArray m_data;
    qint64 m_size = 0;
    QHash<QByteArray, QByteArray> m_kept;   // the last thing that was copied
    quint32 m_source = 0;   // our last offer
    bool m_ours = false;    // ... and KWin took it
    int m_retry = 0;
    QElapsedTimer m_clock;   // since the shell began to read
    QTimer m_reconnect{this}, m_start{this}, m_deadline{this}, m_again{this};
};
}

Clipboard::Clipboard(QObject *parent)
    : QObject(parent)
{
}

Clipboard::~Clipboard()
{
    m_thread.quit();
    m_thread.wait();
}

void Clipboard::start(const ClipboardLimits &limits)
{
    if (m_thread.isRunning())
        return;
    auto *keeper = new Keeper(limits, [this](const QStringList &paths, bool cut) { Q_EMIT files(paths, cut); });
    keeper->moveToThread(&m_thread);
    connect(&m_thread, &QThread::started, keeper, &Keeper::begin);
    connect(&m_thread, &QThread::finished, keeper, &QObject::deleteLater);
    m_thread.setObjectName(QStringLiteral("clipboard"));
    m_thread.start();
}
