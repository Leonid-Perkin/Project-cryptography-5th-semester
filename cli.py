"""Команды локального учебного приложения."""
# ============================================================
# Зона ответственности № 5 — командная строка и интеграция проекта
# Ответственный: Карпов Кирилл Евгеньевич
# Назначение модуля:
#   - передавать команды файлового цикла в общее криптографическое ядро;
#   - запускать учебные примеры, проверки и исследование CBC.
# ============================================================
import argparse
import json
import subprocess
import sys
from pathlib import Path
from io import BytesIO

from core.container import METHODS
from core.pipeline import decrypt_file, demo, encrypt_file


def main(argv: list[str] | None = None) -> int:
    # Зона 5 — единая диспетчеризация команд CLI без дублирования алгоритмов.
    parser = argparse.ArgumentParser(description="КТ2 · вариант 2 · Магма CBC")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("setup", help="Подготовить окружение без запуска приложения")
    commands.add_parser("gui", help="Открыть графический интерфейс")
    commands.add_parser("test", help="Запустить автоматические тесты")
    run = commands.add_parser("demo", help="Показать полный цикл на учебных данных")
    run.add_argument("method", choices=METHODS)
    run.add_argument("--ordinary", action="store_true", help="Случайные обычные параметры")
    enc = commands.add_parser("encrypt", help="Зашифровать файл")
    enc.add_argument("method", choices=METHODS)
    enc.add_argument("source", type=Path)
    enc.add_argument("container", type=Path)
    enc.add_argument("receiver", type=Path)
    enc.add_argument("--parameters", type=Path, help="Закрытый файл RSA или открытая группа DH")
    dec = commands.add_parser("decrypt", help="Восстановить файл")
    dec.add_argument("container", type=Path)
    dec.add_argument("receiver", type=Path)
    dec.add_argument("output", type=Path)
    dec.add_argument("--original", type=Path)
    research = commands.add_parser("research", help="Провести серию опытов CBC")
    research.add_argument("output", type=Path)
    research.add_argument("--seed", type=int, default=20261209)
    research.add_argument("--count", type=int, default=30)
    argv = sys.argv[1:] if argv is None else argv
    args = parser.parse_args(argv)
    try:
        if args.command in (None, "gui", "setup", "test", "research"):
            from environment import PROJECT, environment_path, launch_python, prepare

            if args.command == "setup":
                print(f"Окружение готово: {prepare(environment_path())}")
                return 0
            python = launch_python(args.command)
            if python is not None:
                return subprocess.call([str(python), str(PROJECT / "main.py"), *argv])
        if args.command in (None, "gui"):
            from gui.main_window import run_app
            return run_app()
        if args.command == "test":
            root = Path(__file__).resolve().parent
            return subprocess.call([sys.executable, "-m", "pytest", "-q"], cwd=root)
        if args.command == "demo":
            value, example = demo(args.method, example=not args.ordinary)
            print(json.dumps(value["exchange"], ensure_ascii=False))
            if example:
                print("Учебные секреты:", json.dumps(example, ensure_ascii=False))
            print("Ключи совпали. Файл восстановлен побайтно после чтения контейнера.")
        elif args.command == "encrypt":
            encrypt_file(args.source, args.container, args.receiver, args.method,
                         parameters_path=args.parameters)
            print("Ключи совпали. Контейнер и закрытые параметры сохранены.")
        elif args.command == "decrypt":
            result = decrypt_file(args.container, args.receiver, args.output, original=args.original)
            if result is False:
                print("Файл сохранён, но байты отличаются от исходного файла.", file=sys.stderr)
                return 1
            print("Файл сохранён. " + ("Побайтное совпадение подтверждено." if result else
                                      "Сравнение с исходным файлом не выполнялось."))
        elif args.command == "research":
            from matplotlib import rc_context
            from matplotlib.figure import Figure
            from research.cbc_errors import plot, save_csv, save_summary, series
            trials = series(args.seed, args.count)
            args.output.mkdir(parents=True, exist_ok=True)
            save_csv(trials, args.output / "trials.csv")
            save_summary(trials, args.output / "summary.csv")
            figure = Figure(figsize=(10, 7), layout="constrained")
            plot(trials, figure)
            image = BytesIO()
            with rc_context({"svg.hashsalt": "magma-cbc"}):
                figure.savefig(image, format="svg", metadata={"Date": None})
            with (args.output / "cbc-errors.svg").open("xb") as stream:
                stream.write(b"\n".join(line.rstrip() for line in image.getvalue().splitlines()) + b"\n")
            passed = sum(trial.matches for trial in trials)
            print(f"Теория и контроль подтверждены: {passed}/{len(trials)}.")
            return int(passed != len(trials))
    except subprocess.CalledProcessError:
        print("Не удалось подготовить окружение. Проверьте venv, pip и доступ к источнику пакетов.",
              file=sys.stderr)
        return 2
    except (OSError, ValueError, ImportError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 2
    return 0
