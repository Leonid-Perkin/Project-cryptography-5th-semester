"""Учебный RSA-KEM: RSA обрабатывает только случайный секрет."""
# ============================================================
# Зона ответственности № 3 — механизм RSA-KEM
# Ответственный: Арцыбасова Надежда Олеговна
# Назначение модуля:
#   - выбор множителей RSA и инкапсуляция случайного секрета;
#   - проверка и декапсуляция принятого значения.
# ============================================================
from secrets import randbelow, randbits

from .rsa import _is_rsa_prime, rsa_decrypt, rsa_encrypt, rsa_keypair


def new_primes() -> tuple[int, int]:
    """Выбирает разные 32-битные множители для показателя 65537."""
    # Зона 3 — подбор двух различных простых множителей модуля RSA.
    # Связь зон 3 и 5: простота проверяется общей функцией Миллера—Рабина.
    primes = set()
    while len(primes) < 2:
        candidate = randbits(32) | (1 << 31) | 1
        if (candidate - 1) % 65537 and _is_rsa_prime(candidate):
            primes.add(candidate)
    return tuple(sorted(primes))


def encapsulate(public_key: tuple[int, int], *, example_secret: int | None = None):
    # Зона 3 — выбрать z и получить c = z^e mod n открытым ключом.
    # Связь зон 3 и 5: RSA-операция использует общую арифметику из core.primitives.
    n, _ = public_key
    z = 1 + randbelow(n - 1) if example_secret is None else example_secret
    if not 1 <= z < n:
        raise ValueError("Секрет RSA вне диапазона")
    return rsa_encrypt(z, public_key), z


def decapsulate(cipher: int, private_key: tuple[int, int]) -> int:
    # Зона 3 — проверить c и восстановить z закрытым ключом получателя.
    # Связь зон 3 и 5: модуль RSA вызывает общую арифметику из core.primitives.
    n, _ = private_key
    if type(cipher) is not int or not 1 <= cipher < n:
        raise ValueError("Инкапсуляция RSA должна принадлежать диапазону 1…n−1")
    return rsa_decrypt(cipher, private_key)
