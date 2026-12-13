"""ЛР6. Арифметические примитивы для RSA и DH. Условия - в TASK.md."""
# ============================================================
# Зона ответственности № 5 — арифметические алгоритмы
# Ответственный: Карпов Кирилл Евгеньевич
# Назначение модуля:
#   - алгоритм Евклида и расширенный алгоритм Евклида;
#   - обратный элемент, mod_pow и тест простоты Миллера—Рабина.
# ============================================================


def extended_gcd(a, b):
    """Возвращает (g, x, y): g >= 0, g = НОД(a, b), a*x + b*y = g.

    a и b - целые, включая отрицательные числа и нули.
    Правильные коэффициенты x, y не единственны.
    """
    # Зона 5 — НОД и коэффициенты Безу для целых a и b.
    old_r, r = abs(a), abs(b)
    old_x, x = 1, 0
    old_y, y = 0, 1
    while r:
        quotient = old_r // r
        old_r, r = r, old_r - quotient * r
        old_x, x = x, old_x - quotient * x
        old_y, y = y, old_y - quotient * y
    if a < 0:
        old_x = -old_x
    if b < 0:
        old_y = -old_y
    return old_r, old_x, old_y


def mod_inverse(m, a):
    """Возвращает обратный к a по модулю m в диапазоне 0..m-1.

    Модуль передаётся первым. ValueError при m <= 1 или НОД(a, m) != 1.
    """
    # Зона 5 — обратный элемент строится по коэффициентам Безу.
    if m <= 1:
        raise ValueError("модуль должен быть больше 1")
    g, _, y = extended_gcd(m, a)
    if g != 1:
        raise ValueError("обратного элемента не существует")
    return y % m


def mod_pow(base, exponent, modulus):
    """Возвращает base**exponent по модулю modulus быстрым алгоритмом.

    exponent >= 0, modulus >= 1; иначе ValueError.
    Для нулевой степени результат 1 % modulus, в том числе при base == 0.
    """
    # Зона 5 — быстрое возведение в степень квадратированием по модулю.
    if exponent < 0:
        raise ValueError("показатель должен быть неотрицательным")
    if modulus < 1:
        raise ValueError("модуль должен быть положительным")
    result = 1 % modulus
    factor = base % modulus
    power = exponent
    while power:
        if power & 1:
            result = result * factor % modulus
        factor = factor * factor % modulus
        power >>= 1
    return result


def miller_rabin(n, bases):
    """Возвращает bool: прошёл ли n все указанные раунды Миллера - Рабина.

    n < 2 -> False, n == 2 или 3 -> True, чётное n >= 4 -> False.
    Для нечётного n >= 5 bases - непустой list/tuple оснований 2..n-2;
    весь список проверяется до раундов, нарушение вызывает ValueError.
    """
    # Зона 5 — вероятностная проверка простоты для RSA и параметров DH.
    if n < 2:
        return False
    if n == 2 or n == 3:
        return True
    if n % 2 == 0:
        return False

    if not isinstance(bases, (list, tuple)) or not bases:
        raise ValueError("нужен непустой список оснований")
    for base in bases:
        if not isinstance(base, int) or not 2 <= base <= n - 2:
            raise ValueError("основание вне диапазона 2..n-2")

    odd = n - 1
    twos = 0
    while odd % 2 == 0:
        odd //= 2
        twos += 1

    for base in bases:
        x = mod_pow(base, odd, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(twos - 1):
            x = x * x % n
            if x == n - 1:
                break
            if x == 1:
                return False
        else:
            return False
    return True
