import QtQuick

Rectangle {
    implicitWidth: row.implicitWidth + 44; implicitHeight: 84
    radius: 20; border.color: "#5a2a30"; border.width: 1
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: "#f53a1219" }
        GradientStop { position: 0.35; color: "#f516161a" }
        GradientStop { position: 1; color: "#f516161a" }
    }
    focus: true
    Keys.onEscapePressed: controller.closeBar()
    Keys.onReturnPressed: saveButton.go()
    Keys.onEnterPressed: saveButton.go()

    component Line: Rectangle { width: 1; height: 40; color: "#36363d"; anchors.verticalCenter: parent.verticalCenter }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 16
        Status { anchors.verticalCenter: parent.verticalCenter; width: Math.max(230, implicitWidth) }
        Line {}
        Lengths { anchors.verticalCenter: parent.verticalCenter }
        Line {}
        Resolutions { anchors.verticalCenter: parent.verticalCenter }
        Line {}
        Row {
            spacing: 10; anchors.verticalCenter: parent.verticalCenter
            Column {
                spacing: 2; anchors.verticalCenter: parent.verticalCenter
                Text { text: T.folder; color: "#94949e"; font.pixelSize: 12 }
                Text { text: backend.folder; color: "#f4f4f5"; font.pixelSize: 13; width: Math.min(implicitWidth, 200); elide: Text.ElideMiddle }
            }
            Chip { icon: "folder"; implicitWidth: 40; anchors.verticalCenter: parent.verticalCenter; onClicked: controller.chooseFolder(true) }
        }
        Chip {
            id: saveButton
            function go() { if (enabled) { backend.save(); controller.closeBar() } }
            anchors.verticalCenter: parent.verticalCenter
            implicitHeight: 48; radius: 14; selected: true
            icon: "save"; label: T.save
            enabled: backend.buffered > 0
            onClicked: go()
        }
        Row {
            spacing: 6; anchors.verticalCenter: parent.verticalCenter
            Chip { icon: "settings"; implicitWidth: 40; onClicked: controller.showMain() }
            Chip { icon: "close"; implicitWidth: 40; onClicked: controller.closeBar() }
        }
    }
}
