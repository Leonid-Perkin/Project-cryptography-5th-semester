"""Переиспользуемые карточки, поток данных и панель шагов."""
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QFontDatabase, QPainter, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)


def mono_font():
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    if QApplication.font().pointSize() > 0:
        font.setPointSize(QApplication.font().pointSize())
    return font


def label(text="", name="", *, mono=False, role=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    widget.setObjectName(name)
    widget.setProperty("role", role)
    if mono:
        widget.setFont(mono_font())
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def button(text, callback=None, *, primary=False):
    widget = QPushButton(text)
    widget.setProperty("primary", primary)
    if callback:
        widget.clicked.connect(callback)
    return widget


def row(layout, *items):
    line = QHBoxLayout()
    line.setSpacing(8)
    for item in items:
        line.addWidget(item)
    line.addStretch()
    layout.addLayout(line)
    return line


def card(title, caption="", *, active=False, tone="", mono=False, detail=""):
    frame = QFrame()
    frame.setObjectName("node" if active else "card")
    frame.setProperty("active", active)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(12, 8, 12, 8)
    layout.setSpacing(4)
    layout.addWidget(label(title, "eyebrow", role=tone))
    if caption:
        layout.addWidget(label(caption, mono=mono, role=tone))
    if detail:
        layout.addWidget(label(detail, "muted"))
    return frame


def hex_line(data: bytes, chunk=8):
    return " ".join(data[i:i + chunk].hex(" ") for i in range(0, len(data), chunk)) or "∅"


def text_box(text=""):
    box = QPlainTextEdit(text)
    box.setReadOnly(True)
    box.setFont(mono_font())
    box.setMinimumHeight(96)
    return box


def delete_children(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            delete_children(item.layout())


class Arrow(QWidget):
    """Стрелка потока; движущаяся точка обозначает передачу открытых данных."""

    def __init__(self, *, direction="right", animate=False):
        super().__init__()
        self.direction = direction
        self.progress = None
        self.setMinimumSize(18, 19)
        if direction == "down":
            self.setFixedHeight(21)
        else:
            self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        if animate:
            self.animation = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=600)
            self.animation.valueChanged.connect(self.move)
            self.animation.start()

    def move(self, progress):
        self.progress = progress
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = self.palette().color(QPalette.ColorRole.Highlight)
        painter.setPen(QPen(accent, 2))
        x, y = self.width() / 2, self.height() / 2
        horizontal = self.direction != "down"
        if horizontal:
            start, end = QPointF(2, y), QPointF(self.width() - 3, y)
            if self.direction == "left":
                start, end = end, start
            sign = 1 if self.direction == "right" else -1
            tails = [end + QPointF(-sign * 5, -4), end + QPointF(-sign * 5, 4)]
        else:
            start, end = QPointF(x, 2), QPointF(x, self.height() - 3)
            tails = [end + QPointF(-4, -5), end + QPointF(4, -5)]
        painter.drawLine(start, end)
        painter.drawPolyline(QPolygonF([tails[0], end, tails[1]]))
        if self.progress is not None:
            painter.setBrush(accent)
            painter.drawEllipse(start + (end - start) * self.progress, 4, 4)


def flow(layout, *nodes):
    line = QHBoxLayout()
    line.setSpacing(4)
    for index, node in enumerate(nodes):
        if index:
            arrow = Arrow()
            arrow.setFixedSize(20, 19)
            line.addWidget(arrow, alignment=Qt.AlignmentFlag.AlignVCenter)
        line.addWidget(node, 1)
    layout.addLayout(line)


class Steps(QWidget):
    changed = Signal(int)

    def __init__(self, names=(), *, speed=1200, compact=False, pause_at_end=True):
        super().__init__()
        self.pause_at_end = pause_at_end
        self.previous = button("← Назад", lambda: self.go(-1))
        self.next = button("Далее →", lambda: self.go(1), primary=True)
        self.play = button("▶ Пуск", self.toggle)
        self.reset = button("Сброс", self.rewind)
        self.choice = QComboBox()
        self.choice.setMinimumContentsLength(12)
        self.choice.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.counter = label("", "eyebrow")
        self.timer = QTimer(self, interval=speed)
        self.timer.timeout.connect(self.tick)
        self.speed = QComboBox()
        self.speed.addItems(["Медленно", "Обычно", "Быстро"])
        self.speed.setCurrentIndex(1)
        self.speed.currentIndexChanged.connect(lambda index: self.timer.setInterval(
            (2 * speed, speed, max(180, speed // 2))[index]
        ))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        top = row(layout, self.counter, self.choice)
        top.setStretch(1, 1)
        layout.addWidget(self.progress)
        if compact:
            row(layout, self.previous, self.next, self.play)
        else:
            row(layout, self.previous, self.next, self.play, self.reset, self.speed)
        self.choice.currentIndexChanged.connect(self.refresh)
        self.set_names(names)

    @property
    def index(self):
        return self.choice.currentIndex()

    def set_names(self, names):
        self.pause()
        self.choice.blockSignals(True)
        self.choice.clear()
        self.choice.addItems(list(names))
        self.choice.blockSignals(False)
        self.refresh(self.index)

    def select(self, position):
        if 0 <= position < self.choice.count():
            self.choice.setCurrentIndex(position)

    def go(self, delta):
        self.select(self.index + delta)

    def tick(self):
        if self.index >= self.choice.count() - 1:
            self.pause()
        else:
            self.go(1)

    def rewind(self):
        self.pause()
        self.select(0)

    def toggle(self):
        if self.timer.isActive():
            self.pause()
        elif self.choice.count() > 1:
            if self.pause_at_end and self.index == self.choice.count() - 1:
                self.select(0)
            self.timer.start()
            self.play.setText("‖ Пауза")

    def pause(self):
        self.timer.stop()
        self.play.setText("▶ Пуск")

    def refresh(self, position):
        total = self.choice.count()
        self.counter.setText(f"{position + 1:02} / {total:02}")
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(position + 1)
        self.previous.setEnabled(position > 0)
        self.next.setEnabled(0 <= position < total - 1)
        self.play.setEnabled(total > 1)
        if self.pause_at_end and position == total - 1:
            self.pause()
        if position >= 0:
            self.changed.emit(position)

    def hideEvent(self, event):
        self.pause()
        super().hideEvent(event)


class BitGrid(QWidget):
    """Масштабируемая сетка 8×8. Нажатие передаёт позицию MSB0."""
    picked = Signal(int)

    def __init__(self, cells, *, selected=None, frequencies=False, editable=False):
        super().__init__()
        self.cells = cells
        self.selected = selected
        self.frequencies = frequencies
        self.editable = editable
        self.setMinimumHeight(116)
        self.setToolTip("Строка — байт (0–7), столбец — бит в байте от старшего к младшему.")

    def area(self):
        return QRectF(25, 16, self.width() - 27, self.height() - 18)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = self.area()
        cw, ch = bounds.width() / 8, bounds.height() / 8
        accent = self.palette().color(QPalette.ColorRole.Highlight)
        text = self.palette().color(QPalette.ColorRole.Text)
        font = painter.font()
        font.setPixelSize(max(8, min(13, int(ch) - 1)))
        painter.setFont(font)
        for offset in range(8):
            painter.setPen(text)
            painter.drawText(QRectF(0, bounds.y() + offset * ch, 23, ch), Qt.AlignmentFlag.AlignCenter,
                             f"{offset}")
            painter.drawText(QRectF(bounds.x() + offset * cw, 0, cw, 15), Qt.AlignmentFlag.AlignCenter,
                             f"{offset}")
        for index, value in enumerate(self.cells):
            y, x = divmod(index, 8)
            rect = QRectF(bounds.x() + x * cw, bounds.y() + y * ch, cw - 2, ch - 1)
            color = accent.lighter(100)
            color.setAlphaF(0.10 + 0.68 * float(value))
            painter.setBrush(color)
            painter.setPen(QPen(accent, 2) if index == self.selected else Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 3, 3)
            painter.setPen(text)
            mark = str(value) if self.editable else ("×" if value else "·")
            if self.frequencies and cw >= 22:
                mark = f"{value:.0%}"
            if self.frequencies and cw < 22:
                mark = ""
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, mark)

    def mousePressEvent(self, event):
        bounds = self.area()
        if self.editable and bounds.contains(event.position()):
            local = event.position() - bounds.topLeft()
            self.picked.emit(min(7, int(local.y() * 8 / bounds.height())) * 8
                             + min(7, int(local.x() * 8 / bounds.width())))
