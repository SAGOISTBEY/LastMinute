import QtQuick

// How much of the running buffer goes into the clip
Row {
    spacing: 6
    Repeater {
        model: backend.lengths
        Chip {
            required property var modelData
            label: modelData.label
            selected: backend.seconds === modelData.value
            onClicked: backend.set("seconds", modelData.value)
        }
    }
}
