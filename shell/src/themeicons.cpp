#include "themeicons.h"
#include "drives.h"
#include "kdebestand.h"
#include "plaatjes.h"

#include <QDir>
#include <QFile>
#include <QHash>
#include <QIcon>
#include <QIconEngine>
#include <QPainter>
#include <QStandardPaths>

#include <algorithm>
#include <climits>
#include <dirent.h>
#include <functional>
#include <optional>
#include <sys/stat.h>
#include <unistd.h>

namespace
{
struct File {
    QString path;
    int size;       // of its folder (48x48); 0 when that does not say one (scalable)
    bool drawing;   // sharp at every size
};
using Files = QHash<QString, QList<File>>;   // by the name of the icon

struct Icon {
    QList<File> files;
    int before;     // in so many themes KDE looks for this name first
    std::optional<bool> ours;
};
// What apps brought into the icon theme.
struct Brought {
    QStringList themes;               // the one in use, the ones that it builds on, and the ones that KDE always looks in
    QHash<QString, qint64> folders;   // and when each of them changed
    QHash<QString, Icon> icons;
};

// The files of the system itself, that nobody can change. (The test has its own.)
QString usr()
{
    static const QString folder = qEnvironmentVariable("BUGOS_USR", QStringLiteral("/usr")) + QLatin1Char('/');
    return folder;
}

qint64 changed(const QString &folder)
{
    struct stat info {};
    return ::stat(QFile::encodeName(folder).constData(), &info) == 0 ? qint64(info.st_mtim.tv_sec) * 1'000'000'000 + info.st_mtim.tv_nsec : -1;
}

// The pictures in this folder, and so many folders deeper. A folder is called after the size of what is in it: 48x48.
void collect(Files &found, QHash<QString, qint64> &folders, const QString &folder, int deep, int size = 0)
{
    folders.insert(folder, changed(folder));   // also when it is not there: an app can make it
    DIR *const items = ::opendir(QFile::encodeName(folder).constData());
    while (const dirent *item = items ? ::readdir(items) : nullptr) {
        const QString name = QFile::decodeName(item->d_name), path = folder + QLatin1Char('/') + name;
        const qsizetype dot = name.lastIndexOf(QLatin1Char('.'));
        const QString kind = name.mid(dot + 1);
        const bool drawing = kind == QLatin1String("svg") || kind == QLatin1String("svgz");
        if (dot > 0 && (drawing || kind == QLatin1String("png") || kind == QLatin1String("xpm")))
            found[name.left(dot)] << File{path, size, drawing};
        else if (deep > 0 && dot != 0 && (item->d_type == DT_DIR || (item->d_type == DT_UNKNOWN && QFileInfo(path).isDir())))
            collect(found, folders, path, deep - 1, qMax(size, name.section(QLatin1Char('x'), 0, 0).toInt()));
    }
    if (items)
        ::closedir(items);
}

// Made again when there is something new: an app that was installed just now has its icon at once.
Brought &brought()
{
    static Brought all;
    const auto same = [](const QHash<QString, qint64> &folders) {
        for (auto folder = folders.cbegin(); folder != folders.cend(); ++folder) {
            if (changed(folder.key()) != folder.value())
                return false;
        }
        return true;
    };
    const QString theme = QIcon::themeName();
    if (all.themes.value(0) == theme && same(all.folders))
        return all;
    all = {{theme}, {}, {}};
    const QString home = QDir::homePath();
    QStringList data = QStandardPaths::standardLocations(QStandardPaths::GenericDataLocation), tops, pixmaps;
    data << home + QStringLiteral("/.local/share/flatpak/exports/share") << QStringLiteral("/var/lib/flatpak/exports/share");
    data.removeDuplicates();
    for (const QString &folder : std::as_const(data)) {
        tops << folder + QStringLiteral("/icons");
        pixmaps << folder + QStringLiteral("/pixmaps");
    }
    tops << home + QStringLiteral("/.icons");
    const auto isNear = [](const QString &place) { return Drives::follow(place).drive.isEmpty(); };   // on no drive that can be silent
    tops.erase(std::remove_if(tops.begin(), tops.end(), std::not_fn(isNear)), tops.end());
    for (int i = 0; i < all.themes.size(); ++i) {
        for (const QString &top : std::as_const(tops)) {
            const auto about = KdeBestand::lees(top + QLatin1Char('/') + all.themes.at(i) + QStringLiteral("/index.theme"));
            for (const QString &parent : about.value(QStringLiteral("Icon Theme")).value(QStringLiteral("Inherits")).split(QLatin1Char(','))) {
                if (!parent.trimmed().isEmpty() && !parent.contains(QLatin1Char('/')))
                    all.themes << parent.trimmed();
            }
            all.themes.removeDuplicates();
        }
    }
    all.themes << QStringLiteral("breeze") << QStringLiteral("hicolor");
    all.themes.removeDuplicates();
    // KDE looks in theme after theme, and at last for a loose file.
    for (int i = 0; i <= all.themes.size(); ++i) {
        const bool loose = i == all.themes.size();
        Files found;
        for (const QString &top : loose ? tops + pixmaps : std::as_const(tops)) {
            const QString place = loose ? top : top + QLatin1Char('/') + all.themes.at(i);
            if (!place.startsWith(usr()) && isNear(place))
                collect(found, all.folders, place, loose ? 0 : 3);
        }
        for (auto icon = found.cbegin(); icon != found.cend(); ++icon) {
            if (!all.icons.contains(icon.key()))
                all.icons.insert(icon.key(), {icon.value(), i, {}});
        }
    }
    return all;
}

// Does the system have a drawing with this name in a theme where KDE looks before it comes to the one of the app?
bool isOurs(const QString &name, Icon &icon, const QStringList &themes)
{
    static QHash<QString, QStringList> known;   // the folders of a theme
    const auto has = [&name](const QString &theme) {
        if (!known.contains(theme)) {
            QStringList &folders = known[theme];
            const QString top = usr() + QStringLiteral("share/icons/") + theme + QLatin1Char('/');
            for (const QString &one : QDir(top).entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
                for (const QString &two : QDir(top + one).entryList(QDir::Dirs | QDir::NoDotAndDotDot))
                    folders << top + one + QLatin1Char('/') + two + QLatin1Char('/');
            }
        }
        const QStringList &folders = known[theme];
        return std::any_of(folders.cbegin(), folders.cend(), [&name](const QString &folder) {
            return ::access(QFile::encodeName(folder + name + QStringLiteral(".svg")).constData(), F_OK) == 0;
        });
    };
    if (!icon.ours)
        icon.ours = std::any_of(themes.cbegin(), themes.cbegin() + icon.before, has);
    return *icon.ours;
}

// Can this be the name of an icon? A file has a name of at most 255 bytes, and a path is no name: KDE's icon loader finds the file /tmp/x.svg
// with "../../../../tmp/x", and draws it here in the shell (B638).
bool isName(const QString &name)
{
    return !name.isEmpty() && name.size() <= 255 && !name.contains(QLatin1Char('/'));
}

// What the theme has for a name. KDE's loader looks in all its folders for it, and then again and again, each time without what stands
// behind the last dash: with a name of 2 kB from an app that took half a minute. The system's own names have at most seven dashes.
QIcon fromTheme(const QString &name)
{
    return QIcon::fromTheme(name.section(QLatin1Char('-'), 0, 8), QIcon());
}

bool isBrought(const QString &name)
{
    Brought &all = brought();
    const auto icon = all.icons.find(name);
    return icon != all.icons.end() && !isOurs(name, *icon, all.themes);
}

// The name under which an app brought this icon along; empty when the system has it, or nobody.
QString ofApp(const QString &name)
{
    if (!isName(name))
        return QString();
    if (isBrought(name))
        return name;
    // KDE's loader takes the name without the extension too, and then without those last parts.
    const QString inTheme = fromTheme(name).name();
    QString part = name;
    for (const QLatin1String end : {QLatin1String(".svg"), QLatin1String(".svgz"), QLatin1String(".png"), QLatin1String(".xpm")}) {
        if (name.endsWith(end))
            part.chop(end.size());
    }
    for (qsizetype dash = part.size(); dash > 0; dash = part.lastIndexOf(QLatin1Char('-'))) {
        part.truncate(dash);
        if (part == inTheme)
            break;
        if (isBrought(part))
            return part;
    }
    return isBrought(inTheme) ? inTheme : QString();   // (it has more rules, for the general icon of a kind of file)
}

// The icon that an app brought along under this name, or that is in this file: as KDE draws it, in the middle of so many pixels.
QPixmap drawn(const QString &app, const QSize &size)
{
    QString path = app;
    if (!app.startsWith(QLatin1Char('/'))) {
        // The file that KDE takes: one of this size, a drawing, the next larger one, or else the largest.
        const int side = qMin(size.width(), size.height());
        const auto far = [side](const File &file) { return file.size == side ? 0 : file.drawing ? 1 : file.size > side ? file.size : INT_MAX - file.size; };
        const QList<File> files = brought().icons.value(app).files;
        const auto best = std::min_element(files.cbegin(), files.cend(), [&far](const File &a, const File &b) { return far(a) < far(b); });
        path = best == files.cend() ? QString() : best->path;
    }
    const QImage picture = Plaatjes::fromPath(path, size);
    if (picture.isNull() || picture.size() == size)
        return QPixmap::fromImage(picture);
    QPixmap whole(size);
    whole.fill(Qt::transparent);
    QRect place(QPoint(), picture.size().scaled(size, Qt::KeepAspectRatio));
    place.moveCenter(whole.rect().center());
    QPainter painter(&whole);
    painter.setRenderHint(QPainter::SmoothPixmapTransform);
    painter.drawImage(place, picture);
    return whole;
}

// Such an icon for Kirigami.Icon, that asks for it at the size and the scale of the screen. It has no name: whoever asks the theme for
// that would read the file there after all. (It looks the same in every state: a button on the taskbar is never off.)
class AppIcon : public QIconEngine
{
public:
    explicit AppIcon(const QString &app)
        : m_app(app)
    {
    }
    QIconEngine *clone() const override { return new AppIcon(m_app); }
    QPixmap pixmap(const QSize &size, QIcon::Mode mode, QIcon::State state) override { return scaledPixmap(size, mode, state, 1); }
    QPixmap scaledPixmap(const QSize &size, QIcon::Mode, QIcon::State, qreal scale) override
    {
#if QT_VERSION < QT_VERSION_CHECK(6, 8, 0)
        const QSize pixels = size;   // Qt has done that already
#else
        const QSize pixels = size * scale;
#endif
        QPixmap picture = drawn(m_app, pixels);
        if (picture.isNull())
            picture = ThemeIcons::pixmap(QStringLiteral("application-x-executable"), pixels);
        picture.setDevicePixelRatio(scale);
        return picture;
    }
    void paint(QPainter *painter, const QRect &rect, QIcon::Mode mode, QIcon::State state) override
    {
        painter->drawPixmap(rect, pixmap(rect.size() * painter->device()->devicePixelRatio(), mode, state));
    }

private:
    const QString m_app;
};
} // namespace

bool ThemeIcons::exists(const QString &name)
{
    return isName(name) && (isBrought(name) || fromTheme(name).name() == name);
}

QPixmap ThemeIcons::pixmap(const QString &name, const QSize &size)
{
    if (!isName(name))
        return QPixmap();
    const QString app = ofApp(name);
    // Qt Quick already asks for device pixels (sourceSize times the screen's scale: 20 for 16 at 125 %). QIcon's pixmap(size) would multiply
    // by the scale once more (25 px), and Qt Quick then shrinks that back to 20: soft icons at 125 % and 150 %. Ratio 1.0: exactly the pixels
    // asked for, rendered sharp from the SVG.
    return app.isEmpty() ? fromTheme(name).pixmap(size, 1.0) : drawn(app, size);
}

QVariant ThemeIcons::safe(const QVariant &icon, const QString &launcher) const
{
    // KDE's list takes the icon of the app, or else the one that its window gives.
    for (const QString &wanted : {KdeBestand::launcher(launcher).icoon, icon.value<QIcon>().name()}) {
        // A file, or a name that leaves the folders of the theme (isName): that one has no picture, so it looks as any other program.
        const bool file = wanted.contains(QLatin1Char('/'));
        const QString app = file ? QDir::cleanPath(wanted) : ofApp(wanted);
        if (!app.isEmpty() && !(file && app.startsWith(usr())))
            return QVariant::fromValue(QIcon(new AppIcon(app)));
    }
    return icon;
}
