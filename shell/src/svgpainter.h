// Draws the SVG that an app gives as its icon, in a process of its own.
//
// An SVG is a small program. 2 kB can ask for a billion shapes, and Qt draws all of them, however long that takes: on the GUI thread of
// the shell that was a desktop without taskbar, Start and notifications for good (B638). What a file costs cannot be seen in its size or
// in the number of its parts: 4000 lines are two seconds of work in one file and 10 ms in a real icon. So another process draws it, and
// the kernel ends that process when it works too long or wants too much memory. The icon is then the one of a file that is no picture.
//
// Not for the icons of the theme (QIcon::fromTheme): these are of BugOS itself, or of an app that you installed.
#pragma once

#include <QImage>

namespace SvgPainter
{
// The drawing, as large as fits in 'size'; empty when there is none, when it is too much work or when it needs other files. Only on the
// GUI thread, which waits for it: a few ms, and about 50 when the process has to start. That one stays for the next icon, until there
// was none for half a minute.
QImage draw(const QByteArray &svg, const QSize &size);

// The process itself: the same program with this as its first argument. So main() begins with
//     if (SvgPainter::isPainter(argc, argv)) return SvgPainter::run(argc, argv);
bool isPainter(int argc, char **argv);
int run(int argc, char **argv);
}
