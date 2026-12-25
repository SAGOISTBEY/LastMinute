import QtQuick

// A hotkey that can be changed: click, then press the new keys
Card {
    id: card
    property string action
    property string keys
    property bool typing: false
    readonly property var caps: keys.replace(/\+\+$/, "+Plus").split("+").filter(k => k !== "")
    function begin() { typing = true; backend.typeKeys(true); field.forceActiveFocus() }
    function end() { if (typing) { typing = false; backend.typeKeys(false) } }

    Item {                          // takes the key presses
        id: field
        width: 0; height: 34
        onActiveFocusChanged: if (!activeFocus) card.end()
        Keys.onPressed: event => {
            if (!card.typing) return
            event.accepted = true
            if (event.key === Qt.Key_Escape && event.modifiers === Qt.NoModifier) return card.end()
            if (backend.setKeys(card.action, event.key, event.modifiers)) card.end()
        }
        Keys.onShortcutOverride: event => event.accepted = card.typing
    }
    Text {
        visible: card.typing
        height: 34; verticalAlignment: Text.AlignVCenter
        text: backend.keyError || T.key_press; color: backend.keyError ? "#ff8a4d" : "#f4f4f5"; font.pixelSize: 13
    }
    Text {
        visible: !card.typing && card.caps.length === 0
        height: 34; verticalAlignment: Text.AlignVCenter
        text: T.key_none; color: "#94949e"; font.pixelSize: 14
    }
    Repeater {
        model: card.typing ? [] : card.caps
        Rectangle {
            required property string modelData
            implicitWidth: Math.max(38, cap.implicitWidth + 22); implicitHeight: 34; radius: 8
            color: "#f4f4f5"; border.width: 1; border.color: "#b4b4bd"
            Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 1 } height: 4; radius: 4; color: "#c4c4cc" }
            Text { id: cap; anchors.centerIn: parent; anchors.verticalCenterOffset: -1; text: parent.modelData; color: "#1b1b20"; font.pixelSize: 14; font.bold: true }
        }
    }
    Chip { visible: backend.keysEditable && !card.typing; label: T.change; onClicked: card.begin() }
    Chip { visible: backend.keysEditable && !card.typing && card.caps.length > 0; icon: "close"; implicitWidth: 38; onClicked: backend.clearKeys(card.action) }
    Chip { visible: card.typing; icon: "close"; implicitWidth: 38; onClicked: card.end() }
}
