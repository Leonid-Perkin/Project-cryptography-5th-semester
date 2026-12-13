"""Исполнение проверок тем же Python или выбранным интерпретатором."""
# ============================================================
# Общая часть проекта — запуск профильных и интеграционных проверок из GUI.
# ============================================================
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from .widgets import button, card, delete_children, label, row, text_box

ROOT = Path(__file__).resolve().parents[1]


def has_pytest(python) -> bool:
    try:
        probe = subprocess.run([str(python), "-c", "import pytest"], cwd=ROOT, capture_output=True,
                               text=True, timeout=12)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def resolve_python(saved=None):
    """Сохраняет выбранный Python, если он существует; иначе ищет рабочий."""
    if saved:
        path = Path(saved)
        if path.is_file() and has_pytest(path):
            return str(path)
    if has_pytest(sys.executable):
        return sys.executable
    try:
        import environment
        prepared = environment._python(environment.environment_path())
        if prepared.is_file() and has_pytest(prepared):
            return str(prepared)
    except (OSError, ValueError):
        pass
    if saved and Path(saved).is_file():
        return str(saved)
    return sys.executable

CHECKS = [
    # Зоны 1–5: короткие проверки ядра и интеграции для страницы «Проверки».
    ("Контрольный вектор Магмы", "magma_vector"),
    ("Полный цикл RSA-KEM", "second_process and rsa"),
    ("Полный цикл DH", "second_process and dh"),
    ("Граничные длины", "boundary_roundtrips"),
    ("Двоичные и текстовые данные", "arbitrary_bytes"),
    ("Формат контейнера и параметры", "reject"),
    ("PKCS#7", "pkcs7 or padding"),
    ("Контрольные опыты CBC", "cbc_fault_effects or series_reproducible"),
]


def execute(python, tests=CHECKS):
    try:
        probe = subprocess.run([python, "-c", "import pytest"], cwd=ROOT, capture_output=True,
                               text=True, timeout=12)
    except (OSError, subprocess.TimeoutExpired) as error:
        return [(name, "Ошибка окружения", str(error)) for name, _ in tests]
    if probe.returncode:
        reason = ("В выбранном Python отсутствует pytest. Выберите интерпретатор venv "
                  "или установите зависимости из requirements.txt.\n" + probe.stderr)
        return [(name, "Ошибка окружения", reason) for name, _ in tests]

    results = []
    for name, selection in tests:
        try:
            process = subprocess.run([python, "-m", "pytest", "-q", "tests/test_core.py", "-k", selection],
                                     cwd=ROOT, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as error:
            results.append((name, "Ошибка окружения", str(error)))
            continue
        outcome = {0: "Пройдена", 1: "Тест не пройден"}.get(process.returncode, "Ошибка окружения")
        # Ошибка сбора или импорта зависимости не является провалом алгоритма.
        if process.returncode == 1 and ("ERROR collecting " in process.stdout
                                        or "ModuleNotFoundError" in process.stdout):
            outcome = "Ошибка окружения"
        results.append((name, outcome, process.stdout + process.stderr))
    return results


class ChecksPanel(QWidget):
    def __init__(self, window, job_name="checks"):
        super().__init__()
        self.window, self.job_name = window, job_name
        self.python = resolve_python(window.settings.value("test_python", None, type=str))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.path = label(self.python, "muted", mono=True)
        layout.addWidget(self.path)
        self.run = button("Запустить проверки", self.start, primary=True)
        self.select_python = button("Выбрать Python…", self.choose)
        row(layout, self.run, self.select_python)
        self.status = label("Ещё не запускались.", "eyebrow")
        layout.addWidget(self.status)
        self.results = QVBoxLayout()
        layout.addLayout(self.results)
        self.details = text_box()
        self.details.hide()
        layout.addWidget(self.details)
        self.show_rows([(name, "Не запускалась", "") for name, _ in CHECKS])

    def choose(self):
        chosen, _ = QFileDialog.getOpenFileName(self, "Выберите исполняемый Python", self.python,
                                               options=QFileDialog.Option.DontResolveSymlinks)
        if chosen:
            self.python = chosen
            self.path.setText(chosen)
            self.window.settings.setValue("test_python", chosen)
            self.status.setText("Ещё не запускались.")
            self.show_rows([(name, "Не запускалась", "") for name, _ in CHECKS])
            self.details.hide()

    def show_rows(self, values):
        delete_children(self.results)
        for offset in range(0, len(values), 2):
            line = QHBoxLayout()
            for name, status, _ in values[offset:offset+2]:
                tone = {"Пройдена": "ok", "Ошибка окружения": "warn", "Тест не пройден": "error"}
                line.addWidget(card(name, status, tone=tone.get(status, "")), 1)
            self.results.addLayout(line)

    def start(self):
        python = self.python
        self.show_rows([(name, "Выполняется", "") for name, _ in CHECKS])
        self.details.hide()
        self.select_python.setEnabled(False)
        self.window.work(self.job_name, self.run, self.status, lambda: execute(python), self.show_result)

    def show_result(self, values):
        self.select_python.setEnabled(True)
        self.show_rows(values)
        self.details.setPlainText("\n\n".join(f"{name} · {status}\n{log}" for name, status, log in values))
        self.details.show()
        passed = sum(status == "Пройдена" for _, status, _ in values)
        if all(status == "Ошибка окружения" for _, status, _ in values):
            return "Ошибка окружения. Проверьте выбранный Python и зависимости."
        return f"Пройдено групп: {passed}/{len(values)}."
