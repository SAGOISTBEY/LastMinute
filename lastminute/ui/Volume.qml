import QtQuick

// A slider in percent, 0 to 200; snaps to 100 if that is in the middle. Drag, click, mouse wheel or arrow keys.
Item {
    id: slider
    property int value: 100
    property int from: 0
    property int to: 200
    readonly property bool middle: from === 0 && to === 200
    signal moved(int value, bool done)
    implicitWidth: 180; implicitHeight: 34
    opacity: enabled ? 1 : 0.35
    activeFocusOnTab: true
    function step(d) { moved(Math.max(from, Math.min(to, value + d)), true) }
    Keys.onLeftPressed: step(-5)
    Keys.onRightPressed: step(5)

    Rectangle {
        id: track
        anchors { left: parent.left; right: label.left; leftMargin: 8; rightMargin: 14; verticalCenter: parent.verticalCenter }
        height: 4; radius: 2; color: backend.look.chipHover
        Rectangle { width: knob.x + knob.width / 2; height: 4; radius: 2; color: backend.look.accent }
        Rectangle { visible: slider.middle; x: parent.width / 2 - 1; y: -4; width: 2; height: 12; color: "#66666c" }   // 100 %
        Rectangle {
            id: knob
            x: (slider.value - slider.from) / (slider.to - slider.from) * track.width - width / 2; anchors.verticalCenter: parent.verticalCenter
            width: 16; height: 16; radius: 8; color: "#f4f4f5"
            border.width: slider.activeFocus ? 2 : 0; border.color: backend.look.accent
        }
    }
    Text {
        id: label
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        width: 42; horizontalAlignment: Text.AlignRight
        text: slider.value + " %"; color: "#f4f4f5"; font.pixelSize: 13
    }
    MouseArea {
        anchors.fill: parent
        function at(x, done) {
            let v = Math.round(slider.from + (x - track.x) / track.width * (slider.to - slider.from))
            if (slider.middle && Math.abs(v - 100) < 5) v = 100
            slider.moved(Math.max(slider.from, Math.min(slider.to, v)), done)
        }
        onPressed: mouse => { slider.forceActiveFocus(); at(mouse.x, false) }
        onPositionChanged: mouse => at(mouse.x, false)
        onReleased: mouse => at(mouse.x, true)
        onWheel: wheel => slider.step(wheel.angleDelta.y > 0 ? 5 : -5)
    }
}
