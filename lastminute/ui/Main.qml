import QtQuick
import QtQuick.Layouts

Window {
    id: win
    property alias tab: tabs.current
    readonly property real lookY: 184 + look.y    // for tests/test_ui.py
    width: 860; height: Math.min(720, Screen.desktopAvailableHeight - 40); minimumWidth: 800; minimumHeight: 480
    visible: false
    color: backend.look.back
    title: "LastMinute"

    Image {                         // the user's own background
        id: picture
        anchors.fill: parent
        source: backend.picture
        fillMode: Image.PreserveAspectCrop
        asynchronous: true; cache: false
        Rectangle { anchors.fill: parent; visible: picture.status === Image.Ready; color: backend.look.back; opacity: backend.dim / 100 }
    }
    Rectangle {                     // glow behind the header
        visible: backend.picture === ""
        width: parent.width; height: 230
        gradient: Gradient {
            GradientStop { position: 0; color: backend.status === "recording" ? backend.look.glow : backend.look.glowIdle }
            GradientStop { position: 1; color: backend.look.back }
        }
    }

    ColumnLayout {
        anchors { fill: parent; margins: 24 }
        spacing: 18

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Status { big: true; Layout.fillWidth: true }
            Chip {
                implicitHeight: 46; radius: 14
                icon: backend.status === "stopped" ? "play" : "stop"
                label: backend.status === "stopped" ? T.start : T.stop
                onClicked: backend.toggleRecording()
            }
            Chip { implicitHeight: 46; radius: 14; icon: "save"; label: T.save; selected: true; enabled: backend.buffered > 0; onClicked: backend.save() }
        }
        Tabs {
            id: tabs
            Layout.fillWidth: true
            names: [{icon: "video", label: T.video}, {icon: "sound", label: T.sound}, {icon: "clips", label: T.cliptab},
                    {icon: "key", label: T.keys}, {icon: "settings", label: T.general}, {icon: "info", label: T.about}]
        }
        UpdateBanner { Layout.fillWidth: true }

        Item {
            Layout.fillWidth: true; Layout.fillHeight: true

            Page {
                open: tabs.current === 0
                Card { icon: "size"; title: T.resolution; info: T.resolution_info + (backend.clipSize ? " · " + backend.clipSize : ""); Resolutions {} }
                Card { icon: "clock"; title: T.length; info: T.length_info; Lengths {} }
                Card {
                    icon: "speed"; title: T.fps; info: T.restart
                    Repeater {
                        model: [30, 60, 120]
                        Chip { required property int modelData; label: modelData; selected: backend.fps === modelData; onClicked: backend.set("fps", modelData) }
                    }
                }
                Card { icon: "screen"; title: T.screen; info: T.restart; Chip { label: T.pick; onClicked: backend.pickScreen() } }
            }

            Page {
                open: tabs.current === 1
                Card {
                    icon: "sound"; title: T.speaker; info: T.speaker_info
                    below: [
                        Picker { menu: popup; choices: backend.speakers; value: backend.speaker; onChosen: v => backend.setDevice(0, v) },
                        Volume { Layout.fillWidth: true; enabled: backend.speaker !== "off"; value: backend.speakerVolume; onMoved: (v, done) => backend.setVolume(0, v, done) }
                    ]
                }
                Card {
                    icon: "mic"; title: T.mic; info: T.mic_info
                    below: [
                        Picker { menu: popup; choices: backend.microphones; value: backend.microphone; onChosen: v => backend.setDevice(1, v) },
                        Volume { Layout.fillWidth: true; enabled: backend.microphone !== "off"; value: backend.micVolume; onMoved: (v, done) => backend.setVolume(1, v, done) }
                    ]
                }
                Card {
                    icon: "denoise"; title: T.denoise; info: backend.canDenoise ? T.denoise_info : T.denoise_missing
                    Switch { enabled: backend.canDenoise && backend.microphone !== "off"; opacity: enabled ? 1 : 0.35; on: backend.canDenoise && backend.denoise; onToggled: backend.toggleDenoise() }
                }
                Text { text: T.sound_info; color: backend.picture ? "#c4c4cc" : "#77777e"; font.pixelSize: 12; Layout.leftMargin: 6; Layout.fillWidth: true; wrapMode: Text.Wrap }
            }

            Item {
                anchors.fill: parent
                visible: opacity > 0; opacity: tabs.current === 2 ? 1 : 0; enabled: tabs.current === 2
                Behavior on opacity { NumberAnimation { duration: 160 } }
                RowLayout {
                    id: head
                    width: parent.width
                    Text { text: T.clips; color: "#f4f4f5"; font.pixelSize: 16; font.bold: true; Layout.fillWidth: true }
                    Chip { icon: "folder"; label: T.openfolder; onClicked: backend.openFolder() }
                }
                ListView {
                    id: list
                    anchors { top: head.bottom; topMargin: 12; left: parent.left; right: parent.right; bottom: parent.bottom }
                    clip: true; spacing: 8; boundsBehavior: Flickable.StopAtBounds
                    model: backend.clips
                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        width: ListView.view.width; height: 58; radius: 14
                        color: area.containsMouse ? backend.look.cardHover : backend.look.card
                        border.width: 1; border.color: area.containsMouse ? backend.look.lineHover : backend.look.line
                        Rectangle {
                            id: thumb
                            x: 10; anchors.verticalCenter: parent.verticalCenter; width: 56; height: 38; radius: 9
                            gradient: Gradient {
                                orientation: Gradient.Horizontal
                                GradientStop { position: 0; color: backend.look.accent }
                                GradientStop { position: 1; color: backend.look.accent2 }
                            }
                            Icon { name: "play"; size: 20; anchors.centerIn: parent }
                        }
                        Column {
                            anchors { left: thumb.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
                            spacing: 2
                            Text { text: row.modelData.time; color: "#f4f4f5"; font.pixelSize: 15; font.bold: true }
                            Text { text: row.modelData.date; color: "#94949e"; font.pixelSize: 12 }
                        }
                        Text { anchors { right: parent.right; rightMargin: 18; verticalCenter: parent.verticalCenter } text: row.modelData.size; color: "#b4b4bd"; font.pixelSize: 13 }
                        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; onClicked: backend.openPath(row.modelData.path) }
                    }
                }
                Column {
                    visible: list.count === 0
                    anchors.centerIn: parent
                    spacing: 10
                    Icon { name: "clips"; size: 54; opacity: 0.3; anchors.horizontalCenter: parent.horizontalCenter }
                    Text { text: T.none; color: "#94949e"; font.pixelSize: 15; anchors.horizontalCenter: parent.horizontalCenter }
                }
            }

            Page {
                open: tabs.current === 3
                KeyCard { icon: "key"; title: T.open_bar; info: backend.barKey || backend.keysEditable ? T.bar_info : T.nokey; action: "toggle-bar"; keys: backend.barKey }
                KeyCard { icon: "save"; title: T.save_now; info: T.save_now_info; action: "save-clip"; keys: backend.saveKey }
                Card { icon: "size"; title: T.in_bar; info: T.in_bar_info; visible: backend.keysEditable; below: [KeyHints { size: 13 }] }
                Text { visible: !backend.keysEditable; text: T.key_elsewhere; color: "#94949e"; font.pixelSize: 12; Layout.leftMargin: 6; Layout.fillWidth: true; wrapMode: Text.Wrap }
            }

            Page {
                open: tabs.current === 4
                Card {
                    icon: "folder"; title: T.folder; info: backend.folder
                    Chip { label: T.change; onClicked: controller.chooseFolder(false) }
                    Chip { label: T.open; onClicked: backend.openFolder() }
                }
                Card {
                    icon: "globe"; title: T.language; info: T.language_info
                    Picker { menu: popup; implicitWidth: 200; choices: backend.languages; value: backend.language; onChosen: v => backend.setLanguage(v) }
                }
                Look { id: look }
                Card { icon: "video"; title: T.strict; info: T.strict_info; Switch { on: backend.strict; onToggled: backend.set("strict", !backend.strict) } }
                Card { icon: "power"; title: T.autostart; info: T.autostart_info; Switch { on: backend.autostart; onToggled: backend.setAutostart(!backend.autostart) } }
            }

            About { open: tabs.current === 5 }
        }
    }

    Menu { id: popup }
}
