import QtQuick

// Ring, state and what a press on save would give
Row {
    id: status
    property bool big: false
    spacing: big ? 18 : 12
    Ring { size: status.big ? 76 : 42; anchors.verticalCenter: parent.verticalCenter }
    Column {
        spacing: status.big ? 4 : 2
        anchors.verticalCenter: parent.verticalCenter
        Text { text: backend.isSaving ? T.saving : T[backend.status]; color: "#f4f4f5"; font.pixelSize: status.big ? 22 : 15; font.bold: true }
        Text {
            text: backend.ready
            color: backend.slow ? "#f5b13d" : status.big && backend.picture ? "#f4f4f5" : "#b4b4bd"; font.pixelSize: status.big ? 14 : 12
        }
    }
}
