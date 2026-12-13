"""Общие графические элементы схем CryptoLab на QGraphicsScene."""
# ============================================================
# Общая часть GUI — графические узлы и масштабирование схем.
# Компоненты используются визуализаторами зон 1–4;
# модуль отвечает за представление, а не криптографические вычисления.
# ============================================================
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QFontDatabase, QFontMetricsF, QPainter, QPainterPath, QPalette, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QApplication, QFrame, QGraphicsItem, QGraphicsScene, QGraphicsView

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
    """Вписывает содержимое, сохраняя читаемый масштаб и доступ к краям сцены."""

    available_width_changed = Signal(int)

    def __init__(self, scene, parent=None, *, preferred_height=290):
        super().__init__(scene, parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundBrush(Qt.BrushStyle.NoBrush)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.manual_scale = None
        self.preferred_height = preferred_height
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        for title, action in (
            ("Вписать схему", lambda: self.zoom(None)),
            ("Масштаб 100%", lambda: self.zoom(1.0)),
            ("Увеличить", lambda: self.zoom(self.transform().m11() * 1.25)),
            ("Уменьшить", lambda: self.zoom(self.transform().m11() / 1.25)),
        ):
            item = QAction(title, self)
            item.triggered.connect(action)
            self.addAction(item)
        self.refit = QTimer(self, singleShot=True, interval=0)
        self.refit.timeout.connect(self.fit)

    def minimumSizeHint(self):
        return QSize(240, 150)

    def sizeHint(self):
        return QSize(740, self.preferred_height)

    def zoom(self, scale):
        self.manual_scale = None if scale is None else max(.8, min(3.0, scale))
        self.fit()

    def display(self, scene):
        bounds = scene.itemsBoundingRect().adjusted(-6, -6, 6, 6)
        scene.setSceneRect(bounds)
        self.setScene(scene)
        self.setSceneRect(bounds)
        self.fit()

    def fit(self):
        bounds = self.sceneRect()
        if bounds.isEmpty():
            return
        area = self.maximumViewportSize()
        fitted = min(area.width() / bounds.width(), area.height() / bounds.height())
        scale = self.manual_scale or max(.88, min(fitted, 1.8))
        if abs(scale - self.transform().m11()) > .001:
            self.setTransform(QTransform.fromScale(scale, scale))
            if self.manual_scale is None and fitted < scale:
                self.horizontalScrollBar().setValue(self.horizontalScrollBar().minimum())
                self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refit.start()
        if event.size().width() != event.oldSize().width():
            self.available_width_changed.emit(self.width())

    def showEvent(self, event):
        super().showEvent(event)
        self.refit.start()


def graph_fonts():
    title = QFont(QApplication.font())
    title.setBold(True)
    formula = QFont(QApplication.font())
    value = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    value.setPointSizeF(formula.pointSizeF())
    return title, formula, value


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
        self.fonts = graph_fonts()
        self.metrics = [QFontMetricsF(font) for font in self.fonts]
        self.lines = (title, "" if compact else formula, value or "—")
        # Резерв под значение сохраняет размеры при переходе между шагами.
        widths = [metric.horizontalAdvance(line) for metric, line in zip(self.metrics, self.lines)]
        height = sum(metric.lineSpacing() for metric, line in zip(self.metrics, self.lines) if line)
        self.rect.setWidth(max(self.rect.width(), max(widths) + 22))
        self.rect.setHeight(max(self.rect.height(), height + 12))
        self.setZValue(1)
        if callback:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(detail or formula or title)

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
        shown = self.value or "—"
        y = self.rect.top() + 6
        colors = (semantic(self.tone) if self.active or self.done else muted, muted, text)
        for line, font, metric, color in zip((*self.lines[:2], shown), self.fonts, self.metrics, colors):
            if line:
                painter.setFont(font)
                painter.setPen(color)
                painter.drawText(QPointF(self.rect.left() + 11, y + metric.ascent()), line)
                y += metric.lineSpacing()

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
        self._bounds = path.boundingRect().adjusted(-8, -8, 8, 8)
        self.font = graph_fonts()[1]
        if label:
            metrics = QFontMetricsF(self.font)
            midpoint = path.pointAtPercent(.5)
            width = metrics.horizontalAdvance(label) + 8
            height = metrics.height() + 4
            self.label_rect = QRectF(midpoint.x() - width / 2, midpoint.y() - height / 2, width, height)
            self._bounds = self._bounds.united(self.label_rect)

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
            painter.setFont(self.font)
            box = self.label_rect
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
