"""Графические разборы настоящих трасс Магмы, CBC, обмена ключами и KDF."""
# ============================================================
# Общая часть GUI: визуальное представление фактических трасс.
# Feistel — зона 1; CBC и PKCS#7 — зона 2;
# RSA-KEM — зона 3; DH — зона 4; HKDF — связь зон 3/4 и 5.
# Назначение модуля:
#   - показывать шаги алгоритмов и обмена без повторного расчёта ядра.
# ============================================================
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QSlider, QTabWidget, QVBoxLayout, QWidget

from core import modes, magma
from . import lesson
from .graph import DiagramView, add_edge, add_node, graph_fonts, scene_for
from PySide6.QtGui import QFontMetricsF
from .widgets import Arrow, ByteBlockWidget, Steps, button, card, flow, hex_line, hex_lines, label, row, text_box

OPERATIONS = ("Входные половины", "Сложение", "S-блоки", "Сдвиг", "XOR", "Выход")


class Feistel(QWidget):
    """Интерактивная схема одного раунда по фактической трассе Магмы."""

    progress = Signal(int, int, bytes)

    def __init__(self, *, embedded=False):
        super().__init__()
        self.events, self.result = [], None
        self.reverse = False
        self.selected_nibble = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(1, 32)
        self.slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider.setTickInterval(1)
        self.slider.setToolTip("Выбрать любой из 32 раундов")
        self.round_name = label("", "eyebrow")
        controls = row(layout, self.round_name,
                       button("− Раунд", lambda: self.slider.setValue(self.slider.value() - 1)),
                       self.slider, button("Раунд +", lambda: self.slider.setValue(self.slider.value() + 1)),
                       button("Раунд 32", lambda: self.slider.setValue(32)))
        controls.setStretch(2, 1)
        if embedded:
            for index in range(controls.count()):
                widget = controls.itemAt(index).widget()
                if widget is not None and widget is not self.round_name:
                    widget.hide()

        self.steps = Steps(OPERATIONS, speed=900, pause_at_end=False)
        layout.addWidget(self.steps)
        self.steps.setHidden(embedded)
        self.round_note = label("", "muted")
        layout.addWidget(self.round_note)
        self.scene = scene_for(1080, 520)
        self.view = DiagramView(self.scene)
        layout.addWidget(self.view, 1)

        self.detail_button = button("Подробности операции", self.toggle_details)
        self.detail_hint = label("Нажмите на узел для разбора вычисления.", "muted")
        row(layout, self.detail_button, self.detail_hint)
        self.detail_box = QFrame(objectName="card")
        detail_layout = QVBoxLayout(self.detail_box)
        detail_layout.setContentsMargins(10, 6, 10, 6)
        self.detail_title = label("Операция", "eyebrow")
        self.details = text_box()
        self.details.setMaximumHeight(105)
        detail_layout.addWidget(self.detail_title)
        detail_layout.addWidget(self.details)
        self.detail_box.hide()
        layout.addWidget(self.detail_box)

        self.steps.changed.connect(self.render)
        self.slider.valueChanged.connect(self.render)
        self.steps.reset.clicked.disconnect()
        self.steps.reset.clicked.connect(self.rewind)
        self.steps.timer.timeout.disconnect(self.steps.tick)
        self.steps.timer.timeout.connect(self.tick)
        self.steps.play.clicked.connect(self.restart_finished_playback)

    def restart_finished_playback(self):
        if self.steps.timer.isActive() and self.slider.value() == 32 and self.steps.index == len(OPERATIONS) - 1:
            self.rewind()
            self.steps.toggle()

    def tick(self):
        if self.steps.index == len(OPERATIONS) - 1:
            if self.slider.value() < 32:
                self.slider.setValue(self.slider.value() + 1)
                self.steps.select(0)
            else:
                self.steps.pause()
        else:
            self.steps.tick()

    def rewind(self):
        self.steps.pause()
        self.slider.setValue(1)
        self.steps.select(0)

    def load(self, block, key, reverse=False, *, round_number=1, operation=0):
        # Зона 1 — схема строится по 32-раундовой трассе core.magma.
        self.events, self.result = lesson.rounds(block, key, reverse)
        self.reverse = reverse
        self.selected_nibble = None
        self.steps.pause()
        self.slider.setValue(round_number)
        self.steps.select(operation)
        self.detail_box.hide()
        self.render()
        return self.result

    def toggle_details(self):
        self.detail_box.setVisible(self.detail_box.isHidden())
        self.detail_button.setText("Скрыть подробности" if self.detail_box.isVisible() else "Подробности операции")

    def open_operation(self, step, nibble=None):
        if not self.events:
            return
        self.selected_nibble = nibble
        index = self.slider.value() - 1
        number, left, right, key, total, substituted, rotated, mixed, new_l, new_r = self.events[index]
        future = step > self.steps.index
        names = ("Входные половины", "Сложение по модулю 2³²", "S-блоки", "Циклический сдвиг",
                 "XOR с левой половиной", "Выходные половины")
        self.detail_title.setText(names[step])
        if future:
            text = (f"Операция ещё не выполнена. Сначала пройдите шаги до «{names[step]}».\n"
                    "Данные появятся из фактической трассы, без отдельного расчёта в интерфейсе.")
            if step == 2 and nibble is not None:
                value = (total >> (4 * nibble)) & 0xF
                text += f"\nS{nibble}: входной полубайт {value:x}; строка π′{nibble} будет применена на шаге S-блоков."
            self.details.setPlainText(text)
        else:
            self.details.setPlainText(self._details(step, number, left, right, key, total,
                                                    substituted, rotated, mixed, new_l, new_r, nibble))
        self.detail_box.show()
        self.detail_button.setText("Скрыть подробности")

    def _details(self, step, number, left, right, key, total, substituted, rotated, mixed,
                 new_l, new_r, nibble=None):
        # Зона 1 — пояснения показывают реальные значения операций раунда.
        last = number == 32
        if step == 0:
            return (f"L = {left:08x}\nR = {right:08x}\nK = {key:08x}\n\n"
                    f"Соглашение ядра: L — старшие 4 байта, R — младшие 4 байта блока.\n"
                    f"L′ = R, R′ = L ⊕ g(R, K) для обычного раунда."
                    + ("\nПоследний раунд G*: перестановка половин не выполняется." if last else ""))
        if step == 1:
            return (f"R = {right:08x}\nK = {key:08x}\n"
                    f"R + K = {right + key} = {right + key:08x}\n"
                    f"(R + K) mod 2³² = {total:08x}\n\n"
                    "Сложение, а не XOR. Переполнение отбрасывается по модулю 2³².")
        if step == 2:
            rows = []
            for index in range(8):
                value = (total >> (4 * index)) & 0xF
                if nibble is not None and index != nibble:
                    continue
                rows.append(f"S{index}: вход {value:x} → π′{index}[{value:x}] = {magma.PI[index][value]:x}   "
                            f"строка π′{index} = " + " ".join(f"{item:x}" for item in magma.PI[index]))
            return (f"(R + K) mod 2³² = {total:08x}\n"
                    "Восемь независимых 4-битных подстановок; π′0 применяется к младшему полубайту.\n\n"
                    + "\n".join(rows) + f"\n\nПосле замен: {substituted:08x}")
        if step == 3:
            before = f"{substituted:032b}"
            after = f"{rotated:032b}"
            return (f"До сдвига:  {before}\n"
                    f"После ROL₁₁: {after}\n\n"
                    f"Сдвиг влево на 11 позиций, вышедшие биты возвращаются справа.\n"
                    f"Результат: {rotated:08x}")
        if step == 4:
            return (f"L = {left:08x}\n"
                    f"g(R, K) = {rotated:08x}\n"
                    f"L ⊕ g = {mixed:08x}\n\n"
                    f"L:        {left:032b}\n"
                    f"g:        {rotated:032b}\n"
                    f"XOR:      {mixed:032b}")
        formula = ("G*: без перестановки половин, L′ = L ⊕ g(R, K), R′ = R" if last
                   else "G: L′ = R, R′ = L ⊕ g(R, K)")
        return (f"{formula}\n\n"
                f"L′ = {new_l:08x}\nR′ = {new_r:08x}\n\n"
                + ("Последний раунд: половины не меняются местами, поэтому выход собирается как L′‖R′."
                   if last else "Обычный раунд: половины меняются местами перед следующим раундом."))

    def render(self, *_):
        if not self.events:
            return
        index = self.slider.value() - 1
        number, left, right, key, total, substituted, rotated, mixed, new_l, new_r = self.events[index]
        op = max(0, self.steps.index)
        last = number == 32
        self.round_name.setText(f"Раунд {number:02}/32 · K{33 - number if self.reverse else number}")
        self.round_name.setToolTip("Обратный порядок: K32 → K1" if self.reverse else "Прямой порядок: K1 → K32")
        self.round_note.setText(
            "Последний раунд G*: перестановки половин нет, выход L′‖R′."
            if last else "Обычный раунд: L′ = R, R′ = L ⊕ g(R, K); затем половины переходят в следующий раунд.")
        if self.steps.timer.isActive() and op == len(OPERATIONS) - 1 and index == 31:
            self.steps.pause()

        scene = scene_for(0, 0)
        self.scene = scene
        title_font, _, value_font = graph_fonts()
        metric = QFontMetricsF(title_font)
        spacing = 12
        cell_width = max(72, QFontMetricsF(value_font).horizontalAdvance("f → f") + 24)
        width = 8 * cell_width + 7 * spacing
        scale_x = width / 1080
        row_height = metric.lineSpacing() + QFontMetricsF(value_font).lineSpacing() + 12
        pitch = row_height + 12

        def place(x, row_index, width, *args, **kwargs):
            return add_node(scene, (x * scale_x, row_index * pitch, width * scale_x, row_height),
                            *args, compact=True, **kwargs)

        def state(step):
            return op == step, op > step

        def value(step, text):
            return text if op >= step else ""

        l_value = f"{left:08x}"
        r_value = f"{right:08x}"
        k_value = f"{key:08x}"
        add_value = value(1, f"{total:08x}")
        rol_value = value(3, f"{rotated:08x}")
        xor_value = value(4, f"{mixed:08x}")
        out_l_value = value(5, f"{new_l:08x}")
        out_r_value = value(5, f"{new_r:08x}")

        nodes = {}
        nodes["L"] = place(0, 0, 270, "Левая L", "старшие 4 байта",
                              l_value, tone="open", step=0,
                              callback=lambda *_: self.open_operation(0), detail="L — старшие 32 бита блока.")
        nodes["R"] = place(310, 0, 290, "Правая R", "младшие 4 байта",
                              r_value, tone="open", step=0,
                              callback=lambda *_: self.open_operation(0), detail="R — младшие 32 бита блока.")
        nodes["K"] = place(740, 0, 340, "Раундовый ключ",
                              f"K{33 - number if self.reverse else number} из expand_key",
                              k_value, tone="secret", step=0,
                              callback=lambda *_: self.open_operation(0), detail="Ключ берётся из фактического расписания.")
        nodes["add"] = place(465, 1, 415, "(R + Kᵢ) mod 2³²", "(R + K) mod 2³²",
                                add_value, tone="calc", step=1,
                                callback=lambda *_: self.open_operation(1),
                                detail="Сложение по модулю 2³², не XOR.")
        for i in range(8):
            nibble = (total >> (4 * i)) & 0xF
            replaced = magma.PI[i][nibble]
            nodes[f"S{i}"] = add_node(
                scene, (i * (cell_width + spacing), 2 * pitch, cell_width, row_height), f"S{i}", f"π′{i}",
                value(2, f"{nibble:x} → {replaced:x}"), tone="calc", step=2,
                callback=lambda *_args, i=i: self.open_operation(2, i),
                detail=f"Подстановка π′{i}: строка таблицы ГОСТ Р 34.12-2015.", compact=True)
        nodes["rol"] = place(620, 3, 300, "Сдвиг ROL₁₁", "влево на 11 бит",
                                rol_value, tone="calc", step=3,
                                callback=lambda *_: self.open_operation(3),
                                detail="Вышедшие старшие биты возвращаются в младшие.")
        nodes["xor"] = place(140, 3, 310, "XOR: L ⊕ g", "L ⊕ g(R, Kᵢ)",
                                xor_value, tone="calc", step=4,
                                callback=lambda *_: self.open_operation(4),
                                detail="Побитовое сложение по модулю 2.")
        out_l_title = "L′ = L ⊕ g" if last else "L′ = R"
        out_r_title = "R′ = R" if last else "R′ = L ⊕ g"
        nodes["outL"] = place(140, 4, 310, out_l_title,
                                 "без перестановки" if last else "перестановка половин",
                                 out_l_value, tone="ok", step=5,
                                 callback=lambda *_: self.open_operation(5),
                                 detail="Выход раунда; на следующем раунде становится входом.")
        nodes["outR"] = place(620, 4, 300, out_r_title,
                                 "выход раунда", out_r_value, tone="ok", step=5,
                                 callback=lambda *_: self.open_operation(5),
                                 detail="Выход раунда; на следующем раунде становится входом.")

        for node in nodes.values():
            active, done = state(node.step)
            node.set_state(active=active, done=done or node.step == 0)

        def edge(points, step, tone="open", dashed=False, arrow=True):
            item = add_edge(scene, points, tone=tone, dashed=dashed, arrow=arrow)
            item.set_active(op >= step)
            return item

        n = {name: node.rect for name, node in nodes.items()}
        x = n["add"].center().x()
        for name, offset, tone in (("R", -30, "open"), ("K", 30, "secret")):
            sx = n[name].center().x()
            edge([(sx, n[name].bottom()), (x + offset, n["add"].top())], 1, tone)
        split = (n["add"].bottom() + n["S0"].top()) / 2
        merge = (n["S0"].bottom() + n["rol"].top()) / 2
        rol_x = n["rol"].center().x()
        edge([(x, n["add"].bottom()), (x, split)], 1)
        for i in range(8):
            box = n[f"S{i}"]
            sx = box.center().x()
            edge([(x, split), (sx, split), (sx, box.top())], 2)
            edge([(sx, box.bottom()), (sx, merge), (rol_x, merge)], 2, tone="calc", arrow=False)
        edge([(rol_x, merge), (rol_x, n["rol"].top())], 3, tone="calc")
        edge([(n["rol"].left(), n["rol"].center().y()), (n["xor"].right(), n["xor"].center().y())], 4)
        ly, xy = n["L"].center().y(), n["xor"].center().y()
        edge([(n["L"].left(), ly), (-14, ly), (-14, xy), (n["xor"].left(), xy)], 4)
        mixed_box = n["outL" if last else "outR"]
        right_box = n["outR" if last else "outL"]
        tail = (n["xor"].bottom() + mixed_box.top()) / 2
        mx = mixed_box.center().x()
        xor_x = n["xor"].center().x()
        points = [(xor_x, n["xor"].bottom()), (xor_x, tail), (mx, tail)]
        if mx == xor_x:
            points.pop()
        edge([*points, (mx, mixed_box.top())], 5, tone="calc")
        # Обходная ветвь R проходит снаружи ряда S-блоков и не закрывает значения.
        bypass = width + 14 if last else -30
        ry = n["R"].top() - 10
        rx = right_box.right() if last else right_box.left()
        edge([(n["R"].center().x(), n["R"].top()), (n["R"].center().x(), ry),
              (bypass, ry), (bypass, right_box.center().y()), (rx, right_box.center().y())],
             5, tone="open", dashed=True)

        self.view.display(scene)
        self.selected_nibble = None
        names = ("Входные половины", "Сложение по модулю 2³²", "S-блоки", "Циклический сдвиг",
                 "XOR с левой половиной", "Выходные половины")
        self.detail_title.setText(names[op])
        self.details.setPlainText(self._details(op, number, left, right, key, total,
                                                substituted, rotated, mixed, new_l, new_r))
        self.progress.emit(number, op, self.result)



class CBC(QWidget):
    """Цепочка CBC по фактической трассе: связи блоков, XOR, Eₖ/Dₖ и выход."""

    def __init__(self, inspect_round, *, embedded=False):
        super().__init__()
        self.inspect_round = inspect_round
        self.sample = None
        self.events = ()
        self.reverse = False
        self.step = 0
        self.embedded = embedded
        self.columns = None
        self.cell_pitch = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.steps = Steps(speed=720)
        layout.addWidget(self.steps)
        self.steps.setHidden(embedded)
        self.block_label = label("", "eyebrow")
        self.block_choice = QComboBox()
        self.block_choice.setMinimumContentsLength(10)
        block_line = row(layout, self.block_label, self.block_choice)
        block_line.setStretch(0, 1)
        self.chain_overview = label("", "muted")
        self.chain_overview.setObjectName("cbc-overview")
        layout.addWidget(self.chain_overview)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        graphic = QWidget()
        self.canvas = QVBoxLayout(graphic)
        self.canvas.setContentsMargins(0, 4, 0, 0)
        self.scene = scene_for(1080, 330)
        self.view = DiagramView(self.scene, preferred_height=220)
        self.view.setObjectName("cbc-active-diagram")
        self.view.available_width_changed.connect(self.reflow)
        self.canvas.addWidget(self.view, 1)
        self.xor_button = button("Побитовый XOR", self.toggle_xor)
        self.magma_button = button("Открыть раунды Магмы", self.open_magma)
        row(self.canvas, self.xor_button, self.magma_button)
        self.xor_detail = text_box()
        self.xor_detail.setMaximumHeight(112)
        self.xor_detail.hide()
        self.canvas.addWidget(self.xor_detail)
        self.padding = label("", "muted")
        self.canvas.addWidget(self.padding)
        self.summary = text_box()
        self.tabs.addTab(graphic, "Цепочка блоков")
        self.tabs.addTab(self.summary, "Подробные данные")

        self.steps.changed.connect(self.select_step)
        self.block_choice.currentIndexChanged.connect(self.jump)

    def reflow(self, width):
        if self.events and self.columns != self.column_count(width):
            self.render()

    def column_count(self, width):
        return max(2, min(4, int((width - 16) / max(1, self.cell_pitch))))

    def load(self, sample, *, reverse=False, step=0):
        # Зона 2 — загрузка трассы CBC; шаги Магмы остаются отдельным экраном зоны 1.
        self.sample, self.reverse = sample, reverse
        self.events = sample.decrypted if reverse else sample.encrypted
        operations = ("Вход", "Магма Dₖ", "XOR и выход") if reverse else ("Вход", "XOR", "Магма Eₖ и выход")
        names = [f"Блок {i + 1} · {operation}" for i in range(len(self.events)) for operation in operations]
        self.steps.set_names(names)
        self.block_choice.blockSignals(True)
        self.block_choice.clear()
        self.block_choice.addItems([f"Блок {i + 1}" for i in range(len(self.events))])
        self.block_choice.blockSignals(False)
        self.block_choice.setCurrentIndex(0)
        self.xor_detail.hide()
        self.steps.select(step)
        self.select_step(step)

    def jump(self, index):
        if index >= 0 and self.events:
            self.steps.select(index * 3)

    def select_step(self, step):
        if not self.events:
            return
        step = max(0, min(int(step), len(self.events) * 3 - 1))
        if self.step != step:
            self.xor_detail.hide()
        self.step = step
        block, _ = divmod(step, 3)
        self.block_choice.blockSignals(True)
        self.block_choice.setCurrentIndex(block)
        self.block_choice.blockSignals(False)
        self.render(step)

    def render(self, step=None):
        # Зона 2 — схема цепочки, состояния блоков и XOR для выбранного направления.
        if self.sample is None or not self.events:
            return
        step = self.step if step is None else step
        block, phase = divmod(step, 3)
        incoming, previous, middle, outgoing = self.events[block]
        number = block + 1
        reverse = self.reverse
        total = len(self.events)
        chain = "IV" if not block else f"C{block}"
        source, target = ("C", "P") if reverse else ("P", "C")
        self.block_label.setText(f"БЛОК {number:02} / {total:02}   ·   "
                                 + ("РАСШИФРОВАНИЕ" if reverse else "ШИФРОВАНИЕ"))

        scene = scene_for(0, 0)
        self.scene = scene
        start, stop = max(0, block - 2), min(total, block + 3)
        overview = ["IV"] if start == 0 else ["IV", "…"]
        overview.extend(f"[C{i + 1}]" if i == block else f"C{i + 1}" for i in range(start, stop))
        if stop < total:
            overview.append("…")
        self.chain_overview.setText(" → ".join(overview))

        pending = "ожидает шага"
        if reverse:
            states = {"input": 0, "prev": 0, "cipher": 1, "xor": 2, "output": 2}
            values = {
                "input": incoming.hex(),
                "prev": previous.hex(),
                "cipher": middle.hex() if phase >= 1 else "",
                "xor": outgoing.hex() if phase >= 2 else "",
                "output": outgoing.hex() if phase >= 2 else "",
            }
            titles = {
                "input": f"Вход C{number}",
                "prev": f"Предыдущий {chain}",
                "cipher": "Магма Dₖ",
                "xor": "XOR с предыдущим",
                "output": f"Выход P{number}",
            }
            formulas = {
                "input": "шифртекст, 8 байт",
                "prev": "8 байт",
                "cipher": "32 раунда, K32 → K1",
                "xor": "Dₖ(Cᵢ) ⊕ Cᵢ₋₁",
                "output": "открытый блок",
            }
        else:
            states = {"input": 0, "prev": 0, "xor": 1, "cipher": 2, "output": 2}
            values = {
                "input": incoming.hex(),
                "prev": previous.hex(),
                "xor": middle.hex() if phase >= 1 else "",
                "cipher": outgoing.hex() if phase >= 2 else "",
                "output": outgoing.hex() if phase >= 2 else "",
            }
            titles = {
                "input": f"Вход P{number}",
                "prev": f"Предыдущий {chain}",
                "xor": "XOR с предыдущим",
                "cipher": "Магма Eₖ",
                "output": f"Выход C{number}",
            }
            formulas = {
                "input": "открытый блок, 8 байт",
                "prev": "8 байт",
                "xor": "Pᵢ ⊕ Cᵢ₋₁",
                "cipher": "32 раунда, K1 → K32",
                "output": "шифртекст, 8 байт",
            }

        nodes = {}
        for name in states:
            value = values[name]
            if not value and states[name] > phase:
                value = pending
            nodes[name] = add_node(scene, (0, 0, 0, 0), titles[name], formulas[name], value,
                                   tone="calc" if name in ("xor", "cipher") else "open",
                                   step=states[name], compact=False,
                                   callback=(lambda *_args, name=name: self.open_operation(name)),
                                   detail=formulas[name])
        for name, node in nodes.items():
            active = phase == states[name]
            done = phase > states[name]
            node.set_state(active=active, done=done or states[name] == 0)

        first_op, last_op = ("cipher", "xor") if reverse else ("xor", "cipher")
        cell_width = max(node.rect.width() for node in nodes.values())
        cell_height = max(node.rect.height() for node in nodes.values())
        dx, dy = cell_width + 38, cell_height + 22
        self.cell_pitch = dx
        self.columns = self.column_count(self.view.width())
        if self.columns >= 3:
            nodes["input"].setPos(0, 0)
            nodes[first_op].setPos(dx, 0)
            nodes[last_op].setPos(2 * dx, 0)
            nodes["prev"].setPos(dx if reverse else 0, dy)
            output_column, output_row = (3, 0) if self.columns == 4 else (2, 1)
            nodes["output"].setPos(output_column * dx, output_row * dy)
        else:
            for name, x, y in (("input", 0, 0), ("prev", dx, 0), (first_op, 0, dy),
                               (last_op, 0, 2 * dy), ("output", 0, 3 * dy)):
                nodes[name].setPos(x, y)

        def edge(source, target, step_value):
            a, b = (nodes[name].mapRectToScene(nodes[name].rect) for name in (source, target))
            if self.columns >= 3 and a.y() == b.y():
                points = [(a.right(), a.center().y()), (b.left(), b.center().y())]
            elif self.columns >= 3 and source == "prev":
                # Второй операнд подходит снизу к XOR, отдельно от основного потока.
                rail = a.left() + dx - 18
                gap = (b.bottom() + a.top()) / 2
                points = [(a.right(), a.center().y()), (rail, a.center().y()),
                          (rail, gap), (b.center().x(), gap),
                          (b.center().x(), b.bottom())]
            elif self.columns == 2 and source == "prev" and reverse:
                rail = max(a.right(), dx + cell_width) + 12
                points = [(a.right(), a.center().y()), (rail, a.center().y()),
                          (rail, b.center().y()), (b.right(), b.center().y())]
            elif self.columns == 2 and source == "prev":
                port = b.left() + b.width() * .8
                middle_y = (a.bottom() + b.top()) / 2
                points = [(a.center().x(), a.bottom()), (a.center().x(), middle_y),
                          (port, middle_y), (port, b.top())]
            else:
                points = [(a.center().x(), a.bottom()), (b.center().x(), b.top())]
            add_edge(scene, points, tone="calc").set_active(phase >= step_value)

        edge("input", first_op, 1)
        edge("prev", "xor", states["xor"])
        edge(first_op, last_op, 2)
        edge(last_op, "output", 2)
        self.view.display(scene)

        padded = len(self.sample.padded) - len(self.sample.data)
        if phase == 2 and number == total:
            if reverse:
                text = f"PKCS#7: снято {padded} байт. Осталось {len(self.sample.restored)} байт."
            else:
                text = f"PKCS#7: дополнение занимает {padded} байт. Длина шифртекста {len(self.sample.cipher_blocks) * 8} байт."
        else:
            text = f"PKCS#7: в последнем блоке {padded} байт дополнения. Цепочка продолжается."
        if reverse:
            text += " Расшифрование XOR использует предыдущий шифртекст Cᵢ₋₁ (или IV), не Pᵢ₋₁."
        self.padding.setText(text)

        first = "Магма Dₖ" if reverse else "XOR"
        last = "XOR" if reverse else "Магма Eₖ"
        values = [f"Блок {number} из {total}",
                  f"{source}{number} = {incoming.hex()}",
                  f"{chain} = {previous.hex()}",
                  f"Размер: {len(incoming)} байт; шаг {phase + 1}/3"]
        if phase >= 1:
            values.append(f"{first} = {middle.hex()}")
        if phase >= 2:
            values.append(f"{target}{number} = {outgoing.hex()}")
        self.summary.setPlainText("\n".join(values))

    def _show_block_details(self, title, data):
        try:
            decoded = data.decode("utf-8")
            if any(ord(char) < 32 and char not in "\\t\\n\\r" for char in decoded):
                decoded = repr(decoded)
        except UnicodeDecodeError:
            decoded = "не является корректным UTF-8"
        bits = " ".join(f"{byte:08b}" for byte in data)
        self.xor_detail.setPlainText(
            f"{title} · {len(data)} байт\nHEX: {hex_line(data)}\nBIN: {bits}\n"
            f"Байты: {list(data)}\nТекст UTF-8: {decoded}"
        )
        self.xor_detail.show()
        self.tabs.setCurrentIndex(0)

    def open_chain_block(self, index):
        current, phase = divmod(self.step, 3)
        if not self.reverse and (index > current or (index == current and phase < 2)):
            self._show_block_details(f"C{index + 1} · блок шифртекста", b"")
            self.xor_detail.setPlainText(f"C{index + 1} пока не получен. Пройдите шаги CBC до выхода блока.")
            return
        data = self.sample.cipher_blocks[index]
        self.block_choice.setCurrentIndex(index)
        self._show_block_details(f"C{index + 1} · блок шифртекста", data)

    def open_operation(self, name):
        if name == "xor":
            self.toggle_xor()
            return
        if name == "cipher":
            self.open_magma()
            return
        if not self.events:
            return
        block, phase = divmod(self.step, 3)
        incoming, previous, middle, outgoing = self.events[block]
        if self.reverse:
            required = {"input": 0, "prev": 0, "output": 2}
            data = {"input": incoming, "prev": previous, "output": outgoing}.get(name)
            title = {"input": f"C{block + 1} · вход", "prev": "Предыдущий шифртекст " +
                     ("IV" if block == 0 else f"C{block}"), "output": f"P{block + 1} · открытый блок"}.get(name)
        else:
            required = {"input": 0, "prev": 0, "output": 2}
            data = {"input": incoming, "prev": previous, "output": outgoing}.get(name)
            title = {"input": f"P{block + 1} · вход", "prev": "Предыдущий шифртекст " +
                     ("IV" if block == 0 else f"C{block}"), "output": f"C{block + 1} · выход"}.get(name)
        if data is None or title is None:
            return
        if phase < required.get(name, 0):
            self._show_block_details(title, b"")
            self.xor_detail.setPlainText(f"{title}\nДанные появятся после соответствующего шага.")
            return
        self._show_block_details(title, data)

    def toggle_xor(self):
        if self.sample is None or not self.events:
            return
        block, phase = divmod(self.step, 3)
        incoming, previous, middle, outgoing = self.events[block]
        chain = "IV" if not block else f"C{block}"
        if self.reverse:
            lines = [("Dₖ(Cᵢ)", middle), (chain, previous), ("Pᵢ", outgoing)]
            ready = phase >= 2
        else:
            lines = [("Pᵢ", incoming), (chain, previous), ("XOR", middle)]
            ready = phase >= 1
        if not ready:
            self.xor_detail.setPlainText("Сначала пройдите шаг XOR. Значения берутся из фактической трассы.")
        else:
            self.xor_detail.setPlainText("\n".join(
                f"{name:12}" + " ".join(f"{byte:08b}" for byte in data) for name, data in lines
            ) + "\n\nБиты складываются по модулю 2: 1 ⊕ 1 = 0, 1 ⊕ 0 = 1.")
        self.xor_detail.setVisible(self.xor_detail.isHidden())

    def open_magma(self):
        # Связь зон 2 и 1: передать тот же вход блока в визуализатор Магмы.
        if self.sample is None or not self.events:
            return
        block, phase = divmod(self.step, 3)
        incoming, previous, middle, outgoing = self.events[block]
        if self.reverse:
            if phase < 1:
                return
            block_input = incoming
        else:
            if phase < 2:
                return
            block_input = middle
        self.inspect_round(block_input, self.sample.key, self.reverse,
                           (self.sample, self.step, self.reverse))


RSA_STAGES = ("Пара ключей", "Передача открытого ключа", "Выбор z", "Инкапсуляция",
              "Передача c", "Восстановление z", "HKDF на двух сторонах", "Сравнение ключей")
DH_STAGES = ("Общие параметры", "Независимые показатели", "Открытые A и B", "Передача A",
             "Передача B", "Независимые секреты", "HKDF на двух сторонах", "Сравнение ключей")


def exchange_diagram(sample, step, *, animate=False, sent_only=False):
    # Зоны 3/4 — показываются конкретные шаги RSA-KEM либо обмена DH.
    # Связь зон 3/4 и 5: после общего секрета схема показывает полученный HKDF-ключ.
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    value, example = sample.loaded, sample.example
    rsa = value["method"] == "rsa-kem"
    x = value["exchange"]
    channel, direction = "Передаются только открытые значения", None
    left, right = [], []
    if rsa:
        n, e, c = x["n"], x["e"], x["c"]
        z, d = example["secret_sender"], example["d"]
        right += [("Открытый ключ", f"n = {n}; e = {e}", ""), ("Закрытый показатель", f"d = {d}", "secret")]
        if step >= 1:
            left.append(("Полученный ключ", f"(n, e) = ({n}, {e})", ""))
        if step >= 2:
            left.append(("Учебный секрет", f"z = {z}", "secret"))
        if step >= 3:
            left.append(("Инкапсуляция", f"{z}^{e} mod {n} = {c}", ""))
        if step >= 4:
            right.append(("Получено", f"c = {c}", ""))
        if step >= 5:
            right.append(("Восстановление", f"{c}^{d} mod {n} = {example['secret_receiver']}", "secret"))
        if step == 1:
            channel, direction = f"(n, e) = ({n}, {e})", "left"
        elif step == 4:
            channel, direction = f"c = {c}", "right"
        names = ("Отправитель", "Получатель")
        explanation = "RSA-KEM получает секрет для HKDF. Файл обрабатывает Магма CBC."
    else:
        p, g, A, B = (x[key] for key in ("p", "g", "A", "B"))
        a, b = example["a"], example["b"]
        left.append(("Открытая группа", f"p = {p}, g = {g}", ""))
        right.append(("Та же группа", f"p = {p}, g = {g}", ""))
        if step >= 1:
            left.append(("Личный показатель", f"a = {a}", "secret"))
            right.append(("Личный показатель", f"b = {b}", "secret"))
        if step >= 2:
            left.append(("Открытое A", f"{g}^{a} mod {p} = {A}", ""))
            right.append(("Открытое B", f"{g}^{b} mod {p} = {B}", ""))
        if step >= 5:
            left.append(("Секрет Алисы", f"{B}^{a} mod {p} = {example['secret_sender']}", "secret"))
            if not sent_only:
                right.append(("Секрет Боба", f"{A}^{b} mod {p} = {example['secret_receiver']}", "secret"))
        if step == 3:
            channel, direction = f"A = {A}", "right"
        elif step == 4:
            channel, direction = f"B = {B}", "left"
        names = ("Алиса", "Боб")
        explanation = "Z не передаётся по каналу. DH без аутентификации не подтверждает личность другой стороны."
        if direction is None:
            channel = "Только открытые A и B · Z остаётся у каждого"
    if step >= 6:
        for side, part in ((left, "sender"), (right, "receiver")):
            key = bytes.fromhex(example[f"key_{part}"])
            side.append(("HKDF · учебный ключ", "\n".join(hex_line(key[i:i+8]) for i in range(0, 32, 8)), "secret"))
    columns = QGridLayout()
    for column, heading, entries in ((0, names[0], left), (2, names[1], right)):
        columns.setColumnStretch(column, 2)
        columns.addWidget(label(heading, "eyebrow"), 0, column)
        for index, (name, data, tone) in enumerate(entries, start=1):
            columns.addWidget(card(name, data, mono=True, tone=tone), index, column)
    columns.setColumnStretch(1, 1)
    channel_heading = label("Открытый канал", "eyebrow")
    channel_heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
    columns.addWidget(channel_heading, 0, 1)
    transfer = QWidget()
    center = QVBoxLayout(transfer)
    center.setContentsMargins(0, 0, 0, 0)
    value_label = label(channel, mono=direction is not None)
    value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    center.addWidget(value_label)
    if direction:
        arrow = Arrow(direction=direction, animate=animate)
        arrow.setFixedHeight(20)
        center.addWidget(arrow)
    transfer_row = 3 if direction and not (rsa and step == 1) else 1
    columns.addWidget(transfer, transfer_row, 1)
    layout.addLayout(columns)
    if step >= 6:
        layout.addWidget(label("Открытая соль: " + hex_line(bytes.fromhex(value["salt"])), mono=True))
    if step == 7:
        same = example["key_sender"] == example["key_receiver"]
        layout.addWidget(card("Сравнение", "Секреты и ключи совпали" if same else "Ключи различаются",
                              tone="ok" if same else "error"))
    if rsa:
        layout.addWidget(card("Что передано", f"Открытый ключ (n, e) и инкапсулированный c = {x['c']}. "
                              "Сам файл шифрует Магма CBC.", tone="warn"))
    else:
        layout.addWidget(card("Ограничение DH", "Нет аутентификации: посредник может установить отдельный "
                              "секрет с каждой стороной.", tone="warn"))
    layout.addWidget(label(explanation, "muted"))
    layout.addStretch()
    return widget


def hkdf_diagram(sample, stage=2):
    # Связь зон 3/4 и 5: наглядно разобрать путь от секрета обмена до ключа Магмы.
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    ikm, salt, prk, context, key = lesson.hkdf_view(sample)

    flow(layout,
         card("1–2 · Секрет Z → IKM", f"Z = {sample.secret}\nIKM = {hex_line(ikm)}", mono=True,
              tone="secret", detail=f"{len(ikm)} байт big-endian по размеру модуля."),
         card("3 · Открытая соль", hex_lines(salt), mono=True,
              detail="32 байта в контейнере."), linked=False)

    prk_value = hex_lines(prk) if stage >= 1 else "ожидает шага Extract"
    expand_value = "ожидает PRK и шага Expand"
    if stage == 1:
        expand_value = "PRK готов · Expand ещё не выполнен"
    elif stage >= 2:
        info = context.decode().replace("|", "|\u200b")
        expand_value = (f"info = {info}\n"
                       f"T1 = HMAC-SHA-256(PRK, info ‖ 01)\n{hex_lines(key)}\n"
                       "Ключ Магмы · 256 бит")
    flow(layout,
         card("4 · HKDF-Extract → PRK", f"PRK = HMAC-SHA-256(salt, IKM)\n{prk_value}",
              mono=True, tone="secret", active=stage >= 1,
              detail="Extract смешивает входной секрет с открытой солью."),
         card("5 · HKDF-Expand → ключ", expand_value, mono=True, tone="secret", active=stage >= 2,
              detail="info связывает ключ с методом, suite_id и назначением enc."))
    layout.addWidget(label("Итог сверен с derive_key. Одинаковые IKM, соль и info дают одинаковый ключ. "
                           "HKDF не увеличивает энтропию слабого секрета.", "muted"))
    return widget


def padding_diagram(data, *, remove=False, compact=False):
    # Зона 2 — отображение PKCS#7, границ блоков и добавленных/снятых байтов.
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    original, padded = (modes.unpad(data, 8), data) if remove else (data, modes.pad(data, 8))
    count = len(padded) - len(original)
    if remove:
        action, formula = "Проверка и снятие", f"Последний байт = {count:02x} → проверены {count} байт хвоста"
    else:
        action, formula = "Расчёт длины", f"8 − ({len(original)} mod 8) = {count}"
    layout.addWidget(card(action, formula, active=True))
    blocks = [padded[i:i + 8] for i in range(0, len(padded), 8)]
    visible = list(range(len(blocks))) if len(blocks) <= 3 else [0, None, len(blocks) - 2, len(blocks) - 1]
    if compact:
        visible = [len(blocks) - 1]
    for block_index in visible:
        if block_index is None:
            layout.addWidget(label(f"… пропущено блоков: {len(blocks) - 3} …", "muted"))
            continue
        values = blocks[block_index]
        padding_count = max(0, len(values) - max(0, len(original) - block_index * 8))
        layout.addWidget(ByteBlockWidget(block_index + 1, values, padding_count))
    layout.addWidget(label("Легенда: данные · подчёркнутые байты — дополнение PKCS#7.", "muted"))
    if remove:
        layout.addWidget(card("После снятия", f"{len(original)} байт · хвост: {hex_line(original[-8:])}",
                              mono=True, tone="ok"))
    layout.addWidget(label("При кратной длине добавляется полный блок 08. Набивка не подтверждает подлинность.",
                           "muted"))
    return widget
