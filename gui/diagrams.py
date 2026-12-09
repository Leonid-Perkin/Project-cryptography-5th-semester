"""Графические разборы настоящих трасс Магмы, CBC, обмена ключами и KDF."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QSlider, QTabWidget, QVBoxLayout, QWidget

from core import modes, magma
from . import lesson
from .graph import DiagramView, add_edge, add_node, scene_for
from .widgets import Arrow, Steps, button, card, delete_children, flow, hex_line, label, row, text_box

OPERATIONS = ("Входные половины", "Сложение", "S-блоки", "Сдвиг", "XOR", "Выход")


class Feistel(QWidget):
    """Интерактивная схема одного раунда по фактической трассе Магмы."""

    progress = Signal(int, int, bytes)

    def __init__(self):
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
                       button("Пред. раунд", lambda: self.slider.setValue(self.slider.value() - 1)),
                       self.slider, button("След. раунд", lambda: self.slider.setValue(self.slider.value() + 1)),
                       button("Раунд 32", lambda: self.slider.setValue(32)))
        controls.setStretch(2, 1)

        self.steps = Steps(OPERATIONS, speed=900, pause_at_end=False)
        layout.addWidget(self.steps)
        self.round_note = label("", "muted")
        layout.addWidget(self.round_note)
        self.scene = scene_for(1080, 520)
        self.view = DiagramView(self.scene)
        layout.addWidget(self.view, 1)

        self.detail_button = button("Подробности операции", self.toggle_details)
        self.detail_hint = label("Нажмите на узел схемы, чтобы увидеть входы, таблицу S-блока или побитовый XOR.", "muted")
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
        self.round_name.setText(
            f"РАУНД {number:02} / 32   ·   K{33 - number if self.reverse else number}   ·   "
            + ("обратный порядок ключей" if self.reverse else "прямой порядок ключей"))
        self.round_note.setText(
            "Последний раунд G*: перестановки половин нет, выход L′‖R′."
            if last else "Обычный раунд: L′ = R, R′ = L ⊕ g(R, K); затем половины переходят в следующий раунд.")
        if self.steps.timer.isActive() and op == len(OPERATIONS) - 1 and index == 31:
            self.steps.pause()

        scene = scene_for(1080, 340)
        self.scene = scene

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
        nodes["L"] = add_node(scene, (10, 6, 200, 45), "Левая половина L", "старшие 4 байта",
                              l_value, tone="open", step=0,
                              callback=lambda *_: self.open_operation(0), detail="L — старшие 32 бита блока.")
        nodes["R"] = add_node(scene, (660, 6, 410, 45), "Правая половина R", "младшие 4 байта",
                              r_value, tone="open", step=0,
                              callback=lambda *_: self.open_operation(0), detail="R — младшие 32 бита блока.")
        nodes["K"] = add_node(scene, (10, 57, 200, 52), "Раундовый ключ",
                              f"K{33 - number if self.reverse else number} из expand_key",
                              k_value, tone="secret", step=0,
                              callback=lambda *_: self.open_operation(0), detail="Ключ берётся из фактического расписания.")
        nodes["add"] = add_node(scene, (660, 57, 410, 52), "Сложение R + Kᵢ", "(R + K) mod 2³²",
                                add_value, tone="calc", step=1,
                                callback=lambda *_: self.open_operation(1),
                                detail="Сложение по модулю 2³², не XOR.")
        for i in range(8):
            nibble = (total >> (4 * i)) & 0xF
            replaced = magma.PI[i][nibble]
            nodes[f"S{i}"] = add_node(
                scene, (25 + i * 129, 120, 122, 44), f"S{i}", f"π′{i}",
                value(2, f"{nibble:x} → {replaced:x}"), tone="calc", step=2,
                callback=lambda *_args, i=i: self.open_operation(2, i),
                detail=f"Подстановка π′{i}: строка таблицы ГОСТ Р 34.12-2015.", compact=True)
        nodes["rol"] = add_node(scene, (660, 179, 410, 45), "Циклический сдвиг ROL₁₁", "влево на 11 бит",
                                rol_value, tone="calc", step=3,
                                callback=lambda *_: self.open_operation(3),
                                detail="Вышедшие старшие биты возвращаются в младшие.")
        nodes["xor"] = add_node(scene, (660, 231, 410, 45), "XOR с левой половиной", "L ⊕ g(R, Kᵢ)",
                                xor_value, tone="calc", step=4,
                                callback=lambda *_: self.open_operation(4),
                                detail="Побитовое сложение по модулю 2.")
        out_l_title = "L′ = L ⊕ g" if last else "L′ = R"
        out_r_title = "R′ = R" if last else "R′ = L ⊕ g"
        nodes["outL"] = add_node(scene, (10, 287, 400, 42), out_l_title,
                                 "без перестановки" if last else "перестановка половин",
                                 out_l_value, tone="ok", step=5,
                                 callback=lambda *_: self.open_operation(5),
                                 detail="Выход раунда; на следующем раунде становится входом.")
        nodes["outR"] = add_node(scene, (660, 287, 410, 42), out_r_title,
                                 "выход раунда", out_r_value, tone="ok", step=5,
                                 callback=lambda *_: self.open_operation(5),
                                 detail="Выход раунда; на следующем раунде становится входом.")

        for key_name, node in nodes.items():
            active, done = state(node.step)
            node.set_state(active=active, done=done or node.step == 0)

        def edge(points, step, label="", tone="open", dashed=False):
            item = add_edge(scene, points, label=label, tone=tone, dashed=dashed)
            item.set_active(op >= step)
            return item

        edge([(865, 51), (865, 57)], 1, "R")
        edge([(210, 83), (660, 83)], 1, "Kᵢ", "secret")
        edge([(865, 109), (865, 116)], 1, "")
        edge([(25, 116), (1050, 116)], 1, "R + Kᵢ")
        for i in range(8):
            x = 25 + i * 129 + 61
            edge([(x, 116), (x, 120)], 2)
        for i in range(8):
            x = 25 + i * 129 + 61
            edge([(x, 164), (x, 168)], 2, "S" if i == 0 else "")
        edge([(25, 168), (1050, 168)], 2, "восемь S-блоков", "calc")
        edge([(865, 168), (865, 179)], 3)
        edge([(865, 224), (865, 231)], 4)
        edge([(4, 28), (4, 253), (660, 253)], 4, "L")
        edge([(865, 276), (865, 287)], 5, "R′")
        if last:
            edge([(1070, 28), (1070, 282), (525, 282), (525, 287)], 5, "R′ = R", "ok", True)
        else:
            edge([(1070, 28), (1070, 282), (410, 282), (410, 287)], 5, "L′ = R", "ok", True)

        self.view.setScene(scene)
        self.view.setSceneRect(scene.sceneRect())
        self.selected_nibble = None
        names = ("Входные половины", "Сложение по модулю 2³²", "S-блоки", "Циклический сдвиг",
                 "XOR с левой половиной", "Выходные половины")
        self.detail_title.setText(names[op])
        self.details.setPlainText(self._details(op, number, left, right, key, total,
                                                substituted, rotated, mixed, new_l, new_r))
        QTimer.singleShot(0, self.view.fit)
        self.progress.emit(number, op, self.result)



class CBC(QWidget):
    """Цепочка CBC по фактической трассе: связи блоков, XOR, Eₖ/Dₖ и выход."""

    def __init__(self, inspect_round):
        super().__init__()
        self.inspect_round = inspect_round
        self.sample = None
        self.events = ()
        self.reverse = False
        self.step = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.steps = Steps(speed=720)
        layout.addWidget(self.steps)
        self.block_label = label("", "eyebrow")
        self.block_choice = QComboBox()
        self.block_choice.setMinimumContentsLength(10)
        block_line = row(layout, self.block_label, self.block_choice)
        block_line.setStretch(0, 1)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        graphic = QWidget()
        self.canvas = QVBoxLayout(graphic)
        self.canvas.setContentsMargins(0, 4, 0, 0)
        self.scene = scene_for(1080, 330)
        self.view = DiagramView(self.scene)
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

    def load(self, sample, *, reverse=False, step=0):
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
        self.step = step
        block, _ = divmod(step, 3)
        self.block_choice.blockSignals(True)
        self.block_choice.setCurrentIndex(block)
        self.block_choice.blockSignals(False)
        self.render(step)

    def _chain_nodes(self, scene, block, phase):
        names = []
        start = max(0, block - 2)
        end = min(len(self.events), start + 5)
        start = max(0, end - 5)
        x = 8
        if start == 0:
            iv = add_node(scene, (x, 6, 86, 44), "IV", "начало", self.sample.iv.hex(),
                          tone="open", step=0, compact=True, detail="IV начинает цепочку CBC.")
            iv.set_state(done=True)
            x += 104
            previous = iv
        else:
            previous = None
            names.append(f"… блоки 1–{start}")
        for index in range(start, end):
            cipher = self.sample.cipher_blocks[index]
            known = self.reverse or index < block or (index == block and phase >= 2)
            shown = cipher.hex() if known else "ожидает шага"
            done = index < block or (index == block and phase >= 2)
            node = add_node(scene, (x, 6, 168, 48), f"C{index + 1}",
                            "текущий блок" if index == block else "шифртекст",
                            shown, tone="ok" if done else "open", step=0,
                            compact=True, callback=lambda *_args, index=index: self.open_chain_block(index),
                            detail=f"C{index + 1} — полный блок 8 байт. Нажмите, чтобы увидеть HEX и BIN.")
            node.set_state(active=index == block, done=done)
            if previous is not None:
                add_edge(scene, [(previous.rect.right(), 28), (x, 28)], tone="open")
            previous = node
            x += 188
        if end < len(self.events):
            names.append(f"блоки {end + 1}–{len(self.events)} …")
        return " · ".join(names)

    def render(self, step=None):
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

        scene = scene_for(1080, 330)
        self.scene = scene
        hidden = self._chain_nodes(scene, block, phase)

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

        if reverse:
            positions = {
                "input": (16, 92, 252, 66),
                "cipher": (336, 92, 226, 66),
                "prev": (16, 196, 252, 66),
                "xor": (648, 140, 236, 74),
                "output": (648, 235, 226, 58),
            }
        else:
            positions = {
                "input": (16, 92, 252, 66),
                "prev": (16, 196, 252, 66),
                "xor": (336, 140, 236, 74),
                "cipher": (648, 92, 226, 66),
                "output": (648, 208, 226, 58),
            }
        nodes = {}
        for name, rect in positions.items():
            value = values[name]
            if not value and states[name] > phase:
                value = pending
            nodes[name] = add_node(scene, rect, titles[name], formulas[name], value,
                                   tone="calc" if name in ("xor", "cipher") else "open",
                                   step=states[name], compact=False,
                                   callback=(lambda *_args, name=name: self.open_operation(name)),
                                   detail=formulas[name])
        for name, node in nodes.items():
            active = phase == states[name]
            done = phase > states[name]
            node.set_state(active=active, done=done or states[name] == 0)

        def edge(start, end, step_value, label=""):
            item = add_edge(scene, [start, end], tone="calc", label=label)
            item.set_active(phase >= step_value)

        if reverse:
            edge((delta(nodes["input"], 1), 125), (nodes["cipher"].rect.left(), 125), 1, "Cᵢ")
            edge((delta(nodes["cipher"], 1), 125), (nodes["xor"].rect.left(), 150), 2, "Dₖ")
            edge((delta(nodes["prev"], 1), 229), (nodes["xor"].rect.left(), 200), 2, "Cᵢ₋₁")
            edge((nodes["xor"].rect.center().x(), nodes["xor"].rect.bottom()),
                 (nodes["output"].rect.center().x(), nodes["output"].rect.top()), 2, "Pᵢ")
        else:
            edge((delta(nodes["input"], 1), 125), (nodes["xor"].rect.left(), 150), 1, "Pᵢ")
            edge((delta(nodes["prev"], 1), 229), (nodes["xor"].rect.left(), 200), 1, "Cᵢ₋₁")
            edge((delta(nodes["xor"], 1), 166), (nodes["cipher"].rect.left(), 125), 2, "XOR")
            edge((nodes["cipher"].rect.center().x(), nodes["cipher"].rect.bottom()),
                 (nodes["output"].rect.center().x(), nodes["output"].rect.top()), 2, "Cᵢ")

        self.view.setScene(scene)
        self.view.setSceneRect(scene.sceneRect())
        self.view.fit()
        QTimer.singleShot(0, self.view.fit)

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
        if hidden:
            text += " " + hidden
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


def delta(node, side):
    return node.rect.right() if side else node.rect.left()


RSA_STAGES = ("Пара ключей", "Передача открытого ключа", "Выбор z", "Инкапсуляция",
              "Передача c", "Восстановление z", "HKDF на двух сторонах", "Сравнение ключей")
DH_STAGES = ("Общие параметры", "Независимые показатели", "Открытые A и B", "Передача A",
             "Передача B", "Независимые секреты", "HKDF на двух сторонах", "Сравнение ключей")


def exchange_diagram(sample, step, *, animate=False, sent_only=False):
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
        channel = "Только открытые A и B · Z остаётся у каждого"
    if step >= 6:
        for side, part in ((left, "sender"), (right, "receiver")):
            key = bytes.fromhex(example[f"key_{part}"])
            side.append(("HKDF · учебный ключ", "\n".join(hex_line(key[i:i+8]) for i in range(0, 32, 8)), "secret"))
    columns = QHBoxLayout()
    for index, (name, values) in enumerate(zip(names, (left, right))):
        if index:
            center = QVBoxLayout()
            center.addStretch()
            center.addWidget(label("ОТКРЫТЫЙ КАНАЛ", "eyebrow"), alignment=Qt.AlignmentFlag.AlignHCenter)
            center.addWidget(label(channel), alignment=Qt.AlignmentFlag.AlignHCenter)
            if direction:
                arrow = Arrow(direction=direction, animate=animate)
                arrow.setFixedHeight(30)
                center.addWidget(arrow)
            center.addStretch()
            columns.addLayout(center, 1)
        side = QVBoxLayout()
        side.addWidget(label(name, "eyebrow"))
        for name, data, tone in values:
            side.addWidget(card(name, data, mono=True, tone=tone))
        side.addStretch()
        columns.addLayout(side, 2)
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
    return widget


def hkdf_diagram(sample, stage=2):
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    ikm, salt, prk, context, key = lesson.hkdf_view(sample)

    inputs = QHBoxLayout()
    data_flow = QHBoxLayout()
    flow(data_flow,
         card("1 · Общий секрет Z", str(sample.secret), tone="secret",
              detail="Учебное десятичное значение. В обычном обмене Z не передаётся."),
         card("2 · IKM · байты big-endian", f"{len(ikm)} байт\n{hex_line(ikm)}", mono=True,
              detail="Длина фиксирована размером модуля."))
    inputs.addLayout(data_flow, 2)
    inputs.addWidget(card("3 · Открытая соль", hex_line(salt), mono=True,
                          detail="32 байта в контейнере; соль не является секретом."), 1)
    layout.addLayout(inputs)

    prk_value = hex_line(prk) if stage >= 1 else "ожидает шага Extract"
    expand_value = "ожидает PRK и шага Expand"
    if stage == 1:
        expand_value = "PRK готов · Expand ещё не выполнен"
    elif stage >= 2:
        expand_value = (f"info = {context.decode()}\n"
                       f"T1 = HMAC-SHA-256(PRK, info ‖ 01)\n{hex_line(key)}\n"
                       "Ключ Магмы · 256 бит")
    flow(layout,
         card("4 · HKDF-Extract → PRK", f"PRK = HMAC-SHA-256(salt, IKM)\n{prk_value}",
              mono=True, tone="secret", active=stage >= 1,
              detail="Extract смешивает входной секрет с открытой солью."),
         card("5 · HKDF-Expand → ключ", expand_value, mono=True, tone="secret", active=stage >= 2,
              detail="info связывает ключ с методом, suite_id и назначением enc."))
    layout.addWidget(label("Одинаковые IKM, соль и info дают одинаковый ключ. KDF меняет формат и длину, "
                            "но не увеличивает энтропию слабого секрета.", "muted"))
    return widget


def padding_diagram(data, *, remove=False):
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    original, padded = (modes.unpad(data, 8), data) if remove else (data, modes.pad(data, 8))
    count = len(padded) - len(original)
    if remove:
        action, formula = "Проверка и снятие", f"Последний байт = {count:02x} → проверены {count} байт хвоста"
    else:
        action, formula = "Расчёт длины", f"8 − ({len(original)} mod 8) = {count}"
    output = "Восстановленный хвост" if remove else "Байты дополнения"
    flow(layout, card("Последний блок" if remove else "Исходный хвост",
                      hex_line(padded[-8:] if remove else original[-8:]), mono=True),
         card(action, formula),
         card(output, hex_line(original[-8:] if remove else padded[-count:]),
              active=True, mono=True, tone="ok"))
    blocks = [padded[i:i + 8] for i in range(0, len(padded), 8)]
    visible = list(range(len(blocks))) if len(blocks) <= 3 else [0, None, len(blocks) - 2, len(blocks) - 1]
    for block_index in visible:
        if block_index is None:
            layout.addWidget(label(f"… пропущено блоков: {len(blocks) - 3} …", "muted"))
            continue
        values = blocks[block_index]
        block_row = QHBoxLayout()
        padding_count = max(0, len(values) - max(0, len(original) - block_index * 8))
        block_row.addWidget(label(f"Блок P{block_index + 1}" +
                                  (" · дополнение" if padding_count else " · данные"), "eyebrow"))
        for offset, value in enumerate(values):
            position = block_index * 8 + offset
            is_padding = position >= len(original)
            block_row.addWidget(card("PKCS#7" if is_padding else "Данные", f"{value:02x}",
                                     mono=True, tone="secret" if is_padding else ""), 1)
        layout.addLayout(block_row)
    layout.addWidget(label("При кратной длине добавляется полный блок 08. Набивка не подтверждает подлинность.",
                           "muted"))
    return widget
