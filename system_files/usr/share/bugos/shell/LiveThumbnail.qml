// The live picture of one window in a window preview (WindowPreview.qml), as in Plasma's own task manager
// (plasma-desktop, applets/taskmanager PipeWireThumbnail.qml): ScreencastingRequest asks KWin to stream the window
// (the Wayland protocol zkde_screencast_unstable_v1; KWin before 6.8 only offered it to a program that lists it in its
// .desktop file) and PipeWireSourceItem (kpipewire) shows that stream, scaled to fit with its own aspect ratio, sharp
// at any screen scale because the stream has the window's real pixels.
//
// A file of its own, loaded by a Loader: if org.kde.pipewire or ScreencastingRequest is missing, only this file fails
// to load, and the preview shows the app icon instead. The stream lives exactly as long as this item: the card goes
// away (the preview closes, the window closes), the request is destroyed and KWin stops streaming.
//
// streamStarted() / streamMissing(): KWin gave a PipeWire node for the window, or none within streamTimeout ms (the
// protocol was not offered to bugos-shell, PipeWire is not running, KWin refused the window). WindowPreview.qml
// counts these to log why the previews show icons, once, to the journal.
import QtQuick
import org.kde.pipewire as PipeWire
import org.kde.taskmanager as TaskManager

Item {
    id: thumbnail
    property string uuid: ""                       // KWin's uuid of the window (from the task list's WinIdList)
    property int streamTimeout: 3000
    readonly property bool ready: stream.ready && request.nodeId > 0
    signal streamStarted()
    signal streamMissing()

    PipeWire.PipeWireSourceItem {
        id: stream
        objectName: "pipeWireSource"
        anchors.fill: parent
        nodeId: request.nodeId
        // Never hidden while it waits: kpipewire pauses the stream of an item that is not visible, and then the first
        // picture, which makes it ready, never comes. Without a picture it draws nothing.
    }

    TaskManager.ScreencastingRequest {
        id: request
        objectName: "screencastingRequest"
        uuid: thumbnail.uuid
        onNodeIdChanged: {
            if (request.nodeId > 0 && waiting.running) {
                waiting.stop()
                thumbnail.streamStarted()
            }
        }
    }

    // Started for every new uuid; a node id that is already there (KWin answered at once) counts as started.
    Timer {
        id: waiting
        interval: thumbnail.streamTimeout
        onTriggered: if (request.nodeId === 0) thumbnail.streamMissing()
    }
    function watch() {
        waiting.stop()
        if (uuid === "")
            return
        if (request.nodeId > 0)
            streamStarted()
        else
            waiting.start()
    }
    onUuidChanged: watch()
}
