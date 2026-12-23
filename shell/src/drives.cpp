#include "drives.h"

#include <QByteArrayList>
#include <QDir>
#include <QFile>
#include <QHash>
#include <QObject>
#include <QSet>

#include <cerrno>
#include <chrono>
#include <climits>
#include <condition_variable>
#include <iterator>
#include <mutex>
#include <system_error>
#include <thread>

#include <sys/stat.h>
#include <unistd.h>

namespace
{
using Clock = std::chrono::steady_clock;

struct State {
    std::mutex lock;
    std::condition_variable answered;
    QHash<QByteArray, QByteArray> places;        // where drives are open that can be silent, each with its number
    Clock::time_point looked;                    // when that was read
    QHash<QByteArray, Clock::time_point> open;   // the drives that did not answer in time, and since when
    QHash<QObject *, std::function<void()>> listeners;
};

// It is never deleted: a thread that waits for a drive can come back at the very end.
State &state()
{
    static auto *s = new State;
    return *s;
}

// The kernel writes a space as \040, and a tab, a new line and a \ the same way.
QByteArray plain(const QByteArray &field)
{
    QByteArray out;
    for (int i = 0; i < field.size(); ++i) {
        bool number = false;
        const char c = field.at(i) == '\\' ? char(field.mid(i + 1, 3).toInt(&number, 8)) : '\0';
        out += number ? c : field.at(i);
        i += number ? 3 : 0;
    }
    return out;
}

bool canBeSilent(const QByteArray &kind, const QByteArray &place)
{
    // Over the network (the list of bugos_network_mounts.py, tools/test_edges.py compares them), a phone, a cloud, another program in
    // between. Not what the system itself opens that way.
    static const QSet<QByteArray> network{"afs", "ceph", "cifs", "smb3", "smbfs", "sshfs", "ncpfs", "ncp", "nfs", "nfs4", "gfs", "gfs2",
                                          "glusterfs", "pvfs2", "ocfs2", "lustre", "davfs"};
    if (!network.contains(kind) && kind != "9p" && kind != "autofs" && kind != "fuse" && !kind.startsWith("fuse."))
        return false;
    if (kind == "fuse.portal" || place == "/")
        return false;
    for (const char *own : {"/proc/", "/sys/", "/boot/", "/efi/"}) {
        if ((place + '/').startsWith(own))
            return false;
    }
    return true;
}

struct Place {
    QByteArray path, drive, number;
};

Place placeOf(const QByteArray &whole, const QHash<QByteArray, QByteArray> &near)
{
    if (near.isEmpty())
        return {whole, QByteArray(), QByteArray()};
    QByteArray here;   // ("" is /)
    QByteArrayList left = whole.split('/');   // what is still to come
    for (int links = 0; !left.isEmpty();) {
        const QByteArray part = left.takeFirst();
        if (part.isEmpty() || part == ".")
            continue;
        if (part == "..") {
            here.truncate(qMax<qsizetype>(0, here.lastIndexOf('/')));
            continue;
        }
        const QByteArray next = here + '/' + part;
        const auto drive = near.constFind(next);
        if (drive != near.constEnd()) {
            left.removeAll(QByteArray());
            return {(QByteArrayList{next} + left).join('/'), next, *drive};
        }
        char target[PATH_MAX];
        const ssize_t size = ::readlink(next.constData(), target, sizeof target);
        if (size < 0) {
            here = next;
            continue;
        }
        if (++links > 40)   // as the kernel does: it points to itself
            break;
        if (target[0] == '/')
            here.clear();
        left = QByteArray(target, size).split('/') + left;
    }
    return {here.isEmpty() ? QByteArray("/") : here, QByteArray(), QByteArray()};
}

QHash<QByteArray, QByteArray> places()
{
    State &s = state();
    const std::lock_guard lock(s.lock);
    if (s.looked != Clock::time_point() && Clock::now() - s.looked < std::chrono::seconds(1))
        return s.places;
    s.looked = Clock::now();
    s.places.clear();
    // Each line: number, parent, number of the drive, root, place, options, zero or more other fields, "-", kind, source, options.
    QFile list(qEnvironmentVariable("BUGOS_PROC", QStringLiteral("/proc")) + QStringLiteral("/self/mountinfo"));
    if (list.open(QIODevice::ReadOnly)) {
        for (const QByteArray &line : list.readAll().split('\n')) {
            const QByteArrayList fields = line.split(' ');
            const qsizetype end = fields.indexOf("-", 6);
            if (end > 0 && end + 1 < fields.size() && canBeSilent(fields.at(end + 1), plain(fields.at(4))))
                s.places.insert(plain(fields.at(4)), fields.at(2));
        }
    }
    // Not the drive with your home folder, nor one on the way to that (autofs has /home, NFS /home/you).
    const QByteArray home = placeOf(QFile::encodeName(QDir::homePath()), s.places).path + '/';
    for (auto it = s.places.begin(); it != s.places.end();)
        it = home.startsWith(it.key() + '/') ? s.places.erase(it) : std::next(it);
    return s.places;
}

Place placeOf(const QString &path)
{
    return placeOf(QFile::encodeName(path), places());
}

// That drive with its number: another one can come in its place.
QByteArray nameOf(const Place &place)
{
    return place.drive.isEmpty() ? QByteArray() : place.number + ' ' + place.drive;
}
} // namespace

namespace Drives
{

Way follow(const QString &path)
{
    const Place place = placeOf(path);
    return {QFile::decodeName(place.path), QFile::decodeName(place.drive)};
}

void forget()
{
    State &s = state();
    const std::lock_guard lock(s.lock);
    s.looked = Clock::time_point();
}

bool inTime(const QString &path, const std::function<void()> &work, int patience)
{
    const QByteArray drive = nameOf(placeOf(path));
    if (drive.isEmpty()) {
        work();
        return true;
    }
    State &s = state();
    std::unique_lock lock(s.lock);
    if (s.open.contains(drive))
        return false;
    const auto done = std::make_shared<bool>(false);
    const auto asking = [&s, drive, work, done] {
        work();
        {
            const std::lock_guard guard(s.lock);
            *done = true;
            if (s.open.remove(drive)) {
                for (auto it = s.listeners.cbegin(); it != s.listeners.cend(); ++it)
                    QMetaObject::invokeMethod(it.key(), it.value(), Qt::QueuedConnection);
            }
        }
        s.answered.notify_all();
    };
    try {
        std::thread(asking).detach();
    } catch (const std::system_error &) {   // no room for another thread
        return false;
    }
    if (s.answered.wait_for(lock, std::chrono::milliseconds(patience), [&done] { return *done; }))
        return true;
    if (!s.open.contains(drive))
        s.open.insert(drive, Clock::now());
    return false;
}

static bool isThere(const QString &path, mode_t kind)
{
    return ask(path, [name = QFile::encodeName(path), kind] {
        struct stat info {};
        return ::stat(name.constData(), &info) == 0 && (info.st_mode & S_IFMT) == kind;
    }).value_or(false);
}

bool isFile(const QString &path)
{
    return isThere(path, S_IFREG);
}

bool isFolder(const QString &path)
{
    return isThere(path, S_IFDIR);
}

qint64 silentFor(const QString &path)
{
    const QByteArray drive = nameOf(placeOf(path));
    State &s = state();
    const std::lock_guard lock(s.lock);
    const auto since = s.open.constFind(drive);
    return since == s.open.constEnd() ? 0
                                      : 1 + std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - *since).count();
}

bool isGone(int error)
{
    switch (error) {
    case ENOTCONN:
    case EIO:
    case ETIMEDOUT:
    case EHOSTDOWN:
    case EHOSTUNREACH:
    case ESTALE:
    case ENODEV:
        return true;
    default:
        return false;
    }
}

void listen(QObject *who, const std::function<void()> &tell)
{
    State &s = state();
    QObject::connect(who, &QObject::destroyed, [&s, who] {
        const std::lock_guard lock(s.lock);
        s.listeners.remove(who);
    });
    const std::lock_guard lock(s.lock);
    s.listeners.insert(who, tell);
}

} // namespace Drives
