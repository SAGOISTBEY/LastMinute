import QtQuick

Rectangle {
    implicitWidth: row.implicitWidth + 44; implicitHeight: 112
    radius: 20; border.color: backend.look.frame; border.width: 1
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: backend.look.barGlow }
        GradientStop { position: 0.35; color: backend.look.bar }
        GradientStop { position: 1; color: backend.look.bar }
    }
    focus: true
    Keys.onEscapePressed: controller.navigate("close")
    Keys.onReturnPressed: controller.navigate("save")
    Keys.onEnterPressed: controller.navigate("save")
    Keys.onLeftPressed: controller.navigate("left")
    Keys.onRightPressed: controller.navigate("right")
    Keys.onUpPressed: controller.navigate("up")
    Keys.onDownPressed: controller.navigate("down")

    component Line: Rectangle { width: 1; height: 40; color: backend.look.chipLine; anchors.verticalCenter: parent.verticalCenter }

    Row {
        id: row
        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 16 }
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
    KeyHints { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 10 } }
}
