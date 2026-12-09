"""Подготовка локального окружения без изменения системного Python."""
import hashlib
import os
import subprocess
import sys
import venv
from importlib.util import find_spec
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
REQUIREMENTS = PROJECT / "requirements.txt"
MARKER = ".cryptolab-requirements"
MODULES = ("PySide6", "matplotlib", "pytest")


def environment_path() -> Path:
    override = os.environ.get("CRYPTOLAB_VENV")
    path = (Path(override).expanduser() if override else PROJECT.parent / "kt2-venv").resolve()
    if path == PROJECT or PROJECT in path.parents:
        raise ValueError("Окружение CryptoLab должно находиться вне репозитория.")
    return path


def _python(path: Path) -> Path:
    return path / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _requirements_hash() -> str:
    return hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()


def _probe(python: Path) -> bool:
    if not (python.parent.parent / "pyvenv.cfg").is_file() or not python.is_file():
        return False
    result = subprocess.run(
        [str(python), "-I", "-c", f"import {', '.join(MODULES)}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    return result.returncode == 0


def prepare(path: Path) -> Path:
    """Возвращает Python готового окружения; незавершённую установку можно повторить."""
    path.parent.mkdir(parents=True, exist_ok=True)
    python, marker = _python(path), path / MARKER
    fingerprint = _requirements_hash()
    if marker.is_file() and marker.read_text(encoding="ascii") == fingerprint and _probe(python):
        return python
    if path.is_dir() and not marker.exists() and _probe(python):
        return python

    lock = path.with_name(path.name + ".setup-lock")
    try:
        lock.mkdir()
    except FileExistsError as error:
        raise ValueError(f"Окружение уже подготавливается. Если запуск был прерван, проверьте {lock}.") from error

    try:
        if not path.exists():
            path.mkdir()
            marker.touch()
        if not marker.is_file():
            if _probe(python):
                return python
            raise ValueError(f"Каталог {path} уже существует. Выберите новый путь через CRYPTOLAB_VENV.")
        if marker.read_text(encoding="ascii") == fingerprint and _probe(python):
            return python
        if not (path / "pyvenv.cfg").is_file() or not python.is_file():
            print(f"Создаю окружение: {path}", flush=True)
            venv.EnvBuilder().create(path)
        print(f"Устанавливаю зависимости: {path}", flush=True)
        subprocess.run(
            [str(python), "-I", "-m", "ensurepip"], check=True, stdout=subprocess.DEVNULL,
        )
        subprocess.run(
            [str(python), "-I", "-m", "pip", "--disable-pip-version-check", "install", "-r", str(REQUIREMENTS)],
            check=True,
        )
        if not _probe(python):
            raise ValueError("Пакеты установлены, но Python не может загрузить зависимости CryptoLab.")
        marker.write_text(fingerprint, encoding="ascii")
        return python
    finally:
        lock.rmdir()


def launch_python() -> Path | None:
    """None означает, что текущий процесс уже подходит для работы."""
    available = all(find_spec(name) is not None for name in MODULES)
    if available:
        path = environment_path()
        active = Path(sys.prefix).resolve()
        if sys.prefix == sys.base_prefix:
            return None
        marker = path / MARKER
        if active != path or not marker.is_file() or marker.read_text(encoding="ascii") == _requirements_hash():
            return None
    return prepare(environment_path())
