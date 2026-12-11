import QtQuick
import QtQuick.Controls
ComboBox {
    id: select; implicitHeight: 38; implicitWidth: 140
    contentItem: Text { text: select.displayText; color: "#e5f1ec"; font.pixelSize: 12; leftPadding: 10; rightPadding: 25; verticalAlignment: Text.AlignVCenter }
    background: Rectangle { color: "#142321"; border.color: "#3c554c"; radius: 6 }
    indicator: Canvas { width: 12; height: 8; x: select.width-22; y: (select.height-height)/2; onPaint: {var c=getContext("2d");c.strokeStyle="#e5f1ec";c.lineWidth=1.5;c.beginPath();c.moveTo(1,1);c.lineTo(6,6);c.lineTo(11,1);c.stroke()} }
    delegate: ItemDelegate { required property int index; width: select.width
        objectName: select.objectName + "Option" + index
        contentItem: Text { text: String(select.model[index]); color: "#e5f1ec"; font.pixelSize: 12 }
        background: Rectangle { color: parent.highlighted ? "#285c50" : "#142321" }
    }
    popup: Popup { y: select.height+3; width: select.width; padding: 4; implicitHeight: Math.min(contentItem.implicitHeight+8,300)
        contentItem: ListView { clip: true; implicitHeight: contentHeight; model: select.popup.visible ? select.delegateModel : null; currentIndex: select.highlightedIndex; ScrollBar.vertical: NandiScrollBar {} }
        background: Rectangle { color: "#142321"; radius: 6; border.color: "#3c554c" }
    }
}
