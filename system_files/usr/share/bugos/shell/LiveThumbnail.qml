// The live picture of one window in a window preview (WindowPreview.qml), as in Plasma's own task manager
// (plasma-desktop, applets/taskmanager PipeWireThumbnail.qml): ScreencastingRequest asks KWin to stream the window
// (the Wayland protocol zkde_screencast_unstable_v1; KWin only offers it to bugos-shell because bugos-shell.desktop
// lists it in X-KDE-Wayland-Interfaces) and PipeWireSourceItem (kpipewire) shows that stream, scaled to fit with its
// own aspect ratio, sharp at any screen scale because the stream has the window's real pixels.
//
// A file of its own, loaded by a Loader: if org.kde.pipewire or ScreencastingRequest is missing, only this file fails
// to load, and the preview shows the app icon instead. The stream stops when the card goes away.
import QtQuick
import org.kde.pipewire as PipeWire
import org.kde.taskmanager as TaskManager

Item {
    id: thumbnail
    property string uuid: ""                       // KWin's uuid of the window (from the task list's WinIdList)
    readonly property bool ready: stream.ready && request.nodeId > 0

    PipeWire.PipeWireSourceItem {
        id: stream
        objectName: "pipeWireSource"
        anchors.fill: parent
        nodeId: request.nodeId
        visible: thumbnail.ready
    }

    TaskManager.ScreencastingRequest {
        id: request
        objectName: "screencastingRequest"
        uuid: thumbnail.uuid
    }
}
