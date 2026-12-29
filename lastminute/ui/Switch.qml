import QtQuick

Rectangle {
    id: sw
    property bool on: false
    signal toggled()
    implicitWidth: 52; implicitHeight: 28; radius: 14
    color: on ? backend.look.accent : backend.look.chipHover
    border.width: activeFocus ? 2 : 0; border.color: "#ffffff"
    Behavior on color { ColorAnimation { duration: 150 } }
    activeFocusOnTab: true
    Keys.onSpacePressed: toggled()
    Rectangle {
        width: 22; height: 22; radius: 11; y: 3; x: sw.on ? 27 : 3
        color: "#ffffff"
        Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
    }
    MouseArea { anchors.fill: parent; onClicked: sw.toggled() }
}
