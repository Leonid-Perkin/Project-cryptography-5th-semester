"""Общие графические элементы схем CryptoLab на QGraphicsScene."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPainterPath, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QGraphicsItem, QGraphicsScene, QGraphicsView, QSizePolicy

SEMANTIC = {
    "dark": {"open": "#60A5FA", "secret": "#A78BFA", "calc": "#FBBF24",
             "ok": "#34D399", "error": "#F87171", "idle": "#94A3B8"},
    "light": {"open": "#1759AB", "secret": "#6243A8", "calc": "#825100",
              "ok": "#006E54", "error": "#A62640", "idle": "#4C607B"},
}


def semantic(name):
    palette = QApplicationPalette()
    scheme = "light" if palette.color(QPalette.ColorRole.Base).lightness() > 128 else "dark"
    return QColor(SEMANTIC[scheme].get(name, SEMANTIC[scheme]["open"]))


class DiagramView(QGraphicsView):
    """Сцена всегда вписана в окно, без полос прокрутки и рекурсивного resize."""

    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setBackgroundBrush(Qt.BrushStyle.NoBrush)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(300)
        self._fitting = False

    def fit(self):
        if self._fitting or self.scene() is None:
            return
        self._fitting = True
        try:
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
        finally:
            self._fitting = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def showEvent(self, event):
        super().showEvent(event)
        self.fit()


class NodeItem(QGraphicsItem):
    """Узел операции с заголовком, формулой и фактическим значением."""

    def __init__(self, rect, title, formula="", value="", *, tone="open", step=0, callback=None,
                 detail="", compact=False):
        super().__init__()
        self.rect = QRectF(*rect) if isinstance(rect, (tuple, list)) else QRectF(rect)
        self.title, self.formula, self.value = title, formula, value
        self.tone, self.step, self.callback, self.detail = tone, step, callback, detail
        self.compact = compact
        self.active = False
        self.done = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(detail or formula or title)
        self.setAcceptHoverEvents(True)

    def boundingRect(self):
        return self.rect.adjusted(-2, -2, 2, 2)

    def set_state(self, *, active=False, done=False, value=None):
        self.active, self.done = active, done
        if value is not None:
            self.value = value
        self.update()

    def paint(self, painter, option, widget=None):
        palette = QApplicationPalette()
        fill = QColor(palette.color(QPalette.ColorRole.Base))
        border = semantic(self.tone if (self.active or self.done) else "idle")
        border.setAlphaF(1.0 if self.active else (0.7 if self.done else 0.42))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect, 10, 10)
        painter.fillPath(path, fill)
        pen = QPen(border, 2.2 if self.active else 1.1)
        if not self.done and not self.active:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawPath(path)

        text = palette.color(QPalette.ColorRole.WindowText)
        muted = palette.color(QPalette.ColorRole.Mid)
        inner = self.rect.adjusted(8, 5, -8, -5)
        title_font = QFont(painter.font())
        title_font.setPointSizeF(max(7.5, title_font.pointSizeF() * (0.88 if self.compact else 0.96)))
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(border if (self.active or self.done) else muted)
        painter.drawText(QRectF(inner.left(), inner.top(), inner.width(), 16),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.title)

        value_top = inner.top() + (17 if not self.compact else 14)
        if self.formula and not self.compact:
            formula_font = QFont(painter.font())
            formula_font.setPointSizeF(max(6.8, formula_font.pointSizeF() * 0.72))
            painter.setFont(formula_font)
            painter.setPen(muted)
            painter.drawText(QRectF(inner.left(), value_top, inner.width(), 13),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.formula)
            value_top += 14

        value_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        value_font.setPointSizeF(max(7.2, painter.font().pointSizeF() * 0.86))
        value_font.setBold(self.active)
        painter.setFont(value_font)
        painter.setPen(text)
        shown = self.value or ("ожидает" if not self.done else "—")
        painter.drawText(QRectF(inner.left(), value_top, inner.width(), inner.bottom() - value_top),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, shown)

    def mousePressEvent(self, event):
        if self.callback:
            self.callback(self.step, self)
        event.accept()


def QApplicationPalette():
    from PySide6.QtWidgets import QApplication
    return QApplication.palette()


class EdgeItem(QGraphicsItem):
    """Ломаная стрелка с подписью и подсветкой активного потока."""

    def __init__(self, points, *, label="", tone="open", dashed=False, arrow=True, width=1.8):
        super().__init__()
        self.points = [QPointF(*point) for point in points]
        self.label, self.tone, self.dashed, self.arrow = label, tone, dashed, arrow
        self.width = width
        self.active = False
        path = QPainterPath(self.points[0])
        for point in self.points[1:]:
            path.lineTo(point)
        self.path = path
        self._bounds = path.boundingRect().adjusted(-24, -18, 24, 18)

    def boundingRect(self):
        return self._bounds

    def set_active(self, active):
        self.active = active
        self.update()

    def paint(self, painter, option, widget=None):
        palette = QApplicationPalette()
        color = semantic(self.tone if self.active else "idle")
        if not self.active:
            color = QColor(palette.color(QPalette.ColorRole.Mid))
        color.setAlphaF(1.0 if self.active else 0.62)
        pen = QPen(color, self.width + (0.9 if self.active else 0))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        if self.dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self.path)
        if len(self.points) > 1 and self.arrow:
            end = self.points[-1]
            segment_start = self.points[-2]
            direction = end - segment_start
            length = max(1.0, (direction.x() ** 2 + direction.y() ** 2) ** 0.5)
            unit = direction / length
            normal = QPointF(-unit.y(), unit.x())
            tip = end - unit * 2
            wings = [tip - unit * 9 + normal * 4.5, tip - unit * 9 - normal * 4.5]
            painter.setBrush(color)
            painter.drawPolygon(QPolygonF([tip, *wings]))
        if self.label:
            midpoint = self.points[len(self.points) // 2]
            font = QFont(painter.font())
            font.setPointSizeF(max(6.8, font.pointSizeF() * 0.72))
            painter.setFont(font)
            metrics = painter.fontMetrics()
            width = metrics.horizontalAdvance(self.label) + 8
            box = QRectF(midpoint.x() - width / 2, midpoint.y() - 9, width, 16)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(palette.color(QPalette.ColorRole.Base)))
            painter.drawRoundedRect(box, 3, 3)
            painter.setPen(color)
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.label)


def scene_for(width, height):
    scene = QGraphicsScene(0, 0, width, height)
    return scene


def add_node(scene, *args, **kwargs):
    node = NodeItem(*args, **kwargs)
    scene.addItem(node)
    return node


def add_edge(scene, points, **kwargs):
    edge = EdgeItem(points, **kwargs)
    scene.addItem(edge)
    return edge
