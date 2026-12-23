// Plaatjes: de pictogrammen die een melding als beeld meestuurt (niet als naam uit het thema), in het geheugen.
//
// Een Flatpak-app (Firefox) stuurt via het meldingenportaal zijn pictogram als de bytes van een PNG of JPEG, of als
// een bestand dat alleen open is (een 'file descriptor'). De QML toont pictogrammen als image://icon/<naam>; voor zo'n
// beeld wordt de naam "melding:<nummer>" en zoekt de pictogrammenleverancier (main.cpp) het hier op.
//
// Waarom in het geheugen en niet als bestand: er blijft niets op schijf achter (een avatar of een websitepictogram
// zegt iets over jou), en er hoeft niets opgeruimd te worden. Er zijn er nooit meer dan MAX (genoeg voor de kaartjes
// en het meldingencentrum); het oudste gaat eerst weg.
#pragma once

#include <QByteArray>
#include <QImage>
#include <QString>

class QIODevice;

namespace Plaatjes
{
constexpr int MAX = 80;                      // meldingencentrum (50) + kaartjes (5) + ruimte
constexpr qint64 MAX_BYTES = 4 * 1024 * 1024; // een pictogram van meer dan 4 MB lezen we niet
constexpr int MAX_MAAT = 128;                 // a card shows 40 px, so 80 on a screen at 200 %; some more when it is not square
constexpr int MAX_SIDE = 1024;                // a picture as raw pixels: larger than this is not used
constexpr qint64 MAX_PHOTO = 256 * 1024 * 1024;    // a photo or a screenshot on the disk: these two only keep out what
constexpr qint64 MAX_PIXELS = 500 * 1000 * 1000;   // would keep us busy for a long time

// What is in a file, whatever its name says (a "photo.jpg" can be anything). Quick: nothing is drawn or unpacked yet.
enum class Kind {
    Photo,   // pixels, that are read in one go, whatever somebody has put in the file: the shell does that itself
    Heavy,   // can ask for any amount of work: only PictureReader reads it (SVG, TIFF, HEIF, AVIF, JPEG XL, a PNG full of texts) (B638)
    Other,   // no picture, or a program: never read (PDF, EPS, MNG, KRA, a JPEG that never ends)
};
Kind kindOf(QIODevice &file);
// Reads it, whatever that costs. An icon: all of it, in at most 'size'. A photo: large enough to fill 'size'. A picture that is smaller
// stays as it is, except an SVG.
enum class Fit { Icon, Photo };
QImage read(QIODevice &file, const QSize &size, Fit fit);

// Bewaar een beeld; geeft de naam voor de QML ("melding:7"). Een leeg beeld: een lege naam.
QString bewaar(const QImage &beeld);
// Het beeld bij een naam ("melding:7"), of een leeg beeld als het er (niet meer) is.
QImage haal(const QString &naam);
bool isPlaatje(const QString &naam);

// Bytes (PNG, JPEG, SVG, WebP, ...) als beeld, hoogstens MAX_MAAT groot. Te veel bytes, onleesbaar, of een beeld dat
// zegt dat het gigantisch is: een leeg beeld (en dan krijgt de melding gewoon het pictogram van de app). On the GUI thread.
QImage uitBytes(const QByteArray &bytes);
// The raw pixels that an app sends with a notification (the hint image-data): rows of 3 or 4 bytes a pixel, red first, 'stride' bytes
// from one row to the next.
struct Pixels {
    int width = 0, height = 0, stride = 0;
    bool alpha = false;
    int bits = 0, channels = 0;   // 8 bits for each of the 3 or 4 colours
    QByteArray bytes;
};
// As a picture of at most MAX_MAAT. The numbers come from the app: when they do not fit together, or it is larger than MAX_SIDE, empty.
QImage fromPixels(const Pixels &pixels);
// Een open bestand (file descriptor) lezen, vanaf het begin, hoogstens MAX_BYTES. Het bestand blijft open (de
// aanroeper is er eigenaar van). Lukt het niet: lege bytes.
QByteArray uitBestand(int fd);
// An icon from an absolute path that an app gave (a notification's app_icon or image-path, a tray icon's IconName, a
// menu's icon-name), at most 'size'. Only a regular file of at most MAX_BYTES is read: a pipe, socket or device as the
// icon would make the shell wait or read forever. Empty when it cannot be read as a picture, or when its drive does not answer in time.
// A drawing that follows the colours of the theme has those of now. On the GUI thread.
QImage fromPath(const QString &path, const QSize &size);
// Can KDE's code read this file as an icon, here and now? (Its task list does that itself with a launcher that names a file.) No, when that
// can hold up the desktop: a drawing that never ends, a pipe, or a file on a drive that does not answer. Yes when there is no such file.
bool isHarmless(const QString &path);
// A photo that fills 'size' (the wallpaper, the screenshot on a notification): big enough in both directions, so that what you see of
// it is as sharp as the screen, and no bigger than that. A smaller picture stays as it is. Only a regular file with a photo in it is
// read, up to MAX_PHOTO and MAX_PIXELS. That can take a second: call it from a thread. patience: how many ms a drive gets that can be
// silent (drives.h), because the thread of QML has the other photos to read too.
QImage photo(const QString &path, const QSize &size, int patience = 10'000);
}
