// The icons that apps bring into the icon theme. An app puts a picture in a folder that belongs to the theme (a Flatpak in one that it
// exports, another app in ~/.local/share/icons), and everything asks for it by name: Start, the taskbar, the tray, a notification, a file of
// a kind that the app knows. The icon loaders of KDE and Qt read that file on the thread that asks, here the one of the whole desktop, and a
// file of 2 kB can keep them busy for good (B694, as B638 for the pictures that an app sends). So this finds out whose file it is: the icons
// of the system come from the theme, and those of an app are read as every other picture of an app (plaatjes.h).
//
// The rules for names are those of bugos_pictures.icon(), that does the same for our own programs. On the GUI thread.
#pragma once

#include <QObject>
#include <QPixmap>
#include <QVariant>

class ThemeIcons : public QObject
{
    Q_OBJECT
public:
    using QObject::QObject;

    // Is there an icon with exactly this name?
    static bool exists(const QString &name);
    // The icon for this name, in exactly this many pixels. Empty: there is none, or it cannot be drawn.
    static QPixmap pixmap(const QString &name, const QSize &size);
    // The icon (a QIcon) that KDE's list of tasks has for a button on the taskbar, and the app of that button (applications:org.x.y.desktop).
    // An icon of an app comes back as one that is read when it is drawn, and that looks like any other program when that cannot be done.
    Q_INVOKABLE QVariant safe(const QVariant &icon, const QString &launcher) const;
};
