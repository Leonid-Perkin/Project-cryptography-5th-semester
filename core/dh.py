"""ЛР8. Протокол Диффи — Хеллмана для учебного обмена ключом."""
# ============================================================
# Зона ответственности № 4 — протокол Диффи — Хеллмана
# Ответственный: Перкин Леонид Сергеевич
# Назначение модуля:
#   - проверка группы и закрытых показателей;
#   - открытые значения и независимое получение общего секрета.
# ============================================================
from .parameters import require_int, validate_group, validate_modulus
from .primitives import mod_pow


def dh_public(p, g, private):
    # Зона 4 — открытое значение: public = g^private mod p (A = g^a mod p).
    # Связь зон 4 и 5: быстрое возведение в степень выполняет mod_pow.
    validate_group(p, g)
    require_int(private, 2, p - 2)
    return mod_pow(g, private, p)


def dh_shared(p, private, peer_public):
    # Зона 4 — общий секрет: peer_public^private mod p (B^a у Алисы, A^b у Боба).
    # Связь зон 4 и 5: вычисление степени по модулю выполняет mod_pow.
    validate_modulus(p)
    require_int(private, 2, p - 2)
    require_int(peer_public, 2, p - 1)
    return mod_pow(peer_public, private, p)
