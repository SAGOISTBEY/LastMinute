import QtQuick

// The bar with the categories; the coloured background slides to the open one
Rectangle {
    id: tabs
    property var names: []          // [{icon, label}]
    property int current: 0
    readonly property real step: (width - 8) / Math.max(1, names.length)
    implicitHeight: 48; radius: 14
    color: backend.look.card; border.width: 1; border.color: backend.look.line
    Rectangle {
        x: 4 + tabs.current * tabs.step; y: 4; width: tabs.step; height: parent.height - 8; radius: 11
        Behavior on x { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: backend.look.accent }
            GradientStop { position: 1; color: backend.look.accent2 }
        }
    }
    Repeater {
        model: tabs.names
        Item {
            id: tab
            required property var modelData
            required property int index
            readonly property bool open: tabs.current === index
            x: 4 + index * tabs.step; y: 4; width: tabs.step; height: tabs.height - 8
            activeFocusOnTab: true
            Keys.onSpacePressed: tabs.current = index
            Keys.onLeftPressed: tabs.current = Math.max(0, tabs.current - 1)
            Keys.onRightPressed: tabs.current = Math.min(tabs.names.length - 1, tabs.current + 1)
            Rectangle { anchors.fill: parent; radius: 11; color: "transparent"; border.width: tab.activeFocus ? 2 : 0; border.color: "#ffffff" }
            Row {
                anchors.centerIn: parent
                spacing: 8
                opacity: tab.open || area.containsMouse ? 1 : 0.6
                Behavior on opacity { NumberAnimation { duration: 120 } }
                Icon { name: tab.modelData.icon; size: 19; anchors.verticalCenter: parent.verticalCenter }
                Text { text: tab.modelData.label; color: "#f4f4f5"; font.pixelSize: 14; font.bold: tab.open; anchors.verticalCenter: parent.verticalCenter }
            }
            MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; onClicked: tabs.current = tab.index }
        }
    }
}
