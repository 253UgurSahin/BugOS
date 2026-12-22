#include "gamepads.h"

#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QFileSystemWatcher>
#include <QRegularExpression>
#include <QSocketNotifier>
#include <QTimer>

#include <algorithm>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <iterator>
#include <linux/input.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace {

QElapsedTimer &monotonic()
{
    static QElapsedTimer c;
    if (!c.isValid())
        c.start();
    return c;
}

QString sysRoot()
{
    const QString env = qEnvironmentVariable("BUGOS_SYS");
    return env.isEmpty() ? QStringLiteral("/sys") : env;
}

QString procRoot()
{
    const QString env = qEnvironmentVariable("BUGOS_PROC");
    return env.isEmpty() ? QStringLiteral("/proc") : env;
}

QString readLine(const QString &path)
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        return {};
    return QString::fromUtf8(f.readAll()).trimmed();
}

// The buttons of a controller, one bit each.
constexpr int KeyWords = (KEY_MAX + 1 + int(sizeof(unsigned long) * 8) - 1) / int(sizeof(unsigned long) * 8);

bool testBit(const unsigned long *bits, int bit)
{
    constexpr int width = int(sizeof(unsigned long) * 8);
    return (bits[bit / width] >> (bit % width)) & 1UL;
}

void say(const QString &line)
{
    std::fprintf(stderr, "bugos-shell: controllers: %s\n", qPrintable(line));
}

}   // namespace

// ------------------------------------------------------------------------------------------------ PadMachine ---

void PadMachine::setRange(int axis, int minimum, int maximum)
{
    if (axis < 0 || axis > 1 || maximum <= minimum)
        return;
    m_min[axis] = minimum;
    m_max[axis] = maximum;
}

// One source of a direction (the hat, a D-pad button, the stick) went to -1, 0 or 1.
QList<PadMachine::Action> PadMachine::source(int &state, int value, Action negative, Action positive, qint64 ms)
{
    if (value == state)
        return {};
    const Action before = state < 0 ? negative : state > 0 ? positive : None;
    state = value;
    if (value == 0) {
        if (m_held == before)
            m_held = None;
        return {};
    }
    const Action now = value < 0 ? negative : positive;
    m_held = now;
    m_heldSince = ms;
    m_lastRepeat = ms;
    return {now};
}

QList<PadMachine::Action> PadMachine::feed(int type, int code, int value, qint64 ms)
{
    if (type == EV_KEY) {
        if (value == 2)   // the kernel's own key repeat
            return {};
        if (code == BTN_MODE) {
            if (value) {
                m_guideDown = ms;
                m_chord = false;
                m_fired = false;
                return {};
            }
            const bool open = m_guideDown >= 0 && !hold && !m_chord && !m_fired && ms - m_guideDown <= PressMaxMs;
            m_guideDown = -1;
            return open ? QList<Action>{Guide} : QList<Action>{};
        }
        if (value && m_guideDown >= 0) {
            m_chord = true;   // Guide + a button: someone else's shortcut
            return {};
        }
        switch (code) {
        case BTN_SOUTH:
            return value ? QList<Action>{Accept} : QList<Action>{};
        case BTN_EAST:
            return value ? QList<Action>{Back} : QList<Action>{};
        case BTN_DPAD_UP:
            return source(m_dpad[0], value ? -1 : 0, Up, Down, ms);
        case BTN_DPAD_DOWN:
            return source(m_dpad[1], value ? 1 : 0, Up, Down, ms);
        case BTN_DPAD_LEFT:
            return source(m_dpad[2], value ? -1 : 0, Left, Right, ms);
        case BTN_DPAD_RIGHT:
            return source(m_dpad[3], value ? 1 : 0, Left, Right, ms);
        default:
            return {};
        }
    }
    if (type == EV_ABS) {
        if (code == ABS_HAT0X || code == ABS_HAT0Y) {
            const int v = value < 0 ? -1 : value > 0 ? 1 : 0;
            if (code == ABS_HAT0X)
                return source(m_hat[0], v, Left, Right, ms);
            return source(m_hat[1], v, Up, Down, ms);
        }
        if (code == ABS_X || code == ABS_Y) {
            const int axis = code == ABS_X ? 0 : 1;
            const double n = 2.0 * (value - m_min[axis]) / double(m_max[axis] - m_min[axis]) - 1.0;
            int &state = m_stick[axis];
            // Hysteresis: a direction past 60 %, back to the middle under 30 %, so a resting stick never jitters.
            int v = state;
            if (n > 0.6)
                v = 1;
            else if (n < -0.6)
                v = -1;
            else if (n > -0.3 && n < 0.3)
                v = 0;
            return axis == 0 ? source(state, v, Left, Right, ms) : source(state, v, Up, Down, ms);
        }
    }
    return {};
}

QList<PadMachine::Action> PadMachine::tick(qint64 ms)
{
    QList<Action> out;
    if (hold && m_guideDown >= 0 && !m_chord && !m_fired && ms - m_guideDown >= HoldMs) {
        m_fired = true;
        out << Guide;
    }
    if (m_held != None && ms - m_heldSince >= RepeatDelayMs && ms - m_lastRepeat >= RepeatMs) {
        m_lastRepeat = ms;
        out << m_held;
    }
    return out;
}

void PadMachine::lost(bool guideDown, qint64 ms)
{
    m_guideDown = guideDown ? ms : -1;
    m_chord = guideDown;
    m_held = None;
    std::fill(std::begin(m_hat), std::end(m_hat), 0);
    std::fill(std::begin(m_stick), std::end(m_stick), 0);
    std::fill(std::begin(m_dpad), std::end(m_dpad), 0);
}

// -------------------------------------------------------------------------------------------------- Gamepads ---

Gamepads::Gamepads(QObject *parent)
    : QObject(parent)
    , m_tick(new QTimer(this))
    , m_settle(new QTimer(this))
{
    m_tick->setInterval(40);
    connect(m_tick, &QTimer::timeout, this, &Gamepads::tick);
    // A controller that is plugged in shows up as a node before udev gave it to the user (uaccess): look again a
    // moment later too.
    m_settle->setSingleShot(true);
    m_settle->setInterval(1500);
    connect(m_settle, &QTimer::timeout, this, &Gamepads::rescan);
}

Gamepads::~Gamepads()
{
    closeAll();
}

bool Gamepads::fake() const
{
    return qEnvironmentVariableIntValue("BUGOS_GAMEPADS_FAKE") == 1;
}

QString Gamepads::inputDir() const
{
    const QString env = qEnvironmentVariable("BUGOS_INPUT_DIR");
    return env.isEmpty() ? QStringLiteral("/dev/input") : env;
}

bool Gamepads::available() const
{
    return !qEnvironmentVariableIsSet("GAMESCOPE_WAYLAND_DISPLAY")
        && !qEnvironmentVariable("XDG_CURRENT_DESKTOP").contains(QLatin1String("gamescope"), Qt::CaseInsensitive);
}

void Gamepads::setEnabled(bool on)
{
    on = on && available();
    if (on == m_enabled)
        return;
    m_enabled = on;
    if (on) {
        if (!m_watcher) {
            m_watcher = new QFileSystemWatcher(this);
            connect(m_watcher, &QFileSystemWatcher::directoryChanged, this, [this]() {
                rescan();
                m_settle->start();
            });
        }
        m_watcher->addPath(inputDir());
        rescan();
    } else {
        if (m_watcher)
            m_watcher->removePaths(m_watcher->directories());
        closeAll();
    }
    emit enabledChanged();
}

void Gamepads::setHoldMode(bool hold)
{
    if (hold == m_hold)
        return;
    m_hold = hold;
    for (Pad &p : m_pads)
        p.machine.hold = hold;
    emit holdModeChanged();
}

void Gamepads::rescan()
{
    if (!m_enabled)
        return;
    static const QRegularExpression eventNode(QStringLiteral("^event\\d+$"));
    const QStringList nodes = QDir(inputDir()).entryList({QStringLiteral("event*")}, QDir::System | QDir::Files)
                                  .filter(eventNode);
    for (const QString &node : m_pads.keys()) {
        if (!nodes.contains(node))
            closePad(node);
    }
    for (const QString &node : nodes) {
        if (!m_pads.contains(node))
            openPad(node);
    }
}

void Gamepads::openPad(const QString &node)
{
    const QString path = QDir(inputDir()).filePath(node);
    // Tests: a FIFO, opened read-write so it never reports a hang-up while nobody writes.
    const int fd = ::open(QFile::encodeName(path).constData(), (fake() ? O_RDWR : O_RDONLY) | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0)
        return;   // not ours (a keyboard, a mouse: root:input), or gone again: nothing to say
    Pad pad;
    pad.fd = fd;
    pad.node = node;
    if (fake()) {
        pad.name = readLine(path + QStringLiteral(".name"));
        if (pad.name.isEmpty())
            pad.name = QStringLiteral("Controller");
    } else {
        unsigned long keys[KeyWords] = {};
        char name[128] = {};
        input_id id = {};
        if (ioctl(fd, EVIOCGBIT(EV_KEY, sizeof(keys)), keys) < 0 || !testBit(keys, BTN_SOUTH)) {
            ::close(fd);
            return;
        }
        ioctl(fd, EVIOCGNAME(sizeof(name) - 1), name);
        ioctl(fd, EVIOCGID, &id);
        pad.name = QString::fromUtf8(name);
        const QString device = QFileInfo(sysRoot() + QStringLiteral("/class/input/") + node + QStringLiteral("/device"))
                                   .canonicalFilePath();
        const bool virtualDevice = device.contains(QLatin1String("/devices/virtual/"));
        static const QRegularExpression xbox360(QStringLiteral("^Microsoft X-Box 360 pad \\d+$"));
        if (virtualDevice && (id.vendor == 0x28de || pad.name.startsWith(QLatin1String("Steam "))
                              || xbox360.match(pad.name).hasMatch())) {
            say(QStringLiteral("%1 (%2) skipped: Steam Input's virtual controller").arg(pad.name, node));
            ::close(fd);
            return;
        }
        for (int axis = 0; axis < 2; ++axis) {
            input_absinfo info = {};
            if (ioctl(fd, EVIOCGABS(axis == 0 ? ABS_X : ABS_Y), &info) == 0)
                pad.machine.setRange(axis, info.minimum, info.maximum);
        }
    }
    pad.machine.hold = m_hold;
    pad.notifier = new QSocketNotifier(fd, QSocketNotifier::Read, this);
    connect(pad.notifier, &QSocketNotifier::activated, this, [this, node]() { readPad(node); });
    m_pads.insert(node, pad);
    if (m_grabbed)
        setGrab(m_pads[node], true);
    say(QStringLiteral("%1 (%2) connected").arg(pad.name, node));
    emit countChanged();
}

void Gamepads::closePad(const QString &node)
{
    auto it = m_pads.find(node);
    if (it == m_pads.end())
        return;
    if (it->notifier) {
        it->notifier->setEnabled(false);
        it->notifier->deleteLater();
    }
    if (it->fd >= 0)
        ::close(it->fd);   // closing also ends a grab
    say(QStringLiteral("%1 (%2) gone").arg(it->name, node));
    m_pads.erase(it);
    emit countChanged();
}

void Gamepads::closeAll()
{
    for (const QString &node : m_pads.keys())
        closePad(node);
    m_tick->stop();
}

void Gamepads::readPad(const QString &node)
{
    auto it = m_pads.find(node);
    if (it == m_pads.end())
        return;
    input_event events[64];
    bool lost = false;
    for (;;) {
        const ssize_t n = ::read(it->fd, events, sizeof(events));
        if (n < 0 && (errno == EAGAIN || errno == EINTR))
            break;
        if (n <= 0) {   // unplugged (ENODEV) or the end
            closePad(node);
            return;
        }
        const qint64 ms = monotonic().elapsed();
        QList<PadMachine::Action> actions;
        for (size_t i = 0; i < size_t(n) / sizeof(input_event) && !lost; ++i) {
            // The kernel threw events away, because nobody read them in time. What is still waiting here is older than the answer
            // of catchUp(), so it goes too (libevdev does the same).
            lost = events[i].type == EV_SYN && events[i].code == SYN_DROPPED;
            actions += it->machine.feed(events[i].type, events[i].code, events[i].value, ms);
        }
        act(node, actions);
        it = m_pads.find(node);   // act() can close the overlay and change the pads
        if (it == m_pads.end())
            return;
    }
    if (lost)
        act(node, catchUp(*it));
    armTick();
}

// Events are lost: go on from how the controller is at this moment. Not for A and B, because one that is down can be the press that
// already counted.
QList<PadMachine::Action> Gamepads::catchUp(Pad &pad)
{
    const qint64 ms = monotonic().elapsed();
    unsigned long keys[KeyWords] = {};
    ioctl(pad.fd, EVIOCGKEY(sizeof(keys)), keys);
    pad.machine.lost(testBit(keys, BTN_MODE), ms);
    QList<PadMachine::Action> actions;
    for (const int code : {BTN_DPAD_UP, BTN_DPAD_DOWN, BTN_DPAD_LEFT, BTN_DPAD_RIGHT}) {
        if (testBit(keys, code))
            actions += pad.machine.feed(EV_KEY, code, 1, ms);
    }
    for (const int code : {ABS_X, ABS_Y, ABS_HAT0X, ABS_HAT0Y}) {
        input_absinfo info = {};
        if (ioctl(pad.fd, EVIOCGABS(code), &info) == 0)
            actions += pad.machine.feed(EV_ABS, code, info.value, ms);
    }
    return actions;
}

void Gamepads::act(const QString &node, const QList<PadMachine::Action> &actions)
{
    for (const PadMachine::Action a : actions) {
        if (a == PadMachine::Guide) {
            // One press, one Guide: two nodes of the same controller (or Guide on two pads at once) count once.
            const qint64 now = monotonic().elapsed();
            if (m_lastGuide >= 0 && now - m_lastGuide < 300)
                continue;
            m_lastGuide = now;
            const auto it = m_pads.constFind(node);
            m_lastName = it != m_pads.constEnd() ? it->name : QString();
            m_lastBattery = batteryOf(node);
            emit lastChanged();
            emit guide();
            continue;
        }
        if (!m_grabbed)   // moving, A and B only mean something while the overlay is open
            continue;
        switch (a) {
        case PadMachine::Up: emit navigate(QStringLiteral("up")); break;
        case PadMachine::Down: emit navigate(QStringLiteral("down")); break;
        case PadMachine::Left: emit navigate(QStringLiteral("left")); break;
        case PadMachine::Right: emit navigate(QStringLiteral("right")); break;
        case PadMachine::Accept: emit accept(); break;
        case PadMachine::Back: emit back(); break;
        default: break;
        }
    }
}

void Gamepads::armTick()
{
    bool needed = false;
    for (const Pad &p : m_pads)
        needed = needed || p.machine.needsTick();
    if (needed && !m_tick->isActive())
        m_tick->start();
    else if (!needed)
        m_tick->stop();
}

void Gamepads::tick()
{
    const qint64 ms = monotonic().elapsed();
    for (const QString &node : m_pads.keys()) {
        auto it = m_pads.find(node);
        if (it == m_pads.end())
            continue;
        act(node, it->machine.tick(ms));
    }
    armTick();
}

void Gamepads::setGrab(Pad &pad, bool on)
{
    if (pad.grabbed == on)
        return;
    if (!fake() && ioctl(pad.fd, EVIOCGRAB, on ? 1 : 0) < 0) {
        say(QStringLiteral("%1: %2 failed (%3)").arg(pad.node, on ? QStringLiteral("grab") : QStringLiteral("release"),
                                                     QString::fromLocal8Bit(strerror(errno))));
        return;
    }
    pad.grabbed = on;
}

void Gamepads::grab(bool on)
{
    if (on == m_grabbed)
        return;
    m_grabbed = on;
    for (Pad &p : m_pads)
        setGrab(p, on);
    emit grabbedChanged();
}

int Gamepads::batteryOf(const QString &node) const
{
    // The power_supply next to the input device (hid-playstation, hid-nintendo, xpadneo, ...).
    QDir dir(QFileInfo(sysRoot() + QStringLiteral("/class/input/") + node + QStringLiteral("/device")).canonicalFilePath());
    if (dir.path().isEmpty() || dir.path() == QLatin1String("."))
        return -1;
    for (int up = 0; up < 4; ++up) {
        const QDir supplies(dir.filePath(QStringLiteral("power_supply")));
        const QStringList names = supplies.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name);
        for (const QString &n : names) {
            bool ok = false;
            const int capacity = readLine(supplies.filePath(n + QStringLiteral("/capacity"))).toInt(&ok);
            if (ok)
                return qBound(0, capacity, 100);
        }
        if (!dir.cdUp())
            break;
    }
    return -1;
}

bool Gamepads::steamAppId(const QString &appId)
{
    const QString a = appId.toLower();
    return a == QLatin1String("steam") || a == QLatin1String("com.valvesoftware.steam")
        || a.startsWith(QLatin1String("steam_app_")) || a == QLatin1String("steamwebhelper");
}

bool Gamepads::steamEnvironment(const QByteArray &environ)
{
    for (const QByteArray &entry : environ.split('\0')) {
        const int eq = entry.indexOf('=');
        if (eq <= 0)
            continue;
        const QByteArray key = entry.left(eq);
        const QByteArray value = entry.mid(eq + 1);
        if ((key == "SteamGameId" || key == "SteamAppId") && !value.isEmpty() && value != "0")
            return true;
        if (key == "LD_PRELOAD" && value.contains("gameoverlayrenderer"))
            return true;
    }
    return false;
}

bool Gamepads::steamOwns(int pid, const QString &appId) const
{
    if (steamAppId(appId))
        return true;
    if (pid <= 1)
        return false;
    QFile f(procRoot() + QStringLiteral("/%1/environ").arg(pid));
    if (!f.open(QIODevice::ReadOnly))
        return false;
    return steamEnvironment(f.readAll());
}

bool Gamepads::endProcess(int pid)
{
    if (pid <= 1 || pid == int(getpid()))
        return false;
    struct stat st = {};
    const QByteArray proc = QFile::encodeName(procRoot() + QStringLiteral("/%1").arg(pid));
    if (::stat(proc.constData(), &st) != 0 || st.st_uid != getuid())
        return false;
    if (::kill(pid, SIGTERM) != 0)
        return false;
    say(QStringLiteral("Close game: SIGTERM to %1").arg(pid));
    return true;
}
