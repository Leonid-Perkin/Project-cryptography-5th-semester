"""Проверка основных действий Qt без подключения к экрану."""
# ============================================================
# Общие GUI-проверки зон 1–5: отображение трасс, навигация
# и взаимодействие экранов с учебным криптографическим ядром.
# ============================================================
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
from gui.widgets import ByteBlockWidget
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
    # Интеграционная проверка зон 1–5: GUI проходит файловый цикл и открывает трассы.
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
    c1 = next(item for item in diagram.view.scene().items() if isinstance(item, NodeItem) and item.title == "Выход C1")
    assert c1.value == "ожидает шага"
    diagram.open_chain_block(0)
    assert "пока не получен" in diagram.xor_detail.toPlainText()
    diagram.steps.select(2)
    c1 = next(item for item in diagram.view.scene().items() if isinstance(item, NodeItem) and item.title == "Выход C1")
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
    assert window.defense.cycle.steps.choice.count() == 8
    window.defense.cycle.steps.select(5)
    stage = window.defense.cycle.indices[window.defense.cycle.steps.index]
    window.defense.depth.setCurrentIndex(1)
    assert window.defense.cycle.indices[window.defense.cycle.steps.index] == stage
    assert window.defense.cycle.steps.choice.count() == 12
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
    # Зоны 3 и 4 — сверка встроенных примеров RSA-KEM и DH с расчётом ядра.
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


@pytest.mark.parametrize("data", [b"", b"A", b"A" * 7, b"A" * 8, b"A" * 9, b"A" * 11,
                                  "Учебное сообщение".encode() * 5])
def test_padding_diagram_shows_complete_blocks(app, data):
    from core.modes import pad

    padded = pad(data, 8)
    for remove in (False, True):
        diagram = padding_diagram(padded if remove else data, remove=remove)
        diagram.resize(750, 540)
        diagram.show()
        app.processEvents()
        blocks = diagram.findChildren(ByteBlockWidget)
        if len(padded) <= 24:
            assert b"".join(block.data for block in blocks) == padded
        last = blocks[-1]
        assert last.data == padded[-8:]
        assert last.padding_positions == tuple(range(8 - padded[-1], 8))
        assert bytes(int(cell.text(), 16) for cell in last.cells) == padded[-8:]
        assert all(cell.isVisible() and last.rect().contains(cell.geometry()) for cell in last.cells)
        diagram.close()


def test_shared_session_cbc_navigation_and_defense_depth(app, tmp_path: Path):
    # Связь зон 1–5 — общий сеанс, переход CBC → Магма и возврат к прежнему шагу.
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


def test_defense_geometry_and_trace_navigation(app, tmp_path):
    from gui.graph import DiagramView

    window = MainWindow(QSettings(str(tmp_path / "geometry.ini"), QSettings.Format.IniFormat))
    window.resize(1920, 1080)
    window.show()
    window.show_defense(0)
    QTest.qWait(20)
    defense = window.defense
    assert defense.width() >= defense.parentWidget().width() * .9
    initial_width = defense.width()
    window.resize(1024, 768)
    QTest.qWait(20)
    assert defense.width() < initial_width
    assert defense.width() >= defense.parentWidget().width() * .9

    session = window.session_for("Общее сообщение", "rsa-kem")
    assert window.session_for() is session
    window.show_defense(0)
    cycle = defense.cycle
    cycle.steps.select(cycle.indices.index(4))
    cbc = cycle.algorithm
    assert cbc.steps.isHidden()
    assert sum(button.isVisible() and button.text() == "Далее" for button in defense.findChildren(QPushButton)) == 1
    defense.next.click()
    assert cycle.algorithm is cbc and cbc.step == 1
    defense.next.click()
    assert cbc.step == 2 and cbc.sample is session.lesson()
    defense.play()
    cbc.open_magma()
    assert not defense.timer.isActive()
    assert window.magma_inputs[0].text() == cbc.events[0][2].hex()
    window.return_to_cbc()
    assert window.pages.currentWidget() is window.routes["defense"]
    assert cycle.algorithm is cbc and cbc.step == 2
    defense.next.click()
    assert cycle.internal_step == 3
    defense.back.click()
    assert cycle.algorithm.step == 2
    window.toggle_full_screen()
    QTest.qWait(20)
    assert window.sidebar.isHidden() and cycle.internal_step == 2
    window.exit_full_screen()
    QTest.qWait(20)
    assert window.size().toTuple() == (1024, 768)
    window.open("cbc")
    window.cbc_inputs[1].setCurrentIndex(1)
    assert window.cbc_diagram.sample is window.session_for().lesson("dh")
    assert window.session_for().data == session.data

    view = window.routes["cbc"].findChild(DiagramView)
    QTest.qWait(20)
    assert view.transform().m11() >= .88
    assert view.sceneRect().contains(view.scene().itemsBoundingRect())
    view.zoom(1.25)
    window.cbc_diagram.steps.select(2)
    assert view.transform().m11() == 1.25
    node = next(item for item in view.scene().items() if isinstance(item, NodeItem) and item.step == 0)
    height = node.rect.height()
    window.scale_ui(18)
    node = next(item for item in view.scene().items() if isinstance(item, NodeItem) and item.step == 0)
    assert node.rect.height() > height
    assert node.rect.height() >= sum(metric.lineSpacing() for metric in node.metrics)
    assert node.rect.width() >= max(metric.horizontalAdvance(line) for metric, line in zip(node.metrics, node.lines))
    window.open_kdf(1)
    app.processEvents()
    assert window.routes["kdf"].horizontalScrollBar().maximum() == 0
    settings_font = window.font_size
    for _ in range(2):
        window.toggle_full_screen()
        window.exit_full_screen()
    assert app.font().pointSize() == settings_font
    window.close()


@pytest.mark.parametrize("mechanism", [0, 1])
@pytest.mark.parametrize("reverse", [False, True])
def test_defense_cbc_returns_to_same_block(app, tmp_path, mechanism, reverse):
    # Связь зон 2 и 1 — CBC открывает фактический блок Магмы и возвращается на прежнюю позицию.
    window = MainWindow(QSettings(str(tmp_path / "return.ini"), QSettings.Format.IniFormat))
    window.show()
    window.show_defense(mechanism)
    window.toggle_full_screen()
    defense = window.defense
    cycle = defense.cycle
    position = cycle.indices.index(9 if reverse else 4)
    cycle.steps.select(position)
    cbc = cycle.algorithm
    cbc.block_choice.setCurrentIndex(len(cbc.events) - 1)
    defense.step(1)
    if not reverse:
        defense.step(1)
    step = cbc.step
    cbc.open_magma()
    assert window.magma.reverse == reverse
    assert window.isFullScreen()
    window.return_to_cbc()
    assert window.pages.currentWidget() is window.routes["defense"]
    assert cycle.steps.index == position
    assert cycle.algorithm is cbc and cbc.step == step
    assert cbc.block_choice.currentIndex() == len(cbc.events) - 1
    assert cbc.sample is defense.sample
    window.exit_full_screen()
    window.close()
