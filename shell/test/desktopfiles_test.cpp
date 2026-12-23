// Test of what is in your desktop folder (DesktopFiles), and of the drives that can be silent (Drives) (B679).
//
// This program is linked with silentdrive.cpp: one folder here keeps everybody waiting who asks something about what is in it, as a network
// drive does that is off. The code under test does not know that, and neither does Qt. When the thread of the desktop itself waits for
// it, this test says so and stops.
//
// Only a folder of its own. No D-Bus and no screen needed.
#include "../src/desktopfiles.h"
#include "../src/drives.h"

#include <QCoreApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QTemporaryDir>

#include <atomic>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <functional>
#include <memory>
#include <thread>

#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

extern "C" int silentDriveWaiting();

// The desktop goes on: the longest time between two turns of its loop since 'longest' was 0.
static qint64 now()
{
    return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
static std::atomic<qint64> turn{now()}, longest{0};

static int failures = 0;
static void check(bool good, const QString &what)
{
    std::printf("%s%s\n", good ? "OK    " : "FOUT  ", qPrintable(what));
    std::fflush(stdout);
    turn = now();
    if (!good)
        ++failures;
}
static bool until(const std::function<bool()> &done, int ms = 3000)
{
    QElapsedTimer clock;
    clock.start();
    for (turn = now(); !done(); ) {
        if (clock.elapsed() > ms)
            return false;
        QCoreApplication::processEvents(QEventLoop::AllEvents, 5);
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
        const qint64 last = turn.exchange(now());
        longest = qMax<qint64>(longest, turn - last);
    }
    return true;
}
static void pass(int ms)
{
    until([] { return false; }, ms);
}

static void write(const QString &path, const QByteArray &what = "x")
{
    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile file(path);
    if (file.open(QIODevice::WriteOnly))
        file.write(what);
}

// "name", or "name:mark"
static QString list(const DesktopFiles &files)
{
    QStringList all;
    for (int i = 0; i < files.count(); ++i) {
        const QString mark = files.get(i, QStringLiteral("mark")).toString();
        all << files.get(i, QStringLiteral("fileName")).toString() + (mark.isEmpty() ? mark : QLatin1Char(':') + mark);
    }
    return all.join(QStringLiteral(", "));
}
static QString of(const DesktopFiles &files, const char *name, const char *role)
{
    for (int i = 0; i < files.count(); ++i) {
        if (files.get(i, QStringLiteral("fileName")).toString() == QLatin1String(name))
            return files.get(i, QString::fromLatin1(role)).toString();
    }
    return QStringLiteral("(not there)");
}
static bool becomes(const DesktopFiles &files, const QString &what, int ms = 3000)
{
    return until([&] { return list(files) == what; }, ms);
}

int main(int argc, char *argv[])
{
    QTemporaryDir tmp;
    const QString T = QFileInfo(tmp.path()).canonicalFilePath(), desk = T + QStringLiteral("/desk/"), nas = T + QStringLiteral("/nas");
    const QString off = nas + QStringLiteral(".off"), gone = nas + QStringLiteral(".gone");
    const auto mounts = [&](const QByteArray &list) {
        write(T + QStringLiteral("/proc/self/mountinfo"), list);
        Drives::forget();
    };
    qputenv("BUGOS_PROC", (T + QStringLiteral("/proc")).toUtf8());
    qputenv("SILENT_DRIVE", nas.toUtf8());
    QCoreApplication app(argc, argv);

    std::thread([] {   // the desktop stands still: nobody else can say that
        while (now() - turn < 4000)
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        std::printf("FOUT  the desktop itself waits for the drive that does not answer\n");
        std::fflush(stdout);
        ::_exit(1);
    }).detach();

    // --------------------------------------------------------------------------------- which drives can be silent
    const QByteArray system = "22 1 252:1 / / rw - ext4 /dev/sda1 rw\n30 22 0:30 / /proc/sys/fs/binfmt_misc rw - autofs systemd-1 rw\n"
                              "31 22 0:31 / /boot/efi rw - autofs systemd-1 rw\n32 22 0:32 / /run/user/1000/doc rw - fuse.portal portal rw\n";
    const auto line = [](const QString &place, const char *kind) { return "40 22 0:40 / " + place.toUtf8().replace(' ', "\\040") + " rw shared:7 master:2 - " + kind + " x rw\n"; };
    const auto drive = [&](const QString &path) { return Drives::follow(path).drive.mid(T.size()); };
    for (const char *kind : {"nfs4", "cifs", "fuse.sshfs", "fuse.rclone", "fuse", "9p", "autofs"}) {
        mounts(system + line(nas, kind));
        if (drive(nas + QStringLiteral("/a")) != QLatin1String("/nas"))
            check(false, QStringLiteral("a drive of the kind %1 can be silent").arg(QLatin1String(kind)));
    }
    mounts(system + line(nas, "ext4"));
    check(drive(nas + QStringLiteral("/a")).isEmpty() && Drives::follow(QStringLiteral("/boot/efi/x")).drive.isEmpty()
              && Drives::follow(QStringLiteral("/run/user/1000/doc/x")).drive.isEmpty(),
          QStringLiteral("which drives can be silent: over the network, a phone, a cloud; not a disk, nor what the system opens itself"));
    QDir().mkpath(nas + QStringLiteral("/photos"));
    QDir().mkpath(T + QStringLiteral("/a b/c"));
    QFile::link(nas, T + QStringLiteral("/direct"));
    QFile::link(QStringLiteral("../direct/photos/../music"), T + QStringLiteral("/a b/far"));
    QFile::link(QStringLiteral("../nas/film.mkv"), T + QStringLiteral("/a b/up"));
    QFile::link(QStringLiteral("round"), T + QStringLiteral("/round"));
    write(off);
    mounts(system + line(nas, "nfs4") + line(T + QStringLiteral("/a b/c"), "fuse.sshfs"));
    QElapsedTimer clock;
    clock.start();
    const Drives::Way far = Drives::follow(T + QStringLiteral("/a b/far/2025"));
    check(drive(nas) == QLatin1String("/nas") && drive(T + QStringLiteral("/nas2")).isEmpty() && drive(T + QStringLiteral("/direct/x")) == QLatin1String("/nas")
              && far.drive == nas && far.path == nas + QStringLiteral("/photos/../music/2025") && drive(T + QStringLiteral("/a b/c/d")) == QLatin1String("/a b/c")
              && drive(T + QStringLiteral("/a b/up")) == QLatin1String("/nas") && drive(T + QStringLiteral("/direct/../a b/c")) == QLatin1String("/nas")
              && drive(T + QStringLiteral("/round/x")).isEmpty() && clock.elapsed() < 100,
          QStringLiteral("a path leads to that drive also through other shortcuts, and nobody asks the drive for that (%1)").arg(far.path));

    const QByteArray home = qgetenv("HOME");
    qputenv("HOME", (T + QStringLiteral("/direct/you")).toUtf8());
    mounts(line(nas, "autofs") + line(nas + QStringLiteral("/you"), "nfs4") + line(nas + QStringLiteral("/you/films"), "cifs") + line(T + QStringLiteral("/a b/c"), "fuse.sshfs"));
    const QString sticks = drive(T + QStringLiteral("/a b/c/d"));   // (the first question, with a drive that does not answer: it is not asked)
    QFile::remove(off);
    check(drive(nas + QStringLiteral("/you/letter.odt")).isEmpty() && drive(nas + QStringLiteral("/you/films/a.mkv")) == QLatin1String("/nas/you/films")
              && sticks == QLatin1String("/a b/c"),
          QStringLiteral("the drive with your home folder is none of them: nothing works without it, so it gets the time that it needs"));
    write(off);
    qputenv("HOME", home);
    mounts(system + line(nas, "nfs4") + line(T + QStringLiteral("/a b/c"), "fuse.sshfs"));

    // --------------------------------------------------------------------------------- a question that gets no answer
    const auto there = [](const QString &path) { return Drives::ask(path, [path] { return QFileInfo::exists(path); }); };
    int heard = 0;
    std::atomic<int> told{0};
    Drives::listen(&app, [&told] { ++told; });
    {
        QObject closed;
        Drives::listen(&closed, [&told] { told += 100; });
    }
    clock.restart();
    const auto first = there(nas + QStringLiteral("/photos"));
    const qint64 took = clock.restart();
    const auto second = there(nas + QStringLiteral("/other"));
    const qint64 again = clock.restart();
    const auto other = there(T + QStringLiteral("/a b"));
    check(!first && took >= Drives::PATIENCE && took < 600 && !second && again < 50 && silentDriveWaiting() == 1 && other == true,
          QStringLiteral("a drive that does not answer: after %1 ms the desktop goes on, the next question does not wait (%2 ms), and one thread stays behind (%3)")
              .arg(took).arg(again).arg(silentDriveWaiting()));
    pass(50);
    const qint64 silent = Drives::silentFor(nas);
    QFile::remove(off);
    until([&] { return told > 0; });
    heard = told;
    check(silent >= 50 && heard == 1 && Drives::silentFor(nas) == 0 && there(nas + QStringLiteral("/photos")) == true
              && there(nas + QStringLiteral("/other")) == false && silentDriveWaiting() == 0,
          QStringLiteral("it answers again: whoever listens hears that once, and it gets its questions as before (%1 ms silent, heard %2)").arg(silent).arg(heard));

    // --------------------------------------------------------------------------------- the desktop, as it always was
    QDir().mkpath(desk + QStringLiteral("Steam games"));
    QDir().mkpath(desk + QStringLiteral("albums"));
    write(desk + QStringLiteral("notes.txt"));
    write(desk + QStringLiteral("Budget.ods"));
    write(desk + QStringLiteral("scan"), QByteArray::fromHex("89504e470d0a1a0a0000000d49484452"));
    write(desk + QStringLiteral("empty"), "");
    write(desk + QStringLiteral(".hidden"));
    write(desk + QStringLiteral("game.desktop"), "[Desktop Entry]\nType=Application\nName=My game\nIcon=my-game\n");
    const QString orange = T + QStringLiteral("/a b/100%.png");
    write(orange);
    write(desk + QStringLiteral("100% Orange #1? & co.desktop"), "[Desktop Entry]\nName=Orange\nIcon=" + orange.toUtf8() + "\n");
    write(desk + QStringLiteral("plain.desktop"), "[Desktop Entry]\nType=Application\n");
    write(desk + QStringLiteral("large.desktop"), "[Desktop Entry]\nType=Application\nName=Large\n#" + QByteArray(2 * 1024 * 1024, 'x') + "\n");
    mkfifo(QFile::encodeName(T + QStringLiteral("/pipe")).constData(), 0600);
    QFile::link(T + QStringLiteral("/pipe"), desk + QStringLiteral("pipe.desktop"));   // (whoever opens it waits: B355)
    QFile::link(desk + QStringLiteral("game.desktop"), desk + QStringLiteral("link.desktop"));
    write(QString::fromUtf8(desk.toUtf8()) + QStringLiteral("caf\u00e9 \U0001F600.md"));
    const QByteArray broken = QFile::encodeName(desk) + "not \xff utf8.txt";
    ::close(::creat(broken.constData(), 0600));
    longest = 0;
    auto files = std::make_unique<DesktopFiles>(desk);
    int inserted = 0, removed = 0, moved = 0, different = 0, resets = 0, changes = 0;
    QObject::connect(files.get(), &QAbstractItemModel::rowsInserted, [&] { ++inserted; });
    QObject::connect(files.get(), &QAbstractItemModel::rowsRemoved, [&] { ++removed; });
    QObject::connect(files.get(), &QAbstractItemModel::rowsMoved, [&] { ++moved; });
    QObject::connect(files.get(), &QAbstractItemModel::dataChanged, [&] { ++different; });
    QObject::connect(files.get(), &QAbstractItemModel::modelReset, [&] { ++resets; });
    QObject::connect(files.get(), &DesktopFiles::changed, [&] { ++changes; });
    const auto counts = [&] {
        const QString said = QStringLiteral("%1 new, %2 gone, %3 moved, %4 different, %5 resets, %6 times").arg(inserted).arg(removed).arg(moved).arg(different).arg(resets).arg(changes);
        inserted = removed = moved = different = resets = changes = 0;
        return said;
    };
    const QString normal = QStringLiteral("albums, Steam games, 100% Orange #1? & co.desktop, Budget.ods, caf\u00e9 \U0001F600.md, empty, game.desktop, large.desktop, link.desktop, "
                                          "notes.txt, plain.desktop, scan");
    bool good = becomes(*files, normal);
    QString said = counts();
    check(good && said == QLatin1String("12 new, 0 gone, 0 moved, 0 different, 0 resets, 1 times"),
          QStringLiteral("what is on the desktop, folders first: nothing hidden, no pipe, no name that Qt cannot open (%1; %2)").arg(list(*files), said));
    check(of(*files, "albums", "fileIsDir") == QLatin1String("true") && of(*files, "albums", "icon") == QLatin1String("folder")
              && of(*files, "notes.txt", "fileIsDir") == QLatin1String("false") && of(*files, "notes.txt", "filePath") == desk + QStringLiteral("notes.txt")
              && of(*files, "100% Orange #1? & co.desktop", "filePath") == desk + QStringLiteral("100% Orange #1? & co.desktop"),
          QStringLiteral("folders and files, each with its path (%1)").arg(of(*files, "100% Orange #1? & co.desktop", "filePath")));
    check(of(*files, "game.desktop", "title") == QLatin1String("My game") && of(*files, "game.desktop", "icon") == QLatin1String("my-game")
              && of(*files, "link.desktop", "title") == QLatin1String("My game") && of(*files, "plain.desktop", "title").isEmpty()
              && of(*files, "plain.desktop", "icon") == QLatin1String("type:application/x-desktop") && of(*files, "notes.txt", "title").isEmpty()
              && of(*files, "large.desktop", "title").isEmpty() && of(*files, "large.desktop", "icon") == QLatin1String("type:application/x-desktop")
              && of(*files, "100% Orange #1? & co.desktop", "icon") == orange,
          QStringLiteral("a launcher, and a shortcut to one: its own name and icon, and none of a file of 2 MB (%1, %2)").arg(of(*files, "game.desktop", "title"), of(*files, "game.desktop", "icon")));
    check(of(*files, "notes.txt", "icon") == QLatin1String("type:text/plain") && of(*files, "scan", "icon") == QLatin1String("type:image/png")
              && of(*files, "Budget.ods", "icon") == QLatin1String("type:application/vnd.oasis.opendocument.spreadsheet")
              && of(*files, "empty", "icon") == QLatin1String("type:application/x-zerosize"),
          QStringLiteral("the kind of a file: by its name, and by what is in it when the name says nothing (%1)").arg(of(*files, "scan", "icon")));

    // --------------------------------------------------------------------------------- what changes
    write(desk + QStringLiteral("download.iso"));
    good = until([&] { return of(*files, "download.iso", "icon") != QLatin1String("(not there)"); });
    pass(400);
    said = counts();
    check(good && said == QLatin1String("1 new, 0 gone, 0 moved, 0 different, 0 resets, 1 times"), QStringLiteral("a file arrives: only that one is new, the others stay as they are (%1)").arg(said));
    QFile::rename(desk + QStringLiteral("download.iso"), desk + QStringLiteral("Ubuntu.iso"));
    good = until([&] { return of(*files, "Ubuntu.iso", "icon") != QLatin1String("(not there)"); });
    pass(400);
    said = counts();
    check(good && said == QLatin1String("1 new, 1 gone, 0 moved, 0 different, 0 resets, 1 times"), QStringLiteral("another name, in one go (%1)").arg(said));
    write(desk + QStringLiteral("game.desktop"), "[Desktop Entry]\nType=Application\nName=Better game\nIcon=my-game\n");
    good = until([&] { return of(*files, "game.desktop", "title") == QLatin1String("Better game"); });
    pass(400);
    counts();
    check(good && of(*files, "link.desktop", "title") == QLatin1String("Better game"), QStringLiteral("a launcher that gets another name inside: its new name"));
    QFile::remove(desk + QStringLiteral("Ubuntu.iso"));
    good = becomes(*files, normal);
    said = counts();
    check(good && said == QLatin1String("0 new, 1 gone, 0 moved, 0 different, 0 resets, 1 times"), QStringLiteral("a file that goes is gone (%1)").arg(said));
    for (int i = 0; i < 300; ++i)
        write(desk + QStringLiteral("photo %1.jpg").arg(i));
    good = until([&] { return files->count() == 312; });
    const int times = changes;
    for (int i = 0; i < 300; ++i)
        QFile::remove(desk + QStringLiteral("photo %1.jpg").arg(i));
    check(good && times <= 10 && becomes(*files, normal), QStringLiteral("300 files at once: they all come, in %1 steps, and go again").arg(times));

    // --------------------------------------------------------------------------------- shortcuts that lead nowhere
    counts();
    QFile::link(QStringLiteral("../stick/Holiday"), desk + QStringLiteral("Holiday"));
    QFile::link(QStringLiteral("../stick/Holiday"), desk + QStringLiteral("photos.2025"));
    QFile::link(desk + QStringLiteral("itself.txt"), desk + QStringLiteral("itself.txt"));
    good = until([&] { return of(*files, "itself.txt", "mark") == QLatin1String("nowhere") && of(*files, "Holiday", "mark") == QLatin1String("nowhere"); });
    check(good && of(*files, "Holiday", "target") == T + QStringLiteral("/stick/Holiday") && of(*files, "Holiday", "fileIsDir") == QLatin1String("false")
              && files->markOf(desk + QStringLiteral("Holiday")) == QLatin1String("nowhere") && files->markOf(desk + QStringLiteral("albums")).isEmpty(),
          QStringLiteral("a shortcut to something that is not there, and one to itself: with a mark, and where it points to (%1)").arg(of(*files, "Holiday", "target")));
    pass(300);
    counts();
    QDir().mkpath(T + QStringLiteral("/stick/Holiday"));
    files->read();
    good = becomes(*files, QString(normal).replace(QLatin1String("albums,"), QLatin1String("albums, Holiday, photos.2025,")).replace(QLatin1String("large"), QLatin1String("itself.txt:nowhere, large")));
    said = counts();
    check(good && of(*files, "Holiday", "fileIsDir") == QLatin1String("true") && said.startsWith(QLatin1String("0 new, 0 gone, 1 moved, 2 different")),
          QStringLiteral("it is there again, and it is a folder: in the same place, or with the folders when nobody could guess that (%1)").arg(said));
    for (const char *name : {"itself.txt", "Holiday", "photos.2025"})
        QFile::remove(desk + QLatin1String(name));
    becomes(*files, normal);

    // --------------------------------------------------------------------------------- a drive that does not answer
    write(nas + QStringLiteral("/photos/a.jpg"));
    write(nas + QStringLiteral("/film.mkv"));
    write(nas + QStringLiteral("/chess.desktop"), "[Desktop Entry]\nName=Chess\nIcon=chess\n");
    write(off);
    longest = 0;
    clock.restart();
    QFile::link(nas + QStringLiteral("/photos"), desk + QStringLiteral("Photos on the NAS"));
    QFile::link(T + QStringLiteral("/direct/film.mkv"), desk + QStringLiteral("film.mkv"));
    QFile::link(nas + QStringLiteral("/chess.desktop"), desk + QStringLiteral("chess.desktop"));
    const QString more = QStringLiteral("albums, Photos on the NAS%1, Steam games, 100% Orange #1? & co.desktop, Budget.ods, caf\u00e9 \U0001F600.md, chess.desktop%1, empty, film.mkv%1, "
                                        "game.desktop, large.desktop, link.desktop, notes.txt, plain.desktop, scan");
    good = becomes(*files, more.arg(QString()), 1500);
    const qint64 shown = clock.elapsed();
    check(good && of(*files, "Photos on the NAS", "icon") == QLatin1String("folder") && of(*files, "Photos on the NAS", "fileIsDir") == QLatin1String("false")
              && of(*files, "film.mkv", "icon").startsWith(QLatin1String("type:video/")),
          QStringLiteral("shortcuts to a drive that does not answer: every icon is there, after %1 ms, and they look like what they most likely are (%2)").arg(shown).arg(of(*files, "film.mkv", "icon")));
    good = becomes(*files, more.arg(QStringLiteral(":silent")));
    check(good && clock.elapsed() > 900, QStringLiteral("no answer after a second: they have a mark (%1 ms)").arg(clock.elapsed()));
    clock.restart();
    write(desk + QStringLiteral("new.txt"));
    good = until([&] { return of(*files, "new.txt", "icon") != QLatin1String("(not there)"); });
    check(good && clock.elapsed() < 1000, QStringLiteral("a file that arrives meanwhile: at once (%1 ms)").arg(clock.elapsed()));
    QFile::remove(desk + QStringLiteral("new.txt"));
    for (int i = 0; i < 5; ++i) {
        files->read();
        pass(50);
    }
    check(silentDriveWaiting() == 1 && longest < 300, QStringLiteral("one thread waits for the drive, however often it is looked at (%1), and the desktop goes on all the time (at most %2 ms)")
              .arg(silentDriveWaiting()).arg(longest.load()));
    QFile::remove(off);
    good = becomes(*files, more.arg(QString()));
    check(good && of(*files, "chess.desktop", "title") == QLatin1String("Chess") && of(*files, "Photos on the NAS", "fileIsDir") == QLatin1String("true"),
          QStringLiteral("the drive answers again: the marks go by themselves, and everything is what it is (%1)").arg(of(*files, "chess.desktop", "title")));
    pass(300);
    counts();
    write(off);
    files->read();
    good = becomes(*files, more.arg(QStringLiteral(":silent")));
    said = counts();
    check(good && of(*files, "chess.desktop", "title") == QLatin1String("Chess") && of(*files, "chess.desktop", "icon") == QLatin1String("chess")
              && said.startsWith(QLatin1String("0 new, 0 gone, 0 moved")),
          QStringLiteral("it is silent once more: they keep their name, icon and place (%1)").arg(said));
    QFile::remove(off);
    becomes(*files, more.arg(QString()));
    DesktopFiles::retry = 300;
    write(gone);
    files->read();
    good = becomes(*files, more.arg(QStringLiteral(":silent")), 700);
    QFile::remove(gone);
    good = becomes(*files, more.arg(QString())) && good;   // (nobody says that it is back)
    check(good, QStringLiteral("a drive that says itself that there is no connection: the same mark, at once, and it goes by itself too"));
    DesktopFiles::retry = 30'000;
    // A launcher that is here, with its own picture there. A picture that is nowhere gives the same icon, and that is what QML keeps.
    const QString picture = nas + QStringLiteral("/a picture.png"), general = QStringLiteral("application-x-executable");
    write(picture);
    pass(1100);   // (what is known of the drives is a second old at most)
    write(off);
    write(desk + QStringLiteral("zoo.desktop"), "[Desktop Entry]\nType=Application\nName=Zoo\nIcon=" + picture.toUtf8() + "\n");
    good = until([&] { return of(*files, "zoo.desktop", "icon") == general; });
    QFile::remove(off);
    good = until([&] { return of(*files, "zoo.desktop", "icon") == picture; }) && good;
    check(good && of(*files, "zoo.desktop", "title") == QLatin1String("Zoo"),
          QStringLiteral("a launcher whose own picture is there: the general icon until the drive answers, then its picture (%1)").arg(of(*files, "zoo.desktop", "icon")));
    QFile::remove(desk + QStringLiteral("zoo.desktop"));

    // --------------------------------------------------------------------------------- the folder itself
    ::unlink(broken.constData());   // (Qt cannot take it away at the end)
    QDir().rename(T + QStringLiteral("/desk"), T + QStringLiteral("/desk2"));
    good = becomes(*files, QString());
    pass(300);
    QDir().mkpath(desk + QStringLiteral("new"));
    good = becomes(*files, QStringLiteral("new")) && good;
    check(good, QStringLiteral("the desktop folder goes, and comes back: empty, and what is in it now (%1)").arg(list(*files)));
    write(desk + QStringLiteral("newer.txt"));
    good = becomes(*files, QStringLiteral("new, newer.txt"));
    check(good, QStringLiteral("and what arrives there after that (%1)").arg(list(*files)));
    write(off);
    longest = 0;
    auto onDrive = std::make_unique<DesktopFiles>(nas + QStringLiteral("/photos"));
    {
        const DesktopFiles forgotten(nas + QStringLiteral("/photos"));   // it goes while its thread waits
        pass(300);
    }
    pass(300);
    const qint64 stood = longest;
    good = onDrive->count() == 0 && stood < 300;
    QFile::remove(off);
    good = becomes(*onDrive, QStringLiteral("a.jpg")) && good;
    check(good, QStringLiteral("a desktop folder that is on such a drive itself: empty for now (at most %1 ms), and there when it answers (%2)").arg(stood).arg(list(*onDrive)));
    pass(300);
    onDrive.reset();
    write(off);
    QFile::link(nas, desk + QStringLiteral("NAS"));
    good = until([&] { return of(*files, "NAS", "mark") == QLatin1String("silent"); });
    const int waiting = silentDriveWaiting();
    files.reset();   // it goes while a drive is silent
    pass(100);
    QFile::remove(off);
    pass(100);
    check(good && waiting == 1 && silentDriveWaiting() == 0, QStringLiteral("the list goes while a thread waits for a drive, and nobody waits any more at the end (%1)").arg(waiting));

    std::printf("\n%d fout(en)\n", failures);
    return failures ? 1 : 0;
}
