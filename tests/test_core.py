import json
import subprocess
import sys
from pathlib import Path
from random import Random

import pytest

from core import container, magma, modes, pipeline
from core.primitives import extended_gcd, miller_rabin, mod_inverse, mod_pow
from research.cbc_errors import SCENARIOS, series, study

VECTOR_KEY = bytes.fromhex("ffeeddccbbaa99887766554433221100f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff")
VECTOR_BLOCK = bytes.fromhex("fedcba9876543210")
VECTOR_CIPHER = bytes.fromhex("4ee901e5c2d8ca3d")
ROOT = Path(__file__).resolve().parents[1]

# Зона 1 — контрольный вектор, обратимость блока и 32 шага трассировки Магмы.
def test_magma_vector_and_trace():
    rows = []
    assert magma.encrypt_block(VECTOR_BLOCK, VECTOR_KEY) == VECTOR_CIPHER
    assert magma.decrypt_block(VECTOR_CIPHER, VECTOR_KEY) == VECTOR_BLOCK
    assert magma.feistel(VECTOR_BLOCK, magma.expand_key(VECTOR_KEY),
                         trace=lambda *row: rows.append(row)) == VECTOR_CIPHER
    assert len(rows) == 32
    assert rows[-1][-2:] == (0x4ee901e5, 0xc2d8ca3d)


# Интеграционная проверка зон 1–5 — файловый цикл для RSA-KEM и DH на граничных длинах.
@pytest.mark.parametrize("size", [0, 1, 7, 8, 9, 17])
@pytest.mark.parametrize("method", container.METHODS)
def test_boundary_roundtrips(tmp_path, size, method):
    source, target, private, output = (tmp_path / name for name in ("in", "box", "key", "out"))
    plaintext = bytes(range(size))
    source.write_bytes(plaintext)
    value = pipeline.encrypt_file(source, target, private, method)
    assert len(bytes.fromhex(value["ciphertext"])) == (size // 8 + 1) * 8
    assert pipeline.decrypt_file(target, private, output, original=source) is True
    assert output.read_bytes() == plaintext


# Интеграционная проверка зон 1–5 — произвольные байты проходят оба файловых алгоритма.
@pytest.mark.parametrize("data", [bytes(range(256)), b"\0" * 40, Random(42).randbytes(65),
                                 "Диффи–Хеллман".encode()])
@pytest.mark.parametrize("method", container.METHODS)
def test_arbitrary_bytes(data, method):
    receiver = pipeline.new_receiver(method, example=True)
    value, details = pipeline.encrypt(data, receiver, example=True)
    assert details["secret_sender"] == details["secret_receiver"]
    assert details["key_sender"] == details["key_receiver"]
    assert pipeline.decrypt(value, receiver) == data


# Зоны 3 и 4 — независимое получение одинакового секрета в учебных демонстрациях.
@pytest.mark.parametrize("method", container.METHODS)
def test_demo(method):
    value, _ = pipeline.demo(method)
    assert value["method"] == method


# Интеграционная проверка зон 1–5 — CLI шифрует и восстанавливает данные в новом процессе.
@pytest.mark.parametrize("method", container.METHODS)
def test_second_process(tmp_path, method):
    data = bytes(range(256))
    source, target, private, output = (tmp_path / name for name in ("in", "box", "key", "out"))
    source.write_bytes(data)
    command = [sys.executable, str(ROOT / "main.py")]
    subprocess.run([*command, "encrypt", method, str(source), str(target), str(private)], check=True)
    subprocess.run([*command, "decrypt", str(target), str(private), str(output),
                    "--original", str(source)], check=True)
    assert output.read_bytes() == data
    assert "secret" not in target.read_text()


# Зона 5 — проверка схемы и типов открытого контейнера.
@pytest.mark.parametrize("field,bad", [
    ("version", 7), ("version", True), ("suite_id", 1), ("method", "bad"), ("method", []),
    ("cipher", "aes"), ("mode", "ctr"), ("salt", "00" * 31), ("iv", "00" * 7),
    ("ciphertext", "00"), ("ciphertext", ""), ("ciphertext", 123), ("iv", "xx" * 8),
])
def test_reject_container_fields(field, bad):
    value, _ = pipeline.encrypt(b"", pipeline.new_receiver("rsa-kem", example=True), example=True)
    value[field] = bad
    with pytest.raises(ValueError):
        container.validate(value)


# Зоны 3 и 4 — отклонение недопустимых параметров RSA-KEM и DH в контейнере.
@pytest.mark.parametrize("method,field,bad", [
    ("rsa-kem", "c", 0), ("rsa-kem", "c", 3233), ("rsa-kem", "n", 3232),
    ("rsa-kem", "e", 4), ("rsa-kem", "n", 3599),
    ("dh", "p", 2**32), ("dh", "p", 25), ("dh", "g", 4), ("dh", "A", 1),
    ("dh", "B", 22), ("dh", "B", 3),
])
def test_reject_exchange(method, field, bad):
    receiver = pipeline.new_receiver(method, example=True)
    value, _ = pipeline.encrypt(b"", receiver, example=True)
    value["exchange"][field] = bad
    with pytest.raises(ValueError):
        pipeline.decrypt(value, receiver)


# Зона 5 — повторяющиеся JSON-поля отклоняются при чтении контейнера.
def test_read_rejects_duplicate_fields(tmp_path):
    path = tmp_path / "duplicate.json"
    path.write_text('{"version": 1, "version": 1}')
    with pytest.raises(ValueError, match="повторяется"):
        container.read_json(path)


# Зона 2 — проверка корректности и отказа на ошибочном дополнении PKCS#7.
@pytest.mark.parametrize("data", [b"", b"\0" * 8, b"\x10" * 16, b"A" * 6 + b"\x03\x02"])
def test_pkcs7_validates_last_block(data):
    with pytest.raises(ValueError):
        modes.unpad(data, 8)
    if data:
        with pytest.raises(ValueError):
            modes.cbc_decrypt(lambda block: block, bytes(8), data)


# Зона 2 — при длине, кратной блоку, PKCS#7 добавляет полный блок.
def test_full_extra_padding_block():
    assert modes.pad(bytes(8), 8) == bytes(8) + b"\x08" * 8


# Зона 5 — алгоритм Евклида, обратный элемент, mod_pow и тест простоты.
def test_common_arithmetic():
    d, x, y = extended_gcd(-21, 14)
    assert d == -21*x + 14*y == 7
    assert mod_inverse(3120, 17) == 2753
    assert mod_pow(5, 6, 23) == 8
    assert miller_rabin(561, [2, 3, 5]) is False


# Зона 5 — контейнерная запись не перезаписывает существующий файл.
def test_file_outputs_not_overwritten(tmp_path):
    output = tmp_path / "existing"
    output.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        container.write_json(output, {"data": 1})
    assert output.read_bytes() == b"keep"


# Зона 4 — новый получатель DH с заданной группой проходит полный цикл.
def test_independent_new_dh_receiver(tmp_path):
    source, receiver, target, group = (tmp_path / name for name in ("in", "key", "box", "group"))
    source.write_bytes(b"sample")
    group.write_text(json.dumps({"p": 23, "g": 5}))
    value = pipeline.encrypt_file(source, target, receiver, "dh", parameters_path=group)
    assert value["exchange"]["p"] == 23
    assert pipeline.decrypt(value, container.read_json(receiver)) == b"sample"


# Зона 2 — исследовательские сценарии подтверждают распространение ошибки CBC.
@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("bit", [0, 7, 8, 63])
def test_cbc_fault_effects(scenario, bit):
    trial = study(bytes(range(32)), scenario, bit)
    assert trial.matches
    if scenario == "C₂":
        assert trial.distances[2:] == (1, 0)
    if scenario == "IV":
        assert trial.distances == (1, 0, 0, 0)


# Связь зон 2 и 5 — воспроизводимость CBC-опытов и интеграционной серии.
def test_series_reproducible():
    trials = series()
    assert trials == series()
    assert len(trials) == 120
    assert all(trial.matches for trial in trials)
