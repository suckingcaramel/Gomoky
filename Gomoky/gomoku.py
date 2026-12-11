import argparse
import json
import re
from itertools import groupby
from pathlib import Path
from string import ascii_uppercase
from tempfile import NamedTemporaryFile
from typing import NamedTuple


SYMBOLS = "·XO"
DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))
SAVE_DIR = Path(__file__).resolve().parent / "saves"
AUTOSAVE = SAVE_DIR.parent / "autosave.json"
HELP = """Гомоку. Соберите нужное число одинаковых камней в одну прямую.
b2       поставить очередной камень
b2 x     поставить указанный камень (X или O)
- / -N   отменить один или N ходов. Центральный X остаётся на поле
=        начать новую игру
s имя    сохранить игру
l имя    загрузить игру
l        показать имена сохранений
?        показать справку
q / sq   выйти / сохранить для следующего запуска и выйти"""


class Move(NamedTuple):
    row: int
    col: int
    stone: str


def read_input(prompt):
    try:
        return input(prompt).strip()
    except (OSError, ValueError) as error:
        print(f"Ошибка ввода: {error}")
        raise EOFError from error


def win_start(cells, width, *, first_run_only=False):
    offset = 0
    for stone, run in groupby(cells):
        for count, _ in enumerate(run, 1):
            if count == width and stone in ("X", "O"):
                return offset
        if first_run_only:
            break
        offset += count
    return None


def validate_rules(size, width):
    if type(size) is not int or size not in range(3, 26, 2):
        raise ValueError("Размер поля должен быть нечётным целым числом от 3 до 25.")
    if type(width) is not int or width not in range(3, 6):
        raise ValueError("Длина цепочки должна быть целым числом от 3 до 5.")
    if width > size:
        raise ValueError("Длина цепочки не может превышать размер поля.")


class Desk:
    def __init__(self, size=15, width=5):
        validate_rules(size, width)
        self.S, self.W = size, width
        self.start()

    def start(self):
        self.field = [[0] * self.S for _ in range(self.S)]
        center = self.S // 2
        self.field[center][center] = 1
        self.memory = [Move(center, center, "X")]
        self.win_line = []

    @property
    def next_stone(self):
        return "XO"[len(self.memory) % 2]

    def indices(self, coord):
        if not re.fullmatch(r"[a-z][1-9][0-9]?", coord, re.ASCII | re.IGNORECASE):
            raise ValueError("Введите координаты в формате B2.")
        row, col = int(coord[1:]) - 1, ascii_uppercase.index(coord[0].upper())
        if not self.inside(row, col):
            raise ValueError("Клетка за пределами поля.")
        return row, col

    @staticmethod
    def coordinate(row, col):
        return f"{ascii_uppercase[col]}{row + 1}"

    def inside(self, row, col):
        return 0 <= row < self.S and 0 <= col < self.S

    def show(self, format_cell=str):
        margin = len(str(self.S))
        header = " " * (margin + 1) + " ".join(ascii_uppercase[:self.S])
        rows = []
        for r in range(self.S, 0, -1):
            line = " ".join(format_cell(SYMBOLS[cell]) for cell in self.field[r - 1])
            rows.append(f"{r:>{margin}} {line} {r}")
        print(header)
        print("\n".join(rows))
        print(header)

    def move(self, coord, stone=None):
        row, col = self.indices(coord)
        stone = self.next_stone if stone is None else stone.upper()
        if stone not in ("X", "O"):
            raise ValueError("Камень должен быть X или O.")
        self._place(Move(row, col, stone))
        self.win_line = self.find_win_line(None if self.win_line else self.memory[-1])

    def _place(self, move):
        if self.field[move.row][move.col]:
            raise ValueError("Клетка уже занята.")
        self.field[move.row][move.col] = SYMBOLS.index(move.stone)
        self.memory.append(move)

    def undo(self, count=1):
        if len(self.memory) == 1:
            raise ValueError("Центральный X нельзя отменить.")
        if not 1 <= count < len(self.memory):
            raise ValueError(f"Можно отменить от 1 до {len(self.memory) - 1} ходов.")
        for _ in range(count):
            row, col, _ = self.memory.pop()
            self.field[row][col] = 0
        if self.win_line:
            self.win_line = self.find_win_line()

    def _ray(self, row, col, dr, dc):
        while self.inside(row, col):
            yield SYMBOLS[self.field[row][col]]
            row, col = row + dr, col + dc

    def _line_on_axis(self, row, col, dr, dc, through_last):
        behind = 0
        if through_last:
            stone = SYMBOLS[self.field[row][col]]
            for other in self._ray(row - dr, col - dc, -dr, -dc):
                if other != stone:
                    break
                behind += 1
                if behind == self.W - 1:
                    break
        cells = self._ray(row, col, dr, dc)
        start = win_start(cells, self.W - behind, first_run_only=through_last)
        if start is None:
            return []
        stone = SYMBOLS[self.field[row + start * dr][col + start * dc]]
        return [Move(row + i * dr, col + i * dc, stone)
                for i in range(start - behind, start - behind + self.W)]

    def _axis_starts(self, dr, dc):
        if dr:
            yield from ((0, col) for col in range(self.S))
        if dc:
            edge = 0 if dc > 0 else self.S - 1
            yield from ((row, edge) for row in range(dr, self.S))

    def _neighbor_axes(self, last):
        axes = set()
        stone = self.field[last.row][last.col]
        for r in range(max(0, last.row - 1), min(self.S, last.row + 2)):
            for c in range(max(0, last.col - 1), min(self.S, last.col + 2)):
                if (r, c) == (last.row, last.col) or self.field[r][c] != stone:
                    continue
                dr, dc = r - last.row, c - last.col
                axes.add((dr, dc) if dr > 0 or (dr == 0 and dc > 0) else (-dr, -dc))
        return (axis for axis in DIRECTIONS if axis in axes)

    def find_win_line(self, last=None):
        for dr, dc in DIRECTIONS if last is None else self._neighbor_axes(last):
            if last is None:
                origins = ((r, c) for r, c in self._axis_starts(dr, dc)
                           if self.inside(r + (self.W - 1) * dr, c + (self.W - 1) * dc))
            else:
                origins = [(last.row, last.col)]
            for row, col in origins:
                line = self._line_on_axis(row, col, dr, dc, last is not None)
                if line:
                    return line
        return []

    def save(self, path):
        data = dict(S=self.S, W=self.W, field=self.field, memory=self.memory, next_stone=self.next_stone)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False)
        temporary = Path(temp.name)
        try:
            with temp:
                json.dump(data, temp)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            desk = cls(data["S"], data["W"])
            history, field = data["memory"], data["field"]
            if not isinstance(history, list) or not 1 <= len(history) <= desk.S ** 2:
                raise ValueError
            for i, record in enumerate(history):
                r, c, stone = record
                if type(r) is not int or type(c) is not int or not desk.inside(r, c):
                    raise ValueError
                if stone not in ("X", "O"):
                    raise ValueError
                move = Move(r, c, stone)
                if i:
                    desk._place(move)
                elif move != desk.memory[0]:
                    raise ValueError
            if field != desk.field or any(type(cell) is not int for row in field for cell in row):
                raise ValueError
            if desk.next_stone != data["next_stone"]:
                raise ValueError
            desk.win_line = desk.find_win_line()
            return desk
        except (ValueError, KeyError, TypeError, RecursionError) as error:
            raise ValueError("Повреждённое сохранение или неверный формат данных.") from error


def save_path(name):
    name = name.removesuffix(".json")
    if (not name or name in (".", "..") or name.endswith((".", " "))
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?", name, re.I)):
        raise ValueError("Укажите допустимое имя сохранения без пути.")
    return SAVE_DIR / (name + ".json")


def execute(desk, command, help_text=HELP):
    match command.split(maxsplit=1):
        case ["?"]:
            print(help_text)
        case ["="]:
            desk.start()
            print(help_text)
        case ["s", name]:
            desk.save(save_path(name))
        case ["l", name]:
            return Desk.load(save_path(name))
        case ["l"]:
            names = sorted(p.name for p in SAVE_DIR.glob("*.json") if p.is_file())
            print("\n".join(names) or "Сохранений пока нет.")
        case [undo] if undo.startswith("-"):
            if not re.fullmatch(r"-[0-9]*", undo):
                raise ValueError("Введите - или -N, где N — число ходов.")
            desk.undo(int(undo[1:] or "1"))
        case [coord, *stone] if re.match(r"[a-z][0-9]", coord, re.I | re.ASCII):
            desk.move(coord, *stone)
        case _:
            raise ValueError("Неизвестная команда. Введите ? для справки.")
    return desk


def initial_desk(size, width, restore):
    try:
        if restore and AUTOSAVE.is_file():
            return Desk.load(AUTOSAVE)
    except (ValueError, OSError) as error:
        print(f"Ошибка автосохранения: {error}")
    finally:
        try:
            AUTOSAVE.unlink(missing_ok=True)
        except OSError as error:
            print(f"Ошибка удаления автосохранения: {error}")
    return Desk(size, width)


def main(argv=None):
    colors_available = Path(__file__).with_name("colors.py").is_file()
    parser = argparse.ArgumentParser(description="Консольная игра «Гомоку»")
    parser.add_argument("-s", type=int, help="нечётный размер поля 3–25 (по умолчанию 15)")
    parser.add_argument("-w", type=int, help="длина цепочки 3–5 (по умолчанию 5)")
    parser.add_argument("--color", action="store_true",
                        help="включить цвет камней" if colors_available else argparse.SUPPRESS)
    args = parser.parse_args(argv)
    size = 15 if args.s is None else args.s
    width = 5 if args.w is None else args.w
    try:
        validate_rules(size, width)
    except ValueError as error:
        parser.error(str(error))
    desk = initial_desk(size, width, args.s is None and args.w is None)
    format_cell = str
    help_text = HELP
    if colors_available:
        import colors

        help_text += "\n" + colors.HELP
        palette = colors.COLORS.copy()
        if args.color:
            format_cell = colors.cell_formatter(palette)

    computer = None
    has_computer_player = Path(__file__).with_name("computer_player.py").is_file()
    if has_computer_player:
        import computer_player

        help_text += "\n" + computer_player.HELP
    print(help_text)
    if has_computer_player:
        try:
            computer = computer_player.choose_mode(desk.S, desk.W)
        except (EOFError, KeyboardInterrupt):
            print()
            return
    while True:
        desk.show(format_cell)
        if desk.win_line:
            print("Победа", " ".join(desk.coordinate(m.row, m.col) for m in desk.win_line))
        row, col, stone = desk.memory[-1]
        try:
            if computer and len(desk.memory) == desk.S ** 2:
                print("Поле заполнено. Введите - для отмены или = для новой игры.")
            elif computer == desk.next_stone:
                position = computer_player.get_best_move(desk.field, desk.W, SYMBOLS.index(computer))
                coord = desk.coordinate(*position)
                desk.move(coord)
                print(f"Компьютер: {coord} {computer}")
                continue
            command = read_input(f"Последний ход {desk.coordinate(row, col)} {stone}. "
                                 f"Ход {desk.next_stone} > ")
            if command.lower() == "m" and has_computer_player:
                computer = computer_player.choose_mode(desk.S, desk.W)
                continue
            words = command.split()
            if words and words[0].lower() in ("c", "p"):
                if not colors_available:
                    raise ValueError("Для цветного режима положите colors.py рядом с gomoku.py.")
                format_cell = colors.color_command(words, palette, format_cell)
                continue
            if command == "sq":
                desk.save(AUTOSAVE)
            if command in ("q", "sq"):
                desk.show(format_cell)
                break
            desk = execute(desk, command, help_text)
        except (ValueError, OSError) as error:
            print(f"Ошибка: {error}")
        except (EOFError, KeyboardInterrupt):
            print()
            break


if __name__ == "__main__":
    main()
