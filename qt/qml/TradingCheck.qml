import QtQuick
import QtQuick.Controls
CheckBox {
    id: control; implicitHeight: 32
    indicator: Rectangle { width: 18; height: 18; y: (control.height-height)/2; radius: 4; color: control.checked ? "#347c68" : "#142321"; border.color: "#526d63"
        Canvas { anchors.fill: parent; visible: control.checked; onVisibleChanged: requestPaint(); onPaint: {var ctx=getContext("2d");ctx.clearRect(0,0,width,height);ctx.strokeStyle="#e5f1ec";ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(4,9);ctx.lineTo(7,12);ctx.lineTo(14,5);ctx.stroke()} }
    }
    contentItem: Text { text: control.text; color: control.enabled ? "#e5f1ec" : "#697f78"; font.pixelSize: 12; leftPadding: 25; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
}
