"""Пошаговое представление одного полного цикла для страниц и режима защиты."""
# ============================================================
# Общая часть проекта — режим защиты и единое управление показом.
# Cycle связывает зоны 1–5 только для объяснения уже рассчитанных данных.
# ============================================================
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QAbstractSpinBox, QComboBox, QLineEdit, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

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
SHORT = (0, 1, 2, 3, 4, 8, 9, 11)
SHORT_EQUIVALENTS = {5: 4, 6: 8, 7: 8, 10: 9}


def scroll(content):
    wrapper = QScrollArea()
    wrapper.setWidgetResizable(True)
    wrapper.setWidget(content)
    wrapper.viewport().setAutoFillBackground(False)
    content.setAutoFillBackground(False)
    return wrapper


class Cycle(QWidget):
    """Общий учебный проигрыватель. Секреты доступны только для учебного текста."""

    internal_changed = Signal()

    def __init__(self, window, indices=range(len(STAGES)), *, controls=True):
        super().__init__()
        self.window, self.sample = window, None
        self.indices = indices
        self.detailed = True
        self.embedded = not controls
        self.internal_step = 0
        self.algorithm = None
        self.active_block = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.header = label("", "heading")
        layout.addWidget(self.header)
        canvas = QWidget()
        self.visual = QVBoxLayout(canvas)
        self.visual.setContentsMargins(0, 0, 8, 0)
        self.canvas = scroll(canvas)
        self.canvas.setMinimumHeight(100)
        layout.addWidget(self.canvas, 1)
        self.formula = label("", "presentation-formula")
        layout.insertWidget(1, self.formula)
        self.steps = Steps((STAGES[i][0] for i in indices), speed=5200)
        self.steps.changed.connect(self.change_stage)
        self.steps.layout().removeWidget(self.steps.progress)
        layout.insertWidget(1, self.steps.progress)
        layout.addWidget(self.steps)
        if not controls:
            self.steps.counter.hide()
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

    def change_stage(self, position):
        self.internal_step = 0
        self.active_block = 0
        self.render(position)

    def step_count(self):
        stage = self.indices[self.steps.index]
        if not self.embedded:
            return 1
        if stage == 1:
            return 3
        if stage == 2:
            return 3
        if stage == 4:
            return 3 if self.detailed else 4
        if stage == 5:
            return 6
        if stage == 8:
            return 2
        return 3 if stage == 9 else 1

    def select_internal(self, position):
        self.internal_step = position
        if isinstance(self.algorithm, CBC) and position < 3:
            self.algorithm.steps.select(self.algorithm.step // 3 * 3 + position)
        elif isinstance(self.algorithm, Feistel) and self.indices[self.steps.index] == 5:
            self.algorithm.steps.select(position)
        else:
            self.render(self.steps.index)
        self.internal_changed.emit()

    def cbc_changed(self, step):
        self.active_block, self.internal_step = divmod(step, 3)
        self.internal_changed.emit()

    def render(self, position):
        # Связь зон 1–5: выбрать визуализацию текущего этапа общего учебного цикла.
        if self.sample is None:
            return
        sample = self.sample
        stage = self.indices[position]
        step = self.internal_step
        title, formula = STAGES[stage]
        if self.embedded and not self.detailed:
            title = {4: "CBC и раунд Магмы", 8: "Контейнер и восстановление секрета"}.get(stage, title)
        self.header.setText(title)
        self.formula.setText(formula)
        self.canvas.verticalScrollBar().setValue(0)
        delete_children(self.visual)
        self.algorithm = None
        if stage == 0:
            self.visual.addWidget(card("Учебный текст", sample.data.decode(), detail=f"{len(sample.data)} байт UTF-8"))
            if self.detailed:
                self.visual.addWidget(card("Блоки по 8 байт", "\n".join(
                    f"P{i//8+1:02} · {hex_line(sample.data[i:i+8])}" for i in range(0, len(sample.data), 8)
                ) or "∅", mono=True))
        elif stage in (1, 8) and not (self.embedded and not self.detailed and stage == 8 and step == 0):
            rsa = sample.method == "rsa-kem"
            exchange_step = (4 if rsa else 5) if stage == 1 else 7
            if self.embedded:
                exchange_step = ((1, 4, 5) if rsa else (3, 4, 5))[step] if stage == 1 else (5, 7)[step]
            self.visual.addWidget(exchange_diagram(sample, exchange_step, animate=self.window.animations,
                                                  sent_only=stage == 1 and not self.embedded))
        elif stage == 2:
            self.visual.addWidget(hkdf_diagram(sample, step if self.embedded else 2))
        elif stage in (3, 10):
            data = sample.data if stage == 3 else b"".join(block[-1] for block in sample.decrypted)
            self.visual.addWidget(padding_diagram(data, remove=stage == 10, compact=self.embedded and not self.detailed))
        elif stage == 5 or (stage == 4 and step == 3):
            self.algorithm = Feistel(embedded=self.embedded)
            self.algorithm.load(sample.encrypted[self.active_block][2], sample.key,
                                operation=step if stage == 5 and self.embedded else 5)
            self.visual.addWidget(self.algorithm, 1)
        elif stage in (4, 9):
            self.algorithm = CBC(self.window.inspect_round, embedded=self.embedded)
            self.algorithm.load(sample, reverse=stage == 9, step=self.active_block * 3 + step if self.embedded else 2)
            if self.embedded:
                self.algorithm.steps.changed.connect(self.cbc_changed)
            self.visual.addWidget(self.algorithm, 1)
        elif stage in (6, 7, 8):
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
        if self.algorithm is None:
            self.visual.addStretch()


class Defense(QWidget):
    # Общая часть проекта: переходы, таймер, глубина показа и возврат между экранами.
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
        row(layout, self.scenario, self.depth, button("Полный экран (F11)", window.toggle_full_screen))
        self.hint = label("Шаги: ← / →. Пуск и пауза: пробел. Выход из полного экрана: Esc.", "muted")
        layout.addWidget(self.hint)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.back = button("Назад", lambda: self.step(-1))
        self.next = button("Далее", lambda: self.step(1), primary=True)
        self.play_button = button("Пуск", self.play)
        self.reset_button = button("Сброс", self.restart_cycle)
        self.progress = label("", "eyebrow")
        self.progress.setObjectName("defense-position")
        row(layout, self.back, self.next, self.play_button, self.reset_button, self.progress)
        self.cycle = Cycle(window, controls=False)
        self.timer = QTimer(self, interval=2600)
        self.timer.timeout.connect(lambda: self.step(1))
        self.experiment = Experiment(window, "defense-series")
        self.checks = ChecksPanel(window, "defense-checks")
        for panel in (self.cycle, scroll(self.experiment), scroll(self.checks)):
            self.stack.addWidget(panel)
        self.scenario.currentIndexChanged.connect(self.start_show)
        self.depth.currentIndexChanged.connect(self.set_depth)
        self.cycle.steps.changed.connect(self.update_progress)
        self.cycle.internal_changed.connect(self.update_progress)
        shortcuts = {"Left": lambda: self.step(-1), "Right": lambda: self.step(1), "Space": self.play}
        for key, action in shortcuts.items():
            shortcut = QShortcut(QKeySequence(key), self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda action=action: self.key_action(action))
        self.start_show()

    def restart_cycle(self):
        self.pause()
        self.cycle.steps.select(0)
        self.cycle.select_internal(0)
        self.update_progress()

    def key_action(self, action):
        if not isinstance(QApplication.focusWidget(), (QComboBox, QAbstractSpinBox, QLineEdit)):
            action()

    def pause(self):
        self.timer.stop()
        self.update_progress()

    def hideEvent(self, event):
        self.pause()
        super().hideEvent(event)

    def update_progress(self, *_):
        if self.stack.currentWidget() is not self.cycle:
            self.progress.setText("")
            self.back.setEnabled(False)
            self.next.setEnabled(False)
            self.play_button.setEnabled(False)
            self.reset_button.setEnabled(False)
            return
        total = self.cycle.steps.choice.count()
        position = self.cycle.steps.index
        inner, count = self.cycle.internal_step, self.cycle.step_count()
        current = f"Этап {position + 1:02} / {total:02}"
        self.progress.setText(f"{current} · шаг {inner + 1}/{count}" if count > 1 else current)
        self.back.setEnabled(position > 0 or inner > 0)
        self.next.setEnabled(position < total - 1 or inner < count - 1)
        self.play_button.setEnabled(total > 1)
        self.reset_button.setEnabled(True)
        if not self.next.isEnabled():
            self.timer.stop()
        self.play_button.setText("Пауза" if self.timer.isActive() else "Пуск")

    def step(self, delta):
        if self.stack.currentWidget() is not self.cycle:
            return
        position = self.cycle.internal_step + delta
        if 0 <= position < self.cycle.step_count():
            self.cycle.select_internal(position)
        else:
            previous = self.cycle.steps.index
            self.cycle.steps.go(delta)
            if delta < 0 and previous != self.cycle.steps.index:
                self.cycle.select_internal(self.cycle.step_count() - 1)
        self.update_progress()

    def play(self):
        if self.stack.currentWidget() is self.cycle:
            if self.timer.isActive():
                self.pause()
            else:
                if not self.next.isEnabled():
                    self.restart_cycle()
                self.timer.start()
                self.update_progress()

    def set_depth(self, *_):
        if self.sample is not None:
            stage = self.cycle.indices[self.cycle.steps.index]
            inner = self.cycle.internal_step
            self.cycle.detailed = bool(self.depth.currentIndex())
            indices = range(len(STAGES)) if self.cycle.detailed else SHORT
            self.cycle.load(self.sample, indices)
            target = stage if stage in indices else SHORT_EQUIVALENTS[stage]
            if self.cycle.detailed and stage == 4 and inner == 3:
                target, inner = 5, 5
            elif not self.cycle.detailed and stage == 5:
                inner = 3
            self.cycle.steps.select(indices.index(target))
            if stage == target or {stage, target} == {4, 5}:
                self.cycle.select_internal(min(inner, self.cycle.step_count() - 1))
            self.update_progress()

    def start_show(self, *_):
        selected = self.scenario.currentIndex()
        self.timer.stop()
        self.stack.setCurrentIndex(0 if selected < 2 else selected - 1)
        self.depth.setEnabled(selected < 2)
        if selected >= 2:
            self.cycle.steps.pause()
            self.update_progress()
            if selected == 2:
                self.experiment.run_single()
            return
        method = ("rsa-kem", "dh")[selected]
        self.sample = self.window.session_for(method=method).lesson()
        self.set_depth()
        self.restart_cycle()
        self.cycle.steps.choice.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.next.setFocus(Qt.FocusReason.OtherFocusReason)
        self.update_progress()

    def launch(self, selected):
        if self.scenario.currentIndex() == selected:
            self.start_show()
        else:
            self.scenario.setCurrentIndex(selected)
