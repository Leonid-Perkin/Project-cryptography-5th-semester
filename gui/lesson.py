"""Учебные снимки данных, из которых строятся все демонстрации интерфейса."""
import hmac
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from core import container, magma, modes, pipeline
from support.kt2_kdf import derive_key

VECTOR_BLOCK = "fedcba9876543210"
VECTOR_CIPHER = "4ee901e5c2d8ca3d"
VECTOR_KEY = "ffeeddccbbaa99887766554433221100f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff"
MESSAGE = "Магма CBC: три блока и больше."


@dataclass(frozen=True)
class Lesson:
    data: bytes
    written: dict
    loaded: dict
    example: dict
    encrypted: tuple
    decrypted: tuple
    restored: bytes

    @property
    def key(self):
        return bytes.fromhex(self.example["key_sender"])

    @property
    def iv(self):
        return bytes.fromhex(self.loaded["iv"])

    @property
    def padded(self):
        return modes.pad(self.data, container.BLOCK_SIZE)


def build(method: str, message: str = MESSAGE) -> Lesson:
    data = message.encode("utf-8")
    if len(data) > 256:
        raise ValueError("Для пошагового разбора нужно не более 256 байт UTF-8.")
    receiver = pipeline.new_receiver(method, example=True)
    forward, backward = [], []
    with TemporaryDirectory(prefix="cryptolab-") as directory:
        path = Path(directory)
        original, box, secret, restored = (path / name for name in ("source", "box", "key", "restored"))
        container.write_new(original, data)
        value, example = pipeline.encrypt(original.read_bytes(), receiver, example=True,
                                          trace=lambda *row: forward.append(row))
        container.write_json(box, value)
        container.write_json(secret, receiver)
        loaded = container.read_json(box)
        output = pipeline.decrypt(loaded, container.read_json(secret), trace=lambda *row: backward.append(row))
        container.write_new(restored, output)
        output = restored.read_bytes()
        if original.read_bytes() != output:
            raise ValueError("Учебный цикл не подтвердил побайтное совпадение.")
    return Lesson(data, value, loaded, example, tuple(forward), tuple(backward), output)


def rounds(block: bytes, key: bytes, reverse=False) -> tuple[list, bytes]:
    words = magma.expand_key(key)
    events = []
    result = magma.feistel(block, words[::-1] if reverse else words, trace=lambda *row: events.append(row))
    return events, result


def hkdf_view(sample: Lesson) -> tuple[bytes, bytes, bytes, bytes, bytes]:
    """Модель двух стадий для 32 байт; итог сверяется с модулем преподавателя."""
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
