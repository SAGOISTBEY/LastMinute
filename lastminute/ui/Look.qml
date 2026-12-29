import QtQuick
import QtQuick.Layouts

// The background: ready-made colours or an own picture
Card {
    id: look
    icon: "look"; title: T.look; info: T.look_info

    component Tile: Item {
        id: tile
        property string label
        property bool selected
        default property alias content: box.data
        signal clicked()
        Layout.fillWidth: true
        Layout.preferredWidth: 1            // all of them equally wide
        implicitHeight: 62
        activeFocusOnTab: true
        Keys.onSpacePressed: clicked()
        Rectangle {
            id: box
            width: parent.width; height: 42; radius: 10
            color: backend.look.chip
        }
        Rectangle {                         // above the content
            anchors.fill: box; radius: 10; color: "transparent"
            border.width: tile.selected || tile.activeFocus ? 2 : 1
            border.color: tile.selected || tile.activeFocus ? "#ffffff" : area.containsMouse ? "#94949e" : backend.look.chipLineHover
        }
        Text {
            anchors { top: box.bottom; topMargin: 4; horizontalCenter: parent.horizontalCenter }
            width: Math.min(implicitWidth, parent.width); elide: Text.ElideRight
            text: tile.label; color: tile.selected ? "#f4f4f5" : "#a4a4ae"; font.pixelSize: 12; font.bold: tile.selected
        }
        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; onClicked: tile.clicked() }
    }

    Text { visible: backend.picture !== ""; height: 34; verticalAlignment: Text.AlignVCenter; text: T.dim; color: "#94949e"; font.pixelSize: 13 }
    Volume { visible: backend.picture !== ""; from: 20; to: 90; value: backend.dim; onMoved: (v, done) => backend.setDim(v, done) }
    Chip { visible: backend.picture !== ""; icon: "close"; implicitWidth: 38; onClicked: backend.setPicture("") }

    below: [
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Repeater {
                model: backend.themes
                Tile {
                    id: theme
                    required property var modelData
                    label: modelData.label
                    selected: backend.theme === modelData.value
                    onClicked: backend.setTheme(modelData.value)
                    Rectangle {
                        anchors.fill: parent; radius: 10
                        gradient: Gradient {
                            GradientStop { position: 0; color: theme.modelData.glow }
                            GradientStop { position: 1; color: theme.modelData.back }
                        }
                        Rectangle {
                            anchors.centerIn: parent; width: parent.width * 0.5; height: 12; radius: 6
                            gradient: Gradient {
                                orientation: Gradient.Horizontal
                                GradientStop { position: 0; color: theme.modelData.accent }
                                GradientStop { position: 1; color: theme.modelData.accent2 }
                            }
                        }
                    }
                }
            }
            Tile {
                label: T.picture
                selected: backend.picture !== ""
                onClicked: controller.choosePicture()
                Image {
                    anchors { fill: parent; margins: 5 }
                    source: backend.picture; sourceSize.width: 240
                    fillMode: Image.PreserveAspectCrop; asynchronous: true; cache: false
                }
                Icon { visible: backend.picture === ""; name: "picture"; size: 22; anchors.centerIn: parent }
            }
        }
    ]
}
