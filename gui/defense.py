"""Пошаговое представление одного полного цикла для страниц и режима защиты."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QComboBox, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from . import lesson
from .checks import ChecksPanel
from .diagrams import CBC, Feistel, exchange_diagram, hkdf_diagram, padding_diagram
from .experiments import Experiment
from .widgets import Steps, button, card, delete_children, flow, hex_line, label, row

STAGES = (
    ("Исходное сообщение", "UTF-8 → байты; размер блока b = 8 байт."),
    ("Получение секрета", "RSA: c = zᵉ mod n. DH: Zₐ = Bᵃ mod p."),
    ("HKDF", "Extract → PRK; Expand → 32 байта ключа."),
    ("PKCS#7", "k = 8 − (длина mod 8); дописываются k байтов со значением k."),
    ("CBC-шифрование", "Cᵢ = Eₖ(Pᵢ ⊕ Cᵢ₋₁), C₀ = IV."),
    ("Раунд Магмы", "g(R, K) = ROL₁₁(S((R + K) mod 2³²))."),
    ("Запись контейнера", "Открытый JSON содержит параметры и шифртекст, секреты хранятся отдельно."),
    ("Чтение контейнера", "Прочитанный JSON проверяется до криптографических вычислений."),
    ("Восстановление секрета", "RSA: z = cᵈ mod n. DH: Zᵦ = Aᵇ mod p. Повторный HKDF."),
    ("CBC-расшифрование", "Pᵢ = Dₖ(Cᵢ) ⊕ Cᵢ₋₁."),
    ("Снятие дополнения", "Все k байтов хвоста должны быть равны k, где 1 ≤ k ≤ 8."),
    ("Сравнение файлов", "Сравниваем байты исходного и прочитанного восстановленного файла."),
)
SHORT = tuple(range(len(STAGES)))


def scroll(content):
    wrapper = QScrollArea()
    wrapper.setWidgetResizable(True)
    wrapper.setWidget(content)
    wrapper.viewport().setAutoFillBackground(False)
    content.setAutoFillBackground(False)
    return wrapper


class Cycle(QWidget):
    """Общий учебный проигрыватель. Секреты доступны только для учебного текста."""

    def __init__(self, window, indices=range(len(STAGES)), *, controls=True):
        super().__init__()
        self.window, self.sample = window, None
        self.indices = indices
        self.detailed = True
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.header = label("", "heading")
        layout.addWidget(self.header)
        canvas = QWidget()
        self.visual = QVBoxLayout(canvas)
        self.visual.setContentsMargins(0, 0, 8, 0)
        self.visual.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.canvas = scroll(canvas)
        self.canvas.setMinimumHeight(190)
        layout.addWidget(self.canvas, 1)
        self.formula = label("", "eyebrow")
        layout.addWidget(self.formula)
        self.steps = Steps((STAGES[i][0] for i in indices), speed=5200)
        self.steps.changed.connect(self.render)
        self.steps.layout().removeWidget(self.steps.progress)
        layout.insertWidget(1, self.steps.progress)
        layout.addWidget(self.steps)
        if not controls:
            for widget in (self.steps.previous, self.steps.next, self.steps.play,
                           self.steps.reset, self.steps.speed):
                widget.hide()

    def load(self, sample, indices=None):
        self.sample = sample
        if indices is not None:
            self.indices = indices
        self.steps.set_names(STAGES[i][0] for i in self.indices)

    def finish(self):
        self.steps.pause()
        self.steps.select(len(self.indices) - 1)

    def render(self, position):
        if self.sample is None:
            return
        sample = self.sample
        stage = self.indices[position]
        title, formula = STAGES[stage]
        self.header.setText(title)
        self.formula.setText(formula)
        self.canvas.verticalScrollBar().setValue(0)
        delete_children(self.visual)
        if stage == 0:
            self.visual.addWidget(card("Учебный текст", sample.data.decode(), detail=f"{len(sample.data)} байт UTF-8"))
            if self.detailed:
                self.visual.addWidget(card("Блоки по 8 байт", "\n".join(
                    f"P{i//8+1:02} · {hex_line(sample.data[i:i+8])}" for i in range(0, len(sample.data), 8)
                ) or "∅", mono=True))
        elif stage in (1, 8):
            step = (4 if sample.loaded["method"] == "rsa-kem" else 5) if stage == 1 else 7
            self.visual.addWidget(exchange_diagram(sample, step, animate=self.window.animations, sent_only=stage == 1))
        elif stage == 2:
            self.visual.addWidget(hkdf_diagram(sample))
        elif stage in (3, 10):
            data = sample.data if stage == 3 else b"".join(block[-1] for block in sample.decrypted)
            self.visual.addWidget(padding_diagram(data, remove=stage == 10))
        elif stage in (4, 9):
            cbc = CBC(self.window.inspect_round)
            cbc.load(sample, reverse=stage == 9, step=2)
            self.visual.addWidget(cbc)
        elif stage == 5:
            magma = Feistel()
            magma.load(sample.encrypted[0][2], sample.key, operation=5)
            self.visual.addWidget(magma)
        elif stage in (6, 7):
            value = sample.written if stage == 6 else sample.loaded
            heading = "Записано на диск" if stage == 6 else "Прочитано с диска"
            self.visual.addWidget(card(heading, f"v{value['version']} · вариант {value['suite_id']} · "
                                       f"{value['cipher']}/{value['mode']} · {value['method']}"))
            if self.detailed:
                flow(self.visual, card("Открытый обмен", "\n".join(f"{key} = {val}"
                                      for key, val in value["exchange"].items()), mono=True),
                     card("Соль и IV", "salt  " + hex_line(bytes.fromhex(value["salt"])) +
                          "\nIV  " + value["iv"], mono=True))
                self.visual.addWidget(card("Первые блоки шифртекста", hex_line(bytes.fromhex(value["ciphertext"])[:32]),
                                           mono=True, detail=f"Полная длина: {len(value['ciphertext']) // 2} байт"))
            else:
                self.visual.addWidget(card("Содержимое контейнера", "Открытые параметры обмена и шифртекст.",
                                           detail="Секретные параметры хранятся отдельно и не передаются в открытом JSON."))
        else:
            equal = sample.data == sample.restored
            flow(self.visual, card("Исходный файл", f"{len(sample.data)} байт"),
                 card("Сравнение", "Побайтное совпадение подтверждено" if equal else "Данные различаются",
                      active=True, tone="ok" if equal else "error"),
                 card("Восстановленный файл", sample.restored.decode(), detail=f"{len(sample.restored)} байт"))
            self.visual.addWidget(card("Граница проверки", "Совпадение в опыте не доказывает подлинность контейнера."))


class Defense(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.sample = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.scenario = QComboBox()
        self.scenario.addItems(["RSA-KEM", "Диффи — Хеллман", "Исследование CBC", "Проверки проекта"])
        self.depth = QComboBox()
        self.depth.addItems(["Краткий показ", "Подробный показ"])
        self.start = button("Начать заново", self.start_show, primary=True)
        row(layout, self.scenario, self.depth, self.start, button("Полный экран (F11)", window.toggle_full_screen))
        layout.addWidget(label("Этапы: ← / →. Пуск и пауза: пробел. Выход из полного экрана: Esc.", "muted"))
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)
        self.back = button("Назад", lambda: self.step(-1))
        self.next = button("Далее", lambda: self.step(1), primary=True)
        self.play_button = button("Пуск", self.play)
        self.reset_button = button("Сброс", self.restart_cycle)
        self.progress = label("", "eyebrow")
        row(layout, self.back, self.next, self.play_button, self.reset_button, self.progress)
        self.cycle = Cycle(window, controls=False)
        self.experiment = Experiment(window, "defense-series")
        self.checks = ChecksPanel(window, "defense-checks")
        for panel in (self.cycle, scroll(self.experiment), scroll(self.checks)):
            self.stack.addWidget(panel)
        self.scenario.currentIndexChanged.connect(self.start_show)
        self.depth.currentIndexChanged.connect(self.set_depth)
        self.cycle.steps.changed.connect(self.update_progress)
        shortcuts = {"Left": lambda: self.step(-1), "Right": lambda: self.step(1), "Space": self.play}
        for key, action in shortcuts.items():
            shortcut = QShortcut(QKeySequence(key), self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)
        self.start_show()

    def restart_cycle(self):
        self.cycle.steps.rewind()
        self.update_progress()

    def update_progress(self, *_):
        if self.stack.currentWidget() is not self.cycle:
            self.progress.setText("")
            self.back.setEnabled(False)
            self.next.setEnabled(False)
            self.play_button.setEnabled(False)
            return
        total = self.cycle.steps.choice.count()
        position = self.cycle.steps.index
        self.progress.setText(f"Этап {position + 1:02} / {total:02}")
        self.back.setEnabled(position > 0)
        self.next.setEnabled(position < total - 1)
        self.play_button.setEnabled(total > 1)
        self.play_button.setText("Пауза" if self.cycle.steps.timer.isActive() else "Пуск")

    def step(self, delta):
        if self.stack.currentWidget() is self.cycle:
            self.cycle.steps.go(delta)

    def play(self):
        if self.stack.currentWidget() is self.cycle:
            self.cycle.steps.toggle()
            self.play_button.setText("Пауза" if self.cycle.steps.timer.isActive() else "Пуск")

    def set_depth(self, *_):
        if self.sample is not None:
            stage = self.cycle.indices[self.cycle.steps.index]
            self.cycle.detailed = bool(self.depth.currentIndex())
            indices = range(len(STAGES)) if self.cycle.detailed else SHORT
            self.cycle.load(self.sample, indices)
            if stage in indices:
                self.cycle.steps.select(indices.index(stage))
            self.update_progress()

    def start_show(self, *_):
        selected = self.scenario.currentIndex()
        self.stack.setCurrentIndex(0 if selected < 2 else selected - 1)
        self.depth.setEnabled(selected < 2)
        if selected >= 2:
            self.cycle.steps.pause()
            self.update_progress()
            if selected == 2:
                self.experiment.run_single()
            return
        method = ("rsa-kem", "dh")[selected]
        self.sample = self.window.session_for(method=method).lesson(method)
        self.set_depth()
        self.cycle.steps.select(0)
        self.cycle.steps.choice.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.start.setFocus(Qt.FocusReason.OtherFocusReason)
        self.update_progress()

    def launch(self, selected):
        if self.scenario.currentIndex() == selected:
            self.start_show()
        else:
            self.scenario.setCurrentIndex(selected)
