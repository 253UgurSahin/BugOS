// DesktopFiles: what is in your desktop folder, for Bureaublad.qml.
//
// Qt's own list of a folder (FolderListModel) asks every item what it is, one after the other, and the desktop waits for that as soon as
// something changes in the folder. One shortcut to a network drive that was off, and no icon showed; then a file arrived (a download, a
// screenshot), and the shell stood still for good (B679). This one reads the folder in a thread that the desktop never waits for, and what
// is on a drive that can be silent gets a moment to answer (drives.h). Without an answer it has a mark, as in Files (bugos_files_links.py),
// and it becomes what it is when the drive is back. Only what is new, gone or different changes, so the other icons stay as they are.
#pragma once

#include <QAbstractListModel>
#include <QFile>
#include <QHash>
#include <QList>
#include <QTimer>

#include <memory>

class QSocketNotifier;

class DesktopFiles : public QAbstractListModel
{
    Q_OBJECT
    Q_PROPERTY(int count READ count NOTIFY changed)
public:
    // fileName, filePath, and fileIsDir (you can drop something in it);
    // likeFolder   it is a folder, or most likely one when nobody can say it now: that is how it is sorted
    // title        the name that a launcher (.desktop) gives itself, in your language
    // icon         for image://icon/: a name of the theme, the path of a picture, or "type:" and the kind of file
    // mark         "nowhere": a shortcut to something that is not there; "silent": on a drive that does not answer
    // target       what a shortcut points to: the whole path
    // modified, size   of a file: when it was changed (seconds) and its bytes, to sort by; 0 and -1 for anything else
    enum Role { FileName = Qt::UserRole + 1, FilePath, FileIsDir, LikeFolder, Title, Icon, Mark, Target, Modified, Size };

    explicit DesktopFiles(const QString &folder, QObject *parent = nullptr);
    ~DesktopFiles() override;

    int count() const { return int(m_files.size()); }
    int rowCount(const QModelIndex &parent = QModelIndex()) const override;
    QVariant data(const QModelIndex &index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;
    Q_INVOKABLE QVariant get(int row, const QString &role) const;
    // The mark of this file; "": it has none, or it is not here.
    Q_INVOKABLE QString markOf(const QString &path) const;
    // Look in the folder again. It does that by itself when something changes in it, when a drive is opened or closed, and when one answers
    // again. patience: how long a drive that something in it leads to has for its answer, in ms.
    Q_INVOKABLE void read(int patience = 50);
    // A drive that said itself that it is gone does not say when it is back: look again after this many ms.
    static inline int retry = 30'000;

    struct File {
        enum Kind { Folder, Regular, Other, Nowhere, Asked, Silent };   // Other: a pipe, a socket, a device
        QString name, title, icon, target;
        Kind kind = Regular;
        bool likeFolder = false;
        quint64 inode = 0;   // of a file: when these three are the same, it still has the same title and icon
        qint64 size = -1, time = 0, modified = 0;
        bool operator==(const File &other) const;
    };

Q_SIGNALS:
    // Everything that changed together is in the rows now.
    void changed();

private:
    struct Shared;   // with the thread that reads
    void found(bool answered, const QList<File> &files);
    void put(const QList<File> &files);
    void somethingChanged();

    const QString m_folder;
    QList<File> m_files;
    std::shared_ptr<Shared> m_shared;
    QFile m_mounts;           // the kernel's list of drives, which says when it changes
    QTimer m_pause;           // at once, but not all the time during a big copy
    QTimer m_late;            // a second without an answer: that drive does not respond
    QTimer m_retry;           // (retry)
    bool m_reading = false;
    int m_again = 0;          // the patience for the next look, when something changed during this one
};
