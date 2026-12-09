"""Проверка основных действий Qt без подключения к экрану."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from gui.main_window import MainWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _activate(window, page, label, expected):
    window.navigation.setCurrentRow(page)
    widget = window.pages.currentWidget()
    button = next(item for item in widget.findChildren(QPushButton) if item.text() == label)
    button.click()
    for _ in range(600):
        if not window.jobs:
            break
        QTest.qWait(20)
    assert not window.jobs
    labels = [item.text() for item in widget.findChildren(QLabel)]
    assert any(expected in value for value in labels), labels


def test_gui_file_workflow_and_tutorial(app, tmp_path: Path):
    window = MainWindow()
    window.resize(800, 550)
    window.show()
    assert window.pages.count() == 10
    source, box, receiver, output = (tmp_path / name for name in ("in", "box", "key", "out"))
    source.write_bytes(bytes(range(256)))
    for page, paths in [(1, (source, None, box, receiver)), (2, (box, receiver, output, source))]:
        window.navigation.setCurrentRow(page)
        for field, path in zip(window.pages.currentWidget().findChildren(QLineEdit), paths):
            field.setText(str(path) if path else "")
    _activate(window, 1, "Зашифровать", "контейнер сохранён")
    _activate(window, 2, "Расшифровать", "Побайтное совпадение подтверждено")
    assert output.read_bytes() == source.read_bytes()
    _activate(window, 3, "Контрольный пример", "совпало с эталоном")
    _activate(window, 4, "Разобрать блоки", "Убрано байт PKCS#7")
    _activate(window, 5, "Выполнить учебный обмен", "ключи совпали")
    _activate(window, 6, "Выполнить учебный обмен", "ключи совпали")
    _activate(window, 7, "Одиночный опыт", "свойство подтверждено")
    _activate(window, 7, "Серия: 120 опытов", "120/120")
    _activate(window, 8, "Запустить проверки", "8/8")
    _activate(window, 9, "Выполнить этап", "побайтно")
    window.toggle_theme()
    window.scale_ui(16)
    window.resize(1366, 768)
    window.close()
