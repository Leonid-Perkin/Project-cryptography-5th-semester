"""Модуль выработки ключей для командного проекта КТ2 по дисциплине МСКЗИ.

Реализация HKDF-SHA-256 соответствует алгоритму, описанному в RFC 5869:
https://www.rfc-editor.org/rfc/rfc5869.html
Правила вызова derive_key определены заданием на проект.
Модуль не предназначен для реализации протокола TLS.
"""

import hashlib
import hmac


_HASH_LENGTH = 32
# Длины ключей в байтах для шести вариантов проекта.
_KEY_LENGTHS = {1: 32, 2: 32, 3: 32, 4: 32, 5: 16, 6: 16}


def hkdf_sha256(ikm: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    """Выполняет две стадии HKDF согласно RFC 5869.

    На первой стадии (Extract) из исходного секретного материала ikm
    и значения salt вычисляется промежуточный ключ. На второй стадии
    (Expand) из промежуточного ключа с учётом параметра info
    вырабатывается последовательность байтов требуемой длины.

    Если salt является пустой последовательностью байтов, вместо неё
    используются 32 нулевых байта. Допустимая длина результата составляет
    от 1 до 8160 байт. При недопустимых аргументах возникает исключение
    ValueError.
    """
    if not all(isinstance(value, bytes) for value in (ikm, salt, info)):
        raise ValueError("ikm, salt and info must be bytes")
    if type(length) is not int or not 1 <= length <= 255 * _HASH_LENGTH:
        raise ValueError("length must be an integer in 1..8160")

    # Первая стадия HKDF. Вычисление промежуточного ключа.
    prk = hmac.new(salt or bytes(_HASH_LENGTH), ikm, hashlib.sha256).digest()
    # Вторая стадия HKDF. Последовательное вычисление блоков результата.
    previous = b""
    output = bytearray()
    blocks = (length + _HASH_LENGTH - 1) // _HASH_LENGTH
    for index in range(1, blocks + 1):
        previous = hmac.new(
            prk, previous + info + bytes([index]), hashlib.sha256
        ).digest()
        output.extend(previous)
    # Возвращаем последовательность байтов требуемой длины.
    return bytes(output[:length])


def derive_key(
    secret: int, modulus: int, method: str, suite_id: int, salt: bytes
) -> bytes:
    """Вырабатывает ключ шифрования из секрета, полученного с помощью RSA-KEM или DH.

    secret — секрет, одинаковый у обеих сторон. Допустимый диапазон
        составляет от 1 до modulus - 1 включительно.
    modulus — модуль RSA n или модуль группы DH p, больше 2.
    method — обозначение механизма получения секрета ('rsa-kem' или 'dh').
    suite_id — номер варианта проекта от 1 до 6.
    salt — открытое значение длиной 32 байта, одинаковое у обеих сторон.

    Для вариантов 1–4 функция возвращает ключ длиной 32 байта,
    для вариантов 5–6 — ключ длиной 16 байт.
    При недопустимом типе или значении аргумента возникает ValueError.
    Проверку параметров группы, открытых значений и требований
    к случайности секрета выполняет программа, использующая эту функцию.
    """
    # Проверяем типы и допустимые значения входных параметров.
    if type(modulus) is not int or modulus <= 2:
        raise ValueError("modulus must be an integer greater than 2")
    if type(secret) is not int or not 1 <= secret < modulus:
        raise ValueError("secret must be an integer in 1..modulus-1")
    if not isinstance(method, str) or method not in ("rsa-kem", "dh"):
        raise ValueError("method must be 'rsa-kem' or 'dh'")
    if type(suite_id) is not int or suite_id not in _KEY_LENGTHS:
        raise ValueError("suite_id must be an integer in 1..6")
    if not isinstance(salt, bytes) or len(salt) != 32:
        raise ValueError("salt must be exactly 32 bytes")

    # Длина представления секрета определяется разрядностью модуля.
    width = (modulus.bit_length() + 7) // 8
    # Записываем секрет от старшего байта к младшему.
    ikm = secret.to_bytes(width, "big")
    # Указываем механизм, номер варианта и назначение вырабатываемого ключа.
    info = (
        b"MSKZI-KT2-v1|"
        + method.encode("ascii")
        + b"|suite="
        + str(suite_id).encode("ascii")
        + b"|enc"
    )
    return hkdf_sha256(ikm, salt, info, _KEY_LENGTHS[suite_id])
