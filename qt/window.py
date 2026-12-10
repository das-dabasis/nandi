"""Qt Quick window bootstrap."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QRegion
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle

from .bridge import GenieBridge


class CompanionWindows(QObject):
    """Keep both views loaded while switching the visible desktop window."""

    def __init__(self, full: QQuickWindow, circle: QQuickWindow, app: QGuiApplication) -> None:
        super().__init__(app)
        self.full = full
        self.circle = circle
        self._switching = False
        self._placed = False
        self._circle_in_taskbar = False
        self.circle.setMask(QRegion(0, 0, circle.width(), circle.height(), QRegion.RegionType.Ellipse))
        full.circleRequested.connect(self.show_circle)
        full.visibilityChanged.connect(self._full_visibility_changed)
        circle.expandRequested.connect(self.show_full)
        circle.minimizeRequested.connect(self.minimize_circle)
        circle.quitRequested.connect(app.quit)
        self.show_circle()

    def _full_visibility_changed(self, visibility: QQuickWindow.Visibility) -> None:
        if self._switching:
            return
        if self._circle_in_taskbar and visibility in (
            QQuickWindow.Visibility.Windowed,
            QQuickWindow.Visibility.Maximized,
            QQuickWindow.Visibility.FullScreen,
        ):
            QTimer.singleShot(0, self.show_circle)
        elif visibility == QQuickWindow.Visibility.Minimized:
            self.show_circle()

    def minimize_circle(self) -> None:
        self._switching = True
        try:
            self.circle.hide()
            self._circle_in_taskbar = True
            self.full.showMinimized()
        finally:
            self._switching = False

    def show_circle(self) -> None:
        self._switching = True
        try:
            self._circle_in_taskbar = False
            if not self._placed:
                screen = self.circle.screen() or QGuiApplication.primaryScreen()
                if screen is not None:
                    area = screen.availableGeometry()
                    self.circle.setPosition(area.right() - self.circle.width() - 28,
                                            area.bottom() - self.circle.height() - 28)
                self._placed = True
            self.circle.show()
            self.full.hide()
        finally:
            self._switching = False

    def show_full(self) -> None:
        self._switching = True
        try:
            self.full.showMaximized()
            self.full.raise_()
            self.full.requestActivate()
            self.circle.hide()
        finally:
            self._switching = False


def run_qt_app(*, services: dict[str, Any]) -> int:
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication.instance() or QGuiApplication([])
    app.setApplicationName("Nandi")
    app.setOrganizationName("Nandi")
    bridge = GenieBridge(**services)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("bridge", bridge)
    qml_dir = Path(__file__).resolve().parent / "qml"
    engine.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))
    engine.load(QUrl.fromLocalFile(str(qml_dir / "Circle.qml")))
    if len(engine.rootObjects()) != 2:
        bridge.shutdown()
        raise RuntimeError(f"Nandi Qt interface failed to load: {qml_dir}")
    full, circle = engine.rootObjects()
    windows = CompanionWindows(full, circle, app)
    app.aboutToQuit.connect(bridge.shutdown)
    return app.exec()
