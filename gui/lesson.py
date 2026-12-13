"""Учебные снимки данных, из которых строятся все демонстрации интерфейса."""
# ============================================================
# Общая часть учебного GUI и интеграционных данных.
# Назначение модуля:
#   - создать согласованный сеанс для RSA-KEM, DH, HKDF, CBC и Магмы;
#   - сверить отображаемые шаги с результатами криптографического ядра.
# ============================================================
import hmac
import math
import secrets
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from core import container, magma, modes, pipeline
from support.kt2_kdf import derive_key

VECTOR_BLOCK = "fedcba9876543210"
VECTOR_CIPHER = "4ee901e5c2d8ca3d"
VECTOR_KEY = "ffeeddccbbaa99887766554433221100f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff"
MESSAGE = "Магма CBC: три блока и больше."
SMALL_PRIMES = (11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97)
SMALL_SAFE_PRIMES = (23, 47, 59, 83, 107, 167, 179, 227, 263, 347, 359, 383, 467, 479, 503,
                     563, 587, 719, 839, 863, 887, 983)


@dataclass(frozen=True)
class Lesson:
    data: bytes
    written: dict
    loaded: dict
    example: dict
    encrypted: tuple
    decrypted: tuple
    restored: bytes
    method: str
    salt: bytes
    iv: bytes

    @property
    def key(self):
        return bytes.fromhex(self.example["key_sender"])

    @property
    def secret(self):
        return self.example["secret_sender"]

    @property
    def padded(self):
        return modes.pad(self.data, container.BLOCK_SIZE)

    @property
    def padding_count(self):
        return len(self.padded) - len(self.data)

    @property
    def padded_blocks(self):
        return tuple(self.padded[i:i + 8] for i in range(0, len(self.padded), 8))

    @property
    def cipher_blocks(self):
        return tuple(self.encrypted[i][3] for i in range(len(self.encrypted)))

    @property
    def first_cipher_input(self):
        return self.encrypted[0][2]


@dataclass(frozen=True)
class Session:
    """Один учебный сеанс: общие сообщение, соль и IV для двух обменов."""

    data: bytes
    salt: bytes
    iv: bytes
    lessons: dict
    active: str

    def lesson(self, method=None):
        return self.lessons[method or self.active]

    @property
    def primary(self):
        return self.lesson()

    def with_method(self, method):
        if method not in self.lessons:
            raise ValueError("Неизвестный механизм учебного сеанса")
        return Session(self.data, self.salt, self.iv, self.lessons, method)


def build(method: str, message: str = MESSAGE, *, salt: bytes | None = None, iv: bytes | None = None,
          receiver: dict | None = None, randomize_secret: bool = False) -> Lesson:
    # Зона 5 — собрать полный учебный цикл и записать/прочитать контейнер.
    # Связь зон 3/4 и 5: выбранный обмен даёт секрет для KDF.
    # Связь зон 5, 2 и 1: полученный ключ используется в CBC и трассе Магмы.
    if method not in container.METHODS:
        raise ValueError("Неизвестный механизм учебного сеанса")
    data = message.encode("utf-8") if isinstance(message, str) else bytes(message)
    if len(data) > 256:
        raise ValueError("Для пошагового разбора нужно не более 256 байт UTF-8.")
    if receiver is None:
        receiver = pipeline.new_receiver(method, example=True)
    if receiver.get("method") != method:
        raise ValueError("Параметры получателя относятся к другому механизму")
    forward, backward = [], []
    with TemporaryDirectory(prefix="cryptolab-") as directory:
        path = Path(directory)
        original, box, secret, restored = (path / name for name in ("source", "box", "key", "restored"))
        container.write_new(original, data)
        value, example = pipeline.encrypt(original.read_bytes(), receiver, example=True,
                                          randomize_example=randomize_secret, trace=lambda *row: forward.append(row),
                                          salt=salt, iv=iv)
        container.write_json(box, value)
        container.write_json(secret, receiver)
        loaded = container.read_json(box)
        output = pipeline.decrypt(loaded, container.read_json(secret), trace=lambda *row: backward.append(row))
        container.write_new(restored, output)
        output = restored.read_bytes()
        if original.read_bytes() != output:
            raise ValueError("Учебный цикл не подтвердил побайтное совпадение.")
    return Lesson(data, value, loaded, example, tuple(forward), tuple(backward), output, method,
                  bytes.fromhex(value["salt"]), bytes.fromhex(value["iv"]))


def build_session(message: str = MESSAGE, active: str = "rsa-kem") -> Session:
    """Один набор исходных данных для RSA-KEM, DH, HKDF, CBC и защиты."""
    # Зона 5 — общие сообщение, соль и IV для согласованных страниц приложения.
    if active not in container.METHODS:
        raise ValueError("Неизвестный механизм учебного сеанса")
    data = message.encode("utf-8") if isinstance(message, str) else bytes(message)
    salt, iv = secrets.token_bytes(32), secrets.token_bytes(container.BLOCK_SIZE)
    lessons = {method: build(method, data, salt=salt, iv=iv) for method in container.METHODS}
    return Session(data, salt, iv, lessons, active)


def random_example_receiver(method: str) -> dict:
    """Небольшие случайные параметры для наглядного, но фактического расчёта."""
    # Связи зон 3/4 и 5: выбрать учебные параметры RSA или DH.
    if method == "rsa-kem":
        while True:
            p, q = secrets.SystemRandom().sample(SMALL_PRIMES, 2)
            phi = (p - 1) * (q - 1)
            if math.gcd(17, phi) == 1:
                return {"method": method, "p": p, "q": q, "e": 17}
    if method == "dh":
        generator = secrets.SystemRandom()
        for p in generator.sample(SMALL_SAFE_PRIMES, len(SMALL_SAFE_PRIMES)):
            for g in (5, 7, 11, 13, 17, 19, 23, 29, 31):
                try:
                    pipeline._check_group(p, g)
                except ValueError:
                    continue
                q = (p - 1) // 2
                b = 2 + generator.randrange(p - 4)
                if b >= q:
                    b += 1
                return {"method": method, "p": p, "g": g, "b": b}
        raise ValueError("Не удалось выбрать учебную группу DH")
    raise ValueError("Неизвестный механизм")


def random_lesson(method: str, message: str = MESSAGE) -> Lesson:
    return build(method, message, receiver=random_example_receiver(method), randomize_secret=True)


def rounds(block: bytes, key: bytes, reverse=False) -> tuple[list, bytes]:
    # Зона 1 — получить раундовую трассу из того же ядра Магмы.
    words = magma.expand_key(key)
    events = []
    result = magma.feistel(block, words[::-1] if reverse else words, trace=lambda *row: events.append(row))
    return events, result


def hkdf_view(sample: Lesson) -> tuple[bytes, bytes, bytes, bytes, bytes]:
    """Модель двух стадий для 32 байт; итог сверяется с модулем преподавателя."""
    # Связь зон 3/4 и 5: представить секрет обмена и сверить KDF преподавателя.
    method = sample.loaded["method"]
    modulus = sample.loaded["exchange"]["n" if method == "rsa-kem" else "p"]
    secret = sample.example["secret_sender"]
    salt = bytes.fromhex(sample.loaded["salt"])
    context = f"MSKZI-KT2-v1|{method}|suite={container.SUITE}|enc".encode("ascii")
    ikm = secret.to_bytes((modulus.bit_length() + 7) // 8, "big")
    prk = hmac.digest(salt, ikm, "sha256")
    key = hmac.digest(prk, context + b"\x01", "sha256")
    if key != derive_key(secret, modulus, method, container.SUITE, salt) or key != sample.key:
        raise ValueError("Учебное представление HKDF не совпало с результатом KDF.")
    return ikm, salt, prk, context, key
