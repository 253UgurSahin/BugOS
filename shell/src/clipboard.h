// Clipboard: what you copied is still there when the app that you copied from has closed.
//
// On Wayland the clipboard belongs to the program that copied: a paste asks that program for the contents, and when it stops,
// the clipboard is empty. In a Plasma session Klipper takes it over at that moment, but Klipper is a part of plasmashell and
// this shell runs instead of it. So the shell does it here, in the same way (ext-data-control-v1 of KWin):
//  - What is copied (Ctrl+C, not the selection of the middle mouse button) is read at once and kept in memory, never on disk.
//    What is marked as a password is not read at all. Of a picture only the PNG is kept; a bitmap, for Windows programs, is
//    offered with it and made when somebody asks for it.
//  - While the owner is there, the clipboard stays the owner's: a paste still asks the owner.
//  - When the clipboard becomes empty, the shell offers what it kept, marked with application/x-kde-onlyReplaceEmpty. KWin
//    takes an offer with that mark only when the owner is gone. When the owner is still there, it emptied the clipboard on
//    purpose (a password manager after half a minute) and the clipboard stays empty.
//    (KWin cannot tell the two apart for a program on Xwayland: then what was copied comes back, as with Klipper.)
// All of this happens in a thread of its own: a program that does not answer never holds up the desktop.
#pragma once

#include <QObject>
#include <QStringList>
#include <QThread>

struct ClipboardLimits {
    qint64 bytes = 64 * 1024 * 1024;   // all formats together; a format that does not fit is left out
    int readMs = 20000;    // reading what was copied, all formats together
    int askMs = 1000;      // an owner that needed this long gets no question for one more format
    int pauseMs = 200;     // between two times that the shell starts reading, for a program that copies again and again
    int retryMs = 50;      // KWin says that the owner is still there: ask again after this time (it may be closing), then after
    int retries = 6;       // twice that time, and so on; after so many times it is clear that the owner stays
    int pasteMs = 30000;   // a program that pastes and reads nothing for this long gets no more
    int reconnectMs = 2000;
};

class Clipboard : public QObject
{
    Q_OBJECT
public:
    explicit Clipboard(QObject *parent = nullptr);
    ~Clipboard() override;
    // Keep the clipboard of this session ($WAYLAND_DISPLAY) from now on. Does nothing when it already does.
    void start(const ClipboardLimits &limits = {});

Q_SIGNALS:
    // The files on the clipboard changed: what a paste on the desktop brings (FileClipboard). None: something else was
    // copied, or nothing. cut: they move there.
    void files(const QStringList &paths, bool cut);

private:
    QThread m_thread;
};
