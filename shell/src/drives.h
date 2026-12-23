// Drives: drives that can be silent. A network drive that is off, a phone that is out of reach, a cloud without internet: such a drive does
// not say "no". Whoever asks it something waits, sometimes for good, and a shell that waits has no taskbar and no Start (B679). So what the
// shell wants to know about something that can be on such a drive it asks in a thread, and it goes on when the answer does not come. Which
// drives these are, the kernel's own list says. Files has the same rules (bugos_files_silent.py).
#pragma once

#include <QString>

#include <functional>
#include <memory>
#include <optional>
#include <utility>

class QObject;

namespace Drives
{
constexpr int PATIENCE = 150;   // as long as the desktop waits, in ms; a drive that works has its answer within a few

// Where a path leads to, through every shortcut on the way, and the place of the drive that can be silent and that this is on ("": any
// other drive). Such a drive is asked nothing for it: what comes after its place stays as it is written. The drive with your home folder
// is never one of them: the shell can do nothing without it, and what is slow there should not look as if it is gone.
struct Way {
    QString path, drive;
};
Way follow(const QString &path);
// A drive was opened or closed just now: look at the list again. (Else it is at most a second old.)
void forget();

// Is this work done in time? For any other drive it is done here. Else in a thread, that goes on with it when nobody waits any longer, so
// it may only use copies and what is safe in a thread (QMimeDatabase::mimeTypeForFile is not: every thread waits while it reads the file).
// Nobody waits for a drive that has a question open; that one gets its answer when the drive is back (see listen).
bool inTime(const QString &path, const std::function<void()> &work, int patience = PATIENCE);
// The same for work that gives an answer: ask(path, [path] { return QFileInfo::exists(path); }). Empty: it did not come in time.
template<typename Work>
auto ask(const QString &path, Work work, int patience = PATIENCE) -> std::optional<decltype(work())>
{
    const auto answer = std::make_shared<decltype(work())>();
    if (!inTime(path, [answer, work] { *answer = work(); }, patience))
        return std::nullopt;
    return std::move(*answer);
}

// Is there a file, or a folder, with this path? false as well when its drive does not answer in time.
bool isFile(const QString &path);
bool isFolder(const QString &path);

// For how many ms the drive of this path does not answer by now; 0 when it does, as far as we know.
qint64 silentFor(const QString &path);
// Is this errno how a drive says itself that it is gone: no connection, no answer in time, another drive now?
bool isGone(int error);
// tell() when a drive answers that did not: in the thread of 'who', for as long as that lives.
void listen(QObject *who, const std::function<void()> &tell);
}
