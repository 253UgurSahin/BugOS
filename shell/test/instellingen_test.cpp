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
// Also: which pinned apps are installed, and have an icon that KDE's task list can read.
//
// Usage: instellingen-test <path to the BugOS wallpaper package>
#include "../src/instellingen.h"
#include "../src/picturereader.h"
#include "hostile.h"
#include "silentdrive.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QImageReader>
#include <QTemporaryDir>
#include <QTimer>

#include <cstdio>
#include <sys/stat.h>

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
    if (PictureReader::isReader(argc, argv))   // the process that reads what can be a lot of work is the same program
        return PictureReader::run(argc, argv);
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
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);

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

    // The icon in a launcher can be a file. KDE's task list reads that itself, on the thread of the desktop: with one that never ends there
    // was no taskbar any more, at every sign-in (B694).
    {
        const QString icons = T + QStringLiteral("/icons/");
        QDir().mkpath(icons);
        QImage picture(48, 48, QImage::Format_RGB32);
        picture.fill(Qt::green);
        picture.save(icons + QStringLiteral("photo.png"));
        for (const auto &[name, text] : {std::pair("drawing.svg", svg("lime")), std::pair("endless.svg", hostile()), std::pair("endless.png", hostile()),
                                         std::pair("document.png", QByteArray("%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 9 9\n{} loop\n")), std::pair("text.png", QByteArray("no icon"))}) {
            QFile f(icons + QLatin1String(name));
            if (f.open(QIODevice::WriteOnly))
                f.write(text);
        }
        mkfifo(QFile::encodeName(icons + QStringLiteral("pipe.svg")).constData(), 0600);
        QStringList shown;
        const qint64 ms = took("icons that are files", [&] {
            for (const QString name : {QStringLiteral("photo.png"), QStringLiteral("drawing.svg"), QStringLiteral("text.png"), QStringLiteral("gone.svg"), QString(), QStringLiteral("endless.svg"),
                                       QStringLiteral("endless.png"), QStringLiteral("document.png"), QStringLiteral("pipe.svg")}) {
                const QString app = QStringLiteral("icon-") + QString(name).replace(QLatin1Char('.'), QLatin1Char('-'));
                QFile f(programs + app + QStringLiteral(".desktop"));
                if (f.open(QIODevice::WriteOnly))
                    f.write("[Desktop Entry]\nType=Application\nName=x\nIcon=" + (icons + name).toUtf8() + "\n");
                f.close();
                if (settings.appBestaat(QStringLiteral("applications:") + app + QStringLiteral(".desktop")))
                    shown << name;
            }
        });
        QStringList right{QStringLiteral("photo.png"), QStringLiteral("drawing.svg"), QStringLiteral("text.png"), QStringLiteral("gone.svg"), QString()};
        if (!QImageReader::supportedImageFormats().contains("eps"))
            right << QStringLiteral("document.png");   // a program too; without KDE's reader for it nobody starts that
        check(shown == right && ms < 15000, QStringLiteral("a pinned app with an icon that never ends, or a pipe, is not on the taskbar; any other one is (%1; %2 ms)").arg(shown.join(QStringLiteral(", "))).arg(ms));
    }

    // What is on a network drive that is off: the wallpaper you chose, a photo that an app wants to make that, and the launcher of a pinned
    // app. Whoever asks that drive something waits, sometimes for good: no taskbar at sign-in (B679).
    {
        const SilentDrive nas(T);
        const QString beach = nas.path + QStringLiteral("/beach.jpg");
        QFile::copy(light + QStringLiteral("3840x2160.jpg"), beach);
        QDir().mkpath(nas.path + QStringLiteral("/programs"));
        for (const char *file : {"/Far.desktop", "/programs/Game.desktop"}) {
            QFile f(nas.path + QLatin1String(file));
            if (f.open(QIODevice::WriteOnly))
                f.write("[Desktop Entry]\nType=Application\nName=x\n");
        }
        QFile::link(nas.path + QStringLiteral("/Far.desktop"), programs + QStringLiteral("far.desktop"));
        QFile::link(nas.path + QStringLiteral("/programs"), programs + QStringLiteral("wine/NAS"));
        choose(beach + QLatin1Char('\n'));
        const auto state = [&] {
            return QStringList{picture(false, false), QString::number(installed("far.desktop")), QString::number(installed("wine-NAS-Game.desktop"))};
        };
        const QStringList there{beach, QStringLiteral("1"), QStringLiteral("1")};
        check(state() == there, QStringLiteral("a wallpaper and two pinned apps on a network drive (%1)").arg(state().join(QStringLiteral(", "))));

        int told = 0;
        QObject::connect(&settings, &Instellingen::driveAnswers, [&told] { ++told; });
        nas.silent(true);
        QStringList off;
        const qint64 ms = took("the wallpaper and the pinned apps", [&] { off = state(); });
        check(off.value(0).startsWith(light) && off.mid(1) == QStringList{QStringLiteral("0"), QStringLiteral("0")} && installed("firefox.desktop") && ms < 1000,
              QStringLiteral("it does not answer: the wallpaper of BugOS, and the taskbar without those two (%1; %2 ms)").arg(off.join(QStringLiteral(", "))).arg(ms));
        const int before = told;
        nas.silent(false);
        for (int i = 0; i < 100 && told == 0; ++i)
            QCoreApplication::processEvents(QEventLoop::WaitForMoreEvents, 20);
        check(state() == there && before == 0 && told == 1, QStringLiteral("it answers again: the shell hears that, and everything is as you chose it"));

        // An app asks for a photo that is there. The desktop goes on, also while a slow drive takes its time.
        qint64 longest = 0;
        const auto fromApp = [&](const QString &photo, int answersAfter) {
            QString said = QStringLiteral("nothing yet");
            bool done = false;
            longest = took("a photo from an app as the wallpaper", [&] {
                settings.achtergrondVanBuiten(photo, [&](const QString &error) {
                    said = error;
                    done = true;
                });
            });
            QTimer::singleShot(answersAfter, &settings, [&] { QFile::remove(nas.path + QStringLiteral(".off")); });
            took("the answer to that app", [&] {
                while (!done)
                    QCoreApplication::processEvents(QEventLoop::WaitForMoreEvents, 20);
            });
            return said;
        };
        const auto copies = [] { return QDir(Instellingen::eigenAchtergrondMap()).entryList(QDir::Files); };
        const auto isCopy = [&](const QString &name) {
            const QString own = picture(false, false);
            return own.startsWith(Instellingen::eigenAchtergrondMap() + name) && QFileInfo(own).size() == QFileInfo(beach).size() && copies().size() == 1;
        };
        nas.silent(true);
        QString said = fromApp(beach, 700);
        check(said.isEmpty() && longest < 100 && isCopy(QStringLiteral("/beach-")),
              QStringLiteral("a photo from an app as the wallpaper, on a slow drive: the desktop goes on, and it is copied as always (%1; %2 ms)").arg(said).arg(longest));
        Instellingen::photoPatience = 300;
        nas.silent(true);
        choose(beach + QLatin1Char('\n'));
        said = fromApp(beach, 600);
        check(!said.isEmpty() && longest < 100 && QFile::exists(nas.path + QStringLiteral(".off")) && settings.lees(QStringLiteral("achtergrond")).startsWith(beach),
              QStringLiteral("the drive does not answer: the app hears it, and your wallpaper stays (%1; %2 ms)").arg(said).arg(longest));
        nas.silent(false);
        const QString desert = T + QStringLiteral("/desert.jpg");
        QFile::copy(beach, desert);
        said = fromApp(desert, 0);
        check(said.isEmpty() && isCopy(QStringLiteral("/desert-")), QStringLiteral("then a photo of this computer: it, and nothing stays behind of the other (%1; %2)").arg(copies().join(QStringLiteral(", ")), said));
        said = fromApp(T + QStringLiteral("/nowhere.jpg"), 0);
        check(!said.isEmpty() && isCopy(QStringLiteral("/desert-")), QStringLiteral("and one that is not there: the app hears it (%1)").arg(said));
    }

    std::printf("\n%d fout(en)\n", failures);
    return failures ? 1 : 0;
}
