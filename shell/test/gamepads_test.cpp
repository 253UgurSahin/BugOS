// Test of Gamepads (shell/src/gamepads.cpp): the controller overlay's input.
//
//  - PadMachine: the Guide button by press (on release, not after a long hold) and by hold (after 600 ms), never as
//    part of a chord; the D-pad, the hat and the left stick (with hysteresis) as directions that repeat while held;
//    A and B; the kernel's own key repeat is ignored;
//  - Steam: its app ids, and a game Steam started (SteamGameId / SteamAppId / the overlay in LD_PRELOAD) from a fake
//    /proc; Close game only signals a process of this user, never the shell itself or pid 1;
//  - Gamepads on a folder of FIFOs (BUGOS_GAMEPADS_FAKE): controllers that come and go, Guide with the name and
//    battery of the controller that pressed it (a fake /sys), one Guide for two presses at once, nothing but Guide
//    while the overlay is closed, directions, A and B while it is open (grabbed), hold mode, and off closes them all;
//  - events that the kernel threw away (SYN_DROPPED): what is pressed now counts, not what was held. A FIFO does not know
//    the questions for that (EVIOCGKEY, EVIOCGABS), so this program answers them itself.
//
// Usage: QT_QPA_PLATFORM=offscreen gamepads-test
#include "../src/gamepads.h"

#include <QCoreApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QTemporaryDir>

#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <functional>
#include <csignal>
#include <fcntl.h>
#include <linux/input.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

static int failures = 0;
static void check(bool good, const QString &what)
{
    std::printf("%s%s\n", good ? "OK    " : "FAIL  ", qPrintable(what));
    std::fflush(stdout);
    if (!good)
        ++failures;
}

static void waitFor(const std::function<bool()> &done, int ms = 3000)
{
    QElapsedTimer t;
    t.start();
    while (!done() && t.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
}

static void spin(int ms)
{
    waitFor([]() { return false; }, ms);
}

// How the controllers are at this moment, as the kernel would say it.
static bool downNow[KEY_CNT];
static int axisNow[ABS_CNT];
extern "C" int ioctl(int fd, unsigned long request, ...) noexcept
{
    va_list rest;
    va_start(rest, request);
    void *answer = va_arg(rest, void *);
    va_end(rest);
    if (request == EVIOCGKEY(_IOC_SIZE(request))) {
        constexpr int width = int(sizeof(unsigned long) * 8);
        std::memset(answer, 0, _IOC_SIZE(request));
        for (int code = 0; code < int(_IOC_SIZE(request) * 8) && code < KEY_CNT; ++code) {
            if (downNow[code])
                static_cast<unsigned long *>(answer)[code / width] |= 1UL << (code % width);
        }
        return int(_IOC_SIZE(request));
    }
    for (int code = 0; code < ABS_CNT; ++code) {
        if (request == EVIOCGABS(code)) {
            *static_cast<input_absinfo *>(answer) = {axisNow[code], -32768, 32767, 0, 0, 0};
            return 0;
        }
    }
    return int(syscall(SYS_ioctl, fd, request, answer));
}

using A = PadMachine::Action;
using L = QList<PadMachine::Action>;

static void send(int fd, int type, int code, int value)
{
    input_event e = {};
    e.type = type;
    e.code = code;
    e.value = value;
    input_event syn = {};
    syn.type = EV_SYN;
    const ssize_t a = write(fd, &e, sizeof(e));
    const ssize_t b = write(fd, &syn, sizeof(syn));
    Q_UNUSED(a)
    Q_UNUSED(b)
}

int main(int argc, char *argv[])
{
    QTemporaryDir tmp;
    const QString input = tmp.filePath(QStringLiteral("input"));
    const QString sys = tmp.filePath(QStringLiteral("sys"));
    const QString proc = tmp.filePath(QStringLiteral("proc"));
    QDir().mkpath(input);
    QDir().mkpath(proc);
    qputenv("BUGOS_INPUT_DIR", input.toUtf8());
    qputenv("BUGOS_SYS", sys.toUtf8());
    qputenv("BUGOS_PROC", proc.toUtf8());
    qputenv("BUGOS_GAMEPADS_FAKE", "1");
    qunsetenv("GAMESCOPE_WAYLAND_DISPLAY");
    qputenv("XDG_CURRENT_DESKTOP", "KDE");
    QCoreApplication app(argc, argv);

    // ------------------------------------------------------------------------------------------- PadMachine ---
    {
        PadMachine m;
        check(m.feed(EV_KEY, BTN_MODE, 1, 0).isEmpty() && m.feed(EV_KEY, BTN_MODE, 0, 200) == L{A::Guide},
              QStringLiteral("press: Guide when the button is let go"));
        m.feed(EV_KEY, BTN_MODE, 1, 1000);
        check(m.feed(EV_KEY, BTN_MODE, 0, 2500).isEmpty(),
              QStringLiteral("press: not after holding it 1.5 s (switching a controller off)"));
        m.feed(EV_KEY, BTN_MODE, 1, 3000);
        check(m.feed(EV_KEY, BTN_SOUTH, 1, 3050).isEmpty() && m.feed(EV_KEY, BTN_SOUTH, 0, 3080).isEmpty()
                  && m.feed(EV_KEY, BTN_MODE, 0, 3100).isEmpty(),
              QStringLiteral("press: Guide + A is a chord (Steam's), not the overlay and not A"));
        check(m.feed(EV_KEY, BTN_MODE, 1, 4000).isEmpty() && m.feed(EV_KEY, BTN_MODE, 2, 4100).isEmpty()
                  && m.feed(EV_KEY, BTN_MODE, 0, 4150) == L{A::Guide},
              QStringLiteral("press: the kernel's key repeat (value 2) changes nothing"));
        check(!m.needsTick(), QStringLiteral("press: nothing pending afterwards"));
    }
    {
        PadMachine m;
        m.hold = true;
        m.feed(EV_KEY, BTN_MODE, 1, 0);
        check(m.needsTick() && m.tick(300).isEmpty() && m.tick(650) == L{A::Guide} && m.tick(700).isEmpty()
                  && m.feed(EV_KEY, BTN_MODE, 0, 900).isEmpty(),
              QStringLiteral("hold: Guide once after 600 ms, nothing on release"));
        m.feed(EV_KEY, BTN_MODE, 1, 1000);
        check(m.feed(EV_KEY, BTN_MODE, 0, 1200).isEmpty(), QStringLiteral("hold: a short press does nothing"));
        m.feed(EV_KEY, BTN_MODE, 1, 2000);
        m.feed(EV_KEY, BTN_TR, 1, 2100);
        check(m.tick(2800).isEmpty(), QStringLiteral("hold: not with another button pressed (a chord)"));
        m.feed(EV_KEY, BTN_MODE, 0, 2900);
    }
    {
        PadMachine m;
        check(m.feed(EV_ABS, ABS_HAT0Y, -1, 0) == L{A::Up} && m.tick(300).isEmpty() && m.tick(450) == L{A::Up}
                  && m.tick(500).isEmpty() && m.tick(580) == L{A::Up},
              QStringLiteral("hat: up, and again every 120 ms after 400 ms held"));
        check(m.feed(EV_ABS, ABS_HAT0Y, 0, 600).isEmpty() && !m.needsTick() && m.tick(2000).isEmpty(),
              QStringLiteral("hat: let go, no more repeats"));
        check(m.feed(EV_ABS, ABS_HAT0X, 1, 0) == L{A::Right} && m.feed(EV_ABS, ABS_HAT0X, -1, 10) == L{A::Left}
                  && m.feed(EV_ABS, ABS_HAT0X, 0, 20).isEmpty(),
              QStringLiteral("hat: right, then straight to left"));
        check(m.feed(EV_KEY, BTN_DPAD_DOWN, 1, 0) == L{A::Down} && m.feed(EV_KEY, BTN_DPAD_DOWN, 0, 10).isEmpty()
                  && m.feed(EV_KEY, BTN_DPAD_LEFT, 1, 20) == L{A::Left} && m.feed(EV_KEY, BTN_DPAD_LEFT, 0, 30).isEmpty(),
              QStringLiteral("D-pad buttons (hid-nintendo, xpad with dpad-to-buttons)"));
        check(m.feed(EV_ABS, ABS_X, 32767, 0) == L{A::Right} && m.feed(EV_ABS, ABS_X, 22000, 10).isEmpty()
                  && m.feed(EV_ABS, ABS_X, 15000, 20).isEmpty() && m.feed(EV_ABS, ABS_X, 30000, 30).isEmpty()
                  && m.feed(EV_ABS, ABS_X, 2000, 40).isEmpty() && m.feed(EV_ABS, ABS_X, 30000, 50) == L{A::Right},
              QStringLiteral("stick: right past 60 %, again only after it came back to the middle"));
        m.feed(EV_ABS, ABS_X, 0, 60);
        m.setRange(1, 0, 255);
        check(m.feed(EV_ABS, ABS_Y, 0, 70) == L{A::Up} && m.feed(EV_ABS, ABS_Y, 128, 80).isEmpty()
                  && m.feed(EV_ABS, ABS_Y, 255, 90) == L{A::Down},
              QStringLiteral("stick: a 0..255 range from EVIOCGABS"));
        m.feed(EV_ABS, ABS_Y, 128, 100);
        check(m.feed(EV_KEY, BTN_SOUTH, 1, 0) == L{A::Accept} && m.feed(EV_KEY, BTN_SOUTH, 0, 0).isEmpty()
                  && m.feed(EV_KEY, BTN_EAST, 1, 0) == L{A::Back} && m.feed(EV_KEY, BTN_NORTH, 1, 0).isEmpty(),
              QStringLiteral("A chooses, B goes back, Y does nothing"));
    }

    // ----------------------------------------------------------------------------------------------- Steam ---
    check(Gamepads::steamAppId(QStringLiteral("steam")) && Gamepads::steamAppId(QStringLiteral("steam_app_1158310"))
              && Gamepads::steamAppId(QStringLiteral("com.valvesoftware.Steam"))
              && !Gamepads::steamAppId(QStringLiteral("org.libretro.RetroArch")),
          QStringLiteral("Steam: its own windows and its games' window classes"));
    check(Gamepads::steamEnvironment(QByteArray("HOME=/h\0SteamGameId=1158310\0", 28))
              && Gamepads::steamEnvironment(QByteArray("LD_PRELOAD=/x/gameoverlayrenderer.so\0", 37))
              && !Gamepads::steamEnvironment(QByteArray("SteamAppId=0\0HOME=/h\0", 21))
              && !Gamepads::steamEnvironment(QByteArray("HOME=/h\0", 8)),
          QStringLiteral("Steam: a game Steam started (its environment), not SteamAppId=0"));
    Gamepads pads;
    QDir().mkpath(proc + QStringLiteral("/4242"));
    {
        QFile env(proc + QStringLiteral("/4242/environ"));
        env.open(QIODevice::WriteOnly);
        env.write(QByteArray("SteamGameId=2896431616\0", 23));
    }
    check(pads.steamOwns(4242, QStringLiteral("hoi4")) && !pads.steamOwns(4343, QStringLiteral("hoi4"))
              && pads.steamOwns(0, QStringLiteral("steam")),
          QStringLiteral("Steam: a non-Steam game started from Steam is Steam's too (its overlay)"));

    // Close game: only a process of this user, never the shell or pid 1.
    qputenv("BUGOS_PROC", "/proc");
    const pid_t child = fork();
    if (child == 0) {
        pause();
        _exit(0);
    }
    check(!pads.endProcess(int(getpid())) && !pads.endProcess(1) && !pads.endProcess(0),
          QStringLiteral("Close game: never the shell itself or pid 1"));
    int status = 0;
    check(pads.endProcess(int(child)) && waitpid(child, &status, 0) == child && WIFSIGNALED(status)
              && WTERMSIG(status) == SIGTERM,
          QStringLiteral("Close game: SIGTERM to a process of this user"));
    qputenv("BUGOS_PROC", proc.toUtf8());

    // ------------------------------------------------------------------------------------- the controllers ---
    auto fifo = [&](const QString &node, const QString &name) {
        const QString path = input + QLatin1Char('/') + node;
        mkfifo(QFile::encodeName(path).constData(), 0600);
        if (!name.isEmpty()) {
            QFile f(path + QStringLiteral(".name"));
            f.open(QIODevice::WriteOnly);
            f.write(name.toUtf8());
        }
        return ::open(QFile::encodeName(path).constData(), O_RDWR | O_NONBLOCK);
    };
    // A fake /sys: event1's controller has a battery next to it.
    QDir().mkpath(sys + QStringLiteral("/devices/hid/0005:045E:0B13.0001/input/input7"));
    QDir().mkpath(sys + QStringLiteral("/devices/hid/0005:045E:0B13.0001/power_supply/xbox-battery"));
    QDir().mkpath(sys + QStringLiteral("/class/input/event1"));
    {
        QFile cap(sys + QStringLiteral("/devices/hid/0005:045E:0B13.0001/power_supply/xbox-battery/capacity"));
        cap.open(QIODevice::WriteOnly);
        cap.write("55\n");
    }
    QFile::link(sys + QStringLiteral("/devices/hid/0005:045E:0B13.0001/input/input7"),
                sys + QStringLiteral("/class/input/event1/device"));

    const int pad0 = fifo(QStringLiteral("event0"), QString());
    const int pad1 = fifo(QStringLiteral("event1"), QStringLiteral("Xbox Wireless Controller"));
    check(pads.count() == 0 && pads.available(), QStringLiteral("off: no controller open"));
    pads.setEnabled(true);
    check(pads.count() == 2, QStringLiteral("on: both controllers"));

    int guides = 0, accepts = 0, backs = 0;
    QStringList moves;
    QObject::connect(&pads, &Gamepads::guide, [&]() { ++guides; });
    QObject::connect(&pads, &Gamepads::accept, [&]() { ++accepts; });
    QObject::connect(&pads, &Gamepads::back, [&]() { ++backs; });
    QObject::connect(&pads, &Gamepads::navigate, [&](const QString &d) { moves << d; });

    send(pad1, EV_KEY, BTN_MODE, 1);
    send(pad1, EV_KEY, BTN_MODE, 0);
    waitFor([&]() { return guides > 0; });
    check(guides == 1 && pads.lastName() == QLatin1String("Xbox Wireless Controller") && pads.lastBattery() == 55,
          QStringLiteral("Guide: with the name and battery of the controller that pressed it (%1, %2)")
              .arg(pads.lastName()).arg(pads.lastBattery()));
    send(pad0, EV_KEY, BTN_MODE, 1);
    send(pad0, EV_KEY, BTN_MODE, 0);
    spin(150);
    check(guides == 1, QStringLiteral("Guide: two at once (two nodes of one controller) count once"));
    send(pad0, EV_ABS, ABS_HAT0Y, 1);
    send(pad0, EV_ABS, ABS_HAT0Y, 0);
    send(pad0, EV_KEY, BTN_SOUTH, 1);
    send(pad0, EV_KEY, BTN_SOUTH, 0);
    spin(150);
    check(moves.isEmpty() && accepts == 0 && pads.lastBattery() == 55,
          QStringLiteral("closed: the D-pad and A are the game's, not the overlay's"));

    pads.grab(true);
    check(pads.grabbed(), QStringLiteral("open: the controllers are taken"));
    send(pad0, EV_ABS, ABS_HAT0Y, 1);
    send(pad0, EV_ABS, ABS_HAT0Y, 0);
    send(pad1, EV_ABS, ABS_X, 32767);
    send(pad1, EV_ABS, ABS_X, 0);
    send(pad0, EV_KEY, BTN_SOUTH, 1);
    send(pad0, EV_KEY, BTN_SOUTH, 0);
    send(pad0, EV_KEY, BTN_EAST, 1);
    send(pad0, EV_KEY, BTN_EAST, 0);
    waitFor([&]() { return backs > 0; });
    check(moves == QStringList({QStringLiteral("down"), QStringLiteral("right")}) && accepts == 1 && backs == 1,
          QStringLiteral("open: D-pad, stick, A and B move through the overlay (%1)").arg(moves.join(QLatin1Char(','))));
    moves.clear();
    send(pad0, EV_ABS, ABS_HAT0X, -1);
    spin(700);
    send(pad0, EV_ABS, ABS_HAT0X, 0);
    check(moves.size() >= 3 && moves.size() <= 6 && moves.count(QStringLiteral("left")) == moves.size(),
          QStringLiteral("open: a direction held repeats (%1 steps in 0.7 s)").arg(moves.size()));

    // The shell stood still for a moment, and the kernel threw events away (SYN_DROPPED). In them somebody let go of the D-pad and
    // of Guide: no more steps, and A is not a part of Guide's shortcut (B356).
    const auto lost = [&](int fd) { send(fd, EV_SYN, SYN_DROPPED, 0); };
    moves.clear();
    accepts = 0;
    const int guidesBefore = guides;
    send(pad0, EV_ABS, ABS_HAT0X, 1);
    send(pad0, EV_KEY, BTN_MODE, 1);
    waitFor([&]() { return !moves.isEmpty(); });
    lost(pad0);
    spin(700);
    send(pad0, EV_KEY, BTN_SOUTH, 1);
    send(pad0, EV_KEY, BTN_SOUTH, 0);
    waitFor([&]() { return accepts > 0; }, 300);
    check(moves == QStringList(QStringLiteral("right")) && accepts == 1 && guides == guidesBefore,
          QStringLiteral("events lost, and you let go in them: nothing is held any more (%1 steps, A %2 times)").arg(moves.size()).arg(accepts));
    // What is held at that moment goes on: a direction. Guide does nothing until the next press: nobody knows what else was pressed.
    for (const bool buttons : {false, true}) {
        moves.clear();
        if (buttons)
            downNow[BTN_DPAD_DOWN] = true;
        else
            axisNow[ABS_HAT0Y] = 1;
        lost(pad0);
        spin(700);
        downNow[BTN_DPAD_DOWN] = false;
        axisNow[ABS_HAT0Y] = 0;
        send(pad0, buttons ? EV_KEY : EV_ABS, buttons ? BTN_DPAD_DOWN : ABS_HAT0Y, 0);
        spin(100);
        const qsizetype steps = moves.size();
        spin(500);
        check(steps >= 3 && steps <= 6 && moves.size() == steps && moves.count(QStringLiteral("down")) == steps,
              QStringLiteral("events lost, and a direction is held (%1): it moves until you let go (%2 steps)")
                  .arg(buttons ? QStringLiteral("D-pad buttons") : QStringLiteral("hat")).arg(moves.size()));
    }
    downNow[BTN_MODE] = true;
    lost(pad0);
    spin(100);
    downNow[BTN_MODE] = false;
    send(pad0, EV_KEY, BTN_MODE, 0);
    spin(150);
    const int guidesHeld = guides;
    send(pad0, EV_KEY, BTN_MODE, 1);
    send(pad0, EV_KEY, BTN_MODE, 0);
    waitFor([&]() { return guides > guidesHeld; });
    check(guidesHeld == guidesBefore && guides == guidesBefore + 1,
          QStringLiteral("events lost, and Guide is down: nothing when you let go, the next press works (%1, %2)")
              .arg(guidesHeld - guidesBefore).arg(guides - guidesBefore));
    pads.grab(false);

    const int pad2 = fifo(QStringLiteral("event2"), QStringLiteral("DualSense Wireless Controller"));
    waitFor([&]() { return pads.count() == 3; });
    check(pads.count() == 3, QStringLiteral("a controller plugged in is seen"));
    pads.setHoldMode(true);
    spin(350);   // past the double-press guard
    send(pad2, EV_KEY, BTN_MODE, 1);
    spin(300);
    const int beforeHold = guides;
    waitFor([&]() { return guides > beforeHold; }, 1500);
    send(pad2, EV_KEY, BTN_MODE, 0);
    check(guides == beforeHold + 1 && pads.lastName() == QLatin1String("DualSense Wireless Controller")
              && pads.lastBattery() == -1,
          QStringLiteral("hold mode: Guide while the button is still down; no battery reported: -1"));
    ::close(pad2);
    QFile::remove(input + QStringLiteral("/event2"));
    waitFor([&]() { return pads.count() == 2; });
    check(pads.count() == 2, QStringLiteral("a controller unplugged is let go"));

    pads.setEnabled(false);
    check(pads.count() == 0 && !pads.enabled(), QStringLiteral("off again: every controller closed"));
    qputenv("GAMESCOPE_WAYLAND_DISPLAY", "gamescope-0");
    pads.setEnabled(true);
    check(!pads.available() && !pads.enabled() && pads.count() == 0,
          QStringLiteral("gamescope (Console mode): no overlay, Steam's Guide menu is in charge"));
    ::close(pad0);
    ::close(pad1);

    std::printf("\n%s\n", failures ? qPrintable(QStringLiteral("%1 check(s) failed.").arg(failures))
                                   : "All controller overlay input checks passed.");
    return failures ? 1 : 0;
}
