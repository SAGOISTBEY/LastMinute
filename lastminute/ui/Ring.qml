import QtQuick

// How full the buffer is, with a pulsing dot while recording
Item {
    id: ring
    property real size: 76
    readonly property bool recording: backend.status === "recording"
    readonly property real part: backend.seconds > 0 ? Math.min(1, backend.buffered / backend.seconds) : 0
    readonly property color accent: recording ? backend.look.accentHover : backend.status === "waiting" ? "#e0a020" : "#66666c"
    readonly property color track: backend.look.chipLine
    property real shown: part
    Behavior on shown { NumberAnimation { duration: 400 } }
    onShownChanged: canvas.requestPaint()
    onAccentChanged: canvas.requestPaint()
    onTrackChanged: canvas.requestPaint()
    implicitWidth: size; implicitHeight: size

    Canvas {
        id: canvas
        anchors.fill: parent
        onPaint: {
            const c = getContext("2d"), m = width / 2, w = Math.max(4, width * 0.085), r = m - w / 2 - 1
            c.reset()
            c.lineWidth = w; c.lineCap = "round"
            c.strokeStyle = ring.track
            c.beginPath(); c.arc(m, m, r, 0, 2 * Math.PI); c.stroke()
            if (ring.shown <= 0.005) return
            const g = c.createLinearGradient(0, 0, width, height)
            g.addColorStop(0, backend.look.accent2Hover); g.addColorStop(1, ring.accent)
            c.strokeStyle = ring.recording ? g : ring.accent
            c.beginPath(); c.arc(m, m, r, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * Math.min(0.9999, ring.shown)); c.stroke()
        }
    }
    Rectangle {
        anchors.centerIn: parent
        width: ring.size * 0.3; height: width; radius: width / 2; color: ring.accent
        SequentialAnimation on opacity {
            running: ring.recording && ring.Window.window !== null && ring.Window.window.visible
            loops: Animation.Infinite
            alwaysRunToEnd: true
            NumberAnimation { to: 0.35; duration: 900; easing.type: Easing.InOutSine }
            NumberAnimation { to: 1; duration: 900; easing.type: Easing.InOutSine }
        }
    }
}
