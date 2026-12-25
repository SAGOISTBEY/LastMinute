import QtQuick

// The keys of the bar and what they do
Row {
    id: hints
    property int size: 11
    spacing: 18
    Repeater {
        model: [["←  →", T.length], ["↑  ↓", T.resolution], ["Enter", T.save], ["Esc", T.close]]
        Row {
            id: hint
            required property var modelData
            spacing: 7
            Rectangle {
                width: cap.implicitWidth + 12; height: cap.implicitHeight + 4; radius: 5
                color: "#2f2f36"; border.width: 1; border.color: "#4a4a54"
                Text { id: cap; anchors.centerIn: parent; text: hint.modelData[0]; color: "#e4e4e8"; font.pixelSize: hints.size; font.bold: true }
            }
            Text { anchors.verticalCenter: parent.verticalCenter; text: hint.modelData[1]; color: "#a4a4ae"; font.pixelSize: hints.size }
        }
    }
}
