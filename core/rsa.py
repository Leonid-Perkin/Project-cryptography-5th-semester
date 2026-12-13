"""ЛР7. Формирование ключей и операции RSA."""
# ============================================================
# Зона ответственности № 3 — ключи и операции RSA для RSA-KEM
# Ответственный: Арцыбасова Надежда Олеговна
# Назначение модуля:
#   - проверка множителей, формирование открытого и закрытого ключей;
#   - операции RSA над целыми числами.
# ============================================================
from .primitives import miller_rabin, mod_inverse, mod_pow


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_rsa_prime(value):
    # Зона 3 — проверка допустимого простого множителя RSA.
    # Связь зон 3 и 5: применяется общий тест простоты Миллера—Рабина.
    if not _is_int(value) or not 3 <= value < 2**32 or value % 2 == 0:
        return False
    if value in (3, 5, 7, 11):
        return True
    return miller_rabin(value, [2, 3, 5, 7, 11])


def _apply_key(value, key):
    # Зона 3 — RSA-возведение в степень; арифметика реализована в зоне 5.
    if not isinstance(key, tuple) or len(key) != 2:
        raise ValueError('Ключ должен быть кортежем из двух чисел')
    n, exponent = key
    if not _is_int(n) or not _is_int(exponent) or n <= 1 or exponent <= 1:
        raise ValueError('Модуль и показатель должны быть целыми числами больше 1')
    if not _is_int(value) or not 0 <= value < n:
        raise ValueError('Значение должно быть целым числом от 0 до n − 1')
    return mod_pow(value, exponent, n)


def rsa_keypair(p, q, e):
    """Возвращает ((n, e), (n, d)). При недопустимых аргументах – ValueError."""
    # Зона 3 — n = p·q, φ(n) и d = e⁻¹ mod φ(n).
    # Связь зон 3 и 5: обратный элемент вычисляет core.primitives.mod_inverse.
    if not _is_rsa_prime(p) or not _is_rsa_prime(q) or p == q:
        raise ValueError(
            'Множители должны быть различными нечётными простыми числами меньше 2**32'
        )
    n = p * q
    phi = (p - 1) * (q - 1)
    if not _is_int(e) or not 1 < e < phi:
        raise ValueError('Открытый показатель должен быть целым числом между 1 и phi')
    d = mod_inverse(phi, e)
    return (n, e), (n, d)


def rsa_encrypt(m, public_key):
    """Зашифровывает целое число m из диапазона от 0 до n − 1."""
    # Зона 3 — применение открытого ключа при инкапсуляции RSA-KEM.
    return _apply_key(m, public_key)


def rsa_decrypt(c, private_key):
    """Расшифровывает целое число c из диапазона от 0 до n − 1."""
    # Зона 3 — применение закрытого ключа при декапсуляции RSA-KEM.
    return _apply_key(c, private_key)
