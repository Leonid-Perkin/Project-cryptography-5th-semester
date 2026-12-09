"""Русскоязычный интерфейс КТ2. Вычисления выполняет общее ядро."""
import json
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QBrush, QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListWidget, QMainWindow, QPlainTextEdit, QPushButton, QScrollArea,
    QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from core import container, magma, pipeline
from research import cbc_errors as research

ROOT = Path(__file__).resolve().parents[1]
VECTOR_BLOCK = "fedcba9876543210"
VECTOR_KEY = "ffeeddccbbaa99887766554433221100f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff"
CHECKS = [
    ("Контрольный вектор Магмы", "magma_vector"),
    ("Полный цикл RSA-KEM", "second_process and rsa"),
    ("Полный цикл DH", "second_process and dh"),
    ("Граничные длины", "boundary_roundtrips"),
    ("Двоичные и текстовые данные", "arbitrary_bytes"),
    ("Формат контейнера и параметры", "reject"),
    ("PKCS#7", "pkcs7 or padding"),
    ("Контрольные опыты CBC", "cbc_fault_effects or series_reproducible"),
]


class WorkerSignals(QObject):
    finished = Signal(str, object, str)


class Worker(QRunnable):
    def __init__(self, name, job):
        super().__init__()
        self.name, self.job = name, job
        self.signals = WorkerSignals()

    def run(self):
        try:
            result = self.job()
        except Exception as error:
            self.signals.finished.emit(self.name, None, str(error) or type(error).__name__)
        else:
            self.signals.finished.emit(self.name, result, "")


def text_box() -> QPlainTextEdit:
    box = QPlainTextEdit()
    box.setReadOnly(True)
    box.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    box.setMinimumHeight(155)
    return box


def table(headers: list[str]) -> QTableWidget:
    widget = QTableWidget(0, len(headers))
    widget.setHorizontalHeaderLabels(headers)
    widget.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    widget.setAlternatingRowColors(True)
    widget.verticalHeader().hide()
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    return widget


def fill(widget: QTableWidget, rows):
    rows = list(rows)
    widget.setRowCount(len(rows))
    for index, row in enumerate(rows):
        for column, value in enumerate(row):
            widget.setItem(index, column, QTableWidgetItem(str(value)))


def buttons(layout, *items):
    line = QHBoxLayout()
    for item in items:
        line.addWidget(item)
    line.addStretch()
    layout.addLayout(line)


def paragraph(layout, text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(label)
    return label


def json_preview(value):
    public = dict(value)
    encrypted = public.pop("ciphertext")
    public["ciphertext"] = encrypted if len(encrypted) <= 128 else (
        f"{encrypted[:128]}… ({len(encrypted) // 2} байт)"
    )
    return json.dumps(public, ensure_ascii=False, indent=2)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("КТ2 · Криптография · Вариант 2")
        self.resize(1200, 800)
        self.setMinimumSize(720, 490)
        self.pool = QThreadPool(self)
        self.jobs = {}
        self.dark = False

        root = QWidget()
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        side = QVBoxLayout()
        side.setContentsMargins(14, 16, 8, 12)
        brand = QLabel("МСКЗИ / КТ2")
        brand.setObjectName("brand")
        side.addWidget(brand)
        self.navigation = QListWidget()
        self.navigation.setFixedWidth(184)
        side.addWidget(self.navigation, 1)
        theme = QPushButton("Светлая / тёмная")
        theme.clicked.connect(self.toggle_theme)
        side.addWidget(theme)
        zoom = QSpinBox()
        zoom.setRange(9, 20)
        zoom.setValue(11)
        zoom.setPrefix("Шрифт: ")
        zoom.valueChanged.connect(self.scale_ui)
        side.addWidget(zoom)
        shell.addLayout(side)
        self.pages = QStackedWidget()
        shell.addWidget(self.pages, 1)
        self.navigation.currentRowChanged.connect(self.pages.setCurrentIndex)

        self.overview()
        self.file_page(encrypt=True)
        self.file_page(encrypt=False)
        self.magma_page()
        self.cbc_page()
        self.exchange_page("rsa-kem")
        self.exchange_page("dh")
        self.research_page()
        self.checks_page()
        self.defense_page()
        self.navigation.setCurrentRow(0)
        self.apply_theme()

    def scale_ui(self, size):
        font = QFont(QApplication.font())
        font.setPointSize(size)
        QApplication.setFont(font)
        fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        fixed.setPointSize(size)
        for box in self.findChildren(QPlainTextEdit):
            box.setFont(fixed)

    def toggle_theme(self):
        self.dark = not self.dark
        self.apply_theme()

    def apply_theme(self):
        palette = QPalette()
        colors = {
            "Window": ("#f4f6fb", "#171d29"), "Base": ("#ffffff", "#202939"),
            "AlternateBase": ("#ebf0f9", "#253247"), "Text": ("#19283a", "#eef4ff"),
            "WindowText": ("#19283a", "#eef4ff"), "ButtonText": ("#19283a", "#eef4ff"),
            "Button": ("#e5edfa", "#293b54"), "Highlight": ("#32649f", "#416b9c"),
            "HighlightedText": ("#ffffff", "#ffffff"),
        }
        for role, pair in colors.items():
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(pair[self.dark]))
        QApplication.setPalette(palette)
        self.setStyleSheet("""
            QLabel#brand { font-weight: 700; font-size: 15pt; padding: 5px; }
            QLabel#title { font-weight: 700; font-size: 20pt; }
            QPushButton { padding: 7px 10px; }
            QListWidget::item { padding: 7px; }
        """)

    def page(self, name, description):
        self.navigation.addItem(name)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        scroll.setWidget(page)
        self.pages.addWidget(scroll)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 20, 22, 18)
        title = QLabel(name)
        title.setObjectName("title")
        layout.addWidget(title)
        paragraph(layout, description)
        return layout

    def work(self, name, button, status, job, show):
        button.setEnabled(False)
        status.setText("Выполняется…")
        worker = Worker(name, job)
        self.jobs[name] = (worker, button, status, show)
        worker.signals.finished.connect(self.finished, Qt.ConnectionType.QueuedConnection)
        self.pool.start(worker)

    @Slot(str, object, str)
    def finished(self, name, result, error):
        _, button, status, show = self.jobs.pop(name)
        button.setEnabled(True)
        if error:
            status.setText(f"Ошибка: {error}")
        else:
            status.setText(show(result))

    def overview(self):
        layout = self.page("Обзор проекта", "Вариант № 2 · локальное шифрование файлов · учебная реализация")
        paragraph(layout, "RSA-KEM или Диффи–Хеллман → общий секрет → HKDF-SHA-256 → Магма CBC → контейнер")
        sizes = table(["Параметр", "Размер"])
        fill(sizes, [("Ключ Магмы", "32 байта"), ("Блок и IV", "8 байт"),
                     ("Открытая соль HKDF", "32 байта"), ("Дополнение", "PKCS#7")])
        sizes.setMaximumHeight(165)
        layout.addWidget(sizes)
        paragraph(layout, "RSA-KEM: отправитель выбирает секрет, получатель восстанавливает его закрытым ключом.")
        paragraph(layout, "DH: Алиса и Боб обмениваются открытыми значениями и вычисляют секрет независимо.")
        paragraph(layout, "CBC не проверяет целостность; DH без аутентификации не подтверждает личность. "
                          "Малые параметры RSA и DH предназначены для обучения.")
        layout.addStretch()

    def file_page(self, *, encrypt):
        title = "Шифрование" if encrypt else "Расшифрование"
        layout = self.page(title, "Получение секрета → HKDF-SHA-256 → Магма CBC → "
                           + ("контейнер и параметры получателя." if encrypt else "снятие PKCS#7 и восстановление файла."))
        form = QFormLayout()
        layout.addLayout(form)
        method = QComboBox()
        method.addItems(["RSA-KEM", "Диффи–Хеллман"])
        if encrypt:
            form.addRow("Способ получения секрета", method)

        def path_field(label, save=False, suffix=""):
            field = QLineEdit()
            pick = QPushButton("Выбрать…")
            row = QHBoxLayout()
            row.addWidget(field)
            row.addWidget(pick)
            form.addRow(label, row)

            def choose():
                dialog = QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName
                chosen, _ = dialog(self, label, field.text() or suffix)
                if chosen:
                    field.setText(chosen)
            pick.clicked.connect(choose)
            return field

        source = path_field("Исходный файл" if encrypt else "Контейнер")
        parameters = path_field("Загрузить параметры (необязательно)" if encrypt else "Закрытые параметры")
        target = path_field("Сохранить контейнер" if encrypt else "Сохранить результат",
                            True, "message.kt2.json" if encrypt else "")
        additional = path_field("Сохранить закрытые параметры" if encrypt else "Исходный файл для сравнения",
                                encrypt, "receiver.kt2-private" if encrypt else "")
        if encrypt:
            paragraph(layout, "Без файла параметров программа создаст новые. Для RSA можно загрузить закрытые "
                              "параметры получателя, для DH — JSON с открытыми p и g; показатели будут новыми.")
        run = QPushButton("Зашифровать" if encrypt else "Расшифровать")
        buttons(layout, run)
        status = paragraph(layout, "Ожидает запуска.")
        log = text_box()
        layout.addWidget(log, 1)

        def start():
            raw = [widget.text().strip() for widget in (source, parameters, target, additional)]
            src, params, out, extra = [Path(value) if value else None for value in raw]
            if src is None or out is None or (extra is None if encrypt else params is None):
                status.setText("Укажите обязательные пути.")
                return
            selected = container.METHODS[method.currentIndex()]
            log.clear()
            if encrypt:
                status_message = "Файл прочитан → независимые ключи совпали → PKCS#7 → CBC → контейнер сохранён."

                def job():
                    return pipeline.encrypt_file(src, out, extra, selected, parameters_path=params)

                def show(value):
                    log.setPlainText(json_preview(value))
                    return status_message
            else:
                def job():
                    return pipeline.decrypt_file(src, params, out, original=extra)

                def show(compared):
                    log.setPlainText(
                        "Формат проверен → секрет восстановлен → ключ выработан → CBC → PKCS#7 → файл сохранён."
                    )
                    return {True: "Побайтное совпадение подтверждено.",
                            False: "Восстановленные байты отличаются от исходных.",
                            None: "Файл сохранён. Сравнение не выполнялось."}[compared]
            self.work(title, run, status, job, show)
        run.clicked.connect(start)

    def magma_page(self):
        layout = self.page("Магма", "Учебная трассировка сети Фейстеля. Используйте только тестовый ключ.")
        form = QFormLayout()
        layout.addLayout(form)
        block, key = QLineEdit(VECTOR_BLOCK), QLineEdit(VECTOR_KEY)
        form.addRow("Блок (HEX)", block)
        form.addRow("Ключ (HEX)", key)
        prev, following, all_rounds, vector = [QPushButton(label) for label in
            ("Предыдущий шаг", "Следующий шаг", "Выполнить все раунды", "Контрольный пример")]
        buttons(layout, prev, following, all_rounds, vector)
        status = paragraph(layout, "Ожидает запуска.")
        output = text_box()
        layout.addWidget(output, 1)
        current = 0

        def render(offset=0, full=False, reset=False):
            nonlocal current
            try:
                source = container.hex_bytes(block.text(), "Блок", 8)
                keys = magma.expand_key(container.hex_bytes(key.text(), "Ключ", 32))
                rows = []
                result = magma.feistel(source, keys, trace=lambda *row: rows.append(row))
            except ValueError as error:
                status.setText(str(error))
                output.clear()
                return
            current = 0 if reset else min(31, max(0, current + offset))
            status.setText(f"{'Все раунды' if full else f'Раунд {current + 1} / 32'} · "
                           f"результат: {result.hex()}" + (
                " · совпало с эталоном" if reset and result.hex() == "4ee901e5c2d8ca3d" else ""))
            formatted = []
            for idx, left, right, word, addition, substitution, shift, mixed, new_left, new_right in (
                    rows if full else [rows[current]]):
                formatted.append(
                    f"{idx:02d} • L={left:08x}, R={right:08x}, K={word:08x}\n"
                    f"  (R + K) mod 2³² = {addition:08x}; S-блоки → {substitution:08x}\n"
                    f"  ROL₁₁ → {shift:08x}; XOR с L → {mixed:08x}\n"
                    f"  L′={new_left:08x}, R′={new_right:08x}"
                    + (" (G*: без перестановки)" if idx == 32 else "")
                )
            output.setPlainText("\n\n".join(formatted))

        def load_vector():
            block.setText(VECTOR_BLOCK)
            key.setText(VECTOR_KEY)
            render(reset=True)
        prev.clicked.connect(lambda: render(-1))
        following.clicked.connect(lambda: render(1))
        all_rounds.clicked.connect(lambda: render(full=True))
        vector.clicked.connect(load_vector)
        block.textChanged.connect(lambda: render())
        key.textChanged.connect(lambda: render())
        render()

    def cbc_page(self):
        layout = self.page("CBC", "Учебные значения: Pᵢ ⊕ Cᵢ₋₁ → Eₖ → Cᵢ; Cᵢ → Dₖ → XOR с Cᵢ₋₁ → Pᵢ.")
        source = QLineEdit("Пример блочного сцепления")
        layout.addWidget(source)
        start = QPushButton("Разобрать блоки")
        buttons(layout, start)
        enc = table(["#", "Pᵢ + PKCS#7", "Cᵢ₋₁ / IV", "XOR · вход E", "Выход E · Cᵢ"])
        dec = table(["#", "Cᵢ", "Cᵢ₋₁ / IV", "Выход D", "XOR · Pᵢ с дополнением"])
        tabs = QTabWidget()
        tabs.addTab(enc, "Шифрование")
        tabs.addTab(dec, "Расшифрование")
        layout.addWidget(tabs, 1)
        status = paragraph(layout, "")

        def trace():
            data = source.text().encode()
            if len(data) > 256:
                status.setText("Для визуализации нужно не более 256 байт.")
                return
            forward, backward = [], []
            cipher = pipeline.encrypt_cbc(data, research.TEST_KEY, research.TEST_IV,
                                          trace=lambda *row: forward.append(row))
            plain = pipeline.decrypt_cbc(cipher, research.TEST_KEY, research.TEST_IV,
                                         trace=lambda *row: backward.append(row))
            for widget, rows in ((enc, forward), (dec, backward)):
                fill(widget, [[i, *(value.hex() for value in row)] for i, row in enumerate(rows, 1)])
                for index in range(widget.rowCount()):
                    for column in (1, 2, 4):
                        widget.item(index, column).setBackground(QBrush(QColor("#cfdff9" if column != 2 else "#d7f0e3")))
                        widget.item(index, column).setForeground(QBrush(QColor("#19283a")))
            status.setText(f"Открытый IV: {research.TEST_IV.hex()} · Секрет: тестовый ключ · "
                           f"Промежуточные значения: столбцы XOR и E/D · Убрано байт PKCS#7: {len(cipher)-len(plain)}.")
        start.clicked.connect(trace)
        trace()

    def exchange_page(self, method):
        title = "RSA-KEM" if method == "rsa-kem" else "Диффи–Хеллман"
        layout = self.page(title, "Демонстрационный режим: используются малые числа, секреты явно подписаны.")
        start = QPushButton("Выполнить учебный обмен")
        randomize = QComboBox()
        randomize.addItems(["Контрольные секреты", "Случайные учебные секреты"])
        buttons(layout, randomize, start)
        status = paragraph(layout, "Ожидает запуска.")
        columns = QHBoxLayout()
        first, second = text_box(), text_box()
        columns.addWidget(first)
        columns.addWidget(second)
        layout.addLayout(columns, 1)

        def show(result, random):
            value, example = result
            exchange = value["exchange"]
            if method == "rsa-kem":
                n, e, c = (exchange[name] for name in ("n", "e", "c"))
                origin = "выбрано случайно из 1…n−1" if random else "задано для разбора"
                left = (f"ОТПРАВИТЕЛЬ\nОткрытый ключ (n, e) = ({n}, {e})\n"
                        f"Секрет z = {example['secret_sender']} ({origin})\n"
                        f"c = zᵉ mod n = {c}\nПередаёт c →")
                right = (f"ПОЛУЧАТЕЛЬ\nЗакрытый показатель d = {example['d']} (секрет)\n"
                         f"← Получает c (открыто)\nz = cᵈ mod n = {example['secret_receiver']}")
            else:
                p, g, A, B = (exchange[name] for name in ("p", "g", "A", "B"))
                left = (f"АЛИСА · p={p}, g={g} (открыто)\nСекрет a={example['a']}\n"
                        f"A = gᵃ mod p = {A} →\n← получает B={B}\nZₐ = Bᵃ mod p = {example['secret_sender']}")
                right = (f"БОБ · p={p}, g={g} (открыто)\nСекрет b={example['b']}\n"
                         f"← получает A={A}\nB = gᵇ mod p = {B} →\nZᵦ = Aᵇ mod p = {example['secret_receiver']}")
            first.setPlainText(left + f"\n\nHKDF с открытой солью:\n{value['salt']}\nУчебный ключ:\n{example['key_sender']}")
            second.setPlainText(right + f"\n\nТа же соль из контейнера.\nУчебный ключ:\n{example['key_receiver']}")
            return "Секреты и ключи совпали; файл восстановлен после чтения контейнера."
        def execute():
            random = bool(randomize.currentIndex())
            self.work(method, start, status, lambda: pipeline.demo(method, randomize_example=random),
                      lambda result: show(result, random))
        start.clicked.connect(execute)

    def research_page(self):
        layout = self.page("Исследование CBC", "Только синтетические данные. Каждый опыт начинается "
                           "с исходного сообщения, тестового ключа и IV.")
        cases = QComboBox()
        cases.addItems(research.SCENARIOS)
        bit = QSpinBox()
        bit.setRange(0, 63)
        number = QSpinBox()
        number.setRange(1, 30)
        seed = QSpinBox()
        seed.setRange(0, 2_147_483_647)
        seed.setValue(20261209)
        form = QFormLayout()
        form.addRow("Опыт", cases)
        form.addRow("Бит (0 — старший)", bit)
        form.addRow("Номер синтетического сообщения", number)
        form.addRow("Начальное состояние серии", seed)
        layout.addLayout(form)
        single = QPushButton("Одиночный опыт")
        series_button = QPushButton("Серия: 120 опытов")
        export = QPushButton("Экспорт CSV")
        export.setEnabled(False)
        buttons(layout, single, series_button, export)
        status = paragraph(layout, "Ожидает запуска.")
        tabs = QTabWidget()
        visual = QWidget()
        visual_layout = QVBoxLayout(visual)
        distances = table(["Блок", "Исходный HEX", "Изменённый HEX", "Биты", "Доля"])
        visual_layout.addWidget(distances)
        bits = table(["Блок"] + [str(index) for index in range(64)])
        bits.setToolTip("× — изменённый бит, · — неизменённый. Старший бит слева.")
        visual_layout.addWidget(bits)
        representation = text_box()
        visual_layout.addWidget(representation)
        tabs.addTab(visual, "Блоки, тепловая карта и BIN")
        totals = table(["Опыт", "Блок", "Среднее", "Минимум", "Максимум"])
        tabs.addTab(totals, "Сводная таблица")
        graph = QWidget()
        graph_layout = QVBoxLayout(graph)
        paragraph(graph_layout, "Столбцы — среднее; отрезки — от минимума до максимума.")
        tabs.addTab(graph, "График")
        layout.addWidget(tabs, 1)
        records = []
        canvas = None

        def display_trial(trial):
            distances_rows, bit_rows, lines = [], [], []
            lines.append(f"Вход HEX: {trial.original_input.hex()}\n"
                         f"После изменения HEX: {trial.changed_input.hex()}\n")
            for index, distance in enumerate(trial.distances, 1):
                position = (index - 1) * 8
                old = trial.original[position:position + 8]
                new = trial.changed[position:position + 8]
                before, after = (f"{int.from_bytes(block, 'big'):064b}" for block in (old, new))
                differences = ["×" if a != b else "·" for a, b in zip(before, after)]
                distances_rows.append((index, old.hex(), new.hex(), distance, f"{distance / 64:.1%}"))
                bit_rows.append([index, *differences])
                lines.append(f"Блок {index}\nДо:    {before}\nПосле: {after}")
            fill(distances, distances_rows)
            fill(bits, bit_rows)
            for row, values in enumerate(bit_rows):
                for column, value in enumerate(values[1:], 1):
                    if value == "×":
                        item = bits.item(row, column)
                        item.setBackground(QBrush(QColor("#c44957")))
                        item.setForeground(QBrush(QColor("white")))
            representation.setPlainText("\n".join(lines))
            return f"{research.THEORY[trial.scenario]} Фактически: " + (
                "свойство подтверждено." if trial.matches else "свойство не подтверждено."
            )

        def run_single():
            trial = research.study(research.sample(seed.value(), number.value()),
                                   cases.currentText(), bit.value(), number.value())
            records[:] = [trial]
            export.setEnabled(True)
            status.setText(display_trial(trial))
            tabs.setCurrentIndex(0)

        def show_series(trials):
            nonlocal canvas
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
            from matplotlib.figure import Figure
            records[:] = trials
            export.setEnabled(True)
            fill(totals, [(case, index, f"{average:.2f}", low, high)
                          for case, index, average, low, high in research.summary(trials)])
            if canvas is None:
                canvas = FigureCanvasQTAgg(Figure(figsize=(6, 5), layout="constrained"))
                canvas.setMinimumHeight(420)
                graph_layout.addWidget(canvas)
            research.plot(trials, canvas.figure)
            canvas.draw_idle()
            display_trial(trials[0])
            tabs.setCurrentIndex(1)
            return f"Свойства и контроль подтверждены: {sum(trial.matches for trial in trials)}/{len(trials)}."

        def run_series():
            chosen_seed = seed.value()
            self.work("series", series_button, status, lambda: research.series(chosen_seed), show_series)

        def save():
            name, _ = QFileDialog.getSaveFileName(self, "Экспорт опытов", "trials.csv", "CSV (*.csv)")
            if name:
                try:
                    research.save_csv(records, Path(name))
                except OSError as error:
                    status.setText(f"Ошибка записи: {error}")
                else:
                    status.setText(f"Экспортировано опытов: {len(records)}.")
        single.clicked.connect(run_single)
        series_button.clicked.connect(run_series)
        export.clicked.connect(save)

    def checks_page(self):
        layout = self.page("Проверки", "Здесь показаны результаты текущего запуска. "
                           "Проверки выполняются в отдельном процессе pytest.")
        run = QPushButton("Запустить проверки")
        buttons(layout, run)
        status = paragraph(layout, "Ещё не запускались.")
        output = table(["Проверка", "Статус", "Результат"])
        fill(output, [(name, "Не запущена", "—") for name, _ in CHECKS])
        layout.addWidget(output)
        details = text_box()
        layout.addWidget(details)

        def execute():
            results = []
            for name, selection in CHECKS:
                process = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q", "tests/test_core.py", "-k", selection],
                    cwd=ROOT, capture_output=True, text=True, timeout=30
                )
                results.append((name, process.returncode, process.stdout + process.stderr))
            return results

        def show(results):
            fill(output, [(name, "Пройдена" if code == 0 else "Ошибка",
                           log.strip().splitlines()[-1] if log.strip() else f"Код {code}")
                          for name, code, log in results])
            details.setPlainText("\n\n".join(f"{name}\n{log}" for name, _, log in results))
            return f"Пройдено групп: {sum(code == 0 for _, code, _ in results)}/{len(results)}."
        run.clicked.connect(lambda: self.work("checks", run, status, execute, show))

    def defense_page(self):
        layout = self.page("Режим защиты", "Подготовленные примеры. Малые числа и фиксированные "
                           "параметры используются только для обучения.")
        steps = QListWidget()
        steps.addItems(["1. RSA-KEM — полный цикл", "2. DH — полный цикл",
                        "3. CBC — исследование", "4. Проверки — фактические результаты"])
        steps.setMaximumHeight(145)
        steps.setCurrentRow(0)
        layout.addWidget(steps)
        run = QPushButton("Выполнить этап")
        advance = QPushButton("Следующий этап")
        buttons(layout, run, advance)
        status = paragraph(layout, "Выберите этап. Для двух полных циклов файлы создаются автоматически.")
        output = text_box()
        layout.addWidget(output, 1)

        def choose():
            step = steps.currentRow()
            if step == 2:
                self.navigation.setCurrentRow(7)
                return
            if step == 3:
                self.navigation.setCurrentRow(8)
                return
            method = container.METHODS[step]

            def show(result):
                value, _ = result
                output.setPlainText(json_preview(value))
                return f"{steps.item(step).text()}: ключи совпали, файл прочитан и восстановлен побайтно."
            self.work("defense", run, status, lambda: pipeline.demo(method), show)
        run.clicked.connect(choose)
        advance.clicked.connect(lambda: steps.setCurrentRow((steps.currentRow() + 1) % steps.count()))

    def closeEvent(self, event):
        if self.jobs:
            self.statusBar().showMessage("Дождитесь завершения текущих вычислений.")
            event.ignore()
        else:
            super().closeEvent(event)


def run_app():
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setFont(QFont(app.font().family(), 11))
    window = MainWindow()
    window.show()
    return app.exec()
