"""Окно CryptoLab: маршруты, файловые операции и фоновое выполнение."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSettings, QSize, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QFont, QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPlainTextEdit, QSpinBox, QStackedWidget,
    QTabWidget, QVBoxLayout, QWidget,
)

from core import container, modes, pipeline
from . import lesson, theme
from .checks import ChecksPanel
from .defense import Cycle, Defense, scroll
from .diagrams import CBC, DH_STAGES, Feistel, RSA_STAGES, exchange_diagram, hkdf_diagram, padding_diagram
from .experiments import Experiment
from .widgets import Steps, button, card, delete_children, flow, label, row, text_box

NAV = (
    ("Проект", (("overview", "Обзор", "home"), ("encrypt", "Шифрование", "lock"),
                ("decrypt", "Расшифрование", "unlock"))),
    ("Алгоритмы", (("magma", "Магма", "round"), ("cbc", "CBC", "chain"), ("rsa", "RSA-KEM", "key"),
                  ("dh", "Диффи — Хеллман", "exchange"), ("kdf", "HKDF и PKCS#7", "derive"))),
    ("Лаборатория", (("research", "Исследование CBC", "chart"), ("checks", "Проверки", "test"))),
    ("Демонстрация", (("defense", "Режим защиты", "play"),)),
)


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


def json_preview(value):
    public = dict(value)
    encrypted = public["ciphertext"]
    if len(encrypted) > 160:
        public["ciphertext"] = f"{encrypted[:160]}… ({len(encrypted) // 2} байт)"
    return json.dumps(public, ensure_ascii=False, indent=2)


class MainWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.setWindowTitle("CryptoLab — Магма CBC")
        self.resize(1280, 770)
        self.setMinimumSize(780, 530)
        self.settings = settings if settings is not None else QSettings("CryptoLab", "MagmaCBC")
        self.dark = self.settings.value("dark", True, type=bool)
        self.animations = self.settings.value("animations", True, type=bool)
        self.font_size = max(9, min(18, self.settings.value("scale", 11, type=int)))
        self.jobs = {}
        self.pool = QThreadPool(self)
        self.routes, self.nav_buttons = {}, {}

        root = QWidget(objectName="shell")
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.sidebar = QFrame(objectName="sidebar")
        self.sidebar.setFixedWidth(224)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(16, 12, 12, 12)
        side.setSpacing(4)
        side.addWidget(label("CryptoLab", "brand"))
        side.addWidget(label("МАГМА CBC  /  № 02", "eyebrow"))
        nav_shell = QWidget()
        nav_layout = QVBoxLayout(nav_shell)
        nav_layout.setContentsMargins(0, 4, 0, 0)
        nav_layout.setSpacing(1)
        self.navigation = QButtonGroup(self)
        for group, routes in NAV:
            nav_layout.addWidget(label(group.upper(), "group"))
            for key, name, symbol in routes:
                item = button(name, lambda checked=False, route=key: self.open(route))
                item.setCheckable(True)
                item.setObjectName("nav")
                item.setProperty("defense", key == "defense")
                item.setIconSize(QSize(18, 18))
                self.navigation.addButton(item)
                self.nav_buttons[key] = (item, symbol)
                nav_layout.addWidget(item)
        nav_layout.addStretch()
        side.addWidget(scroll(nav_shell), 1)
        zoom = QSpinBox()
        zoom.setRange(9, 18)
        zoom.setValue(self.font_size)
        zoom.setSuffix(" pt")
        zoom.valueChanged.connect(self.scale_ui)
        row(side, button("Тема", self.toggle_theme), zoom)
        motion = QCheckBox("Анимации передачи")
        motion.setChecked(self.animations)
        motion.toggled.connect(self.set_animations)
        side.addWidget(motion)
        shell.addWidget(self.sidebar)
        self.pages = QStackedWidget()
        shell.addWidget(self.pages, 1)

        self.overview()
        self.file_page(encrypt=True)
        self.file_page(encrypt=False)
        self.magma_page()
        self.cbc_page()
        self.exchange_page("rsa-kem")
        self.exchange_page("dh")
        self.kdf_page()
        self.page("research", "Исследование CBC",
                  "Синтетические данные · фиксированный тестовый ключ и IV.").addWidget(Experiment(self))
        checks = self.page("checks", "Проверки", "Запуск pytest в дочернем процессе выбранного Python.")
        checks.addWidget(ChecksPanel(self))
        defense = self.page("defense", "Режим защиты", "Интерактивная демонстрация · учебные данные.", fixed=True)
        self.defense = Defense(self)
        defense.addWidget(self.defense, 1)
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_full_screen)
        QShortcut(QKeySequence("Escape"), self, activated=self.exit_full_screen)
        self.open("overview")
        self.scale_ui(self.font_size)

    def open(self, key):
        self.pages.setCurrentWidget(self.routes[key])
        self.nav_buttons[key][0].setChecked(True)
        if self.isFullScreen():
            self.sidebar.setVisible(key != "defense")

    def show_defense(self, index):
        self.open("defense")
        self.defense.launch(index)

    def toggle_full_screen(self):
        if self.isFullScreen():
            self.exit_full_screen()
        else:
            self.sidebar.setVisible(self.pages.currentWidget() is not self.routes["defense"])
            self.showFullScreen()

    def exit_full_screen(self):
        if self.isFullScreen():
            self.sidebar.show()
            self.showNormal()

    def scale_ui(self, size):
        self.font_size = size
        self.settings.setValue("scale", size)
        font = QFont(QApplication.font().family(), size)
        QApplication.setFont(font)
        self.setFont(font)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setPointSize(size)
        for widget in self.findChildren(QPlainTextEdit):
            widget.setFont(mono)
        for widget in self.findChildren(QLabel):
            if widget.font().fixedPitch():
                widget.setFont(mono)
        self.apply_theme()

    def set_animations(self, checked):
        self.animations = checked
        self.settings.setValue("animations", checked)
        if not checked:
            from PySide6.QtCore import QVariantAnimation
            for animation in self.findChildren(QVariantAnimation):
                animation.stop()

    def toggle_theme(self):
        self.dark = not self.dark
        self.settings.setValue("dark", self.dark)
        self.apply_theme()

    def apply_theme(self):
        colors = theme.DARK if self.dark else theme.LIGHT
        theme.apply(self, colors, self.font_size)
        for item, symbol in self.nav_buttons.values():
            item.setIcon(theme.icon(symbol, colors["accent"]))

    def page(self, key, title, description, *, fixed=False):
        content = QWidget(objectName="page")
        root = content if fixed else scroll(content)
        self.routes[key] = root
        self.pages.addWidget(root)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(10)
        if not fixed:
            layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(label("КРИПТОГРАФИЧЕСКАЯ ЛАБОРАТОРИЯ", "eyebrow"))
        layout.addWidget(label(title, "heading"))
        layout.addWidget(label(description, "muted"))
        return layout

    def work(self, name, action, status, job, show):
        action.setEnabled(False)
        status.setText("Выполняется…")
        worker = Worker(name, job)
        self.jobs[name] = (worker, action, status, show)
        worker.signals.finished.connect(self.finished, Qt.ConnectionType.QueuedConnection)
        self.pool.start(worker)

    @Slot(str, object, str)
    def finished(self, name, result, error):
        _, action, status, show = self.jobs.pop(name)
        action.setEnabled(True)
        if error:
            status.setText(f"Ошибка: {error}")
        else:
            status.setText(show(result))

    def overview(self):
        layout = self.page("overview", "Магма CBC", "КТ2 · вариант 02. Проследите путь байтов от сообщения до восстановления.")
        tiles = QGridLayout()
        for index, (title, value, detail) in enumerate((
                ("Магма", "256 бит", "Ключ блочного шифра"),
                ("CBC", "64 бита", "Блок и вектор IV"),
                ("Фейстель", "32 раунда", "Последний — без перестановки"),
                ("HKDF-SHA-256", "Extract → Expand", "Выработка ключа"),
                ("RSA-KEM", "Инкапсуляция", "Отправитель и получатель"),
                ("Диффи — Хеллман", "Обмен A и B", "Независимые общие секреты"))):
            tiles.addWidget(card(title, value, detail=detail), index // 3, index % 3)
        layout.addLayout(tiles)
        layout.addWidget(label("МАРШРУТ ДАННЫХ · НАЖМИТЕ НА ЭТАП", "eyebrow"))

        def link(title, route):
            return button(title, lambda: self.open(route))
        flow(layout, link("01 · Сообщение", "encrypt"), link("02 · Общий секрет", "rsa"),
             button("03 · HKDF", lambda: self.open_kdf(0)), button("04 · PKCS#7", lambda: self.open_kdf(1)))
        layout.addWidget(label("↓  Дополненные блоки и ключ передаются в Магму CBC", "muted"))
        flow(layout, link("05 · Магма CBC", "cbc"), link("06 · Контейнер", "encrypt"),
             link("07 · Восстановление", "decrypt"))
        layout.addWidget(card("Демонстрация", "Готовые сообщения и реальные вычисления; файлы создаются автоматически."))
        row(layout, button("Показ RSA-KEM", lambda: self.show_defense(0), primary=True),
            button("Показ DH", lambda: self.show_defense(1)), button("Опыт CBC", lambda: self.show_defense(2)))
        layout.addWidget(label("Учебные параметры. CBC без MAC не проверяет целостность; DH без аутентификации не "
                               "подтверждает личность другой стороны.", "muted"))

    def file_page(self, *, encrypt):
        title = "Шифрование" if encrypt else "Расшифрование"
        route = "encrypt" if encrypt else "decrypt"
        layout = self.page(route, title, "Работа с файлами или пошаговый разбор короткого учебного сообщения.")
        tabs = QTabWidget()
        layout.addWidget(tabs)
        files = QWidget()
        file_layout = QVBoxLayout(files)
        tabs.addTab(files, "Файловый цикл")
        form = QFormLayout()
        file_layout.addWidget(label("01 · ВХОДНЫЕ ДАННЫЕ", "eyebrow"))
        file_layout.addLayout(form)
        method = QComboBox()
        method.addItems(["RSA-KEM", "Диффи — Хеллман"])
        if encrypt:
            form.addRow("Способ получения секрета", method)

        def path_field(key, name, save=False, suffix=""):
            field = QLineEdit(objectName=key)

            def choose():
                dialog = QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName
                chosen, _ = dialog(self, name, field.text() or suffix)
                if chosen:
                    field.setText(chosen)
            line = QHBoxLayout()
            line.addWidget(field)
            line.addWidget(button("Выбрать…", choose))
            form.addRow(name, line)
            return field

        source = path_field("file-source", "Исходный файл" if encrypt else "Контейнер")
        params = path_field("file-params", "Параметры (необязательно)" if encrypt else "Закрытые параметры")
        target = path_field("file-target", "Сохранить контейнер" if encrypt else "Сохранить результат",
                            True, "message.kt2.json" if encrypt else "")
        extra = path_field("file-extra", "Сохранить закрытые параметры" if encrypt else "Исходный файл для сравнения",
                           encrypt, "receiver.kt2-private" if encrypt else "")
        if encrypt:
            file_layout.addWidget(label("Можно загрузить закрытые параметры RSA либо JSON группы DH с p и g.", "muted"))
        action = button("Зашифровать" if encrypt else "Расшифровать", primary=True)
        row(file_layout, action)
        file_layout.addWidget(label("02 · ПРОЦЕСС", "eyebrow"))
        flow(file_layout, card("Вход", "Файл и способ обмена" if encrypt else "Контейнер и параметры"),
             card("Операции", "Секрет → HKDF → PKCS#7 → CBC" if encrypt else "Секрет → HKDF → CBC → PKCS#7"),
             card("Выход", "Открытый JSON" if encrypt else "Восстановленные байты"))
        status = label("Ожидает запуска.", "eyebrow")
        file_layout.addWidget(label("03 · РЕЗУЛЬТАТ", "eyebrow"))
        file_layout.addWidget(status)
        output = text_box()
        file_layout.addWidget(output)

        def execute():
            paths = [Path(edit.text().strip()) if edit.text().strip() else None for edit in
                     (source, params, target, extra)]
            src, key, out, additional = paths
            if src is None or out is None or (additional is None if encrypt else key is None):
                status.setText("Укажите обязательные пути.")
                return
            output.clear()
            selected = container.METHODS[method.currentIndex()]

            def work():
                if encrypt:
                    return pipeline.encrypt_file(src, out, additional, selected, parameters_path=key)
                return pipeline.decrypt_file(src, key, out, original=additional)

            def show(result):
                if encrypt:
                    output.setPlainText(json_preview(result))
                    return "Ключи совпали; контейнер сохранён."
                output.setPlainText(f"Восстановленный файл: {out}\n"
                                    "Корректность дополнения не доказывает подлинность данных.")
                return {True: "Побайтное совпадение подтверждено.",
                        False: "Восстановленные байты отличаются от исходных.",
                        None: "Файл сохранён. Сравнение не выполнялось."}[result]
            self.work(route, action, status, work, show)
        action.clicked.connect(execute)

        lab = QWidget()
        learning = QVBoxLayout(lab)
        tabs.addTab(lab, "Учебный текст · шаги")
        message = QLineEdit(lesson.MESSAGE)
        message.setPlaceholderText("Короткое сообщение до 256 байт UTF-8")
        selection = QComboBox()
        selection.addItems(["RSA-KEM", "Диффи — Хеллман"])
        row(learning, label("01 · Вход", "eyebrow"), selection)
        learning.addWidget(message)
        learning.addWidget(label("Синтетический режим: не вводите реальные секреты или приватные сообщения.", "muted"))
        phase = label("", "eyebrow")
        indices = tuple(range(7)) if encrypt else tuple(range(7, 12))
        cycle = Cycle(self, indices)
        cycle.setMinimumHeight(420)

        def prepare(finish=False):
            try:
                sample = lesson.build(container.METHODS[selection.currentIndex()], message.text())
            except ValueError as error:
                phase.setText(str(error))
                return
            cycle.load(sample)
            if finish:
                cycle.finish()
            phase.setText(f"02 · Процесс / 03 · Результат   ·   исходные данные: {len(sample.data)} байт UTF-8.")
        row(learning, button("Начать по шагам", prepare, primary=True),
            button("Выполнить весь процесс", lambda: prepare(True)))
        learning.addWidget(phase)
        learning.addWidget(cycle)
        prepare()

    def magma_page(self):
        layout = self.page("magma", "Сеть Фейстеля", "Магма · трасса реальных раундов. Лишь учебные блоки и ключи.")
        block, key = QLineEdit(lesson.VECTOR_BLOCK), QLineEdit(lesson.VECTOR_KEY)
        direction = QComboBox()
        direction.addItems(["Шифрование · K1 → K32", "Расшифрование · K32 → K1"])
        block.setAccessibleName("Блок HEX")
        key.setAccessibleName("Учебный ключ HEX")
        inputs = row(layout, label("Блок HEX"), block, label("Учебный ключ HEX"), key)
        inputs.setStretch(3, 1)
        status = label("", "eyebrow")
        self.magma_status = status
        self.magma = Feistel()
        self.magma_inputs = block, key, direction

        def load():
            try:
                data = container.hex_bytes(block.text(), "Блок", 8)
                secret = container.hex_bytes(key.text(), "Ключ", 32)
                result = self.magma.load(data, secret, bool(direction.currentIndex()))
                self.magma.show()
                status.setText("Трасса построена. Итог появится на выходе 32-го раунда.")
                return result
            except ValueError as error:
                status.setText(str(error))
                return None

        def check():
            reverse = bool(direction.currentIndex())
            block.setText(lesson.VECTOR_CIPHER if reverse else lesson.VECTOR_BLOCK)
            key.setText(lesson.VECTOR_KEY)
            result = load()
            expected = lesson.VECTOR_BLOCK if reverse else lesson.VECTOR_CIPHER
            if result is not None and result.hex() == expected:
                status.setText(f"Совпало с эталоном: {result.hex()}.")
            elif result is not None:
                status.setText("Результат не совпал с эталоном.")
        row(layout, direction, button("Построить трассу", load, primary=True), button("Контрольный пример", check))
        layout.addWidget(status)
        layout.addWidget(self.magma)

        def changed():
            self.magma.hide()
            status.setText("Вход изменён. Постройте трассу для новых данных.")

        def flip():
            block.setText(lesson.VECTOR_CIPHER if direction.currentIndex() else lesson.VECTOR_BLOCK)
            load()
        block.textChanged.connect(changed)
        key.textChanged.connect(changed)
        direction.currentIndexChanged.connect(flip)
        load()

    def inspect_round(self, block, key, reverse):
        block_edit, key_edit, direction = self.magma_inputs
        direction.setCurrentIndex(int(reverse))
        block_edit.setText(block.hex())
        key_edit.setText(key.hex())
        self.magma.load(block, key, reverse)
        self.magma.show()
        self.magma_status.setText("Трасса блока из CBC · переходите по раундам и операциям.")
        self.open("magma")

    def cbc_page(self):
        layout = self.page("cbc", "Цепочка CBC", "Разберите, что поступает в XOR и как Cᵢ связывает соседние блоки.")
        direction = QComboBox()
        direction.addItems(["Шифрование", "Расшифрование"])
        message = QLineEdit(lesson.MESSAGE)
        layout.addWidget(message)
        status = label("", "eyebrow")
        diagram = CBC(self.inspect_round)
        current = None

        def render():
            nonlocal current
            try:
                text = message.text()
                if current is None or current.data.decode("utf-8") != text:
                    current = lesson.build("dh", text)
                diagram.load(current, reverse=bool(direction.currentIndex()))
                status.setText("Цепочка готова · переходите по блокам и операциям.")
            except ValueError as error:
                status.setText(str(error))
        row(layout, direction, button("Разобрать блоки", render, primary=True))
        layout.addWidget(status)
        layout.addWidget(diagram)
        direction.currentIndexChanged.connect(render)
        render()

    def exchange_page(self, method):
        rsa = method == "rsa-kem"
        layout = self.page("rsa" if rsa else "dh", "RSA-KEM" if rsa else "Диффи — Хеллман",
                           "Учебная диаграмма двух участников. Открытый канал отделён от секретных данных.")
        steps = Steps(RSA_STAGES if rsa else DH_STAGES, speed=1600)
        canvas = QVBoxLayout()
        model = lesson.build(method)
        states = label("Учебные параметры · шаг 1.", "eyebrow")

        def render(index):
            delete_children(canvas)
            canvas.addWidget(exchange_diagram(model, index, animate=self.animations))
            if index == 7:
                states.setText("Секреты и ключи совпали.")
            else:
                states.setText(f"Учебные параметры · шаг {index+1}.")

        def restart():
            nonlocal model
            model = lesson.build(method)
            steps.rewind()
            render(0)
        row(layout, button("Выполнить учебный обмен", restart, primary=True))
        layout.addWidget(states)
        layout.addWidget(steps)
        layout.addLayout(canvas)
        steps.changed.connect(render)
        render(0)

    def kdf_page(self):
        layout = self.page("kdf", "HKDF и PKCS#7", "Две разные операции: выработка ключа и подготовка последнего блока.")
        tabs = QTabWidget()
        self.kdf_tabs = tabs
        layout.addWidget(tabs)
        key = QWidget()
        form = QVBoxLayout(key)
        tabs.addTab(key, "HKDF-SHA-256")
        method = QComboBox()
        method.addItems(["RSA-KEM", "Диффи — Хеллман"])
        row(form, label("Учебный обмен"), method)
        models = [lesson.build(name) for name in container.METHODS]
        stages = Steps(("Входные данные", "Extract", "Expand"), compact=True)
        form.addWidget(stages)
        diagrams = QVBoxLayout()
        form.addLayout(diagrams)

        def advance(index):
            delete_children(diagrams)
            diagrams.addWidget(hkdf_diagram(models[method.currentIndex()], index))
        stages.changed.connect(advance)
        method.currentIndexChanged.connect(lambda: advance(stages.index))
        advance(0)
        pad = QWidget()
        padding = QVBoxLayout(pad)
        tabs.addTab(pad, "PKCS#7")
        sample = QLineEdit("12345678")
        padding.addWidget(sample)
        direction = QComboBox()
        direction.addItems(["Добавить дополнение", "Снять дополнение"])
        padding.addWidget(direction)
        input_kind = label("Вход: текст UTF-8.", "muted")
        padding.addWidget(input_kind)
        preview = QVBoxLayout()
        padding.addLayout(preview)

        def show():
            delete_children(preview)
            try:
                reverse = bool(direction.currentIndex())
                data = container.hex_bytes(sample.text(), "Дополненные байты") if reverse else sample.text().encode("utf-8")
                preview.addWidget(padding_diagram(data, remove=reverse))
            except ValueError as error:
                preview.addWidget(card("PKCS#7 · данные отклонены", str(error), tone="error"))

        def change():
            reverse = bool(direction.currentIndex())
            sample.setText(modes.pad(b"12345678", 8).hex() if reverse else "12345678")
            input_kind.setText("Вход: HEX без пробелов." if reverse else "Вход: текст UTF-8.")
            show()
        sample.textChanged.connect(show)
        direction.currentIndexChanged.connect(change)
        show()

    def open_kdf(self, index):
        self.kdf_tabs.setCurrentIndex(index)
        self.open("kdf")

    def closeEvent(self, event):
        if self.jobs:
            self.statusBar().showMessage("Дождитесь завершения текущих вычислений.")
            event.ignore()
        else:
            super().closeEvent(event)


def run_app():
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    return app.exec()
