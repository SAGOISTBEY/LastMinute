import QtQuick

// Only sizes the screen really has: enlarging would not add any detail.
Row {
    spacing: 6
    readonly property int source: backend.sourceHeight
    Repeater {
        model: backend.heights
        Chip {
            required property var modelData
            label: modelData.label
            enabled: parent.source === 0 || modelData.value <= parent.source
            selected: enabled && (backend.height === modelData.value
                      || (modelData.value === parent.source && (backend.height === 0 || backend.height > parent.source)))
            onClicked: backend.set("height", modelData.value)
        }
    }
}
