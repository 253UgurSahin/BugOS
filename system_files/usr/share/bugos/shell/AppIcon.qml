// The app icon in a window preview (WindowPreview.qml): the icon the task list has for the app (a QIcon from
// libtaskmanager), drawn by Kirigami. A file of its own, loaded by a Loader: the shell itself never imports Kirigami,
// so it always loads; without Kirigami only the icon is missing.
import QtQuick
import org.kde.kirigami as Kirigami

Kirigami.Icon {
    roundToIconSize: false
}
