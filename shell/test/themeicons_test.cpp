// Test of the icons that apps bring into the icon theme (ThemeIcons, B694): whose icon is it, which of its files is drawn, and one that is
// work without an end holds nothing up. With a small computer in a temporary folder: BugOS's own icons in usr/, a folder that Flatpak exports,
// and a home folder. No D-Bus needed; nothing on your computer changes.
#include "../src/picturereader.h"
#include "../src/themeicons.h"
#include "hostile.h"

#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QIcon>
#include <QImage>
#include <QPalette>
#include <QTemporaryDir>
#include <QThread>

#include <cstdio>

static int failures = 0;
static void check(bool good, const QString &what)
{
    std::printf("%s%s\n", good ? "OK    " : "FOUT  ", qPrintable(what));
    std::fflush(stdout);
    if (!good)
        ++failures;
}

static void write(const QString &path, const QByteArray &text)
{
    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile file(path);
    if (!file.open(QIODevice::WriteOnly) || file.write(text) != text.size())
        std::fprintf(stderr, "themeicons-test: cannot write %s\n", qPrintable(path));
}

static void png(const QString &path, int side, const char *colour)
{
    QDir().mkpath(QFileInfo(path).absolutePath());
    QImage picture(side, side, QImage::Format_RGB32);
    picture.fill(QColor(QLatin1String(colour)));
    picture.save(path);
}

// The colour in the middle; "" when there is no picture, or when it has not exactly this many pixels.
static QString middle(const QPixmap &pixmap, const QSize &size)
{
    return pixmap.size() == size ? pixmap.toImage().pixelColor(size.width() / 2, size.height() / 2).name(QColor::HexArgb) : QString();
}
static QString colour(const QString &name, int side = 48)
{
    return middle(ThemeIcons::pixmap(name, QSize(side, side)), QSize(side, side));
}
static const QString BLUE = QStringLiteral("#ff0000ff"), LIME = QStringLiteral("#ff00ff00"), RED = QStringLiteral("#ffff0000"), YELLOW = QStringLiteral("#ffffff00"),
                     WHITE = QStringLiteral("#ffffffff"), GREY = QStringLiteral("#ff808080");

int main(int argc, char *argv[])
{
    if (PictureReader::isReader(argc, argv))   // the process that reads what can be a lot of work is the same program
        return PictureReader::run(argc, argv);
    QTemporaryDir tmp;
    const QString T = QFileInfo(tmp.path()).canonicalFilePath(), usr = T + QStringLiteral("/usr/share/icons/"), exports = T + QStringLiteral("/exports/icons/"),
                  home = T + QStringLiteral("/home/.local/share/icons/"), apps = T + QStringLiteral("/exports/applications/");
    qputenv("BUGOS_USR", (T + QStringLiteral("/usr")).toUtf8());
    qputenv("HOME", (T + QStringLiteral("/home")).toUtf8());
    qputenv("XDG_DATA_HOME", (T + QStringLiteral("/home/.local/share")).toUtf8());
    qputenv("XDG_DATA_DIRS", (T + QStringLiteral("/exports:") + T + QStringLiteral("/usr/share")).toUtf8());
    qputenv("BUGOS_PROC", (T + QStringLiteral("/proc")).toUtf8());
    write(T + QStringLiteral("/proc/self/mountinfo"), "22 1 0:20 / / rw - ext4 /dev/sda1 rw\n");

    // The theme of the system, and hicolor behind it, where apps put theirs.
    write(usr + QStringLiteral("Own/index.theme"), "[Icon Theme]\nName=Own\nInherits=hicolor\nDirectories=apps/48\n[apps/48]\nSize=48\nMinSize=1\nMaxSize=512\nType=Scalable\n");
    QByteArray index = "[Icon Theme]\nName=Hicolor\nDirectories=scalable/apps,16x16/apps,48x48/apps,128x128/apps\n[scalable/apps]\nSize=48\nMinSize=1\nMaxSize=512\nType=Scalable\n";
    for (const char *side : {"16", "48", "128"})
        index += QByteArray("[") + side + "x" + side + "/apps]\nSize=" + side + "\nType=Threshold\n";
    write(exports + QStringLiteral("hicolor/index.theme"), index);
    write(usr + QStringLiteral("hicolor/index.theme"), index);
    for (const char *name : {"ours", "both", "text-x-generic"})
        write(usr + QStringLiteral("Own/apps/48/%1.svg").arg(QLatin1String(name)), svg("blue"));
    write(usr + QStringLiteral("Own/apps/48/application-x-executable.svg"), svg("gray"));
    write(usr + QStringLiteral("hicolor/scalable/apps/plain.svg"), svg("blue"));
    // What apps bring.
    const QString drawings = exports + QStringLiteral("hicolor/scalable/apps/");
    for (const char *name : {"org.x.good", "both", "plain", "org.x.some"})
        write(drawings + QLatin1String(name) + QStringLiteral(".svg"), svg("lime"));
    write(drawings + QStringLiteral("org.x.evil.svg"), hostile());
    write(drawings + QStringLiteral("org.x.wide.svg"), svg("lime", 32));
    write(drawings + QStringLiteral("org.x.ink.svg"),
          svg("currentColor", 64, "<style type=\"text/css\" id=\"current-color-scheme\">.ColorScheme-Text{color:#0000ff}</style>").replace("<rect", "<rect class=\"ColorScheme-Text\""));
    for (const auto &[side, ink] : {std::pair(16, "red"), std::pair(48, "yellow"), std::pair(128, "white")})
        png(exports + QStringLiteral("hicolor/%1x%1/apps/org.x.sizes.png").arg(side), side, ink);
    png(exports + QStringLiteral("hicolor/16x16/apps/org.x.some.png"), 16, "red");
    write(home + QStringLiteral("Own/apps/48/mine.svg"), svg("lime"));
    // Their launchers.
    for (const auto &[app, icon] : {std::pair("org.x.good", QStringLiteral("org.x.good")), std::pair("org.x.evil", QStringLiteral("org.x.evil")), std::pair("ours", QStringLiteral("ours")),
                                    std::pair("org.x.path", drawings + QStringLiteral("org.x.good.svg")), std::pair("ours.path", usr + QStringLiteral("Own/apps/48/ours.svg")),
                                    std::pair("org.x.out", QStringLiteral("../../../../../exports/icons/hicolor/scalable/apps/org.x.evil"))})
        write(apps + QLatin1String(app) + QStringLiteral(".desktop"), QStringLiteral("[Desktop Entry]\nType=Application\nName=X\nExec=true\nIcon=%1\n").arg(icon).toUtf8());

    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    QIcon::setThemeSearchPaths({home, exports, usr});
    QIcon::setThemeName(QStringLiteral("Own"));

    // Is there one?
    QElapsedTimer clock;
    clock.start();
    const QString longName = QStringLiteral("q") + QStringLiteral("-a").repeated(4000);
    const bool names = ThemeIcons::exists(QStringLiteral("ours")) && ThemeIcons::exists(QStringLiteral("org.x.good")) && !ThemeIcons::exists(QStringLiteral("nothing"))
        && !ThemeIcons::exists(QString()) && !ThemeIcons::exists(QStringLiteral("../../../../exports/icons/hicolor/scalable/apps/org.x.good"))
        && !ThemeIcons::exists(longName) && ThemeIcons::pixmap(longName, QSize(48, 48)).isNull();
    check(names && clock.elapsed() < 3000,
          QStringLiteral("there is an icon of the system and of an app with this name, and none with another one, a path or a name of 8 kB (%1 ms)").arg(clock.elapsed()));

    // Whose is it?
    check(colour(QStringLiteral("ours")) == BLUE && colour(QStringLiteral("org.x.good")) == LIME && colour(QStringLiteral("nothing")).isEmpty(),
          QStringLiteral("an icon of the system, one of an app, and none (%1, %2, '%3')").arg(colour(QStringLiteral("ours")), colour(QStringLiteral("org.x.good")), colour(QStringLiteral("nothing"))));
    check(colour(QStringLiteral("both")) == BLUE && colour(QStringLiteral("plain")) == LIME && colour(QStringLiteral("mine")) == LIME,
          QStringLiteral("the theme in use comes before what an app puts in hicolor; in the same theme your own folders come first (%1, %2, %3)")
              .arg(colour(QStringLiteral("both")), colour(QStringLiteral("plain")), colour(QStringLiteral("mine"))));
    check(colour(QStringLiteral("org.x.good.svg")) == LIME && colour(QStringLiteral("org.x.good-nothere-at-all")) == LIME,
          QStringLiteral("... also by the other names that KDE's loader takes for it (%1, %2)").arg(colour(QStringLiteral("org.x.good.svg")), colour(QStringLiteral("org.x.good-nothere-at-all"))));

    // Which of its files?
    QStringList sizes;
    for (const int side : {16, 48, 64, 300})
        sizes << colour(QStringLiteral("org.x.sizes"), side);
    check(sizes == QStringList({RED, YELLOW, WHITE, WHITE}), QStringLiteral("the picture of that size, or else the next larger one, or the largest (%1)").arg(sizes.join(QLatin1Char(' '))));
    check(colour(QStringLiteral("org.x.some"), 16) == RED && colour(QStringLiteral("org.x.some"), 20) == LIME,
          QStringLiteral("... and a drawing for every size that has no picture (%1, %2)").arg(colour(QStringLiteral("org.x.some"), 16), colour(QStringLiteral("org.x.some"), 20)));
    const QImage wide = ThemeIcons::pixmap(QStringLiteral("org.x.wide"), QSize(48, 48)).toImage();
    check(wide.size() == QSize(48, 48) && qAlpha(wide.pixel(24, 5)) == 0 && wide.pixelColor(24, 24).name(QColor::HexArgb) == LIME && qAlpha(wide.pixel(24, 43)) == 0,
          QStringLiteral("one that is not square is in the middle, and not stretched"));

    // The colours of the theme, as KDE's loader puts them in.
    QStringList inks;
    for (const Qt::GlobalColor ink : {Qt::red, Qt::white, Qt::red}) {
        QPalette palette = QGuiApplication::palette();
        palette.setColor(QPalette::WindowText, ink);
        QGuiApplication::setPalette(palette);
        inks << colour(QStringLiteral("org.x.ink"));
    }
    check(inks == QStringList({RED, WHITE, RED}), QStringLiteral("an icon in the colour of the text follows the light and the dark theme (%1)").arg(inks.join(QLatin1Char(' '))));

    // An app that comes and goes. (The date of a folder has steps of a few milliseconds.)
    QThread::msleep(30);
    write(drawings + QStringLiteral("org.x.new.svg"), svg("lime"));
    const bool came = ThemeIcons::exists(QStringLiteral("org.x.new")) && colour(QStringLiteral("org.x.new")) == LIME;
    QThread::msleep(30);
    write(home + QStringLiteral("hicolor/48x48/apps/org.x.first.svg"), svg("lime"));   // the first app in a folder that was not there
    const bool first = colour(QStringLiteral("org.x.first")) == LIME;
    QThread::msleep(30);
    QFile::remove(drawings + QStringLiteral("org.x.new.svg"));
    check(came && first && colour(QStringLiteral("org.x.new")).isEmpty(), QStringLiteral("a new app has its icon at once, and one that is gone has none (%1, %2)").arg(came).arg(first));

    // One that is work without an end.
    clock.restart();
    const QString evil = colour(QStringLiteral("org.x.evil"));
    const qint64 once = clock.restart();
    const QString again = colour(QStringLiteral("org.x.evil"), 24) + colour(QStringLiteral("org.x.evil-x"), 32) + colour(QStringLiteral("org.x.evil.svg"), 64);
    const qint64 more = clock.elapsed();
    check(evil.isEmpty() && again.isEmpty() && once < 8000 && more < 500 && colour(QStringLiteral("org.x.good"), 40) == LIME,
          QStringLiteral("one that never ends is not drawn, and that takes its time only once: %1 ms, and then %2 ms for three other sizes and names").arg(once).arg(more));

    // On the taskbar: KDE's list gives an icon, and Kirigami draws that.
    const ThemeIcons icons;
    const auto taskbar = [&icons](const char *app, const QIcon &icon) {
        return icons.safe(QVariant::fromValue(icon), QStringLiteral("applications:%1.desktop").arg(QLatin1String(app))).value<QIcon>();
    };
    const QIcon ours = QIcon::fromTheme(QStringLiteral("ours")), good = taskbar("org.x.good", QIcon::fromTheme(QStringLiteral("org.x.good")));
    check(taskbar("ours", ours).cacheKey() == ours.cacheKey() && taskbar("ours.path", ours).cacheKey() == ours.cacheKey(), QStringLiteral("the taskbar: an icon of the system is left as it is"));
    const QPixmap sharp = good.pixmap(QSize(24, 24), 2.0);
    check(good.name().isEmpty() && middle(sharp, QSize(48, 48)) == LIME && sharp.devicePixelRatio() == 2.0,
          QStringLiteral("... one of an app is read when it is drawn, in the pixels of the screen (%1 x %2 at %3, name '%4')").arg(sharp.width()).arg(sharp.height()).arg(sharp.devicePixelRatio()).arg(good.name()));
    const auto drawn = [](const QIcon &icon) { return middle(icon.pixmap(QSize(24, 24), 1.0), QSize(24, 24)); };
    check(drawn(taskbar("org.x.path", QIcon())) == LIME && drawn(taskbar("not.known", QIcon::fromTheme(QStringLiteral("org.x.good")))) == LIME
              && taskbar("not.known", QIcon::fromTheme(QStringLiteral("org.x.good"))).name().isEmpty(),
          QStringLiteral("... also with a path in its launcher, and by the icon of its window"));
    check(drawn(taskbar("org.x.evil", QIcon::fromTheme(QStringLiteral("org.x.evil")))) == GREY && drawn(taskbar("org.x.out", QIcon::fromTheme(QStringLiteral("ours")))) == GREY,
          QStringLiteral("... and one that never ends, or a name that leaves the folders of the theme, looks as any other program"));

    std::printf("%d failure(s).\n", failures);
    return failures > 0;
}
