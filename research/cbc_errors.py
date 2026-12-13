"""Контролируемые одиночные ошибки только в синтетических данных исследования."""
# ============================================================
# Зона ответственности № 2 — модель ошибок в режиме CBC.
# Связь зон 2 и 5: для опытов используется интеграционный API шифрования CBC,
# данные и сводки воспроизводимо записываются средствами Python.
# ============================================================
import csv
from dataclasses import dataclass
from pathlib import Path
from random import Random
from statistics import mean

from core.pipeline import decrypt_cbc, encrypt_cbc

TEST_KEY = bytes(range(32))
TEST_IV = bytes.fromhex("1032547698badcfe")
SCENARIOS = ("P₂", "C₂", "IV", "Контроль")
THEORY = {
    "P₂": "Первый блок C₁ сохранится, C₂ и последующие изменятся.",
    "C₂": "В P₂ изменится непредсказуемое число битов; в P₃ — ровно выбранный бит.",
    "IV": "Изменится ровно выбранный бит P₁, остальные блоки сохранятся.",
    "Контроль": "Восстановленное сообщение побайтно совпадёт с исходным.",
}


@dataclass(frozen=True)
class Trial:
    number: int
    scenario: str
    bit: int | None
    message: bytes
    original_input: bytes
    changed_input: bytes
    original: bytes
    changed: bytes
    distances: tuple[int, ...]
    matches: bool


def _fault(data: bytes, offset: int, bit: int) -> bytes:
    result = bytearray(data)
    result[offset + bit // 8] ^= 0x80 >> (bit % 8)
    return bytes(result)


def sample(seed: int, number: int = 1) -> bytes:
    if number < 1:
        raise ValueError("Номер сообщения должен быть положительным")
    generator = Random(seed)
    for _ in range(number):
        message = generator.randbytes(32)
        generator.randrange(64)
    return message


def study(message: bytes, scenario: str, bit: int, number: int = 1) -> Trial:
    # Зона 2 — изменить один входной бит и проверить ожидаемое распространение ошибки.
    if len(message) < 32 or len(message) % 8 or not 0 <= bit < 64 or scenario not in SCENARIOS:
        raise ValueError("Нужны минимум четыре полных блока и номер бита 0…63")
    cipher = encrypt_cbc(message, TEST_KEY, TEST_IV)
    if scenario == "P₂":
        source, modified = message, _fault(message, 8, bit)
        original, changed = cipher, encrypt_cbc(modified, TEST_KEY, TEST_IV)
    elif scenario == "C₂":
        source, modified = cipher, _fault(cipher, 8, bit)
        original, changed = message, decrypt_cbc(modified, TEST_KEY, TEST_IV)
    elif scenario == "IV":
        source, modified = TEST_IV, _fault(TEST_IV, 0, bit)
        original, changed = message, decrypt_cbc(cipher, TEST_KEY, modified)
    else:
        source = modified = cipher
        original, changed = message, decrypt_cbc(cipher, TEST_KEY, TEST_IV)

    distances = tuple(
        sum((a ^ b).bit_count() for a, b in zip(original[i:i+8], changed[i:i+8]))
        for i in range(0, len(original), 8)
    )
    if scenario == "P₂":
        matches = distances[0] == 0 and all(distances[1:])
    elif scenario == "C₂":
        mask = _fault(bytes(8), 0, bit)
        change_p3 = bytes(a ^ b for a, b in zip(original[16:24], changed[16:24]))
        matches = distances[0] == 0 and distances[1] > 0 and change_p3 == mask and not any(distances[3:])
    elif scenario == "IV":
        matches = changed == _fault(original, 0, bit)
    else:
        matches = changed == original
    return Trial(number, scenario, None if scenario == "Контроль" else bit,
                 message, source, modified, original, changed, distances, matches)


def series(seed: int = 20261209, count: int = 30) -> list[Trial]:
    # Зона 2 — собрать фиксированную серию сценариев на синтетических сообщениях.
    if count < 30:
        raise ValueError("Для серии требуется не менее 30 сообщений")
    generator = Random(seed)
    trials = []
    for number in range(1, count + 1):
        message = generator.randbytes(32)
        bit = generator.randrange(64)
        trials.extend(study(message, scenario, bit, number) for scenario in SCENARIOS)
    return trials


def summary(trials: list[Trial]):
    for scenario in SCENARIOS:
        rows = [trial.distances for trial in trials if trial.scenario == scenario]
        for block, values in enumerate(zip(*rows), 1):
            yield scenario, block, mean(values), min(values), max(values)


def save_csv(trials: list[Trial], path: Path) -> None:
    header = ["message", "scenario", "input_block", "bit_msb0", "message_hex", "input_hex",
              "changed_input_hex", "output_hex", "changed_output_hex", "output_block",
              "changed_bits", "fraction", "theory_matches"]
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(header)
        for trial in trials:
            block = {"P₂": 2, "C₂": 2, "IV": 0, "Контроль": None}[trial.scenario]
            for index, distance in enumerate(trial.distances, 1):
                writer.writerow([trial.number, trial.scenario, block, trial.bit, trial.message.hex(),
                                 trial.original_input.hex(), trial.changed_input.hex(),
                                 trial.original.hex(), trial.changed.hex(), index, distance,
                                 distance / 64, trial.matches])


def save_summary(trials: list[Trial], path: Path) -> None:
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["scenario", "block", "mean", "min", "max"])
        writer.writerows(summary(trials))


def plot(trials: list[Trial], figure) -> None:
    """Рисует средние и диапазоны из измерений на переданной фигуре."""
    figure.clear()
    axes = figure.subplots(2, 2).flat
    rows = list(summary(trials))
    for axis, scenario in zip(axes, SCENARIOS):
        entries = [row for row in rows if row[0] == scenario]
        blocks = [row[1] for row in entries]
        values = [row[2] for row in entries]
        errors = [[row[2] - row[3] for row in entries], [row[4] - row[2] for row in entries]]
        axis.bar(blocks, values, yerr=errors, color="#548ccb", capsize=3)
        axis.set(title=scenario, xlabel="Блок результата", ylabel="Изменившиеся биты",
                 xticks=blocks, ylim=(0, 64))
