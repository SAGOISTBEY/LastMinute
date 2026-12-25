import QtQuick
import org.kde.layershell as LayerShell

// Wayland with layer-shell: above everything, also fullscreen games
Window {
    id: bar
    readonly property real fit: Math.min(1, (Screen.width - 16) / content.implicitWidth)   // small screens
    width: Math.floor(content.implicitWidth * fit); height: Math.ceil((content.implicitHeight + 12) * fit)
    visible: false
    property bool anyScreen: true
    property bool focusless: false     // the keys come from hotkey.py: a game keeps the focus
    color: "transparent"
    title: "LastMinute"
    flags: Qt.FramelessWindowHint
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop
    LayerShell.Window.keyboardInteractivity: focusless ? LayerShell.Window.KeyboardInteractivityNone
                                                       : LayerShell.Window.KeyboardInteractivityExclusive
    LayerShell.Window.scope: "lastminute"
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.wantsToBeOnActiveScreen: anyScreen
    onVisibleChanged: if (visible && !focusless) content.forceActiveFocus()
    BarContent { id: content; y: 12 * bar.fit; width: implicitWidth; height: implicitHeight; scale: bar.fit; transformOrigin: Item.TopLeft }
}
