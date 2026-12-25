import QtQuick
import org.kde.layershell as LayerShell

// Wayland with layer-shell: above everything, also fullscreen games
Window {
    id: bar
    width: content.implicitWidth; height: content.implicitHeight + 12
    visible: false
    property bool anyScreen: true
    color: "transparent"
    title: "LastMinute"
    flags: Qt.FramelessWindowHint
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityExclusive
    LayerShell.Window.scope: "lastminute"
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.wantsToBeOnActiveScreen: anyScreen
    onVisibleChanged: if (visible) { content.forceActiveFocus() }
    BarContent { id: content; anchors { fill: parent; topMargin: 12 } }
}
