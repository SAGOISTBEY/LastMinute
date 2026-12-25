import QtQuick

// X11, GNOME and systems without LayerShellQt: a normal window on top
Window {
    id: bar
    width: content.implicitWidth; height: content.implicitHeight + 12
    visible: false
    property bool anyScreen: true
    color: "transparent"
    title: "LastMinute"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
    x: Screen.virtualX + (Screen.width - width) / 2; y: Screen.virtualY
    onVisibleChanged: if (visible) { raise(); requestActivate(); content.forceActiveFocus() }
    BarContent { id: content; anchors { fill: parent; topMargin: 12 } }
}
