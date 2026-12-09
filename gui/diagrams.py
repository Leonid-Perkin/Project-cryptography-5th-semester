"""Графические разборы настоящих трасс Магмы, CBC, обмена ключами и KDF."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSlider, QTabWidget, QVBoxLayout, QWidget

from core import modes
from . import lesson
from .widgets import Arrow, Steps, button, card, delete_children, flow, hex_line, label, row, text_box

OPERATIONS = ("Входные половины", "Сложение", "S-блоки", "Сдвиг", "XOR", "Выход")


class Feistel(QWidget):
    def __init__(self):
        super().__init__()
        self.events = []
        self.reverse = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(1, 32)
        self.slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider.setTickInterval(1)
        self.slider.setToolTip("Выбрать любой из 32 раундов")
        self.round_name = label("", "eyebrow")
        controls = row(layout, self.round_name, button("← Раунд", lambda: self.slider.setValue(self.slider.value() - 1)),
                       self.slider, button("Раунд →", lambda: self.slider.setValue(self.slider.value() + 1)))
        controls.setStretch(2, 1)
        self.steps = Steps(OPERATIONS, speed=650, pause_at_end=False)
        layout.addWidget(self.steps)
        tabs = QTabWidget()
        visual = QWidget()
        self.canvas = QVBoxLayout(visual)
        self.canvas.setContentsMargins(0, 8, 0, 0)
        self.details = text_box()
        tabs.addTab(visual, "Схема раунда")
        tabs.addTab(self.details, "Подробные данные")
        layout.addWidget(tabs)
        self.steps.changed.connect(self.render)
        self.slider.valueChanged.connect(self.render)
        self.steps.timer.timeout.disconnect(self.steps.tick)
        self.steps.timer.timeout.connect(self.tick)
        self.steps.play.clicked.connect(self.restart_finished_playback)
        self.steps.reset.clicked.connect(lambda: self.slider.setValue(1))

    def restart_finished_playback(self):
        if self.steps.timer.isActive() and self.slider.value() == 32 and self.steps.index == len(OPERATIONS) - 1:
            self.steps.select(0)
            self.slider.setValue(1)

    def tick(self):
        if self.steps.index == len(OPERATIONS) - 1 and self.slider.value() < 32:
            self.slider.setValue(self.slider.value() + 1)
            self.steps.select(0)
        else:
            self.steps.tick()

    def load(self, block, key, reverse=False, *, round_number=1, operation=0):
        self.events, self.result = lesson.rounds(block, key, reverse)
        self.reverse = reverse
        self.steps.pause()
        self.slider.setValue(round_number)
        self.steps.select(operation)
        self.render()
        return self.result

    def render(self, *_):
        if not self.events:
            return
        index = self.slider.value() - 1
        number, L, R, K, total, substituted, rotated, mixed, new_l, new_r = self.events[index]
        op = self.steps.index
        if self.steps.timer.isActive() and op == len(OPERATIONS) - 1 and index == 31:
            self.steps.pause()
        self.round_name.setText(f"РАУНД {number:02} / 32   ·   K{33-number if self.reverse else number}   ·   "
                                + ("обратный порядок ключей" if self.reverse else "прямой порядок ключей"))
        strings = [f"L  {L:08x}\nR  {R:08x}\nK  {K:08x}", f"{total:08x}", f"{substituted:08x}",
                   f"{rotated:08x}", f"{mixed:08x}", f"L′  {new_l:08x}\nR′  {new_r:08x}"]
        details = ["K — учебный раундовый ключ", "(R + K) mod 2³²", "8 замен от младшего полубайта",
                   "Циклический сдвиг ROL₁₁", "ROL₁₁ ⊕ L",
                   "G*: без перестановки" if number == 32 else "G: L′ = R; R′ = результат XOR"]
        old_fields = self.events[index - 1][1:] if index else ()
        current_fields = (L, R, K, total, substituted, rotated, mixed, new_l, new_r)
        fields = ((0, 1, 2), (3,), (4,), (5,), (6,), (7, 8))
        delete_children(self.canvas)
        nodes = [
            card(name + ("  · Δ" if op >= step and old_fields and any(
                old_fields[i] != current_fields[i] for i in fields[step]) else ""),
                 strings[step] if op >= step else "ожидает шага", active=op == step,
                 mono=op >= step, detail=details[step], tone="secret" if step == 0 else "")
            for step, name in enumerate(OPERATIONS)
        ]
        flow(self.canvas, *nodes[:3])
        self.canvas.addWidget(label("↓  Выход S-блоков → на вход циклического сдвига", "muted"))
        flow(self.canvas, *nodes[3:])
        if op >= 2:
            boxes = QGridLayout()
            for nibble in range(8):
                old = (total >> (nibble * 4)) & 15
                new = (substituted >> (nibble * 4)) & 15
                boxes.addWidget(card(f"S{nibble}", f"{old:x}→{new:x}", mono=True), 0, nibble)
            self.canvas.addLayout(boxes)
        self.details.setPlainText("\n".join(f"{OPERATIONS[i]} · {details[i]}\n{strings[i]}"
                                              for i in range(op + 1)))
        self.canvas.addStretch()


class CBC(QWidget):
    def __init__(self, inspect_round):
        super().__init__()
        self.inspect_round = inspect_round
        self.sample = None
        self.reverse = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.steps = Steps(speed=720)
        layout.addWidget(self.steps)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        graphic = QWidget()
        self.canvas = QVBoxLayout(graphic)
        self.canvas.setContentsMargins(0, 8, 0, 0)
        self.summary = text_box()
        self.tabs.addTab(graphic, "Цепочка блоков")
        self.tabs.addTab(self.summary, "Подробные данные")
        self.steps.changed.connect(self.render)

    def load(self, sample, *, reverse=False, step=0):
        self.sample, self.reverse = sample, reverse
        self.events = sample.decrypted if reverse else sample.encrypted
        operations = ("Вход", "Магма Dₖ", "XOR и выход") if reverse else ("Вход", "XOR", "Магма Eₖ и выход")
        self.steps.set_names(f"Блок {i + 1} · {operation}" for i in range(len(self.events))
                             for operation in operations)
        self.steps.select(step)

    def render(self, step):
        block, phase = divmod(step, 3)
        incoming, previous, middle, outgoing = self.events[block]
        number = block + 1
        reverse = self.reverse
        chain = "IV" if not block else f"C{block}"
        source, target = ("C", "P") if reverse else ("P", "C")
        delete_children(self.canvas)
        neighbors = []
        if block:
            neighbors.append(card(f"Предыдущий · C{block}", previous.hex(), mono=True))
        else:
            neighbors.append(card("Начало цепочки · IV", previous.hex(), mono=True))
        result_value = outgoing.hex() if not reverse and phase == 2 else (
            incoming.hex() if reverse else "ожидает результата"
        )
        neighbors.append(card(f"Текущий · C{number}", result_value, active=True, mono=True))
        if number < len(self.events):
            neighbors.append(card(f"Следующий · блок {number + 1}",
                                  f"C{number} → вход XOR", detail="Зависимость между блоками"))
        flow(self.canvas, *neighbors)
        self.canvas.addWidget(label(f"↓  {chain} используется в XOR для блока {number}", "muted"))
        first = "Магма Dₖ" if reverse else "XOR"
        last = "XOR" if reverse else "Магма Eₖ"
        flow(self.canvas, card(f"Вход · {source}{number}", incoming.hex(), active=phase == 0, mono=True),
             card(first, middle.hex() if phase >= 1 else "ожидает шага", active=phase == 1, mono=True),
             card(f"{last} → {target}{number}", outgoing.hex() if phase == 2 else "ожидает шага",
                  active=phase == 2, mono=True))
        xor_detail = text_box()
        xor_detail.setMaximumHeight(130)
        xor_detail.hide()
        xor_left = middle if reverse else incoming
        xor_output = outgoing if reverse else middle
        xor_ready = phase >= (2 if reverse else 1)
        magma_ready = phase >= (1 if reverse else 2)

        def explain():
            lines = [("Левый вход", xor_left), (chain, previous), ("XOR", xor_output)]
            xor_detail.setPlainText("\n".join(f"{name:12}  "
                                               + " ".join(f"{byte:08b}" for byte in data)
                                               for name, data in lines))
            xor_detail.setVisible(xor_detail.isHidden())
        xor_button = button("Побитовый XOR", explain)
        xor_button.setEnabled(xor_ready)
        magma_button = button("Открыть раунды Магмы",
                              lambda: self.inspect_round(incoming if reverse else middle, self.sample.key, reverse))
        magma_button.setEnabled(magma_ready)
        row(self.canvas, xor_button, magma_button)
        self.canvas.addWidget(xor_detail)
        padded = len(self.sample.padded) - len(self.sample.data)
        text = f"PKCS#7: дополнение занимает {padded} байт."
        if phase == 2 and number == len(self.events) and reverse:
            text = f"Убрано байт PKCS#7: {padded}. Осталось {len(self.sample.restored)} байт."
        self.canvas.addWidget(label(text, "muted"))
        self.canvas.addStretch()
        values = [f"Блок {number}", f"{source}{number} = {incoming.hex()}", f"{chain} = {previous.hex()}"]
        if phase >= 1:
            values.append(f"{first} = {middle.hex()}")
        if phase == 2:
            values.append(f"{target}{number} = {outgoing.hex()}")
        self.summary.setPlainText("\n".join(values))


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
        if step in (1, 4):
            channel, direction = ((f"(n, e) = ({n}, {e})", "left") if step == 1 else (f"c = {c}", "right"))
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
        if step in (3, 4):
            channel, direction = ((f"A = {A}", "right") if step == 3 else (f"B = {B}", "left"))
        names = ("Алиса", "Боб")
        explanation = "Z не передаётся по каналу. DH без аутентификации не подтверждает личность другой стороны."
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
    layout.addWidget(label(explanation, "muted"))
    return widget


def hkdf_diagram(sample, stage=2):
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    ikm, salt, prk, context, key = lesson.hkdf_view(sample)
    layout.addWidget(card("Вход HKDF", "IKM: " + hex_line(ikm) + "\nОткрытая соль: " + hex_line(salt),
                          mono=True, detail="Секрет сериализован в big-endian по размеру модуля."))
    flow(layout,
         card("Extract · PRK", hex_line(prk) if stage >= 1 else "ожидает шага", active=stage == 1,
              mono=True, tone="secret", detail="HMAC-SHA-256(salt, IKM)"),
         card("Expand · 256 бит", hex_line(key) if stage >= 2 else "ожидает шага", active=stage == 2,
              mono=True, tone="secret", detail=context.decode() + " + байт 01"))
    layout.addWidget(label("Учебный параллельный расчёт. Итог сверяется с неизменённой KDF преподавателя.",
                           "muted"))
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
    output = "Восстановленный хвост" if remove else "Добавлено · учебные байты"
    flow(layout, card("Последний блок" if remove else "Исходный хвост",
                      hex_line(padded[-8:] if remove else original[-8:]), mono=True),
         card(action, formula, detail="В режиме CBC длина блока — 8 байт."),
         card(output, hex_line(original[-8:] if remove else padded[-count:]),
              active=True, mono=True, tone="ok"))
    tiles = QHBoxLayout()
    for index, value in enumerate(padded[-8:]):
        tail = index >= 8 - count
        tiles.addWidget(card("PKCS#7" if tail else "Данные", f"{value:02x}", mono=True, tone="secret" if tail else ""), 1)
    layout.addLayout(tiles)
    layout.addWidget(label("При кратной длине добавляется полный блок 08. Набивка не подтверждает подлинность.",
                           "muted"))
    return widget
