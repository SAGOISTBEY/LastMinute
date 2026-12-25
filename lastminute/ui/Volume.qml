import QtQuick

// 0 to 200 %, snaps to 100. Drag, click, mouse wheel or arrow keys.
Item {
    id: slider
    property int value: 100
    signal moved(int value, bool done)
    implicitWidth: 180; implicitHeight: 34
    opacity: enabled ? 1 : 0.35
    activeFocusOnTab: true
    function step(d) { moved(Math.max(0, Math.min(200, value + d)), true) }
    Keys.onLeftPressed: step(-5)
    Keys.onRightPressed: step(5)

    Rectangle {
        id: track
        anchors { left: parent.left; right: label.left; leftMargin: 8; rightMargin: 14; verticalCenter: parent.verticalCenter }
        height: 4; radius: 2; color: "#3a3a40"
        Rectangle { width: knob.x + knob.width / 2; height: 4; radius: 2; color: "#e5252f" }
        Rectangle { x: parent.width / 2 - 1; y: -4; width: 2; height: 12; color: "#66666c" }   // 100 %
        Rectangle {
            id: knob
            x: slider.value / 200 * track.width - width / 2; anchors.verticalCenter: parent.verticalCenter
            width: 16; height: 16; radius: 8; color: "#f4f4f5"
            border.width: slider.activeFocus ? 2 : 0; border.color: "#e5252f"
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
            let v = Math.round((x - track.x) / track.width * 200)
            if (Math.abs(v - 100) < 5) v = 100
            slider.moved(Math.max(0, Math.min(200, v)), done)
        }
        onPressed: mouse => { slider.forceActiveFocus(); at(mouse.x, false) }
        onPositionChanged: mouse => at(mouse.x, false)
        onReleased: mouse => at(mouse.x, true)
        onWheel: wheel => slider.step(wheel.angleDelta.y > 0 ? 5 : -5)
    }
}
