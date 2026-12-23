// For the tests that are linked with silentdrive.cpp: <folder>/nas is a drive that does not answer, and the shell takes it for a network
// drive (drives.h).
#pragma once

#include "../src/drives.h"

#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <memory>
#include <thread>

#include <unistd.h>

class SilentDrive
{
public:
    explicit SilentDrive(const QString &folder)
        : path(QFileInfo(folder).canonicalFilePath() + QStringLiteral("/nas"))
    {
        QDir().mkpath(path);
        QDir().mkpath(folder + QStringLiteral("/proc/self"));
        QFile list(folder + QStringLiteral("/proc/self/mountinfo"));
        if (list.open(QIODevice::WriteOnly))
            list.write("40 22 0:40 / " + QFile::encodeName(path) + " rw - nfs4 nas:/ rw\n");
        list.close();
        qputenv("BUGOS_PROC", QFile::encodeName(folder + QStringLiteral("/proc")));
        qputenv("SILENT_DRIVE", QFile::encodeName(path));
        Drives::forget();
    }
    ~SilentDrive()
    {
        silent(false);
        qunsetenv("BUGOS_PROC");
        qunsetenv("SILENT_DRIVE");
        Drives::forget();
    }
    Q_DISABLE_COPY(SilentDrive)

    // On again: also until the questions that were waiting have their answer. how: ".off", or ".stuck" (silentdrive.cpp).
    void silent(bool yes, const char *how = ".off") const
    {
        QFile sign(path + QLatin1String(how));
        if (yes)
            yes = sign.open(QIODevice::WriteOnly);
        else
            sign.remove();
        while (!yes && Drives::silentFor(path) > 0)
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }

    const QString path;
};

// How many ms this takes. When it waits for that drive for good, the test says so and stops here.
template<typename Work>
qint64 took(const char *what, Work work)
{
    const auto done = std::make_shared<std::atomic<bool>>(false);
    std::thread([done, what] {
        for (int i = 0; i < 80 && !*done; ++i)
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        if (*done)
            return;
        std::printf("FOUT  %s: it waits for the drive that does not answer\n", what);
        std::fflush(stdout);
        ::_exit(1);
    }).detach();
    QElapsedTimer clock;
    clock.start();
    work();
    *done = true;
    return clock.elapsed();
}
