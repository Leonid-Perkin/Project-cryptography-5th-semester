"""ЛР5. Режим CBC и дополнение PKCS#7."""


def _as_bytes(value):
    if not isinstance(value, (bytes, bytearray)):
        raise TypeError("ожидаются bytes или bytearray")
    return bytes(value)


def _xor(left, right):
    return bytes(a ^ b for a, b in zip(left, right))


def pad(data, block_size):
    """Дополняет data по PKCS#7 до кратности block_size; возвращает bytes."""
    data = _as_bytes(data)
    if not isinstance(block_size, int) or isinstance(block_size, bool):
        raise ValueError("размер блока должен быть целым числом")
    if not 1 <= block_size <= 255:
        raise ValueError("размер блока должен быть от 1 до 255")
    missing = block_size - len(data) % block_size
    return data + bytes([missing]) * missing


def unpad(data, block_size):
    """Снимает набивку PKCS#7; ValueError на неверной набивке."""
    data = _as_bytes(data)
    if type(block_size) is not int or not 1 <= block_size <= 255:
        raise ValueError("размер блока должен быть от 1 до 255")
    if not data or len(data) % block_size:
        raise ValueError("длина дополненных данных должна быть кратна размеру блока")
    count = data[-1]
    if not 1 <= count <= block_size:
        raise ValueError("неверная набивка PKCS#7")
    if data[-count:] != bytes([count]) * count:
        raise ValueError("неверная набивка PKCS#7")
    return data[:-count]


def cbc_encrypt(encrypt_block, iv, data, *, trace=None):
    """Режим CBC, зашифрование. Дополняет data по PKCS#7; iv - один блок; возвращает bytes."""
    iv = _as_bytes(iv)
    data = _as_bytes(data)
    block_size = len(iv)
    if block_size == 0:
        raise ValueError("пустой вектор инициализации")
    data = pad(data, block_size)
    previous = iv
    result = bytearray()
    for start in range(0, len(data), block_size):
        plain = data[start:start + block_size]
        block = _xor(plain, previous)
        cipher = _as_bytes(encrypt_block(block))
        if len(cipher) != block_size:
            raise ValueError("шифр вернул блок неверной длины")
        if trace is not None:
            trace(plain, previous, block, cipher)
        result += cipher
        previous = cipher
    return bytes(result)


def cbc_decrypt(decrypt_block, iv, data, *, trace=None):
    """Режим CBC, расшифрование. Снимает набивку; ValueError на неверной длине или набивке."""
    iv = _as_bytes(iv)
    data = _as_bytes(data)
    block_size = len(iv)
    if block_size == 0:
        raise ValueError("пустой вектор инициализации")
    if not data or len(data) % block_size:
        raise ValueError("шифртекст должен содержать один или несколько полных блоков")
    previous = iv
    result = bytearray()
    for start in range(0, len(data), block_size):
        block = data[start:start + block_size]
        decoded = _as_bytes(decrypt_block(block))
        if len(decoded) != block_size:
            raise ValueError("шифр вернул блок неверной длины")
        plain = _xor(decoded, previous)
        if trace is not None:
            trace(block, previous, decoded, plain)
        result += plain
        previous = block
    return unpad(bytes(result), block_size)
