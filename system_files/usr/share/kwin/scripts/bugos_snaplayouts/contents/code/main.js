/*
    BugOS Snap Layouts: a small panel with the halves and quarters of the screen, under the maximize button of a window.
    It opens when the pointer rests on that button, and with Meta+Z, like Windows 11.

    Who does what: KWin knows the window and can snap it, but a script cannot draw. So this script asks the BugOS shell
    (org.kde.plasmashell, the method snapLayouts of shell/src/schil.h) to show the panel at a place on a screen, and the
    shell answers with the choice: the name of a part, or "" for nothing. Until then KWin and the window go on as always.
    In a session without the BugOS shell nobody answers, and nothing happens.

    Two actions of kglobalaccel, both in the component "kwin":
      "BugOS Snap Layouts"          Meta+Z: the panel has the keyboard;
      "BugOS Snap Layouts Pointer"  no keys: the title bar asks for it (decoration/src/button.cpp, bugos_titlebar.py) when
                                    the pointer rests on the maximize button. The window keeps the keyboard.

    What KWin gives us (KWin 6.8, src/scripting): registerShortcut, callDBus (with a function for the answer, it never
    waits), workspace (activeWindow, cursorPos, slotWindowQuickTile...). Settings > Multitasking turns the script on or off
    (kwinrc [Plugins] bugos_snaplayoutsEnabled). Tested by tools/test_snap_layouts.py with stand-ins.
*/

// The parts of the screen, relative to it, and what KWin calls to put the active window there.
var PARTS = {
    "left": [0, 0, 0.5, 1, "slotWindowQuickTileLeft"],
    "right": [0.5, 0, 0.5, 1, "slotWindowQuickTileRight"],
    "top": [0, 0, 1, 0.5, "slotWindowQuickTileTop"],
    "bottom": [0, 0.5, 1, 0.5, "slotWindowQuickTileBottom"],
    "top-left": [0, 0, 0.5, 0.5, "slotWindowQuickTileTopLeft"],
    "top-right": [0.5, 0, 0.5, 0.5, "slotWindowQuickTileTopRight"],
    "bottom-left": [0, 0.5, 0.5, 0.5, "slotWindowQuickTileBottomLeft"],
    "bottom-right": [0.5, 0.5, 0.5, 0.5, "slotWindowQuickTileBottomRight"]
};
var BAR = 40;   // the height of a title bar: the panel opens under it

function near(a, b) { return Math.abs(a - b) < 0.01; }

// The part this window fills now, or "". (KWin sends a window that is asked to the part where it already is to the next
// screen, as for a second Meta+arrow.)
function partOf(window) {
    var tile = window.tile;
    if (!tile || !tile.relativeGeometry) {
        return "";
    }
    var g = tile.relativeGeometry;
    for (var name in PARTS) {
        var p = PARTS[name];
        if (near(g.x, p[0]) && near(g.y, p[1]) && near(g.width, p[2]) && near(g.height, p[3])) {
            return name;
        }
    }
    return "";
}

function canSnap(window) {
    return !!window && !window.deleted && window.normalWindow && window.resizeable && window.maximizable && !window.fullScreen
        && !window.move && !window.resize && !!window.output;
}

function snap(window, name) {
    if (!PARTS[name] || !canSnap(window) || partOf(window) === name) {
        return;
    }
    if (window.minimized) {
        window.minimized = false;
    }
    workspace.activeWindow = window;
    workspace[PARTS[name][4]]();
}

function ask(byPointer) {
    var window = workspace.activeWindow;
    if (!canSnap(window)) {
        return;
    }
    var screen = window.output.geometry, frame = window.frameGeometry;
    // Under the pointer, or at the right end of the title bar. The shell keeps the panel inside the screen.
    var x = byPointer ? workspace.cursorPos.x : frame.x + frame.width;
    callDBus("org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell", "snapLayouts", JSON.stringify({
        screen: window.output.name, x: Math.round(x - screen.x), y: Math.round(Math.max(0, frame.y - screen.y) + BAR),
        pointer: byPointer, current: partOf(window)
    }), function (name) { snap(window, String(name || "")); });
}

registerShortcut("BugOS Snap Layouts", "Snap layouts", "Meta+Z", function () { ask(false); });
registerShortcut("BugOS Snap Layouts Pointer", "Snap layouts (maximize button)", "", function () { ask(true); });
