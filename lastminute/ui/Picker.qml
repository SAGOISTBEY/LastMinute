import QtQuick

// A button that opens a list; `menu` is the Menu.qml of the window
Chip {
    id: picker
    property var choices: []
    property string value
    property var menu
    signal chosen(string value)
    readonly property var current: choices.find(c => c.value === value)
    implicitWidth: 260
    label: (current ? current.label : value) + "  ▾"
    onClicked: menu.show(picker)
}
