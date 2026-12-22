// Test of KdeGlobaal (shell/src/kdeglobaal.cpp): the shell follows kdeglobals [KDE] SingleClick and
// AnimationDurationFactor and [General] font, also when Settings changes them while the shell runs (KConfig writes a new
// file and renames it over the old one). A temporary XDG_CONFIG_HOME; nothing on your computer changes. No D-Bus needed.
#include "../src/kdeglobaal.h"

#include <QCoreApplication>
#include <QDeadlineTimer>
#include <QDir>
#include <QFile>
#include <QSaveFile>
#include <QTemporaryDir>

#include <cstdio>
#include <functional>

static int failures = 0;
static void check(bool good, const QString &what)
{
    std::printf("%s%s\n", good ? "OK    " : "FOUT  ", qPrintable(what));
    std::fflush(stdout);
    if (!good)
        ++failures;
}

// Like KConfig: a new file, renamed over the old one.
static void write(const QString &path, const QByteArray &text)
{
    QSaveFile f(path);
    if (f.open(QIODevice::WriteOnly)) {
        f.write(text);
        f.commit();
    }
}

static bool waitFor(const std::function<bool()> &done)
{
    QDeadlineTimer deadline(3000);
    while (!done() && !deadline.hasExpired())
        QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
    return done();
}

int main(int argc, char *argv[])
{
    QTemporaryDir home;
    qputenv("XDG_CONFIG_HOME", home.path().toUtf8());
    qputenv("XDG_CONFIG_DIRS", (home.path() + QStringLiteral("/none")).toUtf8());
    QCoreApplication app(argc, argv);
    const QString file = home.path() + QStringLiteral("/kdeglobals");

    {
        KdeGlobaal k;
        check(!k.enkeleKlik() && k.animatieFactor() == 1.0,
              QStringLiteral("no kdeglobals: double-click to open, animations at normal length"));
    }
    write(file, "[KDE]\nSingleClick=true\nAnimationDurationFactor=0\n");
    KdeGlobaal k;
    check(k.enkeleKlik() && k.animatieFactor() == 0.0,
          QStringLiteral("SingleClick=true and AnimationDurationFactor=0 are read at start"));

    int changes = 0;
    QObject::connect(&k, &KdeGlobaal::veranderd, [&changes]() { ++changes; });
    write(file, "[KDE]\nSingleClick=false\nAnimationDurationFactor=0.5\n");
    check(waitFor([&]() { return !k.enkeleKlik() && k.animatieFactor() == 0.5; }) && changes >= 1,
          QStringLiteral("a change from Settings (a new file renamed over the old one) arrives while the shell runs"));
    write(file, "[KDE]\nSingleClick=true\nAnimationDurationFactor=1\n");
    check(waitFor([&]() { return k.enkeleKlik() && k.animatieFactor() == 1.0; }),
          QStringLiteral("and a second change too (the renamed file stays watched)"));
    write(file, "[KDE]\nAnimationDurationFactor=nonsense\n");
    check(waitFor([&]() { return !k.enkeleKlik() && k.animatieFactor() == 1.0; }),
          QStringLiteral("a value that is no number: normal length"));
    // Settings > Accessibility > Big letters (B206).
    check(k.fontPoints() == 0.0, QStringLiteral("no letter size in kdeglobals: 0"));
    write(file, "[General]\nfont=Inter,12,-1,5,400,0,0,0,0,0,0,0,0,0,0,1\n");
    check(waitFor([&]() { return k.fontPoints() == 12.0; }), QStringLiteral("Big letters arrives while the shell runs"));
    write(file, "[General]\nfont=Inter,10.5,-1,5,400,0,0,0,0,0,0,0,0,0,0,1\n");
    check(waitFor([&]() { return k.fontPoints() == 10.5; }), QStringLiteral("and another size"));
    write(file, "[General]\nfont=Inter,-1,14,5,400\n");
    check(waitFor([&]() { return k.fontPoints() == 0.0; }), QStringLiteral("a font without a size in points: 0"));
    const int before = changes;
    write(home.path() + QStringLiteral("/other.conf"), "x");
    QCoreApplication::processEvents(QEventLoop::AllEvents, 200);
    check(changes == before, QStringLiteral("another file in ~/.config changing changes nothing"));

    std::printf("\n%s\n", failures ? "Er ging iets mis." : "Alles goed.");
    return failures ? 1 : 0;
}
