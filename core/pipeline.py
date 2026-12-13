"""Общий сценарий CLI и GUI: получение ключа, CBC и работа с файлами."""
# ============================================================
# Зона ответственности № 5 — интеграция криптографических компонентов
# Ответственный: Карпов Кирилл Евгеньевич
# Назначение модуля:
#   - связать RSA-KEM/DH, преподавательский KDF, Магму и CBC;
#   - выполнить проверяемый файловый цикл и демонстрацию.
# ============================================================
from pathlib import Path
from secrets import randbelow, token_bytes
from tempfile import TemporaryDirectory

from support.kt2_kdf import derive_key

from . import container, magma, modes
from .dh import dh_public, dh_shared
from .parameters import validate_group, validate_modulus
from .rsa import rsa_keypair
from .rsa_kem import decapsulate, encapsulate, new_primes

DH_GROUP = (4294967087, 5)  # p = 2q + 1, q = 2147483543 — простое.
EXAMPLE_DATA = "МСКЗИ · КТ2 · Магма CBC\n".encode()


def _check_group(p: int, g: int) -> None:
    # Зона 4 — профиль проекта требует простую группу с простым подмодулем.
    validate_group(p, g)
    validate_modulus((p - 1) // 2)


def _new_dh_private(p: int) -> int:
    # Зона 4 — выбор закрытого показателя Боба или Алисы из допустимого диапазона.
    # В полной группе безопасно-простого p исключаем показатель q,
    # дающий открытый элемент −1 порядка два.
    q = (p - 1) // 2
    private = 2 + randbelow(p - 4)
    return private if private < q else private + 1


def new_receiver(method: str, *, group: tuple[int, int] = DH_GROUP, example=False) -> dict:
    # Зона 5 — подготовка параметров получателя для выбранного механизма.
    # Связь зон 3 и 5: ветвь RSA создаёт ключевую пару для RSA-KEM.
    # Связь зон 4 и 5: ветвь DH проверяет группу и выбирает показатель Боба.
    if method == "rsa-kem":
        p, q = (61, 53) if example else new_primes()
        return {"method": method, "p": p, "q": q, "e": 17 if example else 65537}
    if method == "dh":
        p, g = (23, 5) if example else group
        _check_group(p, g)
        return {"method": method, "p": p, "g": g, "b": 15 if example else _new_dh_private(p)}
    raise ValueError("Неизвестный механизм")


def _receiver_public(receiver: dict):
    # Зона 5 — проверка параметров и получение открытой стороны обмена.
    if not isinstance(receiver, dict):
        raise ValueError("Параметры получателя должны быть объектом JSON")
    method = receiver.get("method")
    if method == "rsa-kem":
        container.fields(receiver, {"method", "p", "q", "e"}, "Ключ RSA")
        return rsa_keypair(receiver["p"], receiver["q"], receiver["e"])
    if method == "dh":
        container.fields(receiver, {"method", "p", "g", "b"}, "Параметры получателя DH")
        p, g, b = receiver["p"], receiver["g"], receiver["b"]
        _check_group(p, g)
        public = dh_public(p, g, b)
        if not 2 <= public <= p - 2:
            raise ValueError("Открытое значение Боба имеет недопустимый порядок")
        return public
    raise ValueError("Неизвестный механизм получателя")


def encrypt_cbc(data: bytes, key: bytes, iv: bytes, *, trace=None) -> bytes:
    # Связь зон 5, 2 и 1: ключ/IV интеграции передаются в CBC, который вызывает Магму.
    if len(iv) != container.BLOCK_SIZE:
        raise ValueError("IV Магмы должен состоять из 8 байт")
    keys = magma.expand_key(key)
    return modes.cbc_encrypt(lambda block: magma.feistel(block, keys), iv, data, trace=trace)


def decrypt_cbc(data: bytes, key: bytes, iv: bytes, *, trace=None) -> bytes:
    # Связь зон 5, 2 и 1: CBC выполняет обратное преобразование блоков Магмой.
    if len(iv) != container.BLOCK_SIZE:
        raise ValueError("IV Магмы должен состоять из 8 байт")
    keys = magma.expand_key(key)[::-1]
    return modes.cbc_decrypt(lambda block: magma.feistel(block, keys), iv, data, trace=trace)


def _receiver_secret(value: dict, receiver: dict) -> int:
    # Зона 5 — диспетчеризация восстановления секрета по типу контейнера.
    # Связь зон 3 и 5: RSA-KEM декапсулирует c закрытым ключом.
    # Связь зон 4 и 5: DH получает Z из открытого значения второй стороны.
    method = value["method"]
    public = _receiver_public(receiver)
    if method != receiver["method"]:
        raise ValueError("Параметры получателя относятся к другому механизму")
    exchange = value["exchange"]
    if method == "rsa-kem":
        pub, private = public
        if pub != (exchange["n"], exchange["e"]):
            raise ValueError("Открытый ключ контейнера не совпадает с ключом получателя")
        return decapsulate(exchange["c"], private)
    p, g, b = receiver["p"], receiver["g"], receiver["b"]
    if (p, g, public) != (exchange["p"], exchange["g"], exchange["B"]):
        raise ValueError("Параметры DH не совпадают с параметрами получателя")
    return dh_shared(p, b, exchange["A"])


def encrypt(data: bytes, receiver: dict, *, example=False, randomize_example=False,
            trace=None, salt: bytes | None = None, iv: bytes | None = None) -> tuple[dict, dict]:
    """Прогон обеих сторон; секреты возвращает только в учебном примере.

    Необязательные salt и iv нужны учебному сеансу, чтобы несколько экранов
    показывали один и тот же обмен. Обычный запуск всегда создаёт их заново.
    """
    # Зона 5 — интеграция обмена, KDF, CBC и проверки результата обеих сторон.
    if salt is not None and (not isinstance(salt, (bytes, bytearray)) or len(salt) != 32):
        raise ValueError("Соль учебного сеанса должна состоять из 32 байт")
    if iv is not None and (not isinstance(iv, (bytes, bytearray)) or len(iv) != container.BLOCK_SIZE):
        raise ValueError("IV учебного сеанса должен состоять из 8 байт")
    public = _receiver_public(receiver)
    method = receiver["method"]
    if method == "rsa-kem":
        (n, e), (_, d) = public
        c, secret = encapsulate((n, e), example_secret=123 if example and not randomize_example else None)
        exchange = {"n": n, "e": e, "c": c}
        details = {"d": d} if example else {}
        modulus = n
    else:
        p, g = receiver["p"], receiver["g"]
        a = 6 if example and not randomize_example else _new_dh_private(p)
        # Зона 4 — открытое значение Алисы A = g^a mod p.
        A = dh_public(p, g, a)
        # Зона 4 — общий секрет Алисы Z = B^a mod p.
        secret = dh_shared(p, a, public)
        exchange = {"p": p, "g": g, "A": A, "B": public}
        details = {"a": a, "b": receiver["b"]} if example else {}
        modulus = p

    salt = token_bytes(32) if salt is None else bytes(salt)
    iv = token_bytes(container.BLOCK_SIZE) if iv is None else bytes(iv)
    # Связь зон 3/4 и 5: общий секрет RSA-KEM или DH передаётся преподавательскому HKDF.
    key = derive_key(secret, modulus, method, container.SUITE, salt)
    value = {
        **container.HEADER, "method": method, "exchange": exchange,
        "salt": salt.hex(), "iv": iv.hex(),
        "ciphertext": encrypt_cbc(data, key, iv, trace=trace).hex(),
    }
    container.validate(value)
    incoming = _receiver_secret(value, receiver)
    receiver_key = derive_key(incoming, modulus, method, container.SUITE, salt)
    # Зона 5 — интеграционная проверка: оба участника получили один секрет и один ключ.
    if secret != incoming or key != receiver_key:
        raise ValueError("Секреты или ключи сторон не совпали")
    if example:
        details.update(secret_sender=secret, secret_receiver=incoming,
                       key_sender=key.hex(), key_receiver=receiver_key.hex())
    return value, details


def decrypt(value: dict, receiver: dict, *, trace=None) -> bytes:
    # Зона 5 — проверить контейнер, получить секрет, вывести ключ и расшифровать файл.
    salt, iv, data = container.validate(value)
    secret = _receiver_secret(value, receiver)
    method = value["method"]
    modulus = value["exchange"]["n" if method == "rsa-kem" else "p"]
    # Связь зон 3/4 и 5: восстановленный секрет подаётся в KDF с параметрами контейнера.
    key = derive_key(secret, modulus, method, container.SUITE, salt)
    return decrypt_cbc(data, key, iv, trace=trace)


def encrypt_file(source: Path, target: Path, receiver_path: Path, method: str,
                 *, parameters_path: Path | None = None) -> dict:
    """Сохраняет новый открытый контейнер и отдельный закрытый файл."""
    # Зона 5 — файловый цикл шифрования и сохранение открытых/закрытых параметров отдельно.
    if target.resolve() == receiver_path.resolve():
        raise ValueError("Контейнер и параметры получателя должны иметь разные пути")
    for path in (target, receiver_path):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Файл уже существует: {path}")
        if not path.parent.is_dir():
            raise FileNotFoundError(f"Каталог не найден: {path.parent}")
    if parameters_path is None:
        receiver = new_receiver(method)
    else:
        parameters = container.read_json(parameters_path)
        if method == "dh":
            container.fields(parameters, {"p", "g"}, "Учебная группа DH")
            receiver = new_receiver(method, group=(parameters["p"], parameters["g"]))
        else:
            receiver = parameters
            if not isinstance(receiver, dict) or receiver.get("method") != method:
                raise ValueError("Требуется файл получателя RSA-KEM")
    data = source.read_bytes()
    value, _ = encrypt(data, receiver)
    container.write_json(receiver_path, receiver)
    # Сначала закрытый файл. При ошибке второго сохранения он остаётся доступен,
    # а опубликованного контейнера без параметров получателя не возникает.
    container.write_json(target, value)
    return value


def decrypt_file(source: Path, receiver: Path, target: Path, *, original: Path | None = None):
    # Зона 5 — чтение контейнера, расшифрование и необязательное сравнение исходных байтов.
    data = decrypt(container.read_json(source), container.read_json(receiver))
    expected = original.read_bytes() if original is not None else None
    container.write_new(target, data)
    return None if expected is None else target.read_bytes() == expected


def demo(method: str, *, example=True, randomize_example=False) -> tuple[dict, dict]:
    # Зона 5 — связать тестовые файлы, контейнер и полный цикл для CLI/учебного GUI.
    receiver = new_receiver(method, example=example)
    if method == "dh" and example and randomize_example:
        receiver["b"] = _new_dh_private(receiver["p"])
    value, details = encrypt(EXAMPLE_DATA, receiver, example=example, randomize_example=randomize_example)
    with TemporaryDirectory() as directory:
        base = Path(directory)
        source, private, output = base / "demo.json", base / "demo.kt2-private", base / "restored"
        original = base / "original"
        container.write_new(original, EXAMPLE_DATA)
        container.write_json(source, value)
        container.write_json(private, receiver)
        if not decrypt_file(source, private, output, original=original):
            raise ValueError("Восстановленные байты отличаются от исходных")
    return value, details
