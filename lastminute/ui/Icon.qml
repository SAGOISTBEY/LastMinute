import QtQuick

Image {
    property string name
    property int size: 20
    source: name ? "icons/" + name + ".png" : ""
    width: size; height: size
    sourceSize: Qt.size(96, 96)
    smooth: true; mipmap: true
}
