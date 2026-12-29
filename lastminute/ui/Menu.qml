import QtQuick

// The open list of a Picker, on top of the whole window
MouseArea {
    id: menu
    property var picker: null
    function show(p) {
        picker = p
        const pos = p.mapToItem(menu, 0, p.height + 4)
        box.x = pos.x
        box.y = Math.max(8, Math.min(pos.y, height - box.height - 8))
        forceActiveFocus()
    }
    anchors.fill: parent
    visible: picker !== null
    z: 10
    onClicked: picker = null
    onWheel: wheel => wheel.accepted = true
    Keys.onEscapePressed: picker = null

    Rectangle {
        id: box
        width: menu.picker ? menu.picker.width : 0
        height: Math.min(list.contentHeight + 12, menu.height - 16)
        radius: 10; color: backend.look.list; border.color: backend.look.listLine; border.width: 1
        ListView {
            id: list
            anchors { fill: parent; margins: 6 }
            clip: true
            model: menu.picker ? menu.picker.choices : []
            delegate: Rectangle {
                id: row
                required property var modelData
                readonly property bool selected: menu.picker !== null && modelData.value === menu.picker.value
                width: ListView.view.width; height: 34; radius: 6
                color: selected ? backend.look.accent : area.containsMouse ? backend.look.chipHover : "transparent"
                Text {
                    anchors { fill: parent; leftMargin: 10; rightMargin: 10 }
                    verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                    text: row.modelData.label; color: "#f4f4f5"; font.pixelSize: 13; textFormat: Text.PlainText
                }
                MouseArea {
                    id: area
                    anchors.fill: parent; hoverEnabled: true
                    onClicked: { const p = menu.picker; const v = row.modelData.value; menu.picker = null; p.chosen(v) }
                }
            }
        }
    }
}
