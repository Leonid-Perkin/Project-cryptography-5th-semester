"""Готовая проверка параметров учебной группы и числовых аргументов."""
# ============================================================
# Зона ответственности № 4 — проверка параметров группы DH
# Ответственный: Перкин Леонид Сергеевич
# Назначение модуля:
#   - проверка простого модуля p и допустимого генератора g;
#   - проверка числовых диапазонов и разложения p−1.
# ============================================================
from functools import lru_cache
from .primitives import miller_rabin, mod_pow


def require_int(value, lower, upper):
    """Требует целое число в замкнутом диапазоне. bool не допускается."""
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError('Недопустимый тип или значение аргумента')


def require_tuple(value, length):
    if not isinstance(value, tuple) or len(value) != length:
        raise ValueError('Неверный формат кортежа')


@lru_cache(maxsize=256)
def _prime(p):
    # Связь зон 4 и 5: простоту p проверяет общий тест Миллера—Рабина.
    return p in (5, 7, 11) or (p >= 13 and p % 2 == 1 and miller_rabin(p, [2, 3, 5, 7, 11]))


def validate_modulus(p):
    require_int(p, 5, 2**32 - 1)
    if not _prime(p):
        raise ValueError('Модуль должен быть простым')


@lru_cache(maxsize=256)
def _factors(n):
    result = []
    divisor = 2
    while divisor * divisor <= n:
        if n % divisor == 0:
            result.append(divisor)
            while n % divisor == 0:
                n //= divisor
        divisor += 1 if divisor == 2 else 2
    if n > 1:
        result.append(n)
    return tuple(result)


@lru_cache(maxsize=512)
def _generator(p, g):
    # Зона 4 — проверка, что g порождает группу modulo p.
    # Связь зон 4 и 5: проверочные степени вычисляются общей функцией mod_pow.
    return all(mod_pow(g, (p - 1) // q, p) != 1 for q in _factors(p - 1))


def validate_group(p, g):
    # Зона 4 — единая проверка пары параметров (p, g) до расчёта DH.
    validate_modulus(p)
    require_int(g, 2, p - 1)
    if not _generator(p, g):
        raise ValueError('Элемент не порождает всю мультипликативную группу')
