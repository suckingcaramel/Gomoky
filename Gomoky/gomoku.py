import json
import re
from pathlib import Path
from string import ascii_uppercase
from typing import NamedTuple


E, X, O = "·", "X", "O"
NEXT_STONE = {X: O, O: X}
MIN_SIZE, DEFAULT_SIZE, MAX_SIZE = 3, 15, 25
MIN_WIDTH, DEFAULT_WIDTH, MAX_WIDTH = 3, 5, 5
SIZES = range(MIN_SIZE, MAX_SIZE + 1, 2)
WIDTHS = range(MIN_WIDTH, MAX_WIDTH + 1)
COLUMNS = ascii_uppercase
COORDINATE = re.compile(rf"[{COLUMNS}][1-9]\d*", re.I | re.ASCII)
DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))
SAVE_DIR = Path(__file__).with_name("saves")
AUTOSAVE = Path(__file__).with_name("autosave.json")
SAVE_VERSION = 1
SIZE_HELP = f"нечётный размер поля от {MIN_SIZE} до {MAX_SIZE} (по умолчанию {DEFAULT_SIZE})"
WIDTH_HELP = f"длина цепочки от {MIN_WIDTH} до {MAX_WIDTH} (по умолчанию {DEFAULT_WIDTH})"
WIDTH_EXCEEDS_SIZE = "Длина цепочки не может превышать размер поля."
HELP = f"""Гомоку. Соберите нужное число одинаковых камней в одну прямую.
b2       поставить очередной камень
b2 x     поставить указанный камень ({X} или {O})
- / -N   отменить один или N ходов. Центральный {X} остаётся на поле
=        начать новую игру
s имя    сохранить игру
l имя    загрузить игру
l        показать имена сохранений
?        показать справку
q / sq   выйти / сохранить для следующего запуска и выйти"""
FULL_BOARD = "Поле заполнено. Введите - для отмены или = для новой игры."


class Move(NamedTuple):
    row: int
    col: int
    stone: str

    @staticmethod
    def from_json(record):
        return Move(*record)


def winning_run_start(cells, width):
    """Индекс начала первой непрерывной серии из width камней одного цвета."""
    previous, length = E, 0
    for index, cell in enumerate(cells):
        length = (length + 1) if cell == previous else 1
        if cell in NEXT_STONE and length == width:
            return index - width + 1
        previous = cell
    return None


def parse_size(value):
    size = int(value) if isinstance(value, str) else value
    if type(size) is not int or size not in SIZES:
        raise ValueError(f"Требуется {SIZE_HELP}.")
    return size


def parse_width(value):
    width = int(value) if isinstance(value, str) else value
    if type(width) is not int or width not in WIDTHS:
        raise ValueError(f"Требуется {WIDTH_HELP}.")
    return width


def read_save(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    version = data.get("version") if isinstance(data, dict) else None
    if type(version) is not int or version != SAVE_VERSION:
        raise ValueError("Несовместимая версия сохранения.")
    return data


def available_saves():
    for path in SAVE_DIR.glob("*.json"):
        try:
            read_save(path)
        except (OSError, ValueError, RecursionError):
            continue
        yield path.stem


class Desk:
    def __init__(self, size=DEFAULT_SIZE, width=DEFAULT_WIDTH):
        self.S, self.W = parse_size(size), parse_width(width)
        if self.W > self.S:
            raise ValueError(WIDTH_EXCEEDS_SIZE)
        self.MARGIN = len(str(self.S))
        self.COLUMNS = COLUMNS[:self.S]
        self.HEADER = " " * (self.MARGIN + 1) + " ".join(self.COLUMNS)
        self.messages = []
        self.start()

    def start(self):
        self.field = [[E] * self.S for _ in range(self.S)]
        center = self.S // 2
        self.field[center][center] = X
        self.memory = [Move(center, center, X)]
        self.messages.clear()

    @staticmethod
    def to_internal_coordinates(coord):
        if not COORDINATE.fullmatch(coord):
            raise ValueError("Введите координаты в формате B2.")
        return int(coord[1:]) - 1, COLUMNS.index(coord[0].upper())

    @staticmethod
    def to_player_coordinates(row, col):
        return f"{COLUMNS[col]}{row + 1}"

    def inside(self, row, col):
        return 0 <= row < self.S and 0 <= col < self.S

    def show(self):
        rows = (f"{n:>{self.MARGIN}} {' '.join(self.field[n - 1])} {n}"
                for n in range(self.S, 0, -1))
        print(self.HEADER, *rows, self.HEADER, sep="\n")

    def move(self, coord, stone=None):
        row, col = self.to_internal_coordinates(coord)
        if not self.inside(row, col):
            raise ValueError("Клетка за пределами поля.")
        stone = NEXT_STONE[self.memory[-1].stone] if stone is None else stone.upper()
        if stone not in NEXT_STONE:
            raise ValueError(f"Камень должен быть {X} или {O}.")
        if self.field[row][col] != E:
            raise ValueError("Клетка уже занята.")
        self.field[row][col] = stone
        self.memory.append(Move(row, col, stone))
        self.report_win(self.find_win_line(self.memory[-1]))
        if len(self.memory) == self.S ** 2:
            self.messages.append(FULL_BOARD)

    def undo(self, count=1):
        if count < 1:
            raise ValueError("Укажите положительное число ходов.")
        for _ in range(min(count, len(self.memory) - 1)):
            row, col, _ = self.memory.pop()
            self.field[row][col] = E

    def find_win_line(self, last=None):
        """С последним ходом проверяем только четыре прямые через него, иначе — от краёв поля."""
        for dr, dc in DIRECTIONS:
            if last is None:
                starts = ((r, c) for r in range(self.S) for c in range(self.S)
                          if not self.inside(r - dr, c - dc))
            else:
                r, c, stone = last
                # Ищем начало отрезка длины W, который может включать новый камень.
                for _ in range(self.W - 1):
                    if not self.inside(r - dr, c - dc) or self.field[r - dr][c - dc] != stone:
                        break
                    r, c = r - dr, c - dc
                starts = [(r, c)]
            for row, col in starts:
                length = self.S if last is None else self.W
                cells = (self.field[row + i * dr][col + i * dc] for i in range(length)
                         if self.inside(row + i * dr, col + i * dc))
                start = winning_run_start(cells, self.W)
                if start is not None:
                    stone = self.field[row + start * dr][col + start * dc]
                    return [Move(row + i * dr, col + i * dc, stone)
                            for i in range(start, start + self.W)]
        return []

    def report_win(self, line):
        if line:
            coords = " ".join(self.to_player_coordinates(m.row, m.col) for m in line)
            self.messages.append(f"Победа {coords}")

    def save(self, path):
        path.write_text(json.dumps(dict(version=SAVE_VERSION, S=self.S, W=self.W,
                                        field=self.field, memory=self.memory),
                                   ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def load(path=None, *, size=DEFAULT_SIZE, width=DEFAULT_WIDTH, restore=True):
        if path is None:
            try:
                if restore and AUTOSAVE.is_file():
                    return Desk.load(AUTOSAVE)
            except Exception as error:
                print(f"Ошибка автосохранения: {error}")
            finally:
                AUTOSAVE.unlink(missing_ok=True)
            return Desk(size, width)

        data = read_save(path)
        desk = Desk(data["S"], data["W"])
        desk.field = data["field"]
        desk.memory = [Move.from_json(record) for record in data["memory"]]
        desk.report_win(desk.find_win_line())
        if len(desk.memory) == desk.S ** 2:
            desk.messages.append(FULL_BOARD)
        return desk


def execute(desk, command):
    match command.split(maxsplit=1):
        case ["?"]:
            desk.messages.append(HELP)
        case ["="]:
            desk.start()
            desk.messages.append(HELP)
        case ["s" | "l" as action, name]:
            path = SAVE_DIR / f"{name}.json"
            if action == "l":
                return Desk.load(path)
            desk.save(path)
        case ["l"]:
            names = sorted(available_saves())
            desk.messages.append("\n".join(names) or "Сохранений пока нет.")
        case [undo] if re.fullmatch(r"-\d*", undo):
            desk.undo(int(undo[1:] or "1"))
        case ["-", count] if re.fullmatch(r"\d+", count):
            desk.undo(int(count))
        case ["sq"]:
            desk.save(AUTOSAVE)
            return None
        case ["q"]:
            return None
        case [coord, *stones] if (COORDINATE.fullmatch(coord) and coord[0].upper() in desk.COLUMNS
                                 and all(stone.upper() in NEXT_STONE for stone in stones)):
            desk.move(coord, *stones)
        case _:
            raise ValueError("Неизвестная команда. Введите ? для справки.")
    return desk


def main(size=DEFAULT_SIZE, width=DEFAULT_WIDTH, restore=True):
    SAVE_DIR.mkdir(exist_ok=True)
    desk = Desk.load(size=size, width=width, restore=restore)
    print(HELP)
    while True:
        desk.show()
        if desk.messages:
            print(*desk.messages, sep="\n")
        desk.messages.clear()
        row, col, stone = desk.memory[-1]
        try:
            command = input(f"Последний ход {desk.to_player_coordinates(row, col)} {stone}. "
                            f"Ход {NEXT_STONE[stone]} > ").strip()
        except EOFError:
            break
        try:
            updated = execute(desk, command)
            if updated is None:
                desk.show()
                break
            desk = updated
        except Exception as error:
            desk.messages.append(f"Ошибка: {error}")


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Консольная игра «Гомоку»")
    parser.add_argument("-s", type=parse_size, default=DEFAULT_SIZE, help=SIZE_HELP)
    parser.add_argument("-w", type=parse_width, default=DEFAULT_WIDTH, help=WIDTH_HELP)
    args = parser.parse_args()
    if args.w > args.s:
        parser.error(WIDTH_EXCEEDS_SIZE)
    main(args.s, args.w, restore=len(sys.argv) == 1)
