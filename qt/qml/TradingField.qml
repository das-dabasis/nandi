import QtQuick
import QtQuick.Controls
TextField {
    color: "#e5f1ec"; placeholderTextColor: "#89a39d"; selectByMouse: true
    background: Rectangle { implicitHeight: 38; radius: 6; color: "#142321"; border.color: parent.activeFocus ? "#79e2ca" : "#3c554c" }
}
