// An icon theme for the shell on a computer without KDE (tools/test_shell_dbus.sh starts it with LD_PRELOAD): without a screen Qt knows none.
#include <QIcon>
#include <QStandardPaths>

[[maybe_unused]] static const bool given = [] {
    QIcon::setThemeSearchPaths(QStandardPaths::locateAll(QStandardPaths::GenericDataLocation, QStringLiteral("icons"), QStandardPaths::LocateDirectory));
    QIcon::setThemeName(QStringLiteral("hicolor"));
    return true;
}();
