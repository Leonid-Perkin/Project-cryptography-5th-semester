"""ЛР3. Блочный шифр Магма по ГОСТ Р 34.12-2015.

Постановка, формулы и соглашения по данным - в TASK.md.
Блок - 8 байт, ключ - 32 байта, первый байт старший.
"""

# Узлы замены pi'_0 ... pi'_7 (ГОСТ Р 34.12-2015, раздел 4.1).
# PI[i][x] - значение узла pi'_i на полубайте x.
# pi'_0 применяется к младшему полубайту, pi'_7 - к старшему.
PI = (
    (12, 4, 6, 2, 10, 5, 11, 9, 14, 8, 13, 7, 0, 3, 15, 1),
    (6, 8, 2, 3, 9, 10, 5, 12, 1, 14, 4, 7, 11, 13, 0, 15),
    (11, 3, 5, 8, 2, 15, 10, 13, 14, 1, 7, 4, 12, 9, 6, 0),
    (12, 8, 2, 1, 13, 4, 15, 6, 7, 0, 10, 5, 3, 14, 9, 11),
    (7, 15, 5, 10, 8, 1, 6, 13, 0, 9, 3, 14, 11, 4, 2, 12),
    (5, 13, 15, 6, 9, 2, 12, 10, 11, 7, 8, 1, 4, 3, 14, 0),
    (8, 14, 2, 5, 6, 9, 1, 12, 15, 4, 11, 0, 13, 10, 3, 7),
    (1, 7, 14, 13, 0, 5, 8, 3, 4, 15, 10, 6, 9, 12, 11, 2),
)


def g(a, k, *, trace=None):
    """Раундовая функция g[k](a).

    a, k и результат - целые от 0 до 2**32 - 1. Три шага: сложение
    по модулю 2**32 (не XOR), замена восьми полубайтов по узлам PI,
    циклический сдвиг влево на 11.
    """
    s = (a + k) & 0xFFFFFFFF
    t = 0
    for i in range(8):
        nibble = (s >> (4 * i)) & 0xF
        t |= PI[i][nibble] << (4 * i)
    rotated = ((t << 11) | (t >> 21)) & 0xFFFFFFFF
    if trace is not None:
        trace(s, t, rotated)
    return rotated


def expand_key(key):
    """Развёртывание ключа: список из 32 подключей K1..K32 (целые).

    key - 32 байта. K1..K8 - слова ключа по 4 байта; раунды 1-24 берут
    K1..K8 трижды, раунды 25-32 - в обратном порядке K8..K1.
    Ключ не из 32 байт - ValueError.
    """
    if not isinstance(key, (bytes, bytearray)) or len(key) != 32:
        raise ValueError("Ключ должен состоять ровно из 32 байт.")
    words = [int.from_bytes(key[i : i + 4], "big") for i in range(0, 32, 4)]
    return words * 3 + words[::-1]


def feistel(block, round_keys, *, trace=None):
    """Раунды Магмы с заданным списком подключей любой длины.

    Все раунды, кроме последнего, - G[k](a1, a0) = (a0, g(a0, k) xor a1),
    последний - G*[k] без перестановки половин. Возвращает 8 байт.
    Блок не из 8 байт или пустой список подключей - ValueError.
    """
    if not isinstance(block, (bytes, bytearray)) or len(block) != 8:
        raise ValueError("Блок должен состоять ровно из 8 байт.")
    round_keys = list(round_keys)
    if not round_keys:
        raise ValueError("Список подключей не может быть пустым.")

    a1 = int.from_bytes(block[:4], "big")
    a0 = int.from_bytes(block[4:], "big")

    for number, k in enumerate(round_keys, 1):
        steps = []
        mixed = g(a0, k, trace=(lambda *values: steps.extend(values)) if trace is not None else None) ^ a1
        # Последний раунд G*: без перестановки половин.
        left, right = (mixed, a0) if number == len(round_keys) else (a0, mixed)
        if trace is not None:
            trace(number, a1, a0, k, *steps, mixed, left, right)
        a1, a0 = left, right

    return a1.to_bytes(4, "big") + a0.to_bytes(4, "big")


def encrypt_block(block, key):
    """Зашифрование блока 8 байт ключом 32 байта; возвращает 8 байт."""
    return feistel(block, expand_key(key))


def decrypt_block(block, key):
    """Расшифрование блока 8 байт ключом 32 байта; возвращает 8 байт."""
    return feistel(block, expand_key(key)[::-1])
