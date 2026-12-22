// Reads a picture that can be any amount of work, in a process of its own.
//
// Some kinds of picture are small programs. An SVG of 2 kB can ask for a billion shapes, a JPEG XL of 10 kB can have a hundred layers of
// half a second each, and every tile of a TIFF can be the same large piece of the file. Qt does all of it, however long that takes: on the
// GUI thread of the shell that was a desktop without taskbar, Start and notifications for good (B638). What a file costs cannot be seen in
// its size or in the number of its parts: 4000 lines are two seconds of work in one SVG and 10 ms in a real icon. So another process reads
// it, and the kernel ends that process when it works too long or wants too much memory. It is then a file that is no picture.
//
// Not for the icons of the theme (QIcon::fromTheme): these are of BugOS itself, or of an app that you installed.
#pragma once

#include <QImage>

namespace PictureReader
{
// All of the picture in at most 'size'; empty when there is none, when it is too much work (half a second) or when it needs other files.
// Only on the GUI thread, which waits for it: a few ms, and about 50 when the process has to start. That one stays for the next icon, until
// there was none for half a minute.
QImage icon(const QByteArray &bytes, const QSize &size);
extern int minute;   // ms (shorter in the test). In each minute the desktop waits at most two seconds for slow icons; then there are none.
// From an open file, large enough to fill 'size'. On another thread: a photo from a phone takes a second, and one that is too much work ten.
QImage photo(int fd, const QSize &size);

// The process itself: the same program with other arguments. So main() begins with
//     if (PictureReader::isReader(argc, argv)) return PictureReader::run(argc, argv);
bool isReader(int argc, char **argv);
int run(int argc, char **argv);
}
