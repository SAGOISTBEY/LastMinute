import QtQuick
import QtQuick.Layouts

// Only there while a newer version is waiting
Rectangle {
    visible: backend.newVersion !== ""
    implicitHeight: 50; radius: 14
    border.width: 1; border.color: backend.look.accent
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: backend.look.hero }
        GradientStop { position: 1; color: backend.look.hero2 }
    }
    RowLayout {
        anchors { fill: parent; leftMargin: 16; rightMargin: 8 }
        spacing: 8
        Icon { name: "save"; size: 20; Layout.preferredWidth: size; Layout.preferredHeight: size }
        Text {
            Layout.fillWidth: true; Layout.leftMargin: 6; elide: Text.ElideRight
            text: T.update_found.replace("%1", backend.newVersion); color: "#f4f4f5"; font.pixelSize: 14; font.bold: true
        }
        Chip { label: T.update_news; onClicked: backend.openNews() }
        Chip {
            visible: backend.updatable
            selected: true; enabled: backend.updateState !== "updating"
            label: enabled ? T.update_now : T.updating
            onClicked: backend.installUpdate()
        }
    }
}
