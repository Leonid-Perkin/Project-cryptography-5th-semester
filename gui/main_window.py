"""Окно CryptoLab: маршруты, файловые операции и фоновое выполнение."""
import json
import sys
from dataclasses import dataclass
# ============================================================
# Общая часть GUI: навигация, запуск задач и страницы зон 1–5.
# Назначение модуля:
#   - связывать экраны с учебным сеансом и криптографическим ядром;
#   - обеспечивать файловые действия и переходы между визуализаторами.
# ============================================================
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSettings, QSignalBlocker, QSize, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QFont, QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPlainTextEdit, QSpinBox,
    QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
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


@dataclass(frozen=True)
class MagmaOrigin:
    route: str
    session: lesson.Session
    sample: lesson.Lesson
    step: int
    reverse: bool
    stage: int | None
    detailed: bool
    playing: bool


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
        self.session = None
        self.cbc_diagram = None
        self.magma_origin = None

        root = QWidget(objectName="shell")
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.sidebar = QFrame(objectName="sidebar")
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(16, 12, 12, 12)
        side.setSpacing(4)
        self.brand = label("CryptoLab", "brand")
        self.tagline = label("МАГМА CBC  /  № 02", "eyebrow")
        side.addWidget(self.brand)
        side.addWidget(self.tagline)
        nav_shell = QWidget()
        nav_layout = QVBoxLayout(nav_shell)
        nav_layout.setContentsMargins(0, 4, 0, 0)
        nav_layout.setSpacing(1)
        self.navigation = QButtonGroup(self)
        self.nav_groups = []
        for group, routes in NAV:
            heading = label(group.upper(), "group")
            self.nav_groups.append(heading)
            nav_layout.addWidget(heading)
            for key, name, symbol in routes:
                item = button(name, lambda checked=False, route=key: self.open(route))
                item.setCheckable(True)
                item.setObjectName("nav")
                item.setProperty("defense", key == "defense")
                item.setIconSize(QSize(18, 18))
                item.setAccessibleName(name)
                item.setToolTip(name)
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
        self.ui_zoom = zoom
        self.theme_button = button("Тема", self.toggle_theme)
        side.addWidget(self.theme_button)
        side.addWidget(zoom)
        self.motion = QCheckBox("Анимации передачи")
        self.motion.setAccessibleName("Анимации передачи")
        self.motion.setToolTip(self.motion.accessibleName())
        self.motion.setChecked(self.animations)
        self.motion.toggled.connect(self.set_animations)
        side.addWidget(self.motion)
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
                  "Синтетические сообщения с фиксированными ключом и IV.").addWidget(Experiment(self))
        checks = self.page("checks", "Проверки")
        checks.addWidget(ChecksPanel(self))
        defense = self.page("defense", "Режим защиты", "Встроенные учебные примеры.", fixed=True)
        self.defense = Defense(self)
        defense.addWidget(self.defense, 1)
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_full_screen)
        QShortcut(QKeySequence("Escape"), self, activated=self.exit_full_screen)
        self.open("overview")
        self.scale_ui(self.font_size)

    def session_for(self, message=None, method=None):
        # Зона 5 — получить общий учебный сеанс для выбранных экранов и алгоритмов.
        """Один сеанс для всех страниц: одинаковые сообщение, соль, IV и трассы."""
        data = (self.session.data if self.session else lesson.MESSAGE) if message is None else message
        if isinstance(data, str):
            data = data.encode("utf-8")
        if self.session is None or self.session.data != data:
            active = method or (self.session.active if self.session else "rsa-kem")
            self.session = lesson.build_session(data, active)
        elif method and self.session.active != method:
            self.session = self.session.with_method(method)
        return self.session

    def open(self, key):
        if key == "cbc" and self.cbc_diagram is not None:
            self.sync_cbc()
        self.pages.setCurrentWidget(self.routes[key])
        self.nav_buttons[key][0].setChecked(True)
        if self.isFullScreen():
            self.sidebar.hide()

    def show_defense(self, index):
        self.open("defense")
        self.defense.launch(index)

    def toggle_full_screen(self):
        if self.isFullScreen():
            self.exit_full_screen()
        else:
            self.window_before_fullscreen = self.geometry(), self.isMaximized()
            self.defense.hint.hide()
            self.sidebar.hide()
            self.showFullScreen()
            height = self.screen().geometry().height() if self.screen() else self.height()
            self._apply_font(max(self.font_size, 16 if height >= 900 else 14))

    def exit_full_screen(self):
        if self.isFullScreen():
            geometry, maximized = self.window_before_fullscreen
            self.sidebar.show()
            self.defense.hint.show()
            self.showNormal()
            self._apply_font(self.font_size)
            if maximized:
                self.showMaximized()
            else:
                self.setGeometry(geometry)

    def scale_ui(self, size):
        self.font_size = size
        self.settings.setValue("scale", size)
        self._apply_font(size)

    def _apply_font(self, size):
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
        self.apply_theme(size)
        self.layout_navigation()
        for diagram in (*self.findChildren(CBC), *self.findChildren(Feistel)):
            diagram.render()

    def layout_navigation(self):
        compact = self.width() < 1180 and self.font_size >= 14
        self.brand.setText("CL" if compact else "CryptoLab")
        self.tagline.setHidden(compact)
        self.motion.setText("" if compact else self.motion.accessibleName())
        for heading in self.nav_groups:
            heading.setHidden(compact)
        for item, _ in self.nav_buttons.values():
            item.setText("" if compact else item.accessibleName())
        widest = max(self.theme_button.sizeHint().width(), self.ui_zoom.sizeHint().width(),
                     *(item.sizeHint().width() for item, _ in self.nav_buttons.values()))
        self.sidebar.setFixedWidth(max(96 if compact else 224, widest + 44))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "motion"):
            self.layout_navigation()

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

    def apply_theme(self, size=None):
        colors = theme.DARK if self.dark else theme.LIGHT
        theme.apply(self, colors, size or QApplication.font().pointSize())
        for item, symbol in self.nav_buttons.values():
            item.setIcon(theme.icon(symbol, colors["accent"]))

    def page(self, key, title, description="", *, fixed=False):
        content = QWidget(objectName="page")
        root = content if fixed else scroll(content)
        self.routes[key] = root
        self.pages.addWidget(root)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(10)
        if not fixed:
            layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(label(title, "heading"))
        if description:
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
        layout = self.page("overview", "Магма CBC")
        tiles = QGridLayout()
        for index, (title, value, detail) in enumerate((
                ("Магма", "256 бит", "Ключ блочного шифра"),
                ("CBC", "64 бита", "Блок и вектор IV"),
                ("Сеть Фейстеля", "32 раунда", "В последнем раунде нет перестановки"),
                ("HKDF-SHA-256", "Extract → Expand", "Выработка ключа"),
                ("RSA-KEM", "Инкапсуляция", "Отправитель и получатель"),
                ("Диффи — Хеллман", "Обмен A и B", "Независимые общие секреты"))):
            tiles.addWidget(card(title, value, detail=detail), index // 3, index % 3)
        layout.addLayout(tiles)
        layout.addWidget(label("Маршрут данных", "eyebrow"))

        def link(title, route):
            return button(title, lambda: self.open(route))
        flow(layout, link("01 · Сообщение", "encrypt"), link("02 · Общий секрет", "rsa"),
             button("03 · HKDF", lambda: self.open_kdf(0)), button("04 · PKCS#7", lambda: self.open_kdf(1)))
        layout.addWidget(label("↓  Дополненные блоки и ключ передаются в Магму CBC", "muted"))
        flow(layout, link("05 · Магма CBC", "cbc"), link("06 · Контейнер", "encrypt"),
             link("07 · Восстановление", "decrypt"))
        row(layout, button("Показ RSA-KEM", lambda: self.show_defense(0), primary=True),
            button("Показ DH", lambda: self.show_defense(1)), button("Опыт CBC", lambda: self.show_defense(2)))
        layout.addWidget(label("Учебные параметры. CBC без MAC не проверяет целостность; DH без аутентификации не "
                               "подтверждает личность другой стороны.", "muted"))

    def file_page(self, *, encrypt):
        # Зона 5 — GUI вызывает файловый конвейер; криптографические вычисления остаются в core.
        title = "Шифрование" if encrypt else "Расшифрование"
        route = "encrypt" if encrypt else "decrypt"
        layout = self.page(route, title)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        files = QWidget()
        file_layout = QVBoxLayout(files)
        tabs.addTab(files, "Файловый цикл")
        form = QFormLayout()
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
        flow(file_layout, card("Вход", "Файл и способ обмена" if encrypt else "Контейнер и параметры"),
             card("Операции", "Секрет → HKDF → PKCS#7 → CBC" if encrypt else "Секрет → HKDF → CBC → PKCS#7"),
             card("Выход", "Открытый JSON" if encrypt else "Восстановленные байты"))
        status = label("Ожидает запуска.", "eyebrow")
        file_layout.addWidget(label("Результат", "eyebrow"))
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
        tabs.addTab(lab, "Учебный текст")
        message = QLineEdit(lesson.MESSAGE)
        selection = QComboBox()
        selection.addItems(["RSA-KEM", "Диффи — Хеллман"])
        mechanism = label("Получение секрета")
        mechanism.setBuddy(selection)
        row(learning, mechanism, selection)
        message_label = label("Сообщение (до 256 байт UTF-8)")
        message_label.setBuddy(message)
        learning.addWidget(message_label)
        learning.addWidget(message)
        learning.addWidget(label("Не вводите конфиденциальные данные.", "muted"))
        phase = label("", "eyebrow")
        indices = tuple(range(7)) if encrypt else tuple(range(7, 12))
        cycle = Cycle(self, indices)
        cycle.setMinimumHeight(420)

        def prepare(finish=False):
            try:
                method = container.METHODS[selection.currentIndex()]
                sample = self.session_for(message.text(), method).lesson(method)
            except ValueError as error:
                phase.setText(str(error))
                return
            cycle.load(sample)
            if finish:
                cycle.finish()
            phase.setText(f"Размер сообщения: {len(sample.data)} байт UTF-8.")
        row(learning, button("Начать по шагам", prepare, primary=True),
            button("Выполнить весь процесс", lambda: prepare(True)))
        learning.addWidget(phase)
        learning.addWidget(cycle)
        prepare()

    def magma_page(self):
        # Зона 1 — экран трассировки Магмы и контрольного вектора.
        layout = self.page("magma", "Сеть Фейстеля")
        layout.setAlignment(Qt.AlignmentFlag(0))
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
        self.magma_reference = None
        self.magma.progress.connect(self.magma_progress)
        self.magma_inputs = block, key, direction
        self.magma_return = button("Вернуться к показу", self.return_to_cbc)
        self.magma_return.hide()

        def load():
            self.magma_reference = None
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
            if result is not None:
                expected = bytes.fromhex(lesson.VECTOR_BLOCK if reverse else lesson.VECTOR_CIPHER)
                self.magma_reference = (bytes.fromhex(block.text()), expected, reverse)
                status.setText("Контрольный блок загружен. Пройдите шаги до конца раунда 32 для сравнения.")
        row(layout, direction, button("Построить трассу", load, primary=True), button("Контрольный пример", check))
        row(layout, self.magma_return)
        layout.addWidget(status)
        layout.addWidget(self.magma, 1)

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

    def magma_progress(self, round_number, operation, result):
        finished = round_number == 32 and operation == 5
        if self.magma_reference is None:
            if finished:
                self.magma_status.setText(f"Раунд 32 завершён. Выходной блок: {result.hex()}.")
            else:
                self.magma_status.setText(f"Раунд {round_number}/32 · операция {operation + 1}/6. "
                                          "Выход появится после завершения 32-го раунда.")
            return
        if not finished:
            self.magma_status.setText(f"Контрольный блок загружен · раунд {round_number}/32, "
                                      f"операция {operation + 1}/6. Итог пока не раскрыт.")
            return
        source, expected, reverse = self.magma_reference
        matches = result == expected
        if reverse:
            details = (f"Шифртекст: {source.hex()}  ·  исходный блок: {expected.hex()}  ·  "
                       f"восстановлено: {result.hex()}")
        else:
            details = (f"Исходный блок: {source.hex()}  ·  шифртекст: {result.hex()}  ·  "
                       f"эталон: {expected.hex()}")
        self.magma_status.setText(("Совпало с контрольным вектором. " if matches else
                                   "Не совпало с контрольным вектором. ") + details)

    def inspect_round(self, block, key, reverse, origin=None):
        # Связь зон 2 и 1: передать вход выбранного блока CBC в экран Магмы.
        source = next(name for name, page in self.routes.items() if page is self.pages.currentWidget())
        defense = source == "defense"
        if origin is not None:
            self.magma_origin = MagmaOrigin(source, self.session_for(), *origin,
                                            self.defense.cycle.steps.index if defense else None,
                                            bool(self.defense.depth.currentIndex()) if defense else False,
                                            self.defense.timer.isActive() if defense else self.cbc_diagram.steps.timer.isActive())
        else:
            self.magma_origin = None
        if defense:
            self.defense.pause()
        self.magma_reference = None
        block_edit, key_edit, direction = self.magma_inputs
        with QSignalBlocker(direction):
            direction.setCurrentIndex(int(reverse))
        block_edit.setText(block.hex())
        key_edit.setText(key.hex())
        self.magma.load(block, key, reverse)
        self.magma.show()
        self.magma_status.setText("Фактический вход блочного шифра из цепочки CBC.")
        self.magma_return.setVisible(origin is not None)
        self.open("magma")

    def return_to_cbc(self):
        origin, self.magma_origin = self.magma_origin, None
        if origin is None:
            return
        self.session = origin.session
        self.open(origin.route)
        # Исходный экран остаётся в стеке. Воспроизведение возобновляется только вручную.
        if origin.route == "cbc":
            if self.cbc_diagram.sample is not origin.sample or self.cbc_diagram.reverse != origin.reverse:
                self.cbc_diagram.load(origin.sample, reverse=origin.reverse, step=origin.step)
            else:
                self.cbc_diagram.steps.select(origin.step)
        elif origin.route == "defense":
            defense = self.defense
            cycle = defense.cycle
            if cycle.sample is not origin.sample or cycle.detailed != origin.detailed:
                with QSignalBlocker(defense.scenario), QSignalBlocker(defense.depth):
                    defense.scenario.setCurrentIndex(container.METHODS.index(origin.sample.method))
                    defense.depth.setCurrentIndex(int(origin.detailed))
                defense.sample = origin.sample
                defense.stack.setCurrentWidget(cycle)
                defense.set_depth()
            cycle.steps.select(origin.stage)
            if cycle.algorithm.step != origin.step:
                cycle.algorithm.steps.select(origin.step)
        self.magma_return.hide()

    def sync_cbc(self):
        session = self.session_for()
        if self.cbc_diagram.sample is session.lesson():
            return
        message, method, direction = self.cbc_inputs
        with QSignalBlocker(method):
            method.setCurrentIndex(container.METHODS.index(session.active))
        message.setText(session.data.decode("utf-8"))
        self.cbc_diagram.load(session.lesson(), reverse=bool(direction.currentIndex()))

    def cbc_page(self):
        # Зона 2 — экран цепочного режима CBC и выбора механизма получения ключа.
        layout = self.page("cbc", "Цепочка CBC")
        layout.setAlignment(Qt.AlignmentFlag(0))
        direction = QComboBox()
        direction.addItems(["Шифрование", "Расшифрование"])
        message = QLineEdit(lesson.MESSAGE)
        method = QComboBox(objectName="cbc-method")
        method.addItems(["RSA-KEM", "Диффи — Хеллман"])
        self.cbc_inputs = message, method, direction
        layout.addWidget(message)
        status = label("", "eyebrow")
        diagram = CBC(self.inspect_round)
        self.cbc_diagram = diagram

        def render():
            try:
                session = self.session_for(message.text(), container.METHODS[method.currentIndex()])
                diagram.load(session.lesson(), reverse=bool(direction.currentIndex()))
                status.setText("Цепочка готова. Используется общий учебный сеанс.")
            except ValueError as error:
                status.setText(str(error))
        row(layout, method, direction, button("Разобрать блоки", render, primary=True))
        layout.addWidget(status)
        layout.addWidget(diagram, 1)
        direction.currentIndexChanged.connect(render)
        method.currentIndexChanged.connect(render)
        render()

    def exchange_page(self, method):
        # Зоны 3 и 4 — общая страница отображает RSA-KEM либо обмен DH.
        rsa = method == "rsa-kem"
        layout = self.page("rsa" if rsa else "dh", "RSA-KEM" if rsa else "Диффи — Хеллман",
                           "Учебные параметры.")
        steps = Steps(RSA_STAGES if rsa else DH_STAGES, speed=1600)
        canvas = QVBoxLayout()
        mode = QComboBox()
        mode.addItems(["Контрольный пример", "Случайные параметры"])
        random_sample = {}

        def current():
            if mode.currentIndex() == 0:
                return self.session_for().lesson(method)
            if method not in random_sample:
                random_sample[method] = lesson.random_lesson(method)
            return random_sample[method]

        def render(index):
            delete_children(canvas)
            canvas.addWidget(exchange_diagram(current(), index, animate=self.animations))

        def restart():
            if mode.currentIndex():
                random_sample[method] = lesson.random_lesson(method)
            steps.rewind()
            render(0)
        row(layout, button("Выполнить учебный обмен", restart, primary=True), mode)
        layout.addWidget(steps)
        layout.addLayout(canvas)
        steps.changed.connect(render)
        mode.currentIndexChanged.connect(restart)
        render(0)

    def kdf_page(self):
        # Связь зон 3/4 и 5: показать HKDF; PKCS#7 относится к зоне 2.
        layout = self.page("kdf", "HKDF и PKCS#7")
        tabs = QTabWidget()
        self.kdf_tabs = tabs
        layout.addWidget(tabs)
        key = QWidget()
        form = QVBoxLayout(key)
        form.setAlignment(Qt.AlignmentFlag.AlignTop)
        tabs.addTab(key, "HKDF-SHA-256")
        method = QComboBox()
        method.addItems(["RSA-KEM", "Диффи — Хеллман"])
        row(form, label("Учебный обмен"), method)
        stages = Steps(("Входные данные", "Extract", "Expand и ключ"), compact=True)
        form.addWidget(stages)
        diagrams = QVBoxLayout()
        form.addLayout(diagrams)

        def advance(index):
            delete_children(diagrams)
            sample = self.session_for().lesson(container.METHODS[method.currentIndex()])
            diagrams.addWidget(hkdf_diagram(sample, index))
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
        presets = QHBoxLayout()
        presets.addWidget(label("Примеры длины:", "eyebrow"))
        for size in (0, 1, 7, 8, 9, 11):
            presets.addWidget(button(f"{size} байт", lambda checked=False, size=size: preset(size)))
        presets.addStretch()
        padding.addLayout(presets)
        row(padding, button("Некорректное дополнение", lambda: invalid_padding()))
        preview = QVBoxLayout()
        padding.addLayout(preview)
        padding.addStretch(1)

        def preset(size):
            direction.blockSignals(True)
            direction.setCurrentIndex(0)
            direction.blockSignals(False)
            sample.setText("A" * size)
            input_kind.setText("Вход: текст UTF-8.")
            show()

        def invalid_padding():
            direction.blockSignals(True)
            direction.setCurrentIndex(1)
            direction.blockSignals(False)
            sample.setText((b"1234567" + b"\x02").hex())
            input_kind.setText("Вход: HEX без пробелов.")
            show()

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
