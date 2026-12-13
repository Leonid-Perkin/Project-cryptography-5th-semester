"""Интерактивная лаборатория распространения ошибок в синтетическом CBC."""
# ============================================================
# Зона ответственности № 2 — исследование распространения ошибок CBC.
# Связь зон 2 и 5: сценарии используют интеграционный вызов CBC,
# а GUI формирует и экспортирует результаты измерений.
# ============================================================
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPalette, QPen
from PySide6.QtWidgets import QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QSpinBox, QTabWidget, QVBoxLayout, QWidget

from research import cbc_errors as research
from .widgets import BitGrid, button, card, delete_children, hex_line, label, row, text_box


def bits(data):
    return tuple((byte >> offset) & 1 for byte in data for offset in range(7, -1, -1))


def mask(trial, block):
    start = block * 8
    return bytes(a ^ b for a, b in zip(trial.original[start:start+8], trial.changed[start:start+8]))


def prefix(scenario):
    return "C" if scenario == "P₂" else "P"


def frequencies(trials, block):
    return [sum(column) / len(trials) for column in zip(*(bits(mask(trial, block)) for trial in trials))]


class Bars(QWidget):
    def __init__(self, names, data):
        super().__init__()
        self.names, self.data = names, data
        self.setMinimumHeight(190)
        self.setToolTip("Диапазон от минимума до максимума. Пунктир отмечает 32 бита.")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = self.palette().color(QPalette.ColorRole.Highlight)
        text = self.palette().color(QPalette.ColorRole.Text)
        metrics = painter.fontMetrics()
        line = metrics.lineSpacing()
        left = max(metrics.horizontalAdvance("бит"), metrics.horizontalAdvance("64")) + 12
        top = 2 * line
        bottom = self.height() - 2 * line - 4
        width = self.width() - left - 6
        height = bottom - top
        painter.setPen(text)
        painter.drawText(4, metrics.ascent(), "бит")
        for value in (0, 32, 64):
            y = top + height * (1 - value / 64)
            if value != 64:
                guide = self.palette().color(QPalette.ColorRole.Mid)
                guide.setAlpha(125)
                painter.setPen(QPen(guide, 1, Qt.PenStyle.DashLine if value == 32 else Qt.PenStyle.SolidLine))
                painter.drawLine(left, int(y), self.width() - 3, int(y))
            painter.setPen(text)
            painter.drawText(2, int(y) + metrics.ascent() // 3, str(value))
        column = width / len(self.names)
        for i, (name, (mean, low, high)) in enumerate(zip(self.names, self.data)):
            x = left + (i + 0.5) * column
            y = top + height * (1 - mean / 64)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            painter.drawRoundedRect(QRectF(x - column * .26, y, column * .52,
                                           height * mean / 64), 3, 3)
            painter.setPen(text)
            if high != low:
                upper = top + height * (1 - high / 64)
                lower = top + height * (1 - low / 64)
                painter.drawLine(int(x), int(upper), int(x), int(lower))
                painter.drawLine(int(x)-4, int(upper), int(x)+4, int(upper))
                painter.drawLine(int(x)-4, int(lower), int(x)+4, int(lower))
            number = f"{mean:g}" if mean == int(mean) else f"{mean:.1f}"
            painter.drawText(QRectF(x-column/2, y-line, column, line), Qt.AlignmentFlag.AlignCenter, number)
            painter.drawText(QRectF(x-column/2, bottom + 3, column, 2 * line),
                             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                             name)


class Experiment(QWidget):
    # Зона 2 — управление одиночными опытами, серией, графиками и экспортом.
    def __init__(self, window, name="series"):
        super().__init__()
        self.window, self.name = window, name
        self.trial = None
        self.records = []
        self.series_records = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.case = QComboBox()
        self.case.addItems(research.SCENARIOS)
        self.bit = QSpinBox()
        self.bit.setRange(0, 63)
        self.number = QSpinBox()
        self.number.setRange(1, 30)
        self.seed = QSpinBox()
        self.seed.setRange(0, 2_147_483_647)
        self.seed.setValue(20261209)
        settings = QFormLayout()
        settings.addRow("Сценарий", self.case)
        small = QHBoxLayout()
        for name, widget in (("Бит", self.bit), ("Сообщение", self.number), ("Seed", self.seed)):
            small.addWidget(label(name))
            small.addWidget(widget)
        settings.addRow(small)
        layout.addLayout(settings)
        self.single = button("Одиночный опыт", self.run_single, primary=True)
        self.series_button = button("Серия: 120 опытов", self.run_series)
        self.export = button("Экспорт CSV", self.save)
        self.export.setEnabled(False)
        row(layout, self.single, self.series_button, self.export)
        self.status = label("Ожидает запуска.", "eyebrow")
        layout.addWidget(self.status)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        one = QWidget()
        single_layout = QVBoxLayout(one)
        self.block = QComboBox()
        row(single_layout, label("Блок результата"), self.block)
        self.single_body = QVBoxLayout()
        single_layout.addLayout(self.single_body)
        self.tabs.addTab(one, "Одиночный опыт")
        chart_widget = QWidget()
        self.single_chart = QVBoxLayout(chart_widget)
        self.tabs.addTab(chart_widget, "График опыта")
        series_widget = QWidget()
        series_layout = QVBoxLayout(series_widget)
        self.filter = QComboBox()
        self.filter.addItems(research.SCENARIOS)
        self.series_block = QComboBox()
        row(series_layout, label("Сценарий"), self.filter, label("Блок"), self.series_block)
        self.series_body = QVBoxLayout()
        series_layout.addLayout(self.series_body)
        self.tabs.addTab(series_widget, "Серия и частоты")
        self.control = text_box("Контроль ещё не проводился.")
        self.tabs.addTab(self.control, "Контроль")
        self.block.currentIndexChanged.connect(self.render_single)
        self.filter.currentIndexChanged.connect(self.series_blocks)
        self.series_block.currentIndexChanged.connect(self.render_series)

    def run_single(self, *, change_tab=True):
        self.trial = research.study(research.sample(self.seed.value(), self.number.value()), self.case.currentText(),
                                    self.bit.value(), self.number.value())
        self.records = [self.trial]
        self.export.setEnabled(True)
        self.status.setText(research.THEORY[self.trial.scenario] + " Фактически: " +
                            ("свойство подтверждено." if self.trial.matches else "свойство не подтверждено."))
        position = max(0, self.block.currentIndex())
        self.block.blockSignals(True)
        self.block.clear()
        self.block.addItems(f"{prefix(self.trial.scenario)}{i+1}" for i in range(len(self.trial.distances)))
        self.block.setCurrentIndex(min(position, self.block.count() - 1))
        self.block.blockSignals(False)
        self.render_single()
        if change_tab:
            self.tabs.setCurrentIndex(0)

    def select_bit(self, index):
        self.bit.setValue(index)
        self.run_single()

    def render_single(self, *_):
        trial, index = self.trial, self.block.currentIndex()
        if trial is None or index < 0:
            return
        delete_children(self.single_body)
        delete_children(self.single_chart)
        source_index = 8 if trial.scenario in ("P₂", "C₂") else 0
        original_bits = bits(trial.original_input[source_index:source_index+8])
        selected = BitGrid(original_bits, selected=trial.bit, editable=trial.bit is not None)
        selected.picked.connect(self.select_bit)
        old_block, new_block = (data[index*8:index*8+8] for data in (trial.original, trial.changed))
        compared = BitGrid(bits(mask(trial, index)))
        lines = QHBoxLayout()
        for title, grid, detail in (
                ("Входной блок", selected, f"Бит MSB0: {trial.bit}" if trial.bit is not None else "Без ошибки"),
                ("XOR-маска", compared, f"{trial.distances[index]} бит ({trial.distances[index]/64:.1%})")):
            panel = card(title, detail)
            panel.layout().addWidget(grid)
            lines.addWidget(panel, 1)
        self.single_body.addLayout(lines)
        self.single_body.addWidget(card("До → после → маска",
                                        "\n".join(hex_line(block) for block in (old_block, new_block, mask(trial, index))),
                                        mono=True))
        names = [f"{prefix(trial.scenario)}{i+1}" for i in range(len(trial.distances))]
        self.single_chart.addWidget(label(research.THEORY[trial.scenario], "muted"))
        self.single_chart.addWidget(Bars(names, [(v, v, v) for v in trial.distances]))
        detail = text_box("Входный HEX\n" + hex_line(trial.original_input) +
                          "\nИзменённый вход\n" + hex_line(trial.changed_input) +
                          "\nВходной блок BIN (до → после)\n" +
                          "\n".join(" ".join(f"{byte:08b}" for byte in data[source_index:source_index + 8])
                                    for data in (trial.original_input, trial.changed_input)))
        self.single_body.addWidget(detail)

    def run_series(self):
        seed = self.seed.value()
        self.window.work(self.name, self.series_button, self.status, lambda: research.series(seed),
                         self.show_series)

    def show_series(self, trials):
        self.records = self.series_records = trials
        self.export.setEnabled(True)
        self.series_blocks()
        controls = [trial for trial in trials if trial.scenario == "Контроль"]
        self.control.setPlainText(f"Контроль: {sum(case.matches for case in controls)}/{len(controls)}\n\n"
                                  + "\n".join(f"#{case.number:02d} · {hex_line(case.message)}"
                                              for case in controls))
        self.tabs.setCurrentIndex(2)
        return f"Свойства и контроль подтверждены: {sum(case.matches for case in trials)}/{len(trials)}."

    def series_blocks(self, *_):
        trials = [trial for trial in self.series_records if trial.scenario == self.filter.currentText()]
        if not trials:
            return
        self.series_block.blockSignals(True)
        self.series_block.clear()
        self.series_block.addItems(f"{prefix(trials[0].scenario)}{i+1}" for i in range(len(trials[0].distances)))
        self.series_block.blockSignals(False)
        self.render_series()

    def render_series(self, *_):
        case, index = self.filter.currentText(), self.series_block.currentIndex()
        trials = [trial for trial in self.series_records if trial.scenario == case]
        if not trials or index < 0:
            return
        delete_children(self.series_body)
        values = list(research.summary(self.series_records))
        selected = [value for value in values if value[0] == case]
        self.series_body.addWidget(label(f"Изменившиеся биты ({case})", "eyebrow"))
        self.series_body.addWidget(Bars([f"{prefix(case)}{i}" for _, i, *_ in selected],
                                        [tuple(value[2:]) for value in selected]))
        summary = "  ·  ".join(f"{prefix(case)}{block}: {low} / {mean:.1f} / {high}"
                              for _, block, mean, low, high in selected)
        self.series_body.addWidget(label("Мин. / среднее / макс.   " + summary, "muted"))
        heat = card(f"Частота изменения в {prefix(case)}{index+1}", "Доля из 30 сообщений по каждому биту")
        heat.layout().addWidget(BitGrid(frequencies(trials, index), frequencies=True))
        self.series_body.addWidget(heat)
        self.series_body.addWidget(label(f"Сценарии для блока {index+1}", "eyebrow"))
        metrics = [(scenario, *rest) for scenario, block, *rest in values
                   if block == index + 1 and scenario != "Контроль"]
        self.series_body.addWidget(Bars([f"{scenario} → {prefix(scenario)}{index+1}" for scenario, *_ in metrics],
                                        [tuple(metric[1:]) for metric in metrics]))

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт опытов", "trials.csv", "CSV (*.csv)")
        if path:
            try:
                research.save_csv(self.records, Path(path))
            except OSError as error:
                self.status.setText(f"Ошибка записи: {error}")
            else:
                self.status.setText(f"Экспортировано опытов: {len(self.records)}.")
