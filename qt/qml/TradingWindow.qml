import QtQuick
import QtQuick.Controls
Window {
    width: 1180; height: 850; minimumWidth: 860; minimumHeight: 650
    visible: true; title: "Nandi · Kuberas Lotus Trading"; color: "#101a1c"
    TradingView { anchors.fill: parent; controller: tradingBridge }
}
