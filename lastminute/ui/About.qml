import QtQuick
import QtQuick.Layouts

Page {
    id: about
    property var rows: []
    property bool copied: false
    onOpenChanged: if (open) { rows = backend.about(); copied = false }

    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 150; radius: 16
        border.width: 1; border.color: "#5a2a30"
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "#5c1820" }
            GradientStop { position: 0.6; color: "#2b1519" }
            GradientStop { position: 1; color: "#1b1b20" }
        }
        RowLayout {
            anchors { fill: parent; margins: 24 }
            spacing: 22
            Image { source: "lastminute.png"; sourceSize: Qt.size(192, 192); Layout.preferredWidth: 96; Layout.preferredHeight: 96; smooth: true; mipmap: true }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                RowLayout {
                    spacing: 12
                    Text { text: "LastMinute"; color: "#ffffff"; font.pixelSize: 28; font.bold: true }
                    Rectangle {
                        implicitWidth: version.implicitWidth + 20; implicitHeight: 26; radius: 13; color: "#e5252f"
                        Text { id: version; anchors.centerIn: parent; text: "v" + backend.version; color: "#ffffff"; font.pixelSize: 13; font.bold: true }
                    }
                }
                Text { text: T.slogan; color: "#d8c8ca"; font.pixelSize: 14; Layout.fillWidth: true; wrapMode: Text.Wrap }
                Text { text: T.local; color: "#a89497"; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.Wrap }
            }
        }
    }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: table.implicitHeight + 28; radius: 16
        color: "#1b1b20"; border.width: 1; border.color: "#2b2b32"
        ColumnLayout {
            id: table
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14; leftMargin: 18; rightMargin: 18 }
            spacing: 9
            Repeater {
                model: about.rows
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Text { text: modelData.name; color: "#94949e"; font.pixelSize: 13; Layout.preferredWidth: 170 }
                    Text { text: modelData.value; color: "#f4f4f5"; font.pixelSize: 13; Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText }
                }
            }
        }
    }
    Chip { icon: "copy"; label: about.copied ? T.copied : T.copy; onClicked: { backend.copyAbout(); about.copied = true } }
}
