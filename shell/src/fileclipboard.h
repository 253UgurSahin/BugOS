// FileClipboard: Cut, Copy and Paste on the desktop (Bureaublad.qml), with the clipboard of Files and of every other file
// manager.
//
// Which files there are comes from Clipboard (clipboard.h), that reads what is copied in a thread of its own: asking Qt for
// it would make the desktop wait for the program that copied.
#pragma once

#include <QObject>
#include <QStringList>

class FileClipboard : public QObject
{
    Q_OBJECT
    // The files that Paste brings (whole paths). Empty: there is nothing to paste.
    Q_PROPERTY(QStringList files READ files NOTIFY changed)
    Q_PROPERTY(bool cut READ cut NOTIFY changed)   // they move
public:
    using QObject::QObject;

    QStringList files() const { return m_files; }
    bool cut() const { return m_cut; }
    // Ctrl+C or Ctrl+X on these.
    Q_INVOKABLE void put(const QStringList &paths, bool cut);
    // The whole paths as text, one per line (Copy as path).
    Q_INVOKABLE void putPaths(const QStringList &paths);
    // What was cut has been pasted: it is not there any more.
    Q_INVOKABLE void pasted();

public Q_SLOTS:
    void set(const QStringList &paths, bool cut);

Q_SIGNALS:
    void changed();

private:
    QStringList m_files, m_gone;   // m_gone: cut and pasted
    bool m_cut = false;
};
