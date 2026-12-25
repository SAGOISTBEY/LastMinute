import QtQuick
import QtQuick.Layouts

// One setting: icon, title and explanation, the control on the right or below
Rectangle {
    id: card
    property string icon
    property string title
    property string info
    default property alias control: side.data
    property alias below: under.data
    Layout.fillWidth: true
    implicitHeight: column.implicitHeight + 28
    radius: 16
    color: hover.hovered ? "#212127" : "#1b1b20"
    border.width: 1; border.color: hover.hovered ? "#4a3035" : "#2b2b32"
    Behavior on color { ColorAnimation { duration: 150 } }
    Behavior on border.color { ColorAnimation { duration: 150 } }
    HoverHandler { id: hover }

    ColumnLayout {
        id: column
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 16; rightMargin: 16 }
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            spacing: 14
            Rectangle {
                implicitWidth: 42; implicitHeight: 42; radius: 12
                gradient: Gradient {
                    GradientStop { position: 0; color: "#55232a" }
                    GradientStop { position: 1; color: "#351a20" }
                }
                Icon { name: card.icon; size: 22; anchors.centerIn: parent }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text { text: card.title; color: "#f4f4f5"; font.pixelSize: 15; font.bold: true; Layout.fillWidth: true; elide: Text.ElideRight }
                Text { visible: text !== ""; text: card.info; color: "#94949e"; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText }
            }
            Row { id: side; spacing: 8 }
        }
        RowLayout { id: under; visible: children.length > 0; Layout.fillWidth: true; Layout.leftMargin: 56; spacing: 16 }
    }
}
