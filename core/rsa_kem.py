"""Учебный RSA-KEM: RSA обрабатывает только случайный секрет."""
from secrets import randbelow, randbits

from .rsa import _is_rsa_prime, rsa_decrypt, rsa_encrypt, rsa_keypair


def new_primes() -> tuple[int, int]:
    """Выбирает разные 32-битные множители для показателя 65537."""
    primes = set()
    while len(primes) < 2:
        candidate = randbits(32) | (1 << 31) | 1
        if (candidate - 1) % 65537 and _is_rsa_prime(candidate):
            primes.add(candidate)
    return tuple(sorted(primes))


def encapsulate(public_key: tuple[int, int], *, example_secret: int | None = None):
    n, _ = public_key
    z = 1 + randbelow(n - 1) if example_secret is None else example_secret
    if not 1 <= z < n:
        raise ValueError("Секрет RSA вне диапазона")
    return rsa_encrypt(z, public_key), z


def decapsulate(cipher: int, private_key: tuple[int, int]) -> int:
    n, _ = private_key
    if type(cipher) is not int or not 1 <= cipher < n:
        raise ValueError("Инкапсуляция RSA должна принадлежать диапазону 1…n−1")
    return rsa_decrypt(cipher, private_key)
