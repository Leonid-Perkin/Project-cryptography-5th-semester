"""Проверка открытого формата КТ2 и запись JSON без перезаписи файлов."""
# ============================================================
# Зона ответственности № 5 — формат контейнера и файловые записи
# Ответственный: Карпов Кирилл Евгеньевич
# Назначение модуля:
#   - проверка структуры контейнера и полей обмена;
#   - чтение JSON и безопасная запись новых файлов.
# ============================================================
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from .parameters import require_int

VERSION = 1
SUITE = 2
BLOCK_SIZE = 8
METHODS = ("rsa-kem", "dh")
HEADER = {"version": VERSION, "suite_id": SUITE, "cipher": "magma", "mode": "cbc"}
EXCHANGE_FIELDS = {"rsa-kem": {"n", "e", "c"}, "dh": {"p", "g", "A", "B"}}


def fields(value, expected: set[str], label: str) -> None:
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError(f"{label}: неожиданный набор полей")


def hex_bytes(value, name: str, length: int | None = None) -> bytes:
    if not isinstance(value, str) or len(value) % 2 or re.search(r"[^a-fA-F0-9]", value):
        raise ValueError(f"{name}: ожидается шестнадцатеричная строка без пробелов")
    if length is not None and len(value) != length * 2:
        raise ValueError(f"{name}: требуется {length} байт")
    return bytes.fromhex(value)


def validate(value: dict) -> tuple[bytes, bytes, bytes]:
    # Зона 5 — проверка открытых полей RSA-KEM или DH до расшифрования.
    fields(value, HEADER.keys() | {"method", "salt", "iv", "ciphertext", "exchange"}, "Контейнер")
    for name, expected in HEADER.items():
        if type(value[name]) is not type(expected) or value[name] != expected:
            raise ValueError(f"{name}: неподдерживаемое значение")
    method = value["method"]
    if method not in METHODS:
        raise ValueError("Неизвестный механизм")
    exchange = value["exchange"]
    fields(exchange, EXCHANGE_FIELDS[method], "Параметры обмена")
    if method == "rsa-kem":
        n = exchange["n"]
        require_int(n, 15, 2**64 - 1)
        if n % 2 == 0:
            raise ValueError("Модуль RSA должен быть нечётным")
        require_int(exchange["e"], 3, n - 1)
        if exchange["e"] % 2 == 0:
            raise ValueError("Открытый показатель RSA должен быть нечётным")
        require_int(exchange["c"], 1, n - 1)
    else:
        p = exchange["p"]
        require_int(p, 5, 2**32 - 1)
        for name in ("g", "A", "B"):
            require_int(exchange[name], 2, p - 2)

    salt = hex_bytes(value["salt"], "salt", 32)
    iv = hex_bytes(value["iv"], "IV", BLOCK_SIZE)
    data = hex_bytes(value["ciphertext"], "Шифртекст")
    if not data or len(data) % BLOCK_SIZE:
        raise ValueError("Шифртекст должен состоять из полных блоков по 8 байт")
    return salt, iv, data


def _unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"Поле JSON повторяется: {key}")
        value[key] = item
    return value


def read_json(path: Path) -> dict:
    # Зона 5 — разбор JSON с отклонением повторяющихся имён полей.
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError(f"Не удалось прочитать JSON: {path.name}") from error


def write_new(path: Path, data: bytes) -> None:
    """Публикует полностью записанный файл, не заменяя существующее имя."""
    # Зона 5 — публикация нового файла без перезаписи существующего.
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temporary = Path(temp.name)
        try:
            temp.write(data)
            temp.close()
            path.hardlink_to(temporary)
        finally:
            temporary.unlink()


def write_json(path: Path, value: dict) -> None:
    write_new(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())
