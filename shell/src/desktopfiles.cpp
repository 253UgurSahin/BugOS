#include "desktopfiles.h"
#include "drives.h"
#include "kdebestand.h"

#include <QDir>
#include <QMimeDatabase>
#include <QSet>
#include <QSocketNotifier>

#include <algorithm>
#include <cerrno>
#include <chrono>
#include <climits>
#include <condition_variable>
#include <mutex>
#include <optional>
#include <thread>

#include <dirent.h>
#include <fcntl.h>
#include <sys/inotify.h>
#include <sys/stat.h>
#include <unistd.h>

using File = DesktopFiles::File;

struct DesktopFiles::Shared {
    std::mutex lock;
    std::condition_variable done;
    bool reading = false;            // a thread is at work
    DesktopFiles *model = nullptr;   // nullptr: it is gone
    int changes = -1;                // of inotify
    int watched = -1;                // the folder there
    ~Shared()
    {
        if (changes >= 0)
            ::close(changes);
    }
};

bool File::operator==(const File &other) const
{
    return name == other.name && title == other.title && icon == other.icon && target == other.target && kind == other.kind
        && likeFolder == other.likeFolder && inode == other.inode && size == other.size && time == other.time;
}

// --------------------------------------------------------------------------------------------- reading, in a thread

// What kind of file it is. Not with mimeTypeForFile: then whoever asks for the kind of any other file waits until this one is read.
static QString typeOf(const QString &path, const QString &name)
{
    const QMimeDatabase types;
    const QList<QMimeType> known = types.mimeTypesForFileName(name);
    if (known.size() != 1) {   // the name says nothing, or too much
        QFile file(path);
        if (file.open(QIODevice::ReadOnly | QIODevice::Unbuffered))
            return types.mimeTypeForFileNameAndData(name, file.read(16384)).name();
    }
    return types.mimeTypeForFile(name, QMimeDatabase::MatchExtension).name();
}

struct Answer {
    int error = 0;   // of stat()
    File file;
};

// What this item is. old: what we know of it. This one can wait for the drive that the item leads to.
static Answer lookAt(const QString &path, const File &old)
{
    struct stat info {};
    if (::stat(QFile::encodeName(path).constData(), &info) != 0)
        return {errno, old};
    File file;
    file.name = old.name;
    file.likeFolder = S_ISDIR(info.st_mode);
    file.kind = file.likeFolder ? File::Folder : S_ISREG(info.st_mode) ? File::Regular : File::Other;
    if (file.kind == File::Folder)
        file.icon = QStringLiteral("folder");
    if (file.kind != File::Regular)
        return {0, file};
    file.inode = info.st_ino;
    file.size = info.st_size;
    file.modified = info.st_mtim.tv_sec;
    file.time = info.st_ctim.tv_sec * 1'000'000'000LL + info.st_ctim.tv_nsec;
    if (old.kind == File::Regular && old.inode == file.inode && old.size == file.size && old.time == file.time)
        return {0, old};
    if (file.name.endsWith(QLatin1String(".desktop"))) {
        const KdeBestand::App launcher = KdeBestand::appUitBestand(path);
        file.title = launcher.naam;
        file.icon = launcher.icoon;
        // Its own picture can be on such a drive as well. Not there now: the icon of any program, and the next look asks again.
        if (file.icon.startsWith(QLatin1Char('/')) && !Drives::isFile(file.icon)) {
            file.icon = QStringLiteral("application-x-executable");
            file.time = 0;
        }
    }
    if (file.icon.isEmpty())
        file.icon = QStringLiteral("type:") + typeOf(path, file.name);
    return {0, file};
}

// The whole path of what a shortcut points to; "": it is no shortcut.
static QString targetOf(const QString &path)
{
    char target[PATH_MAX];
    const ssize_t size = ::readlink(QFile::encodeName(path).constData(), target, sizeof target);
    return size < 0 ? QString() : QDir::cleanPath(QFileInfo(path).dir().absoluteFilePath(QFile::decodeName(QByteArray(target, size))));
}

// What is in the folder, folders first. before: what was in it the last time.
static QList<File> look(const QString &folder, const QHash<QString, File> &before, int patience)
{
    QList<File> files;
    DIR *const items = ::opendir(QFile::encodeName(folder).constData());
    if (!items)
        return files;
    Drives::forget();
    const QString here = Drives::follow(folder).drive;
    while (const dirent *item = ::readdir(items)) {
        const QString name = QFile::decodeName(item->d_name);   // (one that is not UTF-8 is not found below: Qt has no way to open it)
        if (name.startsWith(QLatin1Char('.')))
            continue;
        const QString path = folder + QLatin1Char('/') + name;
        const auto known = before.constFind(name);
        File file;
        if (known != before.constEnd()) {
            file = *known;
        } else {
            // When nobody can say what it is: a name without an extension is most likely that of a folder.
            file.name = name;
            file.likeFolder = !name.contains(QLatin1Char('.'));
            file.icon = file.likeFolder ? QStringLiteral("folder")
                                        : QStringLiteral("type:") + QMimeDatabase().mimeTypeForFile(name, QMimeDatabase::MatchExtension).name();
        }
        const std::optional<Answer> answer = Drives::follow(path).drive == here
            ? lookAt(path, file) : Drives::ask(path, [path, file] { return lookAt(path, file); }, patience);
        const QString target = targetOf(path);
        if (answer)
            file = answer->file;
        if (!answer || Drives::isGone(answer->error)) {
            file.kind = answer || Drives::silentFor(path) > 1000 ? File::Silent : File::Asked;
        } else if (answer->error) {
            if (target.isEmpty() && answer->error == ENOENT)   // gone just now
                continue;
            file.kind = target.isEmpty() ? File::Regular : File::Nowhere;
        } else if (file.kind == File::Other) {
            continue;
        }
        file.target = target;
        files << file;
    }
    ::closedir(items);
    std::sort(files.begin(), files.end(), [](const File &a, const File &b) {
        const int order = a.name.compare(b.name, Qt::CaseInsensitive);
        return a.likeFolder != b.likeFolder ? a.likeFolder : order != 0 ? order < 0 : a.name < b.name;
    });
    return files;
}

// Tell when something changes in this folder from now on; when it is not there, when it comes. (QFileSystemWatcher asks the drive in the
// thread of the desktop.) This one can wait too.
static int watch(int changes, const QString &folder)
{
    constexpr uint32_t events = IN_ONLYDIR | IN_ATTRIB | IN_CLOSE_WRITE | IN_MOVED_FROM | IN_MOVED_TO | IN_CREATE | IN_DELETE | IN_DELETE_SELF
        | IN_MOVE_SELF;
    const auto add = [changes](const QString &path, uint32_t what) {
        return ::inotify_add_watch(changes, QFile::encodeName(path).constData(), what);
    };
    int number = add(folder, events);
    if (number < 0)
        number = add(QFileInfo(folder).path(), IN_ONLYDIR | IN_CREATE | IN_MOVED_TO);
    return number;
}

// --------------------------------------------------------------------------------------------- the list

DesktopFiles::DesktopFiles(const QString &folder, QObject *parent)
    : QAbstractListModel(parent)
    , m_folder(QDir::cleanPath(folder))
    , m_shared(std::make_shared<Shared>())
    , m_mounts(qEnvironmentVariable("BUGOS_PROC", QStringLiteral("/proc")) + QStringLiteral("/self/mountinfo"))
{
    m_shared->model = this;
    m_shared->changes = ::inotify_init1(IN_CLOEXEC | IN_NONBLOCK);
    if (m_shared->changes >= 0) {
        auto *ready = new QSocketNotifier(m_shared->changes, QSocketNotifier::Read, this);
        connect(ready, &QSocketNotifier::activated, this, [this] {
            char events[16 * 1024];
            while (::read(m_shared->changes, events, sizeof events) > 0)
                ;
            somethingChanged();
        });
    }
    if (m_mounts.open(QIODevice::ReadOnly)) {
        auto *opened = new QSocketNotifier(m_mounts.handle(), QSocketNotifier::Exception, this);
        connect(opened, &QSocketNotifier::activated, this, [this] {
            // A stick, a network drive: only a shortcut leads there, or a launcher with its picture there.
            if (std::any_of(m_files.cbegin(), m_files.cend(), [](const File &file) {
                    return !file.target.isEmpty() || (file.kind == File::Regular && file.time == 0);
                }))
                somethingChanged();
        });
    }
    Drives::listen(this, [this] { read(5000); });
    for (QTimer *timer : {&m_pause, &m_late, &m_retry})
        timer->setSingleShot(true);
    connect(&m_pause, &QTimer::timeout, this, [this] { read(); });
    connect(&m_retry, &QTimer::timeout, this, [this] { read(); });
    connect(&m_late, &QTimer::timeout, this, [this] {
        QList<File> files = m_files;
        for (File &file : files) {
            if (file.kind == File::Asked)
                file.kind = File::Silent;
        }
        put(files);
    });
    if (!m_folder.isEmpty())
        read();
}

DesktopFiles::~DesktopFiles()
{
    std::unique_lock lock(m_shared->lock);
    m_shared->model = nullptr;
    // The shell stops: a thread that is still reading needs Qt until it is done. One that waits for a drive can stay behind.
    m_shared->done.wait_for(lock, std::chrono::milliseconds(200), [this] { return !m_shared->reading; });
}

void DesktopFiles::somethingChanged()
{
    if (!m_pause.isActive())
        m_pause.start(m_reading ? 250 : 20);
}

void DesktopFiles::read(int patience)
{
    if (m_reading) {
        m_again = qMax(m_again, patience);
        return;
    }
    m_reading = true;
    {
        const std::lock_guard lock(m_shared->lock);
        m_shared->reading = true;
    }
    QHash<QString, File> before;
    for (const File &file : std::as_const(m_files))
        before.insert(file.name, file);
    const auto work = [shared = m_shared, folder = m_folder, before, patience] {
        // First the watch: nothing that changes from now on is missed. When the folder itself is on a drive that can be silent: ten seconds
        // are enough for one that was asleep.
        const auto files = Drives::ask(folder, [shared, folder, before, patience] {
            const int watched = watch(shared->changes, folder);
            {
                const std::lock_guard lock(shared->lock);
                if (shared->watched >= 0 && shared->watched != watched)
                    ::inotify_rm_watch(shared->changes, shared->watched);
                shared->watched = watched;
            }
            return look(folder, before, patience);
        }, 10'000);
        const std::lock_guard lock(shared->lock);
        shared->reading = false;
        shared->done.notify_all();
        if (shared->model) {
            QMetaObject::invokeMethod(shared->model, [model = shared->model, files] {
                model->found(files.has_value(), files.value_or(QList<File>()));
            }, Qt::QueuedConnection);
        }
    };
    try {
        std::thread(work).detach();
    } catch (const std::system_error &) {   // no room for another thread
        m_reading = false;
        m_retry.start(1000);
    }
}

void DesktopFiles::found(bool answered, const QList<File> &files)
{
    m_reading = false;
    if (answered)
        put(files);
    const auto has = [this](File::Kind kind) {
        return std::any_of(m_files.cbegin(), m_files.cend(), [kind](const File &file) { return file.kind == kind; });
    };
    if (has(File::Asked))
        m_late.start(1000);
    if (!answered || has(File::Asked) || has(File::Silent))
        m_retry.start(retry);
    else
        m_retry.stop();
    if (m_again > 0)
        read(std::exchange(m_again, 0));
}

void DesktopFiles::put(const QList<File> &files)
{
    bool different = false;
    QSet<QString> names, known;
    for (const File &file : files)
        names.insert(file.name);
    for (int row = count() - 1; row >= 0; --row) {
        if (names.contains(m_files.at(row).name)) {
            known.insert(m_files.at(row).name);
            continue;
        }
        beginRemoveRows(QModelIndex(), row, row);
        m_files.removeAt(row);
        endRemoveRows();
        different = true;
    }
    for (int row = 0; row < files.size(); ++row) {
        const File &file = files.at(row);
        if (!known.contains(file.name)) {
            beginInsertRows(QModelIndex(), row, row);
            m_files.insert(row, file);
            endInsertRows();
            different = true;
            continue;
        }
        int at = row;
        while (m_files.at(at).name != file.name)
            ++at;
        if (at != row) {   // it became a folder, or it is none any more
            beginMoveRows(QModelIndex(), at, at, QModelIndex(), row);
            m_files.move(at, row);
            endMoveRows();
            different = true;
        }
        if (!(m_files.at(row) == file)) {
            m_files[row] = file;
            Q_EMIT dataChanged(index(row), index(row));
            different = true;
        }
    }
    if (different)
        Q_EMIT changed();
}

int DesktopFiles::rowCount(const QModelIndex &parent) const
{
    return parent.isValid() ? 0 : count();
}

QVariant DesktopFiles::data(const QModelIndex &index, int role) const
{
    if (!index.isValid() || index.row() >= m_files.size())
        return QVariant();
    const File &file = m_files.at(index.row());
    switch (role) {
    case FileName:
        return file.name;
    case FilePath:
        return QString(m_folder + QLatin1Char('/') + file.name);
    case FileIsDir:
        return file.kind == File::Folder;
    case LikeFolder:
        return file.likeFolder;
    case Title:
        return file.title;
    case Icon:
        return file.icon;
    case Mark:
        return file.kind == File::Nowhere ? QStringLiteral("nowhere") : file.kind == File::Silent ? QStringLiteral("silent") : QString();
    case Target:
        return file.target;
    case Modified:
        return file.modified;
    case Size:
        return file.size;
    default:
        return QVariant();
    }
}

QHash<int, QByteArray> DesktopFiles::roleNames() const
{
    return {{FileName, "fileName"}, {FilePath, "filePath"}, {FileIsDir, "fileIsDir"}, {LikeFolder, "likeFolder"},
            {Title, "title"}, {Icon, "icon"}, {Mark, "mark"}, {Target, "target"},
            {Modified, "modified"}, {Size, "size"}};
}

QVariant DesktopFiles::get(int row, const QString &role) const
{
    const int number = roleNames().key(role.toUtf8(), -1);
    return row < 0 || row >= count() || number < 0 ? QVariant() : data(index(row), number);
}

QString DesktopFiles::markOf(const QString &path) const
{
    for (int row = 0; row < count(); ++row) {
        if (data(index(row), FilePath).toString() == path)
            return data(index(row), Mark).toString();
    }
    return QString();
}
