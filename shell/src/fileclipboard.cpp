#include "fileclipboard.h"

#include <QClipboard>
#include <QGuiApplication>
#include <QMimeData>
#include <QUrl>

void FileClipboard::put(const QStringList &paths, bool cut)
{
    if (paths.isEmpty())
        return;
    auto *data = new QMimeData;
    QList<QUrl> urls;
    QByteArray lines = cut ? "cut" : "copy";   // for the file managers of GNOME: spaces only as %20
    for (const QString &path : paths) {
        urls << QUrl::fromLocalFile(path);
        lines += '\n' + urls.last().toEncoded(QUrl::FullyEncoded);
    }
    data->setUrls(urls);
    data->setData(QStringLiteral("application/x-kde-cutselection"), cut ? "1" : "0");
    data->setData(QStringLiteral("x-special/gnome-copied-files"), lines);
    m_gone.clear();
    QGuiApplication::clipboard()->setMimeData(data);
    set(paths, cut);
}

void FileClipboard::putPaths(const QStringList &paths)
{
    QGuiApplication::clipboard()->setText(paths.join(QLatin1Char('\n')));
    set({}, false);
}

void FileClipboard::pasted()
{
    if (!m_cut)
        return;
    m_gone = m_files;
    if (QGuiApplication::clipboard()->ownsClipboard())
        QGuiApplication::clipboard()->clear();
    set({}, false);
}

void FileClipboard::set(const QStringList &paths, bool cut)
{
    // The clipboard of another program still has the files that were cut there and that are pasted by now.
    const bool gone = cut && !paths.isEmpty() && paths == m_gone;
    if (!gone && !paths.isEmpty())
        m_gone.clear();
    const QStringList files = gone ? QStringList() : paths;
    if (files == m_files && (cut == m_cut || files.isEmpty()))
        return;
    m_files = files;
    m_cut = cut && !files.isEmpty();
    Q_EMIT changed();
}
