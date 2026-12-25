import QtQuick
import QtQuick.Layouts

// The content of one tab: fades in, scrolls when the window is small
Flickable {
    id: page
    property bool open: false
    default property alias cards: column.data
    anchors.fill: parent
    contentHeight: column.implicitHeight
    boundsBehavior: Flickable.StopAtBounds
    clip: true
    visible: opacity > 0
    opacity: open ? 1 : 0
    enabled: open
    Behavior on opacity { NumberAnimation { duration: 160 } }
    ColumnLayout { id: column; width: page.width; spacing: 12 }
}
