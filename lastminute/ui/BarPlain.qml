import QtQuick

// X11, GNOME and systems without LayerShellQt: a normal window on top
Window {
    id: bar
    readonly property real fit: Math.min(1, (Screen.width - 16) / content.implicitWidth)   // small screens
    width: Math.floor(content.implicitWidth * fit); height: Math.ceil((content.implicitHeight + 12) * fit)
    visible: false
    property bool anyScreen: true
    property bool focusless: false     // X11: past the window manager, a game keeps the focus
    color: "transparent"
    title: "LastMinute"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
           | (focusless ? Qt.BypassWindowManagerHint | Qt.WindowDoesNotAcceptFocus : 0)
    x: Screen.virtualX + (Screen.width - width) / 2; y: Screen.virtualY
    onVisibleChanged: if (visible) { raise(); if (!focusless) { requestActivate(); content.forceActiveFocus() } }
    BarContent { id: content; y: 12 * bar.fit; width: implicitWidth; height: implicitHeight; scale: bar.fit; transformOrigin: Item.TopLeft }
}
