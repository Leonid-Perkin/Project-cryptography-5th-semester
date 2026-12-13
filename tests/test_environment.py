# Зона 5 — тесты подготовки окружения для GUI, CLI и команды исследования.
import subprocess
from types import SimpleNamespace

import pytest

import environment


def test_prepare_retries_failed_install_and_reuses_ready_environment(tmp_path, monkeypatch):
    target = tmp_path / "venv"
    python = environment._python(target)
    calls = []

    def create(path):
        assert path == target
        (path / "pyvenv.cfg").touch()
        python.parent.mkdir()
        python.touch()

    def run(command, **kwargs):
        calls.append(command[3])
        assert command[0] == str(python)
        if command[3] == "pip" and calls.count("pip") == 1:
            raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(environment.venv, "EnvBuilder", lambda: SimpleNamespace(create=create))
    monkeypatch.setattr(environment.subprocess, "run", run)
    monkeypatch.setattr(environment, "_probe", lambda path: path == python and calls.count("pip") >= 2)

    with pytest.raises(subprocess.CalledProcessError):
        environment.prepare(target)
    assert not target.with_name("venv.setup-lock").exists()
    assert not (target / environment.MARKER).read_text()

    assert environment.prepare(target) == python
    assert environment.prepare(target) == python
    assert calls == ["ensurepip", "pip", "ensurepip", "pip"]


def test_prepare_preserves_existing_directory(tmp_path):
    marker = tmp_path / "existing.txt"
    marker.write_text("данные пользователя", encoding="utf-8")
    with pytest.raises(ValueError, match="уже существует"):
        environment.prepare(tmp_path)
    assert marker.read_text(encoding="utf-8") == "данные пользователя"
    assert not (tmp_path / environment.MARKER).exists()


def test_environment_must_be_outside_repository(monkeypatch, tmp_path):
    monkeypatch.setattr(environment, "PROJECT", tmp_path)
    monkeypatch.setenv("CRYPTOLAB_VENV", str(tmp_path / "env"))
    with pytest.raises(ValueError, match="вне репозитория"):
        environment.environment_path()


def test_research_launch_accepts_matplotlib_without_qt(monkeypatch):
    checked = []

    def find(name):
        checked.append(name)
        return object() if name == "matplotlib" else None

    monkeypatch.setattr(environment, "find_spec", find)
    assert environment.launch_python("research") is None
    assert checked == ["matplotlib"]
