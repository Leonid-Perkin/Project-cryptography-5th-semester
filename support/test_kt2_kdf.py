"""Проверка корректности работы модуля выработки ключей."""

import unittest

from kt2_kdf import derive_key, hkdf_sha256


class KDFTests(unittest.TestCase):
    def test_rfc5869_case_1(self):
        # Контрольный пример из приложения A.1 к RFC 5869.
        # Для получения результата вычисляются два блока второй стадии HKDF.
        result = hkdf_sha256(
            bytes.fromhex("0b" * 22),
            bytes.fromhex("000102030405060708090a0b0c"),
            bytes.fromhex("f0f1f2f3f4f5f6f7f8f9"),
            42,
        )
        expected = bytes.fromhex(
            "3cb25f25faacd57a90434f64d0362f2a"
            "2d2d0a90cf1a5a4c5db02d56ecc4c5bf"
            "34007208d5b887185865"
        )
        # Сравниваем вычисленный результат с эталонным значением.
        self.assertEqual(result, expected)

    def test_course_profiles_and_context_separation(self):
        # Малые числа используются для проверки работы функции.
        # Они не предназначены для оценки криптографической стойкости RSA и DH.
        salt = bytes(range(32))
        outputs = {}
        # Проверяем оба механизма получения секрета для всех шести вариантов.
        for method in ("rsa-kem", "dh"):
            for suite_id in range(1, 7):
                key = derive_key(127, 257, method, suite_id, salt)
                self.assertEqual(len(key), 32 if suite_id < 5 else 16)
                self.assertEqual(key, derive_key(127, 257, method, suite_id, salt))
                outputs[method, suite_id] = key
        # Проверяем различие ключей для всех 12 сочетаний механизма и варианта.
        self.assertEqual(len(set(outputs.values())), 12)
        # Проверяем влияние изменения значения salt на выработанный ключ.
        base = outputs["dh", 3]
        self.assertNotEqual(base, derive_key(127, 257, "dh", 3, bytes(32)))
        # При модуле 257 число 127 записывается двумя байтами (00 7f).
        # При модуле 251 то же число записывается одним байтом (7f).
        self.assertNotEqual(base, derive_key(127, 251, "dh", 3, salt))

    def test_invalid_inputs_are_rejected(self):
        # Задаём допустимые аргументы, затем по одному заменяем их недопустимыми.
        valid = dict(secret=7, modulus=257, method="dh", suite_id=1, salt=bytes(32))
        invalid = [
            ("secret", 0), ("secret", 257), ("secret", True),
            ("modulus", 2), ("modulus", "257"),
            ("method", "DH"), ("method", b"dh"),
            ("suite_id", 7), ("suite_id", True),
            ("salt", bytes(31)), ("salt", "x" * 32),
        ]
        for name, value in invalid:
            with self.subTest(argument=name, value=value):
                with self.assertRaises(ValueError):
                    derive_key(**(valid | {name: value}))
        # Проверяем отклонение недопустимой длины результата HKDF.
        for length in (0, 8161, True):
            with self.subTest(length=length):
                with self.assertRaises(ValueError):
                    hkdf_sha256(b"input", b"salt", b"info", length)


if __name__ == "__main__":
    unittest.main()
