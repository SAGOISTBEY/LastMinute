import QtQuick

Rectangle {
    id: chip
    property string label
    property string icon
    property bool selected: false
    signal clicked()
    implicitWidth: Math.max(label ? 56 : implicitHeight, (label ? text.implicitWidth + 26 : 0) + (icon && label ? 26 : 0)); implicitHeight: 34; radius: 10
    opacity: enabled ? 1 : 0.35
    color: mouse.containsMouse ? backend.look.chipHover : backend.look.chip
    border.width: 1; border.color: activeFocus ? "#ffffff" : mouse.containsMouse ? backend.look.chipLineHover : backend.look.chipLine
    scale: mouse.pressed ? 0.96 : 1
    Behavior on color { ColorAnimation { duration: 120 } }
    Behavior on scale { NumberAnimation { duration: 90 } }
    activeFocusOnTab: true
    Keys.onSpacePressed: clicked()

    Rectangle {
        anchors.fill: parent; radius: parent.radius
        opacity: chip.selected ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 140 } }
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: mouse.containsMouse ? backend.look.accentHover : backend.look.accent }
            GradientStop { position: 1; color: mouse.containsMouse ? backend.look.accent2Hover : backend.look.accent2 }
        }
        border.width: chip.activeFocus ? 2 : 0; border.color: "#ffffff"
    }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 8
        Icon { visible: chip.icon !== ""; name: chip.icon; size: 18; anchors.verticalCenter: parent.verticalCenter }
        Text {
            id: text
            visible: chip.label !== ""
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, chip.width - 20 - (chip.icon ? 26 : 0))
            elide: Text.ElideRight; textFormat: Text.PlainText
            text: chip.label; color: "#f4f4f5"; font.pixelSize: 14; font.bold: chip.selected
        }
    }
    MouseArea { id: mouse; anchors.fill: parent; hoverEnabled: true; onClicked: chip.clicked() }
}
