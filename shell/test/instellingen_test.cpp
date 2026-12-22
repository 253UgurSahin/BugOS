// Test of the wallpaper choice of bugos-shell (Instellingen::achtergrondBeeld): light, dark and true black.
//
// True black (OLED, Settings > Appearance) shows BugOS's own Dot in its true-black version (contents/images_black):
// with nothing chosen, with the package chosen ("Dot (light and dark)") and with its dark picture ("Dot (dark)").
// Everything else stays exactly as it is: the light Dot you picked, your own photo, another wallpaper package, and
// light or plain dark.
//
// Uses the real Dot from the repository (BUGOS_ACHTERGROND_PAKKET, as tools/test_shell_dbus.sh sets it) and a
// temporary ~/.config/bugos. Nothing on your computer changes. No D-Bus needed.
//
// Also: which pinned apps are installed, and the names of the app shortcuts on the desktop.
//
// Usage: instellingen-test <path to the BugOS wallpaper package>
#include "../src/instellingen.h"

#include <QCoreApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QTemporaryDir>
#include <QThread>

#include <cstdio>
#include <fcntl.h>
#include <memory>
#include <sys/stat.h>
#include <unistd.h>

static int failures = 0;
static void check(bool good, const QString &what)
{
    std::printf("%s%s\n", good ? "OK    " : "FOUT  ", qPrintable(what));
    std::fflush(stdout);
    if (!good)
        ++failures;
}

static void touch(const QString &path)
{
    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile f(path);
    if (f.open(QIODevice::WriteOnly))
        f.write("x");
}

int main(int argc, char *argv[])
{
    if (argc < 2) {
        std::fprintf(stderr, "Usage: instellingen-test <wallpaper package>\n");
        return 2;
    }
    QTemporaryDir tmp;
    const QString T = tmp.path();
    qputenv("XDG_CONFIG_HOME", (T + QStringLiteral("/config")).toUtf8());
    qputenv("XDG_DATA_HOME", (T + QStringLiteral("/data")).toUtf8());
    const QString package = QFileInfo(QString::fromLocal8Bit(argv[1])).canonicalFilePath();
    qputenv("BUGOS_ACHTERGROND_PAKKET", package.toUtf8());
    QCoreApplication app(argc, argv);

    Instellingen settings;
    const QString dark = package + QStringLiteral("/contents/images_dark/");
    const QString black = package + QStringLiteral("/contents/images_black/");
    const QString light = package + QStringLiteral("/contents/images/");
    auto choose = [&settings](const QString &text) { settings.bewaar(QStringLiteral("achtergrond"), text); };
    auto picture = [&settings](bool darkOn, bool blackOn) { return settings.achtergrondBeeld(darkOn, blackOn); };

    check(QFileInfo::exists(black + QStringLiteral("3840x2160.jpg")) && QFileInfo::exists(black + QStringLiteral("3840x2400.jpg")),
          QStringLiteral("the Dot has a true-black version in contents/images_black (the same sizes as the dark one)"));

    // Nothing chosen: BugOS's own package.
    check(picture(true, true).startsWith(black), QStringLiteral("nothing chosen, dark + true black: the black Dot (%1)").arg(picture(true, true)));
    check(picture(true, false).startsWith(dark), QStringLiteral("nothing chosen, dark: the dark Dot, as before (%1)").arg(picture(true, false)));
    check(picture(false, true).startsWith(light) && picture(false, false) == picture(false, true),
          QStringLiteral("nothing chosen, light: the light Dot, true black does nothing in light (%1)").arg(picture(false, true)));
    check(settings.achtergrondBeeld(true) == picture(true, false),
          QStringLiteral("the old call with one argument is plain dark"));
    check(QFileInfo(picture(true, true)).fileName() == QFileInfo(picture(true, false)).fileName(),
          QStringLiteral("the black picture has the same size as the dark one would have"));

    // "Dot (light and dark)": the package itself.
    choose(package + QStringLiteral("\n"));
    check(picture(true, true).startsWith(black) && picture(true, false).startsWith(dark) && picture(false, true).startsWith(light),
          QStringLiteral("'Dot (light and dark)' chosen: black, dark and light as with nothing chosen"));
    choose(QStringLiteral("file://") + package + QStringLiteral("\n"));
    check(picture(true, true).startsWith(black), QStringLiteral("the package as a file:// address: also black"));

    // "Dot (dark)": its dark picture.
    choose(dark + QStringLiteral("3840x2160.jpg\n"));
    check(picture(true, true) == black + QStringLiteral("3840x2160.jpg"),
          QStringLiteral("'Dot (dark)' chosen, true black: the black picture of the same size (%1)").arg(picture(true, true)));
    check(picture(true, false) == dark + QStringLiteral("3840x2160.jpg") && picture(false, false) == dark + QStringLiteral("3840x2160.jpg"),
          QStringLiteral("'Dot (dark)' chosen, without true black: unchanged"));
    check(picture(false, true) == dark + QStringLiteral("3840x2160.jpg"),
          QStringLiteral("'Dot (dark)' chosen, light with true black remembered: unchanged (true black only counts in dark)"));

    // "Dot (light)": a light picture you chose stays light.
    choose(light + QStringLiteral("3840x2160.jpg\n"));
    check(picture(true, true) == light + QStringLiteral("3840x2160.jpg"),
          QStringLiteral("'Dot (light)' chosen, dark + true black: stays the light picture you chose"));

    // Your own photo: never touched.
    const QString photo = T + QStringLiteral("/data/wallpapers/bugos-eigen/holiday-1.jpg");
    QDir().mkpath(QFileInfo(photo).absolutePath());
    QFile::copy(light + QStringLiteral("3840x2160.jpg"), photo);
    choose(photo + QStringLiteral("\n"));
    check(picture(true, true) == photo && picture(true, false) == photo && picture(false, true) == photo,
          QStringLiteral("your own photo: exactly that photo, in light, dark and true black"));
    check(settings.achtergrondBeeld(true, true, true).startsWith(black) && settings.achtergrondBeeld(false, false, true).startsWith(light),
          QStringLiteral("the shell cannot show that photo: BugOS's own is there too"));

    // Your own photo in a folder that happens to be called images_dark, next to an images_black: still your photo.
    const QString other = T + QStringLiteral("/data/wallpapers/other");
    touch(other + QStringLiteral("/contents/images/a.jpg"));
    touch(other + QStringLiteral("/contents/images_dark/a.jpg"));
    touch(other + QStringLiteral("/contents/images_black/a.jpg"));
    choose(other + QStringLiteral("/contents/images_dark/a.jpg\n"));
    check(picture(true, true) == other + QStringLiteral("/contents/images_dark/a.jpg"),
          QStringLiteral("a dark picture of another package: no black version, even if it has an images_black folder"));
    // Another wallpaper package: its own light and dark, never a black one.
    choose(other + QStringLiteral("\n"));
    check(picture(true, true) == other + QStringLiteral("/contents/images_dark/a.jpg")
              && picture(false, true) == other + QStringLiteral("/contents/images/a.jpg"),
          QStringLiteral("another wallpaper package: its dark picture with true black (%1)").arg(picture(true, true)));

    // A choice that is gone (a deleted photo): back to the default, and then the black Dot.
    choose(T + QStringLiteral("/gone.jpg\n"));
    check(picture(true, true).startsWith(black), QStringLiteral("a chosen photo that is gone: the default, in black"));

    // Is the app of a pinned launcher installed? Wine puts each Windows program in folders below applications/, and the id
    // of such a file has '-' for every '/', with the spaces of its name. It was never found, so it was never on the taskbar (B202).
    const QString programs = T + QStringLiteral("/data/applications/");
    for (const QString &file : {QStringLiteral("firefox.desktop"), QStringLiteral("wine/Programs/7-Zip/7-Zip File Manager.desktop"),
                                QStringLiteral("wine/Programs/100% Orange Juice (x86).desktop")}) {
        touch(programs + file);
        QFile f(programs + file);
        if (f.open(QIODevice::WriteOnly))
            f.write("[Desktop Entry]\nType=Application\nName=x\n");
    }
    touch(T + QStringLiteral("/data/outside.desktop"));
    auto installed = [&settings](const char *id) { return settings.appBestaat(QStringLiteral("applications:") + QString::fromUtf8(id)); };
    check(installed("firefox.desktop") && !installed("chrome.desktop"), QStringLiteral("a pinned app: installed or not"));
    check(installed("wine-Programs-7-Zip-7-Zip File Manager.desktop") && installed("wine-Programs-100% Orange Juice (x86).desktop"),
          QStringLiteral("a pinned Windows program is found in Wine's folders"));
    check(!installed("wine-Programs-7-Zip-Other.desktop") && !installed("..-outside.desktop") && !installed("wine-..-..-outside.desktop")
              && !installed("wine/Programs/7-Zip/7-Zip File Manager.desktop") && !installed(".desktop"),
          QStringLiteral("one that is gone, or an id that leaves the folder: not found"));

    // The name of an app shortcut on the desktop comes from the file itself. A link to a pipe stopped the whole shell there: opening
    // a pipe waits for somebody to write to it (B355).
    const QString desk = T + QStringLiteral("/Desktop/");
    touch(desk + QStringLiteral("game.desktop"));
    QFile game(desk + QStringLiteral("game.desktop")), large(desk + QStringLiteral("large.desktop"));
    if (game.open(QIODevice::WriteOnly) && large.open(QIODevice::WriteOnly)) {
        game.write("[Desktop Entry]\nType=Application\nName=My game\n");
        large.write("[Desktop Entry]\nType=Application\nName=Large\n#" + QByteArray(2 * 1024 * 1024, 'x') + "\n");
        game.close();
        large.close();
    }
    const QByteArray pipe = QFile::encodeName(T + QStringLiteral("/pipe"));
    mkfifo(pipe.constData(), 0600);
    QFile::link(QString::fromUtf8(pipe), desk + QStringLiteral("pipe.desktop"));
    QFile::link(desk + QStringLiteral("game.desktop"), desk + QStringLiteral("link.desktop"));
    const std::unique_ptr<QThread> writer(QThread::create([&pipe]() {   // so that this test ends, whatever happens
        QThread::sleep(2);
        const int fd = ::open(pipe.constData(), O_WRONLY | O_NONBLOCK);
        if (fd >= 0)
            ::close(fd);
    }));
    writer->start();
    QElapsedTimer clock;
    clock.start();
    const auto name = [&](const char *file) { return settings.desktopNaam(desk + QLatin1String(file)); };
    const QString ofPipe = name("pipe.desktop");
    const qint64 took = clock.elapsed();
    writer->wait();
    check(ofPipe.isEmpty() && took < 1000, QStringLiteral("a shortcut that is a link to a pipe: no name, and no waiting (%1 ms)").arg(took));
    check(name("game.desktop") == QLatin1String("My game") && name("link.desktop") == QLatin1String("My game") && name("large.desktop").isEmpty()
              && name("gone.desktop").isEmpty(),
          QStringLiteral("a shortcut, and a link to one: its name; not of a file of 2 MB (%1, %2, %3)")
              .arg(name("game.desktop"), name("link.desktop"), name("large.desktop")));

    std::printf("\n%d fout(en)\n", failures);
    return failures ? 1 : 0;
}
