// A drive that does not answer, for the tests (B679): a folder that keeps everybody waiting who asks something about what is in it, as a
// network drive does that is off. Nobody needs the right to mount something for that. The functions of the C library that ask a disk
// something are here once more, and these come first: in a test program that is linked with this library, and in any program that gets it
// with LD_PRELOAD. So it also sees what Qt asks by itself.
//
//   SILENT_DRIVE=<folder>   that drive (its real path, without a shortcut in it)
//   <folder>.off            as long as this file is there, the drive does not answer
//   <folder>.gone           as long as this one is there, it says at once that there is no connection
//   <folder>.stuck          ... it answers about everything, but whoever reads in a file waits: it went off in the middle of that
#include <atomic>
#include <cerrno>
#include <climits>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>

#include <dirent.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <sys/inotify.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

static std::atomic<int> waiting{0};

// How many threads wait for the drive now.
extern "C" int silentDriveWaiting()
{
    return waiting;
}

static bool isThere(const char *drive, const char *end)
{
    char name[PATH_MAX];
    std::snprintf(name, sizeof name, "%s%s", drive, end);
    return syscall(SYS_faccessat, AT_FDCWD, name, F_OK) == 0;
}

static bool startsWith(const char *path, const char *drive)
{
    const size_t n = std::strlen(drive);
    return std::strncmp(path, drive, n) == 0 && (path[n] == '/' || path[n] == '\0');
}

// Waits when 'path' leads to the drive. follow: a shortcut at the end counts as what it points to. False: there is no connection (errno).
static bool ask(int folder, const char *path, bool follow)
{
    const char *drive = std::getenv("SILENT_DRIVE");
    if (!drive || !*drive || !path)
        return true;
    const int before = errno;
    char real[PATH_MAX] = "";
    // (The system calls themselves: the functions are the ones below.)
    const long fd = syscall(SYS_openat, folder, path, O_PATH | O_CLOEXEC | (follow ? 0 : O_NOFOLLOW));
    if (fd >= 0) {
        char link[64];
        std::snprintf(link, sizeof link, "/proc/self/fd/%ld", fd);
        const long n = syscall(SYS_readlinkat, AT_FDCWD, link, real, sizeof real - 1);
        real[n > 0 ? n : 0] = '\0';
        syscall(SYS_close, fd);
    } else {
        std::snprintf(real, sizeof real, "%s", path);
    }
    if (startsWith(real, drive)) {
        if (isThere(drive, ".gone")) {
            errno = ENOTCONN;
            return false;
        }
        ++waiting;
        const timespec pause{0, 5'000'000};
        while (isThere(drive, ".off"))
            nanosleep(&pause, nullptr);
        --waiting;
    }
    errno = before;
    return true;
}

// The same for reading in an open file.
static void askFile(int fd)
{
    const char *drive = std::getenv("SILENT_DRIVE");
    if (!drive || !*drive || !isThere(drive, ".stuck"))
        return;
    char link[64], name[PATH_MAX] = "";
    std::snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    const long n = syscall(SYS_readlinkat, AT_FDCWD, link, name, sizeof name - 1);
    name[n > 0 ? n : 0] = '\0';
    if (!startsWith(name, drive))
        return;
    ++waiting;
    const timespec pause{0, 5'000'000};
    while (isThere(drive, ".stuck"))
        nanosleep(&pause, nullptr);
    --waiting;
}

// The function with this name in the library behind this one.
template<typename Function>
static Function real(Function, const char *name)
{
    return reinterpret_cast<Function>(dlsym(RTLD_NEXT, name));
}

extern "C" {

int stat(const char *__restrict path, struct stat *__restrict info) noexcept
{
    static const auto next = real(&stat, "stat");
    return ask(AT_FDCWD, path, true) ? next(path, info) : -1;
}
int stat64(const char *__restrict path, struct stat64 *__restrict info) noexcept
{
    static const auto next = real(&stat64, "stat64");
    return ask(AT_FDCWD, path, true) ? next(path, info) : -1;
}
int lstat(const char *__restrict path, struct stat *__restrict info) noexcept
{
    static const auto next = real(&lstat, "lstat");
    return ask(AT_FDCWD, path, false) ? next(path, info) : -1;
}
int lstat64(const char *__restrict path, struct stat64 *__restrict info) noexcept
{
    static const auto next = real(&lstat64, "lstat64");
    return ask(AT_FDCWD, path, false) ? next(path, info) : -1;
}
int fstatat(int folder, const char *__restrict path, struct stat *__restrict info, int flags) noexcept
{
    static const auto next = real(&fstatat, "fstatat");
    return ask(folder, path, !(flags & AT_SYMLINK_NOFOLLOW)) ? next(folder, path, info, flags) : -1;
}
int fstatat64(int folder, const char *__restrict path, struct stat64 *__restrict info, int flags) noexcept
{
    static const auto next = real(&fstatat64, "fstatat64");
    return ask(folder, path, !(flags & AT_SYMLINK_NOFOLLOW)) ? next(folder, path, info, flags) : -1;
}
int statx(int folder, const char *__restrict path, int flags, unsigned int mask, struct statx *__restrict info) noexcept
{
    static const auto next = real(&statx, "statx");
    return ask(folder, path, !(flags & AT_SYMLINK_NOFOLLOW)) ? next(folder, path, flags, mask, info) : -1;
}
int access(const char *path, int mode) noexcept
{
    static const auto next = real(&access, "access");
    return ask(AT_FDCWD, path, true) ? next(path, mode) : -1;
}
int eaccess(const char *path, int mode) noexcept
{
    static const auto next = real(&eaccess, "eaccess");
    return ask(AT_FDCWD, path, true) ? next(path, mode) : -1;
}
int faccessat(int folder, const char *path, int mode, int flags) noexcept
{
    static const auto next = real(&faccessat, "faccessat");
    return ask(folder, path, !(flags & AT_SYMLINK_NOFOLLOW)) ? next(folder, path, mode, flags) : -1;
}
ssize_t readlink(const char *__restrict path, char *__restrict target, size_t size) noexcept
{
    static const auto next = real(&readlink, "readlink");
    return ask(AT_FDCWD, path, false) ? next(path, target, size) : -1;
}
ssize_t readlinkat(int folder, const char *__restrict path, char *__restrict target, size_t size) noexcept
{
    static const auto next = real(&readlinkat, "readlinkat");
    return ask(folder, path, false) ? next(folder, path, target, size) : -1;
}
char *realpath(const char *__restrict path, char *__restrict found) noexcept
{
    static const auto next = real(&realpath, "realpath");
    return ask(AT_FDCWD, path, true) ? next(path, found) : nullptr;
}
DIR *opendir(const char *path)
{
    static const auto next = real(&opendir, "opendir");
    return ask(AT_FDCWD, path, true) ? next(path) : nullptr;
}
int inotify_add_watch(int fd, const char *path, uint32_t events) noexcept
{
    static const auto next = real(&inotify_add_watch, "inotify_add_watch");
    return ask(AT_FDCWD, path, !(events & IN_DONT_FOLLOW)) ? next(fd, path, events) : -1;
}

ssize_t read(int fd, void *to, size_t size)
{
    static const auto next = real(&read, "read");
    askFile(fd);
    return next(fd, to, size);
}
ssize_t pread(int fd, void *to, size_t size, off_t from)
{
    static const auto next = real(&pread, "pread");
    askFile(fd);
    return next(fd, to, size, from);
}
ssize_t pread64(int fd, void *to, size_t size, off64_t from)
{
    static const auto next = real(&pread64, "pread64");
    askFile(fd);
    return next(fd, to, size, from);
}

#define OPEN(name, parameters, folder, ...)                                   \
    int name parameters                                                       \
    {                                                                         \
        using Next = int (*) parameters;                                      \
        static const auto next = reinterpret_cast<Next>(dlsym(RTLD_NEXT, #name)); \
        mode_t mode = 0;                                                      \
        if (flags & (O_CREAT | O_TMPFILE)) {                                  \
            va_list more;                                                     \
            va_start(more, flags);                                            \
            mode = va_arg(more, mode_t);                                      \
            va_end(more);                                                     \
        }                                                                     \
        return ask(folder, path, !(flags & O_NOFOLLOW)) ? next(__VA_ARGS__, mode) : -1; \
    }
OPEN(open, (const char *path, int flags, ...), AT_FDCWD, path, flags)
OPEN(open64, (const char *path, int flags, ...), AT_FDCWD, path, flags)
OPEN(openat, (int folder, const char *path, int flags, ...), folder, folder, path, flags)
OPEN(openat64, (int folder, const char *path, int flags, ...), folder, folder, path, flags)

} // extern "C"
