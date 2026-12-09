"""Проверка основных действий Qt без подключения к экрану."""
import os
from pathlib import Path
from subprocess import CompletedProcess

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QLineEdit, QPushButton

from gui import checks, lesson
from gui.diagrams import CBC, padding_diagram
from gui.graph import NodeItem
from gui.experiments import BitGrid, Experiment, frequencies
from gui.main_window import MainWindow
from research.cbc_errors import series


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _activate(window, page, label, expected):
    window.open(page)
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


def test_gui_file_workflow_and_tutorial(app, tmp_path: Path, monkeypatch):
    window = MainWindow(QSettings(str(tmp_path / "view.ini"), QSettings.Format.IniFormat))
    window.resize(1280, 720)
    window.show()
    assert window.pages.count() == 11
    source, box, receiver, output = (tmp_path / name for name in ("in", "box", "key", "out"))
    source.write_bytes(bytes(range(256)))
    for page, paths in [("encrypt", (source, None, box, receiver)), ("decrypt", (box, receiver, output, source))]:
        window.open(page)
        names = ("file-source", "file-params", "file-target", "file-extra")
        for name, path in zip(names, paths):
            field = window.pages.currentWidget().findChild(QLineEdit, name)
            field.setText(str(path) if path else "")
    _activate(window, "encrypt", "Зашифровать", "контейнер сохранён")
    _activate(window, "decrypt", "Расшифровать", "Побайтное совпадение подтверждено")
    assert output.read_bytes() == source.read_bytes()
    _activate(window, "magma", "Контрольный пример", "Пройдите шаги до конца раунда 32")
    assert "4ee901e5c2d8ca3d" not in window.magma_status.text()
    window.magma.slider.setValue(32)
    window.magma.steps.select(5)
    assert "без перестановки" in window.magma.details.toPlainText()
    assert "Совпало с контрольным вектором" in window.magma_status.text()
    assert "4ee901e5c2d8ca3d" in window.magma_status.text()
    _activate(window, "cbc", "Разобрать блоки", "Цепочка готова")
    diagram = window.routes["cbc"].findChild(CBC)
    sample = window.session_for(method="dh").lesson("dh")
    diagram.load(sample)
    c1 = next(item for item in diagram.view.scene().items() if isinstance(item, NodeItem) and item.title == "C1")
    assert c1.value == "ожидает шага"
    diagram.open_chain_block(0)
    assert "пока не получен" in diagram.xor_detail.toPlainText()
    diagram.steps.select(2)
    c1 = next(item for item in diagram.view.scene().items() if isinstance(item, NodeItem) and item.title == "C1")
    assert c1.value == sample.cipher_blocks[0].hex()
    assert "C1 =" in diagram.summary.toPlainText()
    diagram.open_operation("input")
    assert "HEX:" in diagram.xor_detail.toPlainText()
    assert "BIN:" in diagram.xor_detail.toPlainText()
    _activate(window, "rsa", "Выполнить учебный обмен", "d = 2753")
    _activate(window, "dh", "Выполнить учебный обмен", "p = 23, g = 5")
    _activate(window, "research", "Одиночный опыт", "свойство подтверждено")
    experiment = window.routes["research"].findChild(Experiment)
    grid = next(item for item in experiment.findChildren(BitGrid) if item.editable)
    point = grid.area().bottomRight().toPoint()
    point.setX(point.x() - 3)
    point.setY(point.y() - 3)
    QTest.mouseClick(grid, Qt.MouseButton.LeftButton, pos=point)
    assert experiment.trial.bit == 63
    _activate(window, "research", "Серия: 120 опытов", "120/120")
    csv_path = tmp_path / "series.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(csv_path), "CSV"))
    _activate(window, "research", "Экспорт CSV", "Экспортировано опытов: 120")
    assert len(csv_path.read_text(encoding="utf-8").splitlines()) == 511
    _activate(window, "checks", "Запустить проверки", "8/8")
    window.show_defense(0)
    assert window.defense.cycle.steps.choice.count() == 12
    window.defense.cycle.steps.select(6)
    stage = window.defense.cycle.indices[window.defense.cycle.steps.index]
    compact_count = window.defense.cycle.visual.count()
    window.defense.depth.setCurrentIndex(1)
    assert window.defense.cycle.indices[window.defense.cycle.steps.index] == stage
    detailed_count = window.defense.cycle.visual.count()
    assert detailed_count > compact_count
    window.defense.depth.setCurrentIndex(0)
    assert window.defense.cycle.indices[window.defense.cycle.steps.index] == stage
    window.show_defense(1)
    window.defense.depth.setCurrentIndex(1)
    window.defense.step(1)
    assert window.defense.cycle.steps.index == 1
    window.defense.cycle.finish()
    assert window.defense.cycle.header.text() == "Сравнение файлов"
    window.defense.start_show()
    assert window.defense.cycle.steps.index == 0
    QTest.keyClick(window, Qt.Key.Key_F11)
    assert window.isFullScreen() and window.sidebar.isHidden()
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert not window.isFullScreen()
    window.toggle_theme()
    assert app.palette().color(app.palette().ColorRole.Window).name().upper() == "#F1F5FB"
    window.toggle_theme()
    assert app.palette().color(app.palette().ColorRole.Window).name().upper() == "#101722"
    window.scale_ui(16)
    window.resize(1920, 1080)
    window.close()


@pytest.mark.parametrize(
    "method, expected, secret",
    [("rsa-kem", {"n": 3233, "e": 17, "c": 855}, 123), ("dh", {"p": 23, "g": 5, "A": 8, "B": 19}, 2)],
)
def test_real_lesson_values(method, expected, secret):
    sample = lesson.build(method, "12345678")
    assert sample.loaded["exchange"] == expected
    assert sample.example["secret_sender"] == sample.example["secret_receiver"] == secret
    assert sample.padded[-8:] == b"\x08" * 8
    assert sample.encrypted[0][-1] == sample.decrypted[0][0]
    assert sample.restored == sample.data
    assert lesson.hkdf_view(sample)[-1] == sample.key


def test_environment_and_test_failure_are_distinct(monkeypatch):
    test = [("Проверка", "magma_vector")]
    monkeypatch.setattr(checks.subprocess, "run",
                        lambda *args, **kwargs: CompletedProcess([], 1, "", "No module named pytest"))
    assert checks.execute("/test/python", test)[0][1] == "Ошибка окружения"

    responses = iter([CompletedProcess([], 0, "", ""), CompletedProcess([], 1, "AssertionError", "")])
    monkeypatch.setattr(checks.subprocess, "run", lambda *args, **kwargs: next(responses))
    assert checks.execute("/test/python", test)[0][1] == "Тест не пройден"


def test_checks_ignore_missing_saved_python(monkeypatch, tmp_path):
    saved = tmp_path / "python"
    saved.touch()
    monkeypatch.setattr(checks, "has_pytest", lambda python: str(python) == str(saved))
    assert checks.resolve_python(saved) == str(saved)
    assert checks.resolve_python(tmp_path / "gone") == checks.sys.executable
    assert checks.resolve_python(None) == checks.sys.executable


def test_frequency_comes_from_measured_masks():
    cases = [trial for trial in series() if trial.scenario == "IV"]
    values = frequencies(cases, 0)
    assert len(values) == 64
    assert sum(values) == pytest.approx(1.0)
    assert not any(frequencies(cases, 1))


def test_padding_diagram_shows_both_blocks_and_full_padding(app):
    eleven = padding_diagram(b"A" * 11)
    titles = [item.text() for item in eleven.findChildren(QLabel)]
    assert "Блок P1 · данные" in titles
    assert "Блок P2 · дополнение" in titles
    assert titles.count("Данные") == 11
    assert titles.count("PKCS#7") == 5

    empty = padding_diagram(b"")
    assert [item.text() for item in empty.findChildren(QLabel)].count("PKCS#7") == 8
    aligned = padding_diagram(b"12345678")
    assert [item.text() for item in aligned.findChildren(QLabel)].count("PKCS#7") == 8


def test_shared_session_cbc_navigation_and_defense_depth(app, tmp_path: Path):
    window = MainWindow(QSettings(str(tmp_path / "shared.ini"), QSettings.Format.IniFormat))
    window.resize(1280, 720)
    window.show()
    session = window.session_for()
    assert session.lesson("rsa-kem").salt == session.lesson("dh").salt
    assert session.lesson("rsa-kem").iv == session.lesson("dh").iv
    assert session.lesson("rsa-kem").data == session.lesson("dh").data

    window.open("cbc")
    cbc = window.cbc_diagram
    assert cbc.steps.choice.count() == len(cbc.events) * 3
    cbc.steps.select(2)
    assert "C1 =" in cbc.summary.toPlainText()
    expected = cbc.events[0][2]
    cbc.open_magma()
    assert window.pages.currentWidget() is window.routes["magma"]
    assert not window.magma_return.isHidden()
    assert window.magma_inputs[0].text() == expected.hex()
    window.return_to_cbc()
    assert window.pages.currentWidget() is window.routes["cbc"]
    assert cbc.step == 2

    window.show_defense(0)
    window.defense.cycle.steps.select(4)
    stage = window.defense.cycle.indices[4]
    window.defense.depth.setCurrentIndex(1)
    assert window.defense.cycle.indices[window.defense.cycle.steps.index] == stage
    window.defense.depth.setCurrentIndex(0)
    assert window.defense.cycle.indices[window.defense.cycle.steps.index] == stage
    window.close()
